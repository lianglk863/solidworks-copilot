# SolidWorks Copilot

> 版本 4.3.0 · MIT 许可 · Windows + SOLIDWORKS 2023 COM

面向机械工程师与 CAD 自动化的**声明式建模 / 改图 / 可信交付门禁**工具集。核心特点不是"什么都能做"，而是每条能力都有明确的证据等级与失败码：**verified 必须有真机证据，无法完成一律返回明确错误码与替代路径，不伪造成功**。

[English README](README_EN.md) · [安装与快速上手](#快速开始) · [架构总览](#架构总览) · [能力边界](#能力边界与诚实声明) · [证据与复现](docs/EVIDENCE.md) · [变更记录](CHANGELOG.md)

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
| `archive/` | 一次性脚本与历史实测报告（非推荐入口） |

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 能力边界与诚实声明

- 能力矩阵 V4.3.0：**87 项**（verified 63 / stable 22 / pilot 0 / blocked 2），工具数 57。
- 保持 `blocked` 的两项：`addin.licensed_modules`（商业求解器需权利方授权）、`drawing.dimxpert_center_symbols`（中心线/中心符号/DimXpert 自动标注）。
- 明确未闭环的外部依赖：筒身高度 ≥30 条现场实测样本（默认通道为空，不伪造）；83 条知识条目 `pending_human_review`（需领域工程师署名）；DWG 需自装 ODA Converter；REST PLM 需客户提供接口与令牌。
- 仅在 SOLIDWORKS 2023 SP1.0（COM 31.1.0）做真机验证，不跨版本套用承诺。
- 诚实标注与 fail-closed 是刻意设计：`Tool success != Task success`。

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
