"""从本机 Claude Code 会话记录聚合今日 token 用量，并按 DeepSeek 价格折算费用。

会话记录位于 ~/.claude/projects/<项目>/<会话>.jsonl；每条 assistant 消息的
message.usage 是一次模型调用的用量。流式响应会把同一条消息写成多行（message.id 相同），
因此按 message.id 去重，同一 id 取 timestamp 最晚的一条。
"""
import glob
import json
import os
import threading
from datetime import datetime

import pricing

PROJECTS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "projects")
SYNTHETIC_MODELS = {"<synthetic>"}

_cache_lock = threading.Lock()
# 规范化路径 -> {"stamp": (mtime_ns, size), "day": day, "records": [...]}
_file_cache = {}


def _parse_ts(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.astimezone()


def _project_name(path, projects_dir):
    rel = os.path.relpath(path, projects_dir)
    first = rel.split(os.sep, 1)[0]
    return first if first and first != rel else os.path.basename(os.path.dirname(path))


def _int_or_zero(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _parse_file(path, project, day):
    records = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or '"usage"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "assistant":
                    continue
                msg = entry.get("message")
                if not isinstance(msg, dict):
                    continue
                usage = msg.get("usage")
                if not isinstance(usage, dict):
                    continue
                model = msg.get("model") or "unknown"
                if model in SYNTHETIC_MODELS:
                    continue
                ts = _parse_ts(entry.get("timestamp"))
                if ts is None:
                    continue
                if day is not None and ts.astimezone().date() != day:
                    continue
                hit = _int_or_zero(usage.get("cache_read_input_tokens"))
                miss = _int_or_zero(usage.get("input_tokens")) + _int_or_zero(usage.get("cache_creation_input_tokens"))
                output = _int_or_zero(usage.get("output_tokens"))
                if hit + miss + output <= 0:
                    continue
                key = msg.get("id") or entry.get("uuid") or f"{path}:{entry.get('timestamp')}"
                records.append((key, ts, project, model, hit, miss, output))
    except OSError:
        pass
    return records


def collect_usage(projects_dir=PROJECTS_DIR, day=None):
    """返回 assistant 用量记录（已按 message.id 去重）；day 指定时只保留该本地日期的记录。

    解析结果按文件 mtime/size 缓存，只有变化过的会话文件才会被重新读取。
    """
    with _cache_lock:
        paths = glob.glob(os.path.join(projects_dir, "**", "*.jsonl"), recursive=True)
        live = set()
        merged = []
        for path in paths:
            norm = os.path.normcase(os.path.abspath(path))
            live.add(norm)
            try:
                st = os.stat(path)
            except OSError:
                continue
            stamp = (st.st_mtime_ns, st.st_size)
            cached = _file_cache.get(norm)
            if cached is None or cached["stamp"] != stamp or cached["day"] != day:
                project = _project_name(path, projects_dir)
                cached = {"stamp": stamp, "day": day, "records": _parse_file(path, project, day)}
                _file_cache[norm] = cached
            merged.extend(cached["records"])
        for stale in [p for p in _file_cache if p not in live]:
            del _file_cache[stale]

    records = {}
    for key, ts, project, model, hit, miss, output in merged:
        prev = records.get(key)
        if prev is None or ts >= prev["ts"]:
            records[key] = {
                "ts": ts,
                "project": project,
                "model": model,
                "hit": hit,
                "miss": miss,
                "output": output,
            }
    return list(records.values())


def _empty_tokens():
    return {"input": 0, "cache_hit": 0, "cache_miss": 0, "output": 0, "total": 0}


def _empty_cost():
    return {"hit": 0.0, "miss": 0.0, "output": 0.0, "total": 0.0}


def _add_cost(bucket, hit_c, miss_c, out_c):
    bucket["hit"] += hit_c
    bucket["miss"] += miss_c
    bucket["output"] += out_c
    bucket["total"] += hit_c + miss_c + out_c


def _add_tokens(bucket, hit, miss, output):
    bucket["cache_hit"] += hit
    bucket["cache_miss"] += miss
    bucket["input"] += hit + miss
    bucket["output"] += output
    bucket["total"] += hit + miss + output


def _round_cost(bucket):
    for k in bucket:
        bucket[k] = round(bucket[k], 8)
    return bucket


def summarize(today=None, tier=pricing.DEFAULT_TIER, projects_dir=PROJECTS_DIR):
    today = today or datetime.now().astimezone().date()
    tier_info = pricing.get_tier(tier)
    tokens = _empty_tokens()
    cost = _empty_cost()
    by_model = {}
    by_project = {}
    requests = 0

    for rec in collect_usage(projects_dir, day=today):
        if rec["ts"].astimezone().date() != today:
            continue
        requests += 1
        hit, miss, output = rec["hit"], rec["miss"], rec["output"]
        hit_c, miss_c, out_c = pricing.cost_of(hit, miss, output, rec["ts"], tier)
        _add_tokens(tokens, hit, miss, output)
        _add_cost(cost, hit_c, miss_c, out_c)

        m = by_model.setdefault(rec["model"], {"model": rec["model"], "requests": 0, "tokens": _empty_tokens(), "cost": _empty_cost()})
        m["requests"] += 1
        _add_tokens(m["tokens"], hit, miss, output)
        _add_cost(m["cost"], hit_c, miss_c, out_c)

        p = by_project.setdefault(rec["project"], {"project": rec["project"], "requests": 0, "tokens": _empty_tokens(), "cost": _empty_cost()})
        p["requests"] += 1
        _add_tokens(p["tokens"], hit, miss, output)
        _add_cost(p["cost"], hit_c, miss_c, out_c)

    def finish(items):
        out = []
        for item in items:
            item["cost"] = _round_cost(item["cost"])
            out.append(item)
        out.sort(key=lambda x: x["tokens"]["total"], reverse=True)
        return out

    return {
        "date": today.isoformat(),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "requests": requests,
        "tier": tier if tier in pricing.TIERS else pricing.DEFAULT_TIER,
        "tier_label": tier_info["label"],
        "tier_version": tier_info["version"],
        "tokens": tokens,
        "cost": _round_cost(cost),
        "period": pricing.describe_period(),
        "by_model": finish(by_model.values()),
        "by_project": finish(by_project.values()),
        "pricing": {
            "fetched_at": pricing.PRICING_FETCHED_AT,
            "source_url": pricing.PRICING_SOURCE_URL,
            "peak_rule": pricing.PEAK_RULE_TEXT,
            "tiers": {
                k: {"label": v["label"], "version": v["version"], "peak": v["peak"], "offpeak": v["offpeak"]}
                for k, v in pricing.TIERS.items()
            },
        },
    }
