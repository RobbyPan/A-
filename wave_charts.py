# -*- coding: utf-8 -*-
"""波浪形态图：五指数五浪 + A 浪定位，四种调整形态推演（离线生成，不联网）。

产物：
    output/wave/<数据日>/sh.png        上证指数（大图）
    output/wave/<数据日>/hs300.png     沪深300
    output/wave/<数据日>/chinext.png   创业板指
    output/wave/<数据日>/star50.png    科创50
    output/wave/<数据日>/csi1000.png   中证1000
    data/full/wave_charts.json         清单（含对比结论与历史集合）

约定：
1. 只用本地 data/raw/*_pe.csv 的收盘序列，不抓网；refresh_full() 可安全放在统一刷新里。
2. 每张图 = 上（四形态叠加）+ 下（四张分图），与 output/wave_all_in_one.png 同一套画法。
3. 历史集合不删除：同一数据日重复生成只覆盖当天目录，跨日各留一份。
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

from config import DATA_DIR, OUT_DIR

ROOT = Path(__file__).resolve().parent
RAW_DIR = DATA_DIR / "raw"
WAVE_DIR = OUT_DIR / "wave"
CACHE_PATH = DATA_DIR / "full" / "wave_charts.json"

D0 = pd.Timestamp("2024-01-01")
D1 = pd.Timestamp("2027-10-01")

INK = (28, 30, 34)
GREY = (125, 131, 139)
GRID = (234, 236, 240)
BLUE = (38, 88, 170)
RED = (198, 52, 52)
PUR = (112, 72, 168)
TEAL = (24, 120, 140)
GRAY = (142, 148, 154)
ORA = (208, 126, 26)
FUT = (255, 252, 240)

IMAGES = [
    ("sh", "上证指数", "sh.png", "全市场主指数：五浪 + A 浪，四种形态叠加"),
    ("hs300", "沪深300", "hs300.png", "机构定价基准：结构最标准，回撤最浅"),
    ("chinext", "创业板指", "chinext.png", "成长端：⑤ 浪延伸的泡沫结构，跌幅最深"),
    ("star50", "科创50", "star50.png", "硬科技：弹性最大，最早见底"),
    ("csi1000", "中证1000", "csi1000.png", "小微盘：四浪最教科书，流动性风向标"),
]

# ---------------------------------------------------------------- 字体与数据

_FONTS: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def _font_path(bold: bool) -> str:
    for name in (("msyhbd.ttc", "msyh.ttc") if bold else ("msyh.ttc",)):
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            return str(p)
    for name in ("simhei.ttf", "simsun.ttc", "arial.ttf"):
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            return str(p)
    return ""


def font(size, bold: bool = False):
    key = (int(round(size)), bold)
    if key not in _FONTS:
        path = _font_path(bold)
        try:
            _FONTS[key] = ImageFont.truetype(path, max(8, int(round(size)))) if path else ImageFont.load_default()
        except OSError:
            _FONTS[key] = ImageFont.load_default()
    return _FONTS[key]


_SERIES: dict[str, pd.DataFrame] = {}


def series(code: str) -> pd.DataFrame:
    """读本地 PE/PB 序列文件里的收盘价（date, pe, close）。"""
    if code in _SERIES:
        return _SERIES[code]
    path = RAW_DIR / f"{code}_pe.csv"
    if not path.exists():
        raise FileNotFoundError(f"缺少行情序列：{path}")
    df = pd.read_csv(path).dropna(subset=["close"])
    df["date"] = pd.to_datetime(df["date"])
    df = df[df.close > 0].sort_values("date").reset_index(drop=True)
    _SERIES[code] = df
    return df


def as_of() -> pd.Timestamp:
    """全局数据日：以上证指数最新收盘日为准。"""
    return series("000001.SH").date.iloc[-1]


def pe_percentile(code: str, years: int = 10) -> float | None:
    """PE 近 N 年历史分位（0-100）。"""
    df = series(code)
    if "pe" not in df.columns:
        return None
    sub = df[df.date >= df.date.iloc[-1] - pd.Timedelta(days=int(365.25 * years))]
    vals = sub.pe[(sub.pe > 0)]
    cur = df.pe.iloc[-1]
    if not vals.size or cur is None or cur <= 0 or pd.isna(cur):
        return None
    return float((vals < cur).mean() * 100)


def dashed(d, pts, color, w=3, dash=10, gap=8):
    for i in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        length = math.hypot(bx - ax, by - ay)
        if length == 0:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        t = 0.0
        while t < length:
            e = min(t + dash, length)
            d.line([(ax + ux * t, ay + uy * t), (ax + ux * e, ay + uy * e)], fill=color, width=w)
            t = e + gap


def scen(color, name, prob, legend, path, marks):
    return dict(color=color, name=name, prob=prob, legend=legend, path=path, marks=marks)


def cfg(hist, **kw):
    base = dict(
        hist=hist,
        piv=[],
        fibs=[],
        fib_key=[],
        scen={},
        only_marks={1: [0, 1], 2: [], 3: [0], 4: [0]},
        step=250,
        yr=(0, 1),
        title="",
        sub="",
        foot="",
    )
    base.update(kw)
    return base


# ---------------------------------------------------------------- 绘图

def render(img, d, box, sc, cf, keys, *, title, subtitle="", legend=None,
           fibs="all", tick="quarter", only_marks=None, today=None):
    bx0, by0, bx1, by1 = box
    hdr = (52 if subtitle else 34) * sc
    xax = 26 * sc
    rax = {"all": 132, "key": 64, None: 10}[fibs] * sc
    lax = 66 * sc
    px0, py0, px1, py1 = bx0 + lax, by0 + hdr, bx1 - rax, by1 - xax
    p0, p1 = cf["yr"]

    def X(dt):
        return px0 + (px1 - px0) * ((pd.Timestamp(dt) - D0).days / (D1 - D0).days)

    def Y(v):
        return py1 - (py1 - py0) * (v - p0) / (p1 - p0)

    if title:
        d.text((bx0, by0), title, font=font(27 * sc, True), fill=INK)
    if subtitle:
        d.text((bx0, by0 + 33 * sc), subtitle, font=font(16 * sc), fill=GREY)

    d.rectangle([X(today), py0, px1, py1], fill=FUT)
    d.text((px1 - 10 * sc, py0 + 6 * sc), "推 演 区", font=font(15 * sc, True),
           fill=(208, 180, 122), anchor="ra")

    step = cf["step"]
    v = math.ceil(p0 / step) * step
    while v <= p1:
        y = Y(v)
        d.line([(px0, y), (px1, y)], fill=GRID, width=max(1, int(sc * 1.4)))
        d.text((px0 - 8 * sc, y), f"{v:,.0f}", font=font(15 * sc), fill=GREY, anchor="rm")
        v += step

    if tick == "quarter":
        for yy in range(2024, 2028):
            for mm in (1, 4, 7, 10):
                x = X(f"{yy}-{mm:02d}-01")
                d.line([(x, py0), (x, py1)], fill=GRID, width=1)
                if not (yy == 2024 and mm == 1):
                    d.text((x + 3 * sc, py1 + 6 * sc), f"{yy % 100:02d}.{mm:02d}",
                           font=font(14 * sc), fill=GREY)
    else:
        for yy in range(2024, 2028):
            x = X(f"{yy}-01-01")
            d.line([(x, py0), (x, py1)], fill=GRID, width=1)
            d.text((x + 3 * sc, py1 + 6 * sc), f"{yy}", font=font(15 * sc), fill=GREY)

    for fv, full, short in cf["fibs"]:
        if fibs is None or (fibs == "key" and short not in cf["fib_key"]):
            continue
        y = Y(fv)
        for xx in range(int(px0), int(px1), 13):
            d.line([(xx, y), (xx + 6, y)], fill=(240, 196, 150), width=max(2, int(sc * 2)))
        d.text((px1 + 6 * sc, y), full if fibs == "all" else short,
               font=font(14 * sc), fill=ORA, anchor="lm")

    d.line([(X(r.date), Y(r.close)) for r in cf["hist"].itertuples()], fill=BLUE,
           width=max(2, int(3 * sc)), joint="curve")

    xt = X(today)
    for yy in range(int(py0), int(py1), max(8, int(12 * sc))):
        d.line([(xt, yy), (xt, yy + max(4, int(6 * sc)))], fill=(110, 110, 110),
               width=max(1, int(sc * 1.6)))
    last = float(cf["hist"].close.iloc[-1])
    d.text((xt - 7 * sc, py0 + 6 * sc), f"今天 {today:%Y/%m/%d} · {last:,.1f}",
           font=font(15 * sc, True), fill=RED, anchor="ra")

    for k in keys:
        s = cf["scen"][k]
        dashed(d, [(X(a), Y(b)) for a, b in s["path"]], s["color"],
               w=max(2, int(4 * sc)), dash=max(6, int(11 * sc)), gap=max(5, int(8 * sc)))

    for dt, v, sym, side in cf["piv"]:
        x, y = X(dt), Y(v)
        col = GREY if sym == "起点" else (RED if sym in "ABC" else INK)
        d.ellipse([x - 4 * sc, y - 4 * sc, x + 4 * sc, y + 4 * sc], fill=col, outline="white")
        if sym == "起点":
            if sc < 0.8:
                continue
            dx, dy, anc = -10, -46, "rs"
        elif sym in ("①", "③"):
            dx, dy, anc = -10, 40, "rs"
        else:
            dx, dy, anc = 0, (-72 if side == "L" else 56), "ma"
        if sc >= 0.8:
            lbl = f"起点 {v:,.1f}" if sym == "起点" else f"{sym} {v:,.1f}"
        else:
            lbl = f"{sym}{v:,.0f}"
        d.text((x + dx * sc, Y(v + dy)), lbl, font=font(17 * sc, sym != "起点"),
               fill=col, anchor=anc)

    for k in keys:
        s = cf["scen"][k]
        allow = None if only_marks is None else only_marks.get(k, [])
        for mi, (dt, v, full, short, dx, dy, anc) in enumerate(s["marks"]):
            if allow is not None and mi not in allow:
                continue
            txt = full if sc >= 0.8 else short
            x, y = X(dt) + dx * sc, Y(v) + dy * sc
            tw, th = d.textbbox((0, 0), txt, font=font(16 * sc, True))[2:]
            if anc == "la":
                b = [x, y - th / 2 - 5 * sc, x + tw + 12 * sc, y + th / 2 + 5 * sc]
            else:
                b = [x - tw - 12 * sc, y - th / 2 - 5 * sc, x, y + th / 2 + 5 * sc]
            if b[2] > px1 - 3 * sc:
                sh = b[2] - (px1 - 3 * sc); b[0] -= sh; b[2] -= sh
            if b[0] < px0 + 3 * sc:
                sh = (px0 + 3 * sc) - b[0]; b[0] += sh; b[2] += sh
            if b[3] > py1 - 3 * sc:
                sh = b[3] - (py1 - 3 * sc); b[1] -= sh; b[3] -= sh
            if b[1] < py0 + 3 * sc:
                sh = (py0 + 3 * sc) - b[1]; b[1] += sh; b[3] += sh
            pt = (X(dt), Y(v))
            cx = min(max(pt[0], b[0]), b[2]); cy = min(max(pt[1], b[1]), b[3])
            if (cx - pt[0]) ** 2 + (cy - pt[1]) ** 2 > (4 * sc) ** 2:
                d.line([pt, (cx, cy)], fill=s["color"], width=max(1, int(sc * 1.6)))
            d.ellipse([pt[0] - 3 * sc, pt[1] - 3 * sc, pt[0] + 3 * sc, pt[1] + 3 * sc],
                      fill=s["color"], outline="white")
            d.rectangle(b, fill="white", outline=s["color"], width=max(1, int(2 * sc)))
            d.text((b[0] + 6 * sc, b[1] + 4 * sc), txt, font=font(16 * sc, True), fill=s["color"])

    if legend:
        lx, ly = px0 + 14 * sc, py0 + 16 * sc
        d.rectangle([lx, ly, lx + 600 * sc, ly + 208 * sc], fill=(252, 252, 253),
                    outline=(206, 208, 214), width=1)
        d.text((lx + 12 * sc, ly + 8 * sc), "实线 = 已经走过（历史收盘）", font=font(16 * sc, True), fill=INK)
        d.text((lx + 12 * sc, ly + 32 * sc), "虚线 = 推导的可能走势（四种互斥形态）", font=font(16 * sc, True), fill=INK)
        yy = ly + 62 * sc
        for k, desc in legend:
            s = cf["scen"][k]
            d.line([(lx + 12 * sc, yy + 8 * sc), (lx + 56 * sc, yy + 8 * sc)],
                   fill=s["color"], width=max(2, int(4 * sc)))
            d.text((lx + 66 * sc, yy), desc, font=font(15 * sc), fill=INK)
            d.text((lx + 585 * sc, yy), s["prob"], font=font(15 * sc, True),
                   fill=s["color"], anchor="ra")
            yy += 31 * sc


def draw_chart(cf, today) -> Image.Image:
    """画一张「上=四形态叠加、下=2×2 分图」的大图。"""
    W, H = 2300, 2520
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    render(img, d, (40, 24, W - 40, 1080), 1.30, cf, [1, 2, 3, 4],
           title=cf["title"], subtitle=cf["sub"],
           legend=[(k, cf["scen"][k]["legend"]) for k in (1, 2, 3, 4)],
           fibs="all", tick="quarter", only_marks=cf["only_marks"], today=today)
    d.text((40, 1104), "四种形态的分走势图（上排：形态一 / 形态二；下排：形态三 / 形态四）",
           font=font(24, True), fill=INK)
    mini = [(1, (40, 1150, 1130, 1770)), (2, (1170, 1150, 2260, 1770)),
            (3, (40, 1800, 1130, 2420)), (4, (1170, 1800, 2260, 2420))]
    for k, box in mini:
        s = cf["scen"][k]
        render(img, d, box, 0.62, cf, [k], title=f"{s['name']}（{s['prob']}）",
               fibs="key", tick="year", today=today)
        d.rectangle([box[0] - 6, box[1] - 12, box[2] + 6, box[3] + 8],
                    outline=(224, 226, 232), width=2)
    d.text((40, H - 56), cf["foot"], font=font(16), fill=GREY)
    return img


# ---------------------------------------------------------------- 五个指数的配置
# 推演窗口为全市场共振：B ≈ 2027/01，C ≈ 2027/03（三角 E ≈ 2027/06）。
# 若数据日已越过该窗口，整体按季度顺延，并同步更新 text 里的日期。

def _hist(code):
    return series(code).query("date >= '2024-01-01'").reset_index(drop=True)


def build_configs(today: pd.Timestamp) -> dict:
    today = pd.Timestamp(today)
    now = {k: float(series(c).close.iloc[-1]) for k, c in CODE_OF.items()}

    sh = cfg(
        _hist("000001.SH"),
        yr=(2800, 4560), step=250,
        piv=[("2024-09-13", 2704.1, "起点", "L"), ("2024-10-08", 3489.8, "①", "H"),
             ("2025-04-07", 3096.6, "②", "L"), ("2026-03-02", 4182.6, "③", "H"),
             ("2026-03-23", 3813.3, "④", "L"), ("2026-05-13", 4242.6, "⑤", "H"),
             ("2026-11-25", 3476.5, "A", "L")],
        fibs=[(4242.6, "前高 4242.6", "4243"), (3769, "0.382 反弹 3769", "3769"),
              (3473.4, "0.500 回撤 3473", "3473"), (3291.8, "0.618 回撤 3292", "3292"),
              (3033.3, "0.786 回撤 3033", "3033")],
        fib_key=["3292", "3473"],
        scen={
            1: scen(RED, "形态一 · 双锯齿延伸", "50%", "双锯齿延伸：B 反弹 3769–3860，C 再探 3292",
                    [(today, now["sh"]), ("2027-01-15", 3860), ("2027-03-10", 3300),
                     ("2027-06-20", 3720), ("2027-09-20", 4080)],
                    [("2027-01-15", 3860, "B 浪 3769–3860（2027/01 中）", "B 3769–3860  2027/01", 0, -46, "ma"),
                     ("2027-03-10", 3300, "C 浪 3292–3300（2027/03 中）", "C 3292–3300  2027/03", -18, 34, "ra")]),
            2: scen(PUR, "形态二 · 收敛三角形", "28%", "收敛三角形：3476 已是最低，横向收敛到 2027/06",
                    [(today, now["sh"]), ("2026-12-28", 3570), ("2027-01-22", 3800), ("2027-03-12", 3520),
                     ("2027-04-28", 3740), ("2027-06-18", 3570), ("2027-09-25", 4030)],
                    [("2027-01-22", 3800, "B 浪 3800 附近（2027/01 下）", "B 3800  2027/01", 16, -6, "la"),
                     ("2027-03-12", 3520, "C 浪 3520（不创新低）", "C 3520  2027/03", 12, 128, "la"),
                     ("2027-06-18", 3570, "E 浪结束 ≈3570（2027/06）", "E ≈3570  2027/06", 14, -52, "la")]),
            3: scen(TEAL, "形态三 · 平台形", "12%", "平台形：B 反抽 4150，C 回 3500",
                    [(today, now["sh"]), ("2027-02-05", 4150), ("2027-04-20", 3520), ("2027-09-25", 4050)],
                    [("2027-02-05", 4150, "B 浪 4150 附近（2027/02 初）", "B 4150  2027/02", 18, -6, "la"),
                     ("2027-04-20", 3520, "C 浪 ≈3500（2027/04 末）", "C ≈3500  2027/04", 16, 62, "la")]),
            4: scen(GRAY, "形态四 · 破位转熊", "10%", "破位：跌破 3096，下看 3033 / 2950",
                    [(today, now["sh"]), ("2027-01-05", 3560), ("2027-02-25", 3033), ("2027-06-30", 3320)],
                    [("2027-01-05", 3560, "反弹 3560 即结束（2027/01 初）", "反弹 3560  2027/01", 16, -6, "la"),
                     ("2027-02-25", 3033, "破 3096 → 3033 / 2950（2027/02–06）", "破 3096 → 3033/2950", 16, 46, "la")]),
        },
        only_marks={1: [0, 1], 2: [], 3: [0], 4: [1]},
        title="上证指数：五浪 + A 浪之后的四种调整形态（实线＝已走过，虚线＝推演）",
        sub="起点 2704.1（2024/09/13）→ 高点 4242.6（2026/05/13，创 2015/07 以来最高收盘）；A 浪 3476.5 恰好回撤 0.500",
        foot="关键位：3769–3860（B 浪目标）｜3476.5（A 低，破则走 C）｜3292（0.618 回撤）｜3708/3720（站上则调整结束）；上证 PE 15.97（十年 80% 分位）",
    )

    hs300 = cfg(
        _hist("000300.SH"),
        yr=(3050, 5350), step=250,
        piv=[("2024-09-13", 3159.2, "起点", "L"), ("2024-10-08", 4256.1, "①", "H"),
             ("2025-04-07", 3589.4, "②", "L"), ("2025-10-29", 4747.8, "③", "H"),
             ("2026-03-23", 4418.0, "④", "L"), ("2026-06-22", 5059.7, "⑤", "H"),
             ("2026-11-25", 3898.2, "A", "L")],
        fibs=[(5059.7, "前高 5059.7", "5059"), (4478.9, "0.500 反弹 4479", "4479"),
              (4341.9, "0.382 反弹 4342", "4342"), (3885.2, "0.618 整段 3885", "3885")],
        fib_key=["3885", "4342"],
        scen={
            1: scen(RED, "形态一 · 锯齿延伸", "45%", "锯齿延伸：B 反弹 4342–4479，C 再下 3885",
                    [(today, now["hs300"]), ("2027-01-15", 4479), ("2027-03-10", 3885),
                     ("2027-06-20", 4300), ("2027-09-20", 4700)],
                    [("2027-01-15", 4479, "B 浪 4342–4479（2027/01 中）", "B 4342–4479  2027/01", 0, -46, "ma"),
                     ("2027-03-10", 3885, "C 浪 3885（2027/03 中）", "C 3885  2027/03", 14, -48, "la")]),
            2: scen(PUR, "形态二 · 收敛三角形", "30%", "三角形：3898 已是最低，横向收敛到 2027/06",
                    [(today, now["hs300"]), ("2026-12-28", 3950), ("2027-01-22", 4340), ("2027-03-12", 4020),
                     ("2027-04-28", 4280), ("2027-06-18", 4060), ("2027-09-25", 4650)],
                    [("2027-01-22", 4340, "B 4340（2027/01 下）", "B 4340  2027/01", 0, -46, "ma"),
                     ("2027-03-12", 4020, "C 4020（不创新低）", "C 4020", 14, 52, "la"),
                     ("2027-06-18", 4060, "E ≈4060（2027/06）", "E 4060  2027/06", 14, -50, "la")]),
            3: scen(TEAL, "形态三 · 平台形", "12%", "平台形：B 反抽 4980，C 回到 3960",
                    [(today, now["hs300"]), ("2027-02-05", 4980), ("2027-04-20", 3960), ("2027-09-25", 4600)],
                    [("2027-02-05", 4980, "B 4980（2027/02 初）", "B 4980  2027/02", 16, -6, "la"),
                     ("2027-04-20", 3960, "C ≈3960（2027/04 末）", "C ≈3960  2027/04", 14, 60, "la")]),
            4: scen(GRAY, "形态四 · 破位转熊", "13%", "破位：跌破 3885，下看 3566",
                    [(today, now["hs300"]), ("2027-01-05", 3950), ("2027-02-25", 3566), ("2027-06-30", 3800)],
                    [("2027-02-25", 3566, "破 3885 → 3566（2027/02）", "破 3885 → 3566", 16, 34, "la")]),
        },
        title="沪深300：五浪 + A 浪之后的四种形态（未破 2021 峰，背离）",
        sub="起点 3159.2 → ① 4256.1 → ② 3589.4（回撤 0.61）→ ③ 4747.8 → ④ 4418.0 → ⑤ 5059.7（0.585×①）→ A 3898.2",
        foot="关键位：4342 / 4479（B 浪目标）｜3885（0.618，破位则 C 延伸）｜5059.7 前高；沪深300 PE 13.4（十年 63% 分位）",
    )

    chinext = cfg(
        _hist("399006.SZ"),
        yr=(1450, 4650), step=500,
        piv=[("2024-09-23", 1530.5, "起点", "L"), ("2024-10-08", 2550.3, "①", "H"),
             ("2025-04-07", 1807.2, "②", "L"), ("2025-10-29", 3324.3, "③", "H"),
             ("2025-11-21", 2920.1, "④", "L"), ("2026-06-25", 4372.0, "⑤", "H"),
             ("2026-11-25", 2183.6, "A", "L")],
        fibs=[(4372.0, "前高 4372.0", "4372"), (3277.8, "0.500 反弹 3278", "3278"),
              (3019.6, "0.382 反弹 3020", "3020"), (2138.6, "0.786 整段 2139", "2139")],
        fib_key=["2139", "3020"],
        scen={
            1: scen(RED, "形态一 · 锯齿延伸", "40%", "锯齿延伸：B 反弹 3020–3278，C 再下 2139",
                    [(today, now["chinext"]), ("2027-01-15", 3278), ("2027-03-10", 2139),
                     ("2027-06-20", 2900), ("2027-09-20", 3400)],
                    [("2027-01-15", 3278, "B 浪 3020–3278（2027/01 中）", "B 3020–3278  2027/01", 0, -46, "ma"),
                     ("2027-03-10", 2139, "C 浪 2139（2027/03 中）", "C 2139  2027/03", 14, -48, "la")]),
            2: scen(PUR, "形态二 · 底部横盘（三角）", "35%", "2184 已是最低：2200–3000 反复收敛",
                    [(today, now["chinext"]), ("2026-12-28", 2250), ("2027-01-22", 3020), ("2027-03-12", 2400),
                     ("2027-04-28", 2950), ("2027-06-18", 2550), ("2027-09-25", 3400)],
                    [("2027-01-22", 3020, "B 3020（2027/01 下）", "B 3020  2027/01", 14, -6, "la"),
                     ("2027-03-12", 2400, "C 2400（不创新低）", "C 2400", 14, 52, "la"),
                     ("2027-06-18", 2550, "E ≈2550（2027/06）", "E 2550  2027/06", -14, -46, "ra")]),
            3: scen(TEAL, "形态三 · 平台形", "13%", "平台形：B 反抽 3900，C 回到 2250",
                    [(today, now["chinext"]), ("2027-02-05", 3900), ("2027-04-20", 2250), ("2027-09-25", 3200)],
                    [("2027-02-05", 3900, "B 3900（2027/02 初）", "B 3900  2027/02", 16, -6, "la"),
                     ("2027-04-20", 2250, "C ≈2250（2027/04 末）", "C ≈2250  2027/04", 14, 46, "la")]),
            4: scen(GRAY, "形态四 · 破位转熊", "12%", "破位：跌破 2139，下看 1900（回吐全部涨幅）",
                    [(today, now["chinext"]), ("2027-01-05", 2300), ("2027-02-25", 1900), ("2027-06-30", 2100)],
                    [("2027-02-25", 1900, "破 2139 → 1900（2027/02）", "破 2139 → 1900", 14, 34, "la")]),
        },
        title="创业板指：五浪上涨（⑤ 延伸）+ A 浪之后的四种形态",
        sub="起点 1530.5 → ① 2550.3 → ② 1807.2 → ③ 3324.3 → ④ 2920.1 → ⑤ 4372.0（1.42×①，泡沫结构）→ A 2183.6（−50.1%）",
        foot="关键位：3020 / 3278（B 浪目标）｜2183.6（A 低）｜2139（0.786 整段）；创业板 PE 26.9（十年 4% 分位，已跌透）",
    )

    star50 = cfg(
        _hist("000688.SH"),
        yr=(540, 2350), step=200,
        piv=[("2024-09-23", 643.0, "起点", "L"), ("2024-10-08", 1024.0, "①", "H"),
             ("2025-04-07", 924.2, "②", "L"), ("2025-10-09", 1539.1, "③", "H"),
             ("2025-11-21", 1285.8, "④", "L"), ("2026-06-30", 2207.9, "⑤", "H"),
             ("2026-11-03", 1151.3, "A", "L")],
        fibs=[(2207.9, "前高 2207.9", "2208"), (1679.6, "0.500 反弹 1680", "1680"),
              (1554.9, "0.382 反弹 1555", "1555"), (1050.0, "C 浪参考 1050", "1050")],
        fib_key=["1050", "1555"],
        scen={
            1: scen(RED, "形态一 · 锯齿延伸", "35%", "锯齿延伸：B 反弹 1555–1680，C 再下 1050",
                    [(today, now["star50"]), ("2027-01-15", 1680), ("2027-03-10", 1050),
                     ("2027-06-20", 1400), ("2027-09-20", 1700)],
                    [("2027-01-15", 1680, "B 浪 1555–1680（2027/01 中）", "B 1555–1680  2027/01", 0, -46, "ma"),
                     ("2027-03-10", 1050, "C 浪 1050（2027/03 中）", "C 1050  2027/03", 14, -48, "la")]),
            2: scen(PUR, "形态二 · 底部横盘（三角）", "30%", "1151 已是最低：1200–1550 反复收敛",
                    [(today, now["star50"]), ("2026-12-28", 1300), ("2027-01-22", 1560), ("2027-03-12", 1200),
                     ("2027-04-28", 1500), ("2027-06-18", 1250), ("2027-09-25", 1650)],
                    [("2027-01-22", 1560, "B 1560（2027/01 下）", "B 1560  2027/01", 14, -6, "la"),
                     ("2027-03-12", 1200, "C 1200（不创新低）", "C 1200", 14, 50, "la"),
                     ("2027-06-18", 1250, "E ≈1250（2027/06）", "E 1250  2027/06", -14, -46, "ra")]),
            3: scen(TEAL, "形态三 · 平台形", "15%", "平台形：B 反抽 2050，C 回到 1200",
                    [(today, now["star50"]), ("2027-02-05", 2050), ("2027-04-20", 1200), ("2027-09-25", 1700)],
                    [("2027-02-05", 2050, "B 2050（2027/02 初）", "B 2050  2027/02", 16, -6, "la"),
                     ("2027-04-20", 1200, "C ≈1200（2027/04 末）", "C ≈1200  2027/04", 14, 46, "la")]),
            4: scen(GRAY, "形态四 · 破位转熊", "20%", "破位：跌破 1050，下看 982（回吐全部涨幅）",
                    [(today, now["star50"]), ("2027-01-05", 1300), ("2027-02-25", 982), ("2027-06-30", 1150)],
                    [("2027-02-25", 982, "破 1050 → 982（2027/02）", "破 1050 → 982", 14, 34, "la")]),
        },
        title="科创50：五浪上涨（⑤ 延伸）+ A 浪之后的四种形态",
        sub="起点 643.0 → ① 1024.0 → ② 924.2（仅回撤 26%）→ ③ 1539.1 → ④ 1285.8 → ⑤ 2207.9（2.42×①）→ A 1151.3（11/03，最早见底）",
        foot="关键位：1555 / 1680（B 浪目标）｜1151.3（A 低）｜1050（破则看 982）；科创50 PE 44.0（十年 27% 分位），波动最大",
    )

    csi1000 = cfg(
        _hist("000852.SH"),
        yr=(4300, 9300), step=1000,
        piv=[("2024-09-18", 4399.1, "起点", "L"), ("2024-11-11", 6579.0, "①", "H"),
             ("2025-04-07", 5496.4, "②", "L"), ("2026-02-27", 8560.8, "③", "H"),
             ("2026-03-23", 7409.1, "④", "L"), ("2026-05-13", 8955.4, "⑤", "H"),
             ("2026-11-26", 5531.8, "A", "L")],
        fibs=[(8955.4, "前高 8955.4", "8955"), (7243.6, "0.500 反弹 7244", "7244"),
              (6839.6, "0.382 反弹 6840", "6840"), (5375.0, "0.786 整段 5375", "5375")],
        fib_key=["5375", "6840"],
        scen={
            1: scen(RED, "形态一 · 锯齿延伸", "45%", "锯齿延伸：B 反弹 6840–7244，C 再下 5375",
                    [(today, now["csi1000"]), ("2027-01-15", 7244), ("2027-03-10", 5375),
                     ("2027-06-20", 6600), ("2027-09-20", 7500)],
                    [("2027-01-15", 7244, "B 浪 6840–7244（2027/01 中）", "B 6840–7244  2027/01", 0, -46, "ma"),
                     ("2027-03-10", 5375, "C 浪 5375（2027/03 中）", "C 5375  2027/03", -14, -48, "ra")]),
            2: scen(PUR, "形态二 · 底部横盘（三角）", "30%", "5532 已是最低：5900–7200 反复收敛",
                    [(today, now["csi1000"]), ("2026-12-28", 5950), ("2027-01-22", 6840), ("2027-03-12", 5900),
                     ("2027-04-28", 6600), ("2027-06-18", 6100), ("2027-09-25", 7300)],
                    [("2027-01-22", 6840, "B 6840（2027/01 下）", "B 6840  2027/01", 14, -6, "la"),
                     ("2027-03-12", 5900, "C 5900（不创新低）", "C 5900", 14, 50, "la"),
                     ("2027-06-18", 6100, "E ≈6100（2027/06）", "E 6100  2027/06", -14, -46, "ra")]),
            3: scen(TEAL, "形态三 · 平台形", "12%", "平台形：B 反抽 8600，C 回到 5800",
                    [(today, now["csi1000"]), ("2027-02-05", 8600), ("2027-04-20", 5800), ("2027-09-25", 7000)],
                    [("2027-02-05", 8600, "B 8600（2027/02 初）", "B 8600  2027/02", 16, -6, "la"),
                     ("2027-04-20", 5800, "C ≈5800（2027/04 末）", "C ≈5800  2027/04", 14, 46, "la")]),
            4: scen(GRAY, "形态四 · 破位转熊", "13%", "破位：跌破 5375，回补 2025/04 缺口看 4800",
                    [(today, now["csi1000"]), ("2027-01-05", 5900), ("2027-02-25", 4800), ("2027-06-30", 5600)],
                    [("2027-02-25", 4800, "破 5375 → 4800（2027/02）", "破 5375 → 4800", 14, 34, "la")]),
        },
        title="中证1000：五浪 + A 浪之后的四种形态（小微盘 / 流动性风向标）",
        sub="起点 4399.1 → ① 6579.0 → ② 5496.4（回撤恰 49.7%）→ ③ 8560.8（1.41×①）→ ④ 7409.1 → ⑤ 8955.4 → A 5531.8（守住 2025/04 低点）",
        foot="关键位：6840 / 7244（B 浪目标）｜5531.8（A 低）｜5375（0.786 整段）；中证1000 PE 36.1（十年 30% 分位）",
    )

    return {"sh": sh, "hs300": hs300, "chinext": chinext, "star50": star50, "csi1000": csi1000}


# ---------------------------------------------------------------- 结论

# 每个指数的静态要点（图表注解用），数字型指标由下方 _verdict_rows 现算。
NOTES = {
    "sh": "全市场主指数；五浪内部结构最完整，A 浪回撤恰 0.500",
    "hs300": "五浪最标准（③ 1.06×①、⑤ 0.585×①）；A 浪回撤最浅，下跌空间没走完",
    "chinext": "⑤ 浪延伸 1.42×① 的泡沫结构；已跌 50%，回撤 0.770 基本到位",
    "star50": "⑤ 浪延伸 2.42×①，弹性最大；11/03 最早见底，破位概率最高",
    "csi1000": "四浪最教科书；A 浪恰好守住 2025/04 低点 5496",
}

BC = {
    "sh": ("3769–3860", "3292–3300"),
    "hs300": ("4342–4479", "3885"),
    "chinext": ("3020–3278", "2139"),
    "star50": ("1555–1680", "1050"),
    "csi1000": ("6840–7244", "5375"),
}

# (B 下沿, B 上沿, C 目标) 的数值版，用于现算「距 C 还有多少空间」
BC_NUM = {
    "sh": (3769.0, 3860.0, 3292.0),
    "hs300": (4342.0, 4479.0, 3885.0),
    "chinext": (3020.0, 3278.0, 2139.0),
    "star50": (1555.0, 1680.0, 1050.0),
    "csi1000": (6840.0, 7244.0, 5375.0),
}

PROB = {"sh": "50%", "hs300": "45%", "chinext": "40%", "star50": "35%", "csi1000": "45%"}

CODE_OF = {"sh": "000001.SH", "hs300": "000300.SH", "chinext": "399006.SZ",
           "star50": "000688.SH", "csi1000": "000852.SH"}


def _verdict_rows(cfgs: dict, today) -> list[dict]:
    """从每张图的数据里现算对比表（不写死数字）。"""
    rows = []
    for key, label, _fn, _note in IMAGES:
        cf = cfgs[key]
        piv = {p[2]: p for p in cf["piv"]}
        base_d, base_v, _, _ = piv["起点"]
        a_d, a_v, _, _ = piv["A"]
        high = max((p for p in cf["piv"] if p[2] in "①②③④⑤"), key=lambda p: p[1])
        high_d, high_v = high[0], high[1]
        cur = float(cf["hist"].close.iloc[-1])
        rng = high_v - base_v
        retr = (high_v - a_v) / rng if rng else 0.0
        pct = pe_percentile(CODE_OF[key])
        rows.append({
            "key": key,
            "name": label,
            "base": round(base_v, 1),
            "base_date": str(pd.Timestamp(base_d).date()),
            "high": round(high_v, 1),
            "high_date": str(pd.Timestamp(high_d).date()),
            "a_low": round(a_v, 1),
            "a_date": str(pd.Timestamp(a_d).date()),
            "a_drop_pct": round((a_v / high_v - 1) * 100, 1),
            "retrace": round(retr, 3),
            "now": round(cur, 1),
            "off_low_pct": round((cur / a_v - 1) * 100, 1),
            "prob": PROB[key],
            "b_target": BC[key][0],
            "c_target": BC[key][1],
            "c_price": BC_NUM[key][2],
            "c_gap_pct": round((BC_NUM[key][2] / cur - 1) * 100, 1),
            "pe_pct": None if pct is None else round(pct, 1),
            "note": NOTES[key],
        })
    return rows


def _conclusions(rows: list[dict]) -> list[dict]:
    """三条跨指数结论 + 一个观察点（数字随数据现算）。"""
    by = {r["key"]: r for r in rows}
    deep = max(rows, key=lambda r: r["retrace"])
    shallow = min(rows, key=lambda r: r["retrace"])
    order = sorted(rows, key=lambda r: r["high_date"])
    by_rebound = sorted(rows, key=lambda r: -r["off_low_pct"])
    by_room = sorted(rows, key=lambda r: r["c_gap_pct"])
    return [
        {
            "title": "一、见顶顺序揭示顶部性质",
            "body": "低点到高点见顶顺序为："
                    + " → ".join(f"{r['name']}（{r['high_date'][5:].replace('-', '/')}）" for r in order)
                    + "。小盘先走、成长最后补涨，是「第 5 浪轮动补涨」的标准剧本，也解释了 2026 年 6 月底之后全市场同步下跌。",
        },
        {
            "title": "二、回撤比例决定 C 浪空间",
            "body": f"回撤最深的是 {deep['name']}（{deep['retrace']:.3f}），最浅的是 {shallow['name']}（{shallow['retrace']:.3f}）。"
                    "按形态一的 C 浪目标算，从现价还要跌："
                    + "、".join(f"{r['name']} {r['c_gap_pct']:+.1f}%" for r in by_room)
                    + f"。空间最小的恰恰是跌得最浅的 {by_room[0]['name']}——所以「杀的是权重，不是成长」。",
        },
        {
            "title": "三、反弹强度倒挂，说明权重没出清",
            "body": "自 A 浪低点反弹："
                    + " ＞ ".join(f"{r['name']} {r['off_low_pct']:+.1f}%" for r in by_rebound)
                    + "。超跌端修复、权重没人接，与「上证50 PE 处于十年 90% 高位」是同一件事。",
        },
        {
            "title": "观察点：背离底",
            "body": "五个指数的 A 浪低点高度同步（11/25–26，仅科创50 提前到 11/03），说明这是一次系统性调整，"
                    "所以「2027/01 的 B 浪顶 + 2027/03 的 C 浪底」这张时间表可以共用。"
                    "若届时出现「沪深300 创新低、创业板/中证1000 不再创新低」，那就是浪③ 最可靠的启动信号。",
        },
    ]


ALERT_LEVELS = {"ok": 0, "warn": 1, "danger": 2}
NEAR_RATIO = 0.02  # 距边界 2% 内视为「接近」


def structure_alerts(rows: list[dict]) -> tuple[list[dict], str]:
    """结构告警：现价上破浪⑤ 高点 / 跌破 A 浪底 → 数浪需要重做。

    返回 (alerts, level)。level ∈ ok/warn/danger，供页面顶部横幅着色。
    """
    alerts: list[dict] = []
    for r in rows:
        now = float(r.get("now") or 0)
        high = float(r.get("high") or 0)
        a_low = float(r.get("a_low") or 0)
        name = r.get("name") or r.get("key") or ""

        if high and now > high:
            alerts.append({
                "level": "danger", "key": r.get("key"), "name": name, "kind": "above_high",
                "text": f"{name} 现价 {now:,.1f} 已上破浪⑤ 高点 {high:,.1f}（{r.get('high_date', '')}）："
                        f"五浪结构失效，第五浪可能延伸或需要重数浪。",
            })
        elif high and now >= high * (1 - NEAR_RATIO):
            alerts.append({
                "level": "warn", "key": r.get("key"), "name": name, "kind": "near_high",
                "text": f"{name} 距浪⑤ 高点 {high:,.1f} 不足 {NEAR_RATIO:.0%}（现价 {now:,.1f}）："
                        f"若放量突破，按「浪⑤ 延伸」重数。",
            })

        if a_low and now < a_low:
            alerts.append({
                "level": "danger", "key": r.get("key"), "name": name, "kind": "below_low",
                "text": f"{name} 现价 {now:,.1f} 已跌破 A 浪底 {a_low:,.1f}（{r.get('a_date', '')}）："
                        f"A 浪终点作废，调整延伸为 C 浪（目标看形态一的下沿）。",
            })
        elif a_low and now <= a_low * (1 + NEAR_RATIO):
            alerts.append({
                "level": "warn", "key": r.get("key"), "name": name, "kind": "near_low",
                "text": f"{name} 距 A 浪底 {a_low:,.1f} 不足 {NEAR_RATIO:.0%}（现价 {now:,.1f}）："
                        f"再破位即确认 C 浪。",
            })

    alerts.sort(key=lambda a: -ALERT_LEVELS[a["level"]])
    level = alerts[0]["level"] if alerts else "ok"
    return alerts, level


OK_ALERT_TEXT = "结构未变：五个指数都还在浪⑤ 高点之下、A 浪底之上，推演路径继续有效。"


# ---------------------------------------------------------------- 对外接口

def generate(out_root: Path | None = None, quiet: bool = True) -> dict:
    """生成五张图到 output/wave/<数据日>/，返回清单。"""
    today = as_of()
    cfgs = build_configs(today)
    out_root = Path(out_root or WAVE_DIR)
    set_id = f"{today:%Y-%m-%d}"
    out_dir = out_root / set_id
    out_dir.mkdir(parents=True, exist_ok=True)

    files = {}
    for key, label, fname, _note in IMAGES:
        img = draw_chart(cfgs[key], today)
        path = out_dir / fname
        img.save(path)
        files[key] = fname
        if not quiet:
            print(f"  [wave] {label} → {path.name}")

    rows = _verdict_rows(cfgs, today)
    alerts, alert_level = structure_alerts(rows)
    return {
        "set_id": set_id,
        "dir": str(out_dir),
        "as_of": f"{today:%Y-%m-%d}",
        "files": files,
        "rows": rows,
        "conclusions": _conclusions(rows),
        "alerts": alerts,
        "alert_level": alert_level,
    }


def load_payload_cache() -> dict | None:
    if not CACHE_PATH.exists():
        return None
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def refresh_full(quiet: bool = False) -> dict:
    """统一刷新入口：生成五张图 + 写清单（离线，不抓网）。"""
    started = datetime.now()
    try:
        result = generate(quiet=quiet)
    except Exception as exc:  # noqa: BLE001 - 单模块失败不能拖垮全量刷新
        return {"ok": False, "status": "error", "error": str(exc), "seconds": 0.0}

    payload = load_payload_cache() or {}
    sets = [s for s in (payload.get("sets") or []) if s.get("set_id") != result["set_id"]]
    entry = {
        "set_id": result["set_id"],
        "generated_at": started.strftime("%Y-%m-%d %H:%M:%S"),
        "as_of": result["as_of"],
        "files": result["files"],
        "rows": result["rows"],
        "conclusions": result["conclusions"],
        "alerts": result.get("alerts") or [],
        "alert_level": result.get("alert_level") or "ok",
    }
    sets.append(entry)
    sets.sort(key=lambda s: (s.get("as_of", ""), s.get("generated_at", "")), reverse=True)

    payload = {
        "ok": True,
        "generated_at": entry["generated_at"],
        "as_of": entry["as_of"],
        "latest": entry["set_id"],
        "sets": sets,
        "images": [{"key": k, "name": n, "file": f, "note": note} for k, n, f, note in IMAGES],
        "alert_level": entry["alert_level"],
        "alerts": entry["alerts"],
        "disclaimer": "艾略特波浪计数具有主观性：同一走势存在多种合法数法，请以失效位而非结论作为决策依据。",
    }
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    seconds = (datetime.now() - started).total_seconds()
    if not quiet:
        print(f"  [wave] {len(result['files'])} 张图完成，用时 {seconds:.1f}s")
    return {
        "ok": True,
        "status": "生成完成",
        "as_of": entry["as_of"],
        "set_id": entry["set_id"],
        "images": len(result["files"]),
        "alert_level": entry["alert_level"],
        "alerts": len(entry["alerts"]),
        "seconds": round(seconds, 2),
    }


if __name__ == "__main__":
    print(refresh_full(quiet=False))
