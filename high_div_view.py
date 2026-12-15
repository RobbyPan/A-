# -*- coding: utf-8 -*-
"""高股息标的·分档买点复盘页。"""

from __future__ import annotations

import html

from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from high_div import load_payload_cache
from render import get_main_css
from topnav import TOPNAV_JS, topnav_html


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt_num(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def fmt_pct(value, digits: int = 1, signed: bool = False) -> str:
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
.hd-head{margin-bottom:14px}
.hd-market{
  display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));
  gap:8px;margin:0 0 12px;
}
.hd-kpi{
  background:rgba(255,255,255,.96);border:1px solid var(--line);border-radius:10px;
  padding:10px 12px;box-shadow:var(--shadow-sm);
}
.hd-kpi .lab{font-size:11px;color:var(--muted);margin-bottom:4px}
.hd-kpi .val{font-size:18px;font-weight:800;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.hd-kpi .val.bear{color:#9a3412}
.hd-kpi .val.bull{color:#b91c1c}
.hd-kpi .val.flat{color:#334155}
.hd-chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}
.hd-chip{
  display:inline-flex;align-items:center;gap:4px;
  padding:4px 9px;border-radius:999px;font-size:12px;font-weight:700;
  background:#f8fafc;border:1px solid #e2e8f0;color:#334155;
}
.hd-chip b{font-variant-numeric:tabular-nums}
.hd-chip.t3{background:#fff7ed;border-color:#fdba74;color:#9a3412}
.hd-chip.t2{background:#fef3c7;border-color:#fcd34d;color:#92400e}
.hd-chip.t1{background:#ecfdf5;border-color:#6ee7b7;color:#047857}
.hd-chip.near{background:#eff6ff;border-color:#93c5fd;color:#1d4ed8}
.hd-chip.fair{background:#f1f5f9;border-color:#cbd5e1;color:#475569}
.hd-chip.high{background:#faf5ff;border-color:#d8b4fe;color:#6b21a8}
.hd-chip.avoid{background:#fef2f2;border-color:#fecaca;color:#b91c1c}
.hd-table{min-width:1080px;width:100%;border-collapse:collapse}
.hd-table th,.hd-table td{
  padding:7px 8px;font-size:12.5px;border-bottom:1px solid var(--line-soft);
  text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;
}
.hd-table th{font-size:11.5px;color:var(--muted);font-weight:700;background:#f8fafc;position:sticky;top:0;z-index:1}
.hd-table th:nth-child(1),.hd-table td:nth-child(1),
.hd-table th:nth-child(2),.hd-table td:nth-child(2),
.hd-table th:nth-child(3),.hd-table td:nth-child(3),
.hd-table th:nth-child(4),.hd-table td:nth-child(4),
.hd-table th:nth-child(5),.hd-table td:nth-child(5){text-align:left}
.hd-table tbody tr:hover{background:#f8fafc}
.sig{
  display:inline-flex;align-items:center;padding:2px 7px;border-radius:6px;
  font-size:11.5px;font-weight:800;border:1px solid transparent;
}
.sig-t3{background:#ffedd5;border-color:#fdba74;color:#9a3412}
.sig-t2{background:#fef3c7;border-color:#fcd34d;color:#92400e}
.sig-t1{background:#d1fae5;border-color:#6ee7b7;color:#047857}
.sig-near{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.sig-fair{background:#e2e8f0;border-color:#cbd5e1;color:#475569}
.sig-high{background:#f3e8ff;border-color:#d8b4fe;color:#6b21a8}
.sig-avoid{background:#fee2e2;border-color:#fecaca;color:#b91c1c}
.sig-na{background:#f8fafc;border-color:#e2e8f0;color:#94a3b8}
.yld{font-weight:800;color:#b45309}
.yoy-up{color:var(--up);font-weight:700}
.yoy-down{color:var(--down);font-weight:700}
.note-cell{color:#64748b;font-size:11.5px;max-width:90px;overflow:hidden;text-overflow:ellipsis}
.hd-foot{margin-top:10px;font-size:12px;color:#94a3b8;line-height:1.65}
.note-line{font-size:12px;color:#94a3b8;line-height:1.7;margin:8px 0 0}
"""


def _sig_class(signal: str) -> str:
    return {
        "已到3档": "sig sig-t3",
        "已到2档": "sig sig-t2",
        "已到1档": "sig sig-t1",
        "接近": "sig sig-near",
        "等价格": "sig sig-fair",
        "高估": "sig sig-high",
        "回避": "sig sig-avoid",
    }.get(signal, "sig sig-na")


def _regime_class(regime: str) -> str:
    if regime == "熊市":
        return "bear"
    if regime == "牛市":
        return "bull"
    return "flat"


def _yoy_html(value) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "—"
    cls = "yoy-up" if n > 0 else ("yoy-down" if n < 0 else "")
    sign = "+" if n > 0 else ""
    return f'<span class="{cls}">{sign}{n:.1f}%</span>'


def _row(it: dict) -> str:
    return (
        "<tr>"
        f"<td>{esc(it.get('rank') or '')}</td>"
        f'<td><span class="{_sig_class(it.get("signal") or "")}">{esc(it.get("signal") or "—")}</span></td>'
        f"<td>{esc(it.get('name') or '')}<div style='font-size:10.5px;color:#94a3b8'>{esc(it.get('code') or '')}</div></td>"
        f"<td>{esc(it.get('type') or '')}</td>"
        f"<td>{esc(it.get('rating') or '')}</td>"
        f"<td>{esc(fmt_num(it.get('price'), 2))}</td>"
        f'<td class="yld">{esc(fmt_pct(it.get("yield_pct"), 2))}</td>'
        f"<td>{esc(fmt_num(it.get('buy1'), 2))}</td>"
        f"<td>{esc(fmt_num(it.get('buy2'), 2))}</td>"
        f"<td>{esc(fmt_num(it.get('buy3'), 2))}</td>"
        f"<td>{esc(it.get('tier') if it.get('tier') is not None else '—')}</td>"
        f"<td>{esc(fmt_num(it.get('reduce_price'), 2))}</td>"
        f"<td>{esc(fmt_pct(it.get('payout'), 1))}</td>"
        f"<td>{_yoy_html(it.get('profit_yoy'))}</td>"
        f'<td class="note-cell" title="{esc(it.get("note") or "")}">{esc(it.get("note") or "—")}</td>'
        "</tr>"
    )


def render_high_div_page() -> str:
    payload = load_payload_cache() or {}
    items = list(payload.get("items") or [])
    market = payload.get("market") or {}
    sc = payload.get("signal_counts") or {}
    as_of = payload.get("as_of") or market.get("as_of") or "—"
    generated = payload.get("generated_at") or "—"
    div_year = payload.get("div_year") or "—"
    err = payload.get("errors") or []
    regime = market.get("regime") or "—"

    if not items:
        body_main = (
            '<div class="panel"><div class="empty" style="padding:40px;text-align:center">'
            "暂无全量缓存。请打开导航点「刷新数据」，或运行 python update.py。"
            "</div></div>"
        )
    else:
        chips = f"""
        <div class="hd-chips">
          <span class="hd-chip t3">已到3档 <b>{int(sc.get('已到3档') or 0)}</b></span>
          <span class="hd-chip t2">已到2档 <b>{int(sc.get('已到2档') or 0)}</b></span>
          <span class="hd-chip t1">已到1档 <b>{int(sc.get('已到1档') or 0)}</b></span>
          <span class="hd-chip near">接近 <b>{int(sc.get('接近') or 0)}</b></span>
          <span class="hd-chip fair">等价格 <b>{int(sc.get('等价格') or 0)}</b></span>
          <span class="hd-chip high">高估 <b>{int(sc.get('高估') or 0)}</b></span>
          <span class="hd-chip avoid">回避 <b>{int(sc.get('回避') or 0)}</b></span>
        </div>
        """
        market_html = f"""
        <div class="hd-market">
          <div class="hd-kpi"><div class="lab">市场阶段</div>
            <div class="val {_regime_class(regime)}">{esc(regime)}</div></div>
          <div class="hd-kpi"><div class="lab">沪深300</div>
            <div class="val">{esc(fmt_num(market.get('close'), 0))}</div></div>
          <div class="hd-kpi"><div class="lab">200日线</div>
            <div class="val">{esc(fmt_num(market.get('ma200'), 0))}</div></div>
          <div class="hd-kpi"><div class="lab">乖离</div>
            <div class="val">{esc(fmt_pct(market.get('bias_pct'), 1, signed=True))}</div></div>
          <div class="hd-kpi"><div class="lab">均线斜率</div>
            <div class="val">{esc(fmt_pct(market.get('slope_pct'), 2, signed=True))}</div></div>
          <div class="hd-kpi"><div class="lab">距高点</div>
            <div class="val">{esc(fmt_pct(market.get('from_high_pct'), 1, signed=True))}</div></div>
        </div>
        """
        rows = "".join(_row(it) for it in items)
        body_main = f"""
        <section class="panel">
          <div class="panel-head">
            <h2>高股息标的 · 月度复盘</h2>
            <div class="meta">收盘 <strong>{esc(as_of)}</strong> · 基于 {esc(div_year)} 年分红 · {esc(generated)}</div>
          </div>
          {market_html}
          {chips}
          <div class="table-wrap">
            <table class="hd-table">
              <thead>
                <tr>
                  <th>序号</th><th>信号</th><th>名称</th><th>类型</th><th>评级</th>
                  <th>现价</th><th>{tip("div_yield", "股息率")}</th>
                  <th>买一价</th><th>买二价</th><th>买三价</th><th>到档</th>
                  <th>减仓价</th><th>{tip("payout", "支付率")}</th><th>净利同比</th><th>备注</th>
                </tr>
              </thead>
              <tbody>{rows}</tbody>
            </table>
          </div>
          <p class="hd-foot">{esc(payload.get("disclaimer") or "公开数据仅供研究，不构成投资建议。")}</p>
        </section>
        """

    err_html = (
        f'<div class="error-box">部分标的失败：{"；".join(esc(e) for e in err[:6])}</div>'
        if err else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>高股息 · 分档买点</title>
<style>{get_main_css()}{PAGE_CSS}{TIPS_CSS}</style>
</head>
<body>
{topnav_html("high-div", as_of=as_of if as_of != "—" else "")}
<div class="wrap">
  <header class="hd-head page-head">
    <div>
      <div class="kicker">高股息</div>
      <h1>高股息分档买点</h1>
      <p class="sub">按稳健/平衡/周期股息率门槛反推买一/二/三价；熊市侧重分档建仓，利润崩与超付标回避。</p>
    </div>
  </header>

  {err_html}
  {body_main}

  <section class="panel">
    <div class="panel-head"><h2>规则说明</h2></div>
    <p class="note-line">{esc(payload.get("logic_note") or "")}</p>
    <p class="note-line">{esc(payload.get("source_note") or "")}</p>
    <p class="note-line">标的池为精选观察名单（类型/评级人工维护），与截图示例同逻辑，名单可按需扩展。</p>
  </section>
</div>
{tips_modal_html()}
<script>{TIPS_JS}</script>
<script>{TOPNAV_JS}</script>
</body>
</html>
"""
