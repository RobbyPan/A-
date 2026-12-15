# -*- coding: utf-8 -*-
"""专业指标术语表：角标 tips + 点击弹框解释。"""

from __future__ import annotations

import html
import json


def _esc(value) -> str:
    return html.escape(str(value), quote=True)


# key -> 展示短名 / 弹框标题 / 解释正文
TERMS: dict[str, dict[str, str]] = {
    "pe": {
        "short": "PE",
        "title": "PE（市盈率）",
        "body": "Price-to-Earnings，市价相对盈利的倍数。指数层面通常是成分股按市值加权后的整体市盈率。"
                "数值越高，相对盈利越贵。本工具使用韭圈儿 funddb 的日频 PE 序列。",
    },
    "pb": {
        "short": "PB",
        "title": "PB（市净率）",
        "body": "Price-to-Book，市价相对净资产（账面价值）的倍数。指数层面为成分股整体市净率。"
                "对盈利波动大的板块，PB 往往比 PE 更稳。本工具使用日频 PB 序列。",
    },
    "pe_pct": {
        "short": "PE分位",
        "title": "PE 时间分位",
        "body": "当前 PE 在近十年（或上市以来）历史中的位置：窗口内不高于当前值的样本占比 ×100。"
                "例如 80% 表示当前 PE 高于约八成历史交易日，相对自身历史偏贵。",
    },
    "pb_pct": {
        "short": "PB分位",
        "title": "PB 时间分位",
        "body": "当前 PB 在近十年（或上市以来）历史中的位置，算法与 PE 分位相同。"
                "与 PE 分位一起等权平均，得到估值温度。",
    },
    "temp": {
        "short": "温度",
        "title": "估值温度",
        "body": "温度 =（PE 分位 + PB 分位）/ 2，取值约 0–100。越高表示相对自身历史越贵。"
                "本工具约定：&lt;30 低估，30–70 正常，≥70 高估。温度只描述历史位置，不预测涨跌。",
    },
    "market_temp": {
        "short": "全市场温度",
        "title": "全市场温度",
        "body": "优先取「万得全A」的估值温度，作为全市场贵贱的一览指标；若缺失则退回全部指数温度的中位数。",
    },
    "median_temp": {
        "short": "中位温度",
        "title": "中位温度",
        "body": "当前报告里全部宽基指数估值温度的中位数，反映一篮子指数的「中间冷热」，避免被极端指数带偏。",
    },
    "dev": {
        "short": "均线偏离",
        "title": "均线偏离率",
        "body": "偏离率 =（收盘价 / 均线 − 1）×100%。为正表示价格在均线上方（偏强），为负表示在下方（偏弱）。"
                "本页可看 15 / 30 / 60 / 120 日均线；阶段判定默认用 MA120。颜色按 A 股习惯：红涨绿跌。",
    },
    "ma": {
        "short": "均线",
        "title": "移动平均线（MA）",
        "body": "最近 N 个交易日收盘价的算术平均。本工具提供 MA15 / 30 / 60 / 120。"
                "均线用于衡量短期到中期的价格中枢；偏离率描述价格相对该中枢的位置。",
    },
    "stage": {
        "short": "阶段",
        "title": "阶段（规则分箱）",
        "body": "由「估值温度 × 均线偏离」二维分箱得到的标签，不是周期定论。"
                "例如：低估且偏弱→低估期；低估且偏强→复苏期；正常且偏强→牛市期；高估且偏强→高估期；"
                "高估且偏弱→回撤期；正常且偏弱→调整期；|偏离|&lt;1%→震荡期。卡片默认按 MA120 判定。",
    },
    "zone": {
        "short": "低估/高估",
        "title": "温度分区",
        "body": "仅按估值温度划分：&lt;30 低估，30–70 正常，≥70 高估。"
                "温度条用凉绿→热红表示贵贱，与涨跌方向色（红涨绿跌）语义不同。",
    },
    "window": {
        "short": "窗口",
        "title": "分位回看窗口",
        "body": "计算 PE/PB 分位时回看的历史区间。满约 10 年显示「近10年」；"
                "历史不足则从上市首日起算，并标注「上市以来」。短窗口分位噪声更大，卡片会标「分位不稳定」。",
    },
    "ratio": {
        "short": "比值",
        "title": "指数比值",
        "body": "比值 = A 收盘点位 / B 收盘点位。上升表示 A 相对 B 走强。"
                "极端比值可作为相对强弱与均值回归的参考，不是单独买卖信号。",
    },
    "ratio_pct": {
        "short": "十年分位",
        "title": "比值历史分位",
        "body": "当前比值在整段可比历史上的时间分位（算法同估值分位）。"
                "分位很高表示 A 相对 B 处于历史偏强区间，反之偏弱。",
    },
    "z3": {
        "short": "3年Z值",
        "title": "滚动 3 年 Z 值",
        "body": "Z =（当前比值 − 近 756 日均值）/ 近 756 日标准差（约 3 年交易日）。"
                "衡量当前比值相对近三年均值偏离了多少个标准差；绝对值越大越「极端」。",
    },
    "drift": {
        "short": "趋势漂移",
        "title": "对数比值年化漂移",
        "body": "对 log(比值) 相对时间（年）做线性回归，年化漂移 = exp(斜率)−1。"
                "正漂移表示长期里 A 相对 B 有抬升倾向；固定阈值会因此慢慢失效，需结合滚动分位看。",
    },
    "fixed_th": {
        "short": "固定阈值",
        "title": "固定阈值",
        "body": "人为设定或历史经验给出的低/高比值线（如创业板/红利的 0.36 / 0.70）。"
                "没有固定阈值的配对，用全历史 20% / 80% 分位作参考阈值。",
    },
    "roll_th": {
        "short": "滚动阈值",
        "title": "滚动分位阈值",
        "body": "用近 756 日（约 3 年）滚动窗口的 20% / 80% 分位作为动态高低线，"
                "比固定阈值更能适应长期漂移，但仍可能频繁穿越。",
    },
    "rel_ret": {
        "short": "相对收益",
        "title": "相对收益",
        "body": "信号触发后持有 H 个交易日：A 区间收益 − B 区间收益。"
                "低比值信号关注 A 时，相对收益为正算「胜」；高比值信号关注 B 时，相对收益为负算「胜」。",
    },
    "winrate": {
        "short": "胜率",
        "title": "回测胜率",
        "body": "阈值穿越事件中，按相对收益方向判定为「胜」的比例。"
                "样本量少时点估计很不稳定，请同时看 95% 置信区间。",
    },
    "ci": {
        "short": "95%CI",
        "title": "Wilson 95% 置信区间",
        "body": "对胜率的不确定性区间（Wilson 方法）。区间越宽，说明样本越少、胜率越不可靠，"
                "不能把单一胜率点估计当成稳定概率。",
    },
    "signal": {
        "short": "信号",
        "title": "比值信号",
        "body": "按固定阈值优先、否则滚动分位判断：比值过低→关注相对便宜的一方（A）；"
                "过高→关注另一方（B）；中间为中性。仅供相对强弱研究，不构成交易建议。",
    },
    "avg_price": {
        "short": "平均股价",
        "title": "A股平均股价（800005）",
        "body": "东方财富统计的 A 股整体平均股价水平，常用来观察市场赚钱效应与牛熊温度。"
                "本站用其相对中长期均线的位置做偏牛/偏熊/震荡分箱，属于规则标签而非预测。",
    },
    "fedwatch": {
        "short": "FedWatch",
        "title": "CME FedWatch（议息概率）",
        "body": "根据 CME「30 日联邦基金期货」价格，把市场对未来 FOMC 议息后目标利率的隐含预期，"
                "换算成各利率区间或加息/维持/降息的概率。本工具用结算价做公开近似，可能与 CME 官方 QuikStrike 略有差异；"
                "概率是交易员定价，不是美联储承诺。",
    },
    "fomc": {
        "short": "FOMC",
        "title": "联邦公开市场委员会（FOMC）",
        "body": "美联储制定货币政策的委员会，一年约八次例会决定联邦基金目标利率区间。"
                "政策声明一般在会议次日美东时间 14:00 公布（北京时间约次日 03:00，夏令时约 02:00），随后多有主席发布会。",
    },
    "core_pce": {
        "short": "核心 PCE",
        "title": "核心 PCE 物价指数",
        "body": "个人消费支出物价指数剔除食品与能源后的变化，是美联储最看重的通胀指标，长期目标约同比 2%。"
                "本页优先展示环比：偏高且粘性 → 偏鹰（更难降息）；连续放缓 → 偏鸽。",
    },
    "dot_plot": {
        "short": "点阵图",
        "title": "点阵图（Dot Plot）",
        "body": "FOMC 在含 SEP（经济预测摘要）的会议上，由各位委员匿名标出对未来联邦基金利率的预期，"
                "形成点阵。市场常拿「年底利率中位数」与期货隐含路径对比；首版页面只标记 SEP 场次，不做点阵全文解析。",
    },
    "div_yield": {
        "short": "股息率",
        "title": "股息率（预期/已实施）",
        "body": "本页用最近一个完整财年的现金分红合计 ÷ 现价。买一/二/三价由类型对应的目标股息率反推："
                "稳健 4.5/5.5/6.5%，平衡 5.0/6.0/7.0%，周期 6.0/7.0/8.0%。现价越低、股息率越高，越容易到档。",
    },
    "payout": {
        "short": "支付率",
        "title": "分红支付率",
        "body": "财年每股现金分红 ÷ 同年每股收益。过高（本页默认 ≥100%）可能透支利润，会与「利润崩」一并标为回避。",
    },
    "cal_window": {
        "short": "窗口状态",
        "title": "题材窗口状态",
        "body": "按历史规律把题材挂在月份上：<b>高潮月</b>表示本月就是该题材的历史情绪高潮（也是兑现风险最高的位置）；"
                "<b>冲刺期</b>表示在窗口内且 1–2 个月内到高潮；<b>窗口内</b>表示已启动但离高潮还远；"
                "<b>即将进入</b>表示 1 个月内进入窗口；<b>已过窗口</b>只作复盘。",
    },
    "cal_conf": {
        "short": "置信度",
        "title": "题材置信度",
        "body": "高 = 多年验证、统计上稳定（如 12 月消费、5–8 月电力）；"
                "中 = 方向对但年份差异大（如生肖、黄金）；"
                "低 = 事件驱动、胜率不稳（如展会、影视）。"
                "这是对「规律可靠度」的判断，不是对个股的评级。",
    },
    "cal_decay": {
        "short": "衰减",
        "title": "规律衰减",
        "body": "同一日历规律在不同年份成色差别很大：生肖已从 11–12 月提前到 9–10 月；"
                "高送转在注册制后明显弱化；进博会、两会这类「日期确定」的题材，"
                "市场提前埋伏后常高开低走。量化资金占比提升也让周期整体缩短。",
    },
    "cal_identity": {
        "short": "辨识度",
        "title": "个股「辨识度」",
        "body": "本模块选股不看估值好坏，看的是「这个题材下市场公认的那个名字」：<br/>"
                "· <b>龙头</b>：公开复盘里被反复点名的板块锚；<br/>"
                "· <b>中军</b>：大市值、流动性好，跟随确定性高；<br/>"
                "· <b>弹性</b>：小市值/高 beta，行情来时涨幅居前，退潮也最快；<br/>"
                "· <b>生肖类</b>：只看名字里是否有那个字/谐音，与基本面无关——这是该题材的规则本身。",
    },
}


def tip(key: str, label: str | None = None) -> str:
    """生成带 ? 角标的术语标签；点击由前端弹框解释。"""
    meta = TERMS.get(key)
    if not meta:
        return _esc(label or key)
    text = label if label is not None else meta["short"]
    return (
        f'<span class="term">{_esc(text)}'
        f'<button type="button" class="tip-btn" data-tip="{_esc(key)}" '
        f'aria-label="解释：{_esc(meta["title"])}">?</button></span>'
    )


def tips_data_json() -> str:
    payload = {k: {"title": v["title"], "body": v["body"]} for k, v in TERMS.items()}
    return json.dumps(payload, ensure_ascii=False)


def tips_modal_html() -> str:
    return """
<div id="tipModal" class="tip-modal" hidden>
  <div class="tip-backdrop" data-tip-close="1"></div>
  <div class="tip-panel" role="dialog" aria-modal="true" aria-labelledby="tipTitle">
    <div class="tip-head">
      <h3 id="tipTitle"></h3>
      <button type="button" class="tip-close" data-tip-close="1" aria-label="关闭">×</button>
    </div>
    <div id="tipBody" class="tip-body"></div>
  </div>
</div>
"""


TIPS_CSS = """
.term{display:inline-flex;align-items:center;gap:3px;white-space:nowrap}
.tip-btn{
  width:13px;height:13px;padding:0;margin:0 0 0 2px;border-radius:50%;
  border:1px solid #dbe3ee;background:transparent;color:#94a3b8;
  font-size:9px;font-weight:800;line-height:1;cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;
  flex:0 0 auto;position:relative;top:-1px;opacity:.72;
}
.tip-btn:hover,.tip-btn:focus-visible{border-color:#93c5fd;color:#1d4ed8;background:#eff6ff;outline:none;opacity:1}
.tip-modal{position:fixed;inset:0;z-index:9999;display:flex;align-items:center;justify-content:center;padding:18px}
.tip-modal[hidden]{display:none !important}
.tip-backdrop{position:absolute;inset:0;background:rgba(15,23,42,.42)}
.tip-panel{
  position:relative;z-index:1;width:min(440px,100%);max-height:min(70vh,520px);
  overflow:auto;background:#fff;border:1px solid #e5e7eb;border-radius:14px;
  box-shadow:0 18px 50px rgba(15,23,42,.18);padding:16px 18px 18px;
}
.tip-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:8px}
.tip-head h3{margin:0;font-size:16px;line-height:1.35;color:#111827}
.tip-close{
  width:28px;height:28px;border:1px solid #e5e7eb;border-radius:8px;background:#fff;
  color:#6b7280;font-size:18px;line-height:1;cursor:pointer;
}
.tip-close:hover{background:#f8fafc;color:#111827}
.tip-body{font-size:13.5px;line-height:1.75;color:#374151;white-space:pre-wrap}
th .term, .stat-label .term, .mini-label .term, .ma-name .term{font:inherit;color:inherit}
"""


TIPS_JS = f"""
(function(){{
  var TERMS = {tips_data_json()};
  var modal = document.getElementById('tipModal');
  if(!modal) return;
  var titleEl = document.getElementById('tipTitle');
  var bodyEl = document.getElementById('tipBody');

  function closeTip(){{
    modal.hidden = true;
    document.body.style.overflow = '';
  }}
  function openTip(key){{
    var meta = TERMS[key];
    if(!meta) return;
    titleEl.textContent = meta.title || key;
    bodyEl.innerHTML = meta.body || '';
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
  }}

  document.addEventListener('click', function(e){{
    var closer = e.target.closest('[data-tip-close]');
    if(closer){{ closeTip(); return; }}
    var btn = e.target.closest('[data-tip]');
    if(!btn) return;
    e.preventDefault();
    e.stopPropagation();
    openTip(btn.getAttribute('data-tip'));
  }});
  document.addEventListener('keydown', function(e){{
    if(e.key === 'Escape' && !modal.hidden) closeTip();
  }});
}})();
"""
