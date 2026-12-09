# -*- coding: utf-8 -*-
"""美股主题收盘涨跌页。"""

from __future__ import annotations

import html

from glossary import TIPS_CSS, TIPS_JS, tips_modal_html
from render import get_main_css
from topnav import TOPNAV_JS, topnav_html
from us_themes import THEMES, load_payload_cache


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt_pct(value) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "—"
    sign = "+" if n > 0 else ""
    return f"{sign}{n:.2f}%"


# 缓存可能尚未带 icon 时，用主题表兜底
_ICON_BY_KEY = {t["key"]: t.get("icon") or "📌" for t in THEMES}

PAGE_CSS = """
.us-head{margin-bottom:12px}
.us-board.panel{padding:16px 16px 14px;margin-bottom:14px}
.us-board-head{
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  flex-wrap:wrap;margin-bottom:12px;
}
.us-board-head h2{margin:0;font-size:16px;font-weight:800;letter-spacing:-.01em}
.us-board-head .meta{font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.us-board-head .meta strong{color:#0f172a;font-weight:800}
.us-chips{
  display:grid;
  grid-template-columns:repeat(auto-fill,minmax(210px,1fr));
  gap:8px;
}
@media (max-width:560px){
  .us-chips{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}
}
.us-chip{
  display:flex;align-items:center;gap:8px;
  min-height:44px;padding:8px 10px;
  border-radius:10px;background:#f7f8fa;border:1px solid #eef1f5;
}
.us-chip .ico{
  flex:0 0 auto;width:22px;height:22px;
  display:inline-flex;align-items:center;justify-content:center;
  font-size:16px;line-height:1;
}
.us-chip .name{
  flex:1 1 auto;min-width:0;
  font-size:13.5px;font-weight:700;color:#0f172a;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.us-chip .chg{
  flex:0 0 auto;margin-left:auto;
  font-size:13px;font-weight:800;font-variant-numeric:tabular-nums;
  white-space:nowrap;
}
.us-chip.up .chg{color:var(--up)}
.us-chip.down .chg{color:var(--down)}
.us-chip.flat .chg,.us-chip.bad .chg{color:var(--muted)}
.us-chip.bad{opacity:.72}
.us-foot{margin-top:12px;font-size:12px;color:#94a3b8;line-height:1.6;text-align:center}
.note-line{font-size:12px;color:#94a3b8;line-height:1.7;margin:8px 0 0}
"""


def _chip(it: dict) -> str:
    chg = it.get("change_pct")
    ok = bool(it.get("ok")) and chg is not None
    if not ok:
        cls = "us-chip bad"
        chg_html = '<span class="chg">—</span>'
    elif chg > 0:
        cls = "us-chip up"
        chg_html = f'<span class="chg">▲ {esc(fmt_pct(chg))}</span>'
    elif chg < 0:
        cls = "us-chip down"
        chg_html = f'<span class="chg">▼ {esc(fmt_pct(chg))}</span>'
    else:
        cls = "us-chip flat"
        chg_html = f'<span class="chg">{esc(fmt_pct(chg))}</span>'

    icon = it.get("icon") or _ICON_BY_KEY.get(it.get("key") or "", "📌")
    hint = esc(it.get("hint") or it.get("symbol") or "")
    return (
        f'<div class="{cls}" title="{hint}">'
        f'<span class="ico" aria-hidden="true">{icon}</span>'
        f'<span class="name">{esc(it.get("name") or "")}</span>'
        f"{chg_html}"
        f"</div>"
    )


def render_us_themes_page() -> str:
    payload = load_payload_cache() or {}
    items = list(payload.get("items") or [])
    as_of = payload.get("as_of") or "—"
    generated = payload.get("generated_at") or "—"
    err = payload.get("errors") or []
    up_n = int(payload.get("up_count") or 0)
    down_n = int(payload.get("down_count") or 0)

    if not items:
        body_main = (
            '<div class="panel"><div class="empty" style="padding:40px;text-align:center">'
            "暂无全量缓存。请打开导航点「刷新数据」，或运行 python update.py。"
            "</div></div>"
        )
    else:
        chips = "".join(_chip(it) for it in items)
        body_main = f"""
        <section class="us-board panel">
          <div class="us-board-head">
            <h2>美股主题</h2>
            <div class="meta">
              收盘 <strong>{esc(as_of)}</strong>
              · 涨 <strong class="up">{up_n}</strong> / 跌 <strong class="down">{down_n}</strong>
              · {esc(generated)}
            </div>
          </div>
          <div class="us-chips">{chips}</div>
          <p class="us-foot">公开行情仅供参考，不构成投资建议</p>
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
<title>美股主题 · 收盘涨跌</title>
<style>{get_main_css()}{PAGE_CSS}{TIPS_CSS}</style>
</head>
<body>
{topnav_html("us-themes", as_of=as_of if as_of != "—" else "")}
<div class="wrap">
  <header class="us-head page-head">
    <div>
      <div class="kicker">外围模块 · 美股收盘</div>
      <h1>美股主题涨跌</h1>
      <p class="sub">主题 ETF 代理观察风格与产业强弱；展示收盘相对前收涨跌，非盘中实时。</p>
    </div>
  </header>

  {err_html}
  {body_main}

  <section class="panel">
    <div class="panel-head"><h2>说明</h2></div>
    <p class="note-line">{esc(payload.get("timezone_note") or "展示美股上一交易日收盘涨跌。")}</p>
    <p class="note-line">{esc(payload.get("color_note") or "红涨绿跌。")}</p>
    <p class="note-line">{esc(payload.get("source_note") or "")}</p>
  </section>
</div>
{tips_modal_html()}
<script>{TIPS_JS}</script>
<script>{TOPNAV_JS}</script>
</body>
</html>
"""
