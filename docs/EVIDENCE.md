# 证据索引与复现指南

## 原则

能力矩阵的四级标签（verified / stable / pilot / blocked）遵循三层验证边界：
- **L1**：离线确定性单测（`python -m pytest -q`）
- **L2**：真机/实跑回读证据（SolidWorks 2023 / OCP / build123d / FreeCAD / ollama）
- **L3**：人工审核与放行（G1–G8 门禁 + 四项确认清单 + 人工署名）

`verified` 必须同时具备 L1 + L2。`evidence/v4.2.0/MANIFEST.json` 给出本仓库收录的真机日志 SHA256；所有日志路径已脱敏为 `<REPO_ROOT>` / `<EVIDENCE_WORKDIR>`，**不指向作者本机私有目录**。

## 任何人都能独立复现的命令

```bash
# 0) 安装与环境自检（依赖上界已锁；GPU 契约单测可选 .[gpu]）
pip install -e ".[cad,dev]"
swcopilot-doctor

# 1) 校验证据清单 + 版本一致性 + 能力契约 + 核心离线测试
python evidence/verify.py

# 2) 全量离线回归（302 项收集；干净环境 279 passed / 23 skipped / 0 failed；
#    需要 FreeCAD 1.1 无头运行时，否则其中 8 个文件报 FREECAD_RUNTIME_MISSING）
python -m pytest -q

# 2a) 跨平台可移植子集（macOS / 干净 Linux 无 FreeCAD 时使用；与 CI 单源一致）
python -m cli portable-suite --info
swcopilot portable-suite
# macOS 前提：Apple Silicon + macOS 14+（simplecadapi / torch wheel 仅 macosx_14_0_arm64），
# 并另建 SimpleCADAPI 隔离 venv 后设置 SWCOPILOT_STEP_PYTHON，详见 README「2.1 跨平台可移植测试集」

# 3) V4.2 五维补全 15 项
python -m pytest -q tests/test_v59_five_dim_closure.py

# 4) 不连 SolidWorks 的端到端示例
python examples/quickstart.py --mock

# 5) 连本机 SolidWorks 的真机示例（L2 复现）
python examples/quickstart.py --sw --out _quickstart_out
```

## V4.2 真机证据对照

| 证据文件 | 内容 | 实测数值 | 复现方式 |
|---|---|---|---|
| `evidence/v4.2.0/new_ops.log` | 4 类新特征（polygon/slot/circular_pattern/move_copy_body） | 10392.3 / 2902.65 / 47249.55 / 6283.19 mm³，与解析值一致 | `examples/quickstart.py --sw`（模板生成含 polygon + circular_pattern）或 `tests/test_v59_five_dim_closure.py` 校验部分 |
| `evidence/v4.2.0/assembly_step.log` | 3 实例装配 STEP 受控合并 | 61697 字节、4 OCP solids，SW = OCP 19578.1 mm³（rel 0.0000%） | 本机 SW 在线时调用 `pipeline/sw_assembly_step.py::export_assembly_step` |
| `evidence/v4.2.0/dual_backend.log` | 同源双后端 SW↔build123d | flange 47249.55 vs 47249.5535；plate 45500.73 vs 45500.731；rel 0.0000% | `pipeline/b123d_to_sw.py::dual_build` |
| `evidence/v4.2.0/generative_template.log` | 模板生成 + 人工放行证据包 | Φ120 法兰特征树 4 项、107574.42 mm³ 精确；`pending_human_release → released` | `examples/quickstart.py --sw` |
| `evidence/v4.2.0/full_regression_summary.txt` | 全量离线回归摘要 | `291 passed in 615.15s` | `python -m pytest -q` |
| `evidence/v4.2.0/ci_cross_platform.txt` | Actions 三平台门禁 | run `52913683355`（HEAD `c0b0c39`）：windows 2m41s / ubuntu 1m35s / macos 7m3s，各全绿；历史 run `52765051579` 亦全绿 | push 到 main 触发 `tier1_cross_platform.yml` |

## 第三方验收限制（诚实边界）

1. SolidWorks 仅 Windows 且需商业许可，CI runner 无法安装；因此所有 SW L2 项**必须由复现者在本机重跑**，不能只凭本目录日志认定本机可用。
2. 本仓库不自带 CC-BY-NC 模型权重、ODA Converter、客户现场实测样本；对应通道默认 fail-closed 或 `awaiting_measured_samples`。
3. 83 条知识条目需领域工程师署名审核，当前 0 条通过；审核_packet 流程见 `pipeline/knowledge_review.py`。
4. 开放求解器 CalculiX 为 GPLv2 子进程调用，商用前须法务复核；见 `docs/LICENSE_AUDIT.md`。
