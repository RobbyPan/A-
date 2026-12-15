# -*- coding: utf-8 -*-
"""波浪形态图 · 五指数对比页（上方上证大图，下方 2×2；点击放大）。"""

from __future__ import annotations

import html

from render import get_main_css
from topnav import TOPNAV_JS, topnav_html
from wave_charts import OK_ALERT_TEXT, load_payload_cache

PAGE_CSS = """
.wv-head{margin-bottom:14px}
.wv-legend{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.wv-tag{
  display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;
  font-size:12px;font-weight:700;background:#f8fafc;border:1px solid #e2e8f0;color:#334155;
}
.wv-tag i{width:16px;height:3px;border-radius:2px;background:#cbd5e1;display:inline-block}
.wv-lead{background:rgba(255,255,255,.96);border:1px solid var(--line);border-radius:12px;
  padding:12px 14px;box-shadow:var(--shadow-sm);margin:0 0 12px}
.wv-lead h2{margin:0 0 6px;font-size:15px}
.wv-lead p{margin:0;color:#475569;font-size:13px;line-height:1.75}
.wv-hero,.wv-cell{background:#fff;border:1px solid var(--line);border-radius:12px;
  box-shadow:var(--shadow-sm);overflow:hidden;margin:0 0 14px}
.wv-hero .cap,.wv-cell .cap{display:flex;justify-content:space-between;align-items:center;
  gap:10px;padding:9px 13px;border-bottom:1px solid var(--line-soft);background:#fbfcfe}
.wv-hero .cap b,.wv-cell .cap b{font-size:14px}
.wv-hero .cap span,.wv-cell .cap span{font-size:12px;color:#94a3b8}
.wv-hero img,.wv-cell img{display:block;width:100%;height:auto;cursor:zoom-in}
.wv-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:14px}
.wv-grid .wv-cell{margin:0}
@media (max-width:900px){.wv-grid{grid-template-columns:1fr}}
.wv-table{min-width:1080px;width:100%;border-collapse:collapse}
.wv-table th,.wv-table td{padding:7px 9px;font-size:12.5px;border-bottom:1px solid var(--line-soft);
  text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.wv-table th{font-size:11.5px;color:var(--muted);font-weight:700;background:#f8fafc;position:sticky;top:0;z-index:1}
.wv-table th:nth-child(1),.wv-table td:nth-child(1),
.wv-table th:nth-child(12),.wv-table td:nth-child(12){text-align:left}
.wv-table tbody tr:hover{background:#f8fafc}
.wv-table .num{font-weight:700}
.wv-table .neg{color:#b91c1c}
.wv-table .pos{color:#b45309}
.wv-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin-top:4px}
.wv-card{background:#fbfcfe;border:1px solid var(--line-soft);border-radius:10px;padding:12px 14px}
.wv-card h3{margin:0 0 6px;font-size:13.5px;color:#0f172a}
.wv-card p{margin:0;font-size:12.5px;line-height:1.8;color:#475569}
.wv-hist{display:flex;flex-wrap:wrap;gap:8px}
.wv-hist a{padding:5px 10px;border-radius:8px;border:1px solid #e2e8f0;background:#fff;
  font-size:12.5px;color:#334155;text-decoration:none}
.wv-hist a.on{border-color:#2563eb;background:#eff6ff;color:#1d4ed8;font-weight:700}
.wv-foot{margin-top:10px;font-size:12px;color:#94a3b8;line-height:1.7}
.wv-light{position:fixed;inset:0;z-index:60;background:rgba(15,23,42,.92);display:none;
  align-items:center;justify-content:center;padding:24px;cursor:zoom-out}
.wv-light.on{display:flex}
.wv-light img{max-width:100%;max-height:100%;box-shadow:0 20px 60px rgba(0,0,0,.5);border-radius:6px;background:#fff}
.wv-light .close{position:absolute;top:16px;right:22px;color:#e2e8f0;font-size:26px;line-height:1;cursor:pointer}
.wv-light .open{position:absolute;bottom:18px;left:50%;transform:translateX(-50%);
  color:#e2e8f0;font-size:13px;text-decoration:none;border:1px solid #475569;border-radius:8px;
  padding:5px 12px;background:rgba(15,23,42,.6)}
.wv-alert{border-radius:12px;padding:11px 14px;margin:0 0 14px;border:1px solid;
  font-size:13px;line-height:1.75;box-shadow:var(--shadow-sm)}
.wv-alert b{display:block;margin-bottom:4px;font-size:13.5px}
.wv-alert ul{margin:0;padding-left:18px}
.wv-alert li+li{margin-top:3px}
.wv-alert.danger{background:#fef2f2;border-color:#fecaca;color:#991b1b}
.wv-alert.warn{background:#fffbeb;border-color:#fde68a;color:#92400e}
.wv-alert.ok{background:#f0fdf4;border-color:#bbf7d0;color:#166534}
.wv-alert .hint{display:block;margin-top:5px;font-size:12px;opacity:.8}
"""

LIGHTBOX_JS = """
(function(){
  var box=document.getElementById('wvLight');
  if(!box) return;
  var pic=box.querySelector('img'), openLink=box.querySelector('.open');
  function show(src,label){
    pic.src=src; pic.alt=label||''; openLink.href=src; box.classList.add('on');
    document.body.style.overflow='hidden';
  }
  function hide(){ box.classList.remove('on'); document.body.style.overflow=''; pic.src=''; }
  document.querySelectorAll('img.wv-shot').forEach(function(img){
    img.addEventListener('click', function(){ show(img.dataset.full||img.src, img.alt); });
  });
  box.addEventListener('click', function(e){ if(e.target === box || e.target.className === 'close') hide(); });
  document.addEventListener('keydown', function(e){ if(e.key === 'Escape') hide(); });

  var btn=document.getElementById('wvRegen');
  if(btn) btn.addEventListener('click', function(){
    btn.disabled=true; btn.textContent='生成中…';
    fetch('/api/wave/refresh',{method:'POST'})
      .then(function(r){return r.json().catch(function(){return {};})})
      .then(function(j){ location.reload(); })
      .catch(function(){ btn.disabled=false; btn.textContent='重新生成'; });
  });
})();
"""


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def _img_url(set_id: str, fname: str) -> str:
    return f"/wave-img/{set_id}/{fname}"


def _pct(value, digits: int = 1) -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.{digits}f}%"


def _table(rows: list[dict]) -> str:
    head = (
        "<tr>"
        "<th>指数</th><th>2026 高点</th><th>日期</th><th>A 浪底</th><th>日期</th>"
        "<th>A 跌幅</th><th>回撤比例</th><th>现价</th><th>距 A 低</th>"
        "<th>主推概率</th><th>B 浪目标</th><th>C 浪目标</th><th>距 C 空间</th><th>PE 十年分位</th>"
        "</tr>"
    )
    body = []
    for r in rows:
        pe = r.get("pe_pct")
        pe_txt = "—" if pe is None else f"{pe:.1f}%"
        body.append(
            "<tr>"
            f"<td><b>{esc(r['name'])}</b></td>"
            f'<td class="num">{r["high"]:,.1f}</td>'
            f"<td>{esc(r['high_date'])}</td>"
            f'<td class="num">{r["a_low"]:,.1f}</td>'
            f"<td>{esc(r['a_date'])}</td>"
            f'<td class="neg">{r["a_drop_pct"]:+.1f}%</td>'
            f'<td class="num">{r["retrace"]:.3f}</td>'
            f'<td class="num">{r["now"]:,.1f}</td>'
            f'<td class="pos">{r["off_low_pct"]:+.1f}%</td>'
            f"<td>{esc(r['prob'])}</td>"
            f"<td>{esc(r['b_target'])}</td>"
            f"<td>{esc(r['c_target'])}</td>"
            f'<td class="neg">{r.get("c_gap_pct", 0):+.1f}%</td>'
            f"<td>{pe_txt}</td>"
            "</tr>"
        )
    return f'<div class="table-wrap"><table class="wv-table">{head}<tbody>{"".join(body)}</tbody></table></div>'


def render_wave_charts_page(set_id: str | None = None) -> str:
    payload = load_payload_cache() or {}
    sets = list(payload.get("sets") or [])
    images = list(payload.get("images") or [])
    disclaimer = payload.get("disclaimer") or "公开数据仅供研究，不构成投资建议。"

    current = None
    if sets:
        wanted = (set_id or payload.get("latest") or "").strip()
        current = next((s for s in sets if s.get("set_id") == wanted), None) or sets[0]

    if not current or not images:
        body = (
            '<section class="panel"><div class="empty" style="padding:40px;text-align:center">'
            "暂无波浪图。点下面的按钮生成（离线读本地行情，约 1 秒），或打开导航点「刷新数据」。"
            '<div style="margin-top:14px"><button id="wvRegen" class="btn" '
            'style="padding:8px 16px;border-radius:8px;border:1px solid #2563eb;'
            'background:#2563eb;color:#fff;cursor:pointer">生成波浪图</button></div>'
            "</div></section>"
        )
        hist = ""
    else:
        sid = current["set_id"]
        files = current.get("files") or {}
        rows = current.get("rows") or []
        cards = current.get("conclusions") or []
        meta_of = {i["key"]: i for i in images}

        hero = meta_of.get("sh") or {}
        hero_html = f"""
        <section class="wv-hero">
          <div class="cap">
            <b>{esc(hero.get('name', '上证指数'))} · 主图</b>
            <span>{esc(hero.get('note', ''))}</span>
          </div>
          <img class="wv-shot" src="{_img_url(sid, files.get('sh', 'sh.png'))}"
               data-full="{_img_url(sid, files.get('sh', 'sh.png'))}"
               alt="上证指数 波浪形态图（点击放大）" loading="eager"/>
        </section>
        """

        cells = []
        for key, name, fname, note in [(i["key"], i["name"], i["file"], i["note"]) for i in images if i["key"] != "sh"]:
            url = _img_url(sid, files.get(key, fname))
            cells.append(
                f'<figure class="wv-cell">'
                f'<div class="cap"><b>{esc(name)}</b><span>{esc(note)}</span></div>'
                f'<img class="wv-shot" src="{url}" data-full="{url}" alt="{esc(name)} 波浪形态图（点击放大）" loading="lazy"/>'
                f"</figure>"
            )
        grid_html = f'<div class="wv-grid">{"".join(cells)}</div>'

        table_html = _table(rows) if rows else ""
        cards_html = "".join(
            f'<div class="wv-card"><h3>{esc(c["title"])}</h3><p>{esc(c["body"])}</p></div>'
            for c in cards
        )

        links = []
        for s in sets:
            cls = " class=\"on\"" if s["set_id"] == sid else ""
            when = (s.get("generated_at") or "")[5:16]
            links.append(f'<a href="/wave?set={esc(s["set_id"])}"{cls}>{esc(s["set_id"])} · {esc(when)}</a>')
        hist = f'<div class="wv-hist">{"".join(links)}</div>'

        alerts = current.get("alerts") or []
        level = current.get("alert_level") or ("warn" if alerts else "ok")
        if alerts:
            items = "".join(f"<li>{esc(a.get('text', ''))}</li>" for a in alerts)
            title = ("⚠ 结构可能已变：需要重数浪" if level == "danger"
                     else "⚠ 接近结构性边界：先别按旧推演下单")
            alert_html = (
                f'<div class="wv-alert {esc(level)}"><b>{title}</b><ul>{items}</ul>'
                f'<span class="hint">判定规则：现价上破浪⑤ 高点或跌破 A 浪底即触发；'
                f'点「重新生成」只会重画，重数浪请按 skills/wave-charts/SKILL.md 第 6 节。</span></div>'
            )
        else:
            alert_html = (
                f'<div class="wv-alert ok"><b>✓ 结构未变</b>{esc(OK_ALERT_TEXT)}'
                f'<span class="hint">下次生成时自动复核（现价 vs 浪⑤ 高点 / A 浪底，2% 内提前预警）。</span></div>'
            )

        body = f"""
        {alert_html}
        {hero_html}
        {grid_html}
        <section class="panel">
          <div class="panel-head">
            <h2>对比结论</h2>
            <div class="meta">数据日 <strong>{esc(current.get('as_of', ''))}</strong> · 生成于 {esc(current.get('generated_at', ''))}</div>
          </div>
          {table_html}
          <div class="wv-cards">{cards_html}</div>
        </section>
        <section class="panel">
          <div class="panel-head"><h2>历史生成</h2>
            <div class="meta">每一份都保留，可随时回看</div></div>
          {hist}
          <p class="wv-foot">{esc(disclaimer)}</p>
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>波浪形态图 · 五指数</title>
<style>{get_main_css()}{PAGE_CSS}</style>
</head>
<body>
{topnav_html("wave", as_of=(current or {}).get("as_of", "") if current else "")}
<div class="wrap">
  <header class="wv-head page-head">
    <div>
      <div class="kicker">波浪</div>
      <h1>波浪形态图 · 五指数</h1>
      <p class="sub">艾略特五浪 + A 浪定位，四种调整形态推演（B/C 空间与时间点位）。点击任意图片放大，Esc 关闭。</p>
    </div>
    <div style="display:flex;gap:8px;align-items:flex-start">
      <button id="wvRegen" class="btn" style="padding:7px 13px;border-radius:8px;border:1px solid #cbd5e1;background:#fff;cursor:pointer">重新生成</button>
    </div>
  </header>
  <div class="wv-lead">
    <h2>怎么读</h2>
    <p>每张图上半部分是<b>四形态叠加</b>（实线＝已走过，虚线＝推演），下半部分是<b>四张分走势图</b>；横轴是同一时间轴、纵轴是同一价格轴，四个指数可直接横比幅度。</p>
  </div>
  {body}
</div>
<div class="wv-light" id="wvLight">
  <span class="close">×</span>
  <img src="" alt=""/>
  <a class="open" href="" target="_blank" rel="noopener">在新标签打开原图</a>
</div>
<script>{TOPNAV_JS}</script>
<script>{LIGHTBOX_JS}</script>
</body>
</html>
"""
