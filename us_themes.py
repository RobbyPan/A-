# -*- coding: utf-8 -*-
"""美股主题收盘涨跌：用流动性较好的 ETF 代理产业/风格，日频（收盘后）更新。"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests

from config import DATA_DIR, REQUEST_TIMEOUT, USER_AGENT

FULL_DIR = DATA_DIR / "full"
RAW_DIR = DATA_DIR / "raw" / "us_themes"
PAYLOAD_CACHE = FULL_DIR / "us_themes.json"

# 主题代理清单（收盘涨跌；不做盘中实时推送）
THEMES: list[dict] = [
    {"key": "qqq", "name": "纳指科技", "symbol": "QQQ", "group": "科技成长", "hint": "纳斯达克100", "icon": "💻"},
    {"key": "smh", "name": "半导体", "symbol": "SMH", "group": "科技成长", "hint": "芯片产业链", "icon": "💾"},
    {"key": "soxx", "name": "费城半导体", "symbol": "SOXX", "group": "科技成长", "hint": "半导体指数", "icon": "🔬"},
    {"key": "skyy", "name": "云计算", "symbol": "SKYY", "group": "科技成长", "hint": "云基础设施", "icon": "☁️"},
    {"key": "hack", "name": "网络安全", "symbol": "HACK", "group": "科技成长", "hint": "网安主题", "icon": "🔐"},
    {"key": "botz", "name": "机器人", "symbol": "BOTZ", "group": "科技成长", "hint": "自动化/机器人", "icon": "🤖"},
    {"key": "spy", "name": "标普500", "symbol": "SPY", "group": "宽基", "hint": "美股大盘", "icon": "🇺🇸"},
    {"key": "dia", "name": "道琼斯", "symbol": "DIA", "group": "宽基", "hint": "道指30", "icon": "📈"},
    {"key": "iwm", "name": "罗素2000", "symbol": "IWM", "group": "宽基", "hint": "美股小盘", "icon": "🏢"},
    {"key": "xbi", "name": "生物医药", "symbol": "XBI", "group": "医药消费", "hint": "生技股", "icon": "🧬"},
    {"key": "xlp", "name": "必选消费", "symbol": "XLP", "group": "医药消费", "hint": "防御消费", "icon": "🛒"},
    {"key": "xlf", "name": "金融", "symbol": "XLF", "group": "金融地产", "hint": "银行保险经纪", "icon": "🏦"},
    {"key": "xlre", "name": "房地产", "symbol": "XLRE", "group": "金融地产", "hint": "REITs", "icon": "🏠"},
    {"key": "ita", "name": "军工", "symbol": "ITA", "group": "工业周期", "hint": "航空航天国防", "icon": "🚀"},
    {"key": "xle", "name": "能源", "symbol": "XLE", "group": "能源资源", "hint": "油气巨头", "icon": "⛽"},
    {"key": "uso", "name": "原油", "symbol": "USO", "group": "能源资源", "hint": "WTI 原油代理", "icon": "🛢"},
    {"key": "ung", "name": "天然气", "symbol": "UNG", "group": "能源资源", "hint": "天然气代理", "icon": "🔥"},
    {"key": "gld", "name": "黄金", "symbol": "GLD", "group": "能源资源", "hint": "黄金现货代理", "icon": "🥇"},
    {"key": "cper", "name": "铜", "symbol": "CPER", "group": "能源资源", "hint": "铜期货代理", "icon": "🔶"},
    {"key": "tlt", "name": "长债", "symbol": "TLT", "group": "利率", "hint": "20年+美债", "icon": "📉"},
]

_SINA_LINE = re.compile(r'var hq_str_gb_([a-z0-9]+)="(.*)"\s*;?\s*$', re.I)


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Referer": "https://finance.sina.com.cn/",
        "Accept": "*/*",
    })
    return s


def fetch_sina_quotes(symbols: list[str]) -> dict[str, dict]:
    """批量拉取新浪美股行情。返回 {SYMBOL: {close, change_pct, date, time, name}}。"""
    if not symbols:
        return {}
    codes = [f"gb_{s.lower()}" for s in symbols]
    url = "https://hq.sinajs.cn/list=" + ",".join(codes)
    resp = _session().get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    resp.encoding = "gbk"
    out: dict[str, dict] = {}
    for line in resp.text.splitlines():
        m = _SINA_LINE.match(line.strip())
        if not m:
            continue
        sym = m.group(1).upper()
        raw = m.group(2)
        if not raw:
            continue
        parts = raw.split(",")
        if len(parts) < 5:
            continue
        try:
            close = float(parts[1])
            change_pct = float(parts[2])
        except ValueError:
            continue
        stamp = parts[3].strip()  # 2026-12-09 16:17:24
        day = stamp[:10] if len(stamp) >= 10 else ""
        prev = close / (1.0 + change_pct / 100.0) if change_pct != -100 else None
        out[sym] = {
            "name_raw": parts[0],
            "close": close,
            "change_pct": change_pct,
            "change": _safe_float(parts[4]),
            "prev_close": round(prev, 4) if prev is not None else None,
            "date": day,
            "time": stamp,
            "source": "sina",
        }
    return out


def _safe_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_payload_cache() -> dict | None:
    if not PAYLOAD_CACHE.exists():
        return None
    try:
        return json.loads(PAYLOAD_CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_payload_cache(payload: dict) -> None:
    FULL_DIR.mkdir(parents=True, exist_ok=True)
    PAYLOAD_CACHE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_payload(force: bool = False) -> dict:
    """force 仅表示忽略「短期内存」；本模块以新浪最新报价为准（收盘后即为收盘涨跌）。"""
    del force  # 行情接口本身已是最新可用收盘/近实时；统一刷新时仍会重拉
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    symbols = [t["symbol"] for t in THEMES]
    errors: list[str] = []
    quotes: dict[str, dict] = {}
    try:
        quotes = fetch_sina_quotes(symbols)
        (RAW_DIR / "sina_batch.json").write_text(
            json.dumps(
                {"saved_at": datetime.now().isoformat(timespec="seconds"), "quotes": quotes},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001
        errors.append(f"sina:{exc}")
        # 回退上次批量缓存
        batch = RAW_DIR / "sina_batch.json"
        if batch.exists():
            try:
                quotes = (json.loads(batch.read_text(encoding="utf-8")).get("quotes") or {})
                errors.append("using-stale-sina-batch")
            except (OSError, json.JSONDecodeError):
                pass

    items: list[dict] = []
    for meta in THEMES:
        sym = meta["symbol"].upper()
        q = quotes.get(sym)
        if not q:
            items.append({
                "key": meta["key"],
                "name": meta["name"],
                "symbol": meta["symbol"],
                "group": meta["group"],
                "hint": meta.get("hint") or "",
                "icon": meta.get("icon") or "📌",
                "date": "",
                "close": None,
                "prev_close": None,
                "change_pct": None,
                "source": "",
                "ok": False,
                "error": "no quote",
            })
            errors.append(f"{sym}:no quote")
            continue
        items.append({
            "key": meta["key"],
            "name": meta["name"],
            "symbol": meta["symbol"],
            "group": meta["group"],
            "hint": meta.get("hint") or "",
            "icon": meta.get("icon") or "📌",
            "date": q.get("date") or "",
            "time": q.get("time") or "",
            "close": round(float(q["close"]), 4),
            "prev_close": q.get("prev_close"),
            "change_pct": round(float(q["change_pct"]), 2),
            "source": q.get("source") or "sina",
            "ok": True,
            "error": "",
        })

    ok_items = [it for it in items if it.get("ok") and it.get("change_pct") is not None]
    dates = [it["date"] for it in ok_items if it.get("date")]
    as_of = max(dates) if dates else ""
    up_count = sum(1 for it in ok_items if (it.get("change_pct") or 0) > 0)
    down_count = sum(1 for it in ok_items if (it.get("change_pct") or 0) < 0)
    flat_count = sum(1 for it in ok_items if (it.get("change_pct") or 0) == 0)
    best = max(ok_items, key=lambda x: x["change_pct"]) if ok_items else None
    worst = min(ok_items, key=lambda x: x["change_pct"]) if ok_items else None

    groups: dict[str, list[dict]] = {}
    group_order: list[str] = []
    for it in items:
        g = it.get("group") or "其他"
        if g not in groups:
            group_order.append(g)
            groups[g] = []
        groups[g].append(it)

    payload = {
        "as_of": as_of,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "timezone_note": "展示新浪美股行情中的日涨跌幅；美股收盘后即为当日收盘涨跌（非自建实时推送）。",
        "color_note": "涨跌色与全站一致：红涨绿跌。",
        "count": len(items),
        "ok_count": len(ok_items),
        "up_count": up_count,
        "down_count": down_count,
        "flat_count": flat_count,
        "best": {"name": best["name"], "symbol": best["symbol"], "change_pct": best["change_pct"]} if best else None,
        "worst": {"name": worst["name"], "symbol": worst["symbol"], "change_pct": worst["change_pct"]} if worst else None,
        "groups": [{"name": g, "items": groups[g]} for g in group_order],
        "items": items,
        "errors": errors[:12],
        "source_note": "行情来自新浪美股（gb_*）；标的为主题 ETF 代理，不代表行业全部成分。",
    }
    save_payload_cache(payload)
    return payload


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口。"""
    started = time.perf_counter()
    payload = build_payload(force=True)
    elapsed = time.perf_counter() - started
    note = {
        "ok": int(payload.get("ok_count") or 0) > 0,
        "as_of": payload.get("as_of") or "",
        "ok_count": payload.get("ok_count"),
        "total": payload.get("count"),
        "up": payload.get("up_count"),
        "down": payload.get("down_count"),
        "seconds": round(elapsed, 2),
        "error": "；".join(payload.get("errors") or []),
    }
    if not quiet:
        print(
            f"[全量] 美股主题 {payload.get('ok_count')}/{payload.get('count')} "
            f"收盘日 {payload.get('as_of') or '—'} {elapsed:.1f}s"
        )
    return note
