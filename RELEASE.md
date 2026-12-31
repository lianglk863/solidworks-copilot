# 版本与发布管理（RELEASE）

## 版本号规则

`主.次.修订`（与 `VERSION` 文件、`pyproject.toml [project].version` 一致）：
- 主版本：定位或架构变化
- 次版本：新增能力/模块
- 修订版：缺陷修复与文档同步

单源版本校验：`python tools/version_check.py`（检查 `VERSION`、pyproject、agent_mcp、gated_pipeline、capabilities.yaml/json 一致性；不一致退出码 1）。

## 发布前清单

1. 备份：`cp -r <repo> <backup_path>`，记录备份路径。
2. 离线全量回归：`python -m pytest -q` 全绿。
3. 版本一致性：`python tools/version_check.py` 返回 OK。
4. 能力矩阵：`python capabilities.py export && python capabilities.py check`；`verify_contract.ok=true`。
5. 环境自检：`swcopilot-doctor` 核心依赖 PASS。
6. 真机证据：新增/升级 `verified` 能力须附 L2 日志与复现命令，入库到 `evidence/` 并登记 `docs/EVIDENCE.md`。
7. 文档：`README.md` / `README_EN.md` / `CHANGELOG.md` 更新；旧报告归入 `archive/reports/`，不在根目录堆叠。
8. 推送与 CI：`git push origin main` 后确认 `Tier1 cross-platform headless gate` 三平台全绿。
9. `ci.yml` 修改另需 `gh auth refresh -h github.com -s workflow` 授权；不要用版本膨胀掩盖未整理的管理问题。

## 打标签

仅在清单全部通过后打轻量标签：`git tag -a v4.2.0 -m "V4.2.0 ..." && git push origin v4.2.0`。
