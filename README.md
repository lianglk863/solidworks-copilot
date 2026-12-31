# SolidWorks Copilot

> 版本 4.3.0 · MIT 许可 · Windows + SOLIDWORKS 2023 COM

面向机械工程师与 CAD 自动化的 **SolidWorks AI 副驾＋受控自动化建模出图** 工具集。最初的设计目标是**让新手按老手的判断流程画图**：实时读图给建议卡、报错速查、CSWA/CSWP 陪练批改、错因复盘、交图体检；同时每条能力都有明确的证据等级与失败码：**verified 必须有真机证据，无法完成一律返回明确错误码与替代路径，不伪造成功**。

[English README](README_EN.md) · [新手路径](#新手路径让新手按老手流程画图) · [安装与快速上手](#快速开始) · [架构总览](#架构总览) · [能力边界](#能力边界与诚实声明) · [证据与复现](docs/EVIDENCE.md) · [变更记录](CHANGELOG.md)

---

## 新手路径：让新手按老手流程画图

不需要先懂 COM API 或特征树内部实现。按下面五步走，用**老手的判断顺序**完成一次从读图到交付的闭环；每一步都由本机面板或确定性模块支撑，不靠猜。

| 步骤 | 新手做什么 | 系统给什么 | 真实入口 |
|---|---|---|---|
| 1. 看懂当前图纸 | 在 SOLIDWORKS 2023 打开零件或工程图，看建议卡 | 只读诊断：欠定义细分、装配自由度/干涉、GB 孔向导推荐（带出处与复核声明）、老手判断；切换文档自动重置旧结果 | `swcopilot panel`；`/api/snapshot`、`/api/card` |
| 2. 报错不慌 | 遇到报错，在面板下拉里选错误现象 | L1 §6 十条报错速查：大概率原因、规则号与标准出处 | `/api/error_quick`；`rule_engine.py` |
| 3. 陪练到会画 | 选 CSWA/CSWP 题目，自己建模后填答案提交 | `drills/bank.json` 8 道题（轴/板/支架/箱体），按评分点批改并生成薄弱规则画像 | `/api/drills`、`/api/drill`、`/api/drill_grade`、`/api/weak_profile` |
| 4. 交图前体检 | 导出 PDF / DXF 后点交图体检 | 图框/标题栏/视图/标注检查、GB 与 GD&T 规则、DFM、交付门禁与真机验收集规化 | `/api/drawing_check`、`/api/gdt`、`/api/dfm_check`、`/api/delivery_gates`、`/api/verification` |
| 5. 复盘沉淀 | 点周错因表与命中率对比 | 基于真实 `/api/apply` 审计：周错因表 + 改前改后命中率对比，只增不改迭代规则 | `python review.py`；`/api/review` |

```bash
swcopilot panel            # 连接本机 SW2023：只读诊断 + 陪练 + 交图体检 + 复盘
swcopilot panel --mock     # 无 SolidWorks 也可先看面板与陪练/复盘
swcopilot selftest         # 只读真机自检 10 项
```

新手必须知道的三条边界（不冒充全自动）：
- 陪练只按评分点批改，**不替学员建模**；涉及 GB 标准数值须回到标准原文复核（L1 硬约束第 3 条）。
- 写操作默认只读权限，需显式切换；写前影子备份 + 写后回读核对，不静默改图。
- 真机诊断仅在 SOLIDWORKS 2023 SP1.0（COM 31.1.0）校准，不跨版本套用；服务已处理 COM STA 与高频轮询堆积。

---

## 快速开始

### 1. 安装（可编辑安装，仅支持源码树）

需要 Python 3.11+；真机建模另需 Windows + SOLIDWORKS 2023（COM 在线）。

```bash
git clone https://github.com/lianglk863/solidworks-copilot.git
cd solidworks-copilot
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[cad,dev]"
```

说明：`capabilities.yaml`、`knowledge/kb.json`、`rules/`、`standards/` 按源码根定位，因此**只用 `pip install -e .`（可编辑安装）**；wheel 安装不保证运行时数据齐全。

依赖边界（按实测锁定，勿去掉上界）：
- `build123d>=0.13,<0.14` 与 `cadquery-ocp>=7.9,<8.1`：0.15 绑定 nanocct，与 OCP 8.x 不兼容，会让 50 项测试失败。
- 全量离线测试需要 OCP / build123d（多个测试模块顶层导入）：`pip install -e ".[dev]"` 已包含这些几何依赖；推荐统一使用 `pip install -e ".[cad,dev]"`。
- GPU 契约单测需 `pip install -e ".[gpu]"`（torch）；未安装时该用例由 `pytest.importorskip` 显式跳过，不再报错。

可选外部依赖按场景自装，未装时对应能力 fail-closed：
- SOLIDWORKS 2023 COM（原生 `.SLDPRT` 特征树、装配 STEP 合并）
- FreeCAD 1.1（跨平台无头参数化特征树 / TechDraw；设 `FREECAD_HOME`）
- ODA File Converter（DWG 改图，需接受其许可）
- CalculiX `ccx`（GPLv2，子进程隔离调用；商用前法务复核）
- 本地 ollama `qwen2.5vl:3b`（辅助视觉复核，不自动放行）

环境变量模板见 [`.env.example`](.env.example)。

### 2. 环境自检

```bash
swcopilot-doctor          # 或 python cli.py doctor
```

如实输出核心依赖、可选 CAD 依赖、SolidWorks 版本、ODA/CalculiX/FreeCAD 状态与能力矩阵统计。核心依赖不齐返回退出码 1。

### 2.1 跨平台可移植测试集（macOS / Linux / Windows）

`python -m pytest -q` 是全量离线回归，**需要 FreeCAD 1.1 无头运行时**（8 个测试文件强依赖 `FreeCAD/Part/Sketcher/Spreadsheet/TechDraw`）。macOS 或干净 Linux 上直接跑全量会在这些文件报 `FREECAD_RUNTIME_MISSING`，应改跑可移植子集：

```bash
python -m cli portable-suite --info   # 查看忽略清单与 STEP 后端诊断
swcopilot portable-suite              # 与 CI 完全同一条命令（单源清单：cli.py::PORTABLE_IGNORE）
```

macOS 本机需满足以下平台前提（与 GitHub Actions `macos-latest` 一致）：

1. **Apple Silicon + macOS 14+**：`simplecadapi==2.3.0.post1` 与 `torch==2.14.1` 的 macOS wheel 仅提供 `macosx_14_0_arm64`（Python 3.10–3.13 均有）。Intel Mac 或 macOS <14 没有预编译 wheel，从源码构建大概率失败。
2. **依赖上界**：按主安装命令锁 `build123d>=0.13,<0.14` / `cadquery-ocp>=7.9,<8.1`，否则会漂到 build123d 0.15 + OCP 8.x 引发 50 项失败。
3. **SimpleCADAPI 隔离 venv**（STEP 复测后端，不能与主环境 OCP 混装）：

```bash
python -m venv .venv_scapi
.venv_scapi/bin/python -m pip install "simplecadapi==2.3.0.post1"
export SWCOPILOT_STEP_PYTHON="$(pwd)/.venv_scapi/bin/python"
swcopilot portable-suite
```

`SWCOPILOT_STEP_PYTHON` 未设置时命令仍可运行，但 STEP 复测相关用例按 fail-closed 跳过/报错，先跑 `--info` 确认。若需在 macOS 上跑那 8 个 FreeCAD 文件，须先安装 FreeCAD 1.1 并设置 `FREECAD_HOME` / `FREECAD_PYTHON`。

### 3. 不连 SolidWorks 先跑通一条链路

```bash
python examples/quickstart.py --mock
```

演示能力矩阵查询、DXF 12 类改图、实测样本门禁、参数模板计划、多租户 RBAC 与审计链。真机模式（需 SolidWorks 在线）：

```bash
python examples/quickstart.py --sw --out _quickstart_out
```

### 4. 启动本机面板 / MCP 服务

```bash
swcopilot panel --mock    # 面板预览，不连 SW；去掉 --mock 连接本机 SW
swcopilot mcp             # MCP stdio 服务（供 Claude/WorkBuddy 等接入）
swcopilot selftest        # 只读真机自检
```

---

## 架构总览

```
需求 / 声明式计划
      │
      ├─ pipeline/sw_build.py            → SW2023 COM 原生 .SLDPRT 特征树（14 类操作）
      │     └─ pipeline/b123d_to_sw.py   → 同源计划 → build123d → STEP，双后端体积/包围盒比对
      ├─ pipeline/sw_export.py           → STEP/IGES/STL（.SLDASM STEP 走 sw_assembly_step 受控合并）
      ├─ pipeline/drawing_edit.py        → DXF 白名单 12 操作（受保护图层/实体两级强制）
      │     └─ pipeline/dwg_edit.py      → DWG 经 ODA Converter，缺失 fail-closed
      ├─ pipeline/gen_planner.py         → 4 个确定性模板 + 可选 LLM 规划 + 人工放行证据包
      ├─ pipeline/measured_samples.py    → ≥30 条样本门禁 + Cp/Cpk/Ppk
      ├─ pipeline/enterprise.py          → SQLite 多租户 RBAC + 哈希链审计
      └─ pipeline/plm_adapter.py         → LocalVault + REST 后端骨架
                    │
       四段门禁 gated_pipeline.py · 五角色评审 role_review.py · 交图体检 drawing_check.py
       许可门禁 sw_license_gate.py · 能力矩阵 capabilities.yaml/json · 知识溯源 knowledge/provenance.py
```

目录约定：

| 目录 | 用途 |
|---|---|
| `pipeline/` | 核心自动化模块与门禁（57 个注册工具） |
| `capabilities.yaml` / `.json` | 能力矩阵（YAML 为源，JSON 为镜像；`python capabilities.py export` 同步） |
| `knowledge/` | 83 条国标/工艺知识条目、来源指纹与人工审核状态 |
| `benchmarks/` | 尺寸链、命中率与校准评测 |
| `tests/` | 离线确定性单测与契约测试（302 项收集；干净环境 279 passed / 23 skipped / 0 failed） |
| `docs/` | 架构、证据索引、许可审计与专题文档 |
| `examples/` | 快速上手脚本与粮仓客户项目历史链路 |
| `drills/` | CSWA/CSWP 陪练题库（`bank.json`）与批改引擎（`drill_engine.py`） |
| `panel/` | 本机 TaskPane / 浏览器面板（建议卡、报错速查、陪练、复盘、交图体检） |
| `archive/` | 一次性脚本与历史实测报告（非推荐入口） |

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 能力边界与诚实声明

- 能力矩阵 V4.3.0：**87 项**（verified 63 / stable 22 / pilot 0 / blocked 2），工具数 57。
- 保持 `blocked` 的两项：`addin.licensed_modules`（商业求解器需权利方授权）、`drawing.dimxpert_center_symbols`（中心线/中心符号/DimXpert 自动标注）。
- 明确未闭环的外部依赖：筒身高度 ≥30 条现场实测样本（默认通道为空，不伪造）；83 条知识条目 `pending_human_review`（需领域工程师署名）；DWG 需自装 ODA Converter；REST PLM 需客户提供接口与令牌。
- 仅在 SOLIDWORKS 2023 SP1.0（COM 31.1.0）做真机验证，不跨版本套用承诺。
- 诚实标注与 fail-closed 是刻意设计：`Tool success != Task success`。

### 当前未闭环的用户价值项（工程可复现 ≠ 价值已闭环）

2026-12-31 完成的是安装、证据哈希、依赖上界与跨平台 CI 等工程化欠账。以下项目**不能靠增加测试解决**，如实列出：

1. **真实工程项目的原生建模验收**：钢架等客户项目要求的 SW2023 原生草图、特征树、配合与连接板螺栓连接，需以真实工程图逐项复核；`examples/grain_silo/` 为历史链路归档，不作为通用工程模板承诺。
2. **现场实测数据与知识人工审核**：筒身 ±8 mm 通道仍为 `awaiting_measured_samples`；83 条知识条目 0 条通过具名人工审核。补齐入口如下（审核权归人，系统不自动批准）：

```bash
python pipeline/measured_samples.py import <现场样本.csv> --lsl -8 --usl 8
python pipeline/knowledge_review.py packet --out _review_packet
python pipeline/knowledge_review.py import-decisions _review_packet/review_decisions.csv
python pipeline/knowledge_review.py check
```

3. **外部采用度**：仓库公开不等于被采用；当前 0 star / 0 fork / 0 issue、无 release 标签，所有真机结论仍为单人自证。欢迎用真实环境的失败复现与能力边界误标提 Issue。

---

## 证据与复现

- 证据索引与复现命令：[docs/EVIDENCE.md](docs/EVIDENCE.md)
- 离线全量回归：`python -m pytest -q`（302 项收集；干净环境 279 passed / 23 skipped / 0 failed）
- 跨平台 CI：`Tier1 cross-platform headless gate`（ubuntu / windows / macos 各 6 项可移植门禁，三平台全绿）
- 能力契约校验：`python capabilities.py check`

---

## 许可与商用合规

项目本身 MIT（[LICENSE](LICENSE)）。第三方依赖、模型权重与商业宿主的限制见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [docs/LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md)。`pipeline/sw_license_gate.py` 对 CC-BY-NC 权重、商业 CAD 插件/宿主与 AGPL 依赖执行 fail-closed 拦截；`swcopilot license` 风格的审计结果不替代法律意见，商用前须由法务复核。

---

## 参与贡献

欢迎提 Issue 报告真实环境下的失败、复现步骤或能力边界误标。见 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md) 与 [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/)。

历史版本逐条说明见 [CHANGELOG.md](CHANGELOG.md)，更早的详细实测记录见 [archive/README_v42_detail.md](archive/README_v42_detail.md) 与 `archive/reports/`。评审发现的十条问题及逐项处置见 [docs/GAP_REGISTER.md](docs/GAP_REGISTER.md)。
