# -*- coding: utf-8 -*-
"""美联储观察页：议息概率主视觉 + 指标鹰鸽 + FOMC 日历 + 关联外围。"""

from __future__ import annotations

import json

from fed import build_payload, ensure_seed, load_payload_cache
from glossary import TIPS_CSS, TIPS_JS, tip, tips_modal_html
from render import CSS as MAIN_CSS
from render import esc, fmt


PAGE_CSS = """
.fed-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:18px}
.fed-head h1{margin:8px 0 8px;font-size:30px;line-height:1.2}
.fed-actions{display:flex;gap:8px;flex-wrap:wrap}
.fed-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.fed-kpis .stat{padding:12px 14px}
.hero-scenario{font-size:28px;font-weight:800;letter-spacing:.02em}
.lean-tag{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;border:1px solid var(--line)}
.lean-hawk{color:#9a3412;background:#fff7ed;border-color:#fed7aa}
.lean-dove{color:#075985;background:#e0f2fe;border-color:#bae6fd}
.lean-flat{color:#4b5563;background:#f3f4f6;border-color:#e5e7eb}
.chart-box{background:#fff;border:1px solid var(--line);border-radius:14px;padding:8px 8px 4px;box-shadow:0 1px 2px rgba(16,24,40,.03);margin-bottom:14px}
.chart-hint{font-size:11px;color:#9ca3af;padding:4px 8px 8px}
#probChart,#pathChart{width:100%;height:320px}
.ind-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.ind-card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.ind-card .name{font-size:13px;font-weight:700;color:#111827;display:flex;justify-content:space-between;gap:8px;align-items:center}
.ind-card .val{font-size:22px;font-weight:800;margin:6px 0 2px}
.ind-card .sub{font-size:11px;color:#6b7280;line-height:1.5}
.cal-table{min-width:640px}
.cal-table th,.cal-table td{font-size:12.5px}
.cal-table .next-row{background:#eff6ff}
.cal-table .past-row{color:#9ca3af}
.badge{display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;margin-left:4px;border:1px solid var(--line)}
.badge-sep{background:#fef3c7;border-color:#fcd34d;color:#92400e}
.badge-press{background:#eef2ff;border-color:#c7d2fe;color:#3730a3}
.badge-next{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.rule-box{font-size:12.5px;line-height:1.8;color:#4b5563}
.error-box{margin:0 0 12px;padding:12px 14px;border-radius:10px;background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:13px;line-height:1.7}
.cross-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}
.path-table{min-width:560px}
.path-table th,.path-table td{text-align:right;font-size:12.5px}
.path-table th:first-child,.path-table td:first-child{text-align:left}
@media (max-width:720px){
  .fed-head{flex-direction:column}
  #probChart,#pathChart{height:280px}
}
"""


PAGE_JS = r"""
(function(){
  var boot = window.__FED_BOOT__ || {};
  var probChart = null;
  var pathChart = null;

  function leanClass(lean){
    if(lean === '偏鹰') return 'lean-tag lean-hawk';
    if(lean === '偏鸽') return 'lean-tag lean-dove';
    return 'lean-tag lean-flat';
  }

  function fmtPct(v, digits){
    if(v == null || isNaN(Number(v))) return '—';
    return Number(v).toFixed(digits == null ? 1 : digits) + '%';
  }

  function fmtNum(v, digits){
    if(v == null || isNaN(Number(v))) return '—';
    var n = Number(v);
    if(Math.abs(n) >= 1000) return Math.round(n).toLocaleString();
    return n.toFixed(digits == null ? 2 : digits);
  }

  function drawProb(hero){
    var el = document.getElementById('probChart');
    if(!el || typeof echarts === 'undefined') return;
    if(!probChart) probChart = echarts.init(el);
    var actions = (hero && hero.actions) || [];
    if(!actions.length){
      probChart.clear();
      var hint = document.getElementById('probHint');
      if(hint) hint.textContent = '暂无概率分布（需 CME 期货结算价）';
      return;
    }
    var colors = {
      cut50:'#0369a1', cut25:'#0ea5e9', hold:'#6b7280',
      hike25:'#ea580c', hike50:'#c2410c', other:'#a3a3a3'
    };
    probChart.setOption({
      tooltip:{trigger:'axis', axisPointer:{type:'shadow'},
        formatter:function(params){
          var p = params && params[0];
          if(!p) return '';
          return p.name + '：' + Number(p.value).toFixed(1) + '%';
        }},
      grid:{left:48,right:16,top:24,bottom:36},
      xAxis:{type:'category', data:actions.map(function(a){return a.label;}),
        axisLabel:{interval:0, fontSize:11, hideOverlap:true}},
      yAxis:{type:'value', name:'%', axisLabel:{formatter:'{value}'}},
      series:[{
        type:'bar', barMaxWidth:42,
        data:actions.map(function(a){
          return {
            value: a.probability,
            itemStyle:{color: colors[a.key] || '#64748b'}
          };
        }),
        label:{show:true, position:'top', formatter:function(p){return Number(p.value).toFixed(1)+'%';}}
      }]
    }, true);
  }

  function drawPath(meetings){
    var el = document.getElementById('pathChart');
    if(!el || typeof echarts === 'undefined') return;
    if(!pathChart) pathChart = echarts.init(el);
    meetings = meetings || [];
    if(!meetings.length){
      pathChart.clear();
      return;
    }
    var dates = meetings.map(function(m){ return m.meeting_date; });
    var holds = meetings.map(function(m){
      var a = (m.actions||[]).find(function(x){return x.key==='hold';});
      return a ? a.probability : null;
    });
    var cuts = meetings.map(function(m){
      var s = 0;
      (m.actions||[]).forEach(function(x){ if(x.key==='cut25'||x.key==='cut50') s += Number(x.probability)||0; });
      return s;
    });
    var hikes = meetings.map(function(m){
      var s = 0;
      (m.actions||[]).forEach(function(x){ if(x.key==='hike25'||x.key==='hike50') s += Number(x.probability)||0; });
      return s;
    });
    pathChart.setOption({
      tooltip:{trigger:'axis'},
      legend:{data:['降息合计','维持','加息合计'], top:0},
      grid:{left:48,right:16,top:36,bottom:36},
      xAxis:{type:'category', data:dates},
      yAxis:{type:'value', name:'%', max:100},
      series:[
        {name:'降息合计', type:'line', data:cuts, smooth:true, itemStyle:{color:'#0284c7'}},
        {name:'维持', type:'line', data:holds, smooth:true, itemStyle:{color:'#6b7280'}},
        {name:'加息合计', type:'line', data:hikes, smooth:true, itemStyle:{color:'#ea580c'}}
      ]
    }, true);
  }

  function render(payload){
    drawProb(payload.hero || {});
    drawPath((payload.fedwatch || {}).meetings || []);
  }

  var btn = document.getElementById('btnFedRefresh');
  if(btn){
    btn.addEventListener('click', function(){
      btn.disabled = true;
      var hint = document.getElementById('probHint');
      if(hint) hint.textContent = '正在统一更新全量数据（含美联储）…';
      fetch('/api/refresh', {method:'POST'}).finally(function(){ location.reload(); });
    });
  }
  window.addEventListener('resize', function(){
    if(probChart) probChart.resize();
    if(pathChart) pathChart.resize();
  });
  render(boot);
})();
"""


def _lean_html(lean: str) -> str:
    cls = "lean-flat"
    if lean == "偏鹰":
        cls = "lean-hawk"
    elif lean == "偏鸽":
        cls = "lean-dove"
    return f'<span class="lean-tag {cls}">{esc(lean or "—")}</span>'


def _fmt_ind_val(item: dict) -> str:
    actual = item.get("actual")
    unit = item.get("unit") or ""
    if actual is None:
        return esc(item.get("actual_raw") or "—")
    if unit == "人":
        return f"{int(round(float(actual))):,}"
    if unit == "%":
        return f"{float(actual):.2f}%"
    return f"{float(actual):.2f}"


def render_fed_page() -> str:
    """页面只读统一缓存；无缓存时再现场拉一次并落盘。"""
    ensure_seed()
    error = ""
    payload = load_payload_cache()
    if not payload:
        try:
            payload = build_payload(force=True)
        except Exception as exc:  # noqa: BLE001
            payload = {
                "generated_at": "",
                "calendar": {"meetings": [], "years": [], "next_meeting": None, "today": ""},
                "target": {"label": "—"},
                "hero": {"scenario": "—", "actions": [], "target_dist": []},
                "fedwatch": {"meetings": []},
                "indicators": [],
                "macro_lean": "—",
                "cross_assets": [],
                "prob_source": "error",
                "prob_note": str(exc),
                "errors": [str(exc)],
                "source_note": "",
            }
            error = str(exc)
    if payload and not (payload.get("fedwatch") or {}).get("meetings") and not payload.get("indicators"):
        # 空壳缓存：提示走首页统一刷新
        if not error:
            error = "尚无美联储全量缓存，请点「刷新数据」或回首页统一更新。"

    hero = payload.get("hero") or {}
    target = payload.get("target") or {}
    calendar = payload.get("calendar") or {}
    meetings_fw = (payload.get("fedwatch") or {}).get("meetings") or []
    indicators = payload.get("indicators") or []
    cross = payload.get("cross_assets") or []

    err_parts = []
    if error:
        err_parts.append(error)
    for e in payload.get("errors") or []:
        if not e or e in err_parts:
            continue
        # 不把超长网络堆栈直接铺在页面上
        if "HTTPSConnectionPool" in e or "ConnectTimeout" in e:
            short = "CME 官网连接超时（国内常见），若已显示金十概率可忽略"
            if short not in err_parts:
                err_parts.append(short)
            continue
        err_parts.append(e if len(e) < 160 else e[:160] + "…")
    # 概率已成功时不再用橙色框强调备用切换
    if payload.get("prob_source") in ("jin10_cme_fedwatch", "cme_settlements") and payload.get("hero", {}).get("actions"):
        err_parts = [e for e in err_parts if "指标" in e or "外围" in e]
    err_html = (
        f'<div class="error-box">{esc("；".join(err_parts[:3]))}</div>'
        if err_parts else ""
    )

    ind_cards = []
    for it in indicators:
        prev = it.get("previous_raw") or (fmt(it.get("previous"), 2) if it.get("previous") is not None else "—")
        ind_cards.append(
            f"""<div class="ind-card">
              <div class="name"><span>{esc(it.get("name") or "")} · {esc(it.get("pillar") or "")}</span>{_lean_html(it.get("lean") or "—")}</div>
              <div class="val">{_fmt_ind_val(it)}</div>
              <div class="sub">前值 {esc(str(prev))}
              {" · " + esc(it.get("as_of")) if it.get("as_of") else ""}</div>
              <div class="sub" style="margin-top:6px">{esc(it.get("hint") or "")}</div>
            </div>"""
        )
    ind_html = "".join(ind_cards) or '<div class="muted">暂无宏观指标</div>'

    cross_html = []
    for it in cross:
        val = it.get("value")
        unit = it.get("unit") or ""
        if val is None:
            text = "—"
        elif unit == "%":
            text = f"{float(val):.3f}%"
        elif unit == "pct":
            text = f"{float(val):+.3f}"
        else:
            text = f"{float(val):.4f}".rstrip("0").rstrip(".")
        chg = it.get("change_pct")
        chg_s = f"{float(chg):+.2f}%" if chg is not None else ""
        cross_html.append(
            f"""<div class="stat">
              <div class="stat-label">{esc(it.get("name") or "")}</div>
              <div class="stat-value" style="font-size:20px">{esc(text)}</div>
              <div class="stat-sub">{esc(chg_s)} {esc(it.get("source") or "")}</div>
            </div>"""
        )
    cross_block = "".join(cross_html) or '<div class="muted">暂无外围报价</div>'

    # 路径表
    path_rows = []
    for m in meetings_fw:
        acts = {a["key"]: a.get("probability") for a in (m.get("actions") or [])}
        path_rows.append(
            f"""<tr>
              <td class="mono">{esc(m.get("meeting_date") or "")}</td>
              <td>{esc(m.get("scenario") or "—")}</td>
              <td>{fmt(m.get("scenario_prob"), 1, "%")}</td>
              <td>{fmt(acts.get("cut50"), 1, "%")}</td>
              <td>{fmt(acts.get("cut25"), 1, "%")}</td>
              <td>{fmt(acts.get("hold"), 1, "%")}</td>
              <td>{fmt(acts.get("hike25"), 1, "%")}</td>
              <td>{fmt(acts.get("hike50"), 1, "%")}</td>
              <td>{fmt(m.get("expected_upper"), 2, "%")}</td>
            </tr>"""
        )
    path_body = "".join(path_rows) or '<tr><td colspan="9" style="text-align:center;color:#9ca3af">暂无路径概率</td></tr>'

    # 日历
    cal_rows = []
    for m in calendar.get("meetings") or []:
        year = m.get("year")
        # 默认展示今年与明年
        today_y = int((calendar.get("today") or "2026-01-01")[:4])
        if year not in (today_y, today_y + 1) and m.get("status") == "past" and year < today_y:
            continue
        badges = ""
        if m.get("status") == "next":
            badges += '<span class="badge badge-next">下次</span>'
        if m.get("sep"):
            badges += '<span class="badge badge-sep">SEP·点阵图</span>'
        if m.get("press"):
            badges += '<span class="badge badge-press">发布会</span>'
        row_cls = "next-row" if m.get("status") == "next" else ("past-row" if m.get("status") == "past" else "")
        days = m.get("days_to")
        days_s = "已过" if m.get("status") == "past" else (f"D-{days}" if days is not None else "—")
        cal_rows.append(
            f"""<tr class="{row_cls}">
              <td class="mono">{esc(m.get("start") or "")} ~ {esc(m.get("end") or "")}{badges}</td>
              <td>{esc(days_s)}</td>
              <td>{esc(m.get("label_bj") or "")}</td>
            </tr>"""
        )
    cal_body = "".join(cal_rows) or '<tr><td colspan="3" style="text-align:center;color:#9ca3af">暂无日程</td></tr>'

    days_to = hero.get("days_to")
    days_text = "—" if days_to is None else (f"D-{days_to}" if days_to >= 0 else "议息日")
    scenario_prob = hero.get("scenario_prob")
    scenario_line = esc(hero.get("scenario") or "—")
    if scenario_prob is not None:
        scenario_line += f' <span style="font-size:16px;font-weight:600;color:#6b7280">{fmt(scenario_prob, 1, "%")}</span>'

    boot = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>美联储观察 · 加息降息概率</title>
<style>{MAIN_CSS}{PAGE_CSS}{TIPS_CSS}</style>
<script src="/static/echarts.min.js"></script>
</head>
<body>
<div class="wrap">
  <header class="fed-head">
    <div>
      <div class="kicker">外围模块 · {tip("fedwatch", "FedWatch")}</div>
      <h1>美联储观察</h1>
      <p class="sub">主看下一场议息的加息 / 维持 / 降息概率（市场隐含），并用{tip("core_pce")}、就业等双支柱指标解释「为什么是这个定价」；附全年{tip("fomc", "FOMC")}日历与美元/美债同步。</p>
    </div>
    <div class="fed-actions">
      <button class="btn primary" id="btnFedRefresh" type="button">统一刷新</button>
      <a class="btn" href="/">返回首页</a>
      <a class="btn" href="/etf-scale">ETF规模</a>
      <a class="btn" href="/ratios">比值监测</a>
    </div>
  </header>

  {err_html}

  <section class="fed-kpis">
    <div class="stat">
      <div class="stat-label">下次议息</div>
      <div class="stat-value" style="font-size:20px">{esc(hero.get("next_meeting") or "—")}</div>
      <div class="stat-sub">{esc(days_text)} · {esc(hero.get("label_bj") or "美东14:00 / 北京约03:00")}</div>
    </div>
    <div class="stat">
      <div class="stat-label">当前目标利率</div>
      <div class="stat-value" style="font-size:20px">{esc(target.get("label") or "—")}</div>
      <div class="stat-sub">{esc(target.get("source") or "")}</div>
    </div>
    <div class="stat">
      <div class="stat-label">市场主场景</div>
      <div class="stat-value hero-scenario">{scenario_line}</div>
      <div class="stat-sub">来源 {esc(payload.get("prob_source") or "—")}</div>
    </div>
    <div class="stat">
      <div class="stat-label">宏观综合倾向</div>
      <div class="stat-value" style="font-size:22px">{_lean_html(payload.get("macro_lean") or "—")}</div>
      <div class="stat-sub">生成 {esc(payload.get("generated_at") or "—")}</div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>下次会议 · 变动概率</h2>
        <p class="panel-desc">{tip("fedwatch")} 风格：由联邦基金期货隐含的目标利率变动概率（近似）。</p>
      </div>
    </div>
    <div class="chart-box">
      <div id="probChart"></div>
      <div class="chart-hint" id="probHint">{esc(payload.get("prob_note") or "")}</div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>后续会议路径</h2>
        <p class="panel-desc">各场会议降息 / 维持 / 加息合计概率，以及隐含目标利率上限期望。</p>
      </div>
    </div>
    <div class="chart-box">
      <div id="pathChart"></div>
    </div>
    <div class="table-wrap">
      <table class="gjd-table path-table">
        <thead>
          <tr>
            <th>会议日</th><th>主场景</th><th>主场景概率</th>
            <th>降≥50</th><th>降25</th><th>维持</th><th>加25</th><th>加≥50</th>
            <th>期望上限</th>
          </tr>
        </thead>
        <tbody>{path_body}</tbody>
      </table>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>双支柱指标 · 如何影响利率</h2>
        <p class="panel-desc">相对前值的方向标签：偏鹰=更不利于降息/更易加息；偏鸽相反。规则解读，非计量模型。</p>
      </div>
    </div>
    <div class="ind-grid">{ind_html}</div>
    <div class="rule-box" style="margin-top:12px">
      <b>传导要点：</b>通胀粘性 + 就业过热 → 市场上修加息/维持概率；
      核心通胀回落 + 失业率抬升 / 初请恶化 → 降息概率上修。
      沟通层（{tip("dot_plot", "点阵图")}、声明措辞）可能突然改定价，本页首版不做全文分析。
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>FOMC 议息日历</h2>
        <p class="panel-desc">决策日为会议第二天；含 SEP 场次会发布经济预测与点阵图。时间标注北京约值。</p>
      </div>
    </div>
    <div class="table-wrap">
      <table class="gjd-table cal-table">
        <thead>
          <tr><th>会议（起止）</th><th>倒计时</th><th>公布时间说明</th></tr>
        </thead>
        <tbody>{cal_body}</tbody>
      </table>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>关联外围</h2>
        <p class="panel-desc">{esc(payload.get("cross_note") or "Fed 预期 → 美元/美债 → A 股风险偏好。")}</p>
      </div>
    </div>
    <div class="cross-grid">{cross_block}</div>
  </section>

  <section class="panel">
    <div class="rule-box">
      {esc(payload.get("source_note") or "")}
      本页仅供研究，不构成投资建议。
    </div>
  </section>
</div>
{tips_modal_html()}
<script>window.__FED_BOOT__ = {boot};</script>
<script>{TIPS_JS}</script>
<script>{PAGE_JS}</script>
</body>
</html>
"""
