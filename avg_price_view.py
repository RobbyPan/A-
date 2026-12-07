# -*- coding: utf-8 -*-
"""A股平均股价（800005）K线页：日/周/月/季/年切换。"""

from __future__ import annotations

import json

from avg_price import CODE, NAME, PERIOD_LABELS, PERIODS, build_payload
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from render import CSS as MAIN_CSS
from render import esc, fmt


TREND_STYLE = {
    "偏牛": ("#e05252", "#fdecec"),
    "偏熊": ("#0e9f6e", "#e8f7f1"),
    "震荡": ("#d9a21b", "#fff9e6"),
    "数据不足": ("#6b7280", "#f3f4f6"),
}


PAGE_CSS = """
.avg-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:18px}
.avg-head h1{margin:8px 0 8px;font-size:30px;line-height:1.2}
.avg-actions{display:flex;gap:8px;flex-wrap:wrap}
.period-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 12px}
.period-bar .btn.active{background:#111827;color:#fff;border-color:#111827}
.avg-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-bottom:14px}
.avg-kpis .stat{padding:12px 14px}
.chart-box{background:#fff;border:1px solid var(--line);border-radius:14px;padding:8px 8px 4px;box-shadow:0 1px 2px rgba(16,24,40,.03)}
.chart-hint{font-size:11px;color:#9ca3af;padding:4px 8px 0}
#avgChart{width:100%;height:520px}
.trend-badge{display:inline-flex;align-items:center;border-radius:999px;padding:4px 10px;font-size:12px;font-weight:800;border:1px solid transparent}
.error-box{margin:0 0 12px;padding:12px 14px;border-radius:10px;background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:13px;line-height:1.7}
.rule-box{font-size:12.5px;line-height:1.8;color:#4b5563}
.rule-box code{background:#f3f4f6;padding:1px 6px;border-radius:5px;font-size:12px}
@media (max-width:720px){
  .avg-head{flex-direction:column}
  #avgChart{height:420px}
}
"""


PAGE_JS = r"""
(function(){
  var state = window.__AVG_BOOT__ || {};
  var chart = null;

  function trendColor(trend){
    if(trend === '偏牛') return '#e05252';
    if(trend === '偏熊') return '#0e9f6e';
    if(trend === '震荡') return '#d9a21b';
    return '#6b7280';
  }

  function setText(id, text){
    var el = document.getElementById(id);
    if(el) el.textContent = text == null || text === '' ? '—' : String(text);
  }

  function fmtNum(v, digits, suffix){
    if(v == null || v === '') return '—';
    var n = Number(v);
    if(isNaN(n)) return '—';
    return n.toFixed(digits) + (suffix || '');
  }

  function renderSummary(s){
    if(!s) return;
    setText('kpiClose', fmtNum(s.close, 2));
    var chg = s.change_pct;
    var chgEl = document.getElementById('kpiChg');
    if(chgEl){
      chgEl.textContent = chg == null ? '—' : ((chg > 0 ? '+' : '') + Number(chg).toFixed(2) + '%');
      chgEl.className = 'stat-value ' + (chg > 0 ? 'up' : (chg < 0 ? 'down' : 'flat'));
    }
    setText('kpiYoy', s.yoy_pct == null ? '—' : ((s.yoy_pct > 0 ? '+' : '') + Number(s.yoy_pct).toFixed(2) + '%'));
    setText('kpiPct', fmtNum(s.pct, 1, '%'));
    setText('kpiRange', (s.start || '—') + ' ~ ' + (s.end || '—'));
    setText('kpiBars', s.bars != null ? (s.bars + ' 根') : '—');
    var maLabel = (s.ma_short_n == null || s.ma_mid_n == null || s.ma_long_n == null)
      ? '均线'
      : ('MA' + s.ma_short_n + '/' + s.ma_mid_n + '/' + s.ma_long_n);
    setText('kpiMa', maLabel);
    setText('kpiMaVal', [s.ma_short, s.ma_mid, s.ma_long].map(function(x){return x == null ? '—' : Number(x).toFixed(2);}).join(' / '));

    var badge = document.getElementById('trendBadge');
    if(badge){
      badge.textContent = s.trend || '数据不足';
      badge.style.color = trendColor(s.trend);
      badge.style.background = trendColor(s.trend) + '14';
      badge.style.borderColor = trendColor(s.trend) + '44';
    }
    setText('asofDate', s.date || '—');
    setText('periodLabel', s.period_label || '');
  }

  function buildOption(payload){
    var dates = payload.dates || [];
    var ohlc = payload.ohlc || [];
    var volumes = payload.volumes || [];
    var ma = payload.ma || {};
    var ns = payload.ma_ns || [];
    var maColors = ['#f59e0b', '#6366f1', '#ef4444'];
    var series = [{
      name: 'K线',
      type: 'candlestick',
      data: ohlc,
      itemStyle: {
        color: '#e05252',
        color0: '#0e9f6e',
        borderColor: '#e05252',
        borderColor0: '#0e9f6e'
      }
    }];
    ns.forEach(function(n, i){
      series.push({
        name: 'MA' + n,
        type: 'line',
        data: ma[String(n)] || [],
        showSymbol: false,
        smooth: false,
        lineStyle: {width: 1.4, color: maColors[i] || '#64748b'},
        xAxisIndex: 0,
        yAxisIndex: 0
      });
    });
    series.push({
      name: '成交量',
      type: 'bar',
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: volumes,
      itemStyle: {
        color: function(p){
          var row = ohlc[p.dataIndex] || [];
          return (row[1] >= row[0]) ? 'rgba(224,82,82,0.45)' : 'rgba(14,159,110,0.45)';
        }
      }
    });

    var start = dates.length > 320 ? Math.round((1 - 320 / dates.length) * 100) : 0;
    return {
      animation: false,
      legend: {top: 4, data: ['K线'].concat(ns.map(function(n){return 'MA'+n;}))},
      axisPointer: {link: [{xAxisIndex: [0, 1]}]},
      grid: [
        {left: 56, right: 18, top: 42, height: '58%'},
        {left: 56, right: 18, top: '74%', height: '14%'}
      ],
      xAxis: [
        {type: 'category', data: dates, boundaryGap: true, axisLine: {lineStyle: {color: '#e5e7eb'}}, axisLabel: {show: false}, min: 'dataMin', max: 'dataMax'},
        {type: 'category', gridIndex: 1, data: dates, boundaryGap: true, axisLabel: {color: '#6b7280', hideOverlap: true}, axisLine: {lineStyle: {color: '#e5e7eb'}}, min: 'dataMin', max: 'dataMax'}
      ],
      yAxis: [
        {scale: true, axisLabel: {color: '#9ca3af'}, splitLine: {lineStyle: {color: '#f1f5f9'}}},
        {scale: true, gridIndex: 1, axisLabel: {show: false}, splitLine: {show: false}}
      ],
      dataZoom: [
        {type: 'inside', xAxisIndex: [0, 1], start: start, end: 100},
        {type: 'slider', xAxisIndex: [0, 1], start: start, end: 100, bottom: 8, height: 22, borderColor: '#e5e7eb', fillerColor: 'rgba(37,99,235,0.12)', handleStyle: {color: '#2563eb'}, textStyle: {color: '#6b7280', fontSize: 10}}
      ],
      series: series
    };
  }

  // Fix tooltip: ECharts needs formatter not conf
  function withTooltip(option, payload){
    option.tooltip = {
      trigger: 'axis',
      axisPointer: {type: 'cross'},
      formatter: function(params){
        if(!params || !params.length) return '';
        var idx = params[0].dataIndex;
        var date = (payload.dates || [])[idx] || '';
        var row = (payload.ohlc || [])[idx] || [];
        var lines = [date];
        if(row.length >= 4){
          lines.push('开 ' + row[0] + '　收 ' + row[1]);
          lines.push('低 ' + row[2] + '　高 ' + row[3]);
        }
        params.forEach(function(p){
          if(p.seriesType === 'line' && p.data != null){
            lines.push(p.seriesName + ' ' + Number(p.data).toFixed(2));
          }
          if(p.seriesType === 'bar' && p.data != null){
            lines.push('量 ' + Number(p.data).toLocaleString());
          }
        });
        return lines.join('<br/>');
      }
    };
    return option;
  }

  function draw(payload){
    state = payload || state;
    renderSummary(state.summary);
    var status = document.getElementById('sourceStatus');
    if(status){
      status.textContent = state.source_status === 'cache'
        ? ('缓存数据' + (state.source_error ? '（' + state.source_error + '）' : ''))
        : ('实时抓取 · 生成于 ' + (state.generated_at || ''));
    }
    document.querySelectorAll('.period-btn').forEach(function(btn){
      btn.classList.toggle('active', btn.getAttribute('data-period') === state.period);
    });
    if(typeof echarts === 'undefined'){
      setText('chartHint', '图表库未加载，请确认 /static/echarts.min.js 可用');
      return;
    }
    var el = document.getElementById('avgChart');
    if(!el) return;
    if(!chart) chart = echarts.init(el);
    chart.setOption(withTooltip(buildOption(state), state), true);
  }

  function load(period, force){
    var hint = document.getElementById('chartHint');
    if(hint) hint.textContent = '加载中…';
    var url = '/api/avg-price?period=' + encodeURIComponent(period || 'day');
    if(force) url += '&refresh=1';
    fetch(url, {cache: 'no-store'}).then(function(r){ return r.json(); }).then(function(j){
      if(!j.ok){
        if(hint) hint.textContent = '加载失败：' + (j.error || '未知错误');
        return;
      }
      if(hint) hint.textContent = '滚轮缩放 · 拖拽平移 · 底部滑块选区间 · A股习惯红涨绿跌';
      draw(j.data);
    }).catch(function(e){
      if(hint) hint.textContent = '加载失败，请确认应用正在运行';
    });
  }

  document.querySelectorAll('.period-btn').forEach(function(btn){
    btn.addEventListener('click', function(){
      load(btn.getAttribute('data-period'), false);
    });
  });
  var refreshBtn = document.getElementById('btnAvgRefresh');
  if(refreshBtn){
    refreshBtn.addEventListener('click', function(){
      refreshBtn.disabled = true;
      if(hint) hint.textContent = '正在统一更新全量数据…';
      fetch('/api/refresh', {method: 'POST'}).finally(function(){ location.reload(); });
    });
  }
  window.addEventListener('resize', function(){ if(chart) chart.resize(); });
  draw(state);
})();
"""


def render_avg_price_page(period: str = "day") -> str:
    period = period if period in PERIODS else "day"
    try:
        payload = build_payload(period=period, force=False)
        error = ""
    except Exception as exc:  # noqa: BLE001
        payload = {
            "code": CODE,
            "name": NAME,
            "period": period,
            "period_label": PERIOD_LABELS.get(period, period),
            "dates": [],
            "ohlc": [],
            "volumes": [],
            "ma": {},
            "ma_ns": [],
            "summary": {
                "trend": "数据不足",
                "period_label": PERIOD_LABELS.get(period, period),
            },
            "source_status": "error",
            "source_error": str(exc),
            "generated_at": "",
            "periods": [{"key": k, "label": PERIOD_LABELS[k]} for k in PERIODS],
        }
        error = str(exc)

    summary = payload.get("summary") or {}
    trend = summary.get("trend") or "数据不足"
    t_color, t_bg = TREND_STYLE.get(trend, TREND_STYLE["数据不足"])
    period_btns = "".join(
        f'<button type="button" class="btn period-btn'
        f'{" active" if p["key"] == payload.get("period") else ""}" '
        f'data-period="{esc(p["key"])}">{esc(p["label"])}</button>'
        for p in payload.get("periods") or [{"key": k, "label": PERIOD_LABELS[k]} for k in PERIODS]
    )
    err_html = (
        f'<div class="error-box">{esc(error)}。请在首页点「刷新数据」，或等待交易日 17:30 后的统一更新。</div>'
        if error else ""
    )
    boot = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{esc(NAME)} · {esc(CODE)}</title>
<style>{MAIN_CSS}{PAGE_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="avg-head">
    <div>
      <div class="kicker">趋势参考 · 东方财富 {esc(CODE)}</div>
      <h1>{esc(NAME)}</h1>
      <p class="sub">用全市场平均股价观察牛熊冷热：价格相对中长期均线的位置，往往比单一宽基点位更“接地气”。
      支持日 / 周 / 月 / 季 / 年 K 切换与{tip("ma")}叠加；趋势标签为规则分箱，仅供研究。</p>
    </div>
    <div class="avg-actions">
      <button class="btn primary" id="btnAvgRefresh" type="button">刷新数据</button>
      <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/fed">美联储</a>
      <a class="btn" href="/ratios">比值监测</a>
    </div>
  </header>

  {err_html}

  <div class="period-bar">
    <span class="muted" style="font-weight:700">周期</span>
    {period_btns}
    <span class="trend-badge" id="trendBadge" style="color:{t_color};background:{t_bg};border-color:{t_color}44">{esc(trend)}</span>
    <span class="muted" id="sourceStatus"></span>
  </div>

  <section class="avg-kpis">
    <div class="stat">
      <div class="stat-label">最新收盘</div>
      <div class="stat-value" id="kpiClose">{fmt(summary.get("close"), 2)}</div>
      <div class="stat-sub">数据日 <span id="asofDate">{esc(summary.get("date") or "—")}</span> · <span id="periodLabel">{esc(summary.get("period_label") or "")}</span></div>
    </div>
    <div class="stat">
      <div class="stat-label">较上一根</div>
      <div class="stat-value" id="kpiChg">{fmt(summary.get("change_pct"), 2, "%")}</div>
      <div class="stat-sub">红涨绿跌</div>
    </div>
    <div class="stat">
      <div class="stat-label">近一年涨跌</div>
      <div class="stat-value" id="kpiYoy">{fmt(summary.get("yoy_pct"), 2, "%")}</div>
      <div class="stat-sub">相对约 1 年前收盘</div>
    </div>
    <div class="stat">
      <div class="stat-label">历史分位</div>
      <div class="stat-value" id="kpiPct">{fmt(summary.get("pct"), 1, "%")}</div>
      <div class="stat-sub">当前价在全样本中的位置</div>
    </div>
    <div class="stat">
      <div class="stat-label" id="kpiMa">均线</div>
      <div class="stat-value" style="font-size:16px" id="kpiMaVal">—</div>
      <div class="stat-sub">短 / 中 / 长</div>
    </div>
    <div class="stat">
      <div class="stat-label">样本</div>
      <div class="stat-value" style="font-size:18px" id="kpiBars">{summary.get("bars") or "—"}</div>
      <div class="stat-sub" id="kpiRange">{esc(summary.get("start") or "—")} ~ {esc(summary.get("end") or "—")}</div>
    </div>
  </section>

  <section class="chart-box">
    <div class="chart-hint" id="chartHint">滚轮缩放 · 拖拽平移 · 底部滑块选区间 · A股习惯红涨绿跌</div>
    <div id="avgChart"></div>
  </section>

  <section class="panel" style="margin-top:16px">
    <div class="panel-head"><h2>怎么读</h2></div>
    <div class="rule-box">
      <p><b>指标含义：</b>{esc(NAME)}（{esc(CODE)}）反映 A 股整体“平均股价”水平，常被用来观察市场赚钱效应与牛熊温度，比单看上证点位更贴近中位个股体感。</p>
      <p><b>趋势标签：</b>收盘价同时高于中、长期均线 → <code>偏牛</code>；同时低于 → <code>偏熊</code>；其余 → <code>震荡</code>。
      日K 默认均线为 MA20 / 60 / 120；周K 为 10 / 30 / 60；月K 为 6 / 12 / 24；季K 为 4 / 8 / 16；年K 为 3 / 5 / 10。</p>
      <p><b>周期：</b>日K 直接取自东方财富；周/月/季/年由日K 本地聚合（开=首根开，高=最高，低=最低，收=末根收）。</p>
      <p><b>注意：</b>趋势标签是均线规则分箱，不是预测；平均股价口径随样本股变化，极端行情或停牌潮时可能失真。仅供研究记录，不构成投资建议。</p>
    </div>
  </section>
</div>
{tips_modal_html()}
<script>window.__AVG_BOOT__ = {boot};</script>
<script>{TIPS_JS}</script>
<script>{PAGE_JS}</script>
</body>
</html>
"""
