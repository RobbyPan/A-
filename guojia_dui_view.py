# -*- coding: utf-8 -*-
"""国家队观察页：宽基 ETF 成交额、异常放量标注与篮子整体成交模块。"""

from __future__ import annotations

import json

from glossary import TIPS_CSS, TIPS_JS, tips_modal_html
from guojia_dui import (
    ANOMALY_ALERT,
    ANOMALY_WATCH,
    KLINE_PERIOD_LABELS,
    KLINE_PERIODS,
    LOOKBACK,
    PCT_ALERT,
    PCT_WATCH,
    load_payload_cache,
)
from render import esc, fmt, get_main_css
from topnav import TOPNAV_JS, topnav_html


PAGE_CSS = """
.gjd-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:18px}
.alert-banner-gjd{margin:0 0 14px;padding:14px 16px;border-radius:12px;border:1px solid;box-shadow:var(--shadow-sm)}
.alert-banner-gjd.alert{background:#fef2f2;border-color:#fca5a5;color:#991b1b}
.alert-banner-gjd.watch{background:#fffbeb;border-color:#fcd34d;color:#92400e}
.alert-banner-gjd.ok{background:#ecfdf5;border-color:#6ee7b7;color:#065f46}
.alert-banner-gjd .ab-title{font-size:16px;font-weight:800;line-height:1.4}
.alert-banner-gjd .ab-sub{margin-top:4px;font-size:12.5px;font-weight:650;opacity:.9}
.alert-banner-gjd .ab-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.alert-strip{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.alert-chip{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:6px 12px;font-size:12px;font-weight:700;border:1px solid;cursor:pointer;background:#fff}
button.alert-chip{font:inherit}
.alert-chip.alert{color:#b91c1c;background:#fef2f2;border-color:#fecaca}
.alert-chip.watch{color:#b45309;background:#fffbeb;border-color:#fde68a}
.alert-chip.ok{color:#047857;background:#ecfdf5;border-color:#a7f3d0;cursor:default}
.kline-tools{margin:0 0 10px}
.etf-chip .dot{width:7px;height:7px;border-radius:50%;margin-right:6px;background:#cbd5e1}
.etf-chip.alert .dot{background:#e05252}
.etf-chip.watch .dot{background:#d9a21b}
#etfKlineChart{width:100%;height:460px}
.gjd-table tr.row-alert{box-shadow:inset 4px 0 0 #e05252;background:#fff1f2}
.gjd-table tr.row-watch{box-shadow:inset 4px 0 0 #d9a21b;background:#fffbeb}
.gjd-table tr.selected{outline:2px solid #1d4ed8;outline-offset:-2px}
.gjd-table tbody tr{cursor:pointer}
.tag{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700}
.tag.core{background:#eef2ff;color:#3730a3}
.tag.alert{background:#fef2f2;color:#b91c1c}
.tag.watch{background:#fffbeb;color:#b45309}
.tag.normal{background:#f3f4f6;color:#6b7280}
.tag.low{background:#ecfdf5;color:#047857}
.tag.unknown{background:#f3f4f6;color:#9ca3af}
.gjd-table{min-width:980px}
.gjd-table th,.gjd-table td{text-align:right;font-size:12.5px}
.gjd-table th:nth-child(1),.gjd-table td:nth-child(1),
.gjd-table th:nth-child(2),.gjd-table td:nth-child(2),
.gjd-table th:nth-child(3),.gjd-table td:nth-child(3),
.gjd-table th:nth-child(4),.gjd-table td:nth-child(4){text-align:left}
.gjd-table tr.row-core td:first-child{box-shadow:inset 3px 0 0 #6366f1}
#aggChart,#indexChart{width:100%;height:360px}
.index-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.index-card{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:rgba(255,255,255,.97);box-shadow:var(--shadow-sm)}
.index-card .lab{font-size:12px;color:var(--muted);font-weight:700}
.index-card .idx-chg{float:right;font-weight:800;font-size:12px}
.index-card .idx-chg.up{color:#dc2626}
.index-card .idx-chg.down{color:#059669}
.index-card .val{font-size:22px;font-weight:800;margin-top:4px}
.index-card .sub{font-size:11px;color:#94a3b8;margin-top:4px}
.month-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:0 0 12px}
.month-day-table{min-width:520px}
.month-day-table th,.month-day-table td{text-align:right;font-size:12.5px}
.month-day-table th:first-child,.month-day-table td:first-child,
.month-day-table th:nth-child(2),.month-day-table td:nth-child(2){text-align:left}
.muted-note{font-size:12px;color:#94a3b8;margin-top:6px}
@media (max-width:720px){
  #aggChart,#indexChart{height:300px}
  #etfKlineChart{height:360px}
}
"""


PAGE_JS = r"""
(function(){
  var payload = window.__GJD_BOOT__ || {};
  var aggChart = null;
  var indexChart = null;

  function setText(id, text){
    var el = document.getElementById(id);
    if(el) el.textContent = text == null || text === '' ? '—' : String(text);
  }

  function renderAggregate(series){
    var el = document.getElementById('aggChart');
    if(!el || typeof echarts === 'undefined') return;
    series = series || {};
    var dates = series.dates || [];
    if(!dates.length){
      el.innerHTML = '<div class="empty" style="padding:40px;text-align:center">暂无全量缓存。请回首页刷新数据，统一更新后这里直接展示。</div>';
      return;
    }
    if(!aggChart) aggChart = (window.AShareChart ? AShareChart.init(el) : echarts.init(el, 'ashare'));
    var amounts = series.amount_yi || [];
    var avgs = series.avg20_yi || [];
    var anomalies = series.anomaly || [];
    var shClose = series.sh_close || [];
    var shChg = series.sh_change_pct || [];
    // 针点只标近约一个月的异常，避免长周期刷屏；柱色仍覆盖全历史
    var markPoints = [];
    var pinFrom = Math.max(0, dates.length - 22);
    for(var i=pinFrom;i<anomalies.length;i++){
      if(anomalies[i] === '异常放量'){
        markPoints.push({
          name: '异常放量',
          coord: [dates[i], amounts[i]],
          itemStyle: {color: '#e05252'},
          label: {formatter: '异常', color: '#e05252', fontSize: 10}
        });
      } else if(anomalies[i] === '放量观察'){
        markPoints.push({
          name: '放量观察',
          coord: [dates[i], amounts[i]],
          itemStyle: {color: '#d9a21b'},
          symbolSize: 8,
          label: {show: false}
        });
      }
    }
    // 默认窗口约一年；滑块可拉到全部历史（上不封顶）
    var start = dates.length > 250 ? Math.round((1 - 250 / dates.length) * 100) : 0;
    var hasSh = shClose.some(function(v){ return v != null; });
    aggChart.setOption({
      animation: false,
      legend: {
        top: 4,
        selectedMode: true,
        data: hasSh
          ? ['篮子成交额', '20日均额', '上证指数']
          : ['篮子成交额', '20日均额']
      },
      tooltip: {
        trigger: 'axis',
        formatter: function(params){
          if(!params || !params.length) return '';
          var idx = params[0].dataIndex;
          var lines = [dates[idx]];
          params.forEach(function(p){
            if(p.data == null) return;
            if(p.seriesName === '上证指数'){
              var chg = shChg[idx];
              var chgTxt = chg == null ? '' : ('（' + (chg > 0 ? '+' : '') + Number(chg).toFixed(2) + '%）');
              lines.push(p.seriesName + ' ' + Number(p.data).toFixed(2) + chgTxt);
            } else {
              lines.push(p.seriesName + ' ' + Number(p.data).toFixed(2) + ' 亿');
            }
          });
          if(series.ratio && series.ratio[idx] != null){
            lines.push('量比 ' + Number(series.ratio[idx]).toFixed(2) + '× · ' + (anomalies[idx] || ''));
          }
          if(series.percentile && series.percentile[idx] != null){
            lines.push('历史分位 ' + Number(series.percentile[idx]).toFixed(1) + '%');
          }
          return lines.join('<br/>');
        }
      },
      grid: {left: 52, right: hasSh ? 56 : 18, top: 40, bottom: 68},
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        axisLabel: {color: '#6b7280', hideOverlap: true},
        axisLine: {lineStyle: {color: '#e5e7eb'}}
      },
      yAxis: [
        {
          type: 'value',
          name: '亿元',
          axisLabel: {color: '#9ca3af'},
          splitLine: {lineStyle: {color: '#f1f5f9'}}
        },
        {
          type: 'value',
          name: '上证',
          show: hasSh,
          scale: true,
          axisLabel: {color: '#9ca3af'},
          splitLine: {show: false}
        }
      ],
      dataZoom: [
        {type: 'inside', start: start, end: 100},
        {type: 'slider', start: start, end: 100, height: 22, bottom: 10,
          borderColor: '#e5e7eb', fillerColor: 'rgba(37,99,235,0.12)',
          handleStyle: {color: '#2563eb'}, textStyle: {color: '#6b7280', fontSize: 10}}
      ],
      series: [
        {
          name: '篮子成交额',
          type: 'bar',
          yAxisIndex: 0,
          data: amounts,
          barMaxWidth: 14,
          itemStyle: {
            color: function(p){
              var a = anomalies[p.dataIndex];
              if(a === '异常放量') return '#e05252';
              if(a === '放量观察') return '#f59e0b';
              return '#93c5fd';
            }
          },
          markPoint: {symbol: 'pin', symbolSize: 36, data: markPoints.slice(0, 12)}
        },
        {
          name: '20日均额',
          type: 'line',
          yAxisIndex: 0,
          data: avgs,
          showSymbol: false,
          lineStyle: {width: 2, color: '#6366f1'},
          itemStyle: {color: '#6366f1'}
        },
        {
          name: '上证指数',
          type: 'line',
          yAxisIndex: 1,
          data: shClose,
          showSymbol: false,
          connectNulls: false,
          sampling: 'lttb',
          lineStyle: {width: 2, color: '#111827'},
          itemStyle: {color: '#111827'},
          // 默认显示；点图例可隐藏，实现「筛选展示」
          selectedMode: true
        }
      ]
    }, true);
  }

  function renderIndex(rows){
    var el = document.getElementById('indexChart');
    if(!el || typeof echarts === 'undefined') return;
    rows = rows || [];
    if(!rows.length){
      el.innerHTML = '<div class="empty" style="padding:40px;text-align:center">暂无分指数成交数据</div>';
      return;
    }
    if(!indexChart) indexChart = (window.AShareChart ? AShareChart.init(el) : echarts.init(el, 'ashare'));
    indexChart.setOption({
      animation: false,
      tooltip: {trigger: 'axis'},
      grid: {left: 52, right: 18, top: 24, bottom: 40},
      xAxis: {
        type: 'category',
        data: rows.map(function(r){ return r.index; }),
        axisLabel: {color: '#6b7280', interval: 0, rotate: rows.length > 6 ? 20 : 0}
      },
      yAxis: {
        type: 'value',
        name: '亿元',
        axisLabel: {color: '#9ca3af'},
        splitLine: {lineStyle: {color: '#f1f5f9'}}
      },
      series: [{
        type: 'bar',
        data: rows.map(function(r){
          return {
            value: r.amount_yi,
            itemStyle: {color: (r.alerts || 0) > 0 ? '#e05252' : '#2563eb'}
          };
        }),
        barMaxWidth: 36,
        label: {show: true, position: 'top', formatter: function(p){ return p.value == null ? '' : p.value; }, color: '#6b7280', fontSize: 11}
      }]
    });
  }

  var klineChart = null;
  var klineState = {code: '', period: 'intraday'};

  function qs(name){
    try{ return new URLSearchParams(location.search).get(name) || ''; }
    catch(e){ return ''; }
  }

  function setActiveChips(){
    document.querySelectorAll('.etf-chip').forEach(function(btn){
      btn.classList.toggle('active', btn.getAttribute('data-code') === klineState.code);
    });
    document.querySelectorAll('.period-btn').forEach(function(btn){
      btn.classList.toggle('active', btn.getAttribute('data-period') === klineState.period);
    });
    document.querySelectorAll('.gjd-table tbody tr[data-code]').forEach(function(tr){
      tr.classList.toggle('selected', tr.getAttribute('data-code') === klineState.code);
    });
  }

  function fmtYuan(v, digits){
    if(v == null || v === '') return '—';
    var n = Number(v);
    if(isNaN(n)) return '—';
    return n.toFixed(digits == null ? 3 : digits) + ' 元';
  }

  function fmtVol(v){
    if(v == null || v === '' || isNaN(Number(v))) return '—';
    var n = Number(v);
    if(Math.abs(n) >= 1e8) return (n / 1e8).toFixed(2) + ' 亿手';
    if(Math.abs(n) >= 1e4) return (n / 1e4).toFixed(2) + ' 万手';
    return Math.round(n).toLocaleString() + ' 手';
  }

  function fmtAmt(v){
    if(v == null || v === '' || isNaN(Number(v))) return '—';
    var n = Number(v);
    if(Math.abs(n) >= 1e8) return (n / 1e8).toFixed(2) + ' 亿元';
    if(Math.abs(n) >= 1e4) return (n / 1e4).toFixed(2) + ' 万元';
    return n.toFixed(0) + ' 元';
  }

  function buildIntradayOption(data){
    var dates = data.dates || [];
    var prices = data.prices || [];
    var avgs = data.avgs || [];
    var volumes = data.volumes || [];
    var amounts = data.amounts || [];
    var pre = data.pre_close;
    var markLine = pre == null ? undefined : {
      silent: true,
      symbol: 'none',
      lineStyle: {type: 'dashed', color: '#9ca3af', width: 1},
      data: [{yAxis: pre, label: {formatter: '昨收 ' + Number(pre).toFixed(3) + ' 元', position: 'insideEndTop', color: '#9ca3af', fontSize: 10}}]
    };
    // 量柱按相对上一分钟涨跌着色：涨红跌绿（首根相对昨收）
    var volBars = volumes.map(function(v, i){
      var cur = prices[i];
      var prev = i > 0 ? prices[i - 1] : pre;
      var up = (cur == null || prev == null) ? true : (cur >= prev);
      return {
        value: v,
        itemStyle: {color: up ? 'rgba(224,82,82,0.55)' : 'rgba(14,159,110,0.55)'}
      };
    });
    return {
      animation: false,
      legend: {top: 4, data: ['分时', '均价', '成交量']},
      axisPointer: {link: [{xAxisIndex: [0, 1]}]},
      tooltip: {
        trigger: 'axis',
        axisPointer: {type: 'cross'},
        formatter: function(params){
          if(!params || !params.length) return '';
          var idx = params[0].dataIndex;
          var lines = [(data.trade_date ? data.trade_date + ' ' : '') + (dates[idx] || '')];
          if(prices[idx] != null){
            var chg = pre ? ((prices[idx] - pre) / pre * 100) : null;
            lines.push('价 ' + fmtYuan(prices[idx]) + (chg == null ? '' : ('（' + (chg > 0 ? '+' : '') + chg.toFixed(2) + '%）')));
          }
          if(avgs[idx] != null) lines.push('均 ' + fmtYuan(avgs[idx], 4));
          if(volumes[idx] != null) lines.push('量 ' + fmtVol(volumes[idx]));
          var amt = amounts[idx];
          if(amt == null && volumes[idx] != null && prices[idx] != null){
            amt = Number(prices[idx]) * Number(volumes[idx]) * 100;
          }
          if(amt != null) lines.push('额 ' + fmtAmt(amt));
          return lines.join('<br/>');
        }
      },
      grid: [
        {left: 58, right: 18, top: 42, height: '56%'},
        {left: 58, right: 18, top: '74%', height: '14%'}
      ],
      xAxis: [
        {type: 'category', data: dates, boundaryGap: false, axisLabel: {show: false}, axisLine: {lineStyle: {color: '#e5e7eb'}}},
        {type: 'category', gridIndex: 1, data: dates, boundaryGap: false, axisLabel: {color: '#6b7280', hideOverlap: true}, axisLine: {lineStyle: {color: '#e5e7eb'}}}
      ],
      yAxis: [
        {
          scale: true,
          name: '元',
          nameTextStyle: {color: '#9ca3af', fontSize: 11, padding: [0, 0, 0, 8]},
          axisLabel: {
            color: '#9ca3af',
            formatter: function(v){ return Number(v).toFixed(3); }
          },
          axisPointer: {label: {formatter: function(p){ return Number(p.value).toFixed(3) + ' 元'; }}},
          splitLine: {lineStyle: {color: '#f1f5f9'}}
        },
        {
          scale: true,
          gridIndex: 1,
          name: '手',
          nameTextStyle: {color: '#9ca3af', fontSize: 10},
          axisLabel: {
            show: true,
            color: '#9ca3af',
            fontSize: 10,
            formatter: function(v){
              var n = Number(v);
              if(Math.abs(n) >= 1e4) return (n / 1e4).toFixed(0) + '万';
              return String(Math.round(n));
            }
          },
          axisPointer: {label: {formatter: function(p){ return fmtVol(p.value); }}},
          splitLine: {show: false}
        }
      ],
      dataZoom: [
        {type: 'inside', xAxisIndex: [0, 1], start: 0, end: 100},
        {type: 'slider', xAxisIndex: [0, 1], start: 0, end: 100, bottom: 8, height: 22, borderColor: '#e5e7eb', fillerColor: 'rgba(37,99,235,0.12)', handleStyle: {color: '#2563eb'}, textStyle: {color: '#6b7280', fontSize: 10}}
      ],
      series: [
        {
          name: '分时',
          type: 'line',
          data: prices,
          showSymbol: false,
          lineStyle: {width: 1.5, color: '#2563eb'},
          itemStyle: {color: '#2563eb'},
          areaStyle: {color: 'rgba(37,99,235,0.08)'},
          markLine: markLine
        },
        {
          name: '均价',
          type: 'line',
          data: avgs,
          showSymbol: false,
          lineStyle: {width: 1.2, color: '#f59e0b'},
          itemStyle: {color: '#f59e0b'}
        },
        {
          name: '成交量',
          type: 'bar',
          xAxisIndex: 1,
          yAxisIndex: 1,
          data: volBars
        }
      ]
    };
  }

  function buildKlineOption(data){
    if(data.period === 'intraday') return buildIntradayOption(data);
    var dates = data.dates || [];
    var ohlc = data.ohlc || [];
    var volumes = data.volumes || [];
    var anomalySet = {};
    (data.anomaly_dates || []).forEach(function(d){ anomalySet[d] = true; });
    var markPoints = [];
    if(data.period === 'day'){
      for(var i = 0; i < dates.length; i++){
        if(anomalySet[dates[i]]){
          markPoints.push({
            name: '异常放量',
            coord: [dates[i], ohlc[i] ? ohlc[i][1] : null],
            itemStyle: {color: '#e05252'},
            label: {formatter: '异常', color: '#e05252', fontSize: 10}
          });
        }
      }
      if(markPoints.length > 12) markPoints = markPoints.slice(-12);
    }
    var start = dates.length > 320 ? Math.round((1 - 320 / dates.length) * 100) : 0;
    return {
      animation: false,
      legend: {top: 4, data: ['K线', '成交量']},
      axisPointer: {link: [{xAxisIndex: [0, 1]}]},
      tooltip: {
        trigger: 'axis',
        axisPointer: {type: 'cross'},
        formatter: function(params){
          if(!params || !params.length) return '';
          var idx = params[0].dataIndex;
          var date = dates[idx] || '';
          var row = ohlc[idx] || [];
          var lines = [date];
          if(row.length >= 4){
            lines.push('开 ' + fmtYuan(row[0]) + '　收 ' + fmtYuan(row[1]));
            lines.push('低 ' + fmtYuan(row[2]) + '　高 ' + fmtYuan(row[3]));
          }
          params.forEach(function(p){
            if(p.seriesType === 'bar' && p.data != null){
              var vv = (typeof p.data === 'object' && p.data && p.data.value != null) ? p.data.value : p.data;
              lines.push('量 ' + fmtVol(vv));
            }
          });
          var dayAmts = data.amounts || [];
          if(dayAmts[idx] != null) lines.push('额 ' + fmtAmt(dayAmts[idx]));
          if(data.period === 'day' && anomalySet[date]) lines.push('异常放量日');
          return lines.join('<br/>');
        }
      },
      grid: [
        {left: 62, right: 18, top: 42, height: '56%'},
        {left: 62, right: 18, top: '74%', height: '14%'}
      ],
      xAxis: [
        {type: 'category', data: dates, boundaryGap: true, axisLabel: {show: false}, axisLine: {lineStyle: {color: '#e5e7eb'}}, min: 'dataMin', max: 'dataMax'},
        {type: 'category', gridIndex: 1, data: dates, boundaryGap: true, axisLabel: {color: '#6b7280', hideOverlap: true}, axisLine: {lineStyle: {color: '#e5e7eb'}}, min: 'dataMin', max: 'dataMax'}
      ],
      yAxis: [
        {
          scale: true,
          name: '元',
          nameTextStyle: {color: '#9ca3af', fontSize: 11},
          axisLabel: {color: '#9ca3af', formatter: function(v){ return Number(v).toFixed(3); }},
          splitLine: {lineStyle: {color: '#f1f5f9'}}
        },
        {
          scale: true,
          gridIndex: 1,
          name: '手',
          nameTextStyle: {color: '#9ca3af', fontSize: 10},
          axisLabel: {
            show: true,
            color: '#9ca3af',
            fontSize: 10,
            formatter: function(v){
              var n = Number(v);
              if(Math.abs(n) >= 10000) return (n / 10000).toFixed(1) + '万';
              return String(Math.round(n));
            }
          },
          splitLine: {show: false}
        }
      ],
      dataZoom: [
        {type: 'inside', xAxisIndex: [0, 1], start: start, end: 100},
        {type: 'slider', xAxisIndex: [0, 1], start: start, end: 100, bottom: 8, height: 22, borderColor: '#e5e7eb', fillerColor: 'rgba(37,99,235,0.12)', handleStyle: {color: '#2563eb'}, textStyle: {color: '#6b7280', fontSize: 10}}
      ],
      series: [
        {
          name: 'K线',
          type: 'candlestick',
          data: ohlc,
          itemStyle: {
            color: '#e05252', color0: '#0e9f6e',
            borderColor: '#e05252', borderColor0: '#0e9f6e'
          },
          markPoint: markPoints.length ? {data: markPoints, symbolSize: 42} : undefined
        },
        {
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
        }
      ]
    };
  }

  function renderKline(data){
    var el = document.getElementById('etfKlineChart');
    var hint = document.getElementById('klineHint');
    if(!el) return;
    if(!data || !(data.dates || []).length){
      if(hint) hint.textContent = (data && data.source_error) ? ('加载失败：' + data.source_error) : '暂无K线数据';
      return;
    }
    if(typeof echarts === 'undefined'){
      if(hint) hint.textContent = '图表库未加载';
      return;
    }
    if(!klineChart) klineChart = (window.AShareChart ? AShareChart.init(el) : echarts.init(el, 'ashare'));
    klineChart.setOption(buildKlineOption(data), true);
    var title = document.getElementById('klineTitle');
    if(title){
      var suffix = data.period_label || data.period || '';
      if(data.period === 'intraday' && data.trade_date) suffix = '分时 · ' + data.trade_date;
      title.textContent = (data.name || data.code || '') + ' · ' + suffix;
    }
    if(hint){
      var src = data.source_status === 'cache' ? '缓存' : '实时';
      var tip = data.period === 'day'
        ? ' · 红气球=该日成交额相对近20日均额异常放大'
        : (data.period === 'intraday' ? ' · 价/均价单位元，量单位手；量柱涨红跌绿' : '');
      hint.textContent = src + ' · 生成 ' + (data.generated_at || '—') +
        (data.source_error ? ('（' + data.source_error + '）') : '') +
        ' · 滚轮缩放 · 拖拽平移' + tip;
    }
  }

  function loadKline(code, period){
    klineState.code = code || klineState.code || '510300';
    klineState.period = period || klineState.period || 'intraday';
    setActiveChips();
    var hint = document.getElementById('klineHint');
    if(hint) hint.textContent = '加载中…';
    var url = '/api/guojia-dui/kline?code=' + encodeURIComponent(klineState.code) +
      '&period=' + encodeURIComponent(klineState.period);
    fetch(url, {cache: 'no-store'}).then(function(r){ return r.json(); }).then(function(j){
      if(!j.ok){
        if(hint) hint.textContent = '加载失败：' + (j.error || '未知错误');
        return;
      }
      renderKline(j.data);
    }).catch(function(){
      if(hint) hint.textContent = '加载失败，请确认应用正在运行';
    });
  }

  function selectEtf(code){
    if(!code) return;
    loadKline(code, klineState.period);
    try{
      var u = new URL(location.href);
      u.searchParams.set('code', code);
      history.replaceState(null, '', u.toString());
    }catch(e){}
  }

  function applyPayload(data){
    payload = data || payload;
    var s = payload.summary || {};
    setText('kpiStatus', s.status || '—');
    setText('kpiAmount', s.total_amount_yi == null ? '—' : (s.total_amount_yi + ' 亿'));
    setText('kpiRatio', s.basket_ratio == null ? '—' : (s.basket_ratio + '×'));
    setText('kpiPct', s.basket_percentile == null ? '—' : (s.basket_percentile + '%'));
    setText('kpiMain', s.main_net_yi == null ? '—' : (s.main_net_yi + ' 亿'));
    setText('kpiShare', s.share_flow_yi == null ? '—' : (s.share_flow_yi + ' 亿'));
    setText('kpiAlerts', String((s.alert_count || 0) + ' / ' + (s.watch_count || 0)));
    setText('asofText', (payload.trade_date || '') + ' · 生成 ' + (payload.generated_at || ''));
    setText('sourceStatus', '行情 ' + (payload.quote_status || '—'));
    renderAggregate(payload.aggregate);
    renderIndex(payload.by_index);
  }

  document.querySelectorAll('.etf-chip').forEach(function(btn){
    btn.addEventListener('click', function(){ selectEtf(btn.getAttribute('data-code')); });
  });
  document.querySelectorAll('.period-btn').forEach(function(btn){
    btn.addEventListener('click', function(){
      loadKline(klineState.code, btn.getAttribute('data-period'));
    });
  });
  document.querySelectorAll('.alert-chip[data-code]').forEach(function(btn){
    btn.addEventListener('click', function(){ selectEtf(btn.getAttribute('data-code')); });
  });
  document.querySelectorAll('.gjd-table tbody tr[data-code]').forEach(function(tr){
    tr.addEventListener('click', function(){ selectEtf(tr.getAttribute('data-code')); });
  });

  applyPayload(payload);
  var meta = payload.kline_meta || {};
  var bootCode = qs('code') || meta.default_code || '510300';
  var bootPeriod = meta.default_period || 'intraday';
  if(bootPeriod === '1m' || bootPeriod === '5m' || bootPeriod === '15m' || bootPeriod === '60m'){
    bootPeriod = 'intraday';
  }
  loadKline(bootCode, bootPeriod);

  window.addEventListener('resize', function(){
    if(aggChart) aggChart.resize();
    if(indexChart) indexChart.resize();
    if(klineChart) klineChart.resize();
  });
})();
"""


def _anomaly_tag(level: str) -> str:
    mapping = {
        "异常放量": ("alert", "异常放量"),
        "放量观察": ("watch", "放量观察"),
        "缩量": ("low", "缩量"),
        "正常": ("normal", "正常"),
        "未知": ("unknown", "未知"),
    }
    cls, text = mapping.get(level, ("unknown", level or "—"))
    return f'<span class="tag {cls}">{esc(text)}</span>'


def _row_class(item: dict) -> str:
    parts = []
    if item.get("core"):
        parts.append("row-core")
    if item.get("anomaly") == "异常放量":
        parts.append("row-alert")
    elif item.get("anomaly") == "放量观察":
        parts.append("row-watch")
    return " ".join(parts)


def _fmt_yi(value) -> str:
    if value is None:
        return "—"
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def render_guojia_dui_page(code: str = "") -> str:
    payload = load_payload_cache()
    error = ""
    if not payload:
        error = "尚无全量缓存。国家队数据会在统一更新时一并抓取"
        payload = {
            "summary": {"status": "数据不足", "anomaly_counts": {}, "alert_count": 0, "watch_count": 0},
            "recent_month": {"status": "数据不足", "days": [], "bars": 0},
            "alerts": [],
            "items": [],
            "by_index": [],
            "aggregate": {"dates": [], "amount_yi": [], "avg20_yi": [], "ratio": [], "percentile": [], "anomaly": []},
            "hist_span": {"start": None, "end": None, "bars": 0},
            "thresholds": {"watch": ANOMALY_WATCH, "alert": ANOMALY_ALERT, "lookback": LOOKBACK},
            "generated_at": "",
            "trade_date": "",
            "quote_status": "cache",
            "share_note": "",
            "hist_errors": [],
            "kline_meta": {
                "default_code": "510300",
                "default_period": "intraday",
                "periods": [
                    {"key": "intraday", "label": "分时"},
                    {"key": "day", "label": "日K"},
                    {"key": "week", "label": "周K"},
                    {"key": "month", "label": "月K"},
                ],
                "basket": [],
            },
        }

    summary = payload.get("summary") or {}
    recent = payload.get("recent_month") or {}
    alerts = payload.get("alerts") or []
    items = payload.get("items") or []
    by_index = payload.get("by_index") or []
    thr = payload.get("thresholds") or {}
    hist_span = payload.get("hist_span") or {}
    kline_meta = dict(payload.get("kline_meta") or {})
    # 始终用当前代码里的周期表，避免旧缓存仍显示已废弃的分钟档
    kline_meta["periods"] = [{"key": k, "label": KLINE_PERIOD_LABELS[k]} for k in KLINE_PERIODS]
    kline_meta["default_period"] = "intraday"
    if code:
        kline_meta["default_code"] = str(code).zfill(6)
    payload["kline_meta"] = kline_meta

    alert_count = int(summary.get("alert_count") or 0)
    watch_count = int(summary.get("watch_count") or 0)
    basket_pct = summary.get("basket_percentile")
    basket_anomaly = summary.get("basket_anomaly") or "未知"
    resonance = summary.get("core_resonance") or {}
    pct_alert = thr.get("pct_alert", PCT_ALERT)
    pct_watch = thr.get("pct_watch", PCT_WATCH)
    banner_cls = "ok"
    banner_title = "当前篮子无异常放量"
    banner_sub = f"篮子近两年成交额分位 {fmt(basket_pct, 1, '%')}，低于观察线 {pct_watch}%。"
    if alert_count > 0 or basket_anomaly == "异常放量":
        banner_cls = "alert"
        banner_title = f"异常放量 {alert_count} 只" + (f" · 篮子{basket_anomaly}" if basket_anomaly == "异常放量" else "")
        banner_sub = (
            f"口径：近两年成交额分位 ≥ {pct_alert}% 为异常，≥ {pct_watch}% 为观察"
            f"（量比 ≥{thr.get('alert', ANOMALY_ALERT)}× 仅作辅助）。点击标的切换下方 K 线。"
        )
    elif watch_count > 0 or basket_anomaly == "放量观察":
        banner_cls = "watch"
        banner_title = f"放量观察 {watch_count} 只" + (f" · 篮子{basket_anomaly}" if basket_anomaly == "放量观察" else "")
        banner_sub = (
            f"近两年成交额分位 ≥ {pct_watch}% 为观察线；"
            f"篮子分位 {fmt(basket_pct, 1, '%')}。点击标的切换下方 K 线。"
        )

    chip_bits = []
    for it in alerts[:10]:
        level = it.get("anomaly") or ""
        cls = "alert" if level == "异常放量" else "watch"
        chip_bits.append(
            f'<button type="button" class="alert-chip {cls}" data-code="{esc(it.get("code") or "")}">'
            f'{esc(it.get("name") or it.get("code") or "")} '
            f'{esc(str(it.get("ratio") or "—"))}× · {_fmt_yi(it.get("amount_yi"))}亿</button>'
        )
    if not chip_bits:
        chip_bits.append('<span class="alert-chip ok">暂无触发标的</span>')
    banner_html = (
        f'<div class="alert-banner-gjd {banner_cls}">'
        f'<div class="ab-title">{esc(banner_title)}</div>'
        f'<div class="ab-sub">{esc(banner_sub)}</div>'
        + (
            f'<div class="ab-sub" style="margin-top:6px">核心四只沪深300 同步度：'
            f'<b>{esc(resonance.get("label") or "—")}</b>'
            f'（异常 {resonance.get("alerts", 0)} / 放量 {resonance.get("watches", 0)}，共 {resonance.get("total", 0)} 只）'
            f'</div>'
            if resonance else ""
        )
        + f'<div class="ab-chips">{"".join(chip_bits)}</div></div>'
    )

    etf_chips = "".join(
        f'<button type="button" class="etf-chip'
        f'{" alert" if it.get("anomaly") == "异常放量" else (" watch" if it.get("anomaly") == "放量观察" else "")}" '
        f'data-code="{esc(it.get("code") or "")}"><span class="dot"></span>'
        f'{esc(it.get("code") or "")} {esc((it.get("name") or "")[:8])}</button>'
        for it in (kline_meta.get("basket") or items)
    ) or '<span class="muted-note">暂无观察池</span>'
    period_btns = "".join(
        f'<button type="button" class="period-btn'
        f'{" active" if p.get("key") == (kline_meta.get("default_period") or "intraday") else ""}" '
        f'data-period="{esc(p.get("key") or "")}">{esc(p.get("label") or "")}</button>'
        for p in (kline_meta.get("periods") or [
            {"key": "intraday", "label": "分时"},
            {"key": "day", "label": "日K"},
            {"key": "week", "label": "周K"},
            {"key": "month", "label": "月K"},
        ])
    )

    index_cards = "".join(
        f"""<div class="index-card">
          <div class="lab">{esc(row.get("index") or "")}
            <span class="idx-chg {"up" if (row.get("change_pct") or 0) > 0 else ("down" if (row.get("change_pct") or 0) < 0 else "flat")}">{fmt(row.get("change_pct"), 2, "%")}</span>
          </div>
          <div class="val">{_fmt_yi(row.get("amount_yi"))}<span style="font-size:13px;font-weight:600"> 亿</span></div>
          <div class="sub">主力净额 {_fmt_yi(row.get("main_net_yi"))}{" 亿" if row.get("main_net_yi") is not None else ""}
            · 异常 {row.get("alerts") or 0} 只</div>
        </div>"""
        for row in by_index
    ) or '<div class="muted-note">暂无分指数汇总</div>'

    month_days = recent.get("days") or []
    month_rows = "".join(
        f"""<tr class="{_row_class({"anomaly": d.get("anomaly"), "core": False})}">
          <td class="mono">{esc(d.get("date") or "")}</td>
          <td>{_anomaly_tag(d.get("anomaly") or "未知")}</td>
          <td>{_fmt_yi(d.get("amount_yi"))}</td>
          <td><b>{fmt(d.get("ratio"), 2)}×</b></td>
          <td>{fmt(d.get("percentile"), 1, "%")}</td>
        </tr>"""
        for d in month_days
    ) or '<tr><td colspan="5" class="empty">近一个月无放量/异常交易日</td></tr>'

    body_rows = []
    for it in items:
        chg = it.get("change_pct")
        chg_cls = "up" if (chg or 0) > 0 else ("down" if (chg or 0) < 0 else "flat")
        core = '<span class="tag core">核心</span>' if it.get("core") else ""
        body_rows.append(f"""
        <tr class="{_row_class(it)}" data-code="{esc(it.get("code") or "")}">
          <td class="mono">{esc(it.get("code") or "")}</td>
          <td>{esc(it.get("name") or "")} {core}</td>
          <td>{esc(it.get("index") or "")}</td>
          <td>{_anomaly_tag(it.get("anomaly") or "未知")}</td>
          <td>{fmt(it.get("price"), 3)}</td>
          <td class="{chg_cls}">{fmt(chg, 2, "%")}</td>
          <td><b>{_fmt_yi(it.get("amount_yi"))}</b></td>
          <td>{_fmt_yi(it.get("avg20_yi"))}</td>
          <td><b>{fmt(it.get("percentile"), 1, "%")}</b></td>
          <td>{fmt(it.get("ratio"), 2)}×</td>
          <td class="{"up" if (it.get("main_net") or 0) > 0 else ("down" if (it.get("main_net") or 0) < 0 else "")}">{_fmt_yi(it.get("main_net_yi")) if it.get("main_net") is not None else "—"}</td>
          <td>{_fmt_yi(it.get("flow_est_yi"))}</td>
        </tr>
        """)
    table = "".join(body_rows) if body_rows else (
        '<tr><td colspan="12" class="empty">暂无全量缓存，请回首页刷新数据。</td></tr>'
    )

    err_html = (
        f'<div class="error-box">加载失败：{esc(error)}</div>' if error else ""
    )
    hist_note = ""
    if payload.get("hist_errors"):
        hist_note = (
            '<p class="muted-note">部分历史成交拉取失败：'
            + esc("；".join(payload.get("hist_errors") or [])[:240])
            + "</p>"
        )

    boot = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>国家队观察 · 宽基 ETF</title>
<style>{get_main_css()}{PAGE_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
<script src="/static/chart-theme.js"></script>
</head>
<body>
{topnav_html("guojia-dui")}
<div class="wrap">
  <header class="gjd-head page-head">
    <div>
      <div class="kicker">代理监测 · 非实锤持仓</div>
      <h1>国家队观察 · 宽基 ETF</h1>
      <p class="sub">盯汇金常交易的宽基 ETF 成交额与异常放量；盘后可用份额变化估算净申购/赎回量级。
      放量只代表交易活跃，不直接等于国家队买入或卖出。</p>
    </div>
  </header>

  {err_html}
  {banner_html}

  <section class="gjd-kpis">
    <div class="stat">
      <div class="stat-label">状态</div>
      <div class="stat-value" style="font-size:20px" id="kpiStatus">{esc(summary.get("status") or "—")}</div>
      <div class="stat-sub" id="asofText">{esc(payload.get("trade_date") or "—")} · 生成 {esc(payload.get("generated_at") or "—")}</div>
    </div>
    <div class="stat">
      <div class="stat-label">篮子成交额</div>
      <div class="stat-value" id="kpiAmount">{_fmt_yi(summary.get("total_amount_yi"))} 亿</div>
      <div class="stat-sub">观察池合计</div>
    </div>
    <div class="stat">
      <div class="stat-label">整体量比</div>
      <div class="stat-value" id="kpiRatio">{fmt(summary.get("basket_ratio"), 2)}×</div>
      <div class="stat-sub">{esc(summary.get("basket_anomaly") or "—")} · 相对近{thr.get("lookback", LOOKBACK)}日均</div>
    </div>
    <div class="stat">
      <div class="stat-label">成交额分位</div>
      <div class="stat-value" id="kpiPct">{fmt(summary.get("basket_percentile"), 1, "%")}</div>
      <div class="stat-sub">近两年滚动 · 主口径（≥{thr.get("pct_alert", PCT_ALERT)}% 异常）</div>
    </div>
    <div class="stat">
      <div class="stat-label">主力净额合计</div>
      <div class="stat-value" id="kpiMain">{(_fmt_yi(summary.get("main_net_yi")) + " 亿") if summary.get("main_net_yi") is not None else "—"}</div>
      <div class="stat-sub">{"东财大单口径 · 辅助" if summary.get("main_net_available") else "当前行情源未提供（东财不可用）"}</div>
    </div>
    <div class="stat">
      <div class="stat-label">份额估算资金</div>
      <div class="stat-value" id="kpiShare">{_fmt_yi(summary.get("share_flow_yi")) if summary.get("share_flow_yi") is not None else "—"}{" 亿" if summary.get("share_flow_yi") is not None else ""}</div>
      <div class="stat-sub">{esc(payload.get("share_note") or "需至少两个交易日快照")}</div>
    </div>
    <div class="stat">
      <div class="stat-label">异常 / 观察</div>
      <div class="stat-value" id="kpiAlerts">{summary.get("alert_count") or 0} / {summary.get("watch_count") or 0}</div>
      <div class="stat-sub" id="sourceStatus">行情 {esc(str(payload.get("quote_status") or "—"))}</div>
    </div>
  </section>

  <section class="panel" id="klinePanel">
    <div class="panel-head">
      <div>
        <h2 id="klineTitle">ETF K 线</h2>
        <p class="panel-desc">默认展示当日分时（价/均价/量）；可切换日K。日K 红气球=成交额相对近20日均额异常放大。日/周/月与分时均走统一更新写入的本地缓存；盘中分时约10分钟内复用缓存，过期或强制刷新才重新拉取。</p>
      </div>
    </div>
    <div class="kline-tools">
      <span class="muted" style="font-weight:700">标的</span>
      {etf_chips}
    </div>
    <div class="kline-tools">
      <span class="muted" style="font-weight:700">周期</span>
      {period_btns}
    </div>
    <div class="chart-box">
      <div class="chart-hint" id="klineHint">加载中…</div>
      <div id="etfKlineChart"></div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>整体宽基 ETF 成交量</h2>
        <p class="panel-desc">观察池合计日成交额 vs 近 {thr.get("lookback", LOOKBACK)} 日均额，并叠加<strong>上证指数</strong>（右轴）对比；点图例可筛选显示/隐藏。
        柱色标红=异常放量（近两年分位≥{thr.get("pct_alert", PCT_ALERT)}%），橙=放量观察（≥{thr.get("pct_watch", PCT_WATCH)}%）。
        样本 {hist_span.get("bars") or 0} 日（{esc(hist_span.get("start") or "—")} ~ {esc(hist_span.get("end") or "—")}），默认近一年，滑块可拉满。</p>
      </div>
    </div>
    <div class="chart-box">
      <div class="chart-hint">滚轮缩放 · 拖拽平移 · 点图例筛选序列 · 针点仅标近一个月异常日</div>
      <div id="aggChart"></div>
    </div>
    <div class="index-grid">{index_cards}</div>
    <div class="chart-box">
      <div class="chart-hint">分指数今日成交额；含异常放量标的的指数柱标红</div>
      <div id="indexChart"></div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>近一个月异常状态</h2>
        <p class="panel-desc">{esc(recent.get("note") or "")}</p>
      </div>
    </div>
    <div class="month-grid">
      <div class="index-card">
        <div class="lab">近月状态</div>
        <div class="val" style="font-size:18px">{esc(recent.get("status") or "—")}</div>
        <div class="sub">{esc(recent.get("start") or "—")} ~ {esc(recent.get("end") or "—")}</div>
      </div>
      <div class="index-card">
        <div class="lab">异常放量日</div>
        <div class="val" style="color:#b91c1c">{recent.get("alert_days") or 0}</div>
        <div class="sub">共 {recent.get("bars") or 0} 个交易日</div>
      </div>
      <div class="index-card">
        <div class="lab">放量观察日</div>
        <div class="val" style="color:#b45309">{recent.get("watch_days") or 0}</div>
        <div class="sub">平静 {recent.get("quiet_days") or 0} 日</div>
      </div>
      <div class="index-card">
        <div class="lab">最大量比</div>
        <div class="val">{fmt(recent.get("max_ratio"), 2)}×</div>
        <div class="sub">{esc(recent.get("max_ratio_date") or "—")}</div>
      </div>
      <div class="index-card">
        <div class="lab">连续放量</div>
        <div class="val">{recent.get("streak") or 0}<span style="font-size:13px;font-weight:600"> 日</span></div>
        <div class="sub">从最近交易日往前计</div>
      </div>
    </div>
    <div class="table-wrap">
      <table class="month-day-table">
        <thead>
          <tr><th>日期</th><th>状态</th><th>篮子成交(亿)</th><th>量比</th><th>历史分位</th></tr>
        </thead>
        <tbody>{month_rows}</tbody>
      </table>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>观察池明细</h2>
        <p class="panel-desc">核心四只沪深300置顶；<b>成交分位</b>=该日篮子成交额在近两年中的位置（主口径）；量比=今日成交额/近{thr.get("lookback", LOOKBACK)}日均额（辅助）。红色行=异常放量，黄色行=放量观察。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table class="gjd-table">
        <thead>
          <tr>
            <th>代码</th><th>名称</th><th>指数</th><th>放量</th>
            <th>现价</th><th>涨跌</th><th>成交额(亿)</th><th>20日均(亿)</th><th>成交分位</th><th>量比</th>
            <th>主力净额(亿)</th><th>份额估算(亿)</th>
          </tr>
        </thead>
        <tbody>{table}</tbody>
      </table>
    </div>
    {hist_note}
  </section>

  <section class="panel">
    <div class="panel-head"><h2>怎么读 · 异常判断头脑风暴</h2></div>
    <div class="rule-box">
      <p><b>标的：</b>民间常用「国家队」观察池——尤以 <code>510300/510310/510330/159919</code> 四只沪深300为核心，并覆盖 50/180/500/1000/科创/创业板等宽基 ETF。</p>
      <p><b>当前落地口径（分位为主，量比为辅）：</b></p>
      <p>1）<b>长窗分位（主口径）</b>：相对「当日之前」近两年滚动成交额分位；≥{thr.get("pct_alert", PCT_ALERT)}% 异常，≥{thr.get("pct_watch", PCT_WATCH)}% 观察。与东财/同花顺「成交额」口径一致。<br/>
      2）短窗量比（辅助）：成交额 ÷ 近 {thr.get("lookback", LOOKBACK)} 日均额；≥{thr.get("alert", ANOMALY_ALERT)}× 标记「异常」、≥{thr.get("watch", ANOMALY_WATCH)}× 标记「观察」仅用于解释；分位未到阈值时不单凭量比报异常。<br/>
      为什么以分位为主：放量持续一两个月后，20 日均额本身被抬高，量比会回落到 1 附近，而成交额仍处历史高位。
      旧版用「量比或分位取更严重」时，还会出现「分位 96%、量比 1.3 却显示正常」的自相矛盾。</p>
      <p><b>已落地：</b></p>
      <p>· <b>结构共振</b>：横幅显示核心四只沪深300 的同步度，比单只创业板/科创尖峰更像「指数级」资金。<br/>
      · <b>下跌放量 / 上涨放量</b>：分指数卡片带当日涨跌，可区分大跌日放量（护盘讨论）与大涨日放量（追逐/套利）。<br/>
      · <b>份额确认</b>：腾讯/东财基金规模 ÷ 现价 得日份额，Δ份额×现价 估算资金量级（仍在 L3 代理层）。<br/>
      · <b>连续天数</b>：近月异常日数、连续放量 streak 用来描述「持续异常市」的强度，而不是当成误标。</p>
      <p><b>还可以怎么判（后续可加）：</b></p>
      <p>· <b>尾盘脉冲</b>：14:30 后成交占比抬升，常被民间当作维稳时间窗（分时数据已在本地，可算）。<br/>
      · <b>放量次日份额确认</b>：放量次日若总份额继续增加，才更接近「真净申购」；仅放量可能是换手。</p>
      <p><b>方向与金额：</b>二级市场放量 ≠ 净买入。更接近「买/卖了多少钱」的是盘后 <code>Δ份额 × 收盘价</code>；本页份额列为代理，不能实锤买方是汇金。</p>
      <p><b>持仓数据三层口径（本轮未接年报爬取）：</b></p>
      <p>L1 实名：基金<strong>年报</strong>「期末上市基金前十名持有人」——一年一次，可点名汇金/诚通，次年约 3 月底披露（后续）。<br/>
      L2 半实名：基金<strong>季报</strong>「单一投资者≥20%」申赎——有份额无姓名。<br/>
      L3 代理：交易所/基金公司 <strong>ETF 总份额日变动 × 收盘价</strong>——日频，但不能区分谁在买；本页份额估算接近这一层。</p>
      <p><b>数据源：</b>行情 东财 → 腾讯 → 新浪（逐级降级，页脚显示实际来源）；成交额历史 东财日K（官方成交额）→ 新浪（量×价近似）；分时 东财 → 腾讯。
      东财 push2 在本机常整体断连，这时全站会走腾讯，主力净额显示为 0（那是「无数据」，不是 0 元）。</p>
      <p><b>注意：</b>本页为研究用代理指标，不构成投资建议。</p>
    </div>
  </section>
</div>
{tips_modal_html()}
<script>window.__GJD_BOOT__ = {boot};</script>
<script>{TIPS_JS}</script>
<script>{TOPNAV_JS}</script>
<script>{PAGE_JS}</script>
</body>
</html>
"""
