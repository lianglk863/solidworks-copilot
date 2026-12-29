# 第三方许可与边界声明（开源发布前必读）

本仓库（`solidworks-copilot`）**只包含自有代码**，许可证为根目录 `LICENSE`（MIT）。
以下第三方模型/权重/数据**不在本仓库内分发**，各自许可独立：

| 名称 | 位置 | 许可 | 说明 |
|---|---|---|---|
| CAD-Recode v1.5（filaPro/cad-recode） | 模型权重/官方源码/数据集 | **CC-BY-NC-4.0（非商用）** | 仅作研究/评估；本仓库不内嵌其权重与 `demo.ipynb` 抽出的模型类；`gen_adapter` 对其商业用途门禁拦截（`UPSTREAM_LICENSE_BLOCKED`） |
| Qwen2-1.5B | 分词器/基座 | 随上游（Qwen 许可） | 未内嵌权重 |
| OCP / CadQuery | 运行依赖 | Apache-2.0 / LGPL-2.1（随包） | 通过 pip 安装，不内嵌源码 |
| SolidWorks | 外部宿主 | 商业许可 | 仅本机 COM 自动化调用，不随仓库分发 |
| Qwen2.5-VL 3B（`qwen2.5vl:3b`） | 本地 ollama 服务 | Apache-2.0（系列权重） | 通过本地 ollama 拉取运行，权重不随仓库分发；`pipeline/vlm_review.py` 仅 HTTP 调用 `127.0.0.1:11434` |
| moondream:latest | 本地 ollama 服务 | Apache-2.0（上游模型） | 已实测结构化审查不可靠，未作为默认视觉复核后端；权重不随仓库分发 |
| build123d / OCP | 运行依赖 | Apache-2.0 / LGPL-2.1（随包） | `pipeline/b123d_route.py` 子进程 AST 白名单调用，不内嵌源码 |

## V4.0 开源移植来源（仅借鉴结构/思路，未复制上游源码进仓库）

| 仓库 | 许可 | 移植内容 | 本机重验边界 |
|---|---|---|---|
| `wzyn20051216/solidworks-automation-skill` | MIT | 三层验证边界契约 `capabilities.verify_contract()`、ISO 公制粗牙底孔表与真 `ThreadFeatureData(CreateDefinition(87))` 路线 | 对方基线 SW2026 SP1.1，本机 SW2023 rev 31.1.0 逐项重验，结论不跨版本套用 |
| `czuryk/SolidworksMCP` | MIT | 早绑定 COM、Transform2 16 数布局、装配配合思路 | 仅在本机 SW2023 实机验证通过的能力标 verified |
| `aryesil/SolidworksMCP` | MIT | 事务计划 checkpoint/rollback 思路（本仓库以「只改副本 + 源 SHA 复核」实现） | 不改源文件，副本输出与 SHA 回读留证 |
| `Pan-Chera/Multi-Agent-CAD` | MIT | 四段 agent + 确定性翻译 + 双引擎 QA 架构（公开仓库当前只剩文档，仅借架构） | 无上游源码可搬 |
| `rockandsalt/solidworks_mcp` | AGPL-3.0 | 仅参考派生视图/GD&T 能力边界，**未复制任何代码** | AGPL 传染性不引入本仓库 |
| `QwenLM/Qwen-VL`、`m87-labs/moondream`、`xorbitsai/inference` | Apache-2.0 | 本地 VLM 部署路线与 OpenAI 兼容接口做法 | 8 GB 显存仅可跑小尺寸量化模型，实测有误报，不自动放行 |

## 许可门禁（V3.13）
- `pipeline/gen_adapter.py`：每个上游模型带 `license_spdx`、`commercial_use_allowed`、`commercial_block_reason`；
  `propose_from_upstream(..., commercial_use=True)` 在调用任何推理后端前对不可商用模型返回 `UPSTREAM_LICENSE_BLOCKED`。
- `upstream_catalog()` 返回 `license_gate` 汇总（`commercial_allowed_models` 当前为空）。

## 发布检查清单
- 确认未把 `D:/workbuddy_models/`（权重、`cadrecode_model.py`）或任何 `*.safetensors`、`.FCStd`、`.SLDPRT` 产物加入 git（`.gitignore` 已忽略日志/产物；`git ls-files` 无权重/模型文件）。
- 若要对外宣称"可商用"，需先替换为可商用权重或自训，再更新 `UPSTREAM_MODELS[*].commercial_use_allowed` 并补对应证据。
