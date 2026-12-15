# -*- coding: utf-8 -*-
"""历史数据查看与按时间范围清理页面。"""

from __future__ import annotations

import json
import statistics
from datetime import date, timedelta

import store
from config import (
    DEFAULT_MA,
    HISTORY_YEARS,
    INDICES,
    MA_PERIODS,
    STAGE_COLORS,
    TEMP_HIGH,
    TEMP_LOW,
)
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from render import esc, fmt, get_main_css
from topnav import TOPNAV_JS, topnav_html

# 阶段圆点用短 class，避免在 4800+ 行表格里重复内联 style（每行省约 25 字节）。
# 顺序固定，序号变化时同步改 PAGE_CSS 里的 .dot.s*。
_STAGE_ORDER = [s for s in STAGE_COLORS if s != "数据不足"] + ["数据不足"]
_STAGE_CLASS = {name: f"s{i}" for i, name in enumerate(_STAGE_ORDER)}
_DOT_CSS = "".join(
    f".dot.{cls}{{background:{STAGE_COLORS.get(name, '#9ca3af')}}}"
    for name, cls in _STAGE_CLASS.items()
)


def _parse_day(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        return fallback


# 快捷时间范围预设：key -> 年数（None = 全部可用历史）
RANGE_PRESETS: dict[str, int | None] = {
    "1y": 1,
    "3y": 3,
    "5y": 5,
    "10y": 10,
    "all": None,
}
RANGE_LABELS = {
    "1y": "近1年",
    "3y": "近3年",
    "5y": "近5年",
    "10y": "近10年",
    "all": "全部",
}
DEFAULT_RANGE = "1y"


def _resolve_range(
    code: str,
    start: str | None,
    end: str | None,
    rng: str | None = None,
):
    """解析展示区间。

    优先级：显式 start/end（自定义日期）> range 预设 > 默认近 1 年。
    默认只给 1 年，是因为表格按日一行，20 年会有近 5000 行 DOM；
    要看长周期用筛选器切「全部」即可，图表本身用 LTTB 采样不卡。
    """
    avail = store.available_range(code)
    max_day = _parse_day(avail["max_date"], date.today())
    min_day = _parse_day(avail["min_date"], max_day)
    end_day = _parse_day(end, max_day)
    end_day = max(min_day, min(end_day, max_day))

    if start:
        # 自定义开始日期优先
        start_day = _parse_day(start, min_day)
        used_range = ""
    else:
        key = (rng or DEFAULT_RANGE).strip().lower()
        if key not in RANGE_PRESETS:
            key = DEFAULT_RANGE
        years = RANGE_PRESETS[key]
        if years is None:
            start_day = min_day
        else:
            start_day = max(min_day, end_day - timedelta(days=int(365.25 * years)))
        used_range = key

    if start_day > end_day:
        start_day, end_day = end_day, start_day
    # 不超出保留窗口
    floor = end_day - timedelta(days=int(365.25 * HISTORY_YEARS))
    if start_day < floor:
        start_day = floor
    if start_day < min_day:
        start_day = min_day
    return start_day, end_day, min_day, max_day, avail, used_range


def _chart_payload(rows: list[dict]) -> dict:
    """图表数据。数值保留 1 位小数：温度/分位都在 0–100 刻度上，
    1 位精度（0.1）远超像素分辨率，却能让 20 年序列的 JSON 小约 20%。
    表格仍用原始 2 位精度，细节不失真。
    """
    return {
        "dates": [r.get("date") for r in rows],
        "temps": [None if r.get("temp") is None else round(float(r["temp"]), 1) for r in rows],
        "pe_pct": [None if r.get("pe_pct") is None else round(float(r["pe_pct"]), 1) for r in rows],
        "pb_pct": [None if r.get("pb_pct") is None else round(float(r["pb_pct"]), 1) for r in rows],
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
  var chart = (window.AShareChart ? AShareChart.init(el) : echarts.init(el, 'ashare'));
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


def render_history_page(
    code: str,
    start: str | None = None,
    end: str | None = None,
    rng: str | None = None,
) -> str:
    if not any(item["code"] == code for item in INDICES):
        code = next((item["code"] for item in INDICES if item["name"] == "沪深300"), INDICES[0]["code"])

    start_day, end_day, min_day, max_day, avail, used_range = _resolve_range(
        code, start, end, rng
    )
    # 表格：跟随筛选范围（默认近 1 年，避免几千行 DOM）
    rows = store.query_snapshots(code, start_day.isoformat(), end_day.isoformat())
    # 图表：始终展示完整可用历史，长周期轨迹是这个页面的核心价值
    chart_rows = store.query_snapshots(code, min_day.isoformat(), max_day.isoformat())
    name = next((item["name"] for item in INDICES if item["code"] == code), code)

    options = "".join(
        f'<option value="{esc(item["code"])}"{" selected" if item["code"] == code else ""}>'
        f'{esc(item["name"])}</option>'
        for item in INDICES
    )

    avg_temp = statistics.mean([r["temp"] for r in rows if r["temp"] is not None]) if rows else None
    low_days = sum(1 for r in rows if (r.get("temp") or 0) < 30)
    high_days = sum(1 for r in rows if (r.get("temp") or 0) >= 70)

    # 第 5 格：区间内最新一条快照（rows 按日期正序，取末条）
    last_row = rows[-1] if rows else {}
    last_temp = last_row.get("temp")
    last_temp_date = last_row.get("date") or ""
    # 只有区间末正好是全库最新日时，才叫「最新温度」；否则叫「区间末温度」，
    # 避免用户筛了历史区间后把区间末值误读成当前值
    last_is_latest = bool(last_temp_date) and last_temp_date == max_day.isoformat()
    last_label = "最新" if last_is_latest else "区间末"
    if last_temp is None:
        last_zone = "无数据"
        last_temp_color = "#94a3b8"
    elif last_temp < TEMP_LOW:
        last_zone = "低估"
        last_temp_color = "#0e9f6e"
    elif last_temp >= TEMP_HIGH:
        last_zone = "高估"
        last_temp_color = "#e05252"
    else:
        last_zone = "正常"
        last_temp_color = "#111827"

    body_rows = []
    for r in reversed(rows):
        stage = r.get("stage") or "数据不足"
        dot_cls = _STAGE_CLASS.get(stage, _STAGE_CLASS["数据不足"])
        devs = "".join(
            f'<td class="{"down" if (r.get(f"dev{p}") or 0) < 0 else "up"}">{fmt(r.get(f"dev{p}"), 2, "%")}</td>'
            for p in MA_PERIODS
        )
        # 单行拼接：4800+ 行时模板缩进会额外产生约 500KB 无意义空白
        body_rows.append(
            f'<tr><td class="mono">{esc(r["date"])}</td>'
            f'<td><b>{fmt(r.get("temp"), 1)}</b></td>'
            f'<td>{fmt(r.get("pe_pct"), 1, "%")}</td>'
            f'<td>{fmt(r.get("pb_pct"), 1, "%")}</td>'
            f"{devs}"
            f'<td><span class="dot {dot_cls}"></span>{esc(stage)}</td>'
            f'<td class="muted">{esc(r.get("window_label") or "—")}</td></tr>'
        )

    table = "".join(body_rows) if body_rows else (
        '<tr><td colspan="10" class="empty">当前范围没有快照，请先回到首页更新数据。</td></tr>'
    )

    start_val = start_day.isoformat()
    end_val = end_day.isoformat()
    avail_text = (
        f"可用范围：{min_day.isoformat()} 至 {max_day.isoformat()}，共 {avail['count']} 条"
        if avail["count"] else "暂无历史快照"
    )

    # 快捷范围按钮：不带 start/end，让 range 生效；当前选中的高亮
    range_btns = "".join(
        f'<a class="range-btn{" active" if k == used_range else ""}" '
        f'href="/history?code={esc(code)}&amp;range={k}">{esc(RANGE_LABELS[k])}</a>'
        for k in RANGE_PRESETS
    )
    range_note = (
        f"表格按「{RANGE_LABELS[used_range]}」展示"
        if used_range
        else "表格按自定义日期展示"
    )
    row_count = len(rows)
    chart_span = (
        f"{chart_rows[0]['date']} 至 {chart_rows[-1]['date']}"
        if chart_rows else "暂无数据"
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>历史数据 · {esc(name)}</title>
<style>{get_main_css()}{HISTORY_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
<script src="/static/chart-theme.js"></script>
</head>
<body>
{topnav_html("history")}
<div class="wrap">
  <header class="history-head page-head">
    <div>
      <div class="kicker">历史数据</div>
      <h1>{esc(name)} · {tip("temp", "温度")}轨迹</h1>
      <p class="sub">最多保留最近 {HISTORY_YEARS} 年快照；可按时间范围查看和清理。{tip("stage")}默认按 MA{DEFAULT_MA}。点指标旁 ? 可查看解释。</p>
    </div>
    <div class="history-actions">
      <a class="btn" href="/api/history.csv?code={esc(code)}&start={start_val}&end={end_val}">导出 CSV</a>
    </div>
  </header>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>{tip("temp")}曲线</h2>
        <p class="panel-desc">完整展示全部可用历史（{chart_span}，共 {len(chart_rows)} 个交易日），不受下方表格筛选影响。
        滚轮缩放 · 拖拽平移 · 底部滑块选区间；可切换图例显示 PE/PB 分位。</p>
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
        <p class="panel-desc">按日期倒序；{tip("dev")}列为 15 / 30 / 60 / 120 日。点 ? 可看术语解释。
        时间范围<b>只作用于本表格与下方统计</b>，上方温度曲线始终完整。</p>
      </div>
    </div>

    <div class="range-bar">
      <span class="range-label">时间范围</span>
      {range_btns}
      <span class="range-note">{esc(range_note)} · {row_count} 个交易日</span>
    </div>
    <form class="history-form" method="get" action="/history">
      <label>指数 <select name="code" id="codeSel">{options}</select></label>
      <label>开始 <input type="date" name="start" value="{start_val}"/></label>
      <label>结束 <input type="date" name="end" value="{end_val}"/></label>
      <button class="btn primary" type="submit">查看</button>
      <span class="muted">{avail_text}</span>
    </form>
    <p class="range-hint">默认最近 1 年（表格按日一行，20 年会有近 5000 行）。要看更长周期点「全部」或自定义起止日期。</p>

    <section class="kpi-grid history-kpi">
      <div class="stat"><div class="stat-label">区间天数</div><div class="stat-value">{len(rows)}</div><div class="stat-sub">含快照的交易日</div></div>
      <div class="stat"><div class="stat-label">平均{tip("temp")}</div><div class="stat-value">{fmt(avg_temp, 1)}℃</div><div class="stat-sub">{start_val} 至 {end_val}</div></div>
      <div class="stat"><div class="stat-label">{tip("zone", "低估天数")}</div><div class="stat-value" style="color:#0e9f6e">{low_days}</div><div class="stat-sub">温度 &lt; 30</div></div>
      <div class="stat"><div class="stat-label">{tip("zone", "高估天数")}</div><div class="stat-value" style="color:#e05252">{high_days}</div><div class="stat-sub">温度 ≥ 70</div></div>
      <div class="stat"><div class="stat-label">{last_label}{tip("temp")}</div><div class="stat-value" style="color:{last_temp_color}">{fmt(last_temp, 1)}{"℃" if last_temp is not None else ""}</div><div class="stat-sub">{esc(last_temp_date or "—")} · {esc(last_zone)}</div></div>
    </section>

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
<script>window.__HISTORY_CHART__ = {json.dumps(_chart_payload(chart_rows), ensure_ascii=False).replace("</", "<\\/")};</script>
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
<script>{TOPNAV_JS}</script>
</body>
</html>
"""


HISTORY_CSS = """
.history-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:20px}
.history-chart-wrap{border:1px solid var(--line);border-radius:var(--radius-md);background:rgba(255,255,255,.97);overflow:hidden;box-shadow:var(--shadow-sm)}
.history-chart{width:100%;height:420px}
.history-table{min-width:900px}
.history-table th,.history-table td{text-align:right}
.history-table th:first-child,.history-table td:first-child{text-align:left}
.history-table th:nth-child(2),.history-table td:nth-child(2){text-align:right}
.clean-panel{border-color:#f3d6d6}
/* 共享 .kpi-grid 是固定 5 列；本页卡片数可能变化，用 auto-fit 兜底避免留白 */
.kpi-grid.history-kpi{grid-template-columns:repeat(auto-fit,minmax(168px,1fr))}
.range-bar{display:flex;flex-wrap:wrap;align-items:center;gap:7px;margin:0 0 12px}
.range-label{font-size:12px;font-weight:800;color:var(--muted);margin-right:2px}
.range-btn{
  display:inline-flex;align-items:center;justify-content:center;
  min-width:58px;padding:5px 11px;border-radius:999px;
  border:1px solid #e2e8f0;background:#f8fafc;color:#475569;
  font-size:12.5px;font-weight:700;text-decoration:none;
  transition:all .12s;
}
.range-btn:hover{border-color:#93c5fd;background:#f0f7ff;color:#1d4ed8}
.range-btn.active{background:#2563eb;border-color:#2563eb;color:#fff}
.range-btn.active:hover{background:#1d4ed8;color:#fff}
.range-note{font-size:12px;color:#94a3b8;margin-left:4px}
.range-hint{font-size:11.5px;color:#94a3b8;line-height:1.65;margin:8px 0 0}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:middle}
""" + _DOT_CSS + """
@media (max-width:720px){
  .history-chart{height:340px}
}
"""
