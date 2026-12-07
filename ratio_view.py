# -*- coding: utf-8 -*-
"""比值监测页面。"""

from __future__ import annotations

import json
from pathlib import Path

from config import OUT_DIR
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from render import CSS as MAIN_CSS
from render import esc, fmt

SIGNAL_STYLE = {
    "a": ("#0e9f6e", "#e8f7f1"),
    "b": ("#d97706", "#fff7ed"),
    "mid": ("#6b7280", "#f3f4f6"),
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
    <section class="panel pair-panel">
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


CHART_JS = r"""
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
      var chart = echarts.init(el, null, {renderer: 'canvas'});
      chart.__payload = payload;
      chart.setOption(buildOption(payload, start));
      charts[key] = chart;
    });
    document.querySelectorAll('.chart-zoom').forEach(function(btn){
      btn.addEventListener('click', function(){
        setRange(btn.getAttribute('data-chart'), btn.getAttribute('data-range'));
      });
    });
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


def render_ratio_page() -> str:
    path = OUT_DIR / "ratios.json"
    if not path.exists():
        return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"/>
        <title>比值监测</title><style>{MAIN_CSS}{RATIO_CSS}{TIPS_CSS}</style></head>
        <body><div class="wrap"><header class="history-head"><div><div class="kicker">比值监测</div>
        <h1>暂时没有比值数据</h1><p class="sub">请先回到首页点击“刷新数据”，或运行 python update.py。</p></div>
        <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/fed">美联储</a></header></div>{tips_modal_html()}<script>{TIPS_JS}</script></body></html>"""

    report = json.loads(path.read_text(encoding="utf-8"))
    pairs = report.get("pairs", [])
    as_of = report.get("as_of", "")
    generated = report.get("generated_at", "")

    summary_rows = []
    for p in pairs:
        side = p.get("signal_side", "mid")
        color, bg = SIGNAL_STYLE.get(side, SIGNAL_STYLE["mid"])
        summary_rows.append(f"""
        <tr>
          <td><b>{esc(p["name"])}</b><div class="muted small">{esc(p["theme"])}</div></td>
          <td>{fmt(p.get("ratio"), 4)}</td>
          <td>{fmt(p.get("pct"), 1, "%")}</td>
          <td>{fmt(p.get("z3"), 2)}</td>
          <td>{fmt(p.get("drift"), 2, "%/年")}</td>
          <td><span class="signal-mini" style="color:{color};background:{bg}">{esc(p["signal"])}</span></td>
          <td class="muted">{esc(p.get("history_note") or "—")}</td>
        </tr>
        """)

    cards = "".join(_pair_card(p) for p in pairs)
    errors = report.get("errors") or []
    error_html = (
        '<div class="error-box">部分配对失败：' + "；".join(esc(e) for e in errors) + "</div>"
        if errors else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>比值监测 · 相对强弱</title>
<style>{MAIN_CSS}{RATIO_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="history-head">
    <div>
      <div class="kicker">比值监测</div>
      <h1>宽基指数相对强弱</h1>
      <p class="sub">{tip("ratio")} = A / B，上升表示 A 相对 B 走强。图表支持滚轮缩放与拖拽平移；默认显示近 2 年，可切到近 5 年或全部历史。数据日期 {esc(as_of)}，生成于 {esc(generated)}。</p>
    </div>
    <div class="history-actions">
      <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/fed">美联储</a>
      <a class="btn" href="/api/ratios" target="_blank">查看 JSON</a>
    </div>
  </header>

  {error_html}

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>配对总览</h2>
        <p class="panel-desc">{tip("fixed_th")}优先；没有固定阈值的配对用十年 20% / 80% 分位作为参考阈值。{tip("signal")}同时参考滚动 3 年分位。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table class="summary-table">
        <thead><tr>
          <th>配对</th>
          <th>{tip("ratio", "当前比值")}</th>
          <th>{tip("ratio_pct")}</th>
          <th>{tip("z3")}</th>
          <th>{tip("drift")}</th>
          <th>{tip("signal", "当前信号")}</th>
          <th>历史</th>
        </tr></thead>
        <tbody>{''.join(summary_rows)}</tbody>
      </table>
    </div>
  </section>

  {cards}

  <section class="panel source-panel">
    <div class="panel-head"><h2>数据源说明</h2></div>
    <p class="muted">比值与回测使用韭圈儿 funddb 日频收盘价，样本约十年。回测为阈值穿越事件，未来 20/60/120 个交易日的相对收益；胜率的 95% 置信区间用 Wilson 区间。样本量少时，胜率的不确定性很大，不能把点估计当作稳定概率。</p>
    <p class="muted">东方财富 800005（A股平均股价）已单独做成 <a href="/avg-price">平均股价</a> 页，支持日/周/月/季/年 K 与均线趋势观察。</p>
  </section>

  <footer>
    <p>比值信号只反映相对强弱，不构成投资建议。固定阈值可能因长期趋势漂移而失效，建议结合估值温度、滚动分位与趋势确认。</p>
  </footer>
</div>
{tips_modal_html()}
<script>{TIPS_JS}</script>
<script>{CHART_JS}</script>
</body>
</html>
"""


RATIO_CSS = """
.pair-panel{margin:16px 0}
.pair-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:10px}
.pair-title{font-size:18px;font-weight:800}
.pair-title .theme{font-size:11px;font-weight:700;color:#2563eb;background:#eef4ff;border:1px solid #dbe7ff;border-radius:999px;padding:3px 8px;margin-left:8px;vertical-align:2px}
.pair-sub{font-size:12px;color:#6b7280;margin-top:5px}
.signal-badge{font-size:12px;font-weight:800;border:1px solid transparent;border-radius:999px;padding:5px 10px;white-space:nowrap}
.signal-mini{font-size:11px;font-weight:700;border-radius:999px;padding:3px 7px;white-space:nowrap}
.pair-kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:10px 0 12px}
.pair-kpis div{background:#fafbfc;border:1px solid #f0f1f3;border-radius:9px;padding:7px 9px}
.pair-kpis span{display:block;font-size:10.5px;color:#6b7280}
.pair-kpis b{display:block;font-size:15px;margin-top:2px;font-variant-numeric:tabular-nums}
.ratio-chart-wrap{margin:4px 0 8px;border:1px solid #eef0f3;border-radius:12px;background:#fff;overflow:hidden}
.ratio-chart-toolbar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:8px 10px 0}
.ratio-chart-hint{font-size:11px;color:#9ca3af}
.ratio-chart-btns{display:inline-flex;gap:6px;flex-wrap:wrap}
.ratio-chart-btns .btn{height:26px;padding:0 10px;font-size:11px}
.ratio-chart{width:100%;height:300px}
.stats-wrap{overflow-x:auto;margin-top:10px}
.ratio-table{width:100%;border-collapse:collapse;font-size:11.5px;min-width:760px}
.ratio-table th,.ratio-table td{padding:7px 8px;border-bottom:1px solid #f1f2f4;text-align:right;white-space:nowrap}
.ratio-table th{background:#fafbfc;color:#6b7280;font-size:10.5px;font-weight:700}
.ratio-table th:first-child,.ratio-table td:first-child{text-align:left}
.pair-foot{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:10.5px;color:#9ca3af;margin-top:8px}
.pair-note{font-size:11px;color:#6b7280;line-height:1.7;margin-top:4px}
.summary-table{width:100%;border-collapse:collapse;font-size:12.5px;min-width:850px}
.summary-table th,.summary-table td{padding:9px 10px;border-bottom:1px solid #f1f2f4;text-align:right;white-space:nowrap}
.summary-table th:first-child,.summary-table td:first-child{text-align:left}
.summary-table th{background:#fafbfc;color:#6b7280;font-size:11px}
.small{font-size:10.5px}
.error-box{background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;border-radius:10px;padding:10px 12px;font-size:12px;margin:10px 0}
.source-panel p{font-size:12px;line-height:1.8}
.empty{padding:26px;text-align:center;color:#9ca3af;font-size:13px}
.history-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:20px}
.history-head h1{margin:8px 0 8px;font-size:30px;line-height:1.2}
.history-actions{display:flex;gap:8px;flex-wrap:wrap}
@media (max-width:900px){
  .pair-kpis{grid-template-columns:repeat(3,1fr)}
}
@media (max-width:600px){
  .pair-kpis{grid-template-columns:repeat(2,1fr)}
  .ratio-chart{height:260px}
}
"""
