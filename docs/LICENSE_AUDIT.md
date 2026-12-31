# 许可审计清单（V4.3，2026-12-31）

依据本机 `importlib.metadata` 实测的依赖许可元数据 + 项目 `pipeline/sw_license_gate.py` 登记。**不构成法律意见；商用前须法务复核。**

## 1. 直接声明的 Python 依赖

| 包 | 实测版本 | 许可（元数据原文） | 使用方式 | 商用结论 |
|---|---|---|---|---|
| PyYAML | 6.0.3 | MIT | 进程内读 `capabilities.yaml` | 可商用，保留版权声明 |
| ezdxf | 1.4.4 | MIT（Classifier） | 进程内 DXF 读写/体检 | 可商用 |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 进程内数值/蒙特卡洛 | 可商用 |
| shapely | 2.1.2 | BSD 3-Clause | 进程内自交轮廓修复 | 可商用 |
| Flask | 3.1.3 | BSD-3-Clause | 本机面板 HTTP 服务 | 可商用 |
| reportlab | 5.0.0 | BSD license | 样例 PDF 生成 | 可商用 |
| pypdf | 6.14.2 | BSD-3-Clause | PDF 文本层读回 | 可商用 |
| pywin32 | 312 | PSF License | Windows COM 调用 | 可商用 |
| cadquery-ocp | 7.9.3.1.1 | Apache-2.0 | `[cad]` 可选，STEP/OCP 内核 | 可商用，保留 NOTICE |
| build123d | 0.13.0 | Apache-2.0 | `[cad]` 可选，确定性代码路线 | 可商用 |
| trimesh | 5.1.0 | MIT | `[cad]` 可选，网格指标 | 可商用 |
| opencv-python-headless | 5.0.0.93 | Apache 2.0 | `[cad]` 可选，视觉判官 | 可商用 |
| svglib | 2.6.0 | **LGPLv3**（Classifier） | `[cad]` 可选，SVG 渲染 | 进程内使用；分发时须履行 LGPLv3 义务（源码可得/可替换），法务复核 |
| svgelements | 1.9.6 | MIT | `[cad]` 可选，SVG 解析 | 可商用 |
| pytest | 8.3.4 | MIT | `[dev]` 仅测试 | 可商用 |

### 本轮主动移除的 AGPL 风险

- **PyMuPDF（fitz）**：本机元数据为 `Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`。代码库**没有任何模块 import fitz/pymupdf**（`git grep` 全库 0 命中），仅旧 CI 命令和 `[cad]` extra 声明了它。已从 `pyproject.toml [cad]` 移除；`.github/workflows/tier1_cross_platform.yml` 的安装命令已删 `pymupdf` 并推送生效。本地 `.github/workflows/ci.yml` 亦已同步删除，但远端 `ci.yml` 因当前 OAuth token 缺 `workflow` scope 尚未推送，需 `gh auth refresh -h github.com -s workflow` 后补推。

## 2. 外部运行时与权重（不随仓库分发）

| 对象 | 许可 | 使用方式 | 门禁 |
|---|---|---|---|
| SOLIDWORKS 2023 | 商业闭源 | 外部宿主 COM 自动化 | `sw_license_gate.py` 对 `commercial_use=True` 未授权调用拦截（`LICENSE_REQUIRED`） |
| ODA File Converter | 专有免费软件，需接受其 EULA | 外部进程转换 DWG↔DXF | 未安装返回 `DWG_CONVERTER_MISSING`；商用义务由使用者按 EULA 承担 |
| CalculiX `ccx` | GPLv2 | **仅子进程隔离调用**（`subprocess`，不链接、不修改分发） | `pipeline/cae_open.commercial_boundary()` 明示 `GPLv2 + subprocess_only`，商用前法务复核 |
| qwen2.5vl:3b（本地 ollama） | Apache-2.0 系列权重 | 本地推理，仅辅助复核不自动放行 | 数据不出本机 |
| CAD-Recode / VGGT / UniCAD 等权重 | **CC-BY-NC / 非商用** | 仅研究对照，不进商用路径 | `sw_license_gate` 返回 `UPSTREAM_LICENSE_BLOCKED` |
| OdooPLM 等参考仓库 | **AGPL-3.0** | 仅学设计，不拷代码 | 登记于 `THIRD_PARTY_NOTICES.md` |
| 无许可仓库（cad-ai-agent） / 未核实许可（CADSmith） | **未核实** | 不引入代码/权重 | 登记于 `THIRD_PARTY_NOTICES.md`，`UPSTREAM_LICENSE_BLOCKED` |

## 3. 机器校验

```bash
python tools/license_audit.py
```

脚本读取已安装发行版元数据，核对声明依赖的许可是否在允许清单内，并对受限对象调用 `pipeline/sw_license_gate.py` 验证 fail-closed 行为；发现未登记或 AGPL/CC-BY-NC 依赖时返回退出码 1。
