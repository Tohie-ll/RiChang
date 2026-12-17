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
