# -*- coding: utf-8 -*-
"""A股「日历题材」月度看板：按当前所在月份，提示历史上有辨识度的炒作题材与代表个股。

设计原则（来自实际复盘，不是股评话术）：
1. **只做题材与个股的对应关系**，不做「必涨」判断；所有结论都标注置信度与样本年份。
2. **个股要「有辨识度」**：必须是该题材下民间共识度最高的名字——
   例如生肖看「名字带字」（三羊马/襄阳轴承）、消费看茅台五粮液、电力看长江电力。
   不用边缘标的凑数，宁可某题材只给 3 只。
3. **月份窗口有「启动月 → 高潮月」两段**，同一个题材可能横跨 2~3 个月。
   页面按「当前月」排序，同时给出「正是窗口 / 提前布局 / 已过高峰」三种状态。
4. **规律逐年衰减**：生肖从 11-12 月提前到 9-10 月，量化资金让周期缩短。
   所以每个题材都带 `decay` 提示，避免把 2019 年的经验直接套到 2026 年。

数据流：`refresh_full()` 拉腾讯行情（名称/价/涨跌/换手/量比/市值）→ 写 data/full/calendar_themes.json。
行情接口不带题材属性，题材映射是本模块人工维护的核心资产。
"""

from __future__ import annotations

import json
import math
import time
from datetime import date, datetime
from pathlib import Path

import requests

from config import DATA_DIR, REQUEST_TIMEOUT, USER_AGENT

FULL_DIR = DATA_DIR / "full"
RAW_DIR = DATA_DIR / "raw" / "calendar_themes"
PAYLOAD_CACHE = FULL_DIR / "calendar_themes.json"

TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q="

# 回测缓存版本号：回测算法的输出结构变化时递增，强制重算（避免旧缓存缺字段）
BACKTEST_SCHEMA = 2

# 农历春节日期（用于计算「距春节天数」，生肖/消费窗口的锚点）
SPRING_FESTIVAL: dict[int, str] = {
    2020: "2020-01-25", 2021: "2021-02-12", 2022: "2022-02-01", 2023: "2023-01-22",
    2024: "2024-02-10", 2025: "2025-01-29", 2026: "2026-02-17", 2027: "2027-02-06",
    2028: "2028-01-26", 2029: "2029-02-13", 2030: "2030-02-03",
}

# 生肖 → (年份区间, 民间辨识度最高的「名字带字」标的)
# 只收录历次行情里真正走出连板、被反复引用的名字，避免把边缘票当代表。
# 注意：生肖炒作看的是**名字里的字/谐音**，标的主业与生肖毫无关系。
# 羊年（2027）行情在 2026-09 已提前启动，「羊、洋、阳、扬」四类谐音都被归入同一主线。
ZODIAC_SOULS: dict[str, dict] = {
    "龙": {
        "codes": ["603178", "600711"],
        "note": "圣龙股份 2023-09-28 起 14 连板，是龙年标杆；「龙」字辈扩散最广。",
    },
    "蛇": {
        "codes": ["002312"],
        "note": "川发龙蟒（蟒=蛇）2024-08 起不到 3 个月 +270%，是蛇年代表。",
    },
    "马": {
        "codes": ["600808", "603686"],
        "note": "马字辈辨识度靠「名字带马」：马钢股份（600808）、福龙马（603686，马年首波龙头）。"
                "2025-09 神马股份、天马科技、中马传动、玉马科技等集体异动，11 月涨停潮。",
    },
    "羊": {
        "codes": ["001317", "000678", "002242", "002724", "002696", "300740"],
        "note": "羊年总龙头看三羊马（「三羊开泰」辨识度最高）；"
                "襄阳轴承 2026-10-27 四连板引爆；九阳股份区间涨约 394%；"
                "海洋王 8 天 7 板、百洋股份 9 天 7 板。「羊、洋、阳、扬」都是谐音范围。",
    },
    "猴": {"codes": [], "note": "猴年标的分散，尚无稳定的「字辈」共识，届时按当年行情补。"},
    "鸡": {"codes": ["002299", "002458"], "note": "鸡年看养鸡链（圣农发展、益生股份）与名字带「鸡」的票。"},
    "狗": {"codes": [], "note": "狗年名字标的极少，题材容量小，历次行情都很弱。"},
    "猪": {"codes": ["000876", "002385"], "note": "猪年常与猪周期共振（新希望、大北农）。"},
    "鼠": {"codes": ["600513"], "note": "联环药业是鼠年代表（2019-12 启动）。"},
    "牛": {"codes": ["600722"], "note": "金牛化工是牛年代表（2021-02），炒作后最大回撤约 68%。"},
    "虎": {"codes": ["000665"], "note": "湖北广电是虎年代表（2021-12），区间最大涨幅超 270%。"},
    "兔": {"codes": ["002043"], "note": "兔宝宝是兔年代表（2022-11 中旬启动，至 2023-01 翻倍）。"},
}

# 月度题材表。fields:
#   theme      题材名（页面上主标题）
#   months     窗口月份（含启动与高潮）
#   peak       高潮月（用来算「强度」）
#   category   四类：政策会议 / 财报规则 / 展会事件 / 淡旺季 / 玄学情绪
#   trigger    催化事件与时点
#   confidence 高 / 中 / 低（历史稳定度）
#   decay      ≤2020 有效 / 提前化 / 衰减中
#   stocks     [{code, name, role, why}]  role: 龙头 / 中军 / 弹性
THEMES: list[dict] = [
    {
        "key": "year_end_consumer",
        "theme": "年底大消费",
        "months": [10, 11, 12, 1],
        "peak": 12,
        "category": "淡旺季",
        "trigger": "11 月双十一 → 12 月政治局会议(上旬)/中央经济工作会议(中旬)定调来年促消费 → 春节备货",
        "confidence": "高",
        "decay": "基本有效",
        "note": "2017-2025 连续 9 年，12 月涨幅居前的申万二级行业里消费类占比最高；"
                "春节前 T-40 食品饮料相对胜率约 70%。但 2025 年 12 月食品饮料逆势跌 5.2%、跑输沪深300 7.5pct，规律会失效。",
        "stocks": [
            {"code": "600519", "name": "贵州茅台", "role": "中军", "why": "白酒绝对定价锚，板块情绪看它脸色"},
            {"code": "000858", "name": "五粮液", "role": "中军", "why": "高端白酒第二极，弹性常强于茅台"},
            {"code": "000568", "name": "泸州老窖", "role": "弹性", "why": "次高端，反弹时涨幅常居前"},
            {"code": "600809", "name": "山西汾酒", "role": "弹性", "why": "清香龙头，2026Q4 反弹中涨幅居首"},
            {"code": "603369", "name": "今世缘", "role": "弹性", "why": "区域白酒，苏酒代表"},
            {"code": "600887", "name": "伊利股份", "role": "中军", "why": "食品饮料权重，年货备货直接受益"},
            {"code": "000895", "name": "双汇发展", "role": "中军", "why": "肉制品年货刚需"},
            {"code": "000333", "name": "美的集团", "role": "中军", "why": "家电以旧换新 + 年底促消费政策"},
            {"code": "600690", "name": "海尔智家", "role": "弹性", "why": "家电出海 + 促消费共振"},
        ],
    },
    {
        "key": "zodiac",
        "theme": "生肖概念",
        "months": [9, 10, 11, 12, 1],
        "peak": 12,
        "category": "玄学情绪",
        "trigger": "四季度起资金布局「次年」生肖名字股，春节前 1-2 个月情绪高潮，节后退潮",
        "confidence": "中",
        "decay": "提前化（已从 11-12 月提前到 9-10 月，部分年份 8 月）",
        "note": "典型纯情绪博弈：选小市值+低价+名字带字，与基本面无关。"
                "历年：兔宝宝 2022-11 启动、圣龙股份 2023-09-28 起 14 连板、川发龙蟒 2024-08 起 3 个月 +270%、"
                "马字辈 2025-09 异动。退潮后平均回撤超六成，只能快进快出。",
        "stocks": [],  # 由生肖年动态填充
    },
    {
        "key": "gold",
        "theme": "黄金",
        "months": [12, 1, 2, 3],
        "peak": 1,
        "category": "淡旺季",
        "trigger": "春节前 1-2 个月黄金珠宝旺季（Q1 营收占全年 30%+）；黄金股季节性在 3 月中-6 月初（与珠宝不同步）",
        "confidence": "中",
        "decay": "需区分两种黄金",
        "note": "「黄金」在 A 股是两件事：① 黄金珠宝零售（老凤祥/周大生）旺季在春节前，不是元旦后到 3 月；"
                "② 黄金采掘股（紫金/山金/赤峰）跟随金价，中证黄金产业指数 1 月历史胜率仅 44%、中位数 -3.39%，"
                "2-5 月约 56% 小幅正收益，7 月最强。近两年 1-3 月猛涨是金价牛市，不是日历规律。"
                "另外老黄历里「九月十一黄金」指的是黄金周，不是黄金股。",
        "stocks": [
            {"code": "600612", "name": "老凤祥", "role": "龙头", "why": "黄金珠宝零售，春节旺季直接受益"},
            {"code": "002867", "name": "周大生", "role": "弹性", "why": "近 5 年春节前 1 个月多次大涨（2021 年 +38%）"},
            {"code": "600547", "name": "山东黄金", "role": "中军", "why": "金价弹性最大的一线矿企"},
            {"code": "600489", "name": "中金黄金", "role": "中军", "why": "央企金矿，防御性更好"},
            {"code": "601899", "name": "紫金矿业", "role": "中军", "why": "金铜双主线，权重最大"},
            {"code": "600988", "name": "赤峰黄金", "role": "弹性", "why": "高 beta，行情时涨幅居前"},
            {"code": "002155", "name": "湖南黄金", "role": "弹性", "why": "小市值金矿，情绪标的"},
        ],
    },
    {
        "key": "power",
        "theme": "电力 / 迎峰度夏",
        "months": [3, 4, 5, 6, 7, 8],
        "peak": 5,
        "category": "淡旺季",
        "trigger": "4 月预热、5 月进主升，5-8 月迎峰度夏（空调负荷+电价）",
        "confidence": "高",
        "decay": "基本有效",
        "note": "长江证券复盘 2016-2025：5-8 月四个月迎峰度夏，电力板块 10 年有 7 年跑赢市场，"
                "仅 2018、2023 负收益。老话「冬炒煤、夏炒电」。行情一般演绎到 8 月，说「4-8 月」更完整。",
        "stocks": [
            {"code": "600900", "name": "长江电力", "role": "龙头", "why": "水电绝对龙头，同时是高股息标杆"},
            {"code": "600025", "name": "华能水电", "role": "中军", "why": "澜沧江水电，汛期弹性"},
            {"code": "600886", "name": "国投电力", "role": "中军", "why": "水火并济，估值偏低"},
            {"code": "600011", "name": "华能国际", "role": "弹性", "why": "火电代表，煤价下行时弹性最大"},
            {"code": "600795", "name": "国电电力", "role": "弹性", "why": "低电价火电，弹性标的"},
            {"code": "000539", "name": "粤电力Ａ", "role": "弹性", "why": "广东电力，夏炒电常见龙头"},
            {"code": "601985", "name": "中国核电", "role": "中军", "why": "核电稳健，红利属性"},
        ],
    },
    {
        "key": "auto",
        "theme": "汽车",
        "months": [8, 9, 10, 11, 12],
        "peak": 10,
        "category": "淡旺季",
        "trigger": "9-10 月「金九银十」+ 11-12 月年末冲量；8 月底成都车展提前炒旺季预期",
        "confidence": "中",
        "decay": "基本有效",
        "note": "注意：**6-7 月是车市淡季**（2026 年 7 月乘用车零售同比 -20.9%），不是旺季。"
                "乘用车销量通常每年 9 月到次年 1 月明显高于其他月份；华泰 A 股行业月历里汽车对应 12 月。"
                "所谓「六七八汽车」是把月份搞反了——水利才在 6-8 月。",
        "stocks": [
            {"code": "002594", "name": "比亚迪", "role": "龙头", "why": "新能源车绝对龙头，销量数据是板块锚"},
            {"code": "601633", "name": "长城汽车", "role": "弹性", "why": "爆款车型驱动，弹性大"},
            {"code": "000625", "name": "长安汽车", "role": "弹性", "why": "华为合作链，题材活跃"},
            {"code": "600104", "name": "上汽集团", "role": "中军", "why": "传统车龙头，低估值"},
            {"code": "600660", "name": "福耀玻璃", "role": "中军", "why": "零部件龙头，穿越周期"},
            {"code": "000338", "name": "潍柴动力", "role": "中军", "why": "商用车动力，重卡周期"},
            {"code": "002050", "name": "三花智控", "role": "弹性", "why": "热管理龙头，机器人+汽车双逻辑"},
        ],
    },
    {
        "key": "water",
        "theme": "水利 / 防汛",
        "months": [6, 7, 8],
        "peak": 7,
        "category": "展会事件",
        "trigger": "主汛期 6-8 月（7 月最典型），洪涝灾害驱动的防汛抗旱题材",
        "confidence": "中",
        "decay": "事件驱动，看汛情",
        "note": "典型事件驱动：2010 年 6 月、2016 年 7 月、2020 年 7 月（青龙管业 5 天涨 48%、4 天 3 板）。"
                "行情持续性取决于汛情严重程度与政策力度；没灾情就基本不动。老黄历「七月：防汛抗旱两手抓」。",
        "stocks": [
            {"code": "601669", "name": "中国电建", "role": "龙头", "why": "水利水电工程绝对龙头"},
            {"code": "601186", "name": "中国铁建", "role": "中军", "why": "基建央企，水利订单"},
            {"code": "002457", "name": "青龙管业", "role": "弹性", "why": "防汛管材，历次汛期高弹性代表"},
            {"code": "600116", "name": "三峡水利", "role": "中军", "why": "重庆水电+电网"},
            {"code": "300021", "name": "大禹节水", "role": "弹性", "why": "节水灌溉，小市值易炒"},
            {"code": "002205", "name": "国统股份", "role": "弹性", "why": "PCCP 管道，汛期题材"},
            {"code": "601158", "name": "重庆水务", "role": "中军", "why": "水务运营，防御属性"},
        ],
    },
    {
        "key": "agri",
        "theme": "中央一号文件 / 农业",
        "months": [12, 1, 2],
        "peak": 2,
        "category": "政策会议",
        "trigger": "中央农村工作会议（12 月）→ 中央一号文件（1 月底-2 月下旬发布）",
        "confidence": "高",
        "decay": "提前埋伏明显，易见光死",
        "note": "每年最确定的农业题材催化。种业、转基因、农机、智慧农业轮番表现。"
                "但市场会提前 1-2 个月埋伏，文件落地当天常高开低走。2026 年首提「人工智能+农业」。",
        "stocks": [
            {"code": "000998", "name": "隆平高科", "role": "龙头", "why": "种业龙头，转基因主线"},
            {"code": "002041", "name": "登海种业", "role": "弹性", "why": "玉米种子，一号文件直接受益"},
            {"code": "600313", "name": "农发种业", "role": "弹性", "why": "央企种业，重组预期"},
            {"code": "600598", "name": "北大荒", "role": "中军", "why": "耕地资源龙头"},
            {"code": "601952", "name": "苏垦农发", "role": "中军", "why": "农垦一体化"},
            {"code": "000876", "name": "新希望", "role": "中军", "why": "养殖+饲料，农业权重"},
        ],
    },
    {
        "key": "spring_rally",
        "theme": "春季躁动",
        "months": [12, 1, 2],
        "peak": 2,
        "category": "政策会议",
        "trigger": "上年 12 月上旬 ~ 2 月初启动，流动性宽松+数据真空+政策预期；多在两会前结束",
        "confidence": "高",
        "decay": "基本有效",
        "note": "国信证券：平均持续约 40 个交易日，多在两会前结束，结束后市场平均回撤约 22 天。"
                "期间风格均衡、行业轮动加快，小盘与主题更有弹性。",
        "stocks": [
            {"code": "600585", "name": "海螺水泥", "role": "中军", "why": "顺周期开工预期"},
            {"code": "600019", "name": "宝钢股份", "role": "中军", "why": "顺周期代表"},
            {"code": "601899", "name": "紫金矿业", "role": "弹性", "why": "资源+避险双属性"},
            {"code": "600030", "name": "中信证券", "role": "中军", "why": "牛市旗手，躁动期券商常先行"},
            {"code": "601318", "name": "中国平安", "role": "中军", "why": "保险开门红"},
        ],
    },
    {
        "key": "two_sessions",
        "theme": "两会行情",
        "months": [2, 3],
        "peak": 3,
        "category": "政策会议",
        "trigger": "两会 3 月 3-5 日召开，会前及会后 20 天博弈情绪最浓",
        "confidence": "高",
        "decay": "基本有效",
        "note": "顺周期行业胜率更高；主题看新质生产力、数字经济、生育养老。政策落地后往往见光死。",
        "stocks": [
            {"code": "600585", "name": "海螺水泥", "role": "中军", "why": "基建地产政策敏感"},
            {"code": "601669", "name": "中国电建", "role": "中军", "why": "稳增长抓手"},
            {"code": "600050", "name": "中国联通", "role": "弹性", "why": "数字经济/算力主题"},
            {"code": "002415", "name": "海康威视", "role": "中军", "why": "科技政策主题"},
        ],
    },
    {
        "key": "report_season",
        "theme": "年报 / 一季报 + 高送转",
        "months": [11, 12, 1, 2, 3, 4],
        "peak": 4,
        "category": "财报规则",
        "trigger": "11-12 月炒高送转预期 → 1 月业绩预告 → 4 月年报+一季报落地（四月决断）",
        "confidence": "中",
        "decay": "注册制后高送转炒作明显弱化",
        "note": "典型节奏「12 月-1 月布局，预案出来卖」。但注册制下壳价值下降、量化参与，"
                "高送转的纯粹博弈已大幅衰减，业绩预增比高送转更可靠。四月决断：财报与政策双落地，定全年方向。",
        "stocks": [
            {"code": "600519", "name": "贵州茅台", "role": "中军", "why": "分红标杆，年报季情绪锚"},
            {"code": "601398", "name": "工商银行", "role": "中军", "why": "年报分红/填权"},
            {"code": "600036", "name": "招商银行", "role": "中军", "why": "业绩确定性高"},
            {"code": "000651", "name": "格力电器", "role": "弹性", "why": "高分红代表"},
        ],
    },
    {
        "key": "st_cap_rescue",
        "theme": "ST 保壳 / 摘帽",
        "months": [11, 12, 1, 2, 3, 4],
        "peak": 12,
        "category": "财报规则",
        "trigger": "11-12 月突击保壳（12/31 前豁免债务、赠送资产）；1-4 月年报后摘帽",
        "confidence": "低",
        "decay": "注册制后退市常态化，风险显著上升",
        "observe_only": True,
        "note": "历史上的建艺、人乐、越博是套路样本。但注册制下壳价值骤降、退市常态化，"
                "**这类标的风险远大于收益**，仅作为「市场在做什么」的观察，不建议参与。"
                "本模块只列 1 只样本说明现象，不作为推荐。",
        "stocks": [
            {"code": "600079", "name": "ST人福", "role": "观察", "why": "ST 标的风险极高，仅作情绪观察，不建议参与"},
        ],
    },
    {
        "key": "expo",
        "theme": "进博会 / 展会事件",
        "months": [10, 11],
        "peak": 11,
        "category": "展会事件",
        "trigger": "进博会每年 11 月 5-10 日上海；广交会 4 月/10 月；服贸会 9 月；世界互联网大会 11 月乌镇",
        "confidence": "低",
        "decay": "衰减明显，多数一年一波且弱",
        "note": "上海本地股、自贸港、跨境电商、农业贸易。日期固定 → 市场提前埋伏 → 落地常高开低走，"
                "是典型的「越确定越见光死」。",
        "stocks": [
            {"code": "601888", "name": "中国中免", "role": "中军", "why": "免税+消费进口主线"},
            {"code": "600278", "name": "东方创业", "role": "弹性", "why": "上海本地贸易股，进博会概念常客"},
            {"code": "600837", "name": "海通证券", "role": "中军", "why": "上海本地金融"},
        ],
    },
    {
        "key": "double11",
        "theme": "双十一 / 电商物流",
        "months": [9, 10, 11],
        "peak": 10,
        "category": "展会事件",
        "trigger": "9 月底-10 月预热，11 月 11 日大促",
        "confidence": "中",
        "decay": "衰减中（大促常态化后弹性下降）",
        "note": "电商、快递、美妆、直播。物流股通常在 10 月启动、11 月上旬兑现。",
        "stocks": [
            {"code": "002352", "name": "顺丰控股", "role": "龙头", "why": "快递龙头，双十一件量弹性"},
            {"code": "600233", "name": "圆通速递", "role": "弹性", "why": "电商件占比高"},
            {"code": "002120", "name": "韵达股份", "role": "弹性", "why": "电商件弹性标的"},
            {"code": "601888", "name": "中国中免", "role": "中军", "why": "免税大促受益"},
        ],
    },
    {
        "key": "heating",
        "theme": "燃气 / 迎峰度冬",
        "months": [10, 11, 12, 1],
        "peak": 11,
        "category": "淡旺季",
        "trigger": "北方供暖季（11 月 15 日前后）+ 寒潮驱动，天然气/煤炭需求",
        "confidence": "中",
        "decay": "看天气，暖冬年份失效",
        "note": "「北风一吹寒气来，燃气能源往上飘」。核心变量是气温与 LNG 价格，暖冬年份会完全失效。",
        "stocks": [
            {"code": "600803", "name": "新奥股份", "role": "龙头", "why": "天然气一体化龙头"},
            {"code": "601139", "name": "深圳燃气", "role": "中军", "why": "城燃代表"},
            {"code": "002267", "name": "陕天然气", "role": "弹性", "why": "管网+城燃"},
            {"code": "600028", "name": "中国石化", "role": "中军", "why": "天然气+炼化"},
        ],
    },
    {
        "key": "tourism",
        "theme": "旅游 / 酒店（黄金周档期）",
        "months": [9, 10, 12, 1],
        "peak": 9,
        "category": "淡旺季",
        "trigger": "9 月炒国庆档；12 月-1 月炒春节出行",
        "confidence": "中",
        "decay": "衰减中",
        "note": "老黄历「九月：十一黄金人未动，旅游酒店先出发」——这里的「黄金」指黄金周，不是黄金股。"
                "出行数据是唯一硬验证，纯预期炒作弹性有限。",
        "stocks": [
            {"code": "601888", "name": "中国中免", "role": "龙头", "why": "免税+出行双属性"},
            {"code": "600258", "name": "首旅酒店", "role": "中军", "why": "酒店龙头"},
            {"code": "600754", "name": "锦江酒店", "role": "中军", "why": "酒店连锁"},
            {"code": "603199", "name": "九华旅游", "role": "弹性", "why": "景区标的"},
        ],
    },
    {
        "key": "military",
        "theme": "军工 / 航展阅兵",
        "months": [8, 9, 10, 11, 12],
        "peak": 11,
        "category": "展会事件",
        "trigger": "8 月 1 日建军节；珠海航展（双数年，2026 年第十六届在 12 月 7-13 日）；阅兵（特定年份 9 月 3 日）",
        "confidence": "中",
        "decay": "看事件年份，平时弱",
        "note": "机构一般把 8 月底到航展前当作布局窗口。航展、阅兵是唯一能带来明确催化的节点，"
                "其他时间军工以外贸订单和十五五规划为主线。",
        "stocks": [
            {"code": "600760", "name": "中航沈飞", "role": "龙头", "why": "歼击机总装，军工情绪核心"},
            {"code": "000768", "name": "中航西飞", "role": "中军", "why": "大飞机+运输机"},
            {"code": "600893", "name": "航发动力", "role": "中军", "why": "航空发动机唯一总装"},
            {"code": "002179", "name": "中航光电", "role": "弹性", "why": "高端元器件，外贸弹性"},
            {"code": "600038", "name": "中直股份", "role": "弹性", "why": "直升机"},
        ],
    },
    {
        "key": "movie",
        "theme": "影视 / 贺岁春节档",
        "months": [12, 1, 2],
        "peak": 1,
        "category": "淡旺季",
        "trigger": "12 月贺岁档 → 1-2 月春节档（7 天票房是全年情绪高点）",
        "confidence": "低",
        "decay": "衰减明显，单片驱动为主",
        "note": "老黄历「一月：A股直奔影院百货铺」。但现在影视股更看单片票房，"
                "板块整体联动弱化，题材辨识度高但胜率不稳。",
        "stocks": [
            {"code": "002739", "name": "儒意电影", "role": "中军", "why": "院线龙头，档期弹性"},
            {"code": "300251", "name": "光线传媒", "role": "弹性", "why": "爆款单片驱动"},
            {"code": "002027", "name": "分众传媒", "role": "中军", "why": "广告投放受益"},
        ],
    },
    {
        "key": "flu",
        "theme": "流感季 / 医药",
        "months": [11, 12, 1],
        "peak": 12,
        "category": "淡旺季",
        "trigger": "冬春季呼吸道疾病高发（11 月-次年 1 月），流感疫苗/感冒药/药店",
        "confidence": "中",
        "decay": "看疫情强度",
        "note": "典型的「跟着新闻走」题材，强度完全取决于当年流感/支原体等实际流行程度。",
        "stocks": [
            {"code": "600276", "name": "恒瑞医药", "role": "中军", "why": "医药一哥，板块情绪锚"},
            {"code": "000538", "name": "云南白药", "role": "中军", "why": "中药+消费"},
            {"code": "600196", "name": "复星医药", "role": "弹性", "why": "疫苗+药品"},
            {"code": "603259", "name": "药明康德", "role": "中军", "why": "CXO，弹性大"},
        ],
    },
    {
        "key": "golden_sep",
        "theme": "金九银十 / 周期开工",
        "months": [3, 4, 9, 10],
        "peak": 9,
        "category": "淡旺季",
        "trigger": "3-4 月金三银四（基建地产开工）；9-10 月金九银十（施工+消费旺季）",
        "confidence": "中",
        "decay": "地产链弱化后弹性下降",
        "note": "水泥、钢铁、工程机械、民爆。地产投资下行后，这个规律的弹性明显不如 2015-2020 年，"
                "现在更多看基建和出口。",
        "stocks": [
            {"code": "600585", "name": "海螺水泥", "role": "龙头", "why": "水泥绝对龙头，开工旺季先锋"},
            {"code": "600019", "name": "宝钢股份", "role": "中军", "why": "钢铁龙头"},
            {"code": "000425", "name": "徐工机械", "role": "弹性", "why": "工程机械，开工弹性"},
            {"code": "600031", "name": "三一重工", "role": "中军", "why": "挖机龙头，销量数据可验证"},
        ],
    },
]

# 生肖按当前年推算，不写死在 THEMES 里，避免每年改表
ZODIAC_ANIMALS = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]

CATEGORY_ORDER = ["政策会议", "淡旺季", "财报规则", "展会事件", "玄学情绪"]
CONFIDENCE_ORDER = {"高": 0, "中": 1, "低": 2}
GRADE_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3}


def _grade_order(grade: str | None) -> int:
    return GRADE_ORDER.get(grade or "D", 3)


def _num(v, digits: int | None = None):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(n) or math.isinf(n):
        return None
    return round(n, digits) if digits is not None else n


def _market_prefix(code: str) -> str:
    code = str(code).zfill(6)
    return "sh" if code[0] in "569" else "sz"


def zodiac_for_year(year: int) -> str:
    """公历年份对应的生肖。2020=鼠，2026=马，2027=羊。"""
    return ZODIAC_ANIMALS[(year - 2020) % 12]


def spring_festival(year: int) -> str | None:
    return SPRING_FESTIVAL.get(year) or SPRING_FESTIVAL.get(year - 1)


def _days_to_spring_festival(today: date) -> tuple[int | None, str | None]:
    """距下一个春节的天数（正数=还没到，负数=已过）。"""
    candidates = []
    for y in (today.year, today.year + 1):
        sf = SPRING_FESTIVAL.get(y)
        if sf:
            candidates.append(sf)
    for sf in sorted(candidates):
        d = date.fromisoformat(sf)
        if d >= today:
            return (d - today).days, sf
    if candidates:
        sf = max(candidates)
        return (date.fromisoformat(sf) - today).days, sf
    return None, None


def fetch_quotes(codes: list[str]) -> dict[str, dict]:
    """腾讯批量个股行情。字段：名称/现价/涨跌/换手/量比/流通市值/总市值。"""
    out: dict[str, dict] = {}
    uniq = sorted({str(c).zfill(6) for c in codes})
    sess = requests.Session()
    sess.headers.update({"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"})
    for i in range(0, len(uniq), 50):
        part = uniq[i : i + 50]
        syms = ",".join(_market_prefix(c) + c for c in part)
        resp = sess.get(TENCENT_QUOTE_URL + syms, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="ignore")
        for line in text.splitlines():
            line = line.strip()
            if '="' not in line:
                continue
            left, right = line.split('="', 1)
            parts = right.rstrip('";').split("~")
            if len(parts) < 50:
                continue
            code = str(parts[2] or left.split("_")[-1][-6:]).zfill(6)

            def f(idx: int):
                raw = parts[idx] if idx < len(parts) else ""
                try:
                    return float(raw)
                except (TypeError, ValueError):
                    return None

            price = f(3)
            prev = f(4)
            capped = f(14)  # 涨停价 or 跌停价 区域，仅用于识别
            change_pct = f(32)
            turnover = f(38)
            float_cap = f(44)  # 流通市值（亿元）
            total_cap = f(45)
            vr = f(49)  # 量比
            out[code] = {
                "name": (parts[1] or "").replace(" ", ""),
                "price": _num(price, 2),
                "change_pct": _num(change_pct, 2),
                "turnover": _num(turnover, 2),
                "float_cap": _num(float_cap, 1),
                "total_cap": _num(total_cap, 1),
                "volume_ratio": _num(vr, 2),
                "date": (parts[30] or "")[:8],
                "limit_price": _num(capped, 2),
                "prev_close": _num(prev, 2),
            }
    return out


def _cur_month(today: date) -> int:
    return today.month


def _window_state(months: list[int], peak: int | None, month: int) -> dict:
    """判断当前月相对该题材窗口的位置。

    状态含义（页面按此排序）：
    - 高潮月：本月就是历史高潮月（情绪最满，也是最容易兑现的位置）
    - 冲刺期：在窗口内且 1~2 个月内到高潮
    - 窗口内：在窗口内但离高潮还远（启动/预热阶段）
    - 即将进入：不在窗口内，1 个月内进入
    - 已过窗口：窗口已过
    """
    if not months:
        return {"in_window": False, "state": "已过窗口", "months_away": 0, "label": "—"}
    peak = peak or months[0]
    in_window = month in months
    if not in_window:
        # 环形距离：取离当前月最近的窗口月
        deltas = []
        for m in months:
            d = (m - month) % 12
            deltas.append(d if d <= 6 else d - 12)
        nearest = min(deltas, key=abs) if deltas else 0
        if nearest > 0:
            state = "即将进入" if nearest <= 1 else "未到窗口"
            return {"in_window": False, "state": state, "months_away": nearest,
                    "label": f"{nearest} 个月后进入" if nearest <= 1 else f"距窗口 {nearest} 个月"}
        return {"in_window": False, "state": "已过窗口", "months_away": nearest,
                "label": f"{abs(nearest)} 个月前已过"}
    if month == peak:
        return {"in_window": True, "state": "高潮月", "months_away": 0, "label": "本月为高潮月"}
    peak_delta = (peak - month) % 12
    if peak_delta <= 2:
        return {"in_window": True, "state": "冲刺期", "months_away": 0,
                "label": f"{peak_delta} 个月后到高潮"}
    return {"in_window": True, "state": "窗口内", "months_away": 0, "label": "处于窗口内"}


def _build_themes(month: int, today: date) -> list[dict]:
    """展开 THEMES，并动态填充生肖题材。"""
    cur_zodiac = zodiac_for_year(today.year)
    next_zodiac = zodiac_for_year(today.year + 1)
    out: list[dict] = []
    for t in THEMES:
        item = dict(t)
        if t["key"] == "zodiac":
            soul = ZODIAC_SOULS.get(next_zodiac) or {}
            # 生肖股按定义就是小市值纯情绪标的，统一标「弹性」，
            # 这样回测的弹性票口径能独立成一档
            item["stocks"] = [
                {"code": c, "name": "", "role": "弹性",
                 "why": f"{next_zodiac}年名字带「{next_zodiac}」或谐音、历史被反复炒作的标的"}
                for c in (soul.get("codes") or [])
            ]
            item["theme"] = f"生肖概念（{next_zodiac}年 · {today.year + 1}）"
            item["note"] = (
                f"当前是{cur_zodiac}年，市场炒的是**次年{next_zodiac}**的生肖。"
                + (soul.get("note") or "")
                + " 纯情绪博弈：选小市值+低价+名字带字，与基本面无关；退潮后平均回撤超六成。"
            )
            # 生肖启动逐年提前：最近三年首波多在 9-10 月
            item["months"] = [9, 10, 11, 12, 1]
        out.append(item)
    return out


def _attach_backtest(filled: list[dict]) -> dict:
    """把历史窗口验证结果挂到题材上。失败不影响主流程（页面只是少一块统计）。"""
    try:
        from calendar_backtest import build as build_backtest
        from calendar_backtest import load_cached
        from calendar_backtest import attach_period_changes as _apc
        from calendar_backtest import load_klines as _lk

        payload_for_bt = {"themes": filled}
        cached = load_cached()
        # 题材/个股池变化时才重算，否则复用缓存（回测要拉几十只日K，较慢）
        # SCHEMA 变了就强制重算，避免旧缓存缺字段（如后来加的 elastic 口径）
        keys_now = sorted((t.get("key") or "") for t in filled)
        same_keys = bool(cached) and sorted(cached.get("results", {}).keys()) == keys_now
        same_schema = bool(cached) and cached.get("schema") == BACKTEST_SCHEMA
        if same_keys and same_schema:
            bt = cached
        else:
            bt = build_backtest(payload_for_bt, force=False)
        results = bt.get("results") or {}
        # 注意：即便复用回测缓存，也要重新算 5/10/30 日涨跌
        # （那些是当前价格相关，不能跟着月度回测一起缓存几天）
        codes = sorted({
            str(s.get("code")).zfill(6)
            for t in filled for s in (t.get("stocks") or [])
        })
        try:
            klines, _errs = _lk(codes, force=False)
            for t in filled:
                _apc(t.get("stocks") or [], klines)
        except Exception:  # noqa: BLE001
            pass
        for t in filled:
            r = results.get(t.get("key") or "") or {}
            t["backtest"] = r
            t["data_grade"] = r.get("grade") or "D"
            t["data_grade_note"] = r.get("grade_note") or ""
        return bt
    except Exception as exc:  # noqa: BLE001
        for t in filled:
            t.setdefault("backtest", {})
            t.setdefault("data_grade", "D")
            t.setdefault("data_grade_note", f"回测不可用:{exc}")
        return {"results": {}, "errors": [str(exc)]}


def _rank_key(theme: dict) -> tuple:
    st = theme.get("window") or {}
    order_state = {
        "高潮月": 0, "冲刺期": 1, "窗口内": 2,
        "即将进入": 3, "未到窗口": 4, "已过窗口": 5,
    }
    return (
        order_state.get(st.get("state") or "", 9),
        # 仅作观察的题材（如 ST）排在同状态最后，避免被当成推荐
        1 if theme.get("observe_only") else 0,
        CONFIDENCE_ORDER.get(theme.get("confidence") or "中", 1),
        theme.get("key") or "",
    )


def view_for_month(payload: dict, month: int) -> dict:
    """基于已缓存的 payload，重算「假如现在是 N 月」的窗口状态。

    这样前端切换月份不用重新抓行情：行情/个股/回测都是缓存的，
    只有 `window` 状态和排序随所选月份变化，可用来提前布局。
    """
    if not payload:
        return {}
    month = max(1, min(12, int(month)))
    themes = payload.get("themes") or []
    out: list[dict] = []
    for t in themes:
        item = dict(t)
        item["window"] = _window_state(t.get("months") or [], t.get("peak"), month)
        out.append(item)
    out.sort(key=lambda t: (_rank_key(t)[0], _rank_key(t)[1], _grade_order(t.get("data_grade"))))

    in_window = [t for t in out if (t.get("window") or {}).get("state") in ("高潮月", "冲刺期", "窗口内")]
    upcoming = [t for t in out if (t.get("window") or {}).get("state") in ("即将进入", "未到窗口")]

    view = dict(payload)
    view["month"] = month
    view["month_label"] = f"{month} 月"
    view["themes"] = out
    view["active_count"] = len(in_window)
    view["upcoming_count"] = len(upcoming)
    view["view_month"] = month
    view["is_current_month"] = month == payload.get("month")
    peak = [t for t in out if (t.get("window") or {}).get("state") == "高潮月"]
    names = [t["theme"] for t in in_window]
    if peak:
        title = f"{month} 月：{'、'.join(t['theme'] for t in peak)} 处于高潮月"
        cls = "alert"
    elif names:
        title = f"{month} 月：{'、'.join(names[:3])} 处于窗口内"
        cls = "watch"
    else:
        title = f"{month} 月：日历题材处于淡季"
        cls = "ok"
    days_to_sf = payload.get("days_to_spring_festival")
    sub = (
        f"距 {payload.get('next_zodiac') or ''}年春节 {days_to_sf} 天"
        if isinstance(days_to_sf, int) and days_to_sf > 0
        else "按所选月份的窗口与催化事件排序"
    )
    if not view["is_current_month"]:
        sub = "（预览模式 · 非当前月）" + sub
    view["banner"] = {"title": title, "cls": cls, "sub": sub, "count": len(in_window)}
    return view


def build_payload(force: bool = False) -> dict:
    del force
    today = date.today()
    month = _cur_month(today)
    themes = _build_themes(month, today)

    all_codes = [s["code"] for t in themes for s in t.get("stocks") or []]
    quotes: dict[str, dict] = {}
    errors: list[str] = []
    try:
        quotes = fetch_quotes(all_codes)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"quotes:{exc}")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if quotes:
        try:
            (RAW_DIR / "quotes.json").write_text(
                json.dumps({"saved_at": datetime.now().isoformat(timespec="seconds"), "quotes": quotes},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    # 填行情与个股名
    filled: list[dict] = []
    for t in themes:
        item = dict(t)
        item["window"] = _window_state(t.get("months") or [], t.get("peak"), month)
        stocks = []
        for s in t.get("stocks") or []:
            code = str(s["code"]).zfill(6)
            q = quotes.get(code) or {}
            name = s.get("name") or q.get("name") or code
            if (not s.get("name")) and q.get("name"):
                name = q["name"]
            stocks.append({
                **s,
                "code": code,
                "name": name,
                "price": q.get("price"),
                "change_pct": q.get("change_pct"),
                "turnover": q.get("turnover"),
                "float_cap": q.get("float_cap"),
                "volume_ratio": q.get("volume_ratio"),
                "ok": q.get("price") is not None,
            })
        item["stocks"] = stocks
        item["ok_count"] = sum(1 for s in stocks if s.get("ok"))
        filled.append(item)

    filled.sort(key=_rank_key)
    bt_payload = _attach_backtest(filled)
    # 加完回测再排一次：同状态下数据强的排前面
    filled.sort(key=lambda t: (_rank_key(t)[0], _rank_key(t)[1], _grade_order(t.get("data_grade"))))

    days_to_sf, sf_date = _days_to_spring_festival(today)
    cur_zodiac = zodiac_for_year(today.year)
    next_zodiac = zodiac_for_year(today.year + 1)

    in_window = [t for t in filled if (t.get("window") or {}).get("state") in ("高潮月", "冲刺期", "窗口内")]
    upcoming = [t for t in filled if (t.get("window") or {}).get("state") == "即将进入"]

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "today": today.isoformat(),
        "month": month,
        "month_label": f"{month} 月",
        "current_zodiac": cur_zodiac,
        "next_zodiac": next_zodiac,
        "days_to_spring_festival": days_to_sf,
        "spring_festival": sf_date,
        "themes": filled,
        "active_count": len(in_window),
        "upcoming_count": len(upcoming),
        "active_themes": [
            {"theme": t["theme"], "state": t["window"]["state"], "confidence": t.get("confidence")}
            for t in in_window
        ],
        "backtest_meta": {
            "window_years": (bt_payload or {}).get("window_years"),
            "min_samples": (bt_payload or {}).get("min_samples"),
            "generated_at": (bt_payload or {}).get("generated_at"),
            "grade_counts": _grade_counts(filled),
        },
        "banner": _banner(month, in_window, days_to_sf, next_zodiac),
        "disclaimer": "日历效应只是历史胜率，不是每年都灵；仅供研究，不构成投资建议。",
        "source_note": (
            "行情（价格/涨跌/换手/量比/市值）来自腾讯行情；题材与个股映射为人工维护的精选池，"
            "与历史上真正走出行情、被反复引用的「有辨识度」名字对齐，不用边缘标的凑数。"
        ),
        "errors": errors[:10],
    }
    save_payload_cache(payload)
    return payload


def _banner(month: int, in_window: list[dict], days_to_sf: int | None, next_zodiac: str) -> dict:
    names = [t["theme"] for t in in_window]
    peak = [t["theme"] for t in in_window if t["window"]["state"] == "高潮月"]
    if peak:
        title = f"{month} 月：{'、'.join(peak)} 处于高潮月"
        cls = "alert"
    elif names:
        title = f"{month} 月：{'、'.join(names[:3])} 处于窗口内"
        cls = "watch"
    else:
        title = f"{month} 月：日历题材处于淡季"
        cls = "ok"
    bits = []
    if days_to_sf is not None:
        if days_to_sf > 0:
            bits.append(f"距 {next_zodiac}年春节 {days_to_sf} 天")
        else:
            bits.append(f"春节已过 {abs(days_to_sf)} 天")
    sub = "；".join(bits) if bits else "以当月窗口与催化事件排序"
    return {"title": title, "cls": cls, "sub": sub, "count": len(in_window)}


def _grade_counts(themes: list[dict]) -> dict[str, int]:
    out = {"A": 0, "B": 0, "C": 0, "D": 0}
    for t in themes:
        g = t.get("data_grade") or "D"
        out[g] = out.get(g, 0) + 1
    return out


def save_payload_cache(payload: dict) -> None:
    FULL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PAYLOAD_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PAYLOAD_CACHE)


def load_payload_cache() -> dict | None:
    if not PAYLOAD_CACHE.exists():
        return None
    try:
        data = json.loads(PAYLOAD_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def refresh_full(quiet: bool = False) -> dict:
    """统一全量刷新入口：由 update.run_update / POST /api/refresh 调用。"""
    started = time.perf_counter()
    payload = build_payload(force=True)
    elapsed = time.perf_counter() - started
    themes = payload.get("themes") or []
    note = {
        "ok": bool(themes),
        "month": payload.get("month"),
        "active": payload.get("active_count"),
        "themes": len(themes),
        "stocks": sum(len(t.get("stocks") or []) for t in themes),
        "seconds": round(elapsed, 2),
        "error": "；".join(payload.get("errors") or []),
    }
    if not quiet:
        print(
            f"[全量] 日历题材 {payload.get('month_label')} · "
            f"{note['themes']} 个题材 / {note['stocks']} 只个股 · "
            f"窗口内 {note['active']} 个 {elapsed:.1f}s"
        )
    return note