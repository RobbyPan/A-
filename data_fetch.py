# -*- coding: utf-8 -*-
"""数据抓取与本地缓存。

优先用韭圈儿 index-data 一次拉齐 PE/PB/收盘（可覆盖近二十年+）；
失败时回退旧 history 接口，再失败则用本地 CSV。
"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from config import (
    API_BASE,
    DATA_DIR,
    HISTORY_YEARS,
    REFERER,
    REQUEST_INTERVAL,
    REQUEST_RETRIES,
    REQUEST_TIMEOUT,
    USER_AGENT,
    WINDOW_YEARS,
)

RAW_DIR = DATA_DIR / "raw"
# 长历史估值：一次返回日期/收盘/pe/pb/roe
INDEX_DATA_URL = "https://pre.jiucaishuo.com/v4/open-ai/index-data"

_session = requests.Session()
_session.headers.update({
    "User-Agent": USER_AGENT,
    "Referer": REFERER,
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://funddb.cn",
})


def _cache_path(code: str, metric: str) -> Path:
    return RAW_DIR / f"{code}_{metric}.csv"


def _read_cache(code: str, metric: str) -> pd.DataFrame | None:
    path = _cache_path(code, metric)
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path, parse_dates=["date"])
        if metric not in df.columns or len(df) < 10:
            return None
        return df
    except Exception:
        return None


def _write_cache(df: pd.DataFrame, code: str, metric: str) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(code, metric)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, path)


def _fetch_start_iso() -> str:
    """为计算近十年分位 + 近二十年轨迹，多取 WINDOW_YEARS 缓冲。"""
    years = max(HISTORY_YEARS + WINDOW_YEARS, HISTORY_YEARS, 20)
    return (date.today() - timedelta(days=int(365.25 * years))).isoformat()


def _parse_index_table(rows: list) -> pd.DataFrame:
    if not rows or len(rows) < 2:
        raise ValueError("index-data 返回为空")
    header = [str(x).strip().lower() for x in rows[0]]
    # 表头可能是中文：日期 / 收盘价 / pe / pb / roe
    colmap = {}
    for i, name in enumerate(header):
        if name in ("日期", "date"):
            colmap["date"] = i
        elif name in ("收盘价", "close", "收盘"):
            colmap["close"] = i
        elif name == "pe":
            colmap["pe"] = i
        elif name == "pb":
            colmap["pb"] = i
    if "date" not in colmap or "pe" not in colmap or "pb" not in colmap:
        raise ValueError(f"index-data 表头缺少字段：{rows[0]}")

    records = []
    for row in rows[1:]:
        if not row or len(row) <= max(colmap.values()):
            continue
        records.append({
            "date": row[colmap["date"]],
            "close": row[colmap["close"]] if "close" in colmap else None,
            "pe": row[colmap["pe"]],
            "pb": row[colmap["pb"]],
        })
    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ("pe", "pb", "close"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = (
        df.dropna(subset=["date", "pe", "pb"])
        .sort_values("date")
        .drop_duplicates("date")
        .reset_index(drop=True)
    )
    if len(df) < 10:
        raise ValueError("清洗后样本过少")
    return df


def fetch_index_bundle(code: str, start: str | None = None):
    """一次抓取 PE+PB+收盘。

    返回 (pe_df, pb_df, status, error)
    pe_df 列：date, pe, close；pb_df 列：date, pb, close
    """
    start = start or _fetch_start_iso()
    last_err: Exception | None = None

    for attempt in range(REQUEST_RETRIES):
        try:
            resp = _session.post(
                INDEX_DATA_URL,
                json={"code": code, "start_time": start},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            payload = resp.json()
            data = payload.get("data") or []
            if not data:
                raise ValueError(
                    payload.get("message") or f"index-data 失败：{payload.get('code')}"
                )
            df = _parse_index_table(data)
            pe_df = df[["date", "pe", "close"]].copy()
            pb_df = df[["date", "pb", "close"]].copy()
            _write_cache(pe_df, code, "pe")
            _write_cache(pb_df, code, "pb")
            # 并行刷新时缩短间隔；串行路径仍有限流效果
            time.sleep(max(0.08, REQUEST_INTERVAL * 0.35))
            return pe_df, pb_df, "live", None
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.6 * (attempt + 1))

    # 回退：旧接口各抓一次
    try:
        pe_df, pe_status, pe_err = _fetch_series_legacy(code, "pe")
        pb_df, pb_status, pb_err = _fetch_series_legacy(code, "pb")
        status = "cache" if "cache" in (pe_status, pb_status) else "live"
        err = "；".join(x for x in (str(last_err) if last_err else "", pe_err or "", pb_err or "") if x)
        return pe_df, pb_df, status, err or None
    except Exception as exc:  # noqa: BLE001
        pe_cached = _read_cache(code, "pe")
        pb_cached = _read_cache(code, "pb")
        if pe_cached is not None and pb_cached is not None:
            return pe_cached, pb_cached, "cache", str(last_err or exc)
        raise RuntimeError(f"{code} 抓取失败且无本地缓存: {last_err or exc}") from exc


def _fetch_series_legacy(code: str, metric: str, years: int | None = None):
    """旧 funddb history 接口（约近十年）。"""
    years = years or max(WINDOW_YEARS, HISTORY_YEARS)
    last_err: Exception | None = None
    for attempt in range(REQUEST_RETRIES):
        try:
            resp = _session.get(
                f"{API_BASE}/index-valuation/history",
                params={"code": code, "metric": metric, "years2": years},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            payload = resp.json()
            series = payload.get("series") or []
            if len(series) < 10:
                raise ValueError(f"返回样本过少（{len(series)} 条）")

            df = pd.DataFrame(series)
            if "date" not in df.columns or "value" not in df.columns:
                raise ValueError("返回字段缺失 date/value")

            df = df.rename(columns={"value": metric})
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df[metric] = pd.to_numeric(df[metric], errors="coerce")
            if "close" not in df.columns:
                df["close"] = pd.NA
            df["close"] = pd.to_numeric(df["close"], errors="coerce")
            df = (
                df[["date", metric, "close"]]
                .dropna(subset=["date", metric])
                .sort_values("date")
                .drop_duplicates("date")
                .reset_index(drop=True)
            )
            if len(df) < 10:
                raise ValueError("清洗后样本过少")
            _write_cache(df, code, metric)
            time.sleep(REQUEST_INTERVAL)
            return df, "live", None
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(1.2 * (attempt + 1))

    cached = _read_cache(code, metric)
    if cached is not None:
        return cached, "cache", str(last_err)
    raise RuntimeError(f"{code} {metric} 抓取失败且无本地缓存: {last_err}")


def fetch_series(code: str, metric: str, years: int = WINDOW_YEARS):
    """兼容旧调用：优先走长历史 bundle，再取 pe 或 pb 单边。"""
    if metric not in ("pe", "pb"):
        raise ValueError(f"不支持的指标：{metric}")
    try:
        pe_df, pb_df, status, err = fetch_index_bundle(code)
        return (pe_df if metric == "pe" else pb_df), status, err
    except Exception:
        return _fetch_series_legacy(code, metric, years=max(years, HISTORY_YEARS))
