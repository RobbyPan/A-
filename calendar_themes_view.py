# -*- coding: utf-8 -*-
"""A股日历题材看板页：按当月窗口排序，给题材 + 有辨识度的代表个股表格。"""

from __future__ import annotations

import html

from calendar_themes import load_payload_cache
from glossary import TIPS_CSS, TIPS_JS, tips_modal_html
from render import get_main_css
from topnav import TOPNAV_JS, topnav_html

MONTHS_ALL = list(range(1, 13))


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt_num(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def fmt_pct(value, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "—"
    if signed:
        sign = "+" if n > 0 else ""
        return f"{sign}{n:.{digits}f}%"
    return f"{n:.{digits}f}%"


PAGE_CSS = """
.ct-head{margin-bottom:14px}
.ct-banner{
  margin:0 0 14px;padding:14px 16px;border-radius:12px;border:1px solid;
  box-shadow:var(--shadow-sm);
}
.ct-banner.alert{background:#fef2f2;border-color:#fca5a5;color:#991b1b}
.ct-banner.watch{background:#fffbeb;border-color:#fcd34d;color:#92400e}
.ct-banner.ok{background:#ecfdf5;border-color:#6ee7b7;color:#065f46}
.ct-banner .ab-title{font-size:16px;font-weight:800;line-height:1.45}
.ct-banner .ab-sub{margin-top:5px;font-size:12.5px;font-weight:650;opacity:.9}

.ct-months{display:flex;flex-wrap:wrap;gap:5px;margin:0 0 14px}
.ct-months-hint{font-size:11.5px;color:#94a3b8;margin:0 0 7px}
.ct-months-hint b{color:#64748b}
.ct-m{
  display:inline-flex;flex-direction:column;align-items:center;justify-content:center;
  min-width:52px;padding:6px 8px;border-radius:9px;border:1px solid #e2e8f0;
  background:#f8fafc;font-size:11px;color:#64748b;line-height:1.3;
  text-decoration:none;transition:all .12s;cursor:pointer;
}
.ct-m:hover{border-color:#93c5fd;background:#f0f7ff;transform:translateY(-1px)}
.ct-m b{font-size:13px;font-weight:800;color:#334155}
.ct-m .n{font-size:10px;font-weight:700}
.ct-m.now{border-color:#2563eb;background:#2563eb;box-shadow:0 0 0 1px #2563eb inset}
.ct-m.now b,.ct-m.now .n{color:#fff}
.ct-m.now:hover{background:#1d4ed8;border-color:#1d4ed8}
.ct-m.hot:not(.now){border-color:#fdba74;background:#fff7ed}
.ct-m.hot:not(.now) .n{color:#c2410c}
.ct-m.cool{opacity:.5}
.ct-m.today::after{
  content:'';width:5px;height:5px;border-radius:50%;background:#16a34a;
  margin-top:2px;
}
.ct-m.now.today::after{background:#86efac}

.ct-chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}
.ct-chip{
  display:inline-flex;align-items:center;gap:4px;padding:4px 9px;border-radius:999px;
  font-size:12px;font-weight:700;background:#f8fafc;border:1px solid #e2e8f0;color:#334155;
}
.ct-chip b{font-variant-numeric:tabular-nums}
.ct-chip.peak{background:#fef2f2;border-color:#fecaca;color:#b91c1c}
.ct-chip.rush{background:#fff7ed;border-color:#fdba74;color:#c2410c}
.ct-chip.win{background:#eff6ff;border-color:#93c5fd;color:#1d4ed8}
.ct-chip.soon{background:#f0fdf4;border-color:#86efac;color:#15803d}

.ct-card{
  border:1px solid var(--line);border-radius:12px;margin-bottom:14px;
  background:rgba(255,255,255,.97);box-shadow:var(--shadow-sm);overflow:hidden;
}
.ct-card.past{opacity:.72}
.ct-card-head{
  display:flex;align-items:flex-start;justify-content:space-between;gap:12px;
  padding:12px 14px;border-bottom:1px solid var(--line-soft);background:#fcfdff;
}
.ct-card.past .ct-card-head{background:#fafafa}
.ct-theme{font-size:15.5px;font-weight:800;color:#111827;line-height:1.35}
.ct-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
.ct-tag{
  display:inline-block;padding:2px 8px;border-radius:6px;font-size:11px;font-weight:800;
  border:1px solid transparent;
}
.ct-tag.peak{background:#fee2e2;border-color:#fecaca;color:#b91c1c}
.ct-tag.rush{background:#ffedd5;border-color:#fdba74;color:#c2410c}
.ct-tag.win{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.ct-tag.soon{background:#dcfce7;border-color:#86efac;color:#15803d}
.ct-tag.past{background:#f1f5f9;border-color:#e2e8f0;color:#94a3b8}
.ct-tag.cat{background:#f5f3ff;border-color:#ddd6fe;color:#6d28d9}
.ct-tag.conf-high{background:#ecfdf5;border-color:#a7f3d0;color:#047857}
.ct-tag.conf-mid{background:#fffbeb;border-color:#fde68a;color:#b45309}
.ct-tag.conf-low{background:#fef2f2;border-color:#fecaca;color:#b91c1c}
.ct-meta{font-size:11.5px;color:#94a3b8;text-align:right;white-space:nowrap;line-height:1.5}
.ct-body{padding:10px 14px 12px}
.ct-trigger{font-size:12.5px;color:#475569;line-height:1.65;margin:0 0 8px}
.ct-note{
  font-size:12px;color:#64748b;line-height:1.7;margin:0 0 10px;
  background:#f8fafc;border-left:3px solid #cbd5e1;padding:8px 10px;border-radius:0 6px 6px 0;
}
.ct-table{width:100%;min-width:760px;border-collapse:collapse}
.ct-table th,.ct-table td{
  padding:6px 8px;font-size:12.5px;border-bottom:1px solid var(--line-soft);
  text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;
}
.ct-table th{font-size:11px;color:var(--muted);font-weight:700;background:#f8fafc}
.ct-table th:nth-child(1),.ct-table td:nth-child(1),
.ct-table th:nth-child(2),.ct-table td:nth-child(2),
.ct-table th:nth-child(3),.ct-table td:nth-child(3),
.ct-table th:nth-child(4),.ct-table td:nth-child(4),
.ct-table th:nth-child(11),.ct-table td:nth-child(11){text-align:left}
.ct-table tbody tr:hover{background:#f8fafc}
.ct-table .why{color:#64748b;font-size:11.5px;white-space:normal;max-width:300px}
.ct-table .muted{color:#cbd5e1}
.code{font-size:11px;color:#94a3b8}
.role{
  display:inline-block;padding:1px 6px;border-radius:5px;font-size:10.5px;font-weight:800;
}
.role.龙头{background:#fee2e2;color:#b91c1c}
.role.中军{background:#dbeafe;color:#1d4ed8}
.role.弹性{background:#fef3c7;color:#92400e}
.role.观察{background:#f1f5f9;color:#64748b}
.up{color:var(--up);font-weight:700}
.down{color:var(--down);font-weight:700}
.ct-foot{margin-top:12px;font-size:12px;color:#94a3b8;line-height:1.7}
.ct-empty{padding:40px;text-align:center;color:#94a3b8}
.ct-bt{
  font-size:11.5px;color:#475569;background:#f8fafc;border:1px solid #e2e8f0;
  border-radius:8px;padding:8px 10px;margin:0 0 10px;
}
.ct-bt .bt-lab{font-weight:800;color:#334155;display:block;margin-bottom:5px;font-size:12px}
.ct-bt .bt-row{display:flex;flex-wrap:wrap;align-items:baseline;gap:7px;padding:2px 0}
.ct-bt .bt-k{font-weight:700;color:#334155;white-space:nowrap;display:inline-flex;align-items:center;gap:5px}
.ct-bt .bt-v{color:#64748b}
.ct-bt .bt-v.muted{color:#b6c2d1}
.ct-bt .bt-sep{color:#cbd5e1}
.ct-tag.grade-a{background:#dcfce7;border-color:#86efac;color:#15803d}
.ct-tag.grade-b{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.ct-tag.grade-c{background:#f1f5f9;border-color:#cbd5e1;color:#475569}
.ct-tag.grade-d{background:#fef2f2;border-color:#fecaca;color:#b91c1c}
.ct-preview-tip{
  font-size:12px;color:#92400e;background:#fffbeb;border:1px solid #fcd34d;
  border-radius:9px;padding:9px 12px;margin:0 0 12px;
}
@media (max-width:760px){
  .ct-card-head{flex-direction:column}
  .ct-meta{text-align:left}
}
"""

_STATE_CLASS = {
    "高潮月": "peak",
    "冲刺期": "rush",
    "窗口内": "win",
    "即将进入": "soon",
    "未到窗口": "past",
    "已过窗口": "past",
}


def _role_html(role: str) -> str:
    if not role:
        return "—"
    return f'<span class="role {esc(role)}">{esc(role)}</span>'


def _conf_class(conf: str) -> str:
    return {"高": "conf-high", "中": "conf-mid", "低": "conf-low"}.get(conf, "conf-mid")


def _month_strip(themes: list[dict], cur: int, viewing: int) -> str:
    """12 个月横条：可点击切换；标出当前真实月与正在预览的月。"""
    counts: dict[int, int] = {m: 0 for m in MONTHS_ALL}
    peaks: dict[int, int] = {m: 0 for m in MONTHS_ALL}
    for t in themes:
        w = (t.get("window") or {}).get("state")
        for m in t.get("months") or []:
            counts[m] = counts.get(m, 0) + 1
            if t.get("peak") == m:
                peaks[m] = peaks.get(m, 0) + 1
    # 用「全量题材」统计，保证切月后每格数字稳定
    cells = []
    for m in MONTHS_ALL:
        n = counts.get(m, 0)
        cls = "ct-m"
        if m == viewing:
            cls += " now"
        if n >= 5:
            cls += " hot"
        elif n == 0:
            cls += " cool"
        # 当前真实月份的额外标记（即使不在预览）
        real = ""
        cells.append(
            f'<a class="{cls}" href="/calendar?month={m}" data-month="{m}" title="{m} 月：{n} 个题材在窗口，{peaks.get(m,0)} 个高潮">'
            f'<b>{m}</b><span class="n">{n} 题材</span>{real}</a>'
        )
    return '<div class="ct-months">' + "".join(cells) + "</div>"


def _chg_cell(v) -> str:
    if v is None:
        return '<td class="muted">—</td>'
    cls = "up" if v > 0 else ("down" if v < 0 else "")
    sign = "+" if v > 0 else ""
    return f'<td class="{cls}">{sign}{v:.2f}%</td>'


def _stock_rows(theme: dict) -> str:
    rows = []
    for s in theme.get("stocks") or []:
        chg = s.get("change_pct")
        chg_cls = "up" if (chg or 0) > 0 else ("down" if (chg or 0) < 0 else "")
        rows.append(
            "<tr>"
            f"<td>{_role_html(s.get('role') or '')}</td>"
            f"<td>{esc(s.get('name') or '')}<div class='code'>{esc(s.get('code') or '')}</div></td>"
            f"<td>{esc(fmt_num(s.get('price'), 2))}</td>"
            f'<td class="{chg_cls}">{esc(fmt_pct(chg, 2, signed=True))}</td>'
            f"{_chg_cell(s.get('chg_5d'))}"
            f"{_chg_cell(s.get('chg_10d'))}"
            f"{_chg_cell(s.get('chg_30d'))}"
            f"<td>{esc(fmt_pct(s.get('turnover'), 2))}</td>"
            f"<td>{esc(fmt_num(s.get('float_cap'), 0))}</td>"
            f"<td>{esc(fmt_num(s.get('volume_ratio'), 2))}</td>"
            f'<td class="why">{esc(s.get("why") or "—")}</td>'
            "</tr>"
        )
    if not rows:
        return '<tr><td colspan="11" class="ct-empty">该题材暂未收录代表个股</td></tr>'
    return "".join(rows)


def _grade_html(theme: dict) -> str:
    g = theme.get("data_grade") or "D"
    note = theme.get("data_grade_note") or ""
    return f'<span class="ct-tag grade-{esc(g.lower())}" title="{esc(note)}">数据 {esc(g)} 档</span>'


def _bt_html(theme: dict) -> str:
    """历史窗口验证：全量口径 + 弹性票口径。"""
    bt = theme.get("backtest") or {}
    i = bt.get("in_window") or {}
    if not i or not i.get("n"):
        return ""

    def _pct(v):
        if v is None:
            return "—"
        return f'<b class="{"up" if v > 0 else ("down" if v < 0 else "")}">{v:+.2f}%</b>'

    def _wr(v):
        return "—" if v is None else f"{v:.0f}%"

    def _line(label: str, blk: dict, edge, grade, title: str = "") -> str:
        bi = blk.get("in_window") or {}
        bo = blk.get("outside") or {}
        if not bi.get("n"):
            return (
                f'<div class="bt-row"><span class="bt-k">{label}</span>'
                f'<span class="bt-v muted">无弹性票样本</span></div>'
            )
        edge_txt = "—" if edge is None else f'{"+" if edge > 0 else ""}{edge:.2f}pct'
        edge_cls = "up" if (edge or 0) > 0 else ("down" if (edge or 0) < 0 else "")
        gtxt = f'<span class="ct-tag grade-{str(grade).lower()}">{esc(grade)}</span>'
        tip = f' title="{esc(title)}"' if title else ""
        return (
            f'<div class="bt-row"><span class="bt-k">{label}{gtxt}</span>'
            f'<span class="bt-v"{tip}>窗口内 {bi.get("n")} 样本 · 月均 {_pct(bi.get("avg"))} · 胜率 {_wr(bi.get("win_rate"))}'
            f' <span class="bt-sep">|</span> 平时 {_pct(bo.get("avg"))} / {_wr(bo.get("win_rate"))}'
            f' <span class="bt-sep">|</span> 超额 <b class="{edge_cls}">{esc(edge_txt)}</b></span></div>'
        )

    el = bt.get("elastic") or {}
    el_n = el.get("n_stocks") or 0
    rows = _line("全量", bt, bt.get("edge"), bt.get("grade") or "D", bt.get("grade_note") or "")
    if el_n:
        rows += _line(
            f"弹性票({el_n}只)", el, el.get("edge"), el.get("grade") or "D", el.get("grade_note") or ""
        )
    else:
        rows += (
            '<div class="bt-row"><span class="bt-k">弹性票</span>'
            '<span class="bt-v muted">该题材未标注「弹性」角色，无单独口径</span></div>'
        )
    return f'<div class="ct-bt"><span class="bt-lab">历史窗口验证</span>{rows}</div>'


def _theme_card(theme: dict) -> str:
    w = theme.get("window") or {}
    state = w.get("state") or ""
    cls = _STATE_CLASS.get(state, "past")
    card_cls = "ct-card past" if state in ("已过窗口", "未到窗口") else "ct-card"
    months = theme.get("months") or []
    months_txt = "/".join(f"{m}月" for m in months) if months else "—"
    conf = theme.get("confidence") or "中"
    stock_n = theme.get("ok_count") or 0
    tags = (
        f'<span class="ct-tag {cls}">{esc(state)}</span>'
        f'<span class="ct-tag cat">{esc(theme.get("category") or "")}</span>'
        f'<span class="ct-tag {esc(_conf_class(conf))}">人工置信 {esc(conf)}</span>'
        f"{_grade_html(theme)}"
        f'<span class="ct-tag past">窗口 {esc(months_txt)}</span>'
        + ('<span class="ct-tag conf-low">仅观察·不建议参与</span>' if theme.get("observe_only") else "")
    )
    return f"""
    <div class="{card_cls}">
      <div class="ct-card-head">
        <div>
          <div class="ct-theme">{esc(theme.get("theme") or "")}</div>
          <div class="ct-tags">{tags}</div>
        </div>
        <div class="ct-meta">
          {esc(w.get("label") or "")}<br/>
          {stock_n} 只 · 衰减：{esc(theme.get("decay") or "—")}
        </div>
      </div>
      <div class="ct-body">
        <p class="ct-trigger"><b>催化：</b>{esc(theme.get("trigger") or "—")}</p>
        <div class="ct-note"><b>复盘：</b>{esc(theme.get("note") or "—")}</div>
        {_bt_html(theme)}
        <div class="table-wrap">
          <table class="ct-table">
            <thead>
              <tr>
                <th>定位</th><th>名称</th><th>现价</th><th>当日</th>
                <th>5日</th><th>10日</th><th>30日</th>
                <th>换手%</th><th>流通市值(亿)</th><th>量比</th><th>入选理由</th>
              </tr>
            </thead>
            <tbody>{_stock_rows(theme)}</tbody>
          </table>
        </div>
      </div>
    </div>
    """


def render_calendar_themes_page(month: int | None = None) -> str:
    from calendar_themes import view_for_month

    payload = load_payload_cache() or {}
    if not payload:
        return _empty_page()
    cur_month = payload.get("month") or 0
    viewing = int(month) if month else cur_month
    payload = view_for_month(payload, viewing)

    themes = list(payload.get("themes") or [])
    banner = payload.get("banner") or {}
    errs = payload.get("errors") or []
    bt_meta = payload.get("backtest_meta") or {}

    strip = _month_strip(themes, cur_month, viewing)
    active = [t for t in themes if (t.get("window") or {}).get("state") in ("高潮月", "冲刺期", "窗口内")]
    soon = [t for t in themes if (t.get("window") or {}).get("state") == "即将进入"]
    peak_n = sum(1 for t in themes if (t.get("window") or {}).get("state") == "高潮月")
    gc = bt_meta.get("grade_counts") or {}
    chips = (
        '<div class="ct-chips">'
        f'<span class="ct-chip peak">高潮月 <b>{peak_n}</b></span>'
        f'<span class="ct-chip rush">窗口内合计 <b>{len(active)}</b></span>'
        f'<span class="ct-chip soon">即将进入 <b>{len(soon)}</b></span>'
        f'<span class="ct-chip">题材总数 <b>{len(themes)}</b></span>'
        f'<span class="ct-chip">数据验证 A/B/C/D <b>{gc.get("A",0)}/{gc.get("B",0)}/{gc.get("C",0)}/{gc.get("D",0)}</b></span>'
        "</div>"
    )
    banner_html = (
        f'<div class="ct-banner {esc(banner.get("cls") or "ok")}">'
        f'<div class="ab-title">{esc(banner.get("title") or "")}</div>'
        f'<div class="ab-sub">{esc(banner.get("sub") or "")}</div>'
        "</div>"
    )
    preview_tip = ""
    if not payload.get("is_current_month"):
        preview_tip = (
            f'<div class="ct-preview-tip">当前正在预览 <b>{viewing} 月</b>（真实月份：{cur_month} 月）。'
            f'点击上方月份条切换，或<a href="/calendar">回到本月</a>。'
            f"行情与个股为最新缓存，「窗口状态」按所选月份重算，可用于提前布局。</div>"
        )
    cards = "".join(_theme_card(t) for t in themes)
    body = f"""
        <section class="panel">
          <div class="panel-head">
            <h2>{esc(payload.get("month_label") or "")} · 题材与代表个股</h2>
            <div class="meta">
              生肖：{esc(payload.get("current_zodiac") or "—")}年 → 次年
              {esc(payload.get("next_zodiac") or "—")}年 ·
              生成 {esc(payload.get("generated_at") or "—")}
            </div>
          </div>
          {chips}
          {cards}
        </section>
        """

    err_html = (
        f'<div class="error-box">部分行情失败：{"；".join(esc(e) for e in errs[:5])}</div>'
        if errs else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>日历题材 · {viewing} 月窗口</title>
<style>{get_main_css()}{PAGE_CSS}{TIPS_CSS}</style>
</head>
<body>
{topnav_html("calendar", as_of=payload.get("today") or "")}
<div class="wrap">
  <header class="ct-head page-head">
    <div>
      <div class="kicker">日历题材</div>
      <h1>A股日历题材 · 按月查看</h1>
      <p class="sub">点击下方月份条可切换到任意月份预览：题材与个股不变，「窗口状态」按所选月份重算，
      用来<b>提前布局</b>。个股只取该题材下<b>辨识度最高</b>的名字，不用边缘票凑数。
      「数据 A/B/C/D」是用近五年代表股月度收益做的<b>历史窗口验证</b>，与人工置信度并列，供交叉核对。</p>
    </div>
  </header>

  {err_html}
  {banner_html}
  <div class="ct-months-wrap">
    <div class="ct-months-hint">点月份切换：<b>深蓝</b>=正在查看 · <b>绿点</b>=真实当前月 · <b>橙色</b>=当月题材多</div>
    {strip}
  </div>
  {preview_tip}
  {body}

  <section class="panel">
    <div class="panel-head"><h2>怎么用 · 规则说明</h2></div>
    <div class="rule-box">
      <p><b>窗口状态：</b>
      <span class="ct-tag peak">高潮月</span> 该月就是历史高潮月，情绪最满、也最容易兑现；
      <span class="ct-tag rush">冲刺期</span> 在窗口内且 1–2 个月内到高潮；
      <span class="ct-tag win">窗口内</span> 已启动但离高潮还远；
      <span class="ct-tag soon">即将进入</span> 1 个月内进入窗口；
      <span class="ct-tag past">已过窗口</span> 只作复盘。</p>
      <p><b>两套置信度要一起看：</b><br/>
      · <b>人工置信</b>：基于公开复盘与券商研报的定性判断；<br/>
      · <b>数据 A/B/C/D</b>：用近 {(bt_meta.get("window_years") or 5)} 年代表股的月度收益算出来的，
        A=窗口显著优于平时，B=优于平时，C=优势有限，D=未见季节性。<br/>
      两者不一致时，优先相信数据——人工判断容易受「最近一年印象」影响。
      样本月少于 {bt_meta.get("min_samples") or 24} 个时一律给 D，不装懂。</p>
      <p><b>历史窗口验证怎么算：</b>把每只代表股近五年的月度收益按月归集，
      「窗口内」样本取题材 `months` 覆盖的月份，其余作「窗口外」对照；
      超额 = 窗口内月均收益 − 窗口外月均收益。这是<b>持有代表股</b>的收益，不是题材指数，
      也不是「每年必涨」——只反映历史上这个窗口是否真的比平时强。</p>
      <p><b>自动生成的「复盘」提示：</b>注意有些老规律被数据推翻了。例如电力在窗口内月均为正，
      但平时更强（超额为负）；水利、农业、汽车、流感在窗口内平均是<b>负收益</b>。
      这正是这个模块存在的意义：区分「听起来有理的顺口溜」和「历史真兑现的规律」。</p>
      <p><b>衰减：</b>同一规律在不同年份成色差别很大。生肖已从 11–12 月提前到 9–10 月；
      高送转在注册制后明显弱化；进博会、两会这类「日期确定」的题材，市场提前埋伏后常高开低走。</p>
      <p><b>个股选取标准（重点是「辨识度」，不是「优质」）：</b><br/>
      · <b>龙头</b>：公开复盘里被反复点名的板块锚；<br/>
      · <b>中军</b>：大市值、流动性好，跟随确定性高；<br/>
      · <b>弹性</b>：小市值/高 beta，行情来时涨幅居前，退潮也最快；<br/>
      · <b>生肖类</b>：只看名字里是否有那个字/谐音，与基本面无关——这是该题材的规则本身。</p>
      <p><b>两个容易搞反的常识：</b><br/>
      1）「六七八月汽车」是错的——6–7 月是车市淡季，汽车在 9–10 月「金九银十」和 12 月年末冲量；水利才在 6–8 月（主汛期）。<br/>
      2）老黄历「九月十一黄金」指<b>黄金周</b>，不是黄金股；黄金珠宝的旺季是春节前 1–2 个月。</p>
      <p><b>怎么用：</b>先用月份条找到你想布局的月份，看那时处在「即将进入 / 冲刺期」的题材；
      再用「数据档位」筛掉历史验证不支持的题材。把它当「市场在炒什么」的地图，而不是买卖清单。</p>
      <p><b>数据：</b>{esc(payload.get("source_note") or "")}</p>
      <p><b>注意：</b>{esc(payload.get("disclaimer") or "仅供研究，不构成投资建议。")}</p>
    </div>
  </section>
</div>
{tips_modal_html()}
<script>{TIPS_JS}</script>
<script>{TOPNAV_JS}</script>
</body>
</html>
"""


def _empty_page() -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>日历题材 · 当月窗口</title>
<style>{get_main_css()}{PAGE_CSS}{TIPS_CSS}</style>
</head>
<body>
{topnav_html("calendar")}
<div class="wrap">
  <header class="ct-head page-head">
    <div>
      <div class="kicker">日历题材</div>
      <h1>A股日历题材 · 按月查看</h1>
    </div>
  </header>
  <div class="panel"><div class="ct-empty">
    暂无全量缓存。请打开导航点「刷新数据」，或运行 <code>python update.py</code>。
  </div></div>
</div>
<script>{TIPS_JS}</script>
<script>{TOPNAV_JS}</script>
</body>
</html>
"""