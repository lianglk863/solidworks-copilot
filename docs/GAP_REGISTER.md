# 十条评审发现的处置台账（2026-12-31）

逐项对应评审意见，区分**代码侧已修**、**已缓解**、**外部/人工依赖不可由代码解决**。不把未完成项包装成已闭环。

| # | 评审发现 | 处置 | 具体落地 | 仍存在的边界 |
|---|---|---|---|---|
| 1 | 0 star / 0 fork、仓库无描述无 topics | **已修可修部分，采用度保留外部** | 通过 GitHub API 设置 description 与 11 个 topics；新增 `CONTRIBUTING.md`、`SECURITY.md`、`.github/ISSUE_TEMPLATE/bug_report.yml`、`feature_request.yml`、`.github/PULL_REQUEST_TEMPLATE.md` | stars/forks/issue 讨论需真实用户，不能伪造 |
| 2 | README 是流水账、无安装与上手、全中文 | **已修** | 根目录 `README.md` 重写为定位/安装/快速上手/架构/能力边界/证据索引（约 5k 字符）；新增 `README_EN.md` 英文版；旧 161k 流水账保留 `archive/README_v42_detail.md`，逐版本细节在 `CHANGELOG.md` | 英文版与中文版需持续同步 |
| 3 | 根目录被一次性脚本与客户项目淹没 | **已修** | `git mv` 归档 42 个文件到 `examples/grain_silo/`（22）、`archive/scripts/`（4）、`archive/reports/`（12）、`docs/`（3）、`archive/`（1）；根目录入库文件由 68 → 26；新增 `archive/README.md` 与 `examples/grain_silo/README.md` | 本地 gitignore 的临时产物仍在磁盘，但不入库 |
| 4 | 不可 pip 安装、依赖重、换机难跑 | **已修** | 新增 `pyproject.toml`（可编辑安装 + `core/cad/dev/all` extras + 2 个 console script）、`cli.py`（`doctor/version/panel/mcp/selftest`）、`.env.example`、`examples/quickstart.py`（`--mock`/`--sw`）；实测 `pip install -e .` 与 `swcopilot-doctor` PASS | 仍需 Windows + SolidWorks 2023 才能出原生特征树；wheel 非可编辑安装不支持（运行时数据按源码根定位，已明示） |
| 5 | verified 证据指向作者本机路径、CI 只跑 6 项 | **已修可修部分** | 6 份真机/CI 日志脱敏入库 `evidence/v4.2.0/` + `MANIFEST.json` SHA256；`docs/EVIDENCE.md` 列复现命令；6 条 V4.2 verified 能力 evidence 改为仓库内相对路径；新增 `evidence/verify.py` 校验清单/版本/契约/离线测试；新增 `tests/test_v60_adversarial_oracles.py` 11 项独立预言机测试 | SolidWorks 无法装进 CI runner，L2 真机项必须由使用者在本机重跑；CI 仍只有 6 项可移植门禁 |
| 6 | 广度大于深度、4 模板、实测通道空、知识 0 通过 | **部分缓解，数据/深度仍需真实项目** | 新增 `examples/quickstart.py` 串联 5 条链路供真实项目起步；`measured_samples.validate_samples` 补 NaN/±inf/非正数对抗校验；V4.3 对抗测试覆盖解析几何、计划畸形、审计篡改、许可门禁；能力矩阵如实保留 stable 22 / blocked 2 | 模板仍 4 类；现场样本与 83 条审核仍为空/未通过；深度靠持续真实项目打磨，无法靠加测试伪造 |
| 7 | 知识库 83 条全 pending、单人维护瓶颈 | **已缓解，审核权仍归人** | `pipeline/knowledge_review.py` 新增 `make_packet()`（导出 Markdown 审阅工作单 + CSV 决策表，可交外部工程师离线审阅）与 `import_decisions()`（校验署名与内容指纹，过期/未署名拒绝，逐条走 provenance 自动备份）；新增 CLI `packet` / `import-decisions` | 83 条实际技术审核仍必须由具名人工完成；系统不自动批准 |
| 8 | 许可边缘（AGPL/GPL/CC-BY-NC/ODA） | **已修并新增主动排查** | 实测依赖元数据发现 `PyMuPDF` 为 AGPL-3.0/Artifex 双许可且全库 0 import，已从 `pyproject.toml [cad]` 移除；新增 `docs/LICENSE_AUDIT.md`（逐包实测许可与隔离方式）与 `tools/license_audit.py`（元数据白名单 + 11 项受限 fail-closed 校验）；已删除 `tier1_cross_platform.yml` 中的 `pymupdf` 并推送生效，本地 `ci.yml` 同步删除 | 远端 `ci.yml` 仍含 `pymupdf`（缺 workflow scope 无法推送，需 `gh auth refresh -h github.com -s workflow`）；商用前法务复核不可省 |
| 9 | 自检缺外部对抗、无用户反馈回路 | **已修可修部分** | 新增 `tests/test_v60_adversarial_oracles.py`（解析公式/OCP 独立体积预言机、受保护实体攻击、40 组畸形计划 fuzz、NaN/零方差样本、审计篡改、11 项受限许可全拦截、证据清单 SHA256、知识审阅包拒绝未署名）；Issue/PR 模板与 `SECURITY.md` 开放外部误报反馈 | 真实用户反馈回路仍需外部采用 |
| 10 | `ci.yml` 缺 workflow scope、旧脚本留档、版本号刷太快 | **已修可修部分** | `RELEASE.md` 发布清单与打标签规则、`tools/version_check.py` 单源版本一致性门禁（VERSION/pyproject/能力矩阵/agent_mcp/gated_pipeline）、根目录归档、`archive/README.md` 索引 | `ci.yml` 推送仍需 `gh auth refresh -h github.com -s workflow`；版本节奏属维护纪律，需后续克制 |

## 总体结论

本次修复把「工程规范强、产品化与可复现弱」中**可工程化解决的部分**全部落地；剩余项均是外部事实（真实采用度、SolidWorks 商业许可、现场实测记录、人工审核署名、GitHub workflow 授权、法务复核），已在各处如实标注，未伪造闭环。
