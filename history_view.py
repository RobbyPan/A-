# -*- coding: utf-8 -*-
"""历史数据查看与按时间范围清理页面。"""

from __future__ import annotations

import json
import statistics
from datetime import date, timedelta

import store
from config import DEFAULT_MA, HISTORY_YEARS, INDICES, MA_PERIODS, TEMP_HIGH, TEMP_LOW
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from render import CSS as MAIN_CSS
from render import esc, fmt, stage_color


def _parse_day(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        return fallback


def _resolve_range(code: str, start: str | None, end: str | None):
    avail = store.available_range(code)
    max_day = _parse_day(avail["max_date"], date.today())
    min_day = _parse_day(avail["min_date"], max_day)
    end_day = _parse_day(end, max_day)
    end_day = max(min_day, min(end_day, max_day))
    # 默认展示整个可用保留窗口（最多 HISTORY_YEARS 年），便于看长温度轨迹
    start_day = _parse_day(
        start,
        max(min_day, end_day - timedelta(days=int(365.25 * HISTORY_YEARS))),
    )
    if start_day > end_day:
        start_day, end_day = end_day, start_day
    floor = end_day - timedelta(days=int(365.25 * HISTORY_YEARS))
    if start_day < floor:
        start_day = floor
    if start_day < min_day:
        start_day = min_day
    return start_day, end_day, min_day, max_day, avail


def _chart_payload(rows: list[dict]) -> dict:
    return {
        "dates": [r.get("date") for r in rows],
        "temps": [None if r.get("temp") is None else round(float(r["temp"]), 2) for r in rows],
        "pe_pct": [None if r.get("pe_pct") is None else round(float(r["pe_pct"]), 2) for r in rows],
        "pb_pct": [None if r.get("pb_pct") is None else round(float(r["pb_pct"]), 2) for r in rows],
        "stages": [r.get("stage") or "—" for r in rows],
        "temp_low": TEMP_LOW,
        "temp_high": TEMP_HIGH,
    }


CHART_JS = r"""
(function(){
  var payload = window.__HISTORY_CHART__ || {};
  var el = document.getElementById('historyChart');
  if(!el) return;
  if(typeof echarts === 'undefined'){
    el.innerHTML = '<div class="empty">图表库未加载，请确认 /static/echarts.min.js 可用</div>';
    return;
  }
  if(!(payload.dates || []).length){
    el.innerHTML = '<div class="empty">当前范围没有足够的历史快照。</div>';
    return;
  }
  var low = payload.temp_low || 30;
  var high = payload.temp_high || 70;
  var n = payload.dates.length;
  var start = n > 500 ? Math.round((1 - 500 / n) * 100) : 0;
  var chart = echarts.init(el);
  chart.setOption({
    animation: false,
    legend: {
      top: 6,
      data: ['估值温度', 'PE分位', 'PB分位']
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: {type: 'cross'},
      formatter: function(params){
        if(!params || !params.length) return '';
        var idx = params[0].dataIndex;
        var lines = [payload.dates[idx] || ''];
        lines.push('阶段 ' + (payload.stages[idx] || '—'));
        params.forEach(function(p){
          if(p.data == null) return;
          lines.push(p.seriesName + ' ' + Number(p.data).toFixed(1));
        });
        return lines.join('<br/>');
      }
    },
    grid: {left: 52, right: 18, top: 42, bottom: 68},
    xAxis: {
      type: 'category',
      data: payload.dates,
      boundaryGap: false,
      axisLabel: {color: '#6b7280', hideOverlap: true},
      axisLine: {lineStyle: {color: '#e5e7eb'}}
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: {color: '#9ca3af'},
      splitLine: {lineStyle: {color: '#f1f5f9'}},
      axisPointer: {label: {formatter: function(p){ return Number(p.value).toFixed(1); }}}
    },
    dataZoom: [
      {
        type: 'inside',
        start: start,
        end: 100,
        zoomOnMouseWheel: true,
        moveOnMouseMove: true,
        preventDefaultMouseMove: true
      },
      {
        type: 'slider',
        start: start,
        end: 100,
        height: 22,
        bottom: 10,
        borderColor: '#e5e7eb',
        fillerColor: 'rgba(37,99,235,0.12)',
        handleStyle: {color: '#2563eb'},
        textStyle: {color: '#6b7280', fontSize: 10}
      }
    ],
    series: [
      {
        name: '估值温度',
        type: 'line',
        data: payload.temps,
        showSymbol: false,
        sampling: 'lttb',
        lineStyle: {width: 2.2, color: '#2563eb'},
        areaStyle: {color: 'rgba(37,99,235,0.08)'},
        markLine: {
          symbol: 'none',
          silent: true,
          data: [
            {
              yAxis: low,
              label: {formatter: '低估 ' + low, color: '#0e9f6e', position: 'insideStartTop'},
              lineStyle: {color: '#0e9f6e', type: 'dashed', width: 1.2}
            },
            {
              yAxis: high,
              label: {formatter: '高估 ' + high, color: '#e05252', position: 'insideStartTop'},
              lineStyle: {color: '#e05252', type: 'dashed', width: 1.2}
            }
          ]
        },
        markArea: {
          silent: true,
          data: [
            [{yAxis: 0, itemStyle: {color: 'rgba(14,159,110,0.08)'}}, {yAxis: low}],
            [{yAxis: low, itemStyle: {color: 'rgba(217,162,27,0.08)'}}, {yAxis: high}],
            [{yAxis: high, itemStyle: {color: 'rgba(224,82,82,0.08)'}}, {yAxis: 100}]
          ]
        }
      },
      {
        name: 'PE分位',
        type: 'line',
        data: payload.pe_pct,
        showSymbol: false,
        sampling: 'lttb',
        lineStyle: {width: 1.2, color: '#f59e0b', type: 'dashed'},
        itemStyle: {color: '#f59e0b'}
      },
      {
        name: 'PB分位',
        type: 'line',
        data: payload.pb_pct,
        showSymbol: false,
        sampling: 'lttb',
        lineStyle: {width: 1.2, color: '#10b981', type: 'dashed'},
        itemStyle: {color: '#10b981'}
      }
    ]
  });
  window.addEventListener('resize', function(){ chart.resize(); });
})();
"""


def render_history_page(code: str, start: str | None = None, end: str | None = None) -> str:
    if not any(item["code"] == code for item in INDICES):
        code = next((item["code"] for item in INDICES if item["name"] == "沪深300"), INDICES[0]["code"])

    start_day, end_day, min_day, max_day, avail = _resolve_range(code, start, end)
    rows = store.query_snapshots(code, start_day.isoformat(), end_day.isoformat())
    name = next((item["name"] for item in INDICES if item["code"] == code), code)

    options = "".join(
        f'<option value="{esc(item["code"])}"{" selected" if item["code"] == code else ""}>'
        f'{esc(item["name"])}</option>'
        for item in INDICES
    )

    avg_temp = statistics.mean([r["temp"] for r in rows if r["temp"] is not None]) if rows else None
    low_days = sum(1 for r in rows if (r.get("temp") or 0) < 30)
    high_days = sum(1 for r in rows if (r.get("temp") or 0) >= 70)

    body_rows = []
    for r in reversed(rows):
        sch = stage_color(r.get("stage") or "数据不足")
        devs = "".join(
            f'<td class="{"down" if (r.get(f"dev{p}") or 0) < 0 else "up"}">{fmt(r.get(f"dev{p}"), 2, "%")}</td>'
            for p in MA_PERIODS
        )
        body_rows.append(f"""
        <tr>
          <td class="mono">{esc(r["date"])}</td>
          <td><b>{fmt(r.get("temp"), 1)}</b></td>
          <td>{fmt(r.get("pe_pct"), 1, "%")}</td>
          <td>{fmt(r.get("pb_pct"), 1, "%")}</td>
          {devs}
          <td><span class="dot" style="background:{sch}"></span>{esc(r.get("stage") or "—")}</td>
          <td class="muted">{esc(r.get("window_label") or "—")}</td>
        </tr>
        """)

    table = "".join(body_rows) if body_rows else (
        '<tr><td colspan="10" class="empty">当前范围没有快照，请先回到首页更新数据。</td></tr>'
    )

    start_val = start_day.isoformat()
    end_val = end_day.isoformat()
    avail_text = (
        f"可用范围：{min_day.isoformat()} 至 {max_day.isoformat()}，共 {avail['count']} 条"
        if avail["count"] else "暂无历史快照"
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>历史数据 · {esc(name)}</title>
<style>{MAIN_CSS}{HISTORY_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="history-head">
    <div>
      <div class="kicker">历史数据</div>
      <h1>{esc(name)} · {tip("temp", "温度")}轨迹</h1>
      <p class="sub">最多保留最近 {HISTORY_YEARS} 年快照；可按时间范围查看和清理。{tip("stage")}默认按 MA{DEFAULT_MA}。点指标旁 ? 可查看解释。</p>
    </div>
    <div class="history-actions">
      <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/api/history.csv?code={esc(code)}&start={start_val}&end={end_val}">导出 CSV</a>
    </div>
  </header>

  <section class="panel">
    <form class="history-form" method="get" action="/history">
      <label>指数 <select name="code" id="codeSel">{options}</select></label>
      <label>开始 <input type="date" name="start" value="{start_val}"/></label>
      <label>结束 <input type="date" name="end" value="{end_val}"/></label>
      <button class="btn primary" type="submit">查看</button>
      <span class="muted">{avail_text}</span>
    </form>
  </section>

  <section class="kpi-grid">
    <div class="stat"><div class="stat-label">区间天数</div><div class="stat-value">{len(rows)}</div><div class="stat-sub">含快照的交易日</div></div>
    <div class="stat"><div class="stat-label">平均{tip("temp")}</div><div class="stat-value">{fmt(avg_temp, 1)}℃</div><div class="stat-sub">{start_val} 至 {end_val}</div></div>
    <div class="stat"><div class="stat-label">{tip("zone", "低估天数")}</div><div class="stat-value" style="color:#0e9f6e">{low_days}</div><div class="stat-sub">温度 &lt; 30</div></div>
    <div class="stat"><div class="stat-label">{tip("zone", "高估天数")}</div><div class="stat-value" style="color:#e05252">{high_days}</div><div class="stat-sub">温度 ≥ 70</div></div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>{tip("temp")}曲线</h2>
        <p class="panel-desc">滚轮缩放 · 拖拽平移 · 底部滑块选区间；可切换图例显示 PE/PB 分位。</p>
      </div>
    </div>
    <div class="history-chart-wrap">
      <div id="historyChart" class="history-chart"></div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>每日快照</h2>
        <p class="panel-desc">按日期倒序；{tip("dev")}列为 15 / 30 / 60 / 120 日。点 ? 可看术语解释。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table class="history-table">
        <thead>
          <tr>
            <th>日期</th><th>{tip("temp")}</th><th>{tip("pe_pct")}</th><th>{tip("pb_pct")}</th>
            {''.join(f'<th>{tip("dev", f"{p}日")}</th>' for p in MA_PERIODS)}
            <th>{tip("stage")}</th><th>{tip("window")}</th>
          </tr>
        </thead>
        <tbody>{table}</tbody>
      </table>
    </div>
  </section>

  <section class="panel clean-panel">
    <div class="panel-head">
      <div>
        <h2>清理历史数据</h2>
        <p class="panel-desc">删除所选日期范围内的全部指数快照。清理后不会自动补回，除非对应指数的全部快照被清空后再次更新。</p>
      </div>
    </div>
    <form class="history-form" id="cleanForm">
      <label>开始 <input type="date" name="start" value="{start_val}"/></label>
      <label>结束 <input type="date" name="end" value="{end_val}"/></label>
      <button class="btn danger" type="submit">清理该范围</button>
      <span class="muted" id="cleanMsg"></span>
    </form>
  </section>

  <footer>
    <p>历史快照由本程序每日更新时写入 <span class="mono">data/history.db</span>；首次建库会回溯最近 {HISTORY_YEARS} 年。温度分位仍按近十年（或上市以来）窗口计算。</p>
    <p>本页面仅用于研究记录，不构成投资建议。</p>
  </footer>
</div>
{tips_modal_html()}
<script>window.__HISTORY_CHART__ = {json.dumps(_chart_payload(rows), ensure_ascii=False).replace("</", "<\\/")};</script>
<script>
(function(){{
  var sel = document.getElementById('codeSel');
  if(sel) sel.addEventListener('change', function(){{ sel.form.submit(); }});
  var form = document.getElementById('cleanForm');
  if(form){{
    form.addEventListener('submit', function(e){{
      e.preventDefault();
      if(!confirm('确定删除所选范围内的历史快照？此操作不可撤销。')) return;
      var msg = document.getElementById('cleanMsg');
      msg.textContent = '清理中…';
      fetch('/api/cleanup', {{method:'POST', body:new URLSearchParams(new FormData(form))}})
        .then(function(r){{ return r.json(); }})
        .then(function(j){{
          if(j.ok){{ msg.textContent = '已删除 ' + j.deleted + ' 条，正在刷新…'; location.reload(); }}
          else {{ msg.textContent = '清理失败：' + (j.error || '未知错误'); }}
        }})
        .catch(function(){{ msg.textContent = '清理失败，请确认应用正在运行'; }});
    }});
  }}
}})();
</script>
<script>{CHART_JS}</script>
<script>{TIPS_JS}</script>
</body>
</html>
"""


HISTORY_CSS = """
.history-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:20px}
.history-head h1{margin:8px 0 8px;font-size:30px;line-height:1.2}
.history-actions{display:flex;gap:8px;flex-wrap:wrap}
.history-form{display:flex;flex-wrap:wrap;align-items:center;gap:12px;font-size:12.5px;color:#374151}
.history-form label{display:inline-flex;align-items:center;gap:6px;font-weight:700}
.history-form input[type=date]{min-width:132px}
.btn.danger{background:#e05252;border-color:#e05252;color:#fff}
.btn.danger:hover{background:#c94444}
.history-chart-wrap{border:1px solid #eef0f3;border-radius:12px;background:#fff;overflow:hidden}
.history-chart{width:100%;height:420px}
.history-table{min-width:900px}
.history-table th,.history-table td{text-align:right}
.history-table th:first-child,.history-table td:first-child{text-align:left}
.history-table th:nth-child(2),.history-table td:nth-child(2){text-align:right}
.empty{padding:26px;text-align:center;color:#9ca3af;font-size:13px}
.clean-panel{border-color:#f3d6d6}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:middle}
@media (max-width:720px){
  .history-head{flex-direction:column}
  .history-chart{height:340px}
}
"""
