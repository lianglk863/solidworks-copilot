## 变更说明

- 对应 Issue：
- 变更类型：功能 / 修复 / 文档 / 归档（选一）

## 验证（按 RELEASE.md 清单）

- [ ] `python -m pytest -q` 全绿
- [ ] `python tools/version_check.py` 通过
- [ ] `python capabilities.py export && python capabilities.py check` 通过（如涉及能力矩阵）
- [ ] `swcopilot-doctor` 核心依赖 PASS
- [ ] 新增 `verified` 能力附 L1+L2 证据与复现命令；无 L2 已标 `stable`
- [ ] 新增第三方依赖已在 `docs/LICENSE_AUDIT.md` 与 `THIRD_PARTY_NOTICES.md` 登记许可
- [ ] 未绕过四段门禁、受保护图层、人工放行与 fail-closed 边界
