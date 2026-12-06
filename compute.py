# -*- coding: utf-8 -*-
"""估值温度、均线偏离、阶段判定与历史快照计算。"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from config import (
    DEFAULT_MA,
    HISTORY_YEARS,
    MA_PERIODS,
    MIN_POINTS,
    PCT_DIVERGE,
    SHORT_HISTORY_YEARS,
    TEMP_HIGH,
    TEMP_LOW,
    TREND_DEADBAND,
    WINDOW_YEARS,
)


def _rank_pct(values, current) -> float:
    arr = np.asarray(values)
    if len(arr) == 0:
        return float("nan")
    return float((arr <= current).sum()) / len(arr) * 100.0


def _num(value, digits: int = 2):
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def stage_of(temp: float, dev: float | None) -> str:
    """用温度与指定均线偏离率判定阶段（规则分箱，非周期定论）。"""
    if dev is None or (isinstance(dev, float) and math.isnan(dev)):
        return "数据不足"
    if abs(dev) < TREND_DEADBAND:
        return "震荡期"
    if temp < TEMP_LOW:
        return "低估期" if dev < 0 else "复苏期"
    if temp >= TEMP_HIGH:
        return "高估期" if dev > 0 else "回撤期"
    return "牛市期" if dev > 0 else "调整期"


def zone_of(temp: float) -> str:
    if temp < TEMP_LOW:
        return "低估"
    if temp >= TEMP_HIGH:
        return "高估"
    return "正常"


def _deviation(close: float, ma) -> float | None:
    if ma is None or pd.isna(ma) or not ma:
        return None
    return (float(close) / float(ma) - 1.0) * 100.0


def _window_label(years: float) -> str:
    if years >= WINDOW_YEARS - 0.15:
        return f"近{WINDOW_YEARS}年"
    return f"上市以来（{years:.1f}年）"


def _prepare(item: dict, pe_df: pd.DataFrame, pb_df: pd.DataFrame) -> pd.DataFrame:
    """合并 PE/PB、截断回填历史、计算全部均线。"""
    df = pd.merge(
        pe_df.rename(columns={"close": "close_pe"}),
        pb_df.rename(columns={"close": "close_pb"}),
        on="date",
        how="inner",
    )
    if df.empty:
        raise ValueError("PE/PB 日期无交集")

    df["close"] = df["close_pe"].combine_first(df["close_pb"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce").ffill().bfill()
    df = df.sort_values("date").reset_index(drop=True)
    df = df[(df["pe"] > 0) & (df["pb"] > 0)].copy()

    data_start = item.get("data_start")
    if data_start:
        # 中证A500 等指数的接口会回填发布前模拟历史，先截断
        df = df[df["date"] >= pd.Timestamp(data_start)].reset_index(drop=True)

    if len(df) < MIN_POINTS:
        raise ValueError(f"有效样本不足（{len(df)} < {MIN_POINTS}）")

    for period in MA_PERIODS:
        df[f"ma{period}"] = df["close"].rolling(period, min_periods=period).mean()
    return df


def compute_index(item: dict, pe_df: pd.DataFrame, pb_df: pd.DataFrame,
                  pe_status: str, pb_status: str, errors: list[str]) -> dict:
    """计算最新交易日的温度与均线偏离。"""
    df = _prepare(item, pe_df, pb_df)

    last_date = df["date"].max()
    window_start = max(last_date - pd.DateOffset(years=WINDOW_YEARS), df["date"].min())
    win = df[df["date"] >= window_start].reset_index(drop=True)
    if len(win) < MIN_POINTS:
        raise ValueError(f"窗口内样本不足（{len(win)} < {MIN_POINTS}）")

    cur = win.iloc[-1]
    pe_pct = _rank_pct(win["pe"].to_numpy(), cur["pe"])
    pb_pct = _rank_pct(win["pb"].to_numpy(), cur["pb"])
    temp = (pe_pct + pb_pct) / 2.0

    temp_chg = None
    if len(win) >= 2:
        prev = win.iloc[-2]
        pe_prev = _rank_pct(win["pe"].to_numpy()[:-1], prev["pe"])
        pb_prev = _rank_pct(win["pb"].to_numpy()[:-1], prev["pb"])
        temp_chg = temp - (pe_prev + pb_prev) / 2.0

    devs = {p: _deviation(cur["close"], cur[f"ma{p}"]) for p in MA_PERIODS}
    primary_dev = devs.get(DEFAULT_MA)

    dev_chg = None
    if len(win) >= 2 and primary_dev is not None:
        prev = win.iloc[-2]
        prev_dev = _deviation(prev["close"], prev[f"ma{DEFAULT_MA}"])
        if prev_dev is not None:
            dev_chg = primary_dev - prev_dev

    span_days = (win["date"].max() - win["date"].min()).days
    years = span_days / 365.25
    pct_spread = abs(pe_pct - pb_pct)
    short_history = years < SHORT_HISTORY_YEARS
    pct_diverge = pct_spread >= PCT_DIVERGE

    spark_rows = win.tail(400)
    spark = [
        [d.strftime("%Y-%m-%d"), _num(c, 2)]
        + [None if pd.isna(m) else _num(m, 2) for m in ma_values]
        for d, c, *ma_values in zip(
            spark_rows["date"],
            spark_rows["close"],
            *[spark_rows[f"ma{p}"] for p in MA_PERIODS],
        )
    ]

    source_status = "cache" if ("cache" in (pe_status, pb_status)) else "live"

    record = {
        "name": item["name"],
        "code": item["code"],
        "group": item.get("group", ""),
        "date": last_date.strftime("%Y-%m-%d"),
        "close": _num(cur["close"], 2),
        "pe": _num(cur["pe"], 2),
        "pb": _num(cur["pb"], 3),
        "pe_pct": _num(pe_pct, 2),
        "pb_pct": _num(pb_pct, 2),
        "pct_spread": _num(pct_spread, 1),
        "pct_diverge": bool(pct_diverge),
        "temp": _num(temp, 2),
        "temp_chg": _num(temp_chg, 2),
        "stage": stage_of(temp, primary_dev),
        "zone": zone_of(temp),
        "window_label": _window_label(years),
        "years": _num(years, 1),
        "short_history": bool(short_history),
        "points": int(len(win)),
        "spark": spark,
        "source_status": source_status,
        "error": "；".join(errors) if errors else "",
    }
    for p in MA_PERIODS:
        record[f"ma{p}"] = _num(cur[f"ma{p}"], 2)
        record[f"dev{p}"] = _num(devs[p], 2)
    record["dev_chg"] = _num(dev_chg, 2)
    return record


def compute_history(
    item: dict,
    pe_df: pd.DataFrame,
    pb_df: pd.DataFrame,
    since: str | None = None,
) -> list[dict]:
    """回溯最近 HISTORY_YEARS 年的每日快照；since 给定时只补该日及之后（增量）。"""
    df = _prepare(item, pe_df, pb_df)
    dates = df["date"].to_numpy()
    pe = df["pe"].to_numpy(dtype=float)
    pb = df["pb"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    ma = {p: df[f"ma{p}"].to_numpy(dtype=float) for p in MA_PERIODS}

    last_date = df["date"].max()
    cutoff = last_date - pd.DateOffset(years=HISTORY_YEARS)
    start_idx = int(np.searchsorted(dates, np.datetime64(cutoff)))
    if since:
        since_idx = int(np.searchsorted(dates, np.datetime64(pd.Timestamp(since))))
        start_idx = max(start_idx, since_idx)

    rows: list[dict] = []
    for i in range(start_idx, len(df)):
        day = pd.Timestamp(dates[i])
        window_start = day - pd.DateOffset(years=WINDOW_YEARS)
        ws = int(np.searchsorted(dates, np.datetime64(window_start)))
        ws = max(0, min(ws, i))

        pe_pct = _rank_pct(pe[ws:i + 1], pe[i])
        pb_pct = _rank_pct(pb[ws:i + 1], pb[i])
        temp = (pe_pct + pb_pct) / 2.0

        devs = {p: _deviation(close[i], ma[p][i]) for p in MA_PERIODS}
        years = (day - pd.Timestamp(dates[ws])).days / 365.25

        rows.append({
            "date": day.strftime("%Y-%m-%d"),
            "code": item["code"],
            "name": item["name"],
            "close": _num(close[i], 2),
            "pe": _num(pe[i], 2),
            "pb": _num(pb[i], 3),
            "pe_pct": _num(pe_pct, 2),
            "pb_pct": _num(pb_pct, 2),
            "temp": _num(temp, 2),
            "stage": stage_of(temp, devs.get(DEFAULT_MA)),
            "window_label": _window_label(years),
            **{f"ma{p}": _num(ma[p][i], 2) for p in MA_PERIODS},
            **{f"dev{p}": _num(devs[p], 2) for p in MA_PERIODS},
        })
    return rows
