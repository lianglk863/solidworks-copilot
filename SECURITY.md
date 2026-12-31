# 安全与误报反馈（SECURITY）

## 报告安全缺陷

请勿在公开 Issue 中披露敏感细节。用 GitHub 私有漏洞报告（Security Advisories）或联系维护者，附上：触发路径、输入样例、实际影响、复现命令。

## 本项目的安全边界

- 沙箱执行：`pipeline/sandbox_exec.py` 通过 AST 白名单与子进程运行外部代码；可选 Docker/WSL 隔离（`--network=none --read-only --cap-drop=ALL`）。
- 路径与改图：`sw_export` 拒绝覆盖源文件与非法扩展名；`drawing_edit` 只写副本并校验受保护图层/实体指纹；`enterprise.py` 做租户隔离、RBAC 与哈希链审计。
- 商用合规：`sw_license_gate.py` 对 CC-BY-NC 权重、商业 CAD 插件/宿主、AGPL 依赖 fail-closed。
- 人工确认：生成式证据包 `auto_release_allowed=False`，审批禁止自审批，视觉复核不自动放行。

## 已知限制

- 应用层审计哈希链不替代 WORM 存储或可信时间戳。
- 单机 SQLite 多租户模型不是 SaaS 级隔离；不应直接暴露到公网。
- 自动门禁是确定性自检，不能替代真实用户与外部对抗测试；发现"自检误放行"请按上面方式报告，也可提公开 Issue（脱敏后）。
