# -*- coding: utf-8 -*-
"""高股息标的·分档买点：按类型股息率门槛计算买一/二/三价与到档信号。

逻辑对齐常见「稳健/平衡/周期」分档复盘：
- 稳健 4.5/5.5/6.5%；平衡 5.0/6.0/7.0%；周期 6.0/7.0/8.0%
- 现价 ≤ 买 N 价 → 已到 N 档；减仓价对应约 3% 股息率
- 利润同比大幅下滑或支付率过高 → 回避
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests

from config import DATA_DIR, REQUEST_TIMEOUT, USER_AGENT

FULL_DIR = DATA_DIR / "full"
RAW_DIR = DATA_DIR / "raw" / "high_div"
PAYLOAD_CACHE = FULL_DIR / "high_div.json"

# 类型 → (买一, 买二, 买三) 目标股息率 %
YIELD_GATES: dict[str, tuple[float, float, float]] = {
    "稳健型": (4.5, 5.5, 6.5),
    "平衡型": (5.0, 6.0, 7.0),
    "周期型": (6.0, 7.0, 8.0),
}
REDUCE_YIELD = 3.0  # 减仓目标股息率 %
NEAR_BUY1_PCT = 5.0  # 现价高于买一不超过该比例 →「接近」
PROFIT_COLLAPSE = -25.0  # 净利同比 ≤ 该值 → 利润崩
OVERPAY_PCT = 100.0  # 支付率 ≥ 该值 → 超付

SIGNAL_ORDER = {
    "已到3档": 0,
    "已到2档": 1,
    "已到1档": 2,
    "接近": 3,
    "等价格": 4,
    "高估": 5,
    "回避": 6,
    "无数据": 7,
}

# 精选观察池：类型/评级为人工分类，分红与盈利由接口刷新。
# 覆盖银行、交运、公用、消费、周期等高股息常见标的。
UNIVERSE: list[dict] = [
    {"code": "601216", "name": "君正集团", "type": "周期型", "rating": "A"},
    {"code": "000651", "name": "格力电器", "type": "稳健型", "rating": "AA"},
    {"code": "600012", "name": "皖通高速", "type": "稳健型", "rating": "A"},
    {"code": "601229", "name": "上海银行", "type": "稳健型", "rating": "A"},
    {"code": "601668", "name": "中国建筑", "type": "平衡型", "rating": "A"},
    {"code": "000001", "name": "平安银行", "type": "稳健型", "rating": "A"},
    {"code": "601398", "name": "工商银行", "type": "稳健型", "rating": "AA"},
    {"code": "601288", "name": "农业银行", "type": "稳健型", "rating": "AA"},
    {"code": "601939", "name": "建设银行", "type": "稳健型", "rating": "AA"},
    {"code": "601988", "name": "中国银行", "type": "稳健型", "rating": "AA"},
    {"code": "601328", "name": "交通银行", "type": "稳健型", "rating": "A"},
    {"code": "601166", "name": "兴业银行", "type": "稳健型", "rating": "A"},
    {"code": "600036", "name": "招商银行", "type": "稳健型", "rating": "AA"},
    {"code": "601009", "name": "南京银行", "type": "稳健型", "rating": "A"},
    {"code": "601169", "name": "北京银行", "type": "稳健型", "rating": "A"},
    {"code": "002142", "name": "宁波银行", "type": "稳健型", "rating": "AA"},
    {"code": "600900", "name": "长江电力", "type": "稳健型", "rating": "AA"},
    {"code": "601088", "name": "中国神华", "type": "周期型", "rating": "AA"},
    {"code": "601225", "name": "陕西煤业", "type": "周期型", "rating": "A"},
    {"code": "600028", "name": "中国石化", "type": "周期型", "rating": "A"},
    {"code": "601857", "name": "中国石油", "type": "周期型", "rating": "A"},
    {"code": "601006", "name": "大秦铁路", "type": "稳健型", "rating": "A"},
    {"code": "600377", "name": "宁沪高速", "type": "稳健型", "rating": "A"},
    {"code": "600350", "name": "山东高速", "type": "稳健型", "rating": "A"},
    {"code": "601318", "name": "中国平安", "type": "平衡型", "rating": "AA"},
    {"code": "000333", "name": "美的集团", "type": "稳健型", "rating": "AA"},
    {"code": "600177", "name": "雅戈尔", "type": "平衡型", "rating": "A"},
    {"code": "600104", "name": "上汽集团", "type": "周期型", "rating": "A"},
    {"code": "600585", "name": "海螺水泥", "type": "周期型", "rating": "A"},
    {"code": "600941", "name": "中国移动", "type": "稳健型", "rating": "AA"},
    {"code": "601728", "name": "中国电信", "type": "稳健型", "rating": "A"},
    {"code": "600050", "name": "中国联通", "type": "稳健型", "rating": "A"},
    {"code": "002027", "name": "分众传媒", "type": "平衡型", "rating": "A"},
    {"code": "600690", "name": "海尔智家", "type": "稳健型", "rating": "A"},
    {"code": "600660", "name": "福耀玻璃", "type": "平衡型", "rating": "AA"},
    {"code": "000895", "name": "双汇发展", "type": "稳健型", "rating": "A"},
    {"code": "600887", "name": "伊利股份", "type": "稳健型", "rating": "AA"},
    {"code": "600519", "name": "贵州茅台", "type": "稳健型", "rating": "AA"},
    {"code": "000858", "name": "五粮液", "type": "稳健型", "rating": "AA"},
    {"code": "000568", "name": "泸州老窖", "type": "稳健型", "rating": "A"},
    {"code": "000538", "name": "云南白药", "type": "稳健型", "rating": "A"},
    {"code": "600329", "name": "达仁堂", "type": "平衡型", "rating": "A"},
]

_CASH_RE = re.compile(r"(?:10转[0-9.]+)?(?:送[0-9.]+)?派\s*([0-9.]+)\s*元")


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    })
    return s


def _num(v, digits: int | None = None):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if digits is None:
        return n
    return round(n, digits)


def _market_prefix(code: str) -> str:
    code = str(code).zfill(6)
    if code.startswith(("5", "6", "9")):
        return "sh"
    return "sz"


def _sina_symbol(code: str) -> str:
    return f"{_market_prefix(code)}{str(code).zfill(6)}"


def parse_cash_per_share(profile: str | None) -> float | None:
    if not profile:
        return None
    m = _CASH_RE.search(profile)
    if not m:
        return None
    return float(m.group(1)) / 10.0


def load_payload_cache() -> dict | None:
    if not PAYLOAD_CACHE.exists():
        return None
    try:
        return json.loads(PAYLOAD_CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_payload_cache(payload: dict) -> None:
    FULL_DIR.mkdir(parents=True, exist_ok=True)
    PAYLOAD_CACHE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_sina_quotes(codes: list[str]) -> dict[str, dict]:
    """批量新浪 A 股行情。返回 {code: {name, price, change_pct, date}}。"""
    if not codes:
        return {}
    out: dict[str, dict] = {}
    sess = _session()
    # 新浪单次 list 不宜过长
    chunk = 40
    for i in range(0, len(codes), chunk):
        part = codes[i : i + chunk]
        listing = ",".join(_sina_symbol(c) for c in part)
        resp = sess.get(
            "https://hq.sinajs.cn/list=" + listing,
            headers={"Referer": "https://finance.sina.com.cn/"},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="ignore")
        for line in text.splitlines():
            if '="' not in line or line.endswith('="";'):
                continue
            left, right = line.split('="', 1)
            payload = right.rstrip('";')
            parts = payload.split(",")
            if len(parts) < 10:
                continue
            code = left.split("_")[-1][-6:]
            try:
                price = float(parts[3])
                prev = float(parts[2])
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            change_pct = ((price / prev) - 1.0) * 100 if prev else None
            day = parts[30] if len(parts) > 30 else ""
            out[code] = {
                "name": parts[0] or code,
                "price": _num(price, 3),
                "change_pct": _num(change_pct, 2),
                "date": day,
                "source": "sina",
            }
    return out


def fetch_hs300_context() -> dict:
    """沪深300：收盘、200日均线、乖离、近20日均线斜率近似、距近一年高点。"""
    sess = _session()
    resp = sess.get(
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData",
        params={"symbol": "sh000300", "scale": 240, "ma": "no", "datalen": 260},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    rows = resp.json()
    closes: list[tuple[str, float]] = []
    for row in rows or []:
        try:
            closes.append((str(row["day"]), float(row["close"])))
        except (KeyError, TypeError, ValueError):
            continue
    if len(closes) < 60:
        raise ValueError("沪深300 K线样本不足")
    closes.sort(key=lambda x: x[0])
    vals = [c for _, c in closes]
    last_day, last = closes[-1]
    window = vals[-200:] if len(vals) >= 200 else vals
    ma200 = sum(window) / len(window)
    bias = (last / ma200 - 1.0) * 100 if ma200 else None
    # 近 20 日均线斜率：用 (ma_now - ma_20ago) / ma_20ago
    if len(vals) >= 220:
        ma_now = sum(vals[-200:]) / 200
        ma_ago = sum(vals[-220:-20]) / 200
        slope = (ma_now / ma_ago - 1.0) * 100 if ma_ago else None
    elif len(vals) >= 40:
        ma_now = sum(vals[-20:]) / 20
        ma_ago = sum(vals[-40:-20]) / 20
        slope = (ma_now / ma_ago - 1.0) * 100 if ma_ago else None
    else:
        slope = None
    year_high = max(vals[-250:]) if len(vals) >= 250 else max(vals)
    from_high = (last / year_high - 1.0) * 100 if year_high else None
    if bias is not None and bias <= -5:
        regime = "熊市"
    elif bias is not None and bias >= 5:
        regime = "牛市"
    else:
        regime = "震荡"
    return {
        "index_name": "沪深300",
        "index_code": "000300",
        "as_of": last_day,
        "close": _num(last, 2),
        "ma200": _num(ma200, 2),
        "bias_pct": _num(bias, 1),
        "slope_pct": _num(slope, 2),
        "from_high_pct": _num(from_high, 1),
        "regime": regime,
    }


def fetch_dividends(code: str, sess: requests.Session | None = None) -> list[dict]:
    sess = sess or _session()
    resp = sess.get(
        "https://datacenter-web.eastmoney.com/api/data/v1/get",
        params={
            "reportName": "RPT_SHAREBONUS_DET",
            "columns": "SECURITY_NAME_ABBR,REPORT_DATE,ASSIGN_PROGRESS,IMPL_PLAN_PROFILE,EQUITY_RECORD_DATE",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": 24,
            "sortTypes": -1,
            "sortColumns": "EQUITY_RECORD_DATE",
            "source": "WEB",
            "client": "WEB",
        },
        headers={"Referer": "https://data.eastmoney.com/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    rows = ((resp.json().get("result") or {}).get("data")) or []
    out = []
    for row in rows:
        cash = parse_cash_per_share(row.get("IMPL_PLAN_PROFILE"))
        if cash is None:
            continue
        out.append({
            "report_date": str(row.get("REPORT_DATE") or "")[:10],
            "progress": row.get("ASSIGN_PROGRESS") or "",
            "profile": row.get("IMPL_PLAN_PROFILE") or "",
            "cash": cash,
        })
    return out


def fetch_finance(code: str, sess: requests.Session | None = None) -> dict | None:
    sess = sess or _session()
    resp = sess.get(
        "https://datacenter-web.eastmoney.com/api/data/v1/get",
        params={
            "reportName": "RPT_F10_FINANCE_MAINFINADATA",
            "columns": "SECURITY_NAME_ABBR,REPORT_DATE,EPSJB,PARENTNETPROFIT,PARENTNETPROFITTZ,ROEJQ",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": 8,
            "sortTypes": -1,
            "sortColumns": "REPORT_DATE",
            "source": "WEB",
            "client": "WEB",
        },
        headers={"Referer": "https://data.eastmoney.com/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    rows = ((resp.json().get("result") or {}).get("data")) or []
    if not rows:
        return None
    latest = rows[0]
    annual = next(
        (r for r in rows if str(r.get("REPORT_DATE") or "").startswith(("2025-12-31", "2024-12-31", "2023-12-31"))),
        None,
    )
    # 优先最近一个完整年报
    for y in range(datetime.now().year, datetime.now().year - 4, -1):
        hit = next((r for r in rows if str(r.get("REPORT_DATE") or "").startswith(f"{y}-12-31")), None)
        if hit:
            annual = hit
            break
    return {
        "latest_report": str(latest.get("REPORT_DATE") or "")[:10],
        "profit_yoy": _num(latest.get("PARENTNETPROFITTZ"), 1),
        "eps_latest": _num(latest.get("EPSJB"), 4),
        "roe": _num(latest.get("ROEJQ"), 2),
        "annual_report": str((annual or {}).get("REPORT_DATE") or "")[:10] if annual else "",
        "eps_annual": _num((annual or {}).get("EPSJB"), 4) if annual else None,
    }


def pick_dividend_year(divs: list[dict]) -> tuple[str, float]:
    """取最近一个「已有年报分红」的财年，把该年全部现金分红加总。"""
    by_year: dict[str, float] = {}
    years_with_annual: set[str] = set()
    for d in divs:
        rd = d.get("report_date") or ""
        if len(rd) < 4:
            continue
        y = rd[:4]
        by_year[y] = by_year.get(y, 0.0) + float(d["cash"])
        if rd.endswith("12-31"):
            years_with_annual.add(y)
    if years_with_annual:
        year = max(years_with_annual)
    elif by_year:
        year = max(by_year)
    else:
        return "", 0.0
    return year, round(by_year.get(year, 0.0), 4)


def buy_prices(dps: float, stock_type: str) -> tuple[float | None, float | None, float | None, float | None]:
    gates = YIELD_GATES.get(stock_type) or YIELD_GATES["平衡型"]
    if dps <= 0:
        return None, None, None, None

    def _px(y: float) -> float:
        return round(dps / (y / 100.0), 3)

    return _px(gates[0]), _px(gates[1]), _px(gates[2]), _px(REDUCE_YIELD)


def classify_signal(
    *,
    price: float | None,
    yield_pct: float | None,
    buy1: float | None,
    buy2: float | None,
    buy3: float | None,
    profit_yoy: float | None,
    payout: float | None,
) -> tuple[str, int, str]:
    """返回 (信号, 到档, 备注)。"""
    notes: list[str] = []
    avoid = False
    if profit_yoy is not None and profit_yoy <= PROFIT_COLLAPSE:
        notes.append("利润崩")
        avoid = True
    if payout is not None and payout >= OVERPAY_PCT:
        notes.append("超付")
        avoid = True
    if avoid:
        return "回避", 0, "·".join(notes)

    if price is None or buy1 is None or yield_pct is None:
        return "无数据", 0, "缺行情/分红"

    if buy3 is not None and price <= buy3:
        return "已到3档", 3, "·".join(notes)
    if buy2 is not None and price <= buy2:
        return "已到2档", 2, "·".join(notes)
    if price <= buy1:
        return "已到1档", 1, "·".join(notes)
    if buy1 > 0 and price <= buy1 * (1.0 + NEAR_BUY1_PCT / 100.0):
        return "接近", 0, "·".join(notes)
    if yield_pct >= REDUCE_YIELD:
        return "等价格", 0, "·".join(notes)
    return "高估", 0, "·".join(notes) if notes else "股息偏低"


def _fetch_stock_fundamentals(code: str) -> dict:
    sess = _session()
    err = ""
    divs: list[dict] = []
    fin: dict | None = None
    try:
        divs = fetch_dividends(code, sess)
    except Exception as exc:  # noqa: BLE001
        err = f"div:{exc}"
    try:
        fin = fetch_finance(code, sess)
    except Exception as exc:  # noqa: BLE001
        err = f"{err};fin:{exc}" if err else f"fin:{exc}"
    year, dps = pick_dividend_year(divs)
    return {
        "code": code,
        "div_year": year,
        "dps": dps,
        "dividends": divs[:6],
        "finance": fin,
        "error": err,
    }


def build_payload(force: bool = False) -> dict:
    del force
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    codes = [str(x["code"]).zfill(6) for x in UNIVERSE]

    quotes: dict[str, dict] = {}
    try:
        quotes = fetch_sina_quotes(codes)
        (RAW_DIR / "sina_quotes.json").write_text(
            json.dumps(
                {"saved_at": datetime.now().isoformat(timespec="seconds"), "quotes": quotes},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001
        errors.append(f"sina:{exc}")
        batch = RAW_DIR / "sina_quotes.json"
        if batch.exists():
            try:
                quotes = (json.loads(batch.read_text(encoding="utf-8")).get("quotes") or {})
                errors.append("using-stale-sina-quotes")
            except (OSError, json.JSONDecodeError):
                pass

    market: dict = {}
    try:
        market = fetch_hs300_context()
        (RAW_DIR / "hs300.json").write_text(
            json.dumps(market, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001
        errors.append(f"hs300:{exc}")
        cached = RAW_DIR / "hs300.json"
        if cached.exists():
            try:
                market = json.loads(cached.read_text(encoding="utf-8"))
                errors.append("using-stale-hs300")
            except (OSError, json.JSONDecodeError):
                pass

    fundamentals: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_fetch_stock_fundamentals, c): c for c in codes}
        for fut in as_completed(futs):
            code = futs[fut]
            try:
                fundamentals[code] = fut.result()
            except Exception as exc:  # noqa: BLE001
                fundamentals[code] = {
                    "code": code,
                    "div_year": "",
                    "dps": 0.0,
                    "dividends": [],
                    "finance": None,
                    "error": str(exc),
                }
                errors.append(f"{code}:{exc}")

    (RAW_DIR / "fundamentals.json").write_text(
        json.dumps(
            {"saved_at": datetime.now().isoformat(timespec="seconds"), "items": fundamentals},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    items: list[dict] = []
    signal_counts: dict[str, int] = {k: 0 for k in SIGNAL_ORDER}
    div_years = [f.get("div_year") for f in fundamentals.values() if f.get("div_year")]
    div_year_mode = max(set(div_years), key=div_years.count) if div_years else ""

    for meta in UNIVERSE:
        code = str(meta["code"]).zfill(6)
        q = quotes.get(code) or {}
        fund = fundamentals.get(code) or {}
        fin = fund.get("finance") or {}
        price = q.get("price")
        dps = float(fund.get("dps") or 0.0)
        buy1, buy2, buy3, reduce_px = buy_prices(dps, meta["type"])
        yield_pct = round(dps / price * 100, 2) if price and dps > 0 else None
        eps_annual = fin.get("eps_annual")
        payout = None
        if eps_annual and eps_annual > 0 and dps > 0:
            payout = round(dps / eps_annual * 100, 1)
        profit_yoy = fin.get("profit_yoy")
        signal, tier, note = classify_signal(
            price=price,
            yield_pct=yield_pct,
            buy1=buy1,
            buy2=buy2,
            buy3=buy3,
            profit_yoy=profit_yoy,
            payout=payout,
        )
        signal_counts[signal] = signal_counts.get(signal, 0) + 1
        if fund.get("error"):
            errors.append(f"{code}:{fund['error']}")
        items.append({
            "code": code,
            "name": meta["name"],
            "type": meta["type"],
            "rating": meta["rating"],
            "price": price,
            "change_pct": q.get("change_pct"),
            "quote_date": q.get("date") or "",
            "dps": dps if dps > 0 else None,
            "div_year": fund.get("div_year") or "",
            "yield_pct": yield_pct,
            "buy1": buy1,
            "buy2": buy2,
            "buy3": buy3,
            "reduce_price": reduce_px,
            "tier": tier,
            "signal": signal,
            "payout": payout,
            "profit_yoy": profit_yoy,
            "eps_annual": eps_annual,
            "note": note,
            "ok": price is not None and dps > 0,
        })

    items.sort(
        key=lambda it: (
            SIGNAL_ORDER.get(it["signal"], 99),
            -(it.get("yield_pct") or -1),
            it["code"],
        )
    )
    for i, it in enumerate(items, start=1):
        it["rank"] = i

    quote_dates = [it["quote_date"] for it in items if it.get("quote_date")]
    as_of = market.get("as_of") or (max(quote_dates) if quote_dates else "")

    payload = {
        "as_of": as_of,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "div_year": div_year_mode,
        "market": market,
        "gates": {k: list(v) for k, v in YIELD_GATES.items()},
        "reduce_yield": REDUCE_YIELD,
        "near_buy1_pct": NEAR_BUY1_PCT,
        "profit_collapse": PROFIT_COLLAPSE,
        "overpay_pct": OVERPAY_PCT,
        "signal_counts": signal_counts,
        "count": len(items),
        "ok_count": sum(1 for it in items if it.get("ok")),
        "items": items,
        "errors": errors[:20],
        "source_note": (
            "现价来自新浪行情；现金分红来自东方财富分红实施公告（按财年加总）；"
            "净利同比/年报 EPS 来自东方财富主要财务指标。买点按类型股息率门槛反推。"
        ),
        "logic_note": (
            f"稳健 {YIELD_GATES['稳健型'][0]:g}/{YIELD_GATES['稳健型'][1]:g}/{YIELD_GATES['稳健型'][2]:g}%；"
            f"平衡 {YIELD_GATES['平衡型'][0]:g}/{YIELD_GATES['平衡型'][1]:g}/{YIELD_GATES['平衡型'][2]:g}%；"
            f"周期 {YIELD_GATES['周期型'][0]:g}/{YIELD_GATES['周期型'][1]:g}/{YIELD_GATES['周期型'][2]:g}%。"
            f"现价≤买一→到1档（约1/3仓）；减仓价约对应股息率 {REDUCE_YIELD:g}%；"
            f"净利同比≤{PROFIT_COLLAPSE:g}% 或支付率≥{OVERPAY_PCT:g}% → 回避。"
        ),
        "disclaimer": "公开数据仅供研究，不构成投资建议。",
    }
    save_payload_cache(payload)
    return payload


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口。"""
    started = time.perf_counter()
    payload = build_payload(force=True)
    elapsed = time.perf_counter() - started
    sc = payload.get("signal_counts") or {}
    note = {
        "ok": int(payload.get("ok_count") or 0) > 0,
        "as_of": payload.get("as_of") or "",
        "ok_count": payload.get("ok_count"),
        "total": payload.get("count"),
        "tier3": sc.get("已到3档"),
        "tier2": sc.get("已到2档"),
        "tier1": sc.get("已到1档"),
        "seconds": round(elapsed, 2),
        "error": "；".join(payload.get("errors") or []),
    }
    if not quiet:
        print(
            f"[全量] 高股息 {payload.get('ok_count')}/{payload.get('count')} "
            f"到档 {sc.get('已到3档', 0)}/{sc.get('已到2档', 0)}/{sc.get('已到1档', 0)} "
            f"{payload.get('as_of') or '—'} {elapsed:.1f}s"
        )
    return note
