# -*- coding: utf-8 -*-
"""日历题材的历史窗口验证：把「置信度」从人工判断变成数据统计。

方法（刻意保持朴素，避免过拟合）：
1. 对每个题材的代表个股，取近约 5 年日K（新浪，日频收盘）。
2. 按月聚合：每个自然月的月度收益（月末收盘 / 上月末收盘 - 1）。
3. 题材级统计：
   - **窗口内**：题材 `months` 覆盖的那些月份的全部「股票-月」样本
   - **窗口外**：其余月份样本（作为对照基准）
   - win_rate = 窗口内收益 > 0 的比例
   - edge = 窗口内均值收益 - 窗口外均值收益（超额，衡量该窗口是否真有季节性）
4. 由此给出数据驱动的 `grade`：
   - A（强）：edge ≥ 2.0pct 且 win_rate ≥ 60%，样本 ≥ 24 个股票-月
   - B（中）：edge ≥ 0.5pct 且 win_rate ≥ 55%
   - C（弱）：edge > 0 或 win_rate ≥ 50%
   - D（无）：edge ≤ 0 或样本过少

刻意不做的：不做「剔除牛市」的分层、不做显著性检验——样本只有约 5 年 × 十几只，
统计功效本来就不足；用朴素的胜率+超额，配合页面上明写「样本量与局限」，比假装严谨更好。
"""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from config import DATA_DIR, REQUEST_TIMEOUT, USER_AGENT

KL_DIR = DATA_DIR / "raw" / "calendar_themes" / "kline"
BT_CACHE = DATA_DIR / "raw" / "calendar_themes" / "backtest.json"

SINA_KLINE_URL = (
    "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
)
DATALEN = 1300  # 约 5 年交易日
MIN_SAMPLES = 24  # 至少这么多个「股票-月」样本才出结论
CACHE_DAYS = 3  # 日K 缓存有效期（天）
SCHEMA = 2  # 输出结构版本：加字段时递增，让上层判断是否需要重算


def _market_prefix(code: str) -> str:
    code = str(code).zfill(6)
    return "sh" if code[0] in "569" else "sz"


def _kline_path(code: str) -> Path:
    return KL_DIR / f"{str(code).zfill(6)}.csv"


def _read_kline(code: str) -> pd.DataFrame | None:
    path = _kline_path(code)
    if not path.exists():
        return None
    try:
        if (time.time() - path.stat().st_mtime) > CACHE_DAYS * 86400:
            return None
        df = pd.read_csv(path, parse_dates=["date"])
        if len(df) < 60 or not {"date", "close"}.issubset(df.columns):
            return None
        return df.sort_values("date").reset_index(drop=True)
    except Exception:  # noqa: BLE001
        return None


def _write_kline(code: str, df: pd.DataFrame) -> None:
    KL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _kline_path(code)
    df.sort_values("date").to_csv(tmp, index=False, encoding="utf-8")


def _fetch_kline(code: str) -> pd.DataFrame:
    sym = _market_prefix(code) + str(code).zfill(6)
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(
                SINA_KLINE_URL,
                params={"symbol": sym, "scale": 240, "ma": "no", "datalen": DATALEN},
                headers={"Referer": "https://finance.sina.com.cn/", "User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list) or len(rows) < 60:
                raise ValueError(f"{sym} 日K不足({0 if not isinstance(rows, list) else len(rows)})")
            df = pd.DataFrame([
                {"date": str(x["day"])[:10], "close": float(x["close"])}
                for x in rows
            ])
            df["date"] = pd.to_datetime(df["date"])
            return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(str(last_err) if last_err else f"{code} 日K拉取失败")


def period_changes(df: pd.DataFrame, periods: tuple[int, ...] = (5, 10, 30)) -> dict[int, float | None]:
    """近 N 个交易日的涨跌幅（%），基于最新收盘对比 N 个交易日前的收盘。

    用「交易日」而不是自然日：股民说的「5日涨跌」就是最近 5 根日K。
    """
    out: dict[int, float | None] = {p: None for p in periods}
    if df is None or not len(df) or "close" not in df.columns:
        return out
    closes = df.sort_values("date")["close"].tolist()
    last = closes[-1]
    for p in periods:
        if len(closes) > p:
            base = closes[-1 - p]
            try:
                if base and float(base) > 0:
                    out[p] = round((float(last) / float(base) - 1.0) * 100.0, 2)
            except (TypeError, ValueError):
                out[p] = None
    return out


def attach_period_changes(stocks: list[dict], klines: dict[str, pd.DataFrame]) -> None:
    """就地给个股补 5/10/30 日涨跌幅。"""
    for s in stocks:
        code = str(s.get("code")).zfill(6)
        chg = period_changes(klines.get(code))
        s["chg_5d"] = chg.get(5)
        s["chg_10d"] = chg.get(10)
        s["chg_30d"] = chg.get(30)


def load_klines(codes: list[str], force: bool = False) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """批量取日K：优先磁盘缓存，缺失/过期再拉（并行 6 路）。"""
    out: dict[str, pd.DataFrame] = {}
    errors: list[str] = []
    todo: list[str] = []
    for code in codes:
        c = str(code).zfill(6)
        if not force:
            cached = _read_kline(c)
            if cached is not None:
                out[c] = cached
                continue
        todo.append(c)
    if not todo:
        return out, errors

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_fetch_kline, c): c for c in todo}
        for fut in as_completed(futs):
            code = futs[fut]
            try:
                df = fut.result()
                out[code] = df
                try:
                    _write_kline(code, df)
                except OSError:
                    pass
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{code}:{exc}")
    return out, errors


def monthly_returns(df: pd.DataFrame) -> pd.Series:
    """每自然月的月度收益（%），index 为 Period('M')。

    接受任意粒度的收盘序列（日频实盘数据，或测试里按月造的样本）：
    先按月末取最后一个收盘价，再算环比。
    """
    if df is None or len(df) < 13 or not {"date", "close"}.issubset(df.columns):
        return pd.Series(dtype=float)
    s = df.sort_values("date").set_index("date")["close"]
    me = s.resample("ME").last().dropna()
    if len(me) < 13:  # 至少 13 个月末才能算出 12 个收益
        return pd.Series(dtype=float)
    rets = me.pct_change().dropna() * 100.0
    rets.index = rets.index.to_period("M")
    return rets


def _stats(values: list[float]) -> dict:
    n = len(values)
    if not n:
        return {"n": 0, "avg": None, "win_rate": None, "median": None}
    s = pd.Series(values)
    return {
        "n": n,
        "avg": round(float(s.mean()), 2),
        "median": round(float(s.median()), 2),
        "win_rate": round(float((s > 0).mean() * 100.0), 1),
    }


def theme_backtest(theme: dict, klines: dict[str, pd.DataFrame]) -> dict:
    """单题材：按「窗口内 vs 窗口外」统计月度收益。

    额外给出**弹性票口径**：只统计 role=弹性 的股票。
    原因：很多题材的炒作对象是小市值弹性票，而龙头/中军是大白马——
    混在一起算会把真实题材效应稀释掉（电力、农业就是典型：窗口内大白马跑输平时）。
    """
    months = set(theme.get("months") or [])
    in_vals: list[float] = []
    out_vals: list[float] = []
    per_month: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    used_codes: list[str] = []

    # 弹性票口径单独累计
    e_in: list[float] = []
    e_out: list[float] = []
    e_codes: list[str] = []

    for s in theme.get("stocks") or []:
        code = str(s.get("code")).zfill(6)
        df = klines.get(code)
        if df is None:
            continue
        rets = monthly_returns(df)
        if not len(rets):
            continue
        used_codes.append(code)
        is_elastic = (s.get("role") or "") == "弹性"
        if is_elastic:
            e_codes.append(code)
        for period, val in rets.items():
            if val is None or (isinstance(val, float) and math.isnan(val)):
                continue
            v = float(val)
            per_month[period.month].append(v)
            if period.month in months:
                in_vals.append(v)
                if is_elastic:
                    e_in.append(v)
            else:
                out_vals.append(v)
                if is_elastic:
                    e_out.append(v)

    st_in = _stats(in_vals)
    st_out = _stats(out_vals)
    edge = None
    if st_in["avg"] is not None and st_out["avg"] is not None:
        edge = round(st_in["avg"] - st_out["avg"], 2)

    grade, grade_note = _grade(st_in, st_out, edge)

    # 弹性票口径
    es_in = _stats(e_in)
    es_out = _stats(e_out)
    e_edge = None
    if es_in["avg"] is not None and es_out["avg"] is not None:
        e_edge = round(es_in["avg"] - es_out["avg"], 2)
    e_grade, e_note = _grade(es_in, es_out, e_edge)
    # 弹性票常常只有 1-3 只，说明「代表股太少，结论不成立」而不是「没有季节性」
    if len(e_codes) < 2:
        e_note = "弹性票仅 1 只，不足以代表题材"

    month_rows = []
    for m in range(1, 13):
        st = _stats(per_month.get(m, []))
        month_rows.append({
            "month": m,
            "in_window": m in months,
            "n": st["n"],
            "avg": st["avg"],
            "win_rate": st["win_rate"],
        })

    return {
        "key": theme.get("key"),
        "n_stocks": len(used_codes),
        "in_window": st_in,
        "outside": st_out,
        "edge": edge,
        "grade": grade,
        "grade_note": grade_note,
        "elastic": {
            "n_stocks": len(e_codes),
            "codes": e_codes,
            "in_window": es_in,
            "outside": es_out,
            "edge": e_edge,
            "grade": e_grade,
            "grade_note": e_note,
        },
        "months": month_rows,
        "span": _span(klines, used_codes),
    }


def _span(klines: dict[str, pd.DataFrame], codes: list[str]) -> dict:
    starts, ends = [], []
    for c in codes:
        df = klines.get(c)
        if df is None or not len(df):
            continue
        starts.append(str(df["date"].iloc[0].date()))
        ends.append(str(df["date"].iloc[-1].date()))
    if not starts:
        return {"start": None, "end": None}
    return {"start": min(starts), "end": max(ends)}


def _grade(st_in: dict, st_out: dict, edge: float | None) -> tuple[str, str]:
    """数据驱动评级。样本不足一律 D，避免小样本误判。

    注意：这是「持有代表股在窗口内的月度收益」，不是「题材必然上涨」。
    很多题材（如军工、影视）表现为「窗口内小幅正收益但波动极大」，胜率不会高——
    所以 A 档要求 win_rate ≥ 60%，避免把「赚平均亏波动」的东西评成 A。
    """
    n = st_in.get("n") or 0
    wr = st_in.get("win_rate")
    avg_in = st_in.get("avg")
    if n < MIN_SAMPLES or wr is None or avg_in is None:
        return "D", f"样本不足（{n}/{MIN_SAMPLES}）"
    if edge is None:
        return "D", "缺少对照样本"
    # 窗口内自身必须是正收益，否则「超额」没意义
    if avg_in <= 0:
        return "D", "窗口内平均为负"
    if edge >= 2.0 and wr >= 60.0:
        return "A", "窗口显著优于平时"
    if edge >= 1.0 and wr >= 50.0:
        return "B", "窗口优于平时"
    if edge > 0 and wr >= 45.0:
        return "C", "优势有限"
    return "D", "未见季节性"


def build(theme_payload: dict, force: bool = False) -> dict:
    """对 calendar_themes 的 payload 里所有题材做回测，返回 {key: result}。

    顺带把 5/10/30 日涨跌幅写回各题材的个股（复用同一份日K，不额外请求）。
    """
    themes = theme_payload.get("themes") or []
    codes: list[str] = []
    for t in themes:
        for s in t.get("stocks") or []:
            codes.append(str(s.get("code")).zfill(6))
    klines, errors = load_klines(sorted(set(codes)), force=force)

    # 复用日K，给个股补多周期涨跌
    for t in themes:
        try:
            attach_period_changes(t.get("stocks") or [], klines)
        except Exception:  # noqa: BLE001
            pass

    results: dict[str, dict] = {}
    for t in themes:
        try:
            results[t.get("key") or ""] = theme_backtest(t, klines)
        except Exception as exc:  # noqa: BLE001
            results[t.get("key") or ""] = {
                "key": t.get("key"), "grade": "D", "grade_note": f"回测失败:{exc}",
                "n_stocks": 0, "in_window": {"n": 0, "avg": None, "win_rate": None},
                "outside": {"n": 0, "avg": None, "win_rate": None},
                "edge": None, "months": [], "span": {"start": None, "end": None},
                "elastic": {"n_stocks": 0, "in_window": {"n": 0, "avg": None, "win_rate": None},
                            "outside": {"n": 0, "avg": None, "win_rate": None},
                            "edge": None, "grade": "D", "grade_note": "回测失败"},
            }
    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "window_years": round(DATALEN / 244, 1),
        "min_samples": MIN_SAMPLES,
        "results": results,
        "errors": errors[:10],
    }
    _save(payload)
    return payload


def _save(payload: dict) -> None:
    BT_CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = BT_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(BT_CACHE)


def load_cached() -> dict | None:
    if not BT_CACHE.exists():
        return None
    try:
        data = json.loads(BT_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None