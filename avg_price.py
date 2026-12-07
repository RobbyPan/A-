# -*- coding: utf-8 -*-
"""东方财富 800005（A股平均股价）日K抓取、周期聚合与趋势摘要。"""

from __future__ import annotations

import math
import os
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import requests

from config import DATA_DIR, REQUEST_RETRIES, REQUEST_TIMEOUT, USER_AGENT
from trading_calendar import latest_trading_day

CODE = "800005"
NAME = "A股平均股价"
SECID = "47.800005"
UT = "fa5fd1943c7b386f172d6893dbfba10b"
CACHE_PATH = DATA_DIR / "raw" / f"{CODE}_kline_day.csv"
QUOTE_PAGE = "https://quote.eastmoney.com/choicezs/47.800005.html"

PERIODS = ("day", "week", "month", "quarter", "year")
PERIOD_LABELS = {
    "day": "日K",
    "week": "周K",
    "month": "月K",
    "quarter": "季K",
    "year": "年K",
}

# 各周期用于趋势判断的均线长度（根K线数）
MA_SPEC = {
    "day": (20, 60, 120),
    "week": (10, 30, 60),
    "month": (6, 12, 24),
    "quarter": (4, 8, 16),
    "year": (3, 5, 10),
}

# push2his 经常中途断开，轮换节点并关掉长连接
KLINE_URLS = (
    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://82.push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://91.push2his.eastmoney.com/api/qt/stock/kline/get",
)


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


def _read_cache() -> pd.DataFrame | None:
    if not CACHE_PATH.exists():
        return None
    try:
        df = pd.read_csv(CACHE_PATH, parse_dates=["date"])
        need = {"date", "open", "high", "low", "close"}
        if not need.issubset(df.columns) or len(df) < 30:
            return None
        return df.sort_values("date").reset_index(drop=True)
    except Exception:
        return None


def _write_cache(df: pd.DataFrame) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, CACHE_PATH)


def _seed_paths() -> list[Path]:
    """开发目录 / 安装旁可能残留的全量种子，便于接口失败时回退上一交易日。"""
    here = Path(__file__).resolve().parent
    return [
        CACHE_PATH,
        here / "seed" / "800005_kline_day.csv",
        here / "data" / "raw" / "800005_kline_day.csv",
    ]


def _read_seed_frame() -> pd.DataFrame | None:
    need = {"date", "open", "high", "low", "close"}
    cache_resolved = CACHE_PATH.resolve()
    for path in _seed_paths():
        try:
            if path.resolve() == cache_resolved or not path.exists():
                continue
        except OSError:
            continue
        try:
            df = pd.read_csv(path, parse_dates=["date"])
            if not need.issubset(df.columns) or len(df) < 30:
                continue
            return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
        except Exception:
            continue
    return None


def _klines_to_frame(klines: list) -> pd.DataFrame:
    rows = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 5:
            continue
        rows.append({
            "date": parts[0],
            "open": float(parts[1]),
            "close": float(parts[2]),
            "high": float(parts[3]),
            "low": float(parts[4]),
            "volume": float(parts[5]) if len(parts) > 5 and parts[5] != "" else None,
            "amount": float(parts[6]) if len(parts) > 6 and parts[6] != "" else None,
        })
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    if len(df) < 30:
        raise ValueError(f"有效K线过少（{len(df)}）")
    return df


def _download_klines(fast: bool = False) -> list:
    """全量日K。限制样本量并轮换节点，降低 RemoteDisconnected。"""
    # 约 40 年日K足够；过大 lmt 易被对端直接掐断。fast=统一刷新失败快回退缓存
    limits = (5000,) if fast else (12000, 8000, 5000)
    urls = KLINE_URLS[:2] if fast else KLINE_URLS
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": QUOTE_PAGE,
        "Accept": "application/json, text/plain, */*",
        "Connection": "close",
    }
    last_err: Exception | None = None
    attempt = 0
    for limit in limits:
        for url in urls:
            attempt += 1
            params = {
                "secid": SECID,
                "ut": UT,
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                "klt": 101,
                "fqt": 0,
                "beg": 0,
                "end": 20500101,
                "lmt": limit,
                "smplmt": limit,
                "_": int(time.time() * 1000),
            }
            try:
                resp = requests.get(url, params=params, headers=headers, timeout=(5, 18))
                resp.raise_for_status()
                payload = resp.json()
                klines = (payload.get("data") or {}).get("klines") or []
                if len(klines) < 30:
                    raise ValueError(f"K线过少（{len(klines)}）")
                return klines
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(0.25 if fast else 0.6 * min(attempt, 4))
    raise RuntimeError(str(last_err) if last_err else "无法获取 800005 日K")


def _cache_covers_latest(df: pd.DataFrame | None) -> bool:
    if df is None or not len(df):
        return False
    latest = pd.Timestamp(df["date"].iloc[-1]).date()
    return latest >= latest_trading_day(date.today())


def fetch_daily(force: bool = False) -> tuple[pd.DataFrame, str, str]:
    """返回 (日K DataFrame, status, error)。status: live / cache。

    页面只读全量缓存；接口失败时回退上一交易日缓存/种子。
    统一刷新时若缓存已覆盖最近交易日则不再打东财（节点易断、重试很慢）。
    """
    cached = _read_cache()
    if cached is None:
        seeded = _read_seed_frame()
        if seeded is not None:
            _write_cache(seeded)
            cached = seeded

    if not force:
        if cached is not None:
            return cached, "cache", ""
        raise RuntimeError("尚无全量缓存，将在统一更新时抓取")

    if _cache_covers_latest(cached):
        return cached, "cache", ""

    last_err = ""
    try:
        df = _klines_to_frame(_download_klines(fast=True))
        _write_cache(df)
        return df, "live", ""
    except Exception as exc:  # noqa: BLE001
        last_err = str(exc)

    if cached is not None:
        return cached, "cache", last_err or "接口失败，使用上一交易日缓存"
    raise RuntimeError(last_err or "无法获取 800005 日K")


def aggregate(df: pd.DataFrame, period: str) -> pd.DataFrame:
    """由日K聚合成周/月/季/年；day 原样返回。"""
    if period not in PERIODS:
        raise ValueError(f"不支持的周期：{period}")
    if period == "day":
        out = df.copy()
    else:
        rule = {"week": "W-FRI", "month": "ME", "quarter": "QE", "year": "YE"}[period]
        idx = df.set_index("date").sort_index()
        grouped = idx.resample(rule).agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
            "amount": "sum",
        })
        # 横轴用该周期内真实最后交易日，避免未收官的期末日期（如 12-31）
        last_dates = idx["close"].resample(rule).apply(
            lambda s: s.index.max() if len(s) else pd.NaT
        )
        grouped = grouped.copy()
        grouped["date"] = last_dates.values
        grouped = grouped.dropna(subset=["open", "high", "low", "close", "date"])
        out = grouped.reset_index(drop=True).sort_values("date").reset_index(drop=True)
    for n in MA_SPEC[period]:
        out[f"ma{n}"] = out["close"].rolling(n, min_periods=n).mean()
    return out.reset_index(drop=True)


def _trend_label(close: float, ma_mid, ma_long) -> str:
    if ma_mid is None or ma_long is None or pd.isna(ma_mid) or pd.isna(ma_long):
        return "数据不足"
    if close >= ma_mid and close >= ma_long:
        return "偏牛"
    if close < ma_mid and close < ma_long:
        return "偏熊"
    return "震荡"


def summarize(df: pd.DataFrame, period: str) -> dict:
    """当前周期最新一根的趋势摘要。"""
    short_n, mid_n, long_n = MA_SPEC[period]
    cur = df.iloc[-1]
    close = float(cur["close"])
    ma_s = cur.get(f"ma{short_n}")
    ma_m = cur.get(f"ma{mid_n}")
    ma_l = cur.get(f"ma{long_n}")

    chg = None
    if len(df) >= 2 and df.iloc[-2]["close"]:
        prev = float(df.iloc[-2]["close"])
        chg = (close / prev - 1.0) * 100.0

    # 历史分位：当前收盘在全样本收盘中的时间分位
    closes = df["close"].to_numpy(dtype=float)
    pct = float((closes <= close).sum()) / len(closes) * 100.0

    # 近一年（或样本内）涨跌
    end = pd.Timestamp(cur["date"])
    year_ago = end - pd.DateOffset(years=1)
    hist = df[df["date"] >= year_ago]
    yoy = None
    if len(hist) >= 2 and float(hist.iloc[0]["close"]):
        yoy = (close / float(hist.iloc[0]["close"]) - 1.0) * 100.0

    trend = _trend_label(
        close,
        None if pd.isna(ma_m) else float(ma_m),
        None if pd.isna(ma_l) else float(ma_l),
    )
    return {
        "period": period,
        "period_label": PERIOD_LABELS[period],
        "date": pd.Timestamp(cur["date"]).strftime("%Y-%m-%d"),
        "close": _num(close, 2),
        "change_pct": _num(chg, 2),
        "yoy_pct": _num(yoy, 2),
        "pct": _num(pct, 1),
        "trend": trend,
        "ma_short": _num(ma_s, 2),
        "ma_mid": _num(ma_m, 2),
        "ma_long": _num(ma_l, 2),
        "ma_short_n": short_n,
        "ma_mid_n": mid_n,
        "ma_long_n": long_n,
        "bars": int(len(df)),
        "start": pd.Timestamp(df.iloc[0]["date"]).strftime("%Y-%m-%d"),
        "end": pd.Timestamp(df.iloc[-1]["date"]).strftime("%Y-%m-%d"),
    }


def to_chart_payload(df: pd.DataFrame, period: str) -> dict:
    short_n, mid_n, long_n = MA_SPEC[period]
    dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in df["date"]]

    def ma_series(n: int):
        col = f"ma{n}"
        return [None if pd.isna(v) else round(float(v), 2) for v in df[col]]

    return {
        "code": CODE,
        "name": NAME,
        "period": period,
        "period_label": PERIOD_LABELS[period],
        "dates": dates,
        "ohlc": [
            [
                round(float(o), 2),
                round(float(c), 2),
                round(float(l), 2),
                round(float(h), 2),
            ]
            for o, c, l, h in zip(df["open"], df["close"], df["low"], df["high"])
        ],
        "volumes": [
            None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
            for v in df.get("volume", [None] * len(df))
        ],
        "ma": {
            str(short_n): ma_series(short_n),
            str(mid_n): ma_series(mid_n),
            str(long_n): ma_series(long_n),
        },
        "ma_ns": [short_n, mid_n, long_n],
        "summary": summarize(df, period),
    }


def build_payload(period: str = "day", force: bool = False) -> dict:
    period = period if period in PERIODS else "day"
    daily, status, err = fetch_daily(force=force)
    frame = aggregate(daily, period)
    payload = to_chart_payload(frame, period)
    payload["source_status"] = status
    payload["source_error"] = err
    payload["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    payload["periods"] = [
        {"key": k, "label": PERIOD_LABELS[k]} for k in PERIODS
    ]
    return payload


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口：由 update.run_update / POST /api/refresh 调用。"""
    df, status, err = fetch_daily(force=True)
    latest = ""
    if len(df):
        latest = pd.Timestamp(df["date"].iloc[-1]).strftime("%Y-%m-%d")
    note = {
        "ok": status == "live" or not err,
        "status": status,
        "rows": int(len(df)),
        "latest": latest,
        "error": err or "",
    }
    if not quiet:
        extra = f"（{err}）" if err else ""
        print(f"[全量] 平均股价 {status} {len(df)} 根，最新 {latest}{extra}")
    return note
