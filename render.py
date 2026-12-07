# -*- coding: utf-8 -*-
"""生成自包含的 HTML 报告（无外部 JS/CSS 依赖）。"""

from __future__ import annotations

import html
import math
import statistics

from compute import stage_of
from config import (
    COLOR_TEMP_HIGH,
    COLOR_TEMP_LOW,
    DEFAULT_MA,
    HISTORY_YEARS,
    MA_COLORS,
    MA_PERIODS,
    STAGE_COLORS,
    TEMP_HIGH,
    TEMP_LOW,
    TREND_DEADBAND,
    ZONE_COLORS,
)
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt(value, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return esc(value)


def zone_color(zone: str) -> str:
    return ZONE_COLORS.get(zone, "#6b7280")


def stage_color(stage: str) -> str:
    return STAGE_COLORS.get(stage, "#6b7280")


def _dev_text(value) -> tuple[str, str]:
    if value is None:
        return "—", "flat"
    cls = "down" if value < 0 else ("up" if value > 0 else "flat")
    return f"{value:+.2f}%", cls


def _ma_chip(it: dict, period: int) -> str:
    dev = it.get(f"dev{period}")
    ma = it.get(f"ma{period}")
    text, cls = _dev_text(dev)
    return (
        f'<div class="ma-chip" data-ma="{period}" style="--mc:{MA_COLORS[period]}">'
        f'<span class="ma-name">{tip("ma", f"MA{period}")}</span>'
        f'<b class="ma-pct {cls}">{text}</b>'
        f'<span class="ma-val">{fmt(ma, 0)}</span>'
        f'</div>'
    )


def quadrant_svg(items: list[dict]) -> str:
    W, H = 1040, 640
    ml, mr, mt, mb = 68, 24, 24, 60
    pw, ph = W - ml - mr, H - mt - mb

    valid = [it for it in items if it.get("temp") is not None]
    devs = []
    for it in valid:
        for period in MA_PERIODS:
            value = it.get(f"dev{period}")
            if value is not None:
                devs.append(float(value))
    if not devs:
        devs = [-10.0, 10.0]
    lo = min(-5.0, math.floor(min(devs) / 5.0) * 5.0 - 2.0)
    hi = max(5.0, math.ceil(max(devs) / 5.0) * 5.0 + 2.0)
    lo = min(lo, -2.0)
    hi = max(hi, 2.0)

    def x(temp: float) -> float:
        return ml + max(0.0, min(100.0, temp)) / 100.0 * pw

    def y(dev: float) -> float:
        d = max(lo, min(hi, dev))
        return mt + (hi - d) / (hi - lo) * ph

    p = [
        f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="温度与趋势象限图">',
        f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#ffffff" stroke="#e5e7eb"/>',
        f'<rect x="{x(0)}" y="{y(hi)}" width="{x(30)-x(0)}" height="{y(0)-y(hi)}" fill="#e8f7f1"/>',
        f'<rect x="{x(0)}" y="{y(0)}" width="{x(30)-x(0)}" height="{y(lo)-y(0)}" fill="#eaf2ff"/>',
        f'<rect x="{x(70)}" y="{y(hi)}" width="{x(100)-x(70)}" height="{y(0)-y(hi)}" fill="#fdecec"/>',
        f'<rect x="{x(70)}" y="{y(0)}" width="{x(100)-x(70)}" height="{y(lo)-y(0)}" fill="#f3eefb"/>',
        f'<rect x="{x(30)}" y="{y(hi)}" width="{x(70)-x(30)}" height="{y(lo)-y(hi)}" fill="#fff9e6"/>',
    ]

    for d in (-30, -20, -10, 0, 10, 20):
        if not (lo <= d <= hi):
            continue
        dash = ' stroke-dasharray="5 4"' if d == 0 else ""
        color = "#9ca3af" if d == 0 else "#eef0f3"
        p.append(
            f'<line x1="{ml}" y1="{y(d)}" x2="{ml+pw}" y2="{y(d)}" '
            f'stroke="{color}" stroke-width="1.2"{dash}/>'
        )
        p.append(
            f'<text x="{ml-10}" y="{y(d)}" text-anchor="end" dominant-baseline="middle" '
            f'fill="#9ca3af" font-size="12">{d}%</text>'
        )

    for t in (30, 70):
        p.append(
            f'<line x1="{x(t)}" y1="{mt}" x2="{x(t)}" y2="{mt+ph}" '
            f'stroke="#9ca3af" stroke-width="1.2" stroke-dasharray="5 4"/>'
        )

    for t, label in ((0, "0"), (30, "30"), (50, "50"), (70, "70"), (100, "100")):
        p.append(
            f'<text x="{x(t)}" y="{mt+ph+22}" text-anchor="middle" fill="#6b7280" '
            f'font-size="12">{label}</text>'
        )

    p.append(
        f'<text x="{ml+pw/2}" y="{H-14}" text-anchor="middle" fill="#374151" '
        f'font-size="13">估值温度（0–100）</text>'
    )
    p.append(
        f'<text transform="rotate(-90 18 {mt+ph/2})" x="18" y="{mt+ph/2}" '
        f'text-anchor="middle" fill="#374151" font-size="13">均线偏离率（%）</text>'
    )

    def overlaps(a, b) -> bool:
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])

    corner_rects = []
    corners = [
        (x(2), y(hi) + 15, "start", "低估 · 趋势强", "#0e9f6e"),
        (x(2), y(lo) - 9, "start", "低估 · 趋势弱", "#2563eb"),
        (x(98), y(hi) + 15, "end", "高估 · 趋势强", "#e05252"),
        (x(98), y(lo) - 9, "end", "高估 · 趋势弱", "#7c6bb0"),
    ]
    for cx0, cy0, anchor, text, color in corners:
        p.append(
            f'<text x="{cx0:.1f}" y="{cy0:.1f}" text-anchor="{anchor}" fill="{color}" '
            f'font-size="11" opacity="0.9">{text}</text>'
        )
        tw = len(text) * 11 + 4
        if anchor == "start":
            x0, x1 = cx0, cx0 + tw
        else:
            x0, x1 = cx0 - tw, cx0
        corner_rects.append((x0, cy0 - 11, x1, cy0 + 4))

    default_layer = DEFAULT_MA if DEFAULT_MA in MA_PERIODS else MA_PERIODS[-1]
    for period in MA_PERIODS:
        visible = "block" if period == default_layer else "none"
        p.append(f'<g class="quad-layer" data-ma="{period}" style="display:{visible}">')
        placed = list(corner_rects)
        points = []
        for it in valid:
            dev = it.get(f"dev{period}")
            if dev is None:
                continue
            cx, cy = x(it["temp"]), y(dev)
            stage = stage_of(it["temp"], dev)
            color = stage_color(stage)
            p.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.5" fill="{color}" '
                f'fill-opacity="0.92" stroke="#ffffff" stroke-width="2">'
                f'<title>{esc(it["name"])}｜温度 {fmt(it["temp"],1)}｜'
                f'MA{period}偏离 {fmt(dev,2,"%")}｜{esc(stage)}</title></circle>'
            )
            points.append((it, cx, cy, dev))
            placed.append((cx - 7, cy - 7, cx + 7, cy + 7))

        for it, cx, cy, dev in points:
            name = it["name"]
            tw = len(name) * 11.2 + 6
            candidates = [
                (cx + 11, cy - 9, "start"),
                (cx + 11, cy + 16, "start"),
                (cx - 11, cy - 9, "end"),
                (cx - 11, cy + 16, "end"),
                (cx + 11, cy + 7, "start"),
                (cx - 11, cy + 7, "end"),
                (cx, cy - 14, "middle"),
                (cx, cy + 22, "middle"),
            ]
            chosen = None
            for lx, ly, anchor in candidates:
                if anchor == "start":
                    x0, x1 = lx, lx + tw
                elif anchor == "end":
                    x0, x1 = lx - tw, lx
                else:
                    x0, x1 = lx - tw / 2, lx + tw / 2
                y0, y1 = ly - 11, ly + 4
                if x0 < ml + 2 or x1 > ml + pw - 2 or y0 < mt + 2 or y1 > mt + ph - 2:
                    continue
                rect = (x0, y0, x1, y1)
                if any(overlaps(rect, r) for r in placed):
                    continue
                chosen = (lx, ly, anchor, rect)
                break
            if chosen:
                lx, ly, anchor, rect = chosen
                placed.append(rect)
                p.append(
                    f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" fill="#111827" '
                    f'font-size="11.5" font-weight="600" paint-order="stroke" '
                    f'stroke="#ffffff" stroke-width="3" stroke-linejoin="round">'
                    f'{esc(name)}</text>'
                )
        p.append("</g>")

    p.append("</svg>")
    return "".join(p)


def spark_svg(spark: list[list]) -> str:
    if not spark or len(spark) < 10:
        return ""
    closes = [row[1] for row in spark if row[1] is not None]
    if len(closes) < 10:
        return ""

    series = []
    for idx in range(len(MA_PERIODS)):
        series.append([row[2 + idx] for row in spark])
    values = closes + [v for s in series for v in s if v is not None]
    lo, hi = min(values), max(values)
    if hi <= lo:
        hi = lo + 1.0
    w, h, pad = 260.0, 64.0, 4.0

    def sx(i: int) -> float:
        return pad + i / (len(spark) - 1) * (w - 2 * pad)

    def sy(v: float) -> float:
        return h - pad - (v - lo) / (hi - lo) * (h - 2 * pad)

    close_pts = " ".join(
        f"{sx(i):.1f},{sy(row[1]):.1f}"
        for i, row in enumerate(spark) if row[1] is not None
    )
    area = (
        f"M {sx(0):.1f},{h-pad:.1f} L {close_pts} "
        f"L {sx(len(spark)-1):.1f},{h-pad:.1f} Z"
    )
    last_i = max(i for i, row in enumerate(spark) if row[1] is not None)

    parts = [
        f'<svg viewBox="0 0 {w:.0f} {h:.0f}" width="100%" height="64" preserveAspectRatio="none">',
        f'<path d="{area}" fill="#2563eb" opacity="0.07"/>',
        f'<polyline points="{close_pts}" fill="none" stroke="#2563eb" stroke-width="1.6"/>',
    ]
    for idx, period in enumerate(MA_PERIODS):
        pts = " ".join(
            f"{sx(i):.1f},{sy(v):.1f}"
            for i, v in enumerate(series[idx]) if v is not None
        )
        if pts:
            parts.append(
                f'<polyline class="ma-line" data-ma="{period}" points="{pts}" fill="none" '
                f'stroke="{MA_COLORS[period]}" stroke-width="1.3" stroke-dasharray="4 3"/>'
            )
    parts.append(
        f'<circle cx="{sx(last_i):.1f}" cy="{sy(spark[last_i][1]):.1f}" r="2.6" fill="#2563eb"/>'
    )
    parts.append("</svg>")
    return "".join(parts)


def temp_bar(temp: float) -> str:
    return (
        '<div class="tbar">'
        f'<div class="tseg" style="width:30%;background:{COLOR_TEMP_LOW}"></div>'
        f'<div class="tseg" style="width:40%;background:#d9a21b"></div>'
        f'<div class="tseg" style="width:30%;background:{COLOR_TEMP_HIGH}"></div>'
        f'<div class="tmark" style="left:{max(0,min(100,temp)):.2f}%"></div>'
        '</div>'
        '<div class="tbar-labels"><span>0 低估</span><span>30</span><span>70 高估</span><span>100</span></div>'
    )


def _change_text(value, suffix: str = "") -> tuple[str, str]:
    if value is None:
        return "—", "flat"
    cls = "up" if value > 0 else ("down" if value < 0 else "flat")
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}{suffix}", cls


def render_card(it: dict) -> str:
    zone = it["zone"]
    color = zone_color(zone)
    stage = it["stage"]
    sch = stage_color(stage)
    temp = it["temp"] if it["temp"] is not None else 0.0
    chg_text, chg_cls = _change_text(it.get("temp_chg"))
    cache_tag = '<span class="cache-tag">缓存</span>' if it.get("source_status") == "cache" else ""
    short_tag = (
        '<span class="warn-tag" title="历史窗口偏短，分位噪声较大">分位不稳定</span>'
        if it.get("short_history") else ""
    )
    diverge_html = ""
    if it.get("pct_diverge"):
        spread = fmt(it.get("pct_spread"), 1)
        diverge_html = (
            f'<div class="diverge-tip">PE/PB 分位差 {spread}pp，均值温度请结合两边分位看</div>'
        )
    ma_chips = "".join(_ma_chip(it, p) for p in MA_PERIODS)

    return f"""
    <article class="idx-card">
      <div class="idx-head">
        <div class="idx-title">
          <span class="idx-name">{esc(it["name"])}</span>
          <span class="idx-code">{esc(it["code"])}{short_tag}</span>
        </div>
        <span class="badge" style="color:{sch};background:{sch}14;border-color:{sch}3d">{esc(zone)} · {esc(stage)}</span>
      </div>
      <div class="temp-line">
        <span class="temp-num" style="color:{color}">{temp:.1f}</span>
        <span class="temp-unit">℃</span>
        <span class="temp-chg {chg_cls}">{chg_text}</span>
      </div>
      {temp_bar(temp)}
      {diverge_html}
      <div class="mini-grid two">
        <div class="mini">
          <div class="mini-label">{tip("pe")}</div>
          <div class="mini-value">{fmt(it.get("pe"), 2)}</div>
          <div class="mini-sub">{tip("pe_pct", "分位")} {fmt(it.get("pe_pct"), 1, "%")}</div>
        </div>
        <div class="mini">
          <div class="mini-label">{tip("pb")}</div>
          <div class="mini-value">{fmt(it.get("pb"), 2)}</div>
          <div class="mini-sub">{tip("pb_pct", "分位")} {fmt(it.get("pb_pct"), 1, "%")}</div>
        </div>
      </div>
      <div class="current-line">
        <span>当前点位</span><b>{fmt(it.get("close"), 2)}</b>
        <span class="muted">{tip("stage")}按 MA{DEFAULT_MA} · 规则分箱</span>
      </div>
      <div class="ma-grid">{ma_chips}</div>
      <div class="spark">{spark_svg(it.get("spark") or [])}</div>
      <div class="idx-foot">
        <span>{esc(it["window_label"])}</span>
        <span>{esc(it["date"])}{cache_tag}</span>
      </div>
    </article>
    """


def render_table(items: list[dict]) -> str:
    rows = []
    for it in items:
        color = zone_color(it["zone"])
        sch = stage_color(it["stage"])
        ma_cells = "".join(
            f'<span class="tma" data-ma="{p}" style="--mc:{MA_COLORS[p]}">'
            f'{p}日 <b class="{_dev_text(it.get(f"dev{p}"))[1]}">'
            f'{_dev_text(it.get(f"dev{p}"))[0]}</b></span>'
            for p in MA_PERIODS
        )
        rows.append(f"""
        <tr>
          <td data-v="{esc(it["name"])}"><b>{esc(it["name"])}</b></td>
          <td data-v="{esc(it["code"])}" class="mono muted">{esc(it["code"])}</td>
          <td data-v="{it.get("close") or -1}">{fmt(it.get("close"), 2)}</td>
          <td data-v="{it.get("pe") or -1}">{fmt(it.get("pe"), 2)}</td>
          <td data-v="{it.get("pe_pct") or -1}">{fmt(it.get("pe_pct"), 1, "%")}</td>
          <td data-v="{it.get("pb") or -1}">{fmt(it.get("pb"), 2)}</td>
          <td data-v="{it.get("pb_pct") or -1}">{fmt(it.get("pb_pct"), 1, "%")}</td>
          <td data-v="{it.get("temp") or -1}"><b style="color:{color}">{fmt(it.get("temp"), 1)}</b></td>
          <td class="ma-cell">{ma_cells}</td>
          <td data-v="{esc(it["stage"])}"><span class="dot" style="background:{sch}"></span>{esc(it["stage"])}</td>
          <td data-v="{esc(it["window_label"])}" class="muted">{esc(it["window_label"])}</td>
          <td data-v="{esc(it["date"])}" class="mono muted">{esc(it["date"])}</td>
        </tr>
        """)
    return "".join(rows)


def stat_card(label: str, value: str, sub: str, color: str = "#111827",
              tip_key: str | None = None) -> str:
    label_html = tip(tip_key, label) if tip_key else esc(label)
    return f"""
    <div class="stat">
      <div class="stat-label">{label_html}</div>
      <div class="stat-value" style="color:{color}">{value}</div>
      <div class="stat-sub">{sub}</div>
    </div>
    """


MARKET_ALERT_TEMP = 20.0
# 与国家队模块一致：份额估算变动达到 50 亿视为持仓异常波动
HOLDING_FLOW_YI = 50.0


def _load_guojia_cache() -> dict | None:
    try:
        from guojia_dui import load_payload_cache
        return load_payload_cache()
    except Exception:
        return None


def _guojia_home_alerts(payload: dict | None) -> list[tuple[str, str, str]]:
    """返回 [(href, title, sub), ...]。含异常放量与持仓波动。"""
    if not payload:
        return []
    summary = payload.get("summary") or {}
    alerts = payload.get("alerts") or []
    out: list[tuple[str, str, str]] = []

    alert_count = int(summary.get("alert_count") or 0)
    watch_count = int(summary.get("watch_count") or 0)
    basket_anomaly = str(summary.get("basket_anomaly") or "")
    jump_code = ""
    for it in alerts:
        if it.get("anomaly") == "异常放量" and it.get("code"):
            jump_code = str(it["code"])
            break
    if not jump_code:
        for it in alerts:
            if it.get("code"):
                jump_code = str(it["code"])
                break
    href = f"/guojia-dui?code={jump_code}" if jump_code else "/guojia-dui"

    if alert_count > 0 or basket_anomaly == "异常放量":
        names = "、".join(
            str(it.get("name") or it.get("code") or "")
            for it in alerts if it.get("anomaly") == "异常放量"
        )[:48]
        title = f"国家队观察：异常放量 {alert_count} 只"
        if names:
            title += f"（{names}{'…' if len(names) >= 48 else ''}）"
        out.append((href, title, "点击跳转国家队板块查看 K 线与成交明细。"))
    elif watch_count >= 3 or basket_anomaly == "放量观察":
        out.append((
            href,
            f"国家队观察：放量观察 {watch_count} 只",
            "成交额处于观察阈值，点击查看国家队板块。",
        ))

    status = str(summary.get("status") or "")
    share = summary.get("share_flow_yi")
    try:
        share_f = float(share) if share is not None else None
    except (TypeError, ValueError):
        share_f = None
    holding = ("净申购" in status) or ("净赎回" in status)
    if share_f is not None and abs(share_f) >= HOLDING_FLOW_YI:
        holding = True
    if holding:
        parts = ["国家队持仓出现异常波动"]
        if status:
            parts.append(status)
        if share_f is not None:
            parts.append(f"份额估算变动 {share_f:.2f} 亿")
        out.append((href, " · ".join(parts), "点击查看国家队持仓与成交明细。"))
    return out


def _home_alert_html(market_temp: float, guojia: dict | None) -> str:
    blocks = []
    if market_temp is not None and market_temp < MARKET_ALERT_TEMP:
        blocks.append(
            f'<div class="alert-banner cold">全市场温度 {market_temp:.1f}℃，已低于 20'
            f'<span>万得全A 估值温度处于明显偏低区间，仅作研究提示。</span></div>'
        )
    for href, title, sub in _guojia_home_alerts(guojia):
        blocks.append(
            f'<a class="alert-banner hot" href="{esc(href)}">{esc(title)}'
            f'<span>{esc(sub)}</span></a>'
        )
    if not blocks:
        return ""
    return '<div class="alert-stack">' + "".join(blocks) + "</div>"


def render(items: list[dict], as_of: str, generated_at: str, notice: str = "") -> str:
    items = sorted(items, key=lambda x: (x.get("temp") is None, x.get("temp") or 0))
    med_temp = statistics.median([it["temp"] for it in items if it.get("temp") is not None]) if items else 0
    market = next((it for it in items if it["name"] == "万得全A"), None)
    market_temp = market["temp"] if market and market.get("temp") is not None else med_temp
    market_zone = market["zone"] if market else ("低估" if market_temp < TEMP_LOW else ("高估" if market_temp >= TEMP_HIGH else "正常"))
    low_count = sum(1 for it in items if (it.get("temp") or 0) < TEMP_LOW)
    high_count = sum(1 for it in items if (it.get("temp") or 0) >= TEMP_HIGH)
    coldest = min(items, key=lambda x: x.get("temp") if x.get("temp") is not None else 999) if items else None
    hottest = max(items, key=lambda x: x.get("temp") if x.get("temp") is not None else -1) if items else None

    kpis = "".join([
        stat_card("全市场温度", f"{market_temp:.1f}℃", f"万得全A · {market_zone}",
                  zone_color(market_zone), tip_key="market_temp"),
        stat_card("中位温度", f"{med_temp:.1f}℃", f"{len(items)} 个宽基指数",
                  "#111827", tip_key="median_temp"),
        stat_card("低估数量", str(low_count), f"温度 < {TEMP_LOW}",
                  COLOR_TEMP_LOW, tip_key="zone"),
        stat_card("高估数量", str(high_count), f"温度 ≥ {TEMP_HIGH}",
                  COLOR_TEMP_HIGH, tip_key="zone"),
        stat_card(
            "最冷 / 最热",
            esc(coldest["name"]) if coldest else "—",
            (
                f"{coldest['temp']:.1f}℃　|　{hottest['name']} {hottest['temp']:.1f}℃"
                if coldest and hottest else ""
            ),
            "#2563eb",
            tip_key="temp",
        ),
    ])

    legend = "".join(
        f'<span class="legend-item"><i style="background:{color}"></i>{esc(stage)}</span>'
        for stage, color in STAGE_COLORS.items() if stage != "数据不足"
    )

    ma_toggles = "".join(
        f'<label class="ma-toggle-label"><input type="checkbox" class="ma-toggle" '
        f'value="{p}" checked/> {p}日</label>'
        for p in MA_PERIODS
    )
    quad_options = "".join(
        f'<option value="{p}"{" selected" if p == DEFAULT_MA else ""}>{p}日</option>'
        for p in MA_PERIODS
    )

    cards = "".join(render_card(it) for it in items)
    rows = render_table(items)
    alert_html = _home_alert_html(market_temp, _load_guojia_cache())
    notice_html = (
        f'<div class="notice" style="margin:0 0 18px;padding:12px 16px;border-radius:10px;'
        f'background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:13px;line-height:1.7">'
        f'{esc(notice)}</div>'
        if notice else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<meta name="data-date" content="{esc(as_of)}"/>
<meta name="generated-at" content="{esc(generated_at)}"/>
<title>A股宽基指数估值温度 · {esc(as_of)}</title>
<style>{CSS}{TIPS_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div>
      <div class="kicker">A股宽基指数 · {tip("temp", "估值温度")}</div>
      <h1>温度 × 趋势 仪表盘</h1>
      <p class="sub">{tip("pe")} / {tip("pb")} 十年历史分位合成{tip("temp", "估值温度")}，叠加 15 / 30 / 60 / 120 日{tip("dev", "均线偏离率")}，按温度×趋势规则分箱呈现（非周期定论）。</p>
      <div class="method">
        <span>{tip("temp")} =（{tip("pe_pct")} + {tip("pb_pct")}）/ 2</span>
        <span>{tip("dev", "偏离")} = 收盘价 / {tip("ma", "均线")} − 1</span>
        <span>不足 10 年标注“上市以来”</span>
      </div>
      <div class="tools">
        <button class="btn primary app-only" id="btnRefresh" type="button">刷新数据</button>
        <a class="btn app-only" href="/history">历史数据</a>
        <a class="btn app-only" href="/ratios">比值监测</a>
        <a class="btn app-only" href="/avg-price">平均股价</a>
        <a class="btn app-only" href="/guojia-dui">国家队</a>
        <a class="btn app-only" href="/etf-scale">ETF规模</a>
        <a class="btn app-only" href="/fed">美联储</a>
        <a class="btn app-only" href="/api/onecard" target="_blank">生成一图流</a>
        <span class="app-status" id="appStatus"></span>
      </div>
      <div class="ma-tools">
        <span class="ma-tools-label">{tip("ma", "均线显示")}</span>
        {ma_toggles}
        <span class="ma-tools-hint">可多选；图表、卡片、表格同步</span>
      </div>
    </div>
    <div class="asof">
      <div class="asof-label">数据日期</div>
      <div class="asof-value">{esc(as_of)}</div>
      <div class="asof-note">生成于 {esc(generated_at)}</div>
    </div>
  </header>

  {alert_html}
  {notice_html}

  <section class="kpi-grid">{kpis}</section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>{tip("temp")} × 趋势 象限</h2>
        <p class="panel-desc">横轴越左越便宜，纵轴越上趋势越强；左下是“低估但趋势弱”，右下是“高估且趋势弱”。点位颜色对应{tip("stage")}。</p>
      </div>
      <div class="legend">{legend}</div>
    </div>
    <div class="quad-tools">
      <label>象限纵轴
        <select id="quadMa">{quad_options}</select>
      </label>
      <span class="muted">切换均线后，点位颜色按对应均线的阶段重新计算；卡片阶段默认按 MA{DEFAULT_MA}。</span>
    </div>
    {quadrant_svg(items)}
  </section>

  <section>
    <div class="section-head">
      <h2>指数{tip("temp", "温度")}卡</h2>
      <span class="muted">按温度从低到高排列；指标旁 ? 可查看解释</span>
    </div>
    <div class="card-grid">{cards}</div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>指标明细</h2>
        <p class="panel-desc">点击表头可排序；分位为 0–100 的时间分位，均线偏离率为百分比。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table id="tbl">
        <thead>
          <tr>
            <th data-sort="s">指数</th>
            <th data-sort="s">代码</th>
            <th data-sort="n">收盘</th>
            <th data-sort="n">{tip("pe")}</th>
            <th data-sort="n">{tip("pe_pct")}</th>
            <th data-sort="n">{tip("pb")}</th>
            <th data-sort="n">{tip("pb_pct")}</th>
            <th data-sort="n">{tip("temp")}</th>
            <th>{tip("dev")}</th>
            <th data-sort="s">{tip("stage")}</th>
            <th data-sort="s">{tip("window")}</th>
            <th data-sort="s">数据日期</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </section>

  <footer>
    <p><b>数据来源：</b>韭圈儿 funddb 公开接口（日频 PE / PB / 收盘价），本地缓存于 <span class="mono">data/raw/</span>。温度、分位、均线、阶段均为本程序自行计算。</p>
    <p><b>阶段规则：</b>|偏离|&lt;{TREND_DEADBAND:g}% → 震荡期；温度&lt;30 且偏离&lt;0 → 低估期；温度&lt;30 且偏离&gt;0 → 复苏期；30≤温度&lt;70 且偏离&gt;0 → 牛市期；温度≥70 且偏离&gt;0 → 高估期；温度≥70 且偏离&lt;0 → 回撤期；30≤温度&lt;70 且偏离&lt;0 → 调整期。默认用 MA{DEFAULT_MA} 判定，象限切换时按所选均线重算。阶段为规则分箱，非周期定论。</p>
    <p><b>历史快照：</b>最多保留最近 {HISTORY_YEARS} 年；可在“历史数据”页按时间范围手动清理。底层 PE/PB 原始序列保留十年，用于计算十年分位。</p>
    <p><b>说明：</b>估值温度只表示当前估值在自身历史中的位置，不代表未来涨跌。涨跌方向色为红涨绿跌；温度条仍为凉绿热红（贵贱）。数据可能存在滞后或口径差异，本页面仅用于研究记录，不构成投资建议。</p>
  </footer>
</div>
{tips_modal_html()}
<script>{JS}</script>
<script>{TIPS_JS}</script>
</body>
</html>
"""


CSS = """
:root{
  --bg:#f3f5f7; --card:#ffffff; --ink:#111827; --muted:#6b7280;
  --line:#e5e7eb; --low:#0e9f6e; --mid:#d9a21b; --high:#e05252;
  --blue:#2563eb; --up:#e05252; --down:#0e9f6e;
}
*{box-sizing:border-box}
html{
  scrollbar-width:thin;
  scrollbar-color:#c5cbd3 transparent;
}
::-webkit-scrollbar{width:8px;height:8px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{
  background:#c5cbd3; border-radius:999px; border:2px solid transparent;
  background-clip:padding-box;
}
::-webkit-scrollbar-thumb:hover{background:#9aa3af; background-clip:padding-box}
::-webkit-scrollbar-corner{background:transparent}
body{
  margin:0; background:var(--bg); color:var(--ink);
  font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:1280px;margin:0 auto;padding:24px 22px 48px}
.hero{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:16px}
.kicker{font-size:12px;letter-spacing:.14em;color:var(--blue);font-weight:700;text-transform:uppercase}
.hero h1{margin:6px 0 6px;font-size:32px;line-height:1.2;letter-spacing:-.02em}
.sub{margin:0;color:var(--muted);font-size:14px;line-height:1.65;max-width:760px}
.method{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:12px}
.method > span{
  display:inline-flex;align-items:center;gap:2px;flex-wrap:wrap;
  min-height:28px;box-sizing:border-box;
  font-size:12px;line-height:1.35;color:#374151;
  background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px 11px;
}
.method > span .term{gap:2px}
.tools{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:12px}
.btn{display:inline-flex;align-items:center;justify-content:center;height:32px;padding:0 12px;border-radius:9px;border:1px solid var(--line);background:#fff;color:#111827;font-size:12.5px;font-weight:700;cursor:pointer;text-decoration:none}
.btn:hover{border-color:#cbd5e1;background:#fafafa}
.btn.primary{background:#111827;color:#fff;border-color:#111827}
.btn.primary:hover{background:#1f2937}
.btn:disabled{opacity:.5;cursor:not-allowed}
.app-status{font-size:11.5px;color:var(--muted)}
.ma-tools{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:10px;font-size:12px;color:#374151}
.ma-tools-label{font-weight:700;color:#111827}
.ma-toggle-label{display:inline-flex;align-items:center;gap:4px;background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px 9px;cursor:pointer;user-select:none}
.ma-toggle-label input{accent-color:#2563eb}
.ma-tools-hint{font-size:11px;color:#9ca3af}
body.static-mode .app-only{opacity:.45;pointer-events:none}
.asof{
  flex:0 0 auto;align-self:flex-start;min-width:168px;max-width:220px;
  text-align:left;background:#fff;border:1px solid var(--line);border-radius:14px;
  padding:12px 14px;box-shadow:0 1px 2px rgba(16,24,40,.04);
}
.asof-label{font-size:12px;color:var(--muted);line-height:1.3}
.asof-value{font-size:20px;font-weight:800;margin:6px 0 4px;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.asof-note{font-size:11px;color:var(--muted);line-height:1.35}
.alert-stack{display:flex;flex-direction:column;gap:8px;margin:0 0 14px}
.alert-banner{display:block;padding:14px 16px;border-radius:12px;font-size:15px;font-weight:800;line-height:1.55;text-decoration:none}
.alert-banner span{display:block;margin-top:2px;font-size:12.5px;font-weight:650;line-height:1.5}
.alert-banner.cold{background:#e8f7f1;border:1px solid #6ee7b7;color:#065f46}
.alert-banner.cold span{color:#047857}
.alert-banner.hot{background:#fdecec;border:1px solid #fca5a5;color:#991b1b}
.alert-banner.hot span{color:#b91c1c}
.kpi-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-bottom:14px}
@media (max-width:1100px){
  .kpi-grid{grid-template-columns:repeat(auto-fit,minmax(168px,1fr))}
}
.stat{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:0 1px 2px rgba(16,24,40,.03)}
.stat-label{font-size:12px;color:var(--muted)}
.stat-value{font-size:26px;font-weight:800;margin:5px 0 3px;font-variant-numeric:tabular-nums}
.stat-sub{font-size:12px;color:var(--muted);line-height:1.5}
.panel{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px 18px;margin:14px 0;box-shadow:0 1px 2px rgba(16,24,40,.03)}
.panel-head{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;flex-wrap:wrap;margin-bottom:10px}
.panel-head h2,.section-head h2{margin:0;font-size:18px}
.panel-desc{margin:5px 0 0;color:var(--muted);font-size:12.5px}
.legend{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;font-size:12px;color:#374151}
.legend-item{display:inline-flex;align-items:center;gap:6px}
.legend-item i{width:9px;height:9px;border-radius:50%;display:inline-block}
.quad-tools{display:flex;flex-wrap:wrap;align-items:center;gap:14px;margin:4px 0 8px;font-size:12px;color:#374151}
.quad-tools label{display:inline-flex;align-items:center;gap:6px;font-weight:700}
.quad-tools select,.history-form select,.history-form input{border:1px solid var(--line);border-radius:8px;background:#fff;padding:6px 9px;font-size:12.5px;color:#111827}
.section-head{display:flex;align-items:baseline;justify-content:space-between;margin:26px 0 12px}
.muted{color:var(--muted)}
.mono{font-family:Consolas,"SFMono-Regular",Menlo,monospace}
.card-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(315px,1fr));gap:14px}
.idx-card{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px 17px 13px;box-shadow:0 1px 2px rgba(16,24,40,.03);display:flex;flex-direction:column;gap:10px}
.idx-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.idx-title{display:flex;flex-direction:column;gap:2px}
.idx-name{font-size:16px;font-weight:800}
.idx-code{font-size:11px;color:var(--muted);font-family:Consolas,monospace}
.badge{font-size:11px;font-weight:700;padding:4px 8px;border-radius:999px;border:1px solid transparent;white-space:nowrap}
.temp-line{display:flex;align-items:baseline;gap:6px}
.temp-num{font-size:34px;font-weight:800;line-height:1;font-variant-numeric:tabular-nums}
.temp-unit{font-size:14px;color:var(--muted)}
.temp-chg{margin-left:auto;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums}
.up{color:var(--up)}
.down{color:var(--down)}
.flat{color:var(--muted)}
.warn-tag{margin-left:6px;color:#b45309;background:#fff7ed;border:1px solid #fed7aa;border-radius:999px;padding:1px 6px;font-size:10px;font-weight:700}
.diverge-tip{font-size:11px;color:#9a3412;background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;padding:6px 8px;line-height:1.4}
.tbar{position:relative;display:flex;height:12px;border-radius:999px;overflow:visible;background:#eef0f3}
.tseg{height:12px}
.tseg:first-child{border-radius:999px 0 0 999px}
.tseg:last-of-type{border-radius:0 999px 999px 0}
.tmark{position:absolute;top:-4px;width:2px;height:20px;background:#111827;transform:translateX(-50%);border-radius:2px}
.tmark:after{content:"";position:absolute;top:-5px;left:-4px;border-left:5px solid transparent;border-right:5px solid transparent;border-top:7px solid #111827}
.tbar-labels{display:flex;justify-content:space-between;font-size:10px;color:#9ca3af;margin-top:3px}
.mini-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.mini-grid.two{grid-template-columns:repeat(2,1fr)}
.mini{background:#fafbfc;border:1px solid #f0f1f3;border-radius:10px;padding:8px 9px}
.mini-label{font-size:10.5px;color:var(--muted)}
.mini-value{font-size:16px;font-weight:800;margin:2px 0;font-variant-numeric:tabular-nums}
.mini-sub{font-size:10.5px;color:var(--muted)}
.current-line{display:flex;align-items:baseline;gap:8px;font-size:11.5px;color:var(--muted)}
.current-line b{font-size:13px;color:#111827;font-variant-numeric:tabular-nums}
.current-line .muted{margin-left:auto;font-size:10.5px}
.ma-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:7px}
.ma-chip{background:#fafbfc;border:1px solid #f0f1f3;border-left:3px solid var(--mc);border-radius:9px;padding:6px 8px;display:grid;grid-template-columns:auto 1fr;align-items:baseline;gap:2px 6px}
.ma-name{font-size:10.5px;color:var(--muted)}
.ma-pct{font-size:12.5px;font-weight:800;text-align:right;font-variant-numeric:tabular-nums}
.ma-val{grid-column:1 / -1;font-size:10px;color:#9ca3af;font-variant-numeric:tabular-nums}
.spark{margin-top:1px;border-top:1px dashed #eef0f3;padding-top:6px}
.idx-foot{display:flex;justify-content:space-between;font-size:10.5px;color:#9ca3af;border-top:1px solid #f3f4f6;padding-top:8px}
.cache-tag{margin-left:6px;color:#b45309;background:#fff7ed;border:1px solid #fed7aa;border-radius:999px;padding:1px 5px}
.table-wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:12.5px;min-width:1180px}
th,td{padding:9px 10px;border-bottom:1px solid #f1f2f4;text-align:right;white-space:nowrap}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2),th:nth-child(9),td:nth-child(9),th:nth-child(10),td:nth-child(10),th:nth-child(11),td:nth-child(11){text-align:left}
th{font-size:11px;color:var(--muted);font-weight:700;background:#fafbfc;cursor:pointer;user-select:none;position:sticky;top:0}
th:hover{color:var(--ink)}
tbody tr:hover{background:#fafcff}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px;vertical-align:1px}
.ma-cell{min-width:260px;white-space:normal}
.tma{display:inline-flex;align-items:center;gap:3px;font-size:10.5px;color:var(--muted);background:#fafbfc;border:1px solid #f0f1f3;border-left:3px solid var(--mc);border-radius:6px;padding:2px 5px;margin:1px 3px 1px 0}
.tma b{font-size:11px;font-variant-numeric:tabular-nums}
footer{margin-top:26px;color:var(--muted);font-size:11.5px;line-height:1.8;border-top:1px solid var(--line);padding-top:16px}
footer p{margin:4px 0}
@media (max-width:720px){
  .wrap{padding:18px 14px 36px}
  .hero{flex-direction:column;gap:12px}
  .asof{width:100%;max-width:none;min-width:0}
  .hero h1{font-size:26px}
  .card-grid{grid-template-columns:1fr}
}
"""

JS = """
(function(){
  var body = document.body;
  var isApp = location.protocol === 'http:' || location.protocol === 'https:';
  var statusEl = document.getElementById('appStatus');
  var toggles = Array.prototype.slice.call(document.querySelectorAll('.ma-toggle'));
  var quad = document.getElementById('quadMa');
  var STORE_KEY = 'aStockMaSelection';

  function selectedMas(){
    var s = toggles.filter(function(t){return t.checked;}).map(function(t){return t.value;});
    if(!s.length){
      var fallback = toggles.filter(function(t){return t.value === '120';})[0] || toggles[toggles.length - 1];
      if(fallback){ fallback.checked = true; s = [fallback.value]; }
    }
    return s;
  }

  function showQuad(ma){
    document.querySelectorAll('.quad-layer').forEach(function(g){
      g.style.display = g.getAttribute('data-ma') === String(ma) ? 'block' : 'none';
    });
  }

  function applyMa(){
    var s = selectedMas();
    document.querySelectorAll('.ma-chip, .tma, .ma-line').forEach(function(el){
      el.style.display = s.indexOf(el.getAttribute('data-ma')) >= 0 ? '' : 'none';
    });
    if(quad){
      var current = quad.value;
      quad.innerHTML = '';
      s.forEach(function(v){
        var o = document.createElement('option');
        o.value = v; o.textContent = v + '日'; quad.appendChild(o);
      });
      if(s.indexOf(current) < 0) current = s.indexOf('120') >= 0 ? '120' : s[0];
      quad.value = current;
      showQuad(current);
    }
    try{ localStorage.setItem(STORE_KEY, JSON.stringify(s)); }catch(e){}
  }

  try{
    var saved = JSON.parse(localStorage.getItem(STORE_KEY) || 'null');
    if(Array.isArray(saved) && saved.length){
      toggles.forEach(function(t){ t.checked = saved.indexOf(t.value) >= 0; });
    }
  }catch(e){}
  toggles.forEach(function(t){ t.addEventListener('change', applyMa); });
  if(quad){ quad.addEventListener('change', function(){ showQuad(quad.value); }); }
  applyMa();

  if(!isApp){
    body.classList.add('static-mode');
    if(statusEl) statusEl.textContent = '静态模式：请通过 run.bat 启动应用，刷新 / 历史 / 一图流才可用';
    return;
  }

  var btn = document.getElementById('btnRefresh');
  function setStatus(text){ if(statusEl) statusEl.textContent = text; }

  var timer = null;
  var busy = false;
  var startupTicks = 0;
  var errorTicks = 0;
  var updatingTicks = 0;

  function schedule(ms){
    if(timer){ clearTimeout(timer); }
    timer = setTimeout(poll, ms);
  }

  function minuteKey(value){ return String(value || '').slice(0, 16); }

  // 同一个“新数据”只允许重载一次，防止时间字段不一致时无限刷新
  function reloadOnce(key){
    try{
      if(sessionStorage.getItem('aStockReloadKey') === key){ return false; }
      sessionStorage.setItem('aStockReloadKey', key);
    }catch(e){}
    location.reload();
    return true;
  }

  function poll(){
    if(busy){ return; }
    busy = true;
    fetch('/api/status', {cache:'no-store'}).then(function(r){return r.json();}).then(function(s){
      busy = false;
      errorTicks = 0;

      if(s.updating){
        startupTicks = 0;
        updatingTicks++;
        if(updatingTicks > 150){
          setStatus('更新超时，请点击「刷新数据」重试');
          if(btn){ btn.disabled = false; }
          return;                     // 不再无限等待
        }
        setStatus('自动更新中… ' + (s.message || ''));
        if(btn){ btn.disabled = true; }
        schedule(2000);
        return;
      }
      updatingTicks = 0;

      var metaDate = document.querySelector('meta[name="data-date"]').content;
      var metaGen = document.querySelector('meta[name="generated-at"]').content;
      var dated = s.data_date && s.data_date !== metaDate;
      var gened = s.generated_at && metaGen && minuteKey(s.generated_at) !== minuteKey(metaGen);
      if(dated || gened){
        if(reloadOnce((s.data_date || '') + '|' + minuteKey(s.generated_at))){ return; }
        setStatus('数据已更新，请手动刷新页面');
        if(btn){ btn.disabled = false; }
        return;                       // 不再轮询
      }

      if(startupTicks < 2){
        // 应用刚启动时后台线程可能还没置 updating，多看两次再判定就绪
        startupTicks++;
        setStatus(s.message || ('数据日期 ' + (s.data_date || '')));
        schedule(2500);
        return;
      }

      setStatus(s.message || ('数据日期 ' + (s.data_date || '')));
      if(btn){ btn.disabled = false; }
      // 就绪后不再秒级轮询，只保留 60 秒一次的心跳，用于捕捉 17:30 后的自动更新
      schedule(60000);
    }).catch(function(){
      busy = false;
      errorTicks++;
      setStatus('应用服务未响应');
      if(btn){ btn.disabled = false; }
      if(errorTicks <= 5){ schedule(3000); }   // 失败最多重试 5 次后停止
    });
  }
  if(btn){
    btn.addEventListener('click', function(){
      btn.disabled = true;
      setStatus('正在刷新数据…');
      fetch('/api/refresh', {method:'POST'}).then(function(r){return r.json();}).then(function(j){
        if(j.ok || j.stale){ location.reload(); }
        else { setStatus('刷新失败：' + (j.error || '未知错误')); btn.disabled = false; }
      }).catch(function(){ setStatus('刷新失败'); btn.disabled = false; });
    });
  }
  poll();
})();
"""
