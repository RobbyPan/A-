# 给 AI Agent 的安装与运行说明

本文档供 Cursor / Claude / Codex 等 AI 编程助手阅读。目标：在任意 Windows 电脑上，仅凭本仓库地址即可把应用装好并跑起来。

## 复制给 Agent 的提示词（推荐直接粘贴）

```text
请从 https://github.com/RobbyPan/A-.git 克隆并完整安装「A股宽基指数估值温度」应用。

强制要求：
1. 先阅读仓库根目录的 AGENTS.md 与 README.md（安装章节），严格按文档操作，不要 invent 安装步骤。
2. 环境：Windows + Python 3.10+（必须加入 PATH）+ 可选 Node.js LTS（仅 Electron 桌面版需要）。
3. 推荐一键安装：在仓库根目录执行
   powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
   若只需装依赖不启动：加 -NoStart；若要开桌面版：加 -Desktop。
4. 若无法跑 setup.ps1，则手动：
   - python -m venv .venv
   - .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   - 用 .\.venv\Scripts\python.exe app.py 启动浏览器版
   - 桌面版另需：cd desktop && npm install && npm start
5. 不要提交/修改 data/、output/、desktop/node_modules/、desktop/dist/、打包残留目录「A股估值温度/」。
6. 安装完成后验证：打开 http://127.0.0.1:8765 （或终端提示的端口），确认首页可访问；可选跑 python -m unittest。
7. 若缺 Python/Node，先指导用户安装并勾选 Add to PATH，再继续，不要假装成功。
8. 完成后用中文简短汇报：克隆路径、用的 Python 版本、启动方式、访问地址。
```

---

## 仓库是什么

本地 Flask +（可选）Electron 的 A 股宽基指数估值监测工具：

- PE/PB 十年分位合成「估值温度」
- 均线偏离、阶段判定、历史快照 SQLite
- 首页嵌入创业板/中证红利比值、一图流、平均股价、ETF 规模、国家队、美联储观察、美股主题等
- 波浪形态图：五指数「五浪 + A 浪」定位与四形态推演（离线生成 PNG，页面 `/wave`，规范见 [`skills/wave-charts/SKILL.md`](skills/wave-charts/SKILL.md)）
- 数据来自韭圈儿 funddb 公开接口；默认监听 `127.0.0.1:8765`

## 必须安装的系统依赖

| 依赖 | 是否必须 | 说明 |
|---|---|---|
| Windows 10/11 | 是 | 当前脚本与 Electron 主流程按 Windows 编写 |
| Git | 克隆时需要 | `git clone https://github.com/RobbyPan/A-.git` |
| Python 3.10+ | 是 | 后端；安装时勾选 Add python.exe to PATH |
| Node.js 18+ LTS | 仅桌面版 | `desktop/` 下 Electron 开发/打包 |

网络：首次运行会访问 `ai2.jiucaishuo.com` 拉估值数据；离线时尽量用本地 cache / seed。

## 标准安装流程（Agent 应执行的命令）

```powershell
git clone https://github.com/RobbyPan/A-.git
cd A-
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -NoStart
.\.venv\Scripts\python.exe app.py
```

桌面开发模式：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -NoStart
cd desktop
npm start
```

打包安装包（可选，耗时、需网络拉 Electron 二进制）：

```powershell
cd desktop
npm run dist
```

产物在 `desktop/dist/`。

## 新增外围模块：数据必须统一全量刷新（强制）

首页「刷新数据」、`POST /api/refresh`、`python update.py` 共用 `update.run_update` → `_refresh_full_modules`。
**禁止**做成「只有点开该页才抓数」作为唯一数据路径；用户不应在模块写完后再提醒你补挂刷新。

清单（缺一不可）：

1. 业务模块实现 `refresh_full(quiet=False) -> dict`（force 拉数 + 写 `data/full/` 缓存）
2. 登记到 [`full_modules.py`](full_modules.py) 的 `FULL_MODULES` 与 `REQUIRED_FULL_KEYS`
3. 页面默认读缓存；刷新按钮走 `POST /api/refresh`
4. 跑 `python -m unittest tests.test_full_modules` 确认注册表未漏

现有范例：`avg_price.refresh_full` / `guojia_dui.refresh_full` / `etf_scale.refresh_full` / `fed.refresh_full` / `us_themes.refresh_full` / `high_div.refresh_full` / `wave_charts.refresh_full`。

## 波浪形态图：动它之前先读 skill

页面 `/wave`（导航「波浪形态」），业务在 [`wave_charts.py`](wave_charts.py)，视图在 [`wave_charts_view.py`](wave_charts_view.py)。

- **动手前必读** [`skills/wave-charts/SKILL.md`](skills/wave-charts/SKILL.md)：数浪规则、四形态模板、绘图规范、结论框架、排版红线。
- 五指数固定：上证 / 沪深300 / 创业板指 / 科创50 / 中证1000；每张图 = 上半四形态叠加 + 下半 2×2 分图。
- 只读本地 `data/raw/*_pe.csv`，**不联网**，秒级完成；可以放进统一全量刷新。
- 产物按数据日落盘 `output/wave/<数据日>/`，**不许删历史目录**，早期手工版 `output/wave_*.png` 也不许删。
- 对比表与四条结论由 `_verdict_rows()` / `_conclusions()` **现算**，不要在页面上写死数字。
- 改完跑 `python -m unittest tests.test_wave_charts tests.test_full_modules`。
- 新增/变更路由后要**重启 `app.py`** 才生效（`debug=False`，没有 reloader）。

## 不要做的事

- 不要把 `data/`、`output/`、`node_modules/`、`dist/`、已安装的 `A股估值温度/` 目录提交进 git
- 不要假设机器上已有全局 pip 包；优先用仓库 `.venv`
- 不要改 `config.py` 里的业务阈值，除非用户明确要求
- 不要对外网暴露端口；服务只绑本机
- 不要新增外围页却不挂 `full_modules.py` 统一刷新

## 冒烟检查清单

1. `.\.venv\Scripts\python.exe -c "import flask,pandas,numpy,requests,PIL,chinese_calendar; print('ok')"`
2. `.\.venv\Scripts\python.exe -m unittest`（在仓库根目录）
3. 启动 `app.py` 后 `GET /api/status` 返回 200；`GET /wave` 返回 200 且含 5 张 `/wave-img/` 图
4. （可选）`cd desktop && npm run smoke`

## 故障排查（给 Agent）

| 现象 | 处理 |
|---|---|
| 找不到 python | 让用户安装 Python 3.10+ 并勾选 PATH，新开终端重试 |
| pip 很慢/失败 | 可临时：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple` |
| npm 很慢 | `desktop/.npmrc` 已含国内镜像倾向；仍失败再换网络或重试 |
| 端口占用 | `python app.py --port 8799`；Electron 会自动找空闲端口 |
| 首页一直提示无数据 | 收盘前或接口延迟属正常；可点「刷新数据」或跑 `python update.py` |
| Electron 起不来 | 确认已 `npm install`，且系统 Python 能跑 `app.py`；看 `%APPDATA%\a-share-valuation-desktop\backend.log` |

## 关键路径（勿硬编码盘符）

- 数据：默认 `./data`，打包后可用环境变量 `A_SHARE_DATA_DIR`
- 输出：默认 `./output`，打包后可用 `A_SHARE_OUTPUT_DIR`
- Python 覆盖：`A_SHARE_PYTHON`（Electron 主进程查找解释器时）
