# -*- coding: utf-8 -*-
"""ETF 流通规模 / 累计净申购估算：季报份额披露 + 日频净值拼日频曲线。"""

from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime
from html import unescape
from pathlib import Path

import pandas as pd
import requests

from config import DATA_DIR, USER_AGENT
from guojia_dui import ETF_BASKET, _basket_item, _read_day_kline_cache

CACHE_DIR = DATA_DIR / "raw" / "etf_scale"
FULL_DIR = DATA_DIR / "full"
PAYLOAD_CACHE = FULL_DIR / "etf_scale.json"

GMBD_URL = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx"
NAV_URL = "https://api.fund.eastmoney.com/f10/lsjz"
DEFAULT_CODE = "159915"


def _headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Referer": "https://fundf10.eastmoney.com/",
        "Accept": "*/*",
    }


def _num(value, digits: int | None = 2):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        value = value.replace(",", "").replace("%", "").strip()
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits) if digits is not None else f


def _gmbd_path(code: str) -> Path:
    return CACHE_DIR / f"{str(code).zfill(6)}_gmbd.csv"


def _nav_path(code: str) -> Path:
    return CACHE_DIR / f"{str(code).zfill(6)}_nav.csv"


def _series_path(code: str) -> Path:
    return CACHE_DIR / f"{str(code).zfill(6)}_series.csv"


def fetch_gmbd(code: str, force: bool = False) -> pd.DataFrame:
    """基金规模变动表：期间申购/赎回、期末份额、期末净资产（多为季报）。"""
    code = str(code).zfill(6)
    path = _gmbd_path(code)
    if path.exists() and not force:
        try:
            df = pd.read_csv(path, parse_dates=["date"])
            if len(df) >= 3:
                return df.sort_values("date").reset_index(drop=True)
        except Exception:
            pass

    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(
                GMBD_URL,
                params={"type": "gmbd", "code": code, "page": 1, "per": 200},
                headers=_headers(),
                timeout=(8, 25),
            )
            resp.raise_for_status()
            text = resp.content.decode("utf-8", "replace")
            rows = []
            for tr in re.findall(r"<tr>(.*?)</tr>", text, flags=re.S):
                cols = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)
                cols = [re.sub(r"<[^>]+>", "", unescape(c)).strip() for c in cols]
                if len(cols) < 5:
                    continue
                date = cols[0]
                if not re.match(r"\d{4}-\d{2}-\d{2}", date):
                    continue
                rows.append({
                    "date": date,
                    "subscribe_yi": _num(cols[1], 4),   # 期间申购（亿份）
                    "redeem_yi": _num(cols[2], 4),      # 期间赎回（亿份）
                    "shares_yi": _num(cols[3], 4),      # 期末总份额（亿份）
                    "nav_asset_yi": _num(cols[4], 4),   # 期末净资产（亿元）
                    "nav_chg_pct": _num(cols[5], 2) if len(cols) > 5 else None,
                })
            if len(rows) < 3:
                raise ValueError(f"规模变动过少（{len(rows)}）")
            df = pd.DataFrame(rows)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.dropna(subset=["date", "shares_yi"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            df.to_csv(tmp, index=False, encoding="utf-8")
            os.replace(tmp, path)
            return df
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.4 * (attempt + 1))
    if path.exists():
        return pd.read_csv(path, parse_dates=["date"])
    raise RuntimeError(str(last_err) if last_err else f"{code} 规模变动拉取失败")


# 统一刷新只补最近 1 页（约 20 个交易日），与本地长历史合并；无缓存时仍拉满 pages
NAV_REFRESH_PAGES = 1


def _read_nav_cache(code: str) -> pd.DataFrame | None:
    path = _nav_path(code)
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path, parse_dates=["date"])
        if len(df) >= 60 and "nav" in df.columns:
            return df.sort_values("date").reset_index(drop=True)
    except Exception:
        return None
    return None


def _merge_nav(cached: pd.DataFrame, fresh: pd.DataFrame) -> pd.DataFrame:
    """新页覆盖同日，保留缓存里更早的历史。"""
    df = pd.concat([cached, fresh], ignore_index=True)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    return (
        df.dropna(subset=["date", "nav"])
        .sort_values("date")
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )


def _write_nav_cache(df: pd.DataFrame, code: str) -> None:
    path = _nav_path(code)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, path)


def _download_nav_pages(code: str, pages: int) -> tuple[pd.DataFrame, str]:
    rows: list[dict] = []
    last_err = ""
    for page in range(1, pages + 1):
        try:
            resp = requests.get(
                NAV_URL,
                params={"fundCode": code, "pageIndex": page, "pageSize": 20},
                headers=_headers(),
                timeout=(8, 20),
            )
            resp.raise_for_status()
            chunk = ((resp.json().get("Data") or {}).get("LSJZList")) or []
            if not chunk:
                break
            for item in chunk:
                rows.append({
                    "date": item.get("FSRQ"),
                    "nav": _num(item.get("DWJZ"), 4),
                    "acc_nav": _num(item.get("LJJZ"), 4),
                    "change_pct": _num(item.get("JZZZL"), 2),
                })
            if len(chunk) < 20:
                break
            time.sleep(0.12)
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            time.sleep(0.35)
            if page == 1:
                continue
            break
    df = pd.DataFrame(rows)
    if len(df):
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date", "nav"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    return df, last_err


def fetch_nav_history(
    code: str,
    force: bool = False,
    pages: int = 40,
    head_pages: int = 0,
) -> pd.DataFrame:
    """日频单位净值。

    head_pages>0 且本地已有长历史时，只拉最近若干页并合并，避免每次刷新打满全部页。
    """
    code = str(code).zfill(6)
    cached = _read_nav_cache(code)
    if cached is not None and not force and head_pages <= 0:
        return cached

    use_head = head_pages > 0 and cached is not None
    fetch_n = head_pages if use_head else pages
    fresh, last_err = _download_nav_pages(code, fetch_n)
    if len(fresh) < 1 or (not use_head and len(fresh) < 20):
        if cached is not None:
            return cached
        raise RuntimeError(last_err or f"{code} 净值拉取失败")

    df = _merge_nav(cached, fresh) if use_head else fresh
    _write_nav_cache(df, code)
    return df


def build_series(code: str, force: bool = False, head_pages: int = 0) -> pd.DataFrame:
    """
    日频拼表：
    - scale_yuan: 流通规模估算 = 份额(亿份前向填充)×1e8 × 单位净值
    - mkt_yuan: 流通市值估算 = 份额×二级市场收盘（有日K时）
    - cum_flow_yuan: 累计净申购估算（季报期间申购−赎回，按期末净值折算后累加）
    """
    code = str(code).zfill(6)
    path = _series_path(code)
    if path.exists() and not force and head_pages <= 0:
        try:
            cached = pd.read_csv(path, parse_dates=["date"])
            if len(cached) >= 60:
                return cached.sort_values("date").reset_index(drop=True)
        except Exception:
            pass

    # 季报份额变动低频：增量刷新复用本地 gmbd；净值只补最近几页
    gmbd = fetch_gmbd(code, force=force)
    nav = fetch_nav_history(code, force=force, head_pages=0 if force else head_pages)
    day = _read_day_kline_cache(code)

    share = gmbd[["date", "shares_yi"]].dropna().sort_values("date")
    merged = nav.merge(share, on="date", how="left").sort_values("date")
    merged["shares_yi"] = merged["shares_yi"].ffill()
    # 净值早于首条份额披露的部分丢掉，避免空份额
    merged = merged.dropna(subset=["shares_yi", "nav"]).reset_index(drop=True)
    merged["scale_yuan"] = merged["shares_yi"] * 1e8 * merged["nav"]

    if day is not None and len(day):
        closes = day[["date", "close"]].copy()
        closes["date"] = pd.to_datetime(closes["date"], errors="coerce")
        merged = merged.merge(closes, on="date", how="left")
        merged["mkt_yuan"] = merged["shares_yi"] * 1e8 * merged["close"]
    else:
        merged["close"] = None
        merged["mkt_yuan"] = None

    # 累计净申购：各报告期 (申购-赎回)亿份 × 期末单位净值 ≈ 净流入金额
    flow_rows = []
    g2 = gmbd.dropna(subset=["date"]).sort_values("date")
    cum = 0.0
    for _, row in g2.iterrows():
        sg = row.get("subscribe_yi")
        sh = row.get("redeem_yi")
        shares = row.get("shares_yi")
        asset = row.get("nav_asset_yi")
        if pd.notna(sg) and pd.notna(sh) and pd.notna(shares) and pd.notna(asset) and float(shares) > 0:
            unit_nav = float(asset) / float(shares)  # 元/份
            delta = (float(sg) - float(sh)) * unit_nav * 1e8  # 元
            if math.isfinite(delta):
                cum += delta
        flow_rows.append({"date": row["date"], "cum_flow_yuan": cum})
    flow = pd.DataFrame(flow_rows)
    if len(flow):
        merged = merged.merge(flow, on="date", how="left")
        merged["cum_flow_yuan"] = merged["cum_flow_yuan"].ffill().fillna(0.0)
    else:
        merged["cum_flow_yuan"] = 0.0

    out = merged[[
        "date", "nav", "close", "shares_yi", "scale_yuan", "mkt_yuan", "cum_flow_yuan"
    ]].copy()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    out.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, path)
    return out


def _payload_for_code(code: str, force: bool = False, head_pages: int = 0) -> dict:
    item = _basket_item(code) or {
        "code": str(code).zfill(6),
        "name": str(code).zfill(6),
        "index": "",
        "market": "sz" if str(code).startswith(("0", "1", "3")) else "sh",
        "core": False,
    }
    series = build_series(item["code"], force=force, head_pages=head_pages)
    gmbd = fetch_gmbd(item["code"], force=False)
    dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in series["date"]]

    def _arr(col: str):
        vals = []
        for v in series[col]:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                vals.append(None)
            else:
                vals.append(round(float(v), 2))
        return vals

    disclosures = []
    for _, row in gmbd.sort_values("date", ascending=False).head(24).iterrows():
        disclosures.append({
            "date": pd.Timestamp(row["date"]).strftime("%Y-%m-%d"),
            "subscribe_yi": _num(row.get("subscribe_yi"), 2),
            "redeem_yi": _num(row.get("redeem_yi"), 2),
            "shares_yi": _num(row.get("shares_yi"), 2),
            "nav_asset_yi": _num(row.get("nav_asset_yi"), 2),
            "nav_chg_pct": _num(row.get("nav_chg_pct"), 2),
        })

    last = series.iloc[-1]
    return {
        "code": item["code"],
        "name": item["name"],
        "index": item.get("index") or "",
        "dates": dates,
        "scale_yuan": _arr("scale_yuan"),
        "mkt_yuan": _arr("mkt_yuan"),
        "cum_flow_yuan": _arr("cum_flow_yuan"),
        "nav": [None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), 4) for v in series["nav"]],
        "shares_yi": [None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), 4) for v in series["shares_yi"]],
        "disclosures": disclosures,
        "summary": {
            "date": pd.Timestamp(last["date"]).strftime("%Y-%m-%d"),
            "scale_yi": _num(float(last["scale_yuan"]) / 1e8, 2) if pd.notna(last["scale_yuan"]) else None,
            "mkt_yi": _num(float(last["mkt_yuan"]) / 1e8, 2) if pd.notna(last.get("mkt_yuan")) else None,
            "cum_flow_yi": _num(float(last["cum_flow_yuan"]) / 1e8, 2) if pd.notna(last["cum_flow_yuan"]) else None,
            "shares_yi": _num(last.get("shares_yi"), 2),
            "nav": _num(last.get("nav"), 4),
            "bars": len(series),
        },
    }


def build_payload(code: str = DEFAULT_CODE, force: bool = False, head_pages: int = 0) -> dict:
    code = str(code or DEFAULT_CODE).zfill(6)
    one = _payload_for_code(code, force=force, head_pages=head_pages)
    return {
        **one,
        "basket": [
            {"code": it["code"], "name": it["name"], "index": it["index"], "core": bool(it["core"])}
            for it in ETF_BASKET
        ],
        "default_code": code if any(it["code"] == code for it in ETF_BASKET) else DEFAULT_CODE,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source_note": "规模=份额(季报前向填充)×单位净值；累计净申购按季报申购−赎回×期末单位净值累加；有日K时另绘流通市值=份额×收盘价。",
    }


def save_payload_cache(payload: dict) -> None:
    FULL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PAYLOAD_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, PAYLOAD_CACHE)


def load_payload_cache() -> dict | None:
    if not PAYLOAD_CACHE.exists():
        return None
    try:
        return json.loads(PAYLOAD_CACHE.read_text(encoding="utf-8"))
    except Exception:
        return None


def prefetch_etf_scales(
    force: bool = False,
    limit: int | None = None,
    head_pages: int = 0,
) -> dict:
    """统一更新时预拉观察池规模曲线。head_pages>0 时只补最近净值页。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    ok = 0
    errors: list[str] = []
    items = list(ETF_BASKET[:limit] if limit else ETF_BASKET)
    if not any(it["code"] == DEFAULT_CODE for it in items):
        extra = next((it for it in ETF_BASKET if it["code"] == DEFAULT_CODE), None)
        if extra:
            items.append(extra)
    last_payload = None

    def _one(item: dict) -> dict:
        return build_payload(item["code"], force=force, head_pages=head_pages)

    workers = min(4, max(1, len(items)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_one, it): it for it in items}
        for fut in as_completed(futs):
            item = futs[fut]
            try:
                last_payload = fut.result()
                ok += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{item['code']}:{exc}")
    # 缓存默认标的页，便于首屏秒开（上面已增量写过序列，这里只读缓存）
    try:
        payload = build_payload(DEFAULT_CODE, force=False)
        save_payload_cache(payload)
    except Exception as exc:  # noqa: BLE001
        if last_payload:
            save_payload_cache(last_payload)
        errors.append(f"cache:{exc}")
    return {"ok": ok, "total": len(items), "errors": errors[:8], "head_pages": head_pages}


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口：由 update.run_update / POST /api/refresh 调用。"""
    # 有本地净值时只补最近几页；无缓存的标的仍拉满，保证曲线完整
    started = time.perf_counter()
    scale_note = prefetch_etf_scales(force=False, limit=6, head_pages=NAV_REFRESH_PAGES)
    elapsed = time.perf_counter() - started
    note = {
        "ok": True,
        "scale_ok": scale_note.get("ok"),
        "scale_total": scale_note.get("total"),
        "head_pages": scale_note.get("head_pages"),
        "seconds": round(elapsed, 2),
        "error": "；".join(scale_note.get("errors") or []),
    }
    if not quiet:
        print(
            f"[全量] ETF规模 {scale_note.get('ok')}/{scale_note.get('total')} "
            f"增量{NAV_REFRESH_PAGES}页 {elapsed:.1f}s"
        )
    return note
