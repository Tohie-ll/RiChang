"""DeepSeek 账户余额接口适配层与 API Key 配置。

余额接口：GET https://api.deepseek.com/user/balance（Authorization: Bearer <key>）
返回示例：{"is_available": true, "balance_infos": [{"currency": "CNY",
          "total_balance": "110.00", "granted_balance": "10.00", "topped_up_balance": "100.00"}]}
API Key 优先读环境变量 DEEPSEEK_API_KEY，其次读同目录 config.json 的 deepseek_api_key。
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
BALANCE_URL = "https://api.deepseek.com/user/balance"
MAX_KEY_LENGTH = 256
CACHE_TTL_SECONDS = 20

_lock = threading.Lock()
_cache = {"key": None, "at": 0.0, "result": None}


def _load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_config(data):
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def get_config_value(key, default=None):
    return _load_config().get(key, default)


def set_config_value(key, value):
    cfg = _load_config()
    if value is None:
        cfg.pop(key, None)
    else:
        cfg[key] = value
    _save_config(cfg)


def get_api_key():
    env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return env_key, "env"
    file_key = str(_load_config().get("deepseek_api_key", "")).strip()
    if file_key:
        return file_key, "file"
    return "", None


def set_api_key(key):
    key = (key or "").strip()
    if not key:
        raise ValueError("API Key 不能为空")
    if len(key) > MAX_KEY_LENGTH or any(ch.isspace() for ch in key):
        raise ValueError("API Key 格式不正确")
    cfg = _load_config()
    cfg["deepseek_api_key"] = key
    _save_config(cfg)
    with _lock:
        _cache.update(key=None, at=0.0, result=None)
    return describe_config()


def clear_api_key():
    cfg = _load_config()
    cfg.pop("deepseek_api_key", None)
    _save_config(cfg)
    with _lock:
        _cache.update(key=None, at=0.0, result=None)
    return describe_config()


def mask_key(key):
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}••••{key[-4:]}"


def describe_config():
    key, source = get_api_key()
    return {"configured": bool(key), "source": source, "key_hint": mask_key(key)}


def _error_result(message):
    return {"configured": True, "ok": False, "error": message}


def _http_error_message(code):
    if code == 401:
        return "API Key 无效或已失效（HTTP 401）"
    if code == 402:
        return "账户余额不足（HTTP 402）"
    if code == 429:
        return "请求过于频繁，请稍后再试（HTTP 429）"
    if code >= 500:
        return f"DeepSeek 服务暂时不可用（HTTP {code}）"
    return f"DeepSeek 接口返回错误（HTTP {code}）"


def fetch_balance(force=False):
    key, _ = get_api_key()
    if not key:
        return {"configured": False, "ok": False, "error": "未配置 DeepSeek API Key"}

    now = time.time()
    with _lock:
        cached = _cache["result"]
        if not force and cached and _cache["key"] == key and now - _cache["at"] < CACHE_TTL_SECONDS:
            return cached

    request = urllib.request.Request(
        BALANCE_URL,
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": "richang-token-controller/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        result = _error_result(_http_error_message(exc.code))
    except urllib.error.URLError as exc:
        result = _error_result(f"无法连接 DeepSeek 接口：{getattr(exc, 'reason', exc)}")
    except (TimeoutError, ValueError) as exc:
        result = _error_result(f"DeepSeek 接口响应异常：{exc}")
    else:
        infos = payload.get("balance_infos") if isinstance(payload, dict) else None
        if not isinstance(payload, dict) or not isinstance(infos, list):
            result = _error_result("DeepSeek 接口返回了无法识别的数据")
        else:
            result = {
                "configured": True,
                "ok": True,
                "is_available": bool(payload.get("is_available")),
                "balance_infos": [
                    {
                        "currency": str(info.get("currency", "")),
                        "total_balance": str(info.get("total_balance", "0")),
                        "granted_balance": str(info.get("granted_balance", "0")),
                        "topped_up_balance": str(info.get("topped_up_balance", "0")),
                    }
                    for info in infos
                    if isinstance(info, dict)
                ],
                "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }

    with _lock:
        _cache.update(key=key, at=time.time(), result=result)
    return result
