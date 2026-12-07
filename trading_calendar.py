# -*- coding: utf-8 -*-
"""A股交易日历：周末 + 法定节假日。

节假数据来自 chinese_calendar（覆盖到 2027 年）。超出覆盖范围时退回
“工作日即交易日”，不会因为日历数据缺失而阻塞应用。
"""

from __future__ import annotations

from datetime import date, timedelta

try:
    from chinese_calendar import is_holiday as _is_holiday
except ImportError:  # 未安装时退化为仅排除周末
    _is_holiday = None


def is_trading_day(day: date) -> bool:
    if day.weekday() >= 5:
        return False
    if _is_holiday is None:
        return True
    try:
        return not _is_holiday(day)
    except Exception:  # noqa: BLE001 - 超出日历覆盖年份
        return True


def latest_trading_day(on: date | None = None) -> date:
    """含当日：若 on 是交易日则返回 on，否则向前找最近交易日。"""
    day = on or date.today()
    for _ in range(15):
        if is_trading_day(day):
            return day
        day -= timedelta(days=1)
    return on or date.today()
