# A股宽基指数估值温度

一个只覆盖 A 股宽基指数的本地估值监测工具：用 PE / PB 的十年历史分位合成“估值温度”，叠加 15 / 30 / 60 / 120 日均线偏离率，把每个指数放进“温度 × 趋势”坐标与阶段分箱里；每个交易日 17:30 后自动检查并按规则抓取，每日快照存入本地 SQLite、最多保留二十年；另有首页嵌入的创业板/中证红利比值、一图流、平均股价、ETF 规模、国家队、美联储观察等；可通过 Electron 打包成桌面应用。

本文档以当前代码实现为准，未实现的内容不会出现在这里。

**仓库地址：** https://github.com/RobbyPan/A-.git

---

## 给另一台电脑 / AI Agent：一键装好

在任意 Windows 电脑上，把下面整段提示词发给 Cursor 等 Agent 即可（Agent 会读 `AGENTS.md` 并执行安装）：

```text
请从 https://github.com/RobbyPan/A-.git 克隆并完整安装「A股宽基指数估值温度」。
先读 AGENTS.md 与 README 安装章节，然后执行：
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
装好后用浏览器打开终端提示的本地地址（默认 http://127.0.0.1:8765）。
```

### 人工快速安装

前置：Windows 10/11、[Python 3.10+](https://www.python.org/downloads/)（勾选 Add to PATH）。桌面版另需 [Node.js LTS](https://nodejs.org/)。

```powershell
git clone https://github.com/RobbyPan/A-.git
cd A-
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

- 只装依赖不启动：`.\setup.ps1 -NoStart`
- 启动 Electron 桌面版：`.\setup.ps1 -Desktop`
- 或双击 `setup.bat` / 已有 venv 时用 `run.bat`

手动等价步骤：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

更细的 Agent 约束、冒烟检查与排障见 [`AGENTS.md`](./AGENTS.md)。

---

## 目录

0. [给另一台电脑 / AI Agent：一键装好](#给另一台电脑--ai-agent一键装好)
1. [项目结构](#1-项目结构)
2. [数据源与指数覆盖](#2-数据源与指数覆盖)
3. [指标与算法](#3-指标与算法)
4. [低估 / 高估与阶段判定](#4-低估--高估与阶段判定)
5. [取数与更新规则](#5-取数与更新规则)
6. [本地数据留存与清理](#6-本地数据留存与清理)
7. [比值监测与回测口径](#7-比值监测与回测口径)
8. [页面结构与交互](#8-页面结构与交互)
9. [HTTP 接口](#9-http-接口)
10. [启动方式](#10-启动方式)
11. [Electron 桌面应用与打包](#11-electron-桌面应用与打包)
12. [已知限制](#12-已知限制)
13. [更新记录](#13-更新记录) · 详见 [`CHANGELOG.md`](./CHANGELOG.md)

---

## 1. 项目结构

```
A-/
├─ AGENTS.md               给 AI Agent 的安装提示词与约束（换机必读）
├─ setup.ps1 / setup.bat   一键创建 venv、装依赖、可选启动
├─ config.py               指数清单、窗口、均线、阈值、路径等全部参数
├─ data_fetch.py           funddb 接口抓取、清洗、本地 CSV 缓存与失败回退
├─ compute.py              温度、分位、均线偏离、阶段、历史快照计算
├─ store.py                SQLite 快照库、state.json、裁剪与清理
├─ update.py               一次完整更新：抓取 → 计算 → 回填快照 → 落库 → 生成报告
├─ render.py               首页 HTML（象限、卡片、明细表、均线切换、轮询）
├─ history_view.py         历史数据页（时间范围、曲线、明细、清理、CSV）
├─ ratio.py / ratio_view.py          创业板/中证红利比值计算与首页嵌入模块
├─ us_themes.py / us_themes_view.py  美股主题 ETF 收盘涨跌
├─ high_div.py / high_div_view.py    高股息分档买点（稳健/平衡/周期）
├─ wave_charts.py / wave_charts_view.py  波浪形态图（五指数五浪+A浪、四形态推演、结构告警）
├─ calendar_themes.py / calendar_themes_view.py  日历题材（当月窗口、代表个股、衰减提示）
├─ calendar_backtest.py     日历题材窗口的历史回测（近 5 年月度样本 → A–D 评级）
├─ rotation_study.py / rotation_relay.py  板块轮动研究脚本（震荡期轮动覆盖度 / 接力指标）
├─ avg_price.py / avg_price_view.py  A股平均股价（800005）K线
├─ etf_scale.py / etf_scale_view.py  ETF 规模相关页
├─ guojia_dui.py / guojia_dui_view.py 国家队相关页
├─ fed.py / fed_view.py              美联储观察（议息概率 / 指标 / FOMC 日历）
├─ full_modules.py         外围模块统一全量刷新注册表（新增模块必改）
├─ glossary.py             名词解释
├─ onecard.py              一图流 PNG 生成
├─ trading_calendar.py     A股交易日历（周末 + 法定节假日）
├─ app.py                  Flask 本地应用、后台更新线程、全部 HTTP 接口
├─ tests/                  最小单测（python -m unittest）
├─ skills/wave-charts/     波浪图生成规范（Agent 复现同一套五张图时必读）
├─ seed/                   离线种子数据（如 800005 K线）
├─ static/                 前端静态资源（echarts 等）
├─ run.bat                 浏览器模式启动脚本（可选）
├─ requirements.txt        Python 依赖
├─ output/                 报告与图片（运行后生成，不入库）
├─ data/                   history.db、state.json、raw/*.csv（运行后生成，不入库）
└─ desktop/                Electron 工程
   ├─ main.js              启动 Python 后端、加载页面、退出清理
   ├─ package.json         依赖与 electron-builder 打包配置
   ├─ scripts/
   │  ├─ run-builder.js    带国内镜像的 electron-builder 入口
   │  └─ afterPack.js      打包后用 rcedit 写入图标
   ├─ build/icon.ico       应用图标（另附 icon.png）
   ├─ .npmrc / .gitignore
   └─ dist/                安装包与免安装版产物（不入库）
```

参数集中在 `config.py`：

| 参数 | 值 | 含义 |
|---|---|---|
| `WINDOW_YEARS` | 10 | 估值分位回看窗口 |
| `MA_PERIODS` | 15, 30, 60, 120 | 全部均线周期 |
| `DEFAULT_MA` | 120 | 阶段判定、象限默认纵轴、卡片默认阶段 |
| `HISTORY_YEARS` | 20 | 本地快照最多保留年数（温度轨迹） |
| `MIN_POINTS` | 250 | 计算温度所需最少交易日 |
| `TEMP_LOW` / `TEMP_HIGH` | 30 / 70 | 温度分区阈值 |
| `TREND_FLAT` | 0.0 | 保留字段；实际强弱分界见死区 |
| `TREND_DEADBAND` | 1.0 | \|偏离\| 小于该值（%）→ 震荡期 |
| `SHORT_HISTORY_YEARS` | 8.5 | 窗口不足则标注「分位不稳定」 |
| `PCT_DIVERGE` | 25 | PE/PB 分位差达该值（pp）提示背离 |
| `COLOR_UP` / `COLOR_DOWN` | 红 / 绿 | 方向色（A股红涨绿跌） |
| `SETTLE_HOUR/MINUTE` | 17:30 | 当日数据视为“落定”的时间（在 app.py 中） |
| `RETRY_INTERVAL` | 900 秒 | 抓取失败后的重试间隔 |
| `CHECK_INTERVAL` | 60 秒 | 后台闸门检查间隔 |

`config.py` 还支持两个环境变量，供打包后的桌面应用把可写数据放到用户目录：

- `A_SHARE_DATA_DIR`：数据库、状态、原始缓存的根目录，默认 `项目目录/data`；
- `A_SHARE_OUTPUT_DIR`：报告与图片输出目录，默认 `项目目录/output`。

---

## 2. 数据源与指数覆盖

### 2.1 数据源

韭圈儿 funddb 的公开接口：

```
GET https://ai2.jiucaishuo.com/api/index-valuation/history
    ?code=<指数代码>&metric=pe|pb&years2=10
```

请求头：

```
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) ... Chrome/120.0 Safari/537.36
Referer:    https://funddb.cn/
```

返回结构：

```json
{
  "series": [
    {"date": "2026-12-01", "value": 13.6691, "close": 4082.2679}
  ],
  "percentile": 62.5,
  "latest": 13.6691,
  "update_time": "2026-12-01"
}
```

`data_fetch.py` 只使用 `series[].date / value / close`，`value` 按指标重命名为 `pe` 或 `pb`；接口自带的 `percentile` 不参与计算，分位一律由本地按同一套规则重算。

### 2.2 指数清单（22 个）

`config.py` 中按 `group` 分组，`order` 决定报告中的展示顺序。

| 分组 | 指数 | 代码 |
|---|---|---|
| 大盘 | 上证50 | 000016.SH |
| 大盘 | 沪深300 | 000300.SH |
| 大盘 | 中证A500 | 000510.SH |
| 大盘 | 中证800 | 000906.SH |
| 大盘 | 上证180 | 000010.SH |
| 大盘 | 中证100 | 000903.SH |
| 大盘 | 中证A50 | 930050.CSI |
| 大盘 | 深证100 | 399330.SZ |
| 大盘 | 上证指数 | 000001.SH |
| 中小盘 | 中证500 | 000905.SH |
| 中小盘 | 中证1000 | 000852.SH |
| 中小盘 | 中证2000 | 932000.CSI |
| 中小盘 | 国证2000 | 399303.SZ |
| 中小盘 | 上证380 | 000009.SH |
| 成长 | 创业板指 | 399006.SZ |
| 成长 | 科创50 | 000688.SH |
| 成长 | 北证50 | 899050.BJ |
| 成长 | 创业板50 | 399673.SZ |
| 成长 | 科创板100 | 000698.SH |
| 全市场 | 中证全指 | 000985.CSI |
| 全市场 | 万得全A | 881001.WI |
| 全市场 | 深证成指 | 399001.SZ |

中证红利 `000922.CSI` 只用于比值页配对，不在主指数清单里。

**中证A500 的特殊处理**：接口会返回指数发布前的模拟历史，因此配置了 `data_start = "2024-09-23"`。`compute._prepare` 在合并 PE/PB 之后、计算均线和分位之前先截断到这个日期，避免把模拟历史算进分位。

### 2.3 抓取与缓存细节

`data_fetch.fetch_series(code, metric, years=10)`：

1. 最多重试 `REQUEST_RETRIES = 3` 次，单次超时 `REQUEST_TIMEOUT = 25` 秒；
2. 每次失败后等待 `1.2 × (attempt + 1)` 秒再试；
3. 成功要求 `series` 至少 10 条，且含 `date`、`value` 字段；
4. 清洗：`date` 转日期、`value` 转数值、`close` 缺失补空列，去掉日期或指标缺失的行，按日期排序去重；
5. 清洗后仍少于 10 条视为失败；
6. 成功立即写缓存 `data/raw/{code}_{metric}.csv`，并间隔 `0.35` 秒再抓下一个，保持请求克制；
7. 三次都失败时读取本地 CSV 作为回退，返回状态 `"cache"`；无缓存则抛错。

报告中每张卡片记录 `source_status`：本次 PE 或 PB 任一用了缓存即标为 `cache`，否则 `live`。

### 2.4 数据发布节奏

接口在收盘后陆续更新，`update_time` 字段可用来判断发布进度。程序不假设“17:30 一定有数据”：抓取后会用返回数据的真实日期与目标交易日比对，不一致就展示最近交易日并继续重试（见第 5 节）。

---

## 3. 指标与算法

### 3.1 数据准备（`compute._prepare`）

对每个指数：

1. PE 与 PB 按 `date` 做 inner join；
2. `close` 取 PE 序列的收盘价，PB 缺失时用 PB 序列补，之后 `ffill().bfill()`；
3. 只保留 `pe > 0` 且 `pb > 0` 的记录；
4. 若指数配置了 `data_start`，截断到该日期；
5. 有效样本少于 `MIN_POINTS = 250` 则报“数据不足”；
6. 计算 4 条均线：

```
MA_p(t) = 最近 p 个交易日收盘价的算术平均，要求满 p 个样本
p ∈ {15, 30, 60, 120}
```

### 3.2 估值温度

回看窗口：

```
window_start = 最新日期 − 10 年
若指数历史不足 10 年，则从上市首日开始
```

分位采用“时间分位”，即历史窗口内不高于当前值的样本占比：

```
pct(x) = 窗口内满足 value <= 当前 value 的样本数 / 窗口样本总数 × 100
```

温度：

```
PE 分位 = pct(PE)
PB 分位 = pct(PB)
温度 = (PE 分位 + PB 分位) / 2
```

取值范围 0–100，越高越贵。

温度日变化 `temp_chg`：用前一交易日的数据，在“去掉最新一行”的窗口内重新算一次 PE/PB 分位，再求温度，与当日温度相减。它是近似值，用于展示方向，不用于阈值判定。

窗口标签 `window_label`：

- 窗口跨度 ≥ 9.85 年：显示“近10年”；
- 否则显示“上市以来（x.x年）”。

### 3.3 均线偏离率

```
偏离率 dev_p = (收盘价 / MA_p − 1) × 100%
```

同时保留均线绝对点位 `ma15 / ma30 / ma60 / ma120` 与偏离率 `dev15 / dev30 / dev60 / dev120`。

`dev_chg` 是默认均线（MA120）偏离率的日变化，仅用于卡片展示。

### 3.4 卡片迷你走势

首页卡片与一图流使用最近 400 个交易日的序列，每行包含：

```
[date, close, ma15, ma30, ma60, ma120]
```

`spark` 由 `compute.compute_index` 生成，前端画收盘价折线、面积与 4 条虚线均线。

---

## 4. 低估 / 高估与阶段判定

### 4.1 温度分区（`zone_of`）

| 条件 | 分区 |
|---|---|
| 温度 < 30 | 低估 |
| 30 ≤ 温度 < 70 | 正常 |
| 温度 ≥ 70 | 高估 |

### 4.2 阶段分箱（`stage_of`）

阶段由“温度 + 指定均线的偏离率”共同决定，是**规则分箱而非周期定论**。默认用 MA120，象限图可切换到任意一条均线重新计算点位颜色；卡片与明细表的阶段始终按 `DEFAULT_MA = 120`。

| 温度 | 偏离率 | 阶段 |
|---|---|---|
| 任意 | \|偏离\| < 1% | 震荡期 |
| < 30 | < −1% | 低估期 |
| < 30 | > +1% | 复苏期 |
| 30–70 | > +1% | 牛市期 |
| 30–70 | < −1% | 调整期 |
| ≥ 70 | > +1% | 高估期 |
| ≥ 70 | < −1% | 回撤期 |
| 偏离率缺失 | — | 数据不足 |

阶段配色：

| 阶段 | 颜色 |
|---|---|
| 低估期 | `#0e9f6e` |
| 复苏期 | `#2563eb` |
| 牛市期 | `#d9a21b` |
| 高估期 | `#e05252` |
| 回撤期 | `#c2410c` |
| 调整期 | `#7c6bb0` |
| 震荡期 | `#64748b` |
| 数据不足 | `#9ca3af` |

方向色（均线偏离、温度日变等）为 A 股习惯：**红涨绿跌**（`COLOR_UP` / `COLOR_DOWN`）；温度条仍是凉绿热红（贵贱），两者语义分开。

均线配色：15 日 `#f59e0b`、30 日 `#10b981`、60 日 `#6366f1`、120 日 `#ef4444`。

### 4.3 象限图

- 横轴：估值温度 0–100，左便宜右贵；
- 纵轴：所选均线的偏离率（%），上强下弱；范围按全部指数、全部均线的实际偏离自适应，至少覆盖 ±5%；
- 背景分区：温度 < 30 绿、30–70 黄、≥ 70 红；纵轴 0 线为虚线；
- 每个均线一个独立图层（`quad-layer`），页面默认只显示 MA120，切换下拉框时显示对应图层；
- 点位颜色按“该均线对应的阶段”计算；
- 指数标签做候选位置 + 矩形碰撞检测 + 白色描边，尽量避免重叠。

温度与阶段的阈值都有明确的经济含义，但均线偏离只描述趋势，不预测收益。

---

## 5. 取数与更新规则

### 5.1 目标交易日 T

`app._latest_closed_session(now)` 从当前时间向前回溯，返回“最近一个已收盘且数据已落定”的交易日：

- 只有交易日才算候选，交易日由 `trading_calendar.is_trading_day` 判断：
  - 周末一律不是交易日；
  - 工作日再用 `chinese_calendar.is_holiday` 排除法定节假日；
  - 日历数据覆盖 2004–2027 年；超出覆盖范围时退回“工作日即交易日”；
- 当日必须已经到 `17:30`，才认为当天数据可能落定；
- 因此：
  - 交易日 17:30 之后，T = 当天；
  - 交易日 17:30 之前，T = 上一个交易日；
  - 周末、节假日晚间与次日早上打开，T 自然落到周五或节前最后一个交易日，不需要特判。

### 5.2 是否抓取：优先级从高到低

后台线程每 60 秒执行一次 `_fetch_decision()`，顺序如下：

1. 算不出 T：不抓，展示已有数据；
2. 本地 `snapshots` 中日期为 T 的**不同指数数量** ≥ 22：不抓，直接展示；部分指数缺失不算完整；
3. 上一次尝试的目标日就是 T，且距 `last_attempt_at` 不足 `RETRY_INTERVAL = 15 分钟`：不抓，提示“约 N 分钟后重试”；
4. 其余情况：抓取 T。

这意味着：

- 盘中打开不会抓取；
- 同一交易日最多每 15 分钟尝试一次；
- 失败不会封死当天窗口，应用挂着会继续补；
- 本地已有完整 T 数据时不发请求。

### 5.3 一次更新的流程（`update.run_update`）

1. `init_db()`，准备输出目录；
2. 逐指数（按 `order`）抓 PE 与 PB；每个指数处理前检查整体截止时间：
   - `180 秒`内未完成则停止后续指数，记录“整体抓取超时”；
3. 每个指数计算温度、均线、阶段；
4. **增量补齐历史快照**：`compute_history` 默认从该指数本地最新日期起补缺失交易日；若库中仍有旧「下跌期」标签，或最早快照晚于保留窗口起点，则本轮全量回填 `HISTORY_YEARS` 年；
5. 汇总 `as_of = max(所有指数的最新日期)`；
6. 计算滞后指数：`date < as_of` 的指数列表；
7. 日期校验：
   - 若给了目标日 T 且 `as_of != T`：生成“目标日尚未更新”的报告，但不把 T 记为成功；
   - 若 `as_of == T` 但有指数滞后：同样生成报告，并在横幅列出滞后指数，继续重试；
   - 两种情况都**不会**把旧日期数据记成 T，快照按各自真实日期入库；
8. 写库、按 `as_of` 裁剪到 `HISTORY_YEARS` 年；
9. 生成 `output/index.html`、`latest.csv`、`latest.json`、`ratios.json`；
10. 按 [`full_modules.py`](./full_modules.py) 统一刷新外围模块（平均股价 / 国家队 / ETF 规模 / 美联储 / 美股主题 / 高股息等），写入 `data/full/*.json`；
11. 写 `state.json`。

### 5.6 外围模块统一全量刷新

首页「刷新数据」、`POST /api/refresh`、`python update.py` 共用同一套 `_refresh_full_modules`。

| 要求 | 说明 |
|---|---|
| `refresh_full(quiet=False)` | 各业务模块实现；内部 `force=True` 拉数并写缓存 |
| 登记注册表 | `FULL_MODULES` 与 `REQUIRED_FULL_KEYS` 同步维护 |
| 页面默认读缓存 | 无缓存时可兜底拉一次；正式更新靠统一刷新 |
| 页内刷新按钮 | 走 `POST /api/refresh`，不要只调本模块 `?refresh=1` |

单测：`python -m unittest tests.test_full_modules`。Agent 约束见 `AGENTS.md` 与 `.cursor/rules/unified-full-refresh.mdc`。

### 5.4 失败与超时

- 单请求：25 秒超时，最多 3 次重试，指数级失败会进入 `failed` 列表，其余指数继续；
- 整体：180 秒截止，避免网络异常时无限挂着；
- 全部指数都失败：本轮不生成报告；应用层记录失败标记并等待下一次重试，接口会返回错误信息；
- 失败标记：`last_attempt_date / last_attempt_at / last_error`；
- 后台下一次检查若未满 15 分钟则等待，满 15 分钟自动再试；
- 失败不会把当天窗口关死，重启应用也会按同一规则继续。

### 5.5 手动刷新

- 首页「刷新数据」调用 `POST /api/refresh`；
- 手动刷新**同样**使用当前 T 做日期校验，不会把旧数据冒充目标日；
- 数据没到目标日时，仍会生成最近交易日的报告并显示横幅，接口返回 `stale: true`；
- 提示页（还没有任何报告时）也有「立即刷新数据」按钮，直接触发生成。

### 5.6 状态与前端轮询

`/api/status` 返回：

```json
{
  "updating": false,
  "message": "本地已有 2026-12-01 完整数据，直接展示",
  "data_date": "2026-12-01",
  "generated_at": "2026-12-02 17:53"
}
```

前端行为：

- 页面加载立即查一次；
- `updating = true` 时每 2 秒查一次，最多 150 次（约 5 分钟），超时提示“更新超时，请点击刷新数据”并停止；
- 数据就绪后：再确认 2 次（间隔 2.5 秒），之后改为 **60 秒一次心跳**，用于发现 17:30 后的自动更新；
- 比较 `data_date` 与 `generated_at` 时统一截断到分钟；
- 需要重载时用 `sessionStorage` 记录“这批新数据已重载过”，同一目标只重载一次，避免时间字段异常导致无限刷新；
- 请求失败最多重试 5 次（间隔 3 秒）后停止。

---

## 6. 本地数据留存与清理

### 6.1 SQLite 快照表

数据库：`data/history.db`（打包后为 `%APPDATA%\a-share-valuation-desktop\data\history.db`）。

表 `snapshots`：

| 字段 | 类型 | 含义 |
|---|---|---|
| `date` | TEXT | 交易日 YYYY-MM-DD |
| `code` | TEXT | 指数代码 |
| `name` | TEXT | 指数名称 |
| `close` | REAL | 收盘点位 |
| `pe` / `pb` | REAL | 当日 PE / PB |
| `pe_pct` / `pb_pct` | REAL | 十年时间分位（%） |
| `temp` | REAL | 估值温度 |
| `ma15/30/60/120` | REAL | 各均线点位 |
| `dev15/30/60/120` | REAL | 各均线偏离率（%） |
| `stage` | TEXT | 按 MA120 判定的阶段 |
| `window_label` | TEXT | 近10年 / 上市以来（x.x年） |

主键 `(date, code)`，另有 `(code, date)` 与 `(date)` 两个索引。写入使用 `INSERT OR REPLACE`，同一天同一指数重复写会覆盖。

### 6.2 状态文件

`data/state.json` 记录：

| 字段 | 含义 |
|---|---|
| `last_attempt_date` | 最近一次尝试的目标交易日 T |
| `last_attempt_at` | 尝试时间（秒级） |
| `last_success_date` | 最近一次完整成功的数据日期 |
| `last_data_date` | 当前展示数据日期 |
| `updated_at` | 最近一次成功更新时间 |
| `last_error` | 最近一次失败/滞后说明 |

写入采用“临时文件 + `os.replace`”，避免半写状态。

### 6.3 历史回填（增量）

`compute_history` 以该指数自身的最新交易日为锚，回溯 `HISTORY_YEARS = 20` 年；若传入 `since`，则只从该日起计算：

- 用 `searchsorted` 定位十年窗口起点；
- 重新计算当日 PE/PB 分位与温度；
- 计算 4 条均线偏离与阶段；
- 生成一行快照。

日常更新只补缺失交易日；`store.needs_full_history_rebuild()` 在检测到旧阶段名「下跌期」时会触发一次全量回填。

### 6.4 自动裁剪

- 启动时：`store.prune()`，以今天为锚；
- 每次更新写库后：`store.prune(as_of)`，以数据日期为锚；
- 截止日 = 锚点 − `365.25 × 2` 天；
- 删除 `date < 截止日` 的全部快照，即从最远的一天开始清除；
- 保留窗口始终是最近 `HISTORY_YEARS` 年。

### 6.5 手动查看与清理

历史页按指数 + 起止日期查询。默认范围为“结束日往前 365 天”，并强制落在最近 `HISTORY_YEARS` 年内：

- 区间 KPI：区间天数、平均温度、低估天数（<30）、高估天数（≥70）；
- 温度曲线：0–30 绿、30–70 黄、70–100 红三段底色；
- 每日快照表：日期、温度、PE 分位、PB 分位、4 条均线偏离、阶段、窗口；
- 导出 CSV：`/api/history.csv?code=&start=&end=`；
- 清理：`POST /api/cleanup` 删除所选日期范围内**全部指数**的快照，返回删除条数；由于更新会回填保留窗口内数据，下一次更新可能把窗口内已删数据重新补回，超出窗口的部分不会恢复。

---

## 7. 比值监测与回测口径

### 7.1 配对清单

`ratio.PAIRS` 仅保留 1 组，嵌入首页展示（旧 `/ratios` 页已取消，访问会跳转首页锚点）：

| key | 配对 | A | B | 固定阈值 | 主题 |
|---|---|---|---|---|---|
| `cyb_dividend` | 创业板 / 中证红利 | 399006.SZ | 000922.CSI | 低 0.36，高 0.70 | 成长 vs 红利 |

### 7.2 序列构建

- 两条收盘价序列按日期 inner join；
- `ratio = A收盘 / B收盘`；
- 样本少于 260 天视为“样本不足”，该配对跳过并在 `errors` 中记录。

### 7.3 当前状态指标

| 指标 | 算法 |
|---|---|
| `ratio` | 最新比值，保留 4 位 |
| `pct` | 全历史时间分位：`(ratio <= 当前值).sum() / 总数 × 100` |
| `z3` | `(当前值 − 756 日均值) / 756 日标准差`，窗口不足 252 天时为 null |
| `drift` | 对 `log(ratio)` 与时间（年）做一次线性回归，年化漂移 = `exp(slope) − 1`，单位 % |
| `fixed_low/high` | 配对固定阈值；没有则用全历史 20%/80% 分位 |
| `roll_low/high` | 756 日滚动 20%/80% 分位（最少 252 天） |

### 7.4 信号规则

按以下顺序取第一个命中项：

1. `ratio < fixed_low` → “关注 A”；
2. `ratio > fixed_high` → “关注 B”；
3. `ratio < roll_low` → “关注 A（滚动分位）”；
4. `ratio > roll_high` → “关注 B（滚动分位）”；
5. 都不满足 → “中性”。

低比值表示 A 相对 B 便宜，因此关注 A；高比值反之。

### 7.5 回测口径

对每个持有期 `H ∈ {20, 60, 120}` 个交易日：

**事件定义**（只取穿越，不取全样本）：

- 低信号：`ratio[t] < low` 且 `ratio[t-1] >= low`；
- 高信号：`ratio[t] > high` 且 `ratio[t-1] <= high`；
- 只保留 `t + H` 仍在样本内的信号；信号之间允许时间重叠。

**相对收益**：

```
A 区间收益 = A[t+H] / A[t] − 1
B 区间收益 = B[t+H] / B[t] − 1
相对收益 = A 区间收益 − B 区间收益
```

**胜率**：

- 低信号：关注 A，定义 `相对收益 > 0` 为胜；
- 高信号：关注 B，定义 `相对收益 < 0` 为胜。

**置信区间**：Wilson 95% 区间（z = 1.96）。

**滚动分位信号回测**：

- 滚动窗口 756 天、最少 252 天，计算 20%/80% 分位；
- 同样用“穿越”定义事件，相对收益与胜率口径一致；
- 该口径只输出样本数、平均相对收益、胜率，不输出置信区间。

页面展示每组配对的：当前值、A/B 点位、样本天数、历史跨度、历史分位、Z 值、年化漂移、固定阈值与滚动阈值、当前信号、20/60/120 日回测表、滚动分位回测表，以及全历史比值曲线（ECharts：默认近 2 年，支持滚轮缩放、拖拽平移与底部滑块）。

### 7.6 结果解读（当前实现的事实）

以创业板/中证红利为例，代码实测结果：

- 低比值（<0.36）后 120 日平均相对收益为正、胜率较高，20 日基本无优势；
- 高比值（>0.70）后 60/120 日相对收益为负，但触发次数少；
- 阈值挪动 0.02 胜率会明显变化，固定阈值稳定性一般；
- 对数比值存在约 +2%/年的漂移，固定阈值会随时间缓慢失效。

这些结论来自 `ratio.py` 的实际计算，页面不做额外修正。

---

## 8. 页面结构与交互

### 8.1 首页 `/`

自上而下：

1. **顶部工具栏**
   - 「导航」抽屉：刷新、一图流、各外围模块入口；
   - 状态文字（`#appStatus`）；
2. **均线显示开关**：15/30/60/120 四个复选框，可全选、单选或多选；选择写入 `localStorage["aStockMaSelection"]`；图表虚线、卡片均线块、明细表均线标签同步显隐；
3. **数据日期区**：数据日期 + 生成时间；
4. **提示横幅**（可选）：目标日未更新、部分指数滞后时显示；
5. **KPI**：全市场温度（万得全A，缺失时用中位温度）、中位温度、低估数量、高估数量、最冷/最热；
6. **创业板 / 中证红利比值模块**（`#ratio`）：当前比值、信号、阈值、可交互曲线与 20/60/120 日回测；
7. **温度 × 趋势象限**：默认 MA120，下拉框可切换纵轴均线；
8. **指数温度卡**：按温度从低到高排序，每张卡包含名称/代码、温度、温度条（0–30 绿、30–70 黄、70–100 红）、阶段徽标、PE/PB 分位、当前点位、4 个均线偏离块、最近 400 日走势、窗口与样本数；
9. **指标明细表**：指数、代码、收盘、PE、PE 分位、PB、PB 分位、温度、均线偏离（4 条）、阶段、窗口、数据日期；点击表头可按该列排序；
10. **页脚**：数据来源、计算口径与免责声明。

以 `file://` 直接打开 HTML 时，页面进入静态模式，需要后端的按钮（刷新、一图流）会置灰并禁用点击，只保留展示与均线切换。

### 8.2 历史页 `/history`

- 指数下拉、起止日期、查看按钮、可用范围提示；
- 区间 KPI、温度曲线、每日快照表（日期倒序）；
- 导出 CSV；
- 清理表单（默认带入当前起止日期），提交后调用 `/api/cleanup` 并显示删除条数；
- 默认范围一年，且不超过 `HISTORY_YEARS` 可用窗口。

### 8.3 美联储观察 `/fed`

- 下次 FOMC 议息倒计时、当前目标利率区间、市场主场景概率；
- 数据随首页「刷新数据」/ `update.py` 统一全量更新，写入 `data/full/fed.json`；打开本页默认只读缓存；
- 由 CME 30 日联邦基金期货结算价按 FedWatch 方法近似的加息/维持/降息分布与后续会议路径（CME 不可达时回退金十转载）；
- 双支柱宏观指标（核心 CPI、失业率、非农、时薪、初请等）及相对前值的鹰/鸽标签；
- 全年 FOMC 日历（含 SEP·点阵图 / 发布会标记）；
- 关联外围：美元指数、美债 2Y/10Y、离岸人民币等。

### 8.4 高股息分档 `/high-div`

- 精选高股息观察池；按稳健/平衡/周期目标股息率反推买一/二/三价与到档信号；
- 沪深300 相对 200 日线乖离划分牛/熊/震荡；利润同比大幅下滑或支付率过高标「回避」；
- 数据随首页「刷新数据」/ `update.py` 统一全量更新，写入 `data/full/high_div.json`；打开本页默认只读缓存。

### 8.5 一图流

`onecard.generate_onecard()` 用 Pillow 汇总各模块主信息，不依赖浏览器截图：

- 宽 1600 px；优先读本地缓存 / `latest.json` / `ratios.json`；
- **顶部**：国家队「异常放量」明细横幅（有异常才显示：篮子倍数 + 个券成交）；
- **全市场温度**：万得全A 温度 / 分区 / 阶段 / PE·PB + 中位·低估·高估；
- **比值监测**：创业板 / 中证红利 最新比值、信号、阈值与近三年曲线；
- **平均股价季K**：800005 收盘 + MA，全历史约 2001 年至今；
- **国家队**：整体宽基 ETF 近 120 日成交额柱图（异常日标红，黄线 20 日均）；
- **美联储**：下次议息加息 / 降息 / 维持概率条；
- 输出 `output/onecard_YYYYmmdd_HHMMSS.png`；中文字体 `msyh.ttc` / `msyhbd.ttc`。

### 8.6 波浪形态图 `/wave`

- 布局：**上方上证指数通栏大图，下方 2×2 排列沪深300 / 创业板指 / 科创50 / 中证1000**；点击任意图进入灯箱放大（Esc 关闭，底部可开原图）。
- 每张图 = 上半「五浪 + A 浪」历史叠加四种调整形态推演（红=锯齿/双锯齿延伸、紫=收敛三角、青=平台形、灰=破位转熊），下半为对应的四张分走势图；**五个指数同一时间轴、同一价格轴**，可横比幅度。
- 图上标注 ①②③④⑤ / A 的点位与日期、斐波那契回撤位（0.382/0.5/0.618/0.786）、B 与 C 浪的空间与时间目标；实线为已发生收盘，虚线为推演，浅黄底为推演区。
- **结构告警**（页面顶部横幅）：现价上破「浪⑤ 高点」或跌破「A 浪底」→ 红字提示重数浪；距边界 2% 内 → 黄色预警；否则绿色「结构未变」。
- 「对比结论」区：14 列对比表（高点/日期/A 浪底/跌幅/回撤比例/现价/距 A 低/主推概率/B·C 目标/距 C 空间/PE 分位）+ 四条结论卡片，数字全部由 `_verdict_rows()` / `_conclusions()` 现算。
- 数据：只读本地 `data/raw/*_pe.csv` 收盘序列，**不联网**；挂在 `full_modules.py` 统一全量刷新里，一次约 1.3 秒。
- 产物：`output/wave/<数据日>/{sh,hs300,chinext,star50,csi1000}.png` + 清单 `data/full/wave_charts.json`；**历史集合不删除**，同一数据日重跑只覆盖当天目录，页面「历史生成」按日期回看。
- 生成规范（数浪规则、四形态模板、绘图规范、结论框架、排版红线）见 [`skills/wave-charts/SKILL.md`](./skills/wave-charts/SKILL.md)。

### 8.7 日历题材 `/calendar`

- 按当前所在月份列出历史上有辨识度的炒作题材与代表个股，标注置信度、样本年份与逐年衰减提示；
- 题材映射为人工维护的核心资产，行情（名称/价格/涨跌/换手/量比/市值）随统一刷新更新，写入 `data/full/calendar_themes.json`；
- 窗口是否存在真实季节性，由 `calendar_backtest.py` 用近 5 年月度样本回测给出 A–D 评级，页面不做额外修正。

### 8.8 提示页

当 `output/index.html` 不存在（例如首次安装在收盘前打开、或抓取全部失败）时，`GET /` 返回提示页：

- 显示当前状态文字；
- 说明 17:30 后自动抓取、目标日未更新时会回退展示最近交易日；
- 每 20 秒自动刷新一次；
- 提供「立即刷新数据」按钮，调用 `/api/refresh` 后重载。

---

## 9. HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 首页；无报告时返回提示页 |
| GET | `/history?code=&start=&end=` | 历史数据页 |
| GET | `/ratios` | 302 跳转首页 `#ratio`（模块已并入首页） |
| GET | `/avg-price` | A股平均股价（800005）K线页，支持日/周/月/季/年 |
| GET | `/api/avg-price?period=day&refresh=0` | 800005 K线 JSON（period=day/week/month/quarter/year） |
| GET | `/fed` | 美联储观察页 |
| GET | `/api/fed?refresh=0` | 美联储观察 JSON（概率 / 指标 / 日历 / 外围） |
| GET | `/us-themes` | 美股主题收盘涨跌页 |
| GET | `/api/us-themes?refresh=0` | 美股主题 JSON（日频 ETF 代理涨跌） |
| GET | `/high-div` | 高股息分档买点复盘页 |
| GET | `/api/high-div?refresh=0` | 高股息 JSON（现价/股息率/买档/信号） |
| GET | `/wave?set=YYYY-MM-DD` | 波浪形态图页（默认最新；`set` 回看历史某一期） |
| POST | `/api/wave/refresh` | 只重画五张波浪图（离线读本地 CSV，约 1.3 秒） |
| GET | `/wave-img/<数据日>/<文件>.png` | 波浪图文件（限定 `output/wave/` 下，防路径穿越） |
| GET | `/calendar?month=` | 日历题材页 |
| GET | `/api/calendar?refresh=0` | 日历题材 JSON（题材 / 个股 / 窗口状态 / 衰减） |
| GET | `/api/status` | 更新状态、数据日期、生成时间 |
| POST | `/api/refresh` | 手动更新（按目标交易日校验） |
| POST | `/api/cleanup` | 表单参数 `start`、`end`，删除区间快照 |
| GET | `/api/history.csv?code=&start=&end=` | 导出快照 CSV |
| GET | `/api/onecard` | 生成并返回一图流 PNG |
| GET | `/api/ratios` | 比值 JSON（`output/ratios.json`） |

服务默认监听 `127.0.0.1:8765`；被占用时从 8765 起自动寻找可用端口。只绑定本机，不对外网开放。

---

## 10. 启动方式

### 10.1 环境

- Windows 10/11；
- Python 3.10+（建议加入 PATH）；
- 推荐用仓库脚本一键装依赖：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -NoStart
```

手动安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

依赖：`flask`、`pandas`、`numpy`、`requests`、`pillow`、`chinese_calendar`。

### 10.2 浏览器模式

```powershell
.\.venv\Scripts\python.exe app.py
# 或（系统 Python 已装依赖时）
python app.py
```

- 启动后台更新线程，按第 5 节规则判断是否抓取；
- 自动打开浏览器；
- 关闭命令行窗口即停止。

常用参数：

```powershell
python app.py --no-browser          # 不自动开浏览器
python app.py --port 8799           # 指定端口
```

也可以双击 `setup.bat`（首次会建 venv）或 `run.bat`（直接调系统 `python`）。

### 10.3 命令行单次更新

```powershell
.\.venv\Scripts\python.exe update.py
```

不带目标日校验，抓取当前能拿到的最新数据，回填快照、生成报告。适合手动补数据或排障。

---

## 11. Electron 桌面应用与打包

### 11.1 运行方式

```bash
cd desktop
npm install        # 已安装 electron / electron-builder / rcedit
npm start          # 开发模式启动
npm run smoke      # 启动、加载页面、1.5 秒后自动退出（自检）
npm run pack       # 只打包成 win-unpacked 目录
npm run dist       # 生成 NSIS 安装包 + portable 免安装版
```

### 11.2 主进程行为

`desktop/main.js`：

1. 通过 `fs.existsSync(resources/backend/app.py)` 判断是否打包，**不使用** `app.isPackaged`（部分启动方式下不可靠）；
2. 开发模式后端目录 = 仓库根目录；打包后 = `resources/backend`；
3. 用 Node 找空闲端口，启动：

   ```
   python app.py --no-browser --port <port>
   ```

4. Python 解析顺序：
   - 环境变量 `A_SHARE_PYTHON`；
   - `where.exe python` 得到绝对路径；
   - `%LOCALAPPDATA%\Programs\Python\PythonNN\python.exe`；
   - 最后才回退到 PATH 中的 `python` / `py -3`；
5. 轮询 `http://127.0.0.1:<port>/api/status`，最多等 40 秒；失败弹窗并附日志尾部；
6. 创建 1400×920 窗口（最小 1024×700），加载本地页面；
7. 外部链接交给系统浏览器；
8. 单实例锁，重复启动只聚焦已有窗口；
9. 关闭窗口时 `taskkill /pid <pid> /T /F` 结束后端进程树；
10. 后端意外退出时弹窗提示，并写日志。

打包模式额外设置：

```
A_SHARE_DATA_DIR   = %APPDATA%\a-share-valuation-desktop\data
A_SHARE_OUTPUT_DIR = %APPDATA%\a-share-valuation-desktop\output
```

日志写入 `%APPDATA%\a-share-valuation-desktop\backend.log`。

### 11.3 打包配置

`desktop/package.json` 的 `build`：

| 项 | 值 |
|---|---|
| `appId` | `com.local.ashare-valuation` |
| `productName` | `A股估值温度` |
| 输出目录 | `desktop/dist` |
| Windows 目标 | `nsis`（x64）+ `portable`（x64） |
| 安装包命名 | `${productName}-${version}-${arch}.exe` |
| 免安装命名 | `${productName}-${version}-portable.exe` |
| 图标 | `build/icon.ico` |
| `signAndEditExecutable` | `false` |
| `afterPack` | `scripts/afterPack.js` |

`extraResources` 把仓库根目录的 `**/*.py` 与 `requirements.txt` 复制到安装包的 `resources/backend`，并排除 `desktop/`、`data/`、`output/`、`.trae/`、`__pycache__/`。应用自身的 `files` 只包含 `main.js` 与 `package.json`。

`scripts/run-builder.js` 注入国内镜像：

```
ELECTRON_BUILDER_BINARIES_MIRROR=https://npmmirror.com/mirrors/electron-builder-binaries/
```

`scripts/afterPack.js` 用 `rcedit` 给 exe 写入自定义图标，绕过 electron-builder 内置签名工具在部分 Windows 环境下的权限问题。

`dist/` 当前产物：

- `A股估值温度-1.0.0-x64.exe`：NSIS 安装包；
- `A股估值温度-1.0.0-portable.exe`：免安装单文件。

### 11.4 运行前提

桌面应用仍然调用本机 Python 解释器执行后端，因此目标机器需要：

1. 安装 Python 3；
2. 在仓库根目录执行过 `pip install -r requirements.txt`；
3. 打包后的 `resources/backend/requirements.txt` 可作为依赖清单参考。

程序不内置 Python 运行时。

---

## 12. 已知限制

1. **数据源发布延迟**：funddb 的估值接口不保证 17:30 立即更新。程序以接口返回的真实日期为准，未到目标日就展示最近交易日并标注，后台每 15 分钟重试；这不是缓存或日期解析问题。
2. **交易日历覆盖范围**：`chinese_calendar` 当前覆盖到 2027 年，超出后自动退回“工作日即交易日”，节假日晚间可能多一次无效抓取，但不会误记日期。
3. **部分指数滞后**：程序按指数分别判断覆盖率；滞后的指数会保留其真实日期，并在横幅中列出，不会整批丢弃。
4. **中证A500 模拟历史**：依赖 `data_start` 截断，若接口行为变化需要同步调整配置。
5. **比值回测样本有限**：阈值穿越事件数量不多，置信区间较宽；固定阈值存在漂移，页面同时给出滚动分位作为参照，不构成交易建议。
6. **美联储概率依赖外网**：优先 CME FedWatch 结算价；国内不可达时回退金十等转载，概率为市场定价近似，非美联储承诺。
7. **桌面应用依赖系统 Python**：未打包 Python 运行时，换机器需要先安装依赖；用户数据在 `%APPDATA%\a-share-valuation-desktop\`，升级安装后若首页仍无新入口，点一次「刷新数据」即可重写 `index.html`。
8. **数据仅供研究**：本工具只做估值与趋势记录，不构成投资建议。

---

## 13. 更新记录

完整条目见 [`CHANGELOG.md`](./CHANGELOG.md)。最近一次：

**2026-12-15** — 新增波浪形态图 `/wave`（五指数五浪 + A 浪定位、四种调整形态推演、对比结论、结构告警、历史留档，规范见 `skills/wave-charts/SKILL.md`）；新增日历题材 `/calendar`（当月窗口 + 代表个股 + 回测评级）。
