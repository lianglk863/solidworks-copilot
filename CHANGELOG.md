# 变更记录

## V1.0.0 — 2026-12-24

首个正式打包版本。运行逻辑冻结，本版只做版本元数据、文档对齐、Git 仓库与发布包，不改动既有功能。

### 功能基线（自 2026-12-23 接收以来逐项落地并验证）

- **只读状态与建议卡**：读取活动文档、草图状态、选中数、特征列表、质量属性；本地规则引擎 `rules/sop_rules.json` 共 32 条规则（29 条基础 + D-07 / D-08 / M-01），离线生成建议卡。
- **L3 白名单采纳**：只放行 `sketch_relation`、`rename_feature`、`undo` 三类动作；必须 `confirm=true`，写前影子快照、写前预检、写后回读校验，响应带 `shadow_id / verify / rollback`。
- **写操作审计**：每次真实调用记 `logs/apply.log`；影子记录落 `logs/shadow/<shadow_id>.json`。
- **交图体检（C-01）**：上传工程图 PDF 或 DXF，读文本层尺寸与模型真值比对，查漏标 / 错标；已用真实 SolidWorks 2023 国标 A4 工程图 PDF 校准。
- **报错速查**：按症状出规则号与处理建议。
- **一键诊断**：逐项检查 COM 只读调用与依赖可用性。
- **陪练模式（T3）**：CSWA / CSWP × 轴 / 板 / 支架 / 箱体 共 8 题；按评分点批改，不代画；扣分点映射到规则号。
- **薄弱项清单**：`/api/weak_profile` 按失分次数、累计丢分、优先级聚合，并推荐对应练习题。
- **复盘沉淀（T4）**：`logs/apply.log` 错因周表、改前 / 改后命中率对比（基线 1/18 → 18/18）。
- **交付门禁（P1）**：G1–G8 八道门禁，无自动判据者如实标 `manual`，不自动放行。
- **权限分级（P2）**：`read-only`（默认）/ `standard` / `full`；`full` 仍受白名单与确认门禁约束；请求体自带 `mode` / `permission_mode` / `elevate` 一律 400 `SELF_APPROVAL_PROHIBITED`。
- **真机验收（P3）**：V-01..V-06 按「输入 → 判据 → 实测证据」输出，并可落盘 `verification/live_proof_*.md/.json`。
- **GD&T 速查与防 NG 参数体检（P4/P5）**：8 种形位公差符号与基准 A/B/C 规则；壁厚 / 孔边距 / 孔间距 / 圆角 / 孔径 5 条绝对阈值 + 2 条相对比例，缺参跳过。
- **文档切换即重置会话**：文档身份键变更即清 5 秒状态缓存、建议卡会话号 +1、写 `logs/doc_switch.log`；`/api/snapshot` 返回 `doc_identity`；两版面板同步清空旧建议卡与旧体检结果。
- **错题 → 规则号**：批改输出 `wrong_rule_details`；仅 `record=true` 才写 `logs/drill_attempts.jsonl`。
- **连接稳健性**：HTTP/1.0 强制短连接、5 秒状态缓存合并 COM 采集、动作后失效缓存；15 并发实测 0.003–0.099 秒、无 ESTABLISHED 堆积。
- **自启与守护**：HKCU Run 用户级自启（无需管理员）；守护用 TCP 端口探测自愈，不触发 COM。
- **原生 TaskPane 插件（可选）**：C# COM Add-in，无 Visual Studio 可用 .NET 自带 csc 编译；无管理员权限时用用户级注册脚本 / `load_addin.py` 挂载。
- **两版面板**：现代浏览器 `panel/index.html`；TaskPane 内嵌 IE 用 `panel/ie.html`。界面含当前状态、建议卡、交图体检、报错速查、一键诊断、陪练与薄弱项、复盘、交付门禁 / 验收 / GD&T / 防 NG、撤销与复制给 AI。

### 实测记录

- 7 组单测全过：`test_drawing_check`、`test_dxf_check`、`test_selftest`、`test_rule_engine_t2`、`test_t3_t4`、`test_five_ports`、`test_three_localized`。
- 两版面板 JS 语法 `node --check` 通过。
- 临时副本 mock 模式端口 8799 空跑通过（验收 6/6、10 并发全 200）。
- 生产真机（SOLIDWORKS Premium 2023 SP1.0）：`/api/selftest` 10/10；`/` 与 `/ie` 均 200；文档切换 `real_bracket.SLDPRT` ↔ `工程图1 - 图纸1` 会话号 0→1→2；重命名 `凸台-拉伸1 → 安装板-凸台` 往返两次 `verified`；未进草图直接加关系被预检拒绝（`skipped_precheck`）。

### 已知边界

- 图纸体检基于 PDF / DXF 文本层尺寸比对，不做图像识别；GB 数值以标准原文为准。
- 仅用 1 个真实零件与 1 张自建工程图完成 T0 校准。
- 不改尺寸、不改特征参数、不删配合；不自动建模、不自动放行门禁。
- 仅监听 `127.0.0.1`，不上传模型数据。
- 本版未新增安装包 / 授权码 / 多版本兼容层；仍以源码 + 脚本方式运行。
