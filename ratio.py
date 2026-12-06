# -*- coding: utf-8 -*-
"""宽基指数相对强弱（比值）监测与历史回测。"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from config import OUT_DIR
from data_fetch import fetch_series

PAIRS = [
    {
        "key": "cyb_dividend",
        "name": "创业板 / 中证红利",
        "a": {"name": "创业板指", "code": "399006.SZ"},
        "b": {"name": "中证红利", "code": "000922.CSI"},
        "low": 0.36,
        "high": 0.70,
        "theme": "成长 vs 红利",
        "note": "截图阈值；十年区间约 0.30–0.86，属于尾部信号。",
    },
    {
        "key": "hs300_zz1000",
        "name": "沪深300 / 中证1000",
        "a": {"name": "沪深300", "code": "000300.SH"},
        "b": {"name": "中证1000", "code": "000852.SH"},
        "theme": "大盘 vs 小盘",
        "note": "最经典的大小盘相对强弱配对。",
    },
    {
        "key": "zz500_hs300",
        "name": "中证500 / 沪深300",
        "a": {"name": "中证500", "code": "000905.SH"},
        "b": {"name": "沪深300", "code": "000300.SH"},
        "theme": "中盘 vs 大盘",
        "note": "中盘相对大盘的估值与风格轮动。",
    },
    {
        "key": "dividend_hs300",
        "name": "中证红利 / 沪深300",
        "a": {"name": "中证红利", "code": "000922.CSI"},
        "b": {"name": "沪深300", "code": "000300.SH"},
        "theme": "红利 vs 宽基",
        "note": "红利风格相对宽基的强弱，适合观察防御/进攻切换。",
    },
    {
        "key": "cyb_hs300",
        "name": "创业板 / 沪深300",
        "a": {"name": "创业板指", "code": "399006.SZ"},
        "b": {"name": "沪深300", "code": "000300.SH"},
        "theme": "成长 vs 大盘",
        "note": "成长风格相对大盘的长期强弱。",
    },
    {
        "key": "kc50_sz50",
        "name": "科创50 / 上证50",
        "a": {"name": "科创50", "code": "000688.SH"},
        "b": {"name": "上证50", "code": "000016.SH"},
        "theme": "硬科技 vs 大盘价值",
        "note": "科创50 历史不足十年，阈值稳定性偏弱。",
    },
]

HORIZONS = (20, 60, 120)


def _wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round((c - r) / d * 100, 1), round((c + r) / d * 100, 1)


def _close_frame(code: str, close_map: dict | None):
    if close_map and code in close_map:
        df = close_map[code][["date", "close"]].copy()
    else:
        df, _, _ = fetch_series(code, "pe")
        df = df[["date", "close"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    return df.dropna().sort_values("date").reset_index(drop=True)


def _pair_frame(pair: dict, close_map: dict | None):
    a = _close_frame(pair["a"]["code"], close_map).rename(columns={"close": "a"})
    b = _close_frame(pair["b"]["code"], close_map).rename(columns={"close": "b"})
    df = pd.merge(a, b, on="date", how="inner").sort_values("date").reset_index(drop=True)
    df["ratio"] = df["a"] / df["b"]
    return df


def _forward_stats(df: pd.DataFrame, low: float, high: float, horizon: int) -> list[dict]:
    a = df["a"].to_numpy(dtype=float)
    b = df["b"].to_numpy(dtype=float)
    r = df["ratio"].to_numpy(dtype=float)
    n = len(df)
    rows = []
    for side, mask, label in (
        ("low", (r < low) & np.r_[False, r[:-1] >= low], f"比值 < {low:.3f}"),
        ("high", (r > high) & np.r_[False, r[:-1] <= high], f"比值 > {high:.3f}"),
    ):
        idx = np.where(mask)[0]
        idx = idx[idx + horizon < n]
        if len(idx) == 0:
            rows.append({
                "side": side, "label": label, "n": 0, "mean_rel": None,
                "median_rel": None, "win": None, "ci_low": None, "ci_high": None,
            })
            continue
        fa = a[idx + horizon] / a[idx] - 1
        fb = b[idx + horizon] / b[idx] - 1
        rel = fa - fb
        win = (rel > 0) if side == "low" else (rel < 0)
        k = int(win.sum())
        ci_low, ci_high = _wilson(k, len(idx))
        rows.append({
            "side": side,
            "label": label,
            "n": int(len(idx)),
            "mean_rel": round(float(np.mean(rel) * 100), 2),
            "median_rel": round(float(np.median(rel) * 100), 2),
            "win": round(float(k / len(idx) * 100), 1),
            "ci_low": ci_low,
            "ci_high": ci_high,
        })
    return rows


def _rolling_stats(df: pd.DataFrame, horizon: int, window: int = 756) -> dict:
    ratio = df["ratio"]
    q20 = ratio.rolling(window, min_periods=252).quantile(0.2)
    q80 = ratio.rolling(window, min_periods=252).quantile(0.8)
    low_sig = (ratio < q20) & (ratio.shift(1) >= q20.shift(1))
    high_sig = (ratio > q80) & (ratio.shift(1) <= q80.shift(1))
    a = df["a"].to_numpy(dtype=float)
    b = df["b"].to_numpy(dtype=float)
    out = {}
    for side, mask in (("low", low_sig.to_numpy()), ("high", high_sig.to_numpy())):
        idx = np.where(mask)[0]
        idx = idx[idx + horizon < len(df)]
        if len(idx) == 0:
            out[side] = {"n": 0, "mean_rel": None, "win": None}
            continue
        rel = a[idx + horizon] / a[idx] - b[idx + horizon] / b[idx]
        win = (rel > 0) if side == "low" else (rel < 0)
        out[side] = {
            "n": int(len(idx)),
            "mean_rel": round(float(np.mean(rel) * 100), 2),
            "win": round(float(win.mean() * 100), 1),
        }
    return out


def _pct_rank(series: pd.Series, value: float) -> float:
    arr = series.to_numpy(dtype=float)
    return float((arr <= value).sum()) / len(arr) * 100.0


def compute_pair(pair: dict, close_map: dict | None = None) -> dict:
    df = _pair_frame(pair, close_map)
    if len(df) < 260:
        raise ValueError(f"样本不足（{len(df)} 天）")

    ratio = df["ratio"]
    current = float(ratio.iloc[-1])
    days = len(df)
    span_years = (df["date"].iloc[-1] - df["date"].iloc[0]).days / 365.25

    roll = ratio.rolling(756, min_periods=252)
    roll_mean = roll.mean()
    roll_std = roll.std()
    roll_low = roll.quantile(0.2)
    roll_high = roll.quantile(0.8)

    fixed_low = pair.get("low")
    fixed_high = pair.get("high")
    if fixed_low is None or fixed_high is None:
        fixed_low = float(ratio.quantile(0.2))
        fixed_high = float(ratio.quantile(0.8))
        threshold_source = "十年分位（参考）"
    else:
        threshold_source = "固定阈值"

    z3 = None
    if pd.notna(roll_mean.iloc[-1]) and pd.notna(roll_std.iloc[-1]) and roll_std.iloc[-1] > 0:
        z3 = float((current - roll_mean.iloc[-1]) / roll_std.iloc[-1])

    t = (df["date"] - df["date"].iloc[0]).dt.days.to_numpy() / 365.25
    slope = float(np.polyfit(t, np.log(ratio.to_numpy()), 1)[0])
    drift = (math.exp(slope) - 1) * 100

    signal = "中性"
    signal_side = "mid"
    if current < fixed_low:
        signal = f"关注 {pair['a']['name']}"
        signal_side = "a"
    elif current > fixed_high:
        signal = f"关注 {pair['b']['name']}"
        signal_side = "b"
    elif pd.notna(roll_low.iloc[-1]) and current < roll_low.iloc[-1]:
        signal = f"关注 {pair['a']['name']}（滚动分位）"
        signal_side = "a"
    elif pd.notna(roll_high.iloc[-1]) and current > roll_high.iloc[-1]:
        signal = f"关注 {pair['b']['name']}（滚动分位）"
        signal_side = "b"

    stats = {h: _forward_stats(df, fixed_low, fixed_high, h) for h in HORIZONS}
    rolling = {h: _rolling_stats(df, h) for h in HORIZONS}

    # 全历史序列供前端拖拽/缩放；默认视图仍由前端截近两年
    series = [
        {"date": d.strftime("%Y-%m-%d"), "ratio": round(float(v), 4)}
        for d, v in zip(df["date"], ratio)
    ]

    return {
        "key": pair["key"],
        "name": pair["name"],
        "theme": pair["theme"],
        "note": pair["note"],
        "a": pair["a"],
        "b": pair["b"],
        "a_value": round(float(df["a"].iloc[-1]), 2),
        "b_value": round(float(df["b"].iloc[-1]), 2),
        "ratio": round(current, 4),
        "date": df["date"].iloc[-1].strftime("%Y-%m-%d"),
        "days": days,
        "span_years": round(span_years, 1),
        "pct": round(_pct_rank(ratio, current), 1),
        "z3": round(z3, 2) if z3 is not None else None,
        "drift": round(drift, 2),
        "fixed_low": round(float(fixed_low), 4),
        "fixed_high": round(float(fixed_high), 4),
        "roll_low": round(float(roll_low.iloc[-1]), 4) if pd.notna(roll_low.iloc[-1]) else None,
        "roll_high": round(float(roll_high.iloc[-1]), 4) if pd.notna(roll_high.iloc[-1]) else None,
        "threshold_source": threshold_source,
        "signal": signal,
        "signal_side": signal_side,
        "stats": stats,
        "rolling": rolling,
        "series": series,
        "history_note": "" if span_years >= 9.5 else "历史不足十年，阈值稳定性偏弱",
    }


def build_report(close_map: dict | None = None) -> dict:
    pairs = []
    errors = []
    for pair in PAIRS:
        try:
            pairs.append(compute_pair(pair, close_map))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{pair['name']}: {exc}")

    as_of = max((p["date"] for p in pairs), default="")
    report = {
        "as_of": as_of,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pairs": pairs,
        "errors": errors,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "ratios.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report
