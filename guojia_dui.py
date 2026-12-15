# -*- coding: utf-8 -*-
"""国家队观察用宽基 ETF：成交额、异常放量、篮子合计与份额快照（尽力而为）。"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

from config import DATA_DIR, REQUEST_INTERVAL, REQUEST_RETRIES, REQUEST_TIMEOUT, USER_AGENT
from trading_calendar import is_trading_day

CACHE_DIR = DATA_DIR / "raw" / "guojia_dui"
KLINE_DIR = CACHE_DIR / "kline"
FULL_DIR = DATA_DIR / "full"
PAYLOAD_CACHE = FULL_DIR / "guojia.json"
AMOUNT_CACHE = CACHE_DIR / "amounts.csv"
SHARE_CACHE = CACHE_DIR / "shares.csv"
SH_INDEX_CACHE = CACHE_DIR / "sh000001.csv"
SH_INDEX_CODE = "000001"
SH_INDEX_NAME = "上证指数"

KLINE_URLS = (
    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://82.push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://91.push2his.eastmoney.com/api/qt/stock/kline/get",
)
TRENDS_URLS = (
    "https://push2his.eastmoney.com/api/qt/stock/trends2/get",
    "https://push2.eastmoney.com/api/qt/stock/trends2/get",
    "https://push2delay.eastmoney.com/api/qt/stock/trends2/get",
    "https://82.push2his.eastmoney.com/api/qt/stock/trends2/get",
    "https://82.push2.eastmoney.com/api/qt/stock/trends2/get",
    "https://91.push2his.eastmoney.com/api/qt/stock/trends2/get",
)
TENCENT_MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q="
# 分时为默认；去掉易失败的 1/5/15/60 分钟切换，日/周/月仍可用
KLINE_PERIODS = ("intraday", "day", "week", "month")
KLINE_PERIOD_LABELS = {
    "intraday": "分时",
    "day": "日K",
    "week": "周K",
    "month": "月K",
}
KLINE_KLT = {
    "day": 101,
    "week": 102,
    "month": 103,
}
# 分时：内存短缓存 + 文件缓存（统一更新预拉）；盘中文件缓存过期后再拉
INTRADAY_CACHE_TTL = 45
INTRADAY_FILE_TTL_OPEN = 10 * 60  # 盘中文件缓存有效期
INTRADAY_DIR = KLINE_DIR / "intraday"
_intraday_cache: dict[str, tuple[float, dict]] = {}

# 相对近 20 日均成交额的放量阈值
ANOMALY_WATCH = 1.5
ANOMALY_ALERT = 2.0
LOOKBACK = 20
# 新浪单次可取很长历史；本地全量保留，图表默认展示近一年、滑块可拉满
HIST_FETCH = 2500
MIN_HISTORY_BARS = 500  # 约两年交易日，不足则自动补拉
MONTH_BARS = 22  # 近一个月交易日近似
# 主口径：近两年滚动成交额分位（0~100）。东方财富/同花顺的「成交额」就是这一口径，
# 所以默认排序与告警都应跟着分位；量比只作辅助，避免放量数月后量比被均线抬平而「看起来正常」。
PCT_WATCH = 90.0  # 近两年滚动分位 ≥90% → 放量观察
PCT_ALERT = 95.0  # 近两年滚动分位 ≥95% → 异常放量
PCT_WINDOW = 500  # 约两年交易日，避免全历史成交抬升把近年都打成「高分位」
# 只用「分位」定级：分位未到阈值时，量比再高也不算异常（2026-12 起由双条件取严改为分位优先）
AUDIT_MODE_PERCENTILE = True
# 成交额缓存可接受的「缓存落后最新交易日」天数（覆盖节假日/数据源延迟），超出则强制重拉
AMOUNT_STALE_DAYS = 3
# 篮子合计成交额低于近 20 日中位数的这个比例，视为该日样本不完整，不参与分位/量比与「最近交易日」判定
INCOMPLETE_DAY_RATIO = 0.20
INCOMPLETE_DAY_FLOOR = 5e9  # 至少 50 亿，避免把开盘几分钟当成完整日

# 对齐常见「国家队观察」自选；core=汇金最重仓的沪深300四只
ETF_BASKET: list[dict] = [
    {"code": "510300", "name": "沪深300ETF华泰柏瑞", "index": "沪深300", "market": "sh", "core": True},
    {"code": "510310", "name": "沪深300ETF易方达", "index": "沪深300", "market": "sh", "core": True},
    {"code": "510330", "name": "沪深300ETF华夏", "index": "沪深300", "market": "sh", "core": True},
    {"code": "159919", "name": "沪深300ETF嘉实", "index": "沪深300", "market": "sz", "core": True},
    {"code": "510050", "name": "上证50ETF华夏", "index": "上证50", "market": "sh", "core": False},
    {"code": "510180", "name": "上证180ETF华安", "index": "上证180", "market": "sh", "core": False},
    {"code": "510500", "name": "中证500ETF南方", "index": "中证500", "market": "sh", "core": False},
    {"code": "512500", "name": "中证500ETF华夏", "index": "中证500", "market": "sh", "core": False},
    {"code": "512100", "name": "中证1000ETF南方", "index": "中证1000", "market": "sh", "core": False},
    {"code": "159845", "name": "中证1000ETF华夏", "index": "中证1000", "market": "sz", "core": False},
    {"code": "159629", "name": "中证1000ETF富国", "index": "中证1000", "market": "sz", "core": False},
    {"code": "588000", "name": "科创50ETF华夏", "index": "科创50", "market": "sh", "core": False},
    {"code": "588080", "name": "科创50ETF易方达", "index": "科创50", "market": "sh", "core": False},
    {"code": "159915", "name": "创业板ETF易方达", "index": "创业板", "market": "sz", "core": False},
]

_INDEX_ORDER = ["沪深300", "中证500", "中证1000", "科创50", "创业板", "上证50", "上证180"]

# 指数行情（新浪）：用于在分指数卡片上标涨跌，区分「下跌放量（护盘讨论）」与「上涨放量」
# code -> (市场前缀, 指数名)，指数名与 ETF_BASKET 的 index 字段一致
_INDEX_QUOTES: dict[str, tuple[str, str]] = {
    "000300": ("sh", "沪深300"),
    "000905": ("sh", "中证500"),
    "000852": ("sh", "中证1000"),
    "000688": ("sh", "科创50"),
    "399006": ("sz", "创业板"),
    "000016": ("sh", "上证50"),
    "000010": ("sh", "上证180"),
}

_session = requests.Session()
_session.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "*/*",
})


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


def _secid(item: dict) -> str:
    return ("0." if item["market"] == "sz" else "1.") + item["code"]


def _sina_symbol(item: dict) -> str:
    return item["market"] + item["code"]


def _level_rank(level: str) -> int:
    return {"异常放量": 3, "放量观察": 2, "正常": 1, "缩量": 0, "未知": -1}.get(level, -1)


def _anomaly_level(ratio: float | None, percentile: float | None = None) -> str:
    """主口径：近两年滚动成交额分位；辅口径：相对 MA20 量比。

    分位为主的原因：
    - 东财/同花顺看「成交额分位」，本页默认应与主流口径一致，否则会出现
      「分位 96% 却显示正常」的矛盾（2026-11~12 就出现过）。
    - 放量持续一两个月后，20 日均额本身被抬高，量比会回落到 1 附近，
      但成交额仍处历史高位；此时量比会把真实状态藏起来。

    口径约定（页面横幅与图例同此）：
    - 分位 ≥ PCT_ALERT → 异常放量；≥ PCT_WATCH → 放量观察；其余按量比判「缩量/正常」。
    - 分位缺失（历史太短）时退回量比。
    """
    by_ratio = "未知"
    if ratio is not None:
        if ratio >= ANOMALY_ALERT:
            by_ratio = "异常放量"
        elif ratio >= ANOMALY_WATCH:
            by_ratio = "放量观察"
        elif ratio < 0.7:
            by_ratio = "缩量"
        else:
            by_ratio = "正常"

    by_pct = "未知"
    if percentile is not None:
        if percentile >= PCT_ALERT:
            by_pct = "异常放量"
        elif percentile >= PCT_WATCH:
            by_pct = "放量观察"
        else:
            by_pct = "正常"

    if by_pct != "未知":
        if by_pct in ("异常放量", "放量观察"):
            return by_pct
        # 分位不高 → 不放大：只在量比也明显偏小时标「缩量」，否则「正常」。
        # 这样既不会把高分位算成正常，也不会因为量比虚高就报异常。
        return "缩量" if by_ratio == "缩量" else "正常"
    return by_ratio


def _percentile(value: float, sample: list[float]) -> float | None:
    if not sample:
        return None
    less = sum(1 for x in sample if x <= value)
    return 100.0 * less / len(sample)


def _ensure_cache_dir() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _read_amount_cache() -> pd.DataFrame:
    if not AMOUNT_CACHE.exists():
        return pd.DataFrame(columns=["date", "code", "close", "volume", "amount"])
    try:
        df = pd.read_csv(AMOUNT_CACHE, dtype={"code": str})
        if "date" not in df.columns:
            return pd.DataFrame(columns=["date", "code", "close", "volume", "amount"])
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        df["code"] = df["code"].astype(str).str.zfill(6)
        return df
    except Exception:
        return pd.DataFrame(columns=["date", "code", "close", "volume", "amount"])


def _write_amount_cache(df: pd.DataFrame) -> None:
    _ensure_cache_dir()
    tmp = AMOUNT_CACHE.with_suffix(".tmp")
    out = df.sort_values(["code", "date"]).drop_duplicates(["code", "date"], keep="last")
    out.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, AMOUNT_CACHE)


def _fetch_quotes_eastmoney() -> dict[str, dict]:
    secids = ",".join(_secid(item) for item in ETF_BASKET)
    resp = _session.get(
        "https://push2.eastmoney.com/api/qt/ulist.np/get",
        params={
            "fltt": 2,
            "secids": secids,
            "fields": "f12,f14,f2,f3,f4,f5,f6,f8,f20,f21,f62,f184",
            "_": int(time.time() * 1000),
        },
        headers={"Referer": "https://quote.eastmoney.com/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    rows = (resp.json().get("data") or {}).get("diff") or []
    out: dict[str, dict] = {}
    for row in rows:
        code = str(row.get("f12") or "").zfill(6)
        out[code] = {
            "name": row.get("f14") or "",
            "price": _num(row.get("f2"), 3),
            "change_pct": _num(row.get("f3"), 2),
            "amount": _num(row.get("f6"), 0),
            "volume": _num(row.get("f5"), 0),
            "turnover": _num(row.get("f8"), 2),
            "main_net": _num(row.get("f62"), 0),
            "main_net_pct": _num(row.get("f184"), 2),
            "mkt_cap": _num(row.get("f20") or row.get("f21"), 0),
            "net_assets": None,
        }
    return out


def _fetch_quotes_sina() -> dict[str, dict]:
    """新浪实时行情后备：价格/涨跌/成交额（无主力净额）。"""
    names = {item["code"]: item["name"] for item in ETF_BASKET}
    listing = ",".join(_sina_symbol(item) for item in ETF_BASKET)
    resp = _session.get(
        "https://hq.sinajs.cn/list=" + listing,
        headers={"Referer": "https://finance.sina.com.cn/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    text = resp.content.decode("gbk", errors="ignore")
    out: dict[str, dict] = {}
    for line in text.splitlines():
        if "=\"" not in line or line.endswith('="";'):
            continue
        left, right = line.split("=\"", 1)
        payload = right.rstrip('";')
        parts = payload.split(",")
        if len(parts) < 10:
            continue
        code = left.split("_")[-1][-6:]
        try:
            price = float(parts[3])
            prev = float(parts[2])
            volume = float(parts[8])  # 股
            amount = float(parts[9])  # 元
        except (TypeError, ValueError):
            continue
        change_pct = ((price / prev) - 1.0) * 100 if prev else None
        out[code] = {
            "name": parts[0] or names.get(code, code),
            "price": _num(price, 3),
            "change_pct": _num(change_pct, 2),
            "amount": _num(amount, 0),
            "volume": _num(volume, 0),
            "turnover": None,
            "main_net": None,
            "main_net_pct": None,
            "mkt_cap": None,
            "net_assets": None,
        }
    return out


def _parse_tencent_quotes(text: str) -> dict[str, dict]:
    """解析 qt.gtimg.cn 的 ETF 行情。

    关键字段（用 510300 实测核对过）：
    - 3 现价 / 4 昨收 / 5 今开 / 6 成交量(手) / 8 外盘 / 37 成交额(万元)
    - 72 基金规模(元，约 597.76 亿)　—— 这是「基金资产净值」，不是市值，
      所以份额 ≈ 规模 ÷ 现价，而不是旧代码里的「总市值 ÷ 现价」
      （旧写法把净值当成市值再用市价除，份额被放大 4 倍多）。
    """
    out: dict[str, dict] = {}
    for line in text.splitlines():
        line = line.strip()
        if '="' not in line:
            continue
        left, right = line.split('="', 1)
        parts = right.rstrip('";').split("~")
        if len(parts) < 82:
            continue
        code = str(parts[2] or left.split("_")[-1][-6:]).zfill(6)

        def _f(idx: int):
            raw = parts[idx] if idx < len(parts) else ""
            try:
                return float(raw)
            except (TypeError, ValueError):
                return None

        price = _f(3)
        prev = _f(4)
        vol_lots = _f(6)
        amount_wan = _f(37)
        net_assets = _f(72)
        try:
            change_pct = ((price / prev) - 1.0) * 100 if (price and prev) else None
        except ZeroDivisionError:
            change_pct = None
        out[code] = {
            "name": parts[1] or "",
            "price": _num(price, 3),
            "change_pct": _num(change_pct, 2),
            "amount": _num((amount_wan or 0) * 1e4, 0) if amount_wan else None,
            "volume": _num((vol_lots or 0) * 100, 0) if vol_lots is not None else None,  # 手 → 份
            "turnover": _num(_f(38), 2),
            "main_net": None,
            "main_net_pct": None,
            "mkt_cap": _num(_f(44) * 1e8, 0) if _f(44) else None,  # 流通市值（亿元 → 元）
            "net_assets": _num(net_assets, 0),  # 基金规模（元）
        }
    return out


def _fetch_quotes_tencent() -> dict[str, dict]:
    """腾讯行情：成交额 + 基金规模（→ 官方份额近似），东财挂掉时的首选。"""
    listing = ",".join(_sina_symbol(item) for item in ETF_BASKET)
    resp = _session.get(
        TENCENT_QUOTE_URL + listing,
        headers={"Referer": "https://gu.qq.com/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    return _parse_tencent_quotes(resp.content.decode("gbk", errors="ignore"))


def fetch_quotes() -> tuple[dict[str, dict], str]:
    """行情优先级：东财（含主力净额）→ 腾讯（含基金规模）→ 新浪（只有成交额）。

    东财 push2 在本机常整体断连（RemoteDisconnected），旧实现只回退到新浪，
    而新浪不带任何市值/规模字段，导致「份额估算」长期为空、面板显示 0.0 亿。
    """
    last_err = ""
    for name, fetcher in (
        ("eastmoney", _fetch_quotes_eastmoney),
        ("tencent", _fetch_quotes_tencent),
        ("sina", _fetch_quotes_sina),
    ):
        try:
            out = fetcher()
            if out:
                return out, name
        except Exception as exc:  # noqa: BLE001
            last_err = f"{last_err}; {name}:{exc}" if last_err else f"{name}:{exc}"
    return {}, last_err or "行情拉取失败"


def _basket_item(code: str) -> dict | None:
    code = str(code).zfill(6)
    for item in ETF_BASKET:
        if item["code"] == code:
            return item
    return None


def _day_kline_path(code: str) -> Path:
    return KLINE_DIR / f"{str(code).zfill(6)}_day.csv"


def _read_day_kline_cache(code: str) -> pd.DataFrame | None:
    path = _day_kline_path(code)
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path, parse_dates=["date"])
        need = {"date", "open", "high", "low", "close"}
        if not need.issubset(df.columns) or len(df) < 20:
            return None
        return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    except Exception:
        return None


def _write_day_kline_cache(code: str, df: pd.DataFrame) -> None:
    KLINE_DIR.mkdir(parents=True, exist_ok=True)
    path = _day_kline_path(code)
    tmp = path.with_suffix(".tmp")
    out = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    out.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, path)


def _intraday_path(code: str) -> Path:
    return INTRADAY_DIR / f"{str(code).zfill(6)}.json"


def _session_open_now(now: datetime | None = None) -> bool:
    """粗判 A 股连续竞价时段（含开盘前后缓冲），用于分时文件缓存 TTL。"""
    now = now or datetime.now()
    try:
        from trading_calendar import is_trading_day

        if not is_trading_day(now.date()):
            return False
    except Exception:
        if now.weekday() >= 5:
            return False
    minutes = now.hour * 60 + now.minute
    return (9 * 60 + 15) <= minutes <= (15 * 60 + 5)


def _read_intraday_file_cache(code: str) -> dict | None:
    path = _intraday_path(code)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not (payload.get("dates") or []):
            return None
        return payload
    except Exception:
        return None


def _write_intraday_file_cache(code: str, payload: dict) -> None:
    INTRADAY_DIR.mkdir(parents=True, exist_ok=True)
    path = _intraday_path(code)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _intraday_file_fresh(payload: dict, *, force: bool = False) -> bool:
    if force or not payload:
        return False
    trade_date = str(payload.get("trade_date") or "")
    generated = str(payload.get("generated_at") or "")
    now = datetime.now()
    try:
        gen_dt = datetime.strptime(generated, "%Y-%m-%d %H:%M") if generated else None
    except ValueError:
        gen_dt = None
    if _session_open_now(now):
        if gen_dt is None:
            return False
        return (now - gen_dt).total_seconds() <= INTRADAY_FILE_TTL_OPEN
    # 休市：最近 3 个自然日内的交易日分时都可复用（覆盖周末）
    if trade_date:
        try:
            td = datetime.strptime(trade_date, "%Y-%m-%d")
            return (now.date() - td.date()).days <= 3
        except ValueError:
            pass
    if gen_dt is None:
        return False
    return (now - gen_dt).total_seconds() <= 12 * 3600


def _parse_em_klines(klines: list, minute: bool = False) -> pd.DataFrame:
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
    if not rows:
        raise ValueError("K线为空")
    df = pd.DataFrame(rows)
    if minute:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
    else:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "open", "high", "low", "close"])
    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    if len(df) < 5:
        raise ValueError(f"有效K线过少（{len(df)}）")
    return df


def _em_headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Referer": "https://quote.eastmoney.com/",
        "Accept": "application/json, text/plain, */*",
        "Connection": "close",
    }


def _download_em_klines(item: dict, period: str, limit: int = 1200) -> pd.DataFrame:
    klt = KLINE_KLT.get(period)
    if klt is None:
        raise ValueError(f"不支持的周期：{period}")
    params_base = {
        "secid": _secid(item),
        "ut": "fa5fd1943c7b386f172d6893dbfba10b",
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": klt,
        "fqt": 1,
        "beg": 0,
        "end": 20500101,
        "lmt": limit,
        "smplmt": limit,
    }
    headers = _em_headers()
    last_err: Exception | None = None
    attempt = 0
    for url in KLINE_URLS:
        for _ in range(2):
            attempt += 1
            params = dict(params_base)
            params["_"] = int(time.time() * 1000)
            try:
                resp = requests.get(url, params=params, headers=headers, timeout=(8, 35))
                resp.raise_for_status()
                klines = (resp.json().get("data") or {}).get("klines") or []
                if len(klines) < 5:
                    raise ValueError(f"K线过少（{len(klines)}）")
                return _parse_em_klines(klines, minute=False)
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(0.45 * min(attempt, 4))
    raise RuntimeError(str(last_err) if last_err else f"{item['code']} K线拉取失败")


def _parse_em_trends_payload(data: dict) -> tuple[pd.DataFrame, float | None]:
    trends = data.get("trends") or []
    if len(trends) < 5:
        raise ValueError(f"分时过少（{len(trends)}）")
    rows = []
    for line in trends:
        parts = str(line).split(",")
        if len(parts) < 7:
            continue
        rows.append({
            "date": parts[0],
            "open": float(parts[1]),
            "close": float(parts[2]),
            "high": float(parts[3]),
            "low": float(parts[4]),
            "volume": float(parts[5]) if parts[5] != "" else None,
            "amount": float(parts[6]) if len(parts) > 6 and parts[6] != "" else None,
            "avg": float(parts[7]) if len(parts) > 7 and parts[7] != "" else float(parts[2]),
        })
    if len(rows) < 5:
        raise ValueError(f"有效分时过少（{len(rows)}）")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "close"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    pre_close = data.get("preClose")
    try:
        pre_close_f = float(pre_close) if pre_close is not None else None
    except (TypeError, ValueError):
        pre_close_f = None
    return df, pre_close_f


def _download_em_trends(item: dict, ndays: int = 1) -> tuple[pd.DataFrame, float | None]:
    """拉取当日分时（休市时为最近交易日）。返回 (df, pre_close)。"""
    params_base = {
        "secid": _secid(item),
        "ut": "fa5fd1943c7b386f172d6893dbfba10b",
        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
        "ndays": max(1, min(int(ndays), 5)),
        "iscr": "0",
    }
    headers = {
        **_em_headers(),
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Referer": f"https://quote.eastmoney.com/{item['market']}{item['code']}.html",
    }
    last_err: Exception | None = None
    # 东财不稳时快速失败，交给腾讯降级（最多试 3 个节点各 1 次）
    for idx, url in enumerate(TRENDS_URLS[:3]):
        params = dict(params_base)
        params["_"] = int(time.time() * 1000)
        try:
            with requests.Session() as sess:
                sess.headers.update(headers)
                resp = sess.get(url, params=params, timeout=(3, 8))
                resp.raise_for_status()
                data = resp.json().get("data") or {}
                return _parse_em_trends_payload(data)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.15 * (idx + 1))
    raise RuntimeError(str(last_err) if last_err else f"{item['code']} 分时拉取失败")


def _download_tencent_trends(item: dict) -> tuple[pd.DataFrame, float | None]:
    """腾讯分时降级：累计量差分、VWAP 均价。"""
    symbol = _sina_symbol(item)  # sh510300 / sz159919
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Referer": "https://gu.qq.com/",
        "Accept": "application/json, text/plain, */*",
    }
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with requests.Session() as sess:
                resp = sess.get(
                    TENCENT_MINUTE_URL,
                    params={"code": symbol},
                    headers=headers,
                    timeout=(5, 18),
                )
                resp.raise_for_status()
                payload = (resp.json().get("data") or {}).get(symbol) or {}
                block = payload.get("data") or {}
                lines = block.get("data") or []
                day = str(block.get("date") or "")
                if len(lines) < 5 or len(day) < 8:
                    raise ValueError(f"腾讯分时过少（{len(lines)}）")
                trade_day = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
                qt = ((payload.get("qt") or {}).get(symbol)) or []
                pre_close = None
                if len(qt) > 4 and qt[4] not in ("", None):
                    try:
                        pre_close = float(qt[4])
                    except (TypeError, ValueError):
                        pre_close = None

                rows = []
                prev_vol = 0.0
                prev_amt = 0.0
                cum_vol = 0.0
                cum_amt = 0.0
                for line in lines:
                    parts = str(line).split()
                    if len(parts) < 4:
                        continue
                    hhmm = parts[0].zfill(4)
                    try:
                        hh, mm = int(hhmm[:2]), int(hhmm[2:])
                    except ValueError:
                        continue
                    tval = hh * 100 + mm
                    # 只保留常规交易时段（含 11:30 / 15:00）；收盘后盘后/结算行不要
                    if not ((930 <= tval <= 1130) or (1300 <= tval <= 1500)):
                        continue
                    price = float(parts[1])
                    cum_v = float(parts[2])
                    cum_a = float(parts[3])
                    vol = max(0.0, cum_v - prev_vol)
                    amt = max(0.0, cum_a - prev_amt)
                    prev_vol, prev_amt = cum_v, cum_a
                    # 午休衔接点量差为 0，跳过重复点
                    if rows and vol == 0 and abs(price - rows[-1]["close"]) < 1e-9:
                        continue
                    cum_vol += vol
                    cum_amt += amt
                    # 腾讯 A 股/ETF：量多为「手」(1手=100份)，额为元 → 均价=额/(量*100)
                    avg = (cum_amt / (cum_vol * 100.0)) if cum_vol > 0 else price
                    rows.append({
                        "date": f"{trade_day} {hh:02d}:{mm:02d}",
                        "open": price,
                        "close": price,
                        "high": price,
                        "low": price,
                        "volume": vol,  # 手，与东财分时量级一致
                        "amount": amt,
                        "avg": avg,
                    })
                if len(rows) < 5:
                    raise ValueError(f"有效腾讯分时过少（{len(rows)}）")
                # 腾讯收盘后会追加 1501~1519 的盘后/结算行，逐笔差分会把它们的量挤进
                # 「15:00 那一分钟」；但收盘价必须取 15:00 的竞价成交价，
                # 否则分时图的最后一根价会停在 14:59（实测 510300 停在 4.070 而收盘 4.067）。
                close_rows = [r for r in rows if r["date"].endswith("15:00")]
                if close_rows:
                    final_close = float(close_rows[-1]["close"])
                    rows[-1]["close"] = final_close
                    rows[-1]["high"] = max(rows[-1]["high"], final_close)
                    rows[-1]["low"] = min(rows[-1]["low"], final_close)
                df = pd.DataFrame(rows)
                df["date"] = pd.to_datetime(df["date"], errors="coerce")
                df = df.dropna(subset=["date", "close"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
                return df, pre_close
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.3 * (attempt + 1))
    raise RuntimeError(str(last_err) if last_err else f"{item['code']} 腾讯分时失败")


def _download_intraday(item: dict) -> tuple[pd.DataFrame, float | None, str]:
    """东财优先，失败则腾讯降级。返回 (df, pre_close, source_tag)。"""
    em_err: Exception | None = None
    try:
        df, pre = _download_em_trends(item, ndays=1)
        return df, pre, "eastmoney"
    except Exception as exc:  # noqa: BLE001
        em_err = exc
    df, pre = _download_tencent_trends(item)
    note = f"eastmoney失败降级腾讯：{em_err}" if em_err else ""
    return df, pre, "tencent" if not note else f"tencent|{note}"


def _frame_to_kline_payload(
    item: dict,
    period: str,
    df: pd.DataFrame,
    status: str,
    err: str = "",
    *,
    pre_close: float | None = None,
) -> dict:
    if period == "intraday":
        dates = [pd.Timestamp(d).strftime("%H:%M") for d in df["date"]]
        trade_date = pd.Timestamp(df["date"].iloc[0]).strftime("%Y-%m-%d") if len(df) else ""
    else:
        dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in df["date"]]
        trade_date = ""
    volumes = []
    for v in df.get("volume", [None] * len(df)):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            volumes.append(None)
        else:
            volumes.append(float(v))
    amount_vals: list[float | None] = []
    has_amount_col = "amount" in df.columns
    closes = [float(c) for c in df["close"]]
    for i, c in enumerate(closes):
        amt = None
        if has_amount_col:
            raw = df["amount"].iloc[i]
            if raw is not None and not (isinstance(raw, float) and math.isnan(raw)):
                amt = float(raw)
        # 缺额时按 价×量×100（量单位为手）估算
        if (amt is None or amt <= 0) and volumes[i] is not None and c > 0:
            amt = float(c) * float(volumes[i]) * 100.0
        amount_vals.append(round(amt, 2) if amt is not None else None)
    avgs: list[float | None] = []
    if "avg" in df.columns:
        for a in df["avg"]:
            if a is None or (isinstance(a, float) and math.isnan(a)):
                avgs.append(None)
            else:
                avgs.append(round(float(a), 4))
    anomaly_dates: list[str] = []
    # 日K：用成交额相对近20日均额标异常点，供前端 markPoint
    if period == "day" and len(amount_vals) >= LOOKBACK + 1:
        for i, amt in enumerate(amount_vals):
            if amt is None or amt <= 0:
                continue
            window = [a for a in amount_vals[max(0, i - LOOKBACK):i] if a is not None]
            if len(window) < max(5, LOOKBACK // 2):
                continue
            avg = sum(window) / len(window)
            if avg > 0 and amt / avg >= ANOMALY_ALERT:
                anomaly_dates.append(dates[i])
    payload = {
        "code": item["code"],
        "name": item["name"],
        "index": item["index"],
        "core": bool(item["core"]),
        "period": period,
        "period_label": KLINE_PERIOD_LABELS.get(period, period),
        "periods": [{"key": k, "label": KLINE_PERIOD_LABELS[k]} for k in KLINE_PERIODS],
        "dates": dates,
        "ohlc": [
            [
                round(float(o), 3),
                round(float(c), 3),
                round(float(l), 3),
                round(float(h), 3),
            ]
            for o, c, l, h in zip(df["open"], df["close"], df["low"], df["high"])
        ],
        "prices": [round(float(c), 3) for c in df["close"]],
        "avgs": avgs,
        "volumes": volumes,
        "amounts": amount_vals,
        "pre_close": round(float(pre_close), 3) if pre_close is not None else None,
        "trade_date": trade_date,
        "anomaly_dates": anomaly_dates,
        "source_status": status,
        "source_error": err or "",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return payload


def fetch_etf_kline(code: str, period: str = "intraday", force: bool = False) -> dict:
    """返回单只观察池 ETF 的分时/K 线 payload。日K优先本地全量缓存。"""
    # 旧链接里的分钟档映射到分时，避免前端缓存按钮失效
    if period in ("1m", "5m", "15m", "60m", "minute"):
        period = "intraday"
    period = period if period in KLINE_PERIODS else "intraday"
    item = _basket_item(code)
    if not item:
        raise ValueError(f"不在观察池：{code}")

    if period == "intraday":
        cache_key = item["code"]
        now = time.time()
        hit = _intraday_cache.get(cache_key)
        if hit and not force and now - hit[0] < INTRADAY_CACHE_TTL:
            return hit[1]
        file_hit = _read_intraday_file_cache(item["code"])
        if file_hit and _intraday_file_fresh(file_hit, force=force):
            out = dict(file_hit)
            out["source_status"] = "cache"
            _intraday_cache[cache_key] = (now, out)
            return out
        try:
            df, pre_close, src = _download_intraday(item)
            err = ""
            status = "live"
            if isinstance(src, str) and src.startswith("tencent"):
                err = "东财分时不可用，已切换腾讯行情"
            payload = _frame_to_kline_payload(
                item, period, df, status, err, pre_close=pre_close
            )
            _write_intraday_file_cache(item["code"], payload)
            _intraday_cache[cache_key] = (now, payload)
            return payload
        except Exception as exc:  # noqa: BLE001
            if hit:
                stale = dict(hit[1])
                stale["source_status"] = "cache"
                stale["source_error"] = f"分时拉取失败，展示短缓存：{exc}"
                stale["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                return stale
            if file_hit:
                stale = dict(file_hit)
                stale["source_status"] = "cache"
                stale["source_error"] = f"分时拉取失败，展示本地缓存：{exc}"
                return stale
            raise

    if period == "day":
        cached = _read_day_kline_cache(item["code"])
        if cached is not None and not force:
            return _frame_to_kline_payload(item, period, cached, "cache")
        try:
            df = _download_em_klines(item, "day", limit=2500)
            _write_day_kline_cache(item["code"], df)
            return _frame_to_kline_payload(item, period, df, "live")
        except Exception as exc:  # noqa: BLE001
            if cached is not None:
                return _frame_to_kline_payload(item, period, cached, "cache", str(exc))
            raise

    # 周/月：由日K聚合，避免再打接口
    if period in ("week", "month"):
        daily_payload = fetch_etf_kline(item["code"], "day", force=force)
        daily = _read_day_kline_cache(item["code"])
        if daily is None:
            raise RuntimeError("无日K缓存，无法聚合周/月")
        rule = "W-FRI" if period == "week" else "ME"
        idx = daily.set_index("date").sort_index()
        grouped = idx.resample(rule).agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
            "amount": "sum",
        })
        last_dates = idx["close"].resample(rule).apply(
            lambda s: s.index.max() if len(s) else pd.NaT
        )
        grouped = grouped.copy()
        grouped["date"] = last_dates.values
        grouped = grouped.dropna(subset=["open", "high", "low", "close", "date"]).reset_index(drop=True)
        return _frame_to_kline_payload(
            item, period, grouped, daily_payload.get("source_status") or "cache",
            daily_payload.get("source_error") or "",
        )

    raise ValueError(f"不支持的周期：{period}")


def prefetch_day_klines(force: bool = False) -> dict:
    """统一更新时预拉观察池日K。"""
    ok = 0
    errors: list[str] = []
    for item in ETF_BASKET:
        try:
            time.sleep(REQUEST_INTERVAL)
            fetch_etf_kline(item["code"], "day", force=force)
            ok += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{item['code']}:{exc}")
    return {"ok": ok, "total": len(ETF_BASKET), "errors": errors[:8]}


def prefetch_intraday_klines(force: bool = False) -> dict:
    """统一更新时预拉观察池当日分时，写入本地文件缓存。"""
    ok = 0
    errors: list[str] = []
    for item in ETF_BASKET:
        try:
            time.sleep(max(0.2, REQUEST_INTERVAL * 0.6))
            fetch_etf_kline(item["code"], "intraday", force=force)
            ok += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{item['code']}:{exc}")
    return {"ok": ok, "total": len(ETF_BASKET), "errors": errors[:8]}


def _fetch_sina_klines(item: dict, datalen: int = HIST_FETCH) -> pd.DataFrame:
    symbol = _sina_symbol(item)
    resp = _session.get(
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData",
        params={"symbol": symbol, "scale": 240, "ma": "no", "datalen": datalen},
        headers={"Referer": "https://finance.sina.com.cn/"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    rows = resp.json()
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{symbol} 无K线")
    records = []
    for row in rows:
        close = float(row["close"])
        volume = float(row["volume"])  # 股
        amount = volume * close
        records.append({
            "date": str(row["day"])[:10],
            "code": item["code"],
            "close": close,
            "volume": volume,
            "amount": amount,
        })
    return pd.DataFrame(records)


def _read_sh_index_cache() -> pd.DataFrame:
    if not SH_INDEX_CACHE.exists():
        return pd.DataFrame(columns=["date", "close", "change_pct"])
    try:
        df = pd.read_csv(SH_INDEX_CACHE)
        if "date" not in df.columns or "close" not in df.columns:
            return pd.DataFrame(columns=["date", "close", "change_pct"])
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        return df.sort_values("date").drop_duplicates("date", keep="last")
    except Exception:
        return pd.DataFrame(columns=["date", "close", "change_pct"])


def _write_sh_index_cache(df: pd.DataFrame) -> None:
    _ensure_cache_dir()
    tmp = SH_INDEX_CACHE.with_suffix(".tmp")
    out = df.sort_values("date").drop_duplicates("date", keep="last")
    out.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, SH_INDEX_CACHE)


def refresh_sh_index_history(force: bool = False) -> tuple[pd.DataFrame, str]:
    """上证指数日K收盘，用于与篮子成交额对比。"""
    cached = _read_sh_index_cache()
    today = datetime.now().strftime("%Y-%m-%d")
    enough = len(cached) >= MIN_HISTORY_BARS
    has_today = bool(len(cached) and cached["date"].iloc[-1] == today)
    if not force and enough and has_today:
        return cached, "cache"

    try:
        time.sleep(REQUEST_INTERVAL)
        item = {"code": SH_INDEX_CODE, "market": "sh", "name": SH_INDEX_NAME}
        raw = _fetch_sina_klines(item, datalen=HIST_FETCH)
        raw = raw.sort_values("date")
        prev = raw["close"].shift(1)
        raw["change_pct"] = ((raw["close"] / prev) - 1.0) * 100.0
        out = raw[["date", "close", "change_pct"]].copy()
        if len(cached):
            out = pd.concat([cached, out], ignore_index=True)
            out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
            out = out.drop_duplicates("date", keep="last")
        _write_sh_index_cache(out)
        return out.sort_values("date").reset_index(drop=True), "live"
    except Exception as exc:  # noqa: BLE001
        if len(cached):
            return cached, f"cache:{exc}"
        return cached, str(exc)


def _fetch_em_amount_klines(item: dict, limit: int = HIST_FETCH) -> pd.DataFrame:
    """东财日 K：官方成交额（元），与「成交额分位」口径一致。失败抛异常由调用方降级。"""
    df = _download_em_klines(item, "day", limit=limit)
    out = pd.DataFrame({
        "date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
        "code": item["code"],
        "close": df["close"].astype(float),
        "volume": df["volume"].astype(float) if "volume" in df else None,
        "amount": df["amount"].astype(float) if "amount" in df else None,
    })
    out = out.dropna(subset=["amount"])
    if not len(out):
        raise ValueError("东财日K无成交额")
    return out


def _latest_complete_trade_date() -> str | None:
    """最近一个已收盘交易日（收盘 15:05 前算上一日），用来判断缓存是否过期。"""
    now = datetime.now()
    from trading_calendar import latest_trading_day

    day = now.date()
    if is_trading_day(day) and (now.hour, now.minute) < (15, 5):
        day = latest_trading_day(day - timedelta(days=1))
    else:
        day = latest_trading_day(day)
    return day.strftime("%Y-%m-%d")


def _amount_cache_stale(cached: pd.DataFrame) -> bool:
    """缓存里最后一个交易日是否明显落后于真实最近交易日。

    旧实现判「今日已有」再跳过；但「今日」记的是 build_payload 写入的那一行，
    一旦某天只补了一两只，之后就会永远跳过，图表卡在几天前（实测卡在 12-14，
    而 12-11 的真实成交额直到下一次强制刷新前都不会来）。
    """
    if not len(cached):
        return True
    last = str(cached["date"].max())
    target = _latest_complete_trade_date()
    if not target:
        return True
    if last >= target:
        return False
    try:
        gap = (datetime.strptime(target, "%Y-%m-%d") - datetime.strptime(last, "%Y-%m-%d")).days
    except ValueError:
        return True
    return gap > AMOUNT_STALE_DAYS


def refresh_amount_history(force: bool = False) -> tuple[pd.DataFrame, list[str]]:
    """刷新各 ETF 日成交额缓存。

    数据源优先级：东财日K（官方成交额）→ 新浪日K（量×价近似）。
    旧实现只走新浪，官方额不可用；一旦想用官方额又拿不到，就会整块报错，
    所以这里逐只降级、逐只记录错误，不让单只失败拖垮整批。
    """
    cached = _read_amount_cache()
    errors: list[str] = []
    frames = [cached] if len(cached) else []
    asof = _latest_complete_trade_date()

    counts: dict[str, int] = {}
    last_dates: dict[str, str] = {}
    if len(cached):
        counts = cached.groupby("code")["date"].nunique().to_dict()
        last_dates = cached.groupby("code")["date"].max().to_dict()

    for item in ETF_BASKET:
        code = item["code"]
        enough = int(counts.get(code, 0)) >= MIN_HISTORY_BARS
        up_to_date = bool(asof) and last_dates.get(code, "") >= (asof or "")
        # 只有「该标的已够长且已到最近交易日」才跳过；否则一律补拉
        if not force and enough and up_to_date:
            continue
        df = None
        try:
            time.sleep(REQUEST_INTERVAL)
            df = _fetch_em_amount_klines(item, limit=HIST_FETCH)
            df["source"] = "eastmoney"
        except Exception as em_exc:  # noqa: BLE001
            try:
                time.sleep(REQUEST_INTERVAL)
                df = _fetch_sina_klines(item, datalen=HIST_FETCH)
                df["source"] = "sina"
                errors.append(f"{code}:东财成交额不可用，已用新浪量×价近似")
            except Exception as sina_exc:  # noqa: BLE001
                errors.append(f"{code}:{em_exc} / sina:{sina_exc}")
                continue
        if df is not None and len(df):
            frames.append(df)

    if not frames:
        return cached, errors
    merged = pd.concat(frames, ignore_index=True)
    merged["code"] = merged["code"].astype(str).str.zfill(6)
    merged["date"] = pd.to_datetime(merged["date"]).dt.strftime("%Y-%m-%d")
    merged = merged.drop_duplicates(["code", "date"], keep="last")
    # 上不封顶：保留接口能给到的全部历史
    _write_amount_cache(merged)
    return merged, errors


def _avg_amount(history: pd.DataFrame, code: str, exclude_date: str | None) -> float | None:
    sub = history[history["code"] == code].sort_values("date")
    if exclude_date:
        sub = sub[sub["date"] < exclude_date]
    tail = sub.tail(LOOKBACK)
    if len(tail) < max(5, LOOKBACK // 2):
        return None
    return float(tail["amount"].mean())


def _status_text(
    anomaly_counts: dict,
    basket_ratio: float | None,
    share_flow: float | None,
    basket_level: str | None = None,
) -> str:
    """状态只反映成交放量。份额估算另见 share_flow，不盖过成交结论。

    篮子口径跟个股一样以「近两年分位」为主（basket_level 由 _anomaly_level 给出），
    不再单用量比，否则会出现「12 只个股异常、整体却显示成交平静」。
    """
    _ = share_flow
    alerts = anomaly_counts.get("异常放量", 0)
    watches = anomaly_counts.get("放量观察", 0)
    basket = basket_level or _anomaly_level(basket_ratio)
    half = max(1, sum(anomaly_counts.values()) // 2)
    if basket == "异常放量" or alerts >= 3 or (alerts >= 1 and alerts + watches >= half):
        return "篮子异常放量"
    if basket == "放量观察" or alerts >= 1 or watches >= 3:
        return "放量观察"
    if basket == "缩量" or (basket_ratio is not None and basket_ratio < 0.7):
        return "整体缩量"
    return "成交平静"


def _snapshot_trade_date() -> str:
    """份额快照应记到哪个交易日。

    盘中/收盘前拉到的是「今天」，但收盘后当天份额要等登记结算，
    所以记到「最近一个已收盘交易日」，保证相邻两天的 Δ份额 是整日口径。
    """
    from trading_calendar import latest_trading_day

    now = datetime.now()
    day = now.date()
    if is_trading_day(day) and (now.hour, now.minute) < (15, 5):
        day = latest_trading_day(day - timedelta(days=1))
    else:
        day = latest_trading_day(day)
    return day.strftime("%Y-%m-%d")


def _shares_from_quotes(quotes: dict[str, dict]) -> list[dict]:
    """用行情自带的规模/市值字段估算 ETF 总份额。

    腾讯 f72「基金规模」= 基金资产净值（元），份额 ≈ 规模 ÷ 现价，与交易所份额误差在 1% 内；
    东财 f20/f21 是「总市值」口径，份额 = 市值 ÷ 现价，也是同义。
    """
    rows = []
    for item in ETF_BASKET:
        q = quotes.get(item["code"]) or {}
        price = q.get("price")
        if not price:
            continue
        base = q.get("net_assets") or q.get("mkt_cap")
        if not base:
            continue
        try:
            shares = float(base) / float(price)
        except (TypeError, ValueError, ZeroDivisionError):
            continue
        if shares <= 0:
            continue
        source = "fund_scale" if q.get("net_assets") else "mkt_cap_proxy"
        rows.append({"date": "", "code": item["code"], "shares": shares, "source": source})
    return rows


def _read_share_cache() -> pd.DataFrame:
    if not SHARE_CACHE.exists():
        return pd.DataFrame(columns=["date", "code", "shares", "source"])
    try:
        df = pd.read_csv(SHARE_CACHE, dtype={"code": str})
        if not {"date", "code", "shares"}.issubset(df.columns):
            raise ValueError("列不全")
        df["code"] = df["code"].astype(str).str.zfill(6)
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        return df.drop_duplicates(["date", "code"], keep="last").sort_values(["date", "code"])
    except Exception:  # noqa: BLE001
        return pd.DataFrame(columns=["date", "code", "shares", "source"])


def _try_share_snapshot(quotes: dict[str, dict], trade_date: str | None = None) -> tuple[pd.DataFrame, str]:
    """追加当日份额快照；拉不到就沿用已有缓存，不再用「日期错位」的行情顶上去。

    必须在盘中/收盘后第一次刷新就记下来：份额面板要的是 **Δ份额**，
    如果只在收盘后才记，则今天永远只有一个点，Δ 只能跨好几天算，金额被放大数倍。
    同一交易日多次刷新会覆盖（keep="last"），不会把累计样本撑大。
    """
    _ensure_cache_dir()
    existing = _read_share_cache()
    fresh_rows = _shares_from_quotes(quotes)

    # 历史里迁移期留下的「总市值÷现价」代理（数值约放大 4 倍），不能和新的
    # 「基金规模÷现价」混在一条线里，否则第一次出现会算出巨额假申购。
    if len(existing) and "source" in existing.columns:
        bad = existing["source"] == "mkt_cap_proxy"
        if bad.any():
            existing = existing[~bad].reset_index(drop=True)

    if not fresh_rows:
        return existing, "份额代理暂缺（行情未带回基金规模）"

    fresh = pd.DataFrame(fresh_rows)
    # 快照记到「实际成交日」，保证相邻快照之间的 Δ份额 是整日口径
    snap_date = trade_date or _snapshot_trade_date()
    fresh["date"] = snap_date

    merged = pd.concat([existing, fresh], ignore_index=True)
    merged = merged.drop_duplicates(["date", "code"], keep="last")
    merged = merged.sort_values(["date", "code"]).reset_index(drop=True)
    merged = merged[pd.to_numeric(merged["shares"], errors="coerce").fillna(0) > 0].reset_index(drop=True)
    tmp = SHARE_CACHE.with_suffix(".tmp")
    merged.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, SHARE_CACHE)

    dates = sorted(merged["date"].unique())
    if len(dates) < 2:
        return merged, f"份额已记录（{snap_date}），需至少两个交易日快照才能算 Δ份额"
    prev = dates[-2]
    try:
        gap = (datetime.strptime(snap_date, "%Y-%m-%d") - datetime.strptime(prev, "%Y-%m-%d")).days
    except ValueError:
        gap = 0
    span = "（上一快照 %s，跨 %d 天）" % (prev, gap) if gap > 1 else ""
    return merged, f"份额代理：腾讯/东财基金规模 ÷ 现价（{snap_date}→{prev}）{span}"


def _quote_amount_sum(quotes: dict[str, dict]) -> float:
    total = 0.0
    for q in quotes.values():
        amount = q.get("amount")
        if amount is not None and amount > 0:
            total += float(amount)
    return total


def _missing_quote_codes(quotes: dict[str, dict]) -> list[str]:
    """观察池里没有拿到有效成交额的标的。

    旧实现只判断「合计成交额 > 0」，导致少抓一两只（接口偶发失败）时
    篮子合计悄悄变小，页面上完全看不出问题（实测 510300 整只缺失，
    合计 372 亿 vs 真实 428 亿，没有任何提示）。
    """
    missing = []
    for item in ETF_BASKET:
        q = quotes.get(item["code"]) or {}
        amount = q.get("amount")
        if amount is None or float(amount) <= 0:
            missing.append(item["code"])
    return missing


def _basket_daily_amounts(history: pd.DataFrame) -> pd.DataFrame:
    if history is None or not len(history):
        return pd.DataFrame(columns=["date", "amount"])
    codes = {x["code"] for x in ETF_BASKET}
    sub = history[history["code"].isin(codes)]
    if not len(sub):
        return pd.DataFrame(columns=["date", "amount"])
    return (
        sub.groupby("date", as_index=False)["amount"]
        .sum()
        .sort_values("date")
        .reset_index(drop=True)
    )


def _complete_basket_dates(grouped: pd.DataFrame) -> set[str]:
    """篮子合计里「成交额已完整」的交易日集合。

    用近 20 个正成交日的中位数作参照：低于它 20%（且低于 50 亿）的日子视为
    开盘初/尾盘残缺，不参与分位、量比和「最近交易日」判定。
    旧实现只在取「最近交易日」时过滤，分位和量比照常拿残缺日去比，
    结果出现「分位 96% 却判正常」的错位。
    """
    if grouped is None or not len(grouped):
        return set()
    g = grouped[pd.to_numeric(grouped["amount"], errors="coerce").fillna(0) > 0]
    if not len(g):
        return set()
    recent = pd.to_numeric(g.tail(20)["amount"], errors="coerce").dropna()
    floor = float(recent.median()) * INCOMPLETE_DAY_RATIO if len(recent) else 0.0
    floor = max(floor, INCOMPLETE_DAY_FLOOR)
    complete = g[pd.to_numeric(g["amount"], errors="coerce") >= floor]
    return {str(d) for d in complete["date"].tolist()}


def _last_effective_trade_date(history: pd.DataFrame) -> str | None:
    """取篮子合计成交额足够完整的最近交易日（过滤开盘初残缺日）。"""
    grouped = _basket_daily_amounts(history)
    grouped = grouped[pd.to_numeric(grouped["amount"], errors="coerce").fillna(0) > 0]
    if not len(grouped):
        return None
    complete = _complete_basket_dates(grouped)
    if complete:
        return str(max(complete))
    return str(grouped["date"].iloc[-1])


def _history_day_amount(history: pd.DataFrame, day: str | None) -> float:
    if not day or history is None or not len(history):
        return 0.0
    codes = {x["code"] for x in ETF_BASKET}
    sub = history[(history["code"].isin(codes)) & (history["date"] == day)]
    if not len(sub):
        return 0.0
    return float(sub["amount"].sum())


def _quotes_usable_for_today(quotes: dict[str, dict], history: pd.DataFrame, prev_day: str | None) -> bool:
    """当日行情未成形时回退上一交易日。

    开盘前 amount=0；开盘初只有很小成交额时也不切到今日，避免整页显示近 0。
    另外：观察池有标的缺成交额时，也回退上一交易日，避免「半篮子」被当成完整日
    写进成交额缓存（那是不可逆的污染——参差的行会一直留在 amounts.csv 里）。
    """
    today_sum = _quote_amount_sum(quotes)
    if today_sum <= 0:
        return False
    if _missing_quote_codes(quotes):
        return False
    prev_sum = _history_day_amount(history, prev_day)
    now = datetime.now()
    after_close = (now.hour, now.minute) >= (15, 5)
    if after_close:
        return today_sum > 0
    # 盘中：至少达到上一日的 20%，或绝对金额超过 50 亿，才当作「当日已更新」
    if prev_sum > 0:
        return today_sum >= max(prev_sum * 0.20, 5e9)
    return today_sum >= 5e9


def _index_change_map() -> dict[str, dict]:
    """各宽基指数当日涨跌（新浪指数行情），供「下跌放量 / 上涨放量」区分使用。"""
    codes = ",".join(f"{m}{c}" for c, (m, _n) in _INDEX_QUOTES.items())
    out: dict[str, dict] = {}
    try:
        resp = _session.get(
            "https://hq.sinajs.cn/list=" + codes,
            headers={"Referer": "https://finance.sina.com.cn/"},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="ignore")
    except Exception:  # noqa: BLE001
        return out
    for line in text.splitlines():
        if '="' not in line:
            continue
        left, right = line.split('="', 1)
        sym = left.split("_")[-1]
        parts = right.rstrip('";').split(",")
        if len(parts) < 4:
            continue
        try:
            cur = float(parts[3])
            prev = float(parts[2])
        except (TypeError, ValueError):
            continue
        if not prev:
            continue
        name = _INDEX_QUOTES.get(sym[2:], (None, sym))[1]
        out[name] = {
            "close": _num(cur, 2),
            "change_pct": _num((cur / prev - 1.0) * 100, 2),
        }
    return out


def build_payload(force: bool = False) -> dict:
    quotes, quote_status = fetch_quotes()
    history, hist_errors = refresh_amount_history(force=force)
    sh_index, sh_status = refresh_sh_index_history(force=force)
    if sh_status not in ("live", "cache"):
        hist_errors.append(f"上证指数:{sh_status}")

    asof = datetime.now().strftime("%Y-%m-%d %H:%M")
    # 用「有有效成交额」的最近交易日；开盘前东财常返回 amount=0，不能当作成交日
    hist_dates = sorted(history["date"].unique()) if len(history) else []
    trade_date = _last_effective_trade_date(history) or (
        hist_dates[-1] if hist_dates else datetime.now().strftime("%Y-%m-%d")
    )
    today = datetime.now().strftime("%Y-%m-%d")
    quotes_usable = _quotes_usable_for_today(quotes, history, trade_date)
    if quotes and quotes_usable:
        # 若行情有成交额，把今日点写入缓存以便量比含今日
        # 东财 f5 多为「手」；新浪为「股」；腾讯为「手」
        vol_as_lot = quote_status in ("eastmoney", "tencent")
        today_rows = []
        for item in ETF_BASKET:
            q = quotes.get(item["code"]) or {}
            amount = q.get("amount")
            if amount is not None and amount > 0 and q.get("price"):
                vol = q.get("volume") or 0
                today_rows.append({
                    "date": today,
                    "code": item["code"],
                    "close": q["price"],
                    "volume": vol * 100 if vol_as_lot else vol,
                    "amount": amount,
                })
        if today_rows:
            history = pd.concat([history, pd.DataFrame(today_rows)], ignore_index=True)
            history = history.drop_duplicates(["code", "date"], keep="last")
            _write_amount_cache(history)
            trade_date = today
    elif len(history):
        # 清掉开盘初写入的残缺「今日」点，保证展示回退到上一完整交易日
        cleaned = history[history["date"] != today]
        if len(cleaned) != len(history):
            history = cleaned
            _write_amount_cache(history)
            trade_date = _last_effective_trade_date(history) or trade_date

    # ---- 篮子合计序列：先算完整度，再用同一份数据算分位/量比，避免两套口径打架 ----
    hist_agg = _basket_daily_amounts(history)
    hist_agg = hist_agg[pd.to_numeric(hist_agg["amount"], errors="coerce").fillna(0) > 0] if len(hist_agg) else hist_agg
    complete_dates = _complete_basket_dates(hist_agg) if len(hist_agg) else set()
    if len(hist_agg) and complete_dates:
        last_complete = str(hist_agg.loc[hist_agg["date"].isin(complete_dates), "date"].max())
        if trade_date == today and last_complete != today and not quotes_usable:
            trade_date = last_complete
    basket_pct_by_date: dict[str, float | None] = {}
    basket_ratio_by_date: dict[str, float | None] = {}
    if len(hist_agg):
        seq_amts = hist_agg["amount"].tolist()
        seq_dates = hist_agg["date"].tolist()
        for i, (d, amt) in enumerate(zip(seq_dates, seq_amts)):
            if d not in complete_dates:
                basket_pct_by_date[d] = None
                basket_ratio_by_date[d] = None
                continue
            window = seq_amts[max(0, i - LOOKBACK):i]
            avg = (sum(window) / len(window)) if len(window) >= max(5, LOOKBACK // 2) else None
            hist_for_pct = seq_amts[max(0, i - PCT_WINDOW):i]
            basket_pct_by_date[d] = (
                _percentile(amt, hist_for_pct) if len(hist_for_pct) >= LOOKBACK else None
            )
            basket_ratio_by_date[d] = (amt / avg) if avg else None

    # 份额快照：此时 trade_date 已是确定的成交日，快照记到这一天，Δ份额 才是整日口径
    share_df, share_note = _try_share_snapshot(quotes, trade_date)

    items = []
    anomaly_counts = {"异常放量": 0, "放量观察": 0, "缩量": 0, "正常": 0, "未知": 0}
    total_amount = 0.0
    total_main = 0.0
    main_net_n = 0  # 有主力净额数据的标的数：0 表示当前行情源不带该字段（不是「净额 0」）
    avg_sum = 0.0  # 各标的 20 日均额之和，用于篮子量比
    using_live_quotes = bool(quotes_usable and trade_date == datetime.now().strftime("%Y-%m-%d"))

    # 份额变动
    share_flow_total = 0.0
    share_flow_n = 0
    share_dates = sorted(share_df["date"].unique()) if len(share_df) else []
    prev_share_date = share_dates[-2] if len(share_dates) >= 2 else None
    cur_share_date = share_dates[-1] if share_dates else None

    for item in ETF_BASKET:
        code = item["code"]
        q = quotes.get(code) or {}
        amount = q.get("amount") if using_live_quotes else None
        # 开盘前 amount=0 视为无效，回退上一交易日历史成交额
        if amount is None or amount <= 0:
            amount = None
            if len(history):
                row = history[(history["code"] == code) & (history["date"] == trade_date)]
                if len(row):
                    amount = float(row.iloc[-1]["amount"])
        hist_close = None
        if len(history):
            row = history[(history["code"] == code) & (history["date"] == trade_date)]
            if len(row) and pd.notna(row.iloc[-1].get("close")):
                hist_close = float(row.iloc[-1]["close"])
        avg20 = _avg_amount(history, code, exclude_date=trade_date)
        ratio = (amount / avg20) if (amount is not None and avg20) else None
        # 个股沿用篮子当日的分位，保证「个股没报异常、篮子却报异常」这种矛盾不再出现
        pct_today = basket_pct_by_date.get(trade_date)
        level = _anomaly_level(ratio, pct_today)
        anomaly_counts[level] = anomaly_counts.get(level, 0) + 1

        if amount is not None:
            total_amount += amount
        main_net = q.get("main_net") if using_live_quotes else None
        if main_net is not None:
            total_main += main_net
            main_net_n += 1
        if avg20:
            avg_sum += avg20

        share_now = share_prev = share_delta = flow = None
        if cur_share_date and len(share_df):
            cur = share_df[(share_df["code"] == code) & (share_df["date"] == cur_share_date)]
            if len(cur):
                share_now = float(cur.iloc[-1]["shares"])
            if prev_share_date:
                prev = share_df[(share_df["code"] == code) & (share_df["date"] == prev_share_date)]
                if len(prev) and share_now is not None:
                    share_prev = float(prev.iloc[-1]["shares"])
                    share_delta = share_now - share_prev
                    px = q.get("price") or hist_close
                    if px:
                        flow = share_delta * float(px)
                        share_flow_total += flow
                        share_flow_n += 1

        items.append({
            "code": code,
            "name": item["name"],  # 固定用观察池名，避免行情源把名字截断成「沪深300」「创业板」
            "index": item["index"],
            "core": bool(item["core"]),
            "price": q.get("price") if q.get("price") is not None else _num(hist_close, 3),
            "change_pct": q.get("change_pct") if using_live_quotes else None,
            "amount": _num(amount, 0),
            "amount_yi": _num((amount or 0) / 1e8, 2) if amount is not None else None,
            "avg20": _num(avg20, 0),
            "avg20_yi": _num((avg20 or 0) / 1e8, 2) if avg20 is not None else None,
            "ratio": _num(ratio, 2),
            "percentile": _num(pct_today, 1) if pct_today is not None else None,
            "anomaly": level,
            "main_net": main_net,
            "main_net_yi": _num((main_net or 0) / 1e8, 2) if main_net is not None else None,
            "shares": _num(share_now, 0),
            "share_delta": _num(share_delta, 0),
            "flow_est": _num(flow, 0),
            "flow_est_yi": _num((flow or 0) / 1e8, 2) if flow is not None else None,
        })

    # 核心四只置顶，其余按成交额
    items.sort(key=lambda x: (0 if x["core"] else 1, -(x["amount"] or 0)))

    basket_avg = avg_sum if avg_sum else None
    basket_ratio = (total_amount / basket_avg) if (basket_avg and total_amount) else None
    basket_pct = basket_pct_by_date.get(trade_date)
    basket_level = _anomaly_level(basket_ratio, basket_pct)
    share_flow = share_flow_total if share_flow_n else None
    main_net_available = main_net_n > 0

    # 核心四只同步度：沪深300 四只里同时放量的只数，用于区分「指数级资金」与单只尖峰
    core_items = [it for it in items if it["core"]]
    core_alerts = sum(1 for it in core_items if it["anomaly"] == "异常放量")
    core_watches = sum(1 for it in core_items if it["anomaly"] in ("异常放量", "放量观察"))
    core_resonance = {
        "alerts": core_alerts,
        "watches": core_watches,
        "total": len(core_items),
        "label": (
            "四只同步异常" if core_alerts == len(core_items) and len(core_items)
            else "多只异常" if core_alerts >= 2
            else "同步放量观察" if core_watches >= 3
            else "未同步"
        ),
    }

    # 指数涨跌：分指数卡片与「下跌放量 / 上涨放量」判定共用
    try:
        index_quotes = _index_change_map()
    except Exception:  # noqa: BLE001
        index_quotes = {}

    # 按指数汇总今日成交
    by_index: dict[str, dict] = {}
    for it in items:
        bucket = by_index.setdefault(it["index"], {"index": it["index"], "amount": 0.0, "main_net": 0.0, "alerts": 0})
        bucket["amount"] += it["amount"] or 0
        bucket["main_net"] += it["main_net"] or 0
        if it["anomaly"] == "异常放量":
            bucket["alerts"] += 1
    index_rows = []
    for name in _INDEX_ORDER:
        if name not in by_index:
            continue
        b = by_index[name]
        iq = index_quotes.get(name) or {}
        index_rows.append({
            "index": name,
            "amount_yi": _num(b["amount"] / 1e8, 2),
            "main_net_yi": (
                _num(b["main_net"] / 1e8, 2) if (using_live_quotes and main_net_available) else None
            ),
            "alerts": b["alerts"],
            "change_pct": iq.get("change_pct"),
            "close": iq.get("close"),
        })

    # 整体宽基成交额时间序列（篮子合计，全历史）+ 上证指数对齐
    aggregate_series = {
        "dates": [],
        "amount_yi": [],
        "avg20_yi": [],
        "ratio": [],
        "percentile": [],
        "anomaly": [],
        "sh_close": [],
        "sh_change_pct": [],
    }
    sh_map: dict[str, tuple[float | None, float | None]] = {}
    if len(sh_index):
        for _, row in sh_index.iterrows():
            chg = row["change_pct"] if "change_pct" in row and pd.notna(row["change_pct"]) else None
            sh_map[str(row["date"])] = (
                float(row["close"]) if pd.notna(row["close"]) else None,
                float(chg) if chg is not None else None,
            )

    if len(hist_agg):
        # 与上面 basket_pct_by_date / basket_ratio_by_date 同一份序列、同一套完整度过滤，
        # 保证「KPI 里说的量比」和「图表柱色」不会是两套口径
        for d, amt in zip(hist_agg["date"].tolist(), hist_agg["amount"].tolist()):
            ratio = basket_ratio_by_date.get(d)
            pct = basket_pct_by_date.get(d)
            level = _anomaly_level(ratio, pct)
            sh_close, sh_chg = sh_map.get(d, (None, None))
            aggregate_series["dates"].append(d)
            aggregate_series["amount_yi"].append(_num(amt / 1e8, 2))
            aggregate_series["avg20_yi"].append(_num((amt / ratio) / 1e8, 2) if ratio else None)
            aggregate_series["ratio"].append(_num(ratio, 2))
            aggregate_series["percentile"].append(_num(pct, 1) if pct is not None else None)
            aggregate_series["anomaly"].append(level)
            aggregate_series["sh_close"].append(_num(sh_close, 2) if sh_close is not None else None)
            aggregate_series["sh_change_pct"].append(_num(sh_chg, 2) if sh_chg is not None else None)

    # 近一个月异常状态（约 22 个交易日）
    recent_month = _build_recent_month(aggregate_series)

    alerts = [it for it in items if it["anomaly"] in ("异常放量", "放量观察")]
    hist_span = {
        "start": (aggregate_series["dates"][0] if aggregate_series["dates"] else None),
        "end": (aggregate_series["dates"][-1] if aggregate_series["dates"] else None),
        "bars": len(aggregate_series["dates"]),
    }

    return {
        "generated_at": asof,
        "trade_date": trade_date,
        "quote_status": (
            quote_status if using_live_quotes
            else f"{quote_status} · 回退上一交易日" if quotes else quote_status
        ),
        "using_live_quotes": using_live_quotes,
        "share_note": share_note,
        "share_dates": {"prev": prev_share_date, "curr": cur_share_date},
        "hist_errors": hist_errors[:8],
        "sh_index_status": sh_status,
        "hist_span": hist_span,
        "thresholds": {
            "watch": ANOMALY_WATCH,
            "alert": ANOMALY_ALERT,
            "lookback": LOOKBACK,
            "pct_watch": PCT_WATCH,
            "pct_alert": PCT_ALERT,
            "month_bars": MONTH_BARS,
        },
        "summary": {
            "status": _status_text(anomaly_counts, basket_ratio, share_flow, basket_level),
            "total_amount_yi": _num(total_amount / 1e8, 2),
            "basket_avg20_yi": _num((basket_avg or 0) / 1e8, 2) if basket_avg else None,
            "basket_ratio": _num(basket_ratio, 2),
            "basket_percentile": _num(basket_pct, 1) if basket_pct is not None else None,
            "basket_anomaly": basket_level,
            "core_resonance": core_resonance,
            "main_net_yi": (
                _num(total_main / 1e8, 2) if main_net_available else None
            ),
            "main_net_available": main_net_available,
            "share_flow_yi": _num((share_flow or 0) / 1e8, 2) if share_flow is not None else None,
            "anomaly_counts": anomaly_counts,
            "alert_count": anomaly_counts.get("异常放量", 0),
            "watch_count": anomaly_counts.get("放量观察", 0),
        },
        "recent_month": recent_month,
        "alerts": alerts,
        "items": items,
        "by_index": index_rows,
        "aggregate": aggregate_series,
        "scoring": {
            "primary": "percentile",
            "pct_window": PCT_WINDOW,
            "pct_watch": PCT_WATCH,
            "pct_alert": PCT_ALERT,
        },
        "kline_meta": {
            "default_code": (alerts[0]["code"] if alerts else (items[0]["code"] if items else "510300")),
            "default_period": "intraday",
            "periods": [{"key": k, "label": KLINE_PERIOD_LABELS[k]} for k in KLINE_PERIODS],
            "basket": [
                {
                    "code": it["code"],
                    "name": it["name"],
                    "index": it["index"],
                    "core": bool(it["core"]),
                    "anomaly": it.get("anomaly"),
                    "ratio": it.get("ratio"),
                    "percentile": it.get("percentile"),
                    "amount_yi": it.get("amount_yi"),
                }
                for it in items
            ],
        },
    }


def save_payload_cache(payload: dict) -> None:
    """统一全量缓存：页面只读这份，不再在打开时抓取。"""
    FULL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PAYLOAD_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, PAYLOAD_CACHE)


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口：由 update.run_update / POST /api/refresh 调用。

    首页异常提醒依赖成交额历史与行情（build_payload）。
    日K / 分时不在这里预拉，打开国家队页时走 /api/guojia-dui/kline。
    成交额在本地已含今日且样本足够时跳过，缺了再补。
    """
    started = time.perf_counter()
    payload = build_payload(force=False)
    save_payload_cache(payload)
    summary = payload.get("summary") or {}
    elapsed = time.perf_counter() - started
    note = {
        "ok": True,
        "status": summary.get("status") or "",
        "trade_date": payload.get("trade_date") or "",
        "bars": (payload.get("hist_span") or {}).get("bars"),
        "kline_deferred": True,
        "seconds": round(elapsed, 2),
        "error": "；".join(payload.get("hist_errors") or []),
    }
    if not quiet:
        print(
            f"[全量] 国家队 {payload.get('trade_date') or '—'} "
            f"{summary.get('status') or '—'} "
            f"样本 {(payload.get('hist_span') or {}).get('bars') or 0} 日 · "
            f"K线按需加载 {elapsed:.1f}s"
        )
    return note


def load_payload_cache() -> dict | None:
    if not PAYLOAD_CACHE.exists():
        return None
    try:
        data = json.loads(PAYLOAD_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _build_recent_month(aggregate_series: dict) -> dict:
    dates = aggregate_series.get("dates") or []
    if not dates:
        return {
            "status": "数据不足",
            "start": None,
            "end": None,
            "bars": 0,
            "alert_days": 0,
            "watch_days": 0,
            "quiet_days": 0,
            "max_ratio": None,
            "max_ratio_date": None,
            "streak": 0,
            "days": [],
            "note": "尚无合计成交序列",
        }

    n = min(MONTH_BARS, len(dates))
    start_i = len(dates) - n
    days = []
    alert_days = watch_days = quiet_days = 0
    max_ratio = None
    max_ratio_date = None
    for i in range(start_i, len(dates)):
        level = aggregate_series["anomaly"][i]
        ratio = aggregate_series["ratio"][i]
        pct = aggregate_series["percentile"][i]
        if level == "异常放量":
            alert_days += 1
        elif level == "放量观察":
            watch_days += 1
        else:
            quiet_days += 1
        if ratio is not None and (max_ratio is None or ratio > max_ratio):
            max_ratio = ratio
            max_ratio_date = dates[i]
        if level in ("异常放量", "放量观察"):
            days.append({
                "date": dates[i],
                "amount_yi": aggregate_series["amount_yi"][i],
                "ratio": ratio,
                "percentile": pct,
                "anomaly": level,
            })

    # 最近连续异常/观察天数（从末日往前）
    streak = 0
    for i in range(len(dates) - 1, start_i - 1, -1):
        if aggregate_series["anomaly"][i] in ("异常放量", "放量观察"):
            streak += 1
        else:
            break

    if alert_days >= 3 or (alert_days >= 1 and streak >= 3):
        status = "近月多日异常放量"
    elif alert_days >= 1:
        status = "近月出现异常放量"
    elif watch_days >= 5:
        status = "近月放量偏多"
    elif watch_days >= 1:
        status = "近月偶发放量观察"
    else:
        status = "近月成交平静"

    return {
        "status": status,
        "start": dates[start_i],
        "end": dates[-1],
        "bars": n,
        "alert_days": alert_days,
        "watch_days": watch_days,
        "quiet_days": quiet_days,
        "max_ratio": _num(max_ratio, 2),
        "max_ratio_date": max_ratio_date,
        "streak": streak,
        "days": list(reversed(days)),  # 新→旧
        "note": (
            f"统计最近 {n} 个交易日；异常=量比≥{ANOMALY_ALERT}×或近两年分位≥{PCT_ALERT}%；"
            f"观察=量比≥{ANOMALY_WATCH}×或近两年分位≥{PCT_WATCH}%"
        ),
    }
