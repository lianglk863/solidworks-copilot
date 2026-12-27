# 第三方许可与边界声明（开源发布前必读）

本仓库（`solidworks-copilot`）**只包含自有代码**，许可证为根目录 `LICENSE`（MIT）。
以下第三方模型/权重/数据**不在本仓库内分发**，各自许可独立：

| 名称 | 位置 | 许可 | 说明 |
|---|---|---|---|
| CAD-Recode v1.5（filaPro/cad-recode） | 模型权重/官方源码/数据集 | **CC-BY-NC-4.0（非商用）** | 仅作研究/评估；本仓库不内嵌其权重与 `demo.ipynb` 抽出的模型类；`gen_adapter` 对其商业用途门禁拦截（`UPSTREAM_LICENSE_BLOCKED`） |
| Qwen2-1.5B | 分词器/基座 | 随上游（Qwen 许可） | 未内嵌权重 |
| OCP / CadQuery | 运行依赖 | Apache-2.0 / LGPL-2.1（随包） | 通过 pip 安装，不内嵌源码 |
| SolidWorks | 外部宿主 | 商业许可 | 仅本机 COM 自动化调用，不随仓库分发 |

## 许可门禁（V3.13）
- `pipeline/gen_adapter.py`：每个上游模型带 `license_spdx`、`commercial_use_allowed`、`commercial_block_reason`；
  `propose_from_upstream(..., commercial_use=True)` 在调用任何推理后端前对不可商用模型返回 `UPSTREAM_LICENSE_BLOCKED`。
- `upstream_catalog()` 返回 `license_gate` 汇总（`commercial_allowed_models` 当前为空）。

## 发布检查清单
- 确认未把 `D:/workbuddy_models/`（权重、`cadrecode_model.py`）或任何 `*.safetensors`、`.FCStd`、`.SLDPRT` 产物加入 git（`.gitignore` 已忽略日志/产物；`git ls-files` 无权重/模型文件）。
- 若要对外宣称"可商用"，需先替换为可商用权重或自训，再更新 `UPSTREAM_MODELS[*].commercial_use_allowed` 并补对应证据。
