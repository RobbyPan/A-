# -*- coding: utf-8 -*-
"""生成一图流 PNG（Pillow 绘制，不依赖浏览器）。

导出各模块最主要信息：
- 顶部：国家队异常放量明细（如有）
- 全市场温度
- 创业板 / 中证红利比值监测
- 平均股价季线图
- 国家队整体宽基 ETF 成交额图
- 美联储加息 / 降息概率
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from config import (
    COLOR_DOWN,
    COLOR_TEMP_HIGH,
    COLOR_TEMP_LOW,
    COLOR_TEMP_MID,
    COLOR_UP,
    OUT_DIR,
    STAGE_COLORS,
    ZONE_COLORS,
)

BG = "#f3f5f7"
CARD = "#ffffff"
BORDER = "#e5e7eb"
INK = "#111827"
MUTED = "#6b7280"
ACCENT = "#1d4ed8"
ALERT_BG = "#fef2f2"
ALERT_BD = "#fecaca"
ALERT_INK = "#991b1b"
WATCH_BG = "#fffbeb"
WATCH_BD = "#fde68a"
WATCH_INK = "#92400e"
ZONE = ZONE_COLORS
STAGE = STAGE_COLORS

_FONT_REG = "C:/Windows/Fonts/msyh.ttc"
_FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"

WIDTH = 1600
MARGIN = 36
GAP = 16


@lru_cache(maxsize=64)
def _font(size: int, bold: bool = False):
    path = _FONT_BOLD if bold and os.path.exists(_FONT_BOLD) else _FONT_REG
    return ImageFont.truetype(path, size=size)


def _text(draw: ImageDraw.ImageDraw, xy, text, size=14, bold=False,
          color=INK, anchor="la"):
    draw.text(xy, str(text), font=_font(size, bold), fill=color, anchor=anchor)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, max_w: float, size: int = 14) -> list[str]:
    f = _font(size, False)
    lines: list[str] = []
    cur = ""
    for ch in str(text):
        trial = cur + ch
        if draw.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines or [""]


def _safe_float(v, default=None):
    try:
        if v is None:
            return default
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _load_json(path: Path) -> dict | None:
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _panel(draw, x, y, w, h, title: str | None = None):
    draw.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=CARD, outline=BORDER, width=1)
    if title:
        _text(draw, (x + 18, y + 14), title, 16, True, INK)
    return y + (44 if title else 12)


def _temp_bar(draw, x, y, w, h, temp):
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h / 2, fill="#eef0f3")
    for start, end, color in (
        (0, 30, COLOR_TEMP_LOW),
        (30, 70, COLOR_TEMP_MID),
        (70, 100, COLOR_TEMP_HIGH),
    ):
        x0 = x + w * start / 100
        x1 = x + w * end / 100
        draw.rectangle([x0, y, x1, y + h], fill=color)
    t = max(0.0, min(100.0, float(temp or 0)))
    tx = x + w * t / 100
    draw.line([tx, y - 4, tx, y + h + 4], fill=INK, width=2)
    draw.polygon([(tx - 4, y - 5), (tx + 4, y - 5), (tx, y + 1)], fill=INK)


def _line_chart(
    draw,
    box: tuple[float, float, float, float],
    series_list: list[tuple[list[float | None], str, int]],
    *,
    y_pad: float = 0.08,
    grid: bool = True,
):
    """在 box=(x0,y0,x1,y1) 内画多条折线。series_list: (values, color, width)。"""
    x0, y0, x1, y1 = box
    vals = [v for series, _, _ in series_list for v in series if v is not None]
    if not vals:
        _text(draw, ((x0 + x1) / 2, (y0 + y1) / 2), "暂无数据", 14, False, MUTED, "mm")
        return
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        hi = lo + 1.0
    span = hi - lo
    lo -= span * y_pad
    hi += span * y_pad
    span = hi - lo or 1.0
    n = max(len(s) for s, _, _ in series_list)
    if n < 2:
        n = 2
    w = x1 - x0
    h = y1 - y0
    if grid:
        for i in range(5):
            yy = y0 + h * i / 4
            draw.line([x0, yy, x1, yy], fill="#f1f5f9", width=1)
        for label_i in (0, 2, 4):
            val = hi - span * label_i / 4
            yy = y0 + h * label_i / 4
            _text(draw, (x0 - 6, yy), f"{val:.1f}", 10, False, MUTED, "rm")

    for series, color, width in series_list:
        pts = []
        m = max(len(series) - 1, 1)
        for i, v in enumerate(series):
            if v is None:
                if len(pts) >= 2:
                    draw.line(pts, fill=color, width=width)
                pts = []
                continue
            x = x0 + w * i / m
            y = y1 - h * (float(v) - lo) / span
            pts.append((x, y))
        if len(pts) >= 2:
            draw.line(pts, fill=color, width=width)
        elif len(pts) == 1:
            r = 3
            draw.ellipse([pts[0][0] - r, pts[0][1] - r, pts[0][0] + r, pts[0][1] + r], fill=color)


def _bar_chart(
    draw,
    box: tuple[float, float, float, float],
    values: list[float | None],
    colors: list[str],
    *,
    avg_line: float | None = None,
):
    x0, y0, x1, y1 = box
    vals = [v for v in values if v is not None]
    if not vals:
        _text(draw, ((x0 + x1) / 2, (y0 + y1) / 2), "暂无数据", 14, False, MUTED, "mm")
        return
    hi = max(vals)
    if avg_line is not None:
        hi = max(hi, avg_line)
    hi = hi * 1.12 if hi > 0 else 1.0
    n = len(values)
    w = x1 - x0
    h = y1 - y0
    bar_w = max(1.0, w / max(n, 1) * 0.72)
    gap = w / max(n, 1)
    for i, v in enumerate(values):
        if v is None:
            continue
        bh = h * float(v) / hi
        cx = x0 + gap * i + gap / 2
        color = colors[i] if i < len(colors) else ACCENT
        draw.rectangle(
            [cx - bar_w / 2, y1 - bh, cx + bar_w / 2, y1],
            fill=color,
        )
    if avg_line is not None and avg_line > 0:
        yy = y1 - h * avg_line / hi
        draw.line([x0, yy, x1, yy], fill="#f59e0b", width=2)


def _h_bars(
    draw,
    x: float,
    y: float,
    w: float,
    items: list[tuple[str, float, str]],
    row_h: float = 36,
):
    """横向概率条：[(label, pct, color), ...]。"""
    for i, (label, pct, color) in enumerate(items):
        yy = y + i * row_h
        _text(draw, (x, yy + 2), label, 13, False, INK)
        track_x = x + 118
        track_w = w - 118 - 70
        draw.rounded_rectangle(
            [track_x, yy + 4, track_x + track_w, yy + 22],
            radius=8,
            fill="#eef2f7",
        )
        fill_w = track_w * max(0.0, min(100.0, pct)) / 100.0
        if fill_w > 1:
            draw.rounded_rectangle(
                [track_x, yy + 4, track_x + fill_w, yy + 22],
                radius=8,
                fill=color,
            )
        _text(draw, (track_x + track_w + 12, yy + 2), f"{pct:.1f}%", 14, True, color)


# ---------- 数据装载 ----------

def _market_block(latest: dict | None) -> dict:
    items = (latest or {}).get("items") or []
    market = next((it for it in items if it.get("name") == "万得全A"), None)
    temps = [it.get("temp") for it in items if it.get("temp") is not None]
    med = sorted(temps)[len(temps) // 2] if temps else None
    return {
        "as_of": (latest or {}).get("as_of") or "",
        "generated_at": (latest or {}).get("generated_at") or "",
        "market": market,
        "median": med,
        "low_count": sum(1 for t in temps if t < 30),
        "high_count": sum(1 for t in temps if t >= 70),
        "n": len(temps),
    }


def _ratio_block() -> dict | None:
    data = _load_json(OUT_DIR / "ratios.json")
    if not data:
        return None
    pair = next(
        (p for p in (data.get("pairs") or []) if p.get("key") == "cyb_dividend"),
        None,
    )
    if not pair:
        return None
    series = pair.get("series") or []
    # 近约三年交易日
    tail = series[-756:] if len(series) > 756 else series
    return {
        "as_of": data.get("as_of") or pair.get("date") or "",
        "pair": pair,
        "dates": [s.get("date") for s in tail],
        "values": [_safe_float(s.get("ratio")) for s in tail],
    }


def _avg_quarter_block() -> dict | None:
    try:
        from avg_price import build_payload
        return build_payload("quarter", force=False)
    except Exception:
        return None


def _guojia_block() -> dict | None:
    try:
        from guojia_dui import load_payload_cache
        return load_payload_cache()
    except Exception:
        return None


def _fed_block() -> dict | None:
    try:
        from fed import load_payload_cache
        return load_payload_cache()
    except Exception:
        return None


def _anomaly_lines(guojia: dict | None) -> list[str]:
    """图片顶部异常放量明细；无异常则空。"""
    if not guojia:
        return []
    summary = guojia.get("summary") or {}
    alerts = guojia.get("alerts") or []
    hard = [it for it in alerts if it.get("anomaly") == "异常放量"]
    basket = str(summary.get("basket_anomaly") or "")
    if not hard and basket != "异常放量":
        return []

    trade = guojia.get("trade_date") or ""
    ratio = summary.get("basket_ratio")
    total = summary.get("total_amount_yi")
    head = f"国家队异常放量 · {trade}"
    bits = []
    if total is not None:
        bits.append(f"篮子合计 {total} 亿")
    if ratio is not None:
        bits.append(f"相对20日均 {ratio}×")
    if bits:
        head += "（" + "，".join(bits) + "）"

    details = []
    for it in hard[:8]:
        name = it.get("name") or it.get("code") or ""
        r = it.get("ratio")
        amt = it.get("amount_yi")
        piece = name
        extras = []
        if r is not None:
            extras.append(f"{r}×")
        if amt is not None:
            extras.append(f"{amt}亿")
        if extras:
            piece += " " + "/".join(extras)
        details.append(piece)

    if details:
        return [head, "明细：" + "；".join(details)]
    return [head]


# ---------- 各区块绘制 ----------

def _draw_alert(draw, x, y, w, lines: list[str]) -> float:
    if not lines:
        return y
    body = []
    for line in lines:
        body.extend(_wrap_text(draw, line, w - 36, 14))
    h = 18 + len(body) * 22 + 14
    draw.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=ALERT_BG, outline=ALERT_BD, width=1)
    cy = y + 14
    for i, line in enumerate(body):
        _text(draw, (x + 18, cy), line, 14, i == 0, ALERT_INK)
        cy += 22
    return y + h + GAP


def _draw_market(draw, x, y, w, h, block: dict):
    inner = _panel(draw, x, y, w, h, "全市场温度 · 万得全A")
    m = block.get("market") or {}
    temp = _safe_float(m.get("temp"), block.get("median") or 0) or 0
    zone = m.get("zone") or "正常"
    stage = m.get("stage") or "—"
    zone_color = ZONE.get(zone, MUTED)
    stage_color = STAGE.get(stage, MUTED)

    _text(draw, (x + 22, inner + 8), f"{temp:.1f}", 54, True, zone_color)
    _text(draw, (x + 22 + 150, inner + 28), "℃", 18, False, MUTED)
    _text(draw, (x + 22 + 190, inner + 18), f"{zone} · {stage}", 18, True, stage_color)

    _temp_bar(draw, x + 22, inner + 78, w - 44, 12, temp)

    pe = _safe_float(m.get("pe"))
    pb = _safe_float(m.get("pb"))
    pe_pct = _safe_float(m.get("pe_pct"))
    pb_pct = _safe_float(m.get("pb_pct"))
    pe_s = f"PE {pe:.2f}（{pe_pct:.1f}%）" if pe is not None and pe_pct is not None else "PE —"
    pb_s = f"PB {pb:.2f}（{pb_pct:.1f}%）" if pb is not None and pb_pct is not None else "PB —"
    _text(draw, (x + 22, inner + 104), f"{pe_s}    {pb_s}", 13, False, MUTED)

    kpis = [
        ("中位温度", f"{block['median']:.1f}℃" if block.get("median") is not None else "—"),
        ("低估", str(block.get("low_count", "—"))),
        ("高估", str(block.get("high_count", "—"))),
        ("样本", str(block.get("n", "—"))),
    ]
    kw = (w - 44 - 3 * 10) / 4
    ky = y + h - 58
    for i, (lab, val) in enumerate(kpis):
        kx = x + 22 + i * (kw + 10)
        draw.rounded_rectangle([kx, ky, kx + kw, ky + 42], radius=8, fill="#f8fafc", outline=BORDER)
        _text(draw, (kx + 10, ky + 6), lab, 11, False, MUTED)
        _text(draw, (kx + 10, ky + 22), val, 15, True, INK)


def _draw_ratio(draw, x, y, w, h, block: dict | None):
    inner = _panel(draw, x, y, w, h, "比值监测 · 创业板 / 中证红利")
    if not block:
        _text(draw, (x + w / 2, y + h / 2), "暂无比值数据", 14, False, MUTED, "mm")
        return
    pair = block["pair"]
    ratio = _safe_float(pair.get("ratio"), 0) or 0
    pct = _safe_float(pair.get("pct"))
    signal = pair.get("signal") or "—"
    side = pair.get("signal_side") or "mid"
    sig_color = {"low": COLOR_DOWN, "high": COLOR_UP}.get(side, MUTED)
    low = _safe_float(pair.get("fixed_low"))
    high = _safe_float(pair.get("fixed_high"))

    _text(draw, (x + 22, inner + 4), f"{ratio:.4f}", 40, True, INK)
    _text(draw, (x + 22 + 170, inner + 18), signal, 18, True, sig_color)
    bits = []
    if pct is not None:
        bits.append(f"历史分位 {pct:.1f}%")
    if low is not None and high is not None:
        bits.append(f"阈值 {low:.2f}–{high:.2f}")
    a = pair.get("a") or {}
    b = pair.get("b") or {}
    bits.append(f"{a.get('name','A')} / {b.get('name','B')}")
    _text(draw, (x + 22, inner + 58), " · ".join(bits), 12, False, MUTED)

    chart_top = inner + 86
    chart_box = (x + 48, chart_top, x + w - 22, y + h - 28)
    values = block.get("values") or []
    _line_chart(draw, chart_box, [(values, ACCENT, 2)])
    # 阈值参考线（画在同一坐标系较难复用 _line_chart 的比例，用二次标注）
    if values and low is not None and high is not None:
        nums = [v for v in values if v is not None]
        if nums:
            lo_v, hi_v = min(nums + [low, high]), max(nums + [low, high])
            span = (hi_v - lo_v) or 1.0
            pad = span * 0.08
            lo_v -= pad
            hi_v += pad
            span = hi_v - lo_v or 1.0
            x0, y0, x1, y1 = chart_box
            for thr, color in ((low, COLOR_DOWN), (high, COLOR_UP)):
                yy = y1 - (y1 - y0) * (thr - lo_v) / span
                draw.line([x0, yy, x1, yy], fill=color, width=1)


def _draw_avg_quarter(draw, x, y, w, h, payload: dict | None):
    inner = _panel(draw, x, y, w, h, "平均股价 · 季K（800005）")
    if not payload:
        _text(draw, (x + w / 2, y + h / 2), "暂无平均股价数据", 14, False, MUTED, "mm")
        return
    summary = payload.get("summary") or {}
    close = _safe_float(summary.get("close"))
    chg = _safe_float(summary.get("change_pct"))
    trend = summary.get("trend") or "—"
    pct = _safe_float(summary.get("pct"))
    chg_color = COLOR_UP if (chg or 0) > 0 else (COLOR_DOWN if (chg or 0) < 0 else MUTED)
    head = f"{close:.2f}" if close is not None else "—"
    _text(draw, (x + 22, inner), head, 28, True, INK)
    if chg is not None:
        _text(draw, (x + 22 + 110, inner + 8), f"{chg:+.2f}%", 16, True, chg_color)
    _text(
        draw,
        (x + 22 + 210, inner + 10),
        f"{trend} · 分位 {pct:.1f}%" if pct is not None else trend,
        14,
        False,
        MUTED,
    )

    dates = payload.get("dates") or []
    ohlc = payload.get("ohlc") or []
    # 全样本：约 2001 年至今全部季K，不截近端
    closes = [_safe_float(row[1]) if row else None for row in ohlc]
    ma = payload.get("ma") or {}
    ma_ns = payload.get("ma_ns") or []
    series = [(closes, "#111827", 2)]
    ma_colors = ("#2563eb", "#f59e0b", "#7c3aed")
    for i, n in enumerate(ma_ns[:3]):
        vals = list(ma.get(str(n)) or [])
        # 与收盘对齐长度
        if len(vals) < len(closes):
            vals = [None] * (len(closes) - len(vals)) + vals
        elif len(vals) > len(closes):
            vals = vals[-len(closes):]
        series.append((vals, ma_colors[i % len(ma_colors)], 1))
    chart_box = (x + 48, inner + 48, x + w - 18, y + h - 36)
    _line_chart(draw, chart_box, series)
    start = dates[0] if dates else (summary.get("start") or "2001")
    end = dates[-1] if dates else (summary.get("end") or "")
    if dates:
        _text(draw, (x + 48, y + h - 22), start, 10, False, MUTED)
        _text(draw, (x + w - 18, y + h - 22), end, 10, False, MUTED, "ra")
    legend = "全历史 收盘"
    for n in ma_ns[:3]:
        legend += f"  MA{n}"
    _text(draw, (x + w - 18, inner + 8), legend, 11, False, MUTED, "ra")


def _draw_guojia(draw, x, y, w, h, payload: dict | None):
    inner = _panel(draw, x, y, w, h, "国家队 · 整体宽基 ETF 成交额")
    if not payload:
        _text(draw, (x + w / 2, y + h / 2), "暂无国家队数据", 14, False, MUTED, "mm")
        return
    summary = payload.get("summary") or {}
    status = summary.get("status") or "—"
    total = _safe_float(summary.get("total_amount_yi"))
    ratio = _safe_float(summary.get("basket_ratio"))
    anomaly = summary.get("basket_anomaly") or ""
    status_color = ALERT_INK if "异常" in status else (WATCH_INK if "观察" in status else MUTED)
    head = f"{total:.1f} 亿" if total is not None else "—"
    _text(draw, (x + 22, inner), head, 28, True, INK)
    sub = status
    if ratio is not None:
        sub += f" · {ratio:.2f}×20日均"
    _text(draw, (x + 22 + 140, inner + 10), sub, 14, True, status_color)

    agg = payload.get("aggregate") or {}
    dates = agg.get("dates") or []
    amounts = agg.get("amount_yi") or []
    anomalies = agg.get("anomaly") or []
    avgs = agg.get("avg20_yi") or []
    tail_n = 120
    dates = dates[-tail_n:]
    amounts = [_safe_float(v) for v in amounts[-tail_n:]]
    anomalies = anomalies[-tail_n:]
    avgs = [_safe_float(v) for v in avgs[-tail_n:]]
    colors = []
    for a in anomalies:
        if a == "异常放量":
            colors.append(ALERT_INK)
        elif a == "放量观察":
            colors.append("#d97706")
        else:
            colors.append("#93c5fd")
    avg_last = next((v for v in reversed(avgs) if v is not None), None)
    chart_box = (x + 48, inner + 48, x + w - 18, y + h - 36)
    _bar_chart(draw, chart_box, amounts, colors, avg_line=avg_last)
    if dates:
        _text(draw, (x + 48, y + h - 22), dates[0], 10, False, MUTED)
        _text(draw, (x + w - 18, y + h - 22), dates[-1], 10, False, MUTED, "ra")
    _text(draw, (x + w - 18, inner + 8), "近120日 · 黄线20日均", 11, False, MUTED, "ra")


def _draw_fed(draw, x, y, w, h, payload: dict | None):
    inner = _panel(draw, x, y, w, h, "美联储 · 下次议息加息 / 降息概率")
    if not payload:
        _text(draw, (x + w / 2, y + h / 2), "暂无美联储数据", 14, False, MUTED, "mm")
        return
    hero = payload.get("hero") or {}
    meeting = hero.get("next_meeting") or "—"
    days = hero.get("days_to")
    scenario = hero.get("scenario") or "—"
    scen_p = _safe_float(hero.get("scenario_prob"))
    source = payload.get("prob_source") or ""
    label = hero.get("label_bj") or ""

    _text(draw, (x + 22, inner), f"下次会议 {meeting}", 18, True, INK)
    right = ""
    if days is not None:
        right += f"D-{days}  "
    right += f"主情景 {scenario}"
    if scen_p is not None:
        right += f" {scen_p:.1f}%"
    _text(draw, (x + 22 + 220, inner + 2), right, 16, True, ACCENT)
    note = " · ".join(x for x in (label, source) if x)
    if note:
        _text(draw, (x + 22, inner + 32), note, 12, False, MUTED)

    actions = hero.get("actions") or []
    # 合并为降息 / 维持 / 加息三大块，保留细分条
    color_map = {
        "cut50": COLOR_DOWN,
        "cut25": "#34d399",
        "hold": MUTED,
        "hike25": "#f87171",
        "hike50": COLOR_UP,
        "other": "#94a3b8",
    }
    items = []
    for act in actions:
        key = act.get("key") or ""
        lab = act.get("label") or key
        p = _safe_float(act.get("probability"), 0) or 0
        items.append((lab, p, color_map.get(key, ACCENT)))
    if not items:
        _text(draw, (x + 22, inner + 70), "概率暂缺", 14, False, MUTED)
        return
    _h_bars(draw, x + 22, inner + 58, w - 44, items, row_h=34)


def generate_onecard() -> Path:
    latest = _load_json(OUT_DIR / "latest.json") or {}
    market = _market_block(latest)
    ratio = _ratio_block()
    avg_q = _avg_quarter_block()
    guojia = _guojia_block()
    fed = _fed_block()
    alerts = _anomaly_lines(guojia)

    as_of = market.get("as_of") or (ratio or {}).get("as_of") or ""
    generated = market.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M")

    header_h = 110
    top_h = 220
    mid_h = 320
    fed_h = 280
    footer_h = 70
    content_w = WIDTH - MARGIN * 2

    # 先量告警实际行数，避免画布高度估偏
    probe = Image.new("RGB", (WIDTH, 80), BG)
    probe_draw = ImageDraw.Draw(probe)
    alert_h = 0
    if alerts:
        body: list[str] = []
        for line in alerts:
            body.extend(_wrap_text(probe_draw, line, content_w - 36, 14))
        alert_h = 18 + len(body) * 22 + 14 + GAP

    height = (
        MARGIN
        + header_h
        + alert_h
        + top_h
        + GAP
        + mid_h
        + GAP
        + fed_h
        + footer_h
        + MARGIN
    )

    img = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(img)

    # Header
    _text(draw, (MARGIN, MARGIN + 8), "A股一图流", 40, True, INK)
    _text(
        draw,
        (MARGIN, MARGIN + 58),
        "全市场温度 · 创业板/中证红利 · 平均股价季线 · 国家队成交 · 美联储概率",
        15,
        False,
        MUTED,
    )
    if as_of:
        _text(draw, (WIDTH - MARGIN, MARGIN + 12), as_of, 24, True, INK, "ra")
    _text(draw, (WIDTH - MARGIN, MARGIN + 48), f"生成于 {generated}", 12, False, MUTED, "ra")

    y = MARGIN + header_h
    y = _draw_alert(draw, MARGIN, y, content_w, alerts)

    # 上排：温度 | 比值
    half = (content_w - GAP) // 2
    _draw_market(draw, MARGIN, y, half, top_h, market)
    _draw_ratio(draw, MARGIN + half + GAP, y, half, top_h, ratio)
    y += top_h + GAP

    # 中排：平均股价季线 | 国家队成交
    _draw_avg_quarter(draw, MARGIN, y, half, mid_h, avg_q)
    _draw_guojia(draw, MARGIN + half + GAP, y, half, mid_h, guojia)
    y += mid_h + GAP

    # 美联储全宽
    _draw_fed(draw, MARGIN, y, content_w, fed_h, fed)
    y += fed_h + 18

    _text(
        draw,
        (MARGIN, y),
        "数据来自本地缓存 / 公开接口汇总；温度与比值仅为历史相对位置；美联储概率为市场定价，非承诺。",
        11,
        False,
        MUTED,
    )
    _text(
        draw,
        (MARGIN, y + 22),
        "仅供研究记录，不构成投资建议。",
        11,
        False,
        MUTED,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"onecard_{datetime.now():%Y%m%d_%H%M%S}.png"
    img.save(path, "PNG")
    return path
