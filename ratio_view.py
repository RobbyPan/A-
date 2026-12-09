# -*- coding: utf-8 -*-
"""创业板/中证红利比值模块（嵌入首页）。"""

from __future__ import annotations

import html
import json

from config import OUT_DIR
from glossary import tip


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt(value, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return esc(value)

SIGNAL_STYLE = {
    "a": ("#047857", "#ecfdf5"),
    "b": ("#c2410c", "#fff7ed"),
    "mid": ("#475569", "#f1f5f9"),
}


def _chart(pair: dict) -> str:
    series = pair.get("series") or []
    if len(series) < 2:
        return '<div class="empty">暂无足够的比值历史。</div>'
    key = esc(pair.get("key") or "pair")
    payload = {
        "dates": [s["date"] for s in series],
        "values": [s["ratio"] for s in series],
        "low": pair.get("fixed_low"),
        "high": pair.get("fixed_high"),
        "name": pair.get("name") or "",
    }
    raw = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""
    <div class="ratio-chart-wrap">
      <div class="ratio-chart-toolbar">
        <span class="ratio-chart-hint">滚轮缩放 · 拖拽平移 · 底部滑块选区间</span>
        <span class="ratio-chart-btns">
          <button type="button" class="btn chart-zoom" data-chart="{key}" data-range="2y">近2年</button>
          <button type="button" class="btn chart-zoom" data-chart="{key}" data-range="5y">近5年</button>
          <button type="button" class="btn chart-zoom" data-chart="{key}" data-range="all">全部</button>
        </span>
      </div>
      <div class="ratio-chart" id="ratio-chart-{key}" data-key="{key}"></div>
      <script type="application/json" id="ratio-data-{key}">{raw}</script>
    </div>
    """


def _stats_table(pair: dict) -> str:
    rows = []
    for h in (20, 60, 120):
        stats = {s["side"]: s for s in pair["stats"].get(str(h), [])}
        low = stats.get("low", {})
        high = stats.get("high", {})

        def cell(s, favorable_positive):
            if not s.get("n"):
                return '<td colspan="4" class="muted">样本 0</td>'
            mean = s.get("mean_rel")
            color = "#0e9f6e" if (mean or 0) * (1 if favorable_positive else -1) > 0 else "#e05252"
            ci = f'{s.get("ci_low")}%–{s.get("ci_high")}%' if s.get("ci_low") is not None else "—"
            return (
                f'<td>{s["n"]}</td>'
                f'<td style="color:{color}"><b>{fmt(mean, 2, "%")}</b></td>'
                f'<td>{fmt(s.get("win"), 1, "%")}</td>'
                f'<td class="muted">{ci}</td>'
            )

        rows.append(
            f"<tr><td><b>{h}日</b></td>{cell(low, True)}{cell(high, False)}</tr>"
        )
    return "".join(rows)


def _rolling_text(pair: dict) -> str:
    parts = []
    for h in (20, 60, 120):
        block = pair.get("rolling", {}).get(str(h), {})
        low = block.get("low", {})
        high = block.get("high", {})
        parts.append(
            f"{h}日：低分位 {low.get('n', 0)} 次 / 胜率 {fmt(low.get('win'), 1, '%')}；"
            f"高分位 {high.get('n', 0)} 次 / 胜率 {fmt(high.get('win'), 1, '%')}"
        )
    return "　｜　".join(parts)


def _pair_card(pair: dict) -> str:
    side = pair.get("signal_side", "mid")
    color, bg = SIGNAL_STYLE.get(side, SIGNAL_STYLE["mid"])
    fixed_low = pair.get("fixed_low")
    fixed_high = pair.get("fixed_high")
    roll_low = pair.get("roll_low")
    roll_high = pair.get("roll_high")
    history_note = pair.get("history_note") or ""
    note = pair.get("note") or ""
    return f"""
    <section class="panel pair-panel" id="ratio">
      <div class="pair-head">
        <div>
          <div class="pair-title">{esc(pair["name"])} <span class="theme">{esc(pair["theme"])}</span></div>
          <div class="pair-sub">{esc(pair["a"]["name"])} {fmt(pair.get("a_value"), 2)} ÷ {esc(pair["b"]["name"])} {fmt(pair.get("b_value"), 2)}</div>
        </div>
        <span class="signal-badge" style="color:{color};background:{bg};border-color:{color}44">{esc(pair["signal"])}</span>
      </div>

      <div class="pair-kpis">
        <div><span>{tip("ratio", "当前比值")}</span><b>{fmt(pair.get("ratio"), 4)}</b></div>
        <div><span>{tip("ratio_pct")}</span><b>{fmt(pair.get("pct"), 1, "%")}</b></div>
        <div><span>{tip("z3")}</span><b>{fmt(pair.get("z3"), 2)}</b></div>
        <div><span>{tip("drift", "对数趋势")}</span><b>{fmt(pair.get("drift"), 2, "%/年")}</b></div>
        <div><span>{tip("fixed_th")}</span><b>{fmt(fixed_low, 3)} / {fmt(fixed_high, 3)}</b></div>
        <div><span>{tip("roll_th")}</span><b>{fmt(roll_low, 3)} / {fmt(roll_high, 3)}</b></div>
      </div>

      {_chart(pair)}

      <div class="stats-wrap">
        <table class="ratio-table">
          <thead>
            <tr>
              <th rowspan="2">周期</th>
              <th colspan="4">{tip("signal", "低比值信号")}（关注 {esc(pair["a"]["name"])}）</th>
              <th colspan="4">{tip("signal", "高比值信号")}（关注 {esc(pair["b"]["name"])}）</th>
            </tr>
            <tr>
              <th>样本</th><th>{tip("rel_ret", "平均相对收益")}</th><th>{tip("winrate")}</th><th>{tip("ci")}</th>
              <th>样本</th><th>{tip("rel_ret", "平均相对收益")}</th><th>{tip("winrate")}</th><th>{tip("ci")}</th>
            </tr>
          </thead>
          <tbody>{_stats_table(pair)}</tbody>
        </table>
      </div>

      <div class="pair-foot">
        <span>阈值口径：{esc(pair.get("threshold_source"))}；样本为阈值穿越事件，避免重叠样本。</span>
        <span>{esc(history_note)}</span>
      </div>
      <div class="pair-note">滚动3年分位信号：{_rolling_text(pair)}</div>
      <div class="pair-note">{esc(note)}</div>
    </section>
    """


RATIO_CSS = """
.pair-panel{margin:14px 0}
.pair-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:12px}
.pair-title{font-size:18px;font-weight:800;letter-spacing:-.01em}
.pair-title .theme{
  font-size:11px;font-weight:700;color:var(--blue);background:var(--blue-soft);
  border:1px solid #dbe7ff;border-radius:999px;padding:3px 8px;margin-left:8px;vertical-align:2px
}
.pair-sub{font-size:12.5px;color:var(--muted);margin-top:6px;line-height:1.5}
.signal-badge{
  font-size:12px;font-weight:800;border:1px solid transparent;border-radius:999px;
  padding:5px 11px;white-space:nowrap
}
.pair-kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:10px 0 14px}
.pair-kpis div{
  background:linear-gradient(180deg,#fbfcfe 0%,#f5f7fa 100%);
  border:1px solid #e8edf3;border-radius:10px;padding:9px 11px
}
.pair-kpis span{display:block;font-size:10.5px;color:#64748b;font-weight:650}
.pair-kpis b{display:block;font-size:16px;margin-top:4px;font-variant-numeric:tabular-nums;letter-spacing:-.01em;color:#0f172a}
.ratio-chart-wrap{
  margin:4px 0 10px;border:1px solid var(--line);border-radius:var(--radius-md);
  background:#fff;overflow:hidden;box-shadow:var(--shadow-sm)
}
.ratio-chart-toolbar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:10px 12px 0}
.ratio-chart-hint{font-size:11px;color:#94a3b8}
.ratio-chart-btns{display:inline-flex;gap:6px;flex-wrap:wrap;padding:2px;border-radius:10px;background:#f1f5f9}
.ratio-chart-btns .btn{
  height:26px;padding:0 10px;font-size:11px;border:0;box-shadow:none;background:transparent;color:#64748b
}
.ratio-chart-btns .btn:hover{background:rgba(255,255,255,.8);color:#0f172a}
.ratio-chart-btns .btn.active{background:#fff;color:#0f172a;box-shadow:0 1px 2px rgba(15,23,42,.06)}
.ratio-chart{width:100%;height:300px}
.stats-wrap{overflow-x:auto;margin-top:10px}
.ratio-table{width:100%;border-collapse:collapse;font-size:11.5px;min-width:760px}
.ratio-table th,.ratio-table td{padding:8px 9px;border-bottom:1px solid #eef1f5;text-align:right;white-space:nowrap}
.ratio-table th{background:#f8fafc;color:#64748b;font-size:10.5px;font-weight:700}
.ratio-table th:first-child,.ratio-table td:first-child{text-align:left}
.pair-foot{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:10.5px;color:#94a3b8;margin-top:8px}
.pair-note{font-size:11.5px;color:var(--muted);line-height:1.7;margin-top:4px}
.empty{padding:26px;text-align:center;color:#94a3b8;font-size:13px}
@media (max-width:900px){
  .pair-kpis{grid-template-columns:repeat(3,1fr)}
}
@media (max-width:600px){
  .pair-kpis{grid-template-columns:repeat(2,1fr)}
  .ratio-chart{height:260px}
}
"""


RATIO_CHART_JS = r"""
(function(){
  var charts = {};

  function yearsToStart(dates, years){
    if(!dates.length) return 0;
    if(!years) return 0;
    var end = new Date(dates[dates.length - 1] + 'T00:00:00');
    var cut = new Date(end.getTime());
    cut.setFullYear(cut.getFullYear() - years);
    var cutStr = cut.toISOString().slice(0, 10);
    for(var i = 0; i < dates.length; i++){
      if(dates[i] >= cutStr) return (i / Math.max(dates.length - 1, 1)) * 100;
    }
    return 0;
  }

  function buildOption(payload, startPct){
    var markLineData = [];
    if(payload.low != null){
      markLineData.push({
        yAxis: payload.low,
        name: '低',
        lineStyle: {color:'#0e9f6e', type:'dashed', width:1.2},
        label: {formatter:'低 {c}', color:'#0e9f6e', position:'insideStartTop'}
      });
    }
    if(payload.high != null){
      markLineData.push({
        yAxis: payload.high,
        name: '高',
        lineStyle: {color:'#d97706', type:'dashed', width:1.2},
        label: {formatter:'高 {c}', color:'#d97706', position:'insideStartTop'}
      });
    }
    return {
      animation: false,
      grid: {left: 56, right: 18, top: 28, bottom: 68},
      tooltip: {
        trigger: 'axis',
        valueFormatter: function(v){ return v == null ? '—' : Number(v).toFixed(4); }
      },
      xAxis: {
        type: 'category',
        data: payload.dates,
        boundaryGap: false,
        axisLabel: {color:'#6b7280', hideOverlap: true},
        axisLine: {lineStyle: {color:'#e5e7eb'}}
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: {color:'#9ca3af', formatter: function(v){ return Number(v).toFixed(2); }},
        splitLine: {lineStyle: {color:'#f1f5f9'}}
      },
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: 0,
          start: startPct,
          end: 100,
          zoomOnMouseWheel: true,
          moveOnMouseMove: true,
          moveOnMouseWheel: false,
          preventDefaultMouseMove: true
        },
        {
          type: 'slider',
          xAxisIndex: 0,
          start: startPct,
          end: 100,
          height: 22,
          bottom: 10,
          borderColor: '#e5e7eb',
          fillerColor: 'rgba(37,99,235,0.12)',
          handleStyle: {color:'#2563eb'},
          textStyle: {color:'#6b7280', fontSize: 10}
        }
      ],
      series: [{
        type: 'line',
        name: payload.name || '比值',
        data: payload.values,
        showSymbol: false,
        sampling: 'lttb',
        lineStyle: {width: 2, color: '#2563eb'},
        areaStyle: {color: 'rgba(37,99,235,0.08)'},
        markLine: markLineData.length ? {
          symbol: 'none',
          silent: true,
          data: markLineData
        } : undefined,
        markPoint: {
          symbol: 'circle',
          symbolSize: 8,
          data: [{
            coord: [payload.dates[payload.dates.length - 1], payload.values[payload.values.length - 1]],
            itemStyle: {color:'#2563eb', borderColor:'#fff', borderWidth:1.5}
          }],
          label: {show: false}
        }
      }]
    };
  }

  function setRange(key, range){
    var chart = charts[key];
    var payload = chart && chart.__payload;
    if(!chart || !payload) return;
    var start = 0;
    if(range === '2y') start = yearsToStart(payload.dates, 2);
    else if(range === '5y') start = yearsToStart(payload.dates, 5);
    chart.dispatchAction({type:'dataZoom', start: start, end: 100});
  }

  function init(){
    if(typeof echarts === 'undefined'){
      document.querySelectorAll('.ratio-chart-hint').forEach(function(el){
        el.textContent = '图表库未加载，请确认 /static/echarts.min.js 可用';
      });
      return;
    }
    document.querySelectorAll('.ratio-chart').forEach(function(el){
      var key = el.getAttribute('data-key');
      var raw = document.getElementById('ratio-data-' + key);
      if(!raw) return;
      var payload = JSON.parse(raw.textContent);
      var start = yearsToStart(payload.dates, 2);
      var chart = (window.AShareChart
        ? AShareChart.init(el, {renderer: 'canvas'})
        : echarts.init(el, 'ashare', {renderer: 'canvas'}));
      chart.__payload = payload;
      chart.setOption(buildOption(payload, start));
      charts[key] = chart;
    });
    document.querySelectorAll('.chart-zoom').forEach(function(btn){
      btn.addEventListener('click', function(){
        setRange(btn.getAttribute('data-chart'), btn.getAttribute('data-range'));
        document.querySelectorAll('.chart-zoom[data-chart="'+btn.getAttribute('data-chart')+'"]').forEach(function(b){
          b.classList.toggle('active', b === btn);
        });
      });
    });
    document.querySelectorAll('.chart-zoom[data-range="2y"]').forEach(function(b){ b.classList.add('active'); });
    window.addEventListener('resize', function(){
      Object.keys(charts).forEach(function(k){ charts[k].resize(); });
    });
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
"""


def load_cyb_dividend_pair() -> dict | None:
    path = OUT_DIR / "ratios.json"
    if not path.exists():
        return None
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    for p in report.get("pairs") or []:
        if p.get("key") == "cyb_dividend":
            return p
    return None


def render_home_ratio_section() -> str:
    """首页嵌入的创业板/中证红利模块 HTML。"""
    pair = load_cyb_dividend_pair()
    if not pair:
        return (
            '<section class="panel pair-panel" id="ratio">'
            '<div class="pair-head"><div class="pair-title">创业板 / 中证红利 '
            '<span class="theme">成长 vs 红利</span></div></div>'
            '<div class="empty">暂无比值数据。请点「导航 → 刷新数据」，或运行 python update.py。</div>'
            "</section>"
        )
    return _pair_card(pair)
