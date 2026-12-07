# 更新记录

本文件记录面向用户的功能与行为变更（中文）。实现细节以代码与 [`README.md`](./README.md) 为准。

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

---

## 更早

此前版本以仓库提交历史为准（安装脚本、跨机安装文档、宽基估值温度主功能、比值监测、平均股价、国家队、ETF 规模等）。
