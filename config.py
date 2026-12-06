# -*- coding: utf-8 -*-
"""指数清单与计算参数。

数据源：韭圈儿 funddb 公开接口（日频 PE / PB / 收盘价）。
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# 打包成桌面应用后代码目录只读，数据与报告目录通过环境变量指向可写位置
DATA_DIR = Path(os.environ.get("A_SHARE_DATA_DIR") or (ROOT / "data"))
OUT_DIR = Path(os.environ.get("A_SHARE_OUTPUT_DIR") or (ROOT / "output"))

# 指数代码使用 funddb 的格式：000300.SH / 932000.CSI / 881001.WI / 899050.BJ
# data_start 仅用于“接口会回填指数发布前模拟历史”的指数，避免把回填数据算进分位。
INDICES = [
    {"name": "上证50",       "code": "000016.SH", "group": "大盘",   "order": 1},
    {"name": "沪深300",      "code": "000300.SH", "group": "大盘",   "order": 2},
    {"name": "中证A500",     "code": "000510.SH", "group": "大盘",   "order": 3,
     "data_start": "2024-09-23"},
    {"name": "中证800",      "code": "000906.SH", "group": "大盘",   "order": 4},
    {"name": "上证180",      "code": "000010.SH", "group": "大盘",   "order": 5},
    {"name": "中证100",      "code": "000903.SH", "group": "大盘",   "order": 6},
    {"name": "中证A50",      "code": "930050.CSI","group": "大盘",   "order": 7},
    {"name": "深证100",      "code": "399330.SZ", "group": "大盘",   "order": 8},
    {"name": "上证指数",     "code": "000001.SH", "group": "大盘",   "order": 9},

    {"name": "中证500",      "code": "000905.SH", "group": "中小盘", "order": 10},
    {"name": "中证1000",     "code": "000852.SH", "group": "中小盘", "order": 11},
    {"name": "中证2000",     "code": "932000.CSI","group": "中小盘", "order": 12},
    {"name": "国证2000",     "code": "399303.SZ", "group": "中小盘", "order": 13},
    {"name": "上证380",      "code": "000009.SH", "group": "中小盘", "order": 14},

    {"name": "创业板指",     "code": "399006.SZ", "group": "成长",   "order": 15},
    {"name": "科创50",       "code": "000688.SH", "group": "成长",   "order": 16},
    {"name": "北证50",       "code": "899050.BJ", "group": "成长",   "order": 17},
    {"name": "创业板50",     "code": "399673.SZ", "group": "成长",   "order": 18},
    {"name": "科创板100",    "code": "000698.SH", "group": "成长",   "order": 19},

    {"name": "中证全指",     "code": "000985.CSI","group": "全市场", "order": 20},
    {"name": "万得全A",      "code": "881001.WI", "group": "全市场", "order": 21},
    {"name": "深证成指",     "code": "399001.SZ", "group": "全市场", "order": 22},
]

# 估值分位窗口（年）
WINDOW_YEARS = 10

# 均线周期：15 / 30 / 60 / 120 日，可在页面手动切换显示
MA_PERIODS = (15, 30, 60, 120)
DEFAULT_MA = 120

# 历史快照最多保留年数（温度轨迹可看近二十年；分位计算仍用 WINDOW_YEARS）
HISTORY_YEARS = 20

# 计算温度所需的最少交易日数量（约一年）
MIN_POINTS = 250

# 温度分区阈值
TEMP_LOW = 30
TEMP_HIGH = 70

# 阶段判定：|偏离率| < 死区 → 震荡期；否则按偏离正负分箱（单位 %）
TREND_FLAT = 0.0
TREND_DEADBAND = 1.0

# 短历史警示：窗口不足该年数时标注「分位不稳定」
SHORT_HISTORY_YEARS = 8.5

# PE/PB 分位差（百分点）达到该值时提示背离
PCT_DIVERGE = 25.0

# ---------- 展示色 token ----------
# 方向色（A股习惯：红涨绿跌）；估值热力仍用凉绿/热红，二者语义分开
COLOR_UP = "#e05252"
COLOR_DOWN = "#0e9f6e"
COLOR_FLAT = "#6b7280"

COLOR_TEMP_LOW = "#0e9f6e"
COLOR_TEMP_MID = "#d9a21b"
COLOR_TEMP_HIGH = "#e05252"

ZONE_COLORS = {
    "低估": COLOR_TEMP_LOW,
    "正常": COLOR_TEMP_MID,
    "高估": COLOR_TEMP_HIGH,
}

STAGE_COLORS = {
    "低估期": COLOR_TEMP_LOW,
    "复苏期": "#2563eb",
    "牛市期": COLOR_TEMP_MID,
    "高估期": COLOR_TEMP_HIGH,
    "回撤期": "#c2410c",
    "调整期": "#7c6bb0",
    "震荡期": "#64748b",
    "数据不足": "#9ca3af",
}

STAGE_BG_COLORS = {
    "低估期": "#e8f7f1",
    "复苏期": "#eaf2ff",
    "牛市期": "#fff9e6",
    "高估期": "#fdecec",
    "回撤期": "#fff1e7",
    "调整期": "#f3eefb",
    "震荡期": "#f1f5f9",
    "数据不足": "#f3f4f6",
}

MA_COLORS = {
    15: "#f59e0b",
    30: "#10b981",
    60: "#6366f1",
    120: "#ef4444",
}

# 本地应用
APP_HOST = "127.0.0.1"
APP_PORT = 8765
MARKET_CLOSE_HOUR = 15
MARKET_CLOSE_MINUTE = 0
MARKET_OPEN_HOUR = 9
MARKET_OPEN_MINUTE = 30

# 请求间隔（秒），对公开接口保持克制
REQUEST_INTERVAL = 0.35
REQUEST_RETRIES = 3
REQUEST_TIMEOUT = 25

# 数据源
API_BASE = "https://ai2.jiucaishuo.com/api"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " \
             "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
REFERER = "https://funddb.cn/"
