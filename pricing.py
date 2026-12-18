"""DeepSeek 官方定价与分时计费。

价格抓取自 https://api-docs.deepseek.com/zh-cn/quick_start/pricing （2026-12-17）。
单位：元 / 百万 tokens。高峰时段（北京时间周一至周五 9:00-12:00、14:00-18:00）按高峰价，
其余时段（含周末）按空闲价。中国法定节假日按空闲价计费，此处未单独处理节假日表。
"""
from datetime import datetime, timedelta, timezone

PRICING_FETCHED_AT = "2026-12-17"
PRICING_SOURCE_URL = "https://api-docs.deepseek.com/zh-cn/quick_start/pricing"
PEAK_RULE_TEXT = "北京时间周一至周五 9:00-12:00、14:00-18:00 为高峰时段，其余为空闲时段（空闲价为高峰价一半）"

BEIJING = timezone(timedelta(hours=8))

TIERS = {
    "flash": {
        "label": "deepseek-flash",
        "version": "DeepSeek-V4.1-Flash-1214",
        "peak": {"hit": 0.04, "miss": 2.0, "output": 8.0},
        "offpeak": {"hit": 0.02, "miss": 1.0, "output": 4.0},
    },
    "pro": {
        "label": "deepseek-v4-pro",
        "version": "DeepSeek-V4-Pro-0813",
        "peak": {"hit": 0.30, "miss": 9.0, "output": 27.0},
        "offpeak": {"hit": 0.15, "miss": 4.5, "output": 13.5},
    },
}

DEFAULT_TIER = "flash"


def get_tier(tier):
    return TIERS.get(tier, TIERS[DEFAULT_TIER])


def is_peak(dt):
    bj = dt.astimezone(BEIJING)
    if bj.weekday() >= 5:
        return False
    minutes = bj.hour * 60 + bj.minute
    return 9 * 60 <= minutes < 12 * 60 or 14 * 60 <= minutes < 18 * 60


def cost_of(hit_tokens, miss_tokens, output_tokens, dt, tier):
    """按单条请求的时间点所属时段计价，返回 (hit_cost, miss_cost, output_cost)，单位元。"""
    price = get_tier(tier)["peak" if is_peak(dt) else "offpeak"]
    return (
        hit_tokens * price["hit"] / 1_000_000,
        miss_tokens * price["miss"] / 1_000_000,
        output_tokens * price["output"] / 1_000_000,
    )


WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _format_countdown(seconds):
    """把剩余秒数格式化为 (完整文本, 紧凑文本)，如 ("60 小时 23 分钟", "60时23分")，不折算天数。"""
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    if hours > 0:
        full = f"{hours} 小时 {minutes} 分钟" if minutes else f"{hours} 小时"
        short = f"{hours}时{minutes}分" if minutes else f"{hours}时"
    elif minutes > 0:
        full = f"{minutes} 分钟"
        short = f"{minutes}分"
    else:
        full = "不到 1 分钟"
        short = "<1分"
    return full, short


def describe_period(now=None):
    """当前北京时间所处时段（高峰 / 空闲）、下一次切换时间及倒计时。"""
    now = (now or datetime.now(tz=BEIJING)).astimezone(BEIJING)
    peak = is_peak(now)

    probe = now.replace(second=0, microsecond=0)
    change = None
    for _ in range(4 * 24 * 60):
        probe += timedelta(minutes=1)
        if is_peak(probe) != peak:
            change = probe
            break

    result = {
        "is_peak": peak,
        "label": "高峰时段" if peak else "空闲时段",
        "beijing_time": now.strftime("%H:%M"),
        "next_is_peak": not peak,
        "next_label": "高峰时段" if not peak else "空闲时段",
        "next_change_day": "",
        "next_change_time": "",
        "next_change_label": "",
        "seconds_until_change": None,
        "countdown_text": "",
        "countdown_short": "",
    }
    if change is not None:
        days = (change.date() - now.date()).days
        if days == 0:
            day_label = "今日"
        elif days == 1:
            day_label = "明日"
        else:
            day_label = WEEKDAY_LABELS[change.weekday()]
        remaining = (change - now).total_seconds()
        full, short = _format_countdown(remaining)
        result["next_change_day"] = day_label
        result["next_change_time"] = change.strftime("%H:%M")
        result["next_change_label"] = f"{day_label} {change.strftime('%H:%M')}"
        result["seconds_until_change"] = int(remaining)
        result["countdown_text"] = full
        result["countdown_short"] = short
    return result
