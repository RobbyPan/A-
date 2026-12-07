# -*- coding: utf-8 -*-
"""ETF 流通规模估算页：橙色面积（规模）+ 蓝色折线（累计净申购）。"""

from __future__ import annotations

import json

from etf_scale import DEFAULT_CODE, build_payload, load_payload_cache
from glossary import TIPS_CSS, TIPS_JS, tips_modal_html
from render import CSS as MAIN_CSS
from render import esc, fmt


PAGE_CSS = """
.scale-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:18px}
.scale-head h1{margin:8px 0 8px;font-size:30px;line-height:1.2}
.scale-actions{display:flex;gap:8px;flex-wrap:wrap}
.scale-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-bottom:14px}
.scale-kpis .stat{padding:12px 14px}
.chip-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 12px}
.etf-chip{display:inline-flex;align-items:center;height:30px;padding:0 10px;border-radius:999px;border:1px solid var(--line);background:#fff;font-size:12px;font-weight:700;cursor:pointer}
.etf-chip.active{background:#111827;color:#fff;border-color:#111827}
.chart-box{background:#fff;border:1px solid var(--line);border-radius:14px;padding:8px 8px 4px;box-shadow:0 1px 2px rgba(16,24,40,.03);margin-bottom:14px}
.chart-hint{font-size:11px;color:#9ca3af;padding:4px 8px 0}
#scaleChart{width:100%;height:460px}
.rule-box{font-size:12.5px;line-height:1.8;color:#4b5563}
.scale-table{min-width:720px}
.scale-table th,.scale-table td{text-align:right;font-size:12.5px}
.scale-table th:first-child,.scale-table td:first-child{text-align:left}
.error-box{margin:0 0 12px;padding:12px 14px;border-radius:10px;background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:13px;line-height:1.7}
@media (max-width:720px){
  .scale-head{flex-direction:column}
  #scaleChart{height:360px}
}
"""


PAGE_JS = r"""
(function(){
  var boot = window.__SCALE_BOOT__ || {};
  var state = {code: boot.code || '159915'};
  var chart = null;

  function setText(id, text){
    var el = document.getElementById(id);
    if(el) el.textContent = text == null || text === '' ? '—' : String(text);
  }

  function fmtYi(v){
    if(v == null || isNaN(Number(v))) return '—';
    return Number(v).toFixed(2) + ' 亿';
  }

  function fmtAxisYuan(v){
    var n = Number(v);
    if(!isFinite(n)) return '';
    var m = n / 1e6; // 百万
    if(Math.abs(m) >= 1000) return (m).toLocaleString(undefined,{maximumFractionDigits:0}) + 'M';
    if(Math.abs(m) >= 1) return m.toFixed(0) + 'M';
    return n.toFixed(0);
  }

  function setActive(){
    document.querySelectorAll('.etf-chip').forEach(function(btn){
      btn.classList.toggle('active', btn.getAttribute('data-code') === state.code);
    });
  }

  function renderKpis(s){
    s = s || {};
    setText('kpiScale', fmtYi(s.scale_yi));
    setText('kpiMkt', fmtYi(s.mkt_yi));
    setText('kpiFlow', fmtYi(s.cum_flow_yi));
    setText('kpiShares', s.shares_yi == null ? '—' : Number(s.shares_yi).toFixed(2));
    setText('kpiNav', s.nav == null ? '—' : Number(s.nav).toFixed(4));
    setText('asofText', (s.date || '—') + ' · ' + (s.bars || 0) + ' 日');
  }

  function renderTable(rows){
    var tb = document.getElementById('discBody');
    if(!tb) return;
    rows = rows || [];
    if(!rows.length){
      tb.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#9ca3af">暂无披露记录</td></tr>';
      return;
    }
    tb.innerHTML = rows.map(function(r){
      return '<tr>' +
        '<td class="mono">' + (r.date || '—') + '</td>' +
        '<td>' + (r.subscribe_yi == null ? '—' : Number(r.subscribe_yi).toFixed(2)) + '</td>' +
        '<td>' + (r.redeem_yi == null ? '—' : Number(r.redeem_yi).toFixed(2)) + '</td>' +
        '<td><b>' + (r.shares_yi == null ? '—' : Number(r.shares_yi).toFixed(2)) + '</b></td>' +
        '<td>' + (r.nav_asset_yi == null ? '—' : Number(r.nav_asset_yi).toFixed(2)) + '</td>' +
        '<td>' + (r.nav_chg_pct == null ? '—' : (Number(r.nav_chg_pct).toFixed(2) + '%')) + '</td>' +
      '</tr>';
    }).join('');
  }

  function renderChart(data){
    var el = document.getElementById('scaleChart');
    var hint = document.getElementById('chartHint');
    if(!el || typeof echarts === 'undefined') return;
    var dates = data.dates || [];
    if(!dates.length){
      if(hint) hint.textContent = '暂无规模序列';
      return;
    }
    if(!chart) chart = echarts.init(el);
    var start = dates.length > 220 ? Math.round((1 - 220 / dates.length) * 100) : 0;
    var hasMkt = (data.mkt_yuan || []).some(function(v){ return v != null; });
    chart.setOption({
      animation: false,
      legend: {
        top: 4,
        data: hasMkt
          ? ['流通规模估算', '累计净申购估算', '流通市值估算']
          : ['流通规模估算', '累计净申购估算']
      },
      tooltip: {
        trigger: 'axis',
        formatter: function(params){
          if(!params || !params.length) return '';
          var idx = params[0].dataIndex;
          var lines = [dates[idx]];
          params.forEach(function(p){
            if(p.data == null) return;
            lines.push(p.seriesName + ' ' + (Number(p.data)/1e8).toFixed(2) + ' 亿元');
          });
          if(data.shares_yi && data.shares_yi[idx] != null) lines.push('份额 ' + Number(data.shares_yi[idx]).toFixed(2) + ' 亿份');
          if(data.nav && data.nav[idx] != null) lines.push('净值 ' + Number(data.nav[idx]).toFixed(4) + ' 元');
          return lines.join('<br/>');
        }
      },
      grid: {left: 24, right: 72, top: 42, bottom: 68},
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        axisLabel: {color: '#6b7280', hideOverlap: true},
        axisLine: {lineStyle: {color: '#e5e7eb'}}
      },
      yAxis: {
        type: 'value',
        name: '流通规模累计估算值(元)',
        nameLocation: 'middle',
        nameGap: 52,
        nameRotate: 90,
        nameTextStyle: {color: '#6b7280', fontSize: 11},
        axisLabel: {color: '#9ca3af', formatter: fmtAxisYuan},
        splitLine: {lineStyle: {color: '#f1f5f9'}}
      },
      dataZoom: [
        {type: 'inside', start: start, end: 100},
        {type: 'slider', start: start, end: 100, height: 22, bottom: 10, borderColor: '#e5e7eb', fillerColor: 'rgba(37,99,235,0.12)', handleStyle: {color: '#2563eb'}, textStyle: {color: '#6b7280', fontSize: 10}}
      ],
      series: [
        {
          name: '流通规模估算',
          type: 'line',
          data: data.scale_yuan || [],
          showSymbol: false,
          lineStyle: {width: 1.4, color: '#c2410c'},
          itemStyle: {color: '#c2410c'},
          areaStyle: {color: 'rgba(234,88,12,0.35)'},
          z: 2
        },
        {
          name: '累计净申购估算',
          type: 'line',
          data: data.cum_flow_yuan || [],
          showSymbol: false,
          lineStyle: {width: 2, color: '#1e3a8a'},
          itemStyle: {color: '#1e3a8a'},
          z: 3
        },
        {
          name: '流通市值估算',
          type: 'line',
          data: data.mkt_yuan || [],
          show: hasMkt,
          showSymbol: false,
          lineStyle: {width: 1.2, color: '#64748b', type: 'dashed'},
          itemStyle: {color: '#64748b'},
          z: 1
        }
      ]
    }, true);
    if(hint){
      hint.textContent = (data.generated_at ? ('生成 ' + data.generated_at + ' · ') : '') +
        (data.source_note || '橙色=规模估算，蓝色=累计净申购估算');
    }
  }

  function apply(data){
    boot = data || boot;
    state.code = data.code || state.code;
    setActive();
    var title = document.getElementById('pageTitle');
    if(title) title.textContent = (data.name || '') + ' · 流通规模';
    setText('pageSub', (data.code || '') + (data.index ? (' · ' + data.index) : ''));
    renderKpis(data.summary);
    renderChart(data);
    renderTable(data.disclosures);
  }

  function loadCode(code){
    state.code = code || state.code || '159915';
    setActive();
    setText('chartHint', '加载中…');
    fetch('/api/etf-scale?code=' + encodeURIComponent(state.code), {cache:'no-store'})
      .then(function(r){ return r.json(); })
      .then(function(j){
        if(!j.ok){ setText('chartHint', '加载失败：' + (j.error || '')); return; }
        apply(j.data);
        try{
          var u = new URL(location.href);
          u.searchParams.set('code', state.code);
          history.replaceState(null, '', u.toString());
        }catch(e){}
      })
      .catch(function(){ setText('chartHint', '加载失败，请确认应用正在运行'); });
  }

  document.querySelectorAll('.etf-chip').forEach(function(btn){
    btn.addEventListener('click', function(){ loadCode(btn.getAttribute('data-code')); });
  });
  var btn = document.getElementById('btnScaleRefresh');
  if(btn) btn.addEventListener('click', function(){
    btn.disabled = true;
    setText('chartHint', '正在统一更新…');
    fetch('/api/refresh', {method:'POST'}).finally(function(){ location.reload(); });
  });

  apply(boot);
  window.addEventListener('resize', function(){ if(chart) chart.resize(); });
})();
"""


def render_etf_scale_page(code: str = "") -> str:
    code = str(code or DEFAULT_CODE).zfill(6)
    error = ""
    try:
        payload = build_payload(code=code, force=False)
    except Exception as exc:  # noqa: BLE001
        cached = load_payload_cache() or {}
        payload = cached if cached.get("code") else {
            "code": code,
            "name": code,
            "dates": [],
            "scale_yuan": [],
            "mkt_yuan": [],
            "cum_flow_yuan": [],
            "disclosures": [],
            "summary": {},
            "basket": [],
            "generated_at": "",
            "source_note": "",
        }
        error = str(exc)

    summary = payload.get("summary") or {}
    basket = payload.get("basket") or []
    chips = "".join(
        f'<button type="button" class="etf-chip{" active" if it.get("code") == payload.get("code") else ""}" '
        f'data-code="{esc(it.get("code") or "")}">{esc(it.get("code") or "")} '
        f'{esc((it.get("name") or "")[:8])}</button>'
        for it in basket
    ) or '<span class="muted">暂无观察池</span>'

    disc_rows = "".join(
        f"""<tr>
          <td class="mono">{esc(r.get("date") or "")}</td>
          <td>{fmt(r.get("subscribe_yi"), 2)}</td>
          <td>{fmt(r.get("redeem_yi"), 2)}</td>
          <td><b>{fmt(r.get("shares_yi"), 2)}</b></td>
          <td>{fmt(r.get("nav_asset_yi"), 2)}</td>
          <td>{fmt(r.get("nav_chg_pct"), 2, "%")}</td>
        </tr>"""
        for r in (payload.get("disclosures") or [])
    ) or '<tr><td colspan="6" style="text-align:center;color:#9ca3af">暂无披露记录</td></tr>'

    err_html = (
        f'<div class="error-box">加载失败：{esc(error)}。可点刷新，或先回首页统一更新。</div>'
        if error else ""
    )
    boot = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>ETF流通规模</title>
<style>{MAIN_CSS}{PAGE_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="scale-head">
    <div>
      <div class="kicker">ETF 规模观察 · 估算</div>
      <h1 id="pageTitle">{esc(payload.get("name") or "")} · 流通规模</h1>
      <p class="sub" id="pageSub">{esc(payload.get("code") or "")}</p>
      <p class="sub">复刻「流通规模 + 累计净申购」双序列：橙色面积为规模估算，蓝色折线为累计净申购估算；下方为基金规模变动披露表。</p>
    </div>
    <div class="scale-actions">
      <button class="btn primary" id="btnScaleRefresh" type="button">刷新数据</button>
      <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/fed">美联储</a>
      <a class="btn" href="/guojia-dui">国家队</a>
    </div>
  </header>

  {err_html}

  <div class="chip-row">
    <span class="muted" style="font-weight:700">标的</span>
    {chips}
  </div>

  <section class="scale-kpis">
    <div class="stat">
      <div class="stat-label">规模估算</div>
      <div class="stat-value">{fmt(summary.get("scale_yi"), 2)}<span style="font-size:13px;font-weight:600"> 亿</span></div>
      <div class="stat-sub">份额×单位净值</div>
    </div>
    <div class="stat">
      <div class="stat-label">流通市值估算</div>
      <div class="stat-value">{fmt(summary.get("mkt_yi"), 2)}<span style="font-size:13px;font-weight:600"> 亿</span></div>
      <div class="stat-sub">份额×收盘价</div>
    </div>
    <div class="stat">
      <div class="stat-label">累计净申购估算</div>
      <div class="stat-value">{fmt(summary.get("cum_flow_yi"), 2)}<span style="font-size:13px;font-weight:600"> 亿</span></div>
      <div class="stat-sub">季报申购−赎回累计</div>
    </div>
    <div class="stat">
      <div class="stat-label">期末份额 / 净值</div>
      <div class="stat-value" style="font-size:18px"><span id="kpiShares">{fmt(summary.get("shares_yi"), 2)}</span> / <span id="kpiNav">{fmt(summary.get("nav"), 4)}</span></div>
      <div class="stat-sub" id="asofText">{esc(summary.get("date") or "—")}</div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>流通规模累计估算</h2>
        <p class="panel-desc">右轴单位元，刻度按百万（M）显示；可滚轮缩放。</p>
      </div>
    </div>
    <div class="chart-box">
      <div id="scaleChart"></div>
      <div class="chart-hint" id="chartHint">加载中…</div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>规模变动披露</h2>
        <p class="panel-desc">来源基金 F10「规模变动」；份额单位亿份，净资产单位亿元。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table class="gjd-table scale-table">
        <thead>
          <tr>
            <th>报告期</th><th>期间申购(亿份)</th><th>期间赎回(亿份)</th>
            <th>期末份额(亿份)</th><th>期末净资产(亿)</th><th>净资产变动</th>
          </tr>
        </thead>
        <tbody id="discBody">{disc_rows}</tbody>
      </table>
    </div>
    <div class="rule-box" style="margin-top:12px">
      {esc(payload.get("source_note") or "")}
    </div>
  </section>
</div>
{tips_modal_html()}
<script>window.__SCALE_BOOT__ = {boot};</script>
<script>{TIPS_JS}</script>
<script>{PAGE_JS}</script>
</body>
</html>
"""
