# -*- coding: utf-8 -*-
"""外围模块「统一全量刷新」注册表。

强制约定（新增页面模块时必须遵守）：
1. 在业务模块中实现 refresh_full(quiet=False) -> dict，force 拉数并写入 data/full/。
2. 把 (key, 中文名, refresh_full) 登记到 FULL_MODULES。
3. 页面默认 load_payload_cache() / 读缓存；刷新按钮走 POST /api/refresh（或 python update.py）。
4. 禁止只在点开页面时才首次抓取作为唯一数据路径。

run_update() → _refresh_full_modules() 会按本表逐个调用；漏登记 = 漏更新。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypedDict


class FullModule(TypedDict):
    key: str
    title: str
    refresh: Callable[..., dict]


def _refresh_avg_price(quiet: bool = False) -> dict:
    from avg_price import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_guojia(quiet: bool = False) -> dict:
    from guojia_dui import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_etf_scale(quiet: bool = False) -> dict:
    from etf_scale import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_fed(quiet: bool = False) -> dict:
    from fed import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_us_themes(quiet: bool = False) -> dict:
    from us_themes import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_high_div(quiet: bool = False) -> dict:
    from high_div import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_calendar(quiet: bool = False) -> dict:
    from calendar_themes import refresh_full

    return refresh_full(quiet=quiet)


def _refresh_wave(quiet: bool = False) -> dict:
    """波浪形态图：离线读本地行情重画五张图，不抓网。"""
    from wave_charts import refresh_full

    return refresh_full(quiet=quiet)


# 新增外围模块：在此追加一项，并实现对应 refresh_full。
FULL_MODULES: list[FullModule] = [
    {"key": "avg_price", "title": "平均股价", "refresh": _refresh_avg_price},
    {"key": "guojia", "title": "国家队", "refresh": _refresh_guojia},
    {"key": "etf_scale", "title": "ETF规模", "refresh": _refresh_etf_scale},
    {"key": "fed", "title": "美联储", "refresh": _refresh_fed},
    {"key": "us_themes", "title": "美股主题", "refresh": _refresh_us_themes},
    {"key": "high_div", "title": "高股息", "refresh": _refresh_high_div},
    {"key": "calendar", "title": "日历题材", "refresh": _refresh_calendar},
    {"key": "wave", "title": "波浪形态", "refresh": _refresh_wave},
]


# 与 FULL_MODULES 同步维护：有独立 *_view 页、且需要全量缓存的模块 key。
# 单测会核对二者一致，防止只加页面忘记登记刷新。
REQUIRED_FULL_KEYS: tuple[str, ...] = (
    "avg_price",
    "guojia",
    "etf_scale",
    "fed",
    "us_themes",
    "high_div",
    "calendar",
    "wave",
)
