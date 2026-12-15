# 更新记录

本文件记录面向用户的功能与行为变更（中文）。实现细节以代码与 [`README.md`](./README.md) 为准。

---

## 2026-12-15

### 波浪形态图

- 新增页面 `/wave`（导航「波浪形态」）：上方上证指数通栏大图，下方 2×2 排列沪深300 / 创业板指 / 科创50 / 中证1000；点击任意图放大（灯箱、Esc 关闭、可开原图）。
- 每张图上半为「五浪 + A 浪」历史（实线）叠加四种调整形态推演（虚线，红=锯齿/紫=三角/青=平台/灰=破位），下半为四张分走势图；**同一时间轴、同一价格轴**，五个指数可直接横比幅度。
- 五指数各自独立数浪（不套用上证日期），标出 ①②③④⑤ / A 的点位与日期，并给出 B 浪、C 浪的空间与时间目标；推演日期共用市场共振窗口（B≈次年 1 月、C≈次年 3 月）。
- 页面「对比结论」由数据现算：高点日期、A 浪跌幅、回撤比例、距 A 低、B/C 目标、距 C 空间、PE 十年分位；另附三条跨指数结论（见顶顺序 / 回撤决定 C 浪空间 / 反弹强度倒挂）与「背离底」观察点。
- **结构告警**：每次生成比对现价与「浪⑤ 高点 / A 浪底」——上破或跌破亮红字提示需重数浪，距边界 2% 内黄色预警，否则绿色「结构未变」。告警只提示，不会自动改图。
- 产物按数据日落盘到 `output/wave/<数据日>/`，**历史永不自动删除**，页面「历史生成」可回看任意一期；全流程离线（只读本地 CSV），一次生成约 1.3 秒。
- 挂入 [`full_modules.py`](./full_modules.py) 统一全量刷新；`POST /api/wave/refresh` 与页面「重新生成」可单独重画。
- Agent 规范：[`skills/wave-charts/SKILL.md`](./skills/wave-charts/SKILL.md)（数浪规则、四形态模板、绘图规范、结论框架、排版红线、数据日推进时怎么改）。
- 单测：`tests/test_wave_charts.py`。

### 日历题材

- 新增页面 `/calendar` 与接口 `/api/calendar`：按当月窗口提示历史上有辨识度的炒作题材与代表个股，标注置信度、样本年份与逐年衰减（避免把早年经验直套当年）；题材映射人工维护，行情取腾讯。
- 缓存 `data/full/calendar_themes.json`，挂入统一全量刷新；窗口是否真有季节性由 `calendar_backtest.py` 用近 5 年月度样本回测给出 A–D 评级。

---

## 2026-12-13

### 高股息分档买点

- 新增页面 `/high-div` 与接口 `/api/high-div`：精选高股息观察池，按稳健/平衡/周期股息率门槛反推买一/二/三价与到档信号；沪深300 乖离判定市场阶段；利润崩/超付标回避。
- 现价新浪、分红与财务指标东方财富；缓存 `data/full/high_div.json`；挂入 [`full_modules.py`](./full_modules.py) 统一全量刷新。
- 单测：`tests/test_high_div.py`。

---

## 2026-12-09

### 界面与导航

- 抽出公共样式 [`static/app.css`](./static/app.css)、图表主题 [`static/chart-theme.js`](./static/chart-theme.js)，以及侧栏/顶栏组件 [`topnav.py`](./topnav.py)；各外围页统一导航入口。
- 首页布局与间距收紧（数据日期卡左对齐、公式胶囊对齐、KPI 五列均分等）。
- 创业板 / 中证红利**比值监测**改为嵌入首页模块（`#ratio`），不再单独占一整页为主路径；接口 `/api/ratios` 仍可用。

### 美股主题看板

- 新增页面 `/us-themes` 与接口 `/api/us-themes`：用美股主题 ETF 日频收盘涨跌作代理看板。
- 登记进 [`full_modules.py`](./full_modules.py) 统一全量刷新；单测 `tests/test_us_themes.py`。
- 首页国家队异常放量提示相关单测：`tests/test_home_guojia_alert.py`。

---

## 2026-12-07

### 美联储观察

- 新增页面 `/fed` 与接口 `/api/fed`：下次 FOMC 倒计时、加息/维持/降息概率、目标利率、宏观双支柱指标（鹰鸽标签）、全年日历、美元/美债/人民币等外围 KPI。
- 概率优先 CME FedWatch（30 日联邦基金期货结算价近似）；国内不可达时回退金十等对 CME 的转载。
- 数据写入 `data/full/fed.json`；离线种子 `seed/fed_seed.json`；名词解释补充 FedWatch / FOMC / 核心 PCE / 点阵图等。
- 单测：`tests/test_fed.py`。

### 外围模块统一全量刷新

- 新增 [`full_modules.py`](./full_modules.py) 注册表；`update.run_update` → `_refresh_full_modules` 按表调用各模块 `refresh_full`。
- 平均股价 / 国家队 / ETF 规模 / 美联储均实现 `refresh_full`，与首页「刷新数据」、`POST /api/refresh`、`python update.py` 同一路径。
- **禁止**仅以「点开页面才首次抓取」作为唯一数据路径；Agent 约束写入 `AGENTS.md` 与 `.cursor/rules/unified-full-refresh.mdc`。
- 单测：`tests/test_full_modules.py`（漏登记会失败）。

### 刷新耗时优化

- 去掉统一刷新路径上的重复全量请求；指数抓取并行。
- 平均股价：已覆盖最近交易日则不再重试东财。
- ETF 净值：增量补页（默认只补最近几页）并支持并行。
- 国家队 K 线：统一更新不再强绑预拉全量分钟/分时；页面按需读取缓存。
- 美联储：优先金十等可达源；宏观指标可沿用缓存，议息概率按需强制更新。

### 一图流改版

- `onecard.generate_onecard()` 不再导出全部宽基温度卡列表，改为汇总各模块主信息：
  - 顶部：国家队异常放量明细（有则显示）；
  - 全市场温度（万得全A）；
  - 创业板 / 中证红利比值监测；
  - 平均股价季K（约 2001 年至今全历史）；
  - 国家队整体宽基 ETF 近 120 日成交额；
  - 美联储下次议息概率条。
- `/api/onecard` 每次强制重载 `onecard` 模块，并禁止浏览器缓存旧图。

### 文档与安装

- `README.md` / `AGENTS.md` 补充美联储、统一刷新、一图流与接口说明。
- 桌面版可重新 `npm run dist` 生成 NSIS / portable；用户数据目录在 `%APPDATA%\a-share-valuation-desktop\`。
- Windows 弱网推送辅助：[`push.ps1`](./push.ps1)（HTTP/1.1 + schannel / `gh` 登录重试）。

---

## 更早

此前版本以仓库提交历史为准（安装脚本、跨机安装文档、宽基估值温度主功能、比值监测、平均股价、国家队、ETF 规模、分时/日K 与腾讯降级等）。
