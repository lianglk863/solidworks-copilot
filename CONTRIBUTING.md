# 贡献指南（CONTRIBUTING）

欢迎报告真实环境失败、复现步骤、能力等级误标与文档缺口。本项目重视"诚实边界"，**不接受把未验证能力标成 verified 的改动**。

## 提交前检查

1. 装好依赖：`pip install -e ".[cad,dev]"`，运行 `swcopilot-doctor` 确认核心依赖 PASS。
2. 跑全量离线测试：`python -m pytest -q`（当前 291 passed）。
3. 如改了能力矩阵：以 `capabilities.yaml` 为源编辑，执行 `python capabilities.py export` 同步 JSON，并确认 `python capabilities.py check` 返回 `ok=true` 且 `verify_contract.ok=true`。
4. 如新增 `verified` 能力：必须同时给出 L1 单测与 L2 真机/实跑证据（含复现命令、版本号、数值结果）；缺 L2 请标 `stable`。
5. 如改了版本号：同步 `VERSION`、`pyproject.toml [project].version`、`pipeline/agent_mcp.py`、`pipeline/gated_pipeline.py` 与文档；运行 `python tools/version_check.py`（若存在）或 `python -m pytest tests/test_v31_trust.py`。

## 报告问题（Issue）

用 `.github/ISSUE_TEMPLATE/bug_report.yml` 提供：操作系统、Python 版本、SolidWorks/FreeCAD 版本、复现命令、实际错误码与日志片段。不要只写"不能用"。

## 代码与许可红线

- 不提交 CC-BY-NC / AGPL / 破解补丁代码或权重；商用路径必须走 `pipeline/sw_license_gate.py`。
- 不绕过四段门禁、受保护图层、人工放行与审批禁自审批。
- 新增第三方依赖须在 `docs/LICENSE_AUDIT.md` 与 `THIRD_PARTY_NOTICES.md` 登记许可与隔离方式。
- 外部依赖缺失时 fail-closed，返回明确错误码，不伪造成功。

## 目录纪律

根目录只放核心框架与工程配置；一次性探针放 `archive/scripts/`，历史报告放 `archive/reports/`，客户项目示例放 `examples/`。
