# -*- coding: utf-8 -*-
"""全站侧栏导航：默认收起；刷新/一图流在侧栏内，避免挡住抽屉。"""

from __future__ import annotations

import html
import re


def esc(value) -> str:
    return html.escape(str(value), quote=True)


_NAV_BLOCK_RE = re.compile(
    r'<div class="nav-dock"[\s\S]*?</aside>\s*',
    re.MULTILINE,
)


# (active_key, href, label)
NAV_ITEMS: list[tuple[str, str, str]] = [
    ("home", "/", "首页"),
    ("history", "/history", "历史"),
    ("avg-price", "/avg-price", "均价"),
    ("guojia-dui", "/guojia-dui", "国家队"),
    ("etf-scale", "/etf-scale", "ETF规模"),
    ("fed", "/fed", "美联储"),
    ("us-themes", "/us-themes", "美股主题"),
    ("high-div", "/high-div", "高股息"),
    ("calendar", "/calendar", "日历题材"),
    ("wave", "/wave", "波浪形态"),
]


def topnav_html(active: str = "", *, as_of: str = "") -> str:
    """生成侧栏 + 收起态入口。active 对应 NAV_ITEMS 的 key。"""
    links = []
    for key, href, label in NAV_ITEMS:
        cls = "sidenav-link is-active" if key == active else "sidenav-link"
        aria = ' aria-current="page"' if key == active else ""
        links.append(f'<a class="{cls}" href="{esc(href)}"{aria}>{esc(label)}</a>')
    links_html = "".join(links)
    asof_html = (
        f'<div class="sidenav-asof" title="当前展示数据日期">数据 <b>{esc(as_of)}</b></div>'
        if as_of
        else ""
    )
    return f"""
<div class="nav-dock" id="navDock">
  <button type="button" class="sidenav-toggle" id="sidenavToggle" aria-controls="topnav" aria-expanded="false" title="打开导航">导航</button>
  <span class="nav-dock-status app-status" id="appStatus"></span>
</div>
<div class="sidenav-backdrop" id="sidenavBackdrop" hidden></div>
<aside class="sidenav" id="topnav" aria-label="模块导航" aria-hidden="true">
  <div class="sidenav-head">
    <a class="sidenav-brand" href="/">估值温度</a>
    <button type="button" class="sidenav-close" id="sidenavClose" aria-label="收起导航">×</button>
  </div>
  {asof_html}
  <nav class="sidenav-links">{links_html}</nav>
  <div class="sidenav-actions">
    <button type="button" class="btn btn-refresh app-only" id="btnRefresh" title="统一刷新全站数据">刷新数据</button>
    <a class="sidenav-action-link app-only" href="/api/onecard" target="_blank" rel="noopener">生成一图流</a>
  </div>
</aside>
""".strip()


def inject_topnav(html: str, active: str = "home", *, as_of: str = "") -> str:
    """把静态首页里的侧栏替换成当前 NAV_ITEMS，避免 output/index.html 过期丢入口。"""
    if not html:
        return html
    if not as_of:
        m = re.search(r'name="data-date"\s+content="([^"]*)"', html)
        if m:
            as_of = m.group(1)
    fresh = topnav_html(active, as_of=as_of)
    new_html, n = _NAV_BLOCK_RE.subn(fresh + "\n", html, count=1)
    return new_html if n else html


# 外围页共用：侧栏开关 + 刷新（首页另有轮询，仍复用 btnRefresh / appStatus）
TOPNAV_JS = """
(function(){
  var isApp = location.protocol === 'http:' || location.protocol === 'https:';
  var body = document.body;
  var btn = document.getElementById('btnRefresh');
  var statusEl = document.getElementById('appStatus');
  var nav = document.getElementById('topnav');
  var toggle = document.getElementById('sidenavToggle');
  var closeBtn = document.getElementById('sidenavClose');
  var backdrop = document.getElementById('sidenavBackdrop');
  var dock = document.getElementById('navDock');

  function setStatus(t){ if(statusEl) statusEl.textContent = t || ''; }

  function isOpen(){ return body.classList.contains('sidenav-open'); }

  function setOpen(open){
    if(!nav) return;
    open = !!open;
    body.classList.toggle('sidenav-open', open);
    nav.setAttribute('aria-hidden', open ? 'false' : 'true');
    if(toggle){
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.textContent = '导航';
      toggle.title = open ? '导航已打开' : '打开导航';
    }
    if(dock) dock.hidden = open;
    if(backdrop) backdrop.hidden = !open;
    body.style.overflow = open ? 'hidden' : '';
  }

  setOpen(false);

  if(toggle) toggle.addEventListener('click', function(){ setOpen(true); });
  if(closeBtn) closeBtn.addEventListener('click', function(){ setOpen(false); });
  if(backdrop) backdrop.addEventListener('click', function(){ setOpen(false); });
  window.addEventListener('keydown', function(e){
    if(e.key === 'Escape' && isOpen()) setOpen(false);
  });
  if(nav){
    nav.querySelectorAll('a.sidenav-link').forEach(function(a){
      a.addEventListener('click', function(){ setOpen(false); });
    });
  }

  if(!isApp){
    body.classList.add('static-mode');
    setStatus('静态模式：请通过应用打开');
    return;
  }
  if(!btn || btn.getAttribute('data-bound') === '1') return;
  btn.setAttribute('data-bound', '1');
  btn.addEventListener('click', function(){
    btn.disabled = true;
    setStatus('正在刷新…');
    fetch('/api/refresh', {method:'POST'})
      .then(function(r){ return r.json().catch(function(){ return {}; }); })
      .then(function(j){
        if(j && (j.ok || j.stale)){ location.reload(); return; }
        setStatus('刷新失败：' + ((j && j.error) || '未知错误'));
        btn.disabled = false;
      })
      .catch(function(){ setStatus('刷新失败'); btn.disabled = false; });
  });
})();
"""
