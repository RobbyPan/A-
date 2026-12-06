# -*- coding: utf-8 -*-
"""生成一图流 PNG（Pillow 绘制，不依赖浏览器）。"""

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
    COLOR_FLAT,
    COLOR_TEMP_HIGH,
    COLOR_TEMP_LOW,
    COLOR_TEMP_MID,
    COLOR_UP,
    DEFAULT_MA,
    MA_COLORS,
    MA_PERIODS,
    OUT_DIR,
    STAGE_BG_COLORS,
    STAGE_COLORS,
    ZONE_COLORS,
)

BG = "#f3f5f7"
CARD = "#ffffff"
BORDER = "#e5e7eb"
INK = "#111827"
MUTED = "#6b7280"
ZONE = ZONE_COLORS
STAGE = STAGE_COLORS
STAGE_BG = STAGE_BG_COLORS

_FONT_REG = "C:/Windows/Fonts/msyh.ttc"
_FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"


@lru_cache(maxsize=48)
def _font(size: int, bold: bool = False):
    path = _FONT_BOLD if bold and os.path.exists(_FONT_BOLD) else _FONT_REG
    return ImageFont.truetype(path, size=size)


def _text(draw: ImageDraw.ImageDraw, xy, text, size=14, bold=False,
          color=INK, anchor="la"):
    draw.text(xy, str(text), font=_font(size, bold), fill=color, anchor=anchor)


def _segments(draw, x, y, parts, size=12, gap=0):
    cx = x
    for text, color in parts:
        f = _font(size, False)
        draw.text((cx, y), text, font=f, fill=color, anchor="la")
        cx += draw.textlength(text, font=f) + gap


def _dev(value):
    if value is None:
        return "—", MUTED
    if value < 0:
        color = COLOR_DOWN
    elif value > 0:
        color = COLOR_UP
    else:
        color = COLOR_FLAT
    return f"{value:+.1f}%", color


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
    tx = x + w * max(0, min(100, temp)) / 100
    draw.line([tx, y - 4, tx, y + h + 4], fill=INK, width=2)
    draw.polygon([(tx - 4, y - 5), (tx + 4, y - 5), (tx, y + 1)], fill=INK)


def _card(draw, it, x, y, w, h):
    draw.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=CARD, outline=BORDER, width=1)
    name = it["name"]
    code = it["code"]
    temp = it.get("temp") or 0
    stage = it.get("stage") or "数据不足"
    stage_color = STAGE.get(stage, MUTED)
    zone_color = ZONE.get(it.get("zone"), MUTED)

    _text(draw, (x + 16, y + 10), name, 21, True, INK)
    code_line = code
    if it.get("short_history"):
        code_line = f"{code}  分位不稳定"
    _text(draw, (x + 16, y + 37), code_line, 11, False,
          "#b45309" if it.get("short_history") else MUTED)

    # 温度
    _text(draw, (x + w - 16, y + 6), f"{temp:.1f}", 30, True, zone_color, anchor="ra")
    _text(draw, (x + w - 16, y + 36), "℃", 12, False, MUTED, anchor="ra")

    # 阶段徽标
    label = f"{it.get('zone','')} · {stage}"
    f = _font(11, True)
    tw = draw.textlength(label, font=f)
    bx1 = x + w - 16
    bx0 = bx1 - tw - 14
    draw.rounded_rectangle([bx0, y + 70, bx1, y + 90], radius=10,
                           fill=STAGE_BG.get(stage, "#f3f4f6"))
    draw.text((bx0 + 7, y + 73), label, font=f, fill=stage_color)

    # 温度条
    _temp_bar(draw, x + 16, y + 50, w - 32, 8, temp)

    # PE / PB（背离时加提示）
    pe_pb_parts = [
        (f"PE {it.get('pe', 0):.2f} ", MUTED),
        (f"({it.get('pe_pct', 0):.1f}%)   ", MUTED),
        (f"PB {it.get('pb', 0):.2f} ", MUTED),
        (f"({it.get('pb_pct', 0):.1f}%)", MUTED),
    ]
    if it.get("pct_diverge"):
        pe_pb_parts.append((f"  分位差{it.get('pct_spread', 0):.0f}pp", "#9a3412"))
    _segments(draw, x + 16, y + 72, pe_pb_parts, 11)

    # 均线偏离
    parts = []
    for period in MA_PERIODS:
        text, color = _dev(it.get(f"dev{period}"))
        parts.append((f"{period}日 {text}", color))
        parts.append(("   ", MUTED))
    _segments(draw, x + 16, y + 94, parts, 11)


def generate_onecard() -> Path:
    payload = json.loads((OUT_DIR / "latest.json").read_text(encoding="utf-8"))
    items = sorted(payload["items"], key=lambda x: x.get("temp") or 0)
    as_of = payload.get("as_of", "")
    generated = payload.get("generated_at", "")

    width = 1440
    margin = 40
    gap = 14
    card_w = (width - margin * 2 - gap) // 2
    card_h = 122
    rows = math.ceil(len(items) / 2)
    header_h = 236
    footer_h = 74
    height = header_h + rows * (card_h + 12) + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    _text(draw, (margin, 34), "A股宽基指数估值温度", 44, True, INK)
    _text(draw, (margin, 96),
          f"PE / PB 十年分位合成温度 · 15 / 30 / 60 / 120 日均线偏离 · 阶段按 MA{DEFAULT_MA}",
          18, False, MUTED)
    _text(draw, (width - margin, 38), as_of, 26, True, INK, anchor="ra")
    _text(draw, (width - margin, 74), f"生成于 {generated}", 12, False, MUTED, anchor="ra")

    temps = [it.get("temp") for it in items if it.get("temp") is not None]
    med = sorted(temps)[len(temps) // 2] if temps else 0
    market = next((it for it in items if it["name"] == "万得全A"), None)
    market_temp = market.get("temp") if market else med
    low_count = sum(1 for t in temps if t < 30)
    high_count = sum(1 for t in temps if t >= 70)

    kpis = [
        ("全市场温度", f"{market_temp:.1f}℃", ZONE.get(market.get("zone") if market else "正常", MUTED)),
        ("中位温度", f"{med:.1f}℃", INK),
        ("低估数量", str(low_count), COLOR_TEMP_LOW),
        ("高估数量", str(high_count), COLOR_TEMP_HIGH),
    ]
    kx = margin
    kw = (width - margin * 2 - 3 * gap) // 4
    for label, value, color in kpis:
        draw.rounded_rectangle([kx, 142, kx + kw, 216], radius=12, fill=CARD, outline=BORDER)
        _text(draw, (kx + 14, 152), label, 12, False, MUTED)
        _text(draw, (kx + 14, 174), value, 27, True, color)
        kx += kw + gap

    start_y = header_h
    for idx, it in enumerate(items):
        col = idx % 2
        row = idx // 2
        x = margin + col * (card_w + gap)
        y = start_y + row * (card_h + 12)
        _card(draw, it, x, y, card_w, card_h)

    _text(draw, (margin, height - 52),
          "数据来源：韭圈儿 funddb 公开接口 · 温度 =（PE分位 + PB分位）/2 · 历史不足10年标注“上市以来” · 偏离红涨绿跌",
          11, False, MUTED)
    _text(draw, (margin, height - 32),
          "估值温度只表示相对自身历史的位置，不代表未来涨跌；阶段为规则分箱；仅供研究记录，不构成投资建议。",
          11, False, MUTED)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"onecard_{datetime.now():%Y%m%d_%H%M%S}.png"
    img.save(path, "PNG")
    return path
