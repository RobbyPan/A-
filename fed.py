# -*- coding: utf-8 -*-
"""美联储观察：议息概率（FedWatch 近似）+ 双支柱指标 + FOMC 日历 + 关联外围。"""

from __future__ import annotations

import json
import math
import re
import time
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path

import requests

from config import DATA_DIR, REQUEST_INTERVAL, REQUEST_TIMEOUT, ROOT, USER_AGENT

CACHE_DIR = DATA_DIR / "raw" / "fed"
FULL_DIR = DATA_DIR / "full"
PAYLOAD_CACHE = FULL_DIR / "fed.json"
SEED_PATH = ROOT / "seed" / "fed_seed.json"

CME_SETTLE_URLS = (
    "https://www.cmegroup.com/CmeWS/mvc/Settlements/Futures/Settlements/305/FUT",
)
CME_TIMEOUT = 3  # 金十失败后的短熔断；国内优先金十，不再每次先等 CME
CME_PRODUCT_ID = 305  # 30-Day Fed Funds (ZQ)

# 金十「据CME美联储观察」快讯（国内可达）；按时间倒序尝试
JIN10_FLASH_IDS = (
    "20261207060346944800",  # 2026-12-07
    "20261204060332932800",  # 2026-12-04
    "20261203060348418800",  # 2026-12-03
    "20261202211432697800",  # 2026-12-02 盘中
    "20261201060341989800",  # 2026-12-01
)
JIN10_FLASH_CACHE = CACHE_DIR / "jin10_flash_ids.json"

TE_HOSTS = (
    "https://zh.tradingeconomics.com",
    "https://tradingeconomics.com",
)

# TradingEconomics 路径 → 本页指标
TE_INDICATORS = [
    {
        "key": "core_pce",
        "name": "核心 PCE 环比",
        "paths": [
            "united-states/core-pce-price-index-mom",
            "united-states/core-pce-price-index",
        ],
        "pillar": "通胀",
        "higher": "hawkish",  # 更高更鹰
        "unit": "%",
        "hint": "Fed 最看重的通胀指标（环比）；偏高且粘性→偏鹰，连续放缓→偏鸽。同比页若不可用时以环比为准。",
    },
    {
        "key": "core_cpi",
        "name": "核心 CPI 同比",
        "paths": ["united-states/core-inflation-rate"],
        "pillar": "通胀",
        "higher": "hawkish",
        "unit": "%",
        "hint": "市场高频关注的通胀；粘性/回升→难降息，明显回落→降息预期升温。",
    },
    {
        "key": "cpi",
        "name": "CPI 同比",
        "paths": ["united-states/inflation-cpi"],
        "pillar": "通胀",
        "higher": "hawkish",
        "unit": "%",
        "hint": "含食品能源的整体通胀；波动大于核心，作交叉验证。",
    },
    {
        "key": "unrate",
        "name": "失业率",
        "paths": ["united-states/unemployment-rate"],
        "pillar": "就业",
        "higher": "dovish",  # 更高更鸽
        "unit": "%",
        "hint": "失业率明显抬升通常偏鸽；过低叠加工资升温偏鹰。",
    },
    {
        "key": "nfp",
        "name": "非农就业",
        "paths": ["united-states/non-farm-payrolls"],
        "pillar": "就业",
        "higher": "hawkish",
        "unit": "人",
        "hint": "强劲超预期偏鹰；连续疲软或大幅下修偏鸽。",
    },
    {
        "key": "ahe",
        "name": "平均时薪环比",
        "paths": ["united-states/average-hourly-earnings"],
        "pillar": "就业",
        "higher": "hawkish",
        "unit": "%",
        "hint": "工资→服务通胀传导；环比偏高偏鹰，放缓偏鸽。",
    },
    {
        "key": "claims",
        "name": "初请失业金",
        "paths": ["united-states/jobless-claims"],
        "pillar": "就业",
        "higher": "dovish",
        "unit": "人",
        "hint": "周频领先指标；快速攀升暗示就业转弱、降息预期升温。",
    },
    {
        "key": "fed_rate",
        "name": "联邦基金利率",
        "paths": ["united-states/interest-rate"],
        "pillar": "政策",
        "higher": "neutral",
        "unit": "%",
        "hint": "当前政策利率水平（Trading Economics 口径，约等于目标区间中枢）。",
    },
]

# 官方 FOMC 日程（决策日 = 会议第二天）；SEP=含经济预测/点阵图
FOMC_MEETINGS: list[dict] = [
    # 2025
    {"end": "2025-01-29", "start": "2025-01-28", "sep": False, "press": True},
    {"end": "2025-03-19", "start": "2025-03-18", "sep": True, "press": True},
    {"end": "2025-05-07", "start": "2025-05-06", "sep": False, "press": True},
    {"end": "2025-06-18", "start": "2025-06-17", "sep": True, "press": True},
    {"end": "2025-07-30", "start": "2025-07-29", "sep": False, "press": True},
    {"end": "2025-09-17", "start": "2025-09-16", "sep": True, "press": True},
    {"end": "2025-10-29", "start": "2025-10-28", "sep": False, "press": True},
    {"end": "2025-12-10", "start": "2025-12-09", "sep": True, "press": True},
    # 2026
    {"end": "2026-01-28", "start": "2026-01-27", "sep": False, "press": True},
    {"end": "2026-03-18", "start": "2026-03-17", "sep": True, "press": True},
    {"end": "2026-04-29", "start": "2026-04-28", "sep": False, "press": True},
    {"end": "2026-06-17", "start": "2026-06-16", "sep": True, "press": True},
    {"end": "2026-07-29", "start": "2026-07-28", "sep": False, "press": True},
    {"end": "2026-09-16", "start": "2026-09-15", "sep": True, "press": True},
    {"end": "2026-10-28", "start": "2026-10-27", "sep": False, "press": True},
    {"end": "2026-12-09", "start": "2026-12-08", "sep": True, "press": True},
    # 2027 前两场（便于跨年）
    {"end": "2027-01-27", "start": "2027-01-26", "sep": False, "press": True},
]

MONTH_CODES = {
    1: "JAN", 2: "FEB", 3: "MAR", 4: "APR", 5: "MAY", 6: "JUN",
    7: "JUL", 8: "AUG", 9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC",
}


def _headers(referer: str = "https://www.cmegroup.com/") -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Referer": referer,
        "Accept": "application/json,text/html,application/xhtml+xml,*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }


def _num(value, digits: int | None = 4):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("%", "")
        mult = 1.0
        if text.upper().endswith("K"):
            mult = 1_000.0
            text = text[:-1]
        elif text.upper().endswith("M"):
            mult = 1_000_000.0
            text = text[:-1]
        try:
            f = float(text) * mult
        except ValueError:
            return None
    else:
        try:
            f = float(value)
        except (TypeError, ValueError):
            return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits) if digits is not None else f


def _sleep():
    time.sleep(REQUEST_INTERVAL)


# ---------- FOMC 日历 ----------

def fomc_calendar(today: date | None = None) -> dict:
    today = today or date.today()
    rows = []
    next_meeting = None
    for item in FOMC_MEETINGS:
        end = date.fromisoformat(item["end"])
        start = date.fromisoformat(item["start"])
        # 决策公布：美东 14:00 ≈ 北京冬令时约次日 03:00 / 夏令时约 02:00
        status = "past" if end < today else ("next" if next_meeting is None else "upcoming")
        if status == "next":
            next_meeting = item["end"]
        rows.append({
            "start": item["start"],
            "end": item["end"],
            "year": end.year,
            "sep": bool(item.get("sep")),
            "press": bool(item.get("press")),
            "status": status,
            "label_bj": f"{item['end']} 美东14:00（北京约次日03:00）",
            "days_to": (end - today).days,
        })
    years = sorted({r["year"] for r in rows})
    return {
        "today": today.isoformat(),
        "next_meeting": next_meeting,
        "years": years,
        "meetings": rows,
    }


def upcoming_meetings(n: int = 5, today: date | None = None) -> list[date]:
    today = today or date.today()
    out = []
    for item in FOMC_MEETINGS:
        end = date.fromisoformat(item["end"])
        if end >= today:
            out.append(end)
        if len(out) >= n:
            break
    return out


# ---------- CME 结算价 + FedWatch 近似 ----------

def _parse_month_label(label: str) -> date | None:
    """'DEC 26' / 'DEC 2026' → 合约月第一天。"""
    if not label:
        return None
    text = re.sub(r"\s+", " ", str(label).strip().upper())
    m = re.match(r"([A-Z]{3})\s+(\d{2,4})$", text)
    if not m:
        return None
    mon = {v: k for k, v in MONTH_CODES.items()}.get(m.group(1))
    if not mon:
        return None
    yy = int(m.group(2))
    year = yy if yy >= 100 else (2000 + yy)
    return date(year, mon, 1)


def fetch_cme_settlements(force: bool = False) -> dict:
    """拉取 ZQ 结算价；失败抛错由上层回退缓存。"""
    cache_path = CACHE_DIR / "zq_settlements.json"
    if cache_path.exists() and not force:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            ts = cached.get("fetched_at") or ""
            if ts:
                age = (datetime.now() - datetime.fromisoformat(ts)).total_seconds()
                if age < 6 * 3600 and cached.get("contracts"):
                    return cached
        except (OSError, ValueError, TypeError):
            pass

    last_err: Exception | None = None
    payload = None
    for url in CME_SETTLE_URLS:
        try:
            resp = requests.get(
                url,
                headers=_headers("https://www.cmegroup.com/markets/interest-rates/stirs/30-day-federal-fund.settlements.html"),
                timeout=CME_TIMEOUT,
            )
            resp.raise_for_status()
            payload = resp.json()
            break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            _sleep()
    if payload is None:
        raise RuntimeError(f"CME 结算价不可用: {last_err}")

    rows = (
        payload.get("settlements")
        or payload.get("months")
        or payload.get("monthDataList")
        or (payload if isinstance(payload, list) else [])
    )
    contracts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        month = row.get("month") or row.get("monthCode") or row.get("expirationMonth") or ""
        if not month or "TOTAL" in str(month).upper():
            continue
        settle = _num(
            row.get("settle") or row.get("settle_value") or row.get("settlementPrice") or row.get("priorSettle"),
            4,
        )
        if settle is None:
            continue
        month_date = _parse_month_label(month)
        if month_date is None:
            continue
        contracts.append({
            "month": month,
            "month_date": month_date.isoformat(),
            "settle": settle,
            "implied_rate": round(100.0 - settle, 4),
            "volume": _num(row.get("volume"), 0),
            "open_interest": _num(
                row.get("openInterest") or row.get("open_interest") or row.get("openInterest"),
                0,
            ),
        })
    contracts.sort(key=lambda x: x["month_date"])
    if not contracts:
        raise RuntimeError("CME 结算价响应无可解析合约")
    result = {
        "trade_date": payload.get("tradeDate") or payload.get("trade_date") or payload.get("updateTime") or "",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "contracts": contracts,
        "source": "CME CmeWS Settlements 305",
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _contract_for_meeting(contracts: list[dict], meeting: date) -> dict | None:
    """议息所在月的 ZQ 合约；若无则取稍后最近月份。"""
    target = date(meeting.year, meeting.month, 1)
    exact = [c for c in contracts if c["month_date"] == target.isoformat()]
    if exact:
        return exact[0]
    later = [c for c in contracts if c["month_date"] >= target.isoformat()]
    return later[0] if later else (contracts[-1] if contracts else None)


def _implied_post_meeting_rate(
    meeting: date,
    contract: dict,
    rate_before: float,
) -> float:
    """按 FedWatch：月均隐含利率拆出会议后利率。"""
    implied_avg = float(contract["implied_rate"])
    days_in_month = monthrange(meeting.year, meeting.month)[1]
    # 会议日当天起按新利率（常见近似）
    days_before = max(0, meeting.day - 1)
    days_after = days_in_month - days_before
    if days_after <= 0:
        return implied_avg
    if days_before <= 0:
        return implied_avg
    post = (days_in_month * implied_avg - days_before * rate_before) / days_after
    return post


def _bucket_probs_from_implied(current_upper: float, implied: float, step: float = 0.25) -> list[dict]:
    """
    将单一隐含利率映射到 25bp 目标利率上限网格的概率分布（FedWatch 二叉树近似）。
    current_upper: 当前目标区间上限，如 4.00 表示 3.75–4.00。
    """
    # 关注 current_upper 上下各 4 档
    centers = [round(current_upper + i * step, 2) for i in range(-4, 5)]
    # 隐含利率落在两档之间 → 线性拆分
    # 使用「目标上限」网格：持有 = current_upper
    lo = math.floor(implied / step) * step
    hi = lo + step
    # 对齐到两位
    lo = round(lo, 2)
    hi = round(hi, 2)
    if abs(implied - lo) < 1e-9:
        raw = {lo: 1.0}
    elif abs(implied - hi) < 1e-9:
        raw = {hi: 1.0}
    else:
        # 利率越低 → 越靠近 lo
        p_hi = (implied - lo) / step
        p_lo = 1.0 - p_hi
        raw = {lo: max(0.0, p_lo), hi: max(0.0, p_hi)}

    # 扩展为完整网格（其余为 0），并裁剪极小值
    dist = []
    for upper in centers:
        lower = round(upper - step, 2)
        p = float(raw.get(upper, 0.0))
        if p < 0.001:
            p = 0.0
        dist.append({
            "lower": lower,
            "upper": upper,
            "label": f"{lower:.2f}-{upper:.2f}%",
            "probability": round(p * 100.0, 2),
        })
    # 归一化
    total = sum(x["probability"] for x in dist) or 1.0
    for x in dist:
        x["probability"] = round(x["probability"] * 100.0 / total, 2)
    # 只保留有概率或邻近档
    trimmed = [x for x in dist if x["probability"] > 0]
    if not trimmed:
        trimmed = [x for x in dist if abs(x["upper"] - current_upper) < 1e-9] or dist[4:5]
    return trimmed


def _action_from_dist(current_upper: float, dist: list[dict], step: float = 0.25) -> dict:
    """由目标利率分布推导加息/维持/降息概率。"""
    hold = cut25 = cut50 = hike25 = hike50 = other = 0.0
    for item in dist:
        p = float(item["probability"])
        diff_bp = round((item["upper"] - current_upper) / step)
        if diff_bp == 0:
            hold += p
        elif diff_bp == -1:
            cut25 += p
        elif diff_bp <= -2:
            cut50 += p
        elif diff_bp == 1:
            hike25 += p
        elif diff_bp >= 2:
            hike50 += p
        else:
            other += p
    actions = [
        {"key": "cut50", "label": "降息 ≥50bp", "probability": round(cut50, 2)},
        {"key": "cut25", "label": "降息 25bp", "probability": round(cut25, 2)},
        {"key": "hold", "label": "维持", "probability": round(hold, 2)},
        {"key": "hike25", "label": "加息 25bp", "probability": round(hike25, 2)},
        {"key": "hike50", "label": "加息 ≥50bp", "probability": round(hike50, 2)},
    ]
    if other > 0.5:
        actions.append({"key": "other", "label": "其他", "probability": round(other, 2)})
    top = max(actions, key=lambda x: x["probability"])
    return {"actions": actions, "scenario": top["label"], "scenario_prob": top["probability"]}


def compute_fedwatch(
    contracts: list[dict],
    current_upper: float,
    meetings: list[date] | None = None,
) -> dict:
    """对后续多场会议计算目标利率分布与变动概率。"""
    meetings = meetings or upcoming_meetings(4)
    rate_before = float(current_upper)
    meeting_rows = []
    for meeting in meetings:
        contract = _contract_for_meeting(contracts, meeting)
        if not contract:
            continue
        implied_post = _implied_post_meeting_rate(meeting, contract, rate_before)
        dist = _bucket_probs_from_implied(rate_before, implied_post)
        action = _action_from_dist(rate_before, dist)
        # 期望目标上限
        exp_upper = sum(x["upper"] * x["probability"] / 100.0 for x in dist)
        row = {
            "meeting_date": meeting.isoformat(),
            "contract_month": contract.get("month"),
            "futures_settle": contract.get("settle"),
            "implied_avg_rate": contract.get("implied_rate"),
            "implied_post_rate": round(implied_post, 4),
            "rate_before_upper": rate_before,
            "expected_upper": round(exp_upper, 4),
            "target_dist": dist,
            **action,
        }
        meeting_rows.append(row)
        # 下一场以期望路径为「之前利率」近似（累积路径）
        rate_before = round(exp_upper / 0.25) * 0.25
        rate_before = round(rate_before, 2)

    return {
        "current_upper": current_upper,
        "current_lower": round(current_upper - 0.25, 2),
        "meetings": meeting_rows,
    }


# ---------- 金十快讯备用（国内可达的 CME FedWatch 转载） ----------

def _actions_from_probs(hold=0.0, cut25=0.0, cut50=0.0, hike25=0.0, hike50=0.0) -> dict:
    actions = [
        {"key": "cut50", "label": "降息 ≥50bp", "probability": round(float(cut50 or 0), 2)},
        {"key": "cut25", "label": "降息 25bp", "probability": round(float(cut25 or 0), 2)},
        {"key": "hold", "label": "维持", "probability": round(float(hold or 0), 2)},
        {"key": "hike25", "label": "加息 25bp", "probability": round(float(hike25 or 0), 2)},
        {"key": "hike50", "label": "加息 ≥50bp", "probability": round(float(hike50 or 0), 2)},
    ]
    top = max(actions, key=lambda x: x["probability"])
    return {"actions": actions, "scenario": top["label"], "scenario_prob": top["probability"]}


def _parse_fedwatch_text(text: str, current_upper: float, meetings: list[date]) -> dict | None:
    """解析「据CME美联储观察」中文快讯文本 → fedwatch meetings。"""
    if not text or "美联储观察" not in text and "FedWatch" not in text:
        # 仍允许仅含概率句式的转载
        if not re.search(r"美联储.*概率", text or ""):
            return None

    def _pct(pattern: str) -> float | None:
        m = re.search(pattern, text)
        return _num(m.group(1), 2) if m else None

    # 本场（最近一次会议）变动概率；(?<!累计) 避免吃到「累计加息」句
    hold = _pct(r"维持(?:利率)?(?:不变)?的概率为\s*([0-9.]+)\s*%") or 0.0
    hike25 = _pct(r"(?<!累计)加息\s*25\s*个基点的概率为\s*([0-9.]+)\s*%")
    hike50 = _pct(r"(?<!累计)加息\s*50\s*个基点的概率为\s*([0-9.]+)\s*%")
    if hike25 is None:
        hike25 = _pct(r"加息\s*25\s*个基点的概率为\s*([0-9.]+)\s*%") or 0.0
    if hike50 is None:
        hike50 = _pct(r"加息\s*50\s*个基点的概率为\s*([0-9.]+)\s*%") or 0.0
    cut25 = _pct(r"(?<!累计)降息\s*25\s*个基点的概率为\s*([0-9.]+)\s*%") or 0.0
    cut50 = _pct(r"(?<!累计)降息\s*50\s*个基点的概率为\s*([0-9.]+)\s*%") or 0.0

    # 若正文只写了加息、没写维持，则维持 = 剩余
    named = float(hold) + float(hike25) + float(hike50) + float(cut25) + float(cut50)
    if hold == 0 and named > 0 and named <= 100.5:
        hold = max(0.0, round(100.0 - named, 2))

    if named < 1 and hold < 1:
        return None

    meeting_rows = []
    if meetings:
        first = meetings[0]
        action = _actions_from_probs(hold=hold, cut25=cut25, cut50=cut50, hike25=hike25, hike50=hike50)
        # 期望目标上限：按变动概率加权
        exp = (
            current_upper * action["actions"][2]["probability"]  # hold
            + (current_upper - 0.25) * action["actions"][1]["probability"]
            + (current_upper - 0.50) * action["actions"][0]["probability"]
            + (current_upper + 0.25) * action["actions"][3]["probability"]
            + (current_upper + 0.50) * action["actions"][4]["probability"]
        ) / 100.0
        meeting_rows.append({
            "meeting_date": first.isoformat(),
            "contract_month": None,
            "futures_settle": None,
            "implied_avg_rate": None,
            "implied_post_rate": None,
            "rate_before_upper": current_upper,
            "expected_upper": round(exp, 4),
            "target_dist": [],
            **action,
        })

        # 下一场：金十常用「到明年X月累计加息」口径 → 近似映射为该场主场景
        if len(meetings) >= 2:
            cum25 = _pct(r"累计加息\s*25\s*个基点的概(?:率为)?\s*([0-9.]+)\s*%")
            cum50 = _pct(r"累计加息\s*50\s*个基点的概率为\s*([0-9.]+)\s*%")
            cum75 = _pct(r"累计加息\s*75\s*个基点的概率为\s*([0-9.]+)\s*%")
            # 相对本场再动一次的近似：累计50≈本场+25后再+25 等，仅作路径示意
            if cum25 is not None or cum50 is not None:
                # 到下一场仍只有 +25 的概率约 cum25；再多 +25（合计50）约 cum50
                # 映射为下一场相对「本场期望」的变动较粗糙，直接展示累计口径拆出的边际
                p25 = float(cum25 or 0)
                p50 = float(cum50 or 0)
                p75 = float(cum75 or 0)
                # 下一场加25 ≈ 累计50（在已加25前提下）等：用差值示意
                next_hike25 = max(0.0, round(p50 - p75, 2)) if p50 else 0.0
                next_hike50 = max(0.0, round(p75, 2))
                next_hold = max(0.0, round(p25, 2))
                # 归一
                s = next_hold + next_hike25 + next_hike50
                if s > 100:
                    next_hold = round(next_hold * 100 / s, 2)
                    next_hike25 = round(next_hike25 * 100 / s, 2)
                    next_hike50 = round(next_hike50 * 100 / s, 2)
                elif 0 < s < 100:
                    next_hold = round(100 - next_hike25 - next_hike50, 2)
                action2 = _actions_from_probs(hold=next_hold, hike25=next_hike25, hike50=next_hike50)
                meeting_rows.append({
                    "meeting_date": meetings[1].isoformat(),
                    "contract_month": None,
                    "futures_settle": None,
                    "implied_avg_rate": None,
                    "implied_post_rate": None,
                    "rate_before_upper": round(exp / 0.25) * 0.25,
                    "expected_upper": None,
                    "target_dist": [],
                    "path_note": "由金十「累计加息」概率近似拆解，仅供路径参考",
                    **action2,
                })

    return {
        "current_upper": current_upper,
        "current_lower": round(current_upper - 0.25, 2),
        "meetings": meeting_rows,
    }


def _jin10_candidate_ids() -> list[str]:
    ids: list[str] = []
    cached = _load_json(JIN10_FLASH_CACHE) or {}
    for x in cached.get("ids") or []:
        if x and x not in ids:
            ids.append(str(x))
    for x in JIN10_FLASH_IDS:
        if x not in ids:
            ids.append(x)
    return ids


def _save_jin10_flash_id(flash_id: str, as_of: str = "") -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    data = _load_json(JIN10_FLASH_CACHE) or {"ids": []}
    ids = [flash_id] + [x for x in (data.get("ids") or []) if x != flash_id]
    payload = {
        "ids": ids[:30],
        "last_id": flash_id,
        "last_as_of": as_of,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    JIN10_FLASH_CACHE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_jin10_fedwatch(current_upper: float, force: bool = False) -> dict:
    """拉取金十转载的 CME FedWatch 概率（国内可用）。"""
    cache_path = CACHE_DIR / "jin10_fedwatch.json"
    if cache_path.exists() and not force:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            ts = cached.get("fetched_at") or ""
            if ts:
                age = (datetime.now() - datetime.fromisoformat(ts)).total_seconds()
                if age < 3 * 3600 and (cached.get("fedwatch") or {}).get("meetings"):
                    return cached
        except (OSError, ValueError, TypeError):
            pass

    meetings = upcoming_meetings(4)
    last_err: Exception | None = None
    headers = _headers("https://www.jin10.com/")

    for flash_id in _jin10_candidate_ids():
        url = f"https://flash.jin10.com/detail/{flash_id}"
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code != 200:
                continue
            html = resp.content.decode("utf-8", "replace")
            # 概率数字在 HTML/NUXT 中可直接正则匹配
            fw = _parse_fedwatch_text(html, current_upper=current_upper, meetings=meetings)
            if not fw or not fw.get("meetings"):
                continue
            tm = re.search(r'time:"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})"', html)
            as_of = tm.group(1) if tm else ""
            excerpt_m = re.search(r"据CME.{0,200}", html)
            result = {
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "as_of": as_of,
                "flash_id": flash_id,
                "source": "金十数据转载 CME FedWatch",
                "url": url,
                "raw_excerpt": (excerpt_m.group(0) if excerpt_m else "")[:240],
                "fedwatch": fw,
            }
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            _save_jin10_flash_id(flash_id, as_of)
            return result
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            _sleep()

    # 同花顺转载兜底（标题含概率）
    try:
        ths = requests.get(
            "http://news.10jqka.com.cn/20261207/c682585081.shtml",
            headers=_headers("http://news.10jqka.com.cn/"),
            timeout=12,
        )
        body = ths.content.decode("utf-8", "replace")
        fw = _parse_fedwatch_text(body, current_upper=current_upper, meetings=meetings)
        if fw and fw.get("meetings"):
            result = {
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "as_of": "2026-12-07",
                "flash_id": "",
                "source": "同花顺转载 CME FedWatch",
                "url": ths.url,
                "raw_excerpt": "",
                "fedwatch": fw,
            }
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return result
    except Exception as exc:  # noqa: BLE001
        last_err = exc

    if last_err:
        raise RuntimeError(f"金十 FedWatch 不可用: {last_err}")
    raise RuntimeError("金十 FedWatch 暂无可用快讯，请稍后刷新")


def _friendly_prob_error(exc: Exception) -> str:
    msg = str(exc)
    if "cmegroup.com" in msg or "CME" in msg:
        return "CME 官网暂不可达（国内常见），已尝试备用数据源"
    if "金十" in msg:
        return "金十备用源暂未取到概率快讯"
    if len(msg) > 120:
        return msg[:120] + "…"
    return msg


# ---------- 宏观指标（TradingEconomics） ----------

def _parse_te_indicator_html(html: str) -> dict:
    actual = None
    previous = None
    m = re.search(r'id="actual"[^>]*>\s*([^<]+)', html, flags=re.I)
    if m:
        actual = m.group(1).strip()
    m = re.search(r'id="previous"[^>]*>\s*([^<]+)', html, flags=re.I)
    if m:
        previous = m.group(1).strip()
    # 日期
    as_of = None
    m = re.search(r'id="date"[^>]*>\s*([^<]+)', html, flags=re.I)
    if m and m.group(1).strip():
        as_of = m.group(1).strip()
    return {"actual_raw": actual, "previous_raw": previous, "as_of": as_of}


def fetch_te_indicator(paths: list[str]) -> dict | None:
    # 中文站优先；失败再试英文站，避免每个指标打两遍
    for path in paths:
        for host in TE_HOSTS:
            url = f"{host}/{path.lstrip('/')}"
            try:
                resp = requests.get(url, headers=_headers(host + "/"), timeout=18)
                if resp.status_code != 200:
                    continue
                parsed = _parse_te_indicator_html(resp.text)
                if parsed.get("actual_raw"):
                    parsed["url"] = url
                    return parsed
            except Exception:
                continue
            finally:
                _sleep()
    return None


def _lean_label(higher: str, actual: float | None, previous: float | None) -> str:
    if actual is None or previous is None:
        return "中性"
    if abs(actual - previous) < 1e-9:
        return "中性"
    up = actual > previous
    if higher == "neutral":
        return "中性"
    if higher == "hawkish":
        return "偏鹰" if up else "偏鸽"
    if higher == "dovish":
        return "偏鸽" if up else "偏鹰"
    return "中性"


def fetch_indicators(force: bool = False) -> list[dict]:
    cache_path = CACHE_DIR / "indicators.json"
    if cache_path.exists() and not force:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            ts = cached.get("fetched_at") or ""
            if ts:
                age = (datetime.now() - datetime.fromisoformat(ts)).total_seconds()
                if age < 12 * 3600 and cached.get("items"):
                    return cached["items"]
        except (OSError, ValueError, TypeError):
            pass

    items = []
    for meta in TE_INDICATORS:
        raw = fetch_te_indicator(meta["paths"])
        actual = _num(raw.get("actual_raw") if raw else None, 4)
        previous = _num(raw.get("previous_raw") if raw else None, 4)
        # NFP / claims 用整数
        if meta["unit"] == "人":
            if actual is not None:
                actual = float(int(round(actual)))
            if previous is not None:
                previous = float(int(round(previous)))
        lean = _lean_label(meta["higher"], actual, previous)
        items.append({
            "key": meta["key"],
            "name": meta["name"],
            "pillar": meta["pillar"],
            "unit": meta["unit"],
            "hint": meta["hint"],
            "actual": actual,
            "previous": previous,
            "actual_raw": (raw or {}).get("actual_raw"),
            "previous_raw": (raw or {}).get("previous_raw"),
            "as_of": (raw or {}).get("as_of"),
            "lean": lean,
            "source": "Trading Economics",
            "ok": actual is not None,
        })

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps({"fetched_at": datetime.now().isoformat(timespec="seconds"), "items": items},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return items


# ---------- 关联外围：DXY / 美债 / 人民币 ----------

def _parse_te_yields(html: str) -> dict:
    out = {}
    m = re.search(r'"Last"\s*:\s*([0-9.]+)', html, flags=re.I)
    if m:
        out["us10y"] = _num(m.group(1), 3)
    m = re.search(
        r'USGG10YR[^}]{0,400}?"?last"?\s*[:=]\s*([0-9.]+)',
        html,
        flags=re.I | re.S,
    )
    if m:
        out["us10y"] = _num(m.group(1), 3)
    m = re.search(
        r'data-symbol="USGG2YR:IND"[^>]*>.*?([0-9]+\.[0-9]{2,4})',
        html,
        flags=re.I | re.S,
    )
    if m:
        out["us2y"] = _num(m.group(1), 3)
    m = re.search(
        r'data-symbol="USGG10YR:IND"[^>]*>.*?([0-9]+\.[0-9]{2,4})',
        html,
        flags=re.I | re.S,
    )
    if m and out.get("us10y") is None:
        out["us10y"] = _num(m.group(1), 3)
    return out


def fetch_cross_assets(force: bool = False) -> dict:
    cache_path = CACHE_DIR / "cross_assets.json"
    if cache_path.exists() and not force:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            ts = cached.get("fetched_at") or ""
            if ts:
                age = (datetime.now() - datetime.fromisoformat(ts)).total_seconds()
                if age < 3 * 3600 and cached.get("items"):
                    return cached
        except (OSError, ValueError, TypeError):
            pass

    items = []
    errors = []

    # DXY + USDCNH：东财
    try:
        resp = requests.get(
            "https://push2.eastmoney.com/api/qt/ulist.np/get",
            params={
                "fltt": "2",
                "secids": "100.UDI,133.USDCNH",
                "fields": "f12,f14,f2,f3,f4",
            },
            headers=_headers("https://quote.eastmoney.com/"),
            timeout=15,
        )
        resp.raise_for_status()
        diff = ((resp.json().get("data") or {}).get("diff")) or []
        for row in diff:
            code = row.get("f12")
            name = row.get("f14") or code
            last = _num(row.get("f2"), 4)
            chg_pct = _num(row.get("f3"), 2)
            if code == "UDI":
                items.append({
                    "key": "dxy", "name": "美元指数", "value": last,
                    "change_pct": chg_pct, "unit": "", "source": "东方财富",
                })
            elif code == "USDCNH":
                items.append({
                    "key": "usdcnh", "name": "美元兑离岸人民币", "value": last,
                    "change_pct": chg_pct, "unit": "", "source": "东方财富",
                })
    except Exception as exc:  # noqa: BLE001
        errors.append(f"东财: {exc}")

    # 新浪兜底 DXY / USDCNH
    if not any(x["key"] == "dxy" for x in items) or not any(x["key"] == "usdcnh" for x in items):
        try:
            resp = requests.get(
                "https://hq.sinajs.cn/list=DINIW,fx_susdcnh",
                headers=_headers("https://finance.sina.com.cn/"),
                timeout=12,
            )
            text = resp.content.decode("gbk", "replace")
            m = re.search(r'hq_str_DINIW="([^"]*)"', text)
            if m and not any(x["key"] == "dxy" for x in items):
                parts = m.group(1).split(",")
                if len(parts) >= 2:
                    items.append({
                        "key": "dxy", "name": "美元指数", "value": _num(parts[1], 4),
                        "change_pct": None, "unit": "", "source": "新浪财经",
                    })
            m = re.search(r'hq_str_fx_susdcnh="([^"]*)"', text)
            if m and not any(x["key"] == "usdcnh" for x in items):
                parts = m.group(1).split(",")
                if len(parts) >= 2:
                    items.append({
                        "key": "usdcnh", "name": "美元兑离岸人民币", "value": _num(parts[1], 4),
                        "change_pct": None, "unit": "", "source": "新浪财经",
                    })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"新浪: {exc}")

    # 美债 2Y / 10Y：TradingEconomics 十年国债页可同时解析
    try:
        yields = {}
        for host in TE_HOSTS:
            url = f"{host}/united-states/government-bond-yield"
            resp = requests.get(url, headers=_headers(host + "/"), timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                continue
            yields = _parse_te_yields(resp.text)
            if yields.get("us10y") or yields.get("us2y"):
                break
            _sleep()
        if yields.get("us10y") is not None:
            items.append({
                "key": "us10y", "name": "美债 10Y", "value": yields["us10y"],
                "change_pct": None, "unit": "%", "source": "Trading Economics",
            })
        if yields.get("us2y") is not None:
            items.append({
                "key": "us2y", "name": "美债 2Y", "value": yields["us2y"],
                "change_pct": None, "unit": "%", "source": "Trading Economics",
            })
        us2 = yields.get("us2y")
        us10 = yields.get("us10y")
        if us2 is not None and us10 is not None:
            items.append({
                "key": "curve_2s10s", "name": "2s10s 利差",
                "value": round(us10 - us2, 3),
                "change_pct": None, "unit": "pct", "source": "推算",
            })
    except Exception as exc:  # noqa: BLE001
        errors.append(f"美债: {exc}")

    result = {
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "items": items,
        "errors": errors[:6],
        "note": "Fed 预期 → 美元/美债 → 北向与成长风格风险偏好（仅供研究）。",
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


# ---------- 当前目标利率 ----------

def infer_current_target(indicators: list[dict], fedwatch: dict | None = None) -> dict:
    """优先用指标里的联邦基金利率，对齐到 25bp 目标区间。"""
    fed_level = None
    for it in indicators:
        if it.get("key") == "fed_rate" and it.get("actual") is not None:
            fed_level = float(it["actual"])
            break
    if fed_level is None and fedwatch and fedwatch.get("current_upper"):
        fed_level = float(fedwatch["current_upper"])

    if fed_level is None:
        lower, upper = 3.75, 4.00
        source = "fallback"
    else:
        # 标准 25bp 区间：用 ceil 得到上限，使读数落在 (upper-0.25, upper]
        upper = round(math.ceil(fed_level * 4 - 1e-9) / 4.0, 2)
        lower = round(upper - 0.25, 2)
        if fed_level < lower - 1e-9:
            upper = round(math.floor(fed_level * 4 + 1e-9) / 4.0 + 0.25, 2)
            lower = round(upper - 0.25, 2)
        source = "Trading Economics / 25bp 网格"

    return {
        "lower": lower,
        "upper": upper,
        "mid": round((lower + upper) / 2, 3),
        "label": f"{lower:.2f}% – {upper:.2f}%",
        "source": source,
        "raw": fed_level,
    }


# ---------- 组装 payload ----------

def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_payload_cache() -> dict | None:
    return _load_json(PAYLOAD_CACHE)


def build_payload(force: bool = False, force_prob: bool | None = None) -> dict:
    """组装美联储观察页完整 payload；尽力而为，部分失败不阻断。

    force=True：指标/外围/概率全刷。
    force_prob：只强制刷新议息概率（统一刷新默认 True），宏观指标仍走 TTL 缓存。
    """
    if force_prob is None:
        force_prob = force
    errors: list[str] = []
    calendar = fomc_calendar()

    indicators: list[dict] = []
    try:
        indicators = fetch_indicators(force=force)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"指标: {exc}")
        cached = _load_json(CACHE_DIR / "indicators.json")
        indicators = (cached or {}).get("items") or []

    cross = {"items": [], "note": "", "errors": []}
    try:
        cross = fetch_cross_assets(force=force)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"外围: {exc}")
        cross = _load_json(CACHE_DIR / "cross_assets.json") or cross

    target = infer_current_target(indicators)
    current_upper = float(target["upper"])

    prob_source = "none"
    prob_note = ""
    fedwatch = {
        "current_upper": current_upper,
        "current_lower": target["lower"],
        "meetings": [],
    }
    settlements_meta = {}
    try:
        # 国内优先金十转载；成功则不再等待 CME
        j10 = fetch_jin10_fedwatch(current_upper=current_upper, force=force_prob)
        fedwatch = j10.get("fedwatch") or fedwatch
        prob_source = "jin10_cme_fedwatch"
        as_of = j10.get("as_of") or ""
        prob_note = (
            f"{j10.get('source') or '金十转载 CME FedWatch'}"
            + (f"；快讯时间 {as_of}" if as_of else "")
            + "。国内优先该来源，避免等待 CME 官网。"
        )
        settlements_meta = {
            "trade_date": as_of,
            "fetched_at": j10.get("fetched_at"),
            "source": j10.get("source"),
            "flash_id": j10.get("flash_id"),
            "url": j10.get("url"),
        }
    except Exception as j10_exc:  # noqa: BLE001
        try:
            settlements = fetch_cme_settlements(force=force_prob)
            settlements_meta = {
                "trade_date": settlements.get("trade_date"),
                "fetched_at": settlements.get("fetched_at"),
                "n_contracts": len(settlements.get("contracts") or []),
                "source": settlements.get("source"),
            }
            fedwatch = compute_fedwatch(
                settlements.get("contracts") or [],
                current_upper=current_upper,
                meetings=upcoming_meetings(4),
            )
            prob_source = "cme_settlements"
            prob_note = "金十暂不可用，已改用 CME 联邦基金期货结算价按 FedWatch 方法近似计算。"
        except Exception as cme_exc:  # noqa: BLE001
            errors.append(_friendly_prob_error(j10_exc))
            errors.append(_friendly_prob_error(cme_exc))
            old = load_payload_cache() or _load_json(SEED_PATH) or {}
            old_fw = old.get("fedwatch") or {}
            if old_fw.get("meetings"):
                fedwatch = old_fw
                prob_source = old.get("prob_source") or "cache"
                prob_note = "金十与 CME 均暂不可达，展示本地缓存概率。"
                settlements_meta = old.get("settlements") or {}
            else:
                prob_source = "unavailable"
                prob_note = "暂无法获取议息概率（金十失败且 CME 超时）。指标与日历仍可用。"

    next_row = (fedwatch.get("meetings") or [None])[0]
    hero = {
        "next_meeting": calendar.get("next_meeting"),
        "days_to": None,
        "target_label": target["label"],
        "scenario": (next_row or {}).get("scenario") or "—",
        "scenario_prob": (next_row or {}).get("scenario_prob"),
        "actions": (next_row or {}).get("actions") or [],
        "target_dist": (next_row or {}).get("target_dist") or [],
    }
    if calendar.get("next_meeting"):
        for m in calendar["meetings"]:
            if m["end"] == calendar["next_meeting"]:
                hero["days_to"] = m["days_to"]
                hero["label_bj"] = m["label_bj"]
                break

    # 综合鹰鸽：按核心指标投票
    leans = [it["lean"] for it in indicators if it.get("lean") in ("偏鹰", "偏鸽")]
    if leans:
        hawk = leans.count("偏鹰")
        dove = leans.count("偏鸽")
        if hawk > dove + 1:
            macro_lean = "偏鹰"
        elif dove > hawk + 1:
            macro_lean = "偏鸽"
        else:
            macro_lean = "中性偏混合"
    else:
        macro_lean = "—"

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "calendar": calendar,
        "target": target,
        "hero": hero,
        "fedwatch": fedwatch,
        "indicators": indicators,
        "macro_lean": macro_lean,
        "cross_assets": cross.get("items") or [],
        "cross_note": cross.get("note") or "",
        "settlements": settlements_meta,
        "prob_source": prob_source,
        "prob_note": prob_note,
        "errors": errors + list(cross.get("errors") or []),
        "source_note": (
            "概率优先金十转载的 CME FedWatch；金十失败时再短超时尝试 CME 结算价；"
            "宏观来自 Trading Economics；美元/人民币来自东方财富或新浪；美债来自 Trading Economics。"
            "概率为市场定价，非美联储承诺。"
        ),
    }

    FULL_DIR.mkdir(parents=True, exist_ok=True)
    PAYLOAD_CACHE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口：由 update.run_update / POST /api/refresh 调用。

    宏观指标 / 外围资产尊重小时级缓存；议息概率每次强制更新。
    """
    payload = build_payload(force=False, force_prob=True)
    hero = payload.get("hero") or {}
    note = {
        "ok": bool((payload.get("fedwatch") or {}).get("meetings"))
        or payload.get("prob_source") not in ("unavailable", "none", "error", ""),
        "prob_source": payload.get("prob_source") or "",
        "next_meeting": hero.get("next_meeting") or "",
        "scenario": hero.get("scenario") or "",
        "scenario_prob": hero.get("scenario_prob"),
        "macro_lean": payload.get("macro_lean") or "",
        "indicators": len(payload.get("indicators") or []),
        "cross_assets": len(payload.get("cross_assets") or []),
        "error": "；".join(payload.get("errors") or []),
    }
    if not quiet:
        print(
            f"[全量] 美联储 {hero.get('next_meeting') or '—'} "
            f"{hero.get('scenario') or '—'} "
            f"{hero.get('scenario_prob') if hero.get('scenario_prob') is not None else '—'}% "
            f"· {payload.get('prob_source') or '—'}"
        )
    return note


def ensure_seed() -> None:
    """若无 seed 则写一份最小结构，便于离线打开页面。"""
    if SEED_PATH.exists():
        return
    SEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    cal = fomc_calendar()
    seed = {
        "generated_at": "",
        "calendar": cal,
        "target": {"lower": 3.75, "upper": 4.00, "mid": 3.875, "label": "3.75% – 4.00%", "source": "seed"},
        "hero": {
            "next_meeting": cal.get("next_meeting"),
            "days_to": None,
            "target_label": "3.75% – 4.00%",
            "scenario": "—",
            "scenario_prob": None,
            "actions": [],
            "target_dist": [],
        },
        "fedwatch": {"current_upper": 4.0, "current_lower": 3.75, "meetings": []},
        "indicators": [],
        "macro_lean": "—",
        "cross_assets": [],
        "cross_note": "",
        "settlements": {},
        "prob_source": "seed",
        "prob_note": "种子占位，请联网刷新。",
        "errors": [],
        "source_note": "",
    }
    SEED_PATH.write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
