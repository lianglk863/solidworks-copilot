# SolidWorks Copilot V3.1.0

给 SolidWorks 2023 配的本地「带教 + 交图把关 + 确认后替你干」工具。定位一句话：**AI 设计辅助人工作图**——人做决定、人点确认，机器负责查状态、给带数值的步骤、按设计单出图出料、并把每次交付的证据链落盘。

系统分四层，V3.1.0 是第四层（可信交付层）：

| 层 | 入口 | 能力 | 不做什么 |
|---|---|---|---|
| L1 副驾面板（V1，`server.py` + `panel/`） | 浏览器 `http://127.0.0.1:8765` | 只读状态、建议卡、白名单采纳（仅 3 类动作）、交图体检、报错速查、一键诊断、陪练/薄弱项/复盘、交付门禁 G1–G8、真机验收、GD&T、防 NG 参数体检 | 不改尺寸、不改特征参数、不删配合；白名单外一律拒绝 |
| L2 设计流水线（V2，`pipeline/`） | `python pipeline\runner.py --spec …` | 设计单 JSON → 校验/DFM → 建模（写材质）→ 装配（配合 + 干涉）→ 工程图（自动带尺寸）→ 下料 DXF/套料 → 报告 | 只支持「底板 + 立板 + 1~2 片三角筋板」板式支架一种拓扑；不做形位公差/粗糙度/配合自动标注 |
| L3 自建智能体（V2.1，`pipeline/agent.py`、`agent_mcp.py`） | WorkBuddy MCP / 命令行 `-i` / OpenAI 兼容端点 | 17 个工具：查状态、手动指导、口语需求转设计单、确认后建模、图纸体检、DFM、知识库检索与出图预检、能力矩阵、尺寸链、知识溯源等 | 确认前不动 SolidWorks；缺参数只问不编；连不上 SolidWorks 降级 `deck_only` 只给手动步骤 |
| L4 可信交付层（V3.1，本次） | 智能体工具 + runner 自动落盘 + 独立命令行 | 能力四级标签、统一状态词表与 Trace、交付新鲜度门禁、0–100 风险分、图纸追加 4 项检查、知识库 SHA256 溯源与人工审核、尺寸链计算、审批审计链、结构化失败报告 | 7 项能力明确登记为 blocked，调用返回 `CAPABILITY_GAP`，不谎报成功 |

版本：`3.1.0`（见 `VERSION`；逐版明细见 `CHANGELOG.md`）。V1 面板只监听本机 `127.0.0.1`，不联网、不上传模型；V2/V3 只有显式配置外部 LLM 端点时才联网。

---

## 0. V3.1.0 一页看懂

四层能力之上，V3.1 解决的是「**工具跑完 ≠ 任务完成**」：每个结果必须带状态、带证据、可追溯，失败要给出结构化报告。

| # | 机制 | 模块 | 一句话 |
|---|---|---|---|
| 1 | 能力矩阵（四级标签） | `capabilities.yaml` / `capabilities.py`（`capabilities.json` 镜像） | 24 项 = 17 工具（verified 13 / stable 3 / pilot 1）+ 7 项 blocked；未登记或 blocked → `CAPABILITY_GAP` |
| 2 | 统一状态词表 | `trust.py` | 所有结果归到 `ok / needs_input / deck_only / failed` 四态 |
| 3 | 结构化 Trace | `trust.py` + `pipeline/runner.py` | 每步记 name/status/耗时/输入指纹，落 `trace.json` |
| 4 | 交付新鲜度门禁 | `freshness.py` | 本轮没重写的旧文件 → `STALE_ARTIFACT` 拒绝交付；空目录 `NO_ARTIFACTS` |
| 5 | 交付清单与回读 | `freshness.py` | 落 `artifacts.json`（路径/字节/mtime/SHA256），`verify` 可查缺件/篡改 |
| 6 | 0–100 风险分 | `risk.py` | 确定性加权，每个扣分因子可解释；命中阻断因子 → `failed` |
| 7 | 图纸追加 4 项检查 | `drawing_check.py` | BOM↔气泡、重复标注、图框越界、尺寸链开口/闭合 |
| 8 | 知识库溯源 | `knowledge/provenance.py` | 83 条全部打内容 SHA256，默认全部「待人工复核」，人工 `approve` 才算已审核 |
| 9 | 尺寸链 / 公差累积 | `pipeline/tolerance_chain.py` | 极值法 + 均方根法（±3σ 假设）+ MMC 位置度奖励公差 |
| 10 | 审批审计链 + 失败报告 | `pipeline/runner.py`、`pipeline/agent.py` | 确认后先落 `approval.json` 绑定设计单指纹；失败落 `delivery_blocked.json` |

实跑验收（2026-12-26，Python 3.13.14）：`pytest` **103 passed, 1 deselected**；可靠性场景 **43/43**（12 正常 + 31 故障注入）；能力矩阵自校验 `ok`；知识库 `pending 83 / reviewed 0 / mismatch 0`。详见第 12 节。

---

## 1. 快速开始（Windows 10/11）

环境：64 位 Python 3.10–3.13（实测 3.13.14）；SolidWorks 2023 已启动且至少打开一个文档（仅真机功能需要）。

```bat
cd solidworks-copilot
pip install -r requirements.txt
```

先看面板（不需要 SolidWorks）：

```bat
python server.py --mock
```

浏览器打开 <http://127.0.0.1:8765>（旧内核或 TaskPane 内嵌页用 <http://127.0.0.1:8765/ie>）。

连真机（任选其一）：

```bat
python start_copilot.py      REM 拉起后台服务；SW 正在运行则顺带挂载 TaskPane 插件
python server.py             REM 前台运行，便于看日志
```

侧栏小窗：双击 `start_sidebar.bat`，或：

```bat
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app=http://127.0.0.1:8765 --window-size=380,940
```

配 PowerToys 的 Always on Top（Win+Ctrl+T）钉在 SolidWorks 右侧。

开机自启（用户级，无需管理员）：

```bat
python autostart.py --install     REM 写 HKCU Run 并启动后台守护
python autostart.py --status      REM 查看服务 / SW / 插件 / 自启项 / 守护状态
python autostart.py --uninstall   REM 移除自启项并停止守护
```

环境变量：`SW_PORT`（默认 8765）、`SW_MOCK=1`（等价 `--mock`）、`SW_PERMISSION_MODE`（见第 4 节）、`SW_NO_WORKER=1`（COM 退回单线程直连，默认启用 STA Worker）。V2/V3 可选：`SW_AI_BASE_URL` / `SW_AI_MODEL` / `SW_AI_API_KEY`（OpenAI 兼容端点）。

---

## 2. 能做什么（L1 面板）

| 模块 | 面板入口 | 说明 |
|---|---|---|
| 当前状态（只读） | 顶部卡片 | 活动文档、模块（钣金/焊件：板厚/R/K/法兰/平板型式 或 构件/剪裁/焊缝/切割清单）、草图状态、选中数（带类型：直线/圆弧/草图点/边线/面/实体等）、属性页命令（进行中时显示）、特征列表、质量属性 |
| 建议卡 | 顶部卡片 | 本地规则引擎按状态出建议；有动作时出蓝色「采纳」按钮；绘制圆角等属性页进行中时不出采纳，改给「先确认命令/标半径」卡（S-07）；钣金/焊件按模块给 SM-01~05 / W-01~05 带教卡 |
| 白名单采纳 | 建议卡按钮 / 底部「撤销上一步」 | 只放行 3 类：加几何关系、重命名特征、撤销；必须人工确认 |
| 交图体检 | 上传 PDF / DXF →「开始体检」 | 读文本层尺寸与模型真值比对查漏标/错标；DXF 另做 ezdxf 几何体检（单位 `$INSUNITS`、轮廓封闭性、重复/零长线、折弯线层、1:1 比例）；V3.1 追加 4 项检查（见 8.5）；只读不改图 |
| 报错速查 | 下拉症状 →「出建议卡」 | 10 条症状映射到规则号与处理建议 |
| 一键诊断 | 「运行诊断」 | 逐项检查 COM 只读调用与依赖可用性 |
| 陪练模式（T3） | 选证书 / 类型 →「出题」 | CSWA / CSWP × 轴 / 板 / 支架 / 箱体 共 8 题；按评分点批改 |
| 薄弱项清单 | 「薄弱项清单」 | 扣分点映射到规则号，按失分次数 / 丢分 / 优先级排序并推荐练习题 |
| 复盘沉淀（T4） | 「刷新复盘」 | `logs/apply.log` 错因周表 + 改前 / 改后规则命中率对比 |
| 交付门禁（G1–G8） | 「评估 8 道交付门禁」 | 无自动判据者标 `manual`，不自动放行；V3.1 起结果带 `status` |
| 真机验收（V-01..V-06） | 「采集并保存真机验收记录」 | 按「输入 → 判据 → 实测证据」输出并落盘 |
| GD&T 速查 | 「GD&T 速查」 | 8 种形位公差符号与基准 A / B / C 规则 |
| 防 NG 参数体检 | 填 5 个参数 →「参数体检」 | 壁厚 / 孔边距 / 孔间距 / 圆角 / 孔径：5 条绝对阈值 + 2 条相对比例；留空跳过；V3.1 起带 `status` |
| 文档切换重置 | 自动 | 换文档即清状态缓存、建议卡会话号 +1、清旧文档体检结果 |
| 复制给 AI | 底部「复制给 AI」 | 把状态与建议卡复制到剪贴板；AI 只出建议，落地仍走「采纳」 |

规则库：`rules/sop_rules.json` 共 **43 条**规则（29 条基础 + D-07 / D-08 / M-01 / S-07 + 钣金 SM-01~05 + 焊件 W-01~05），另有 `gb_hole_recommend`（4 组）、`error_quick`（10 条）、`gdt_checks`（5 组）、`dfm_rules`（3 组）、`process_rules`（3 组钣金/焊件工艺阈值）。

**钣金 / 焊件模块（V2.2）**：`sw_state` 一趟特征树遍历按类型识别 `module`（`sheet_metal` / `weldment` / `part`）并从 `ISheetMetalFeatureData` 只读板厚/折弯半径/K；规则引擎按模块出带教卡；`dfm_check` 传 `thickness_mm / bend_r_mm / hole_to_bend_mm / slot_to_bend_mm / weld_leg_mm / thin_mm` 时按工艺阈值评估。**只做识别 + 指导 + 体检，不自动建钣金/焊件。**

---

## 3. 日常使用顺序

1. 在 SolidWorks 里正常画，面板约 2 秒自动刷新。SolidWorks 关掉重开后服务端自动重连，无需重启面板或服务。
2. 看「当前状态」与「建议卡」；有蓝色按钮时点击 → 确认弹窗 → 执行。**正在用属性页命令（如草图圆角）时不会有采纳按钮**：先 ✓ 确认或 ✕ 取消，再看新卡。
3. 执行结果显示回读校验状态（`verified` 已核对 / `mismatch` 已自动改回 / `uncertain` 无观测证据）；做错点「撤销上一步」。
4. 交图前：上传 PDF 或 DXF →「开始体检」→ 有 BOM/气泡/尺寸链数据时用 `--extra` 或 `extra=` 跑追加 4 项检查 →「评估 8 道交付门禁」→「采集并保存真机验收记录」。
5. 要机器干活：在 WorkBuddy 里对智能体说需求（第 7 节），或在命令行 `python pipeline\agent.py -i`；它先给设计单摘要，你说「确认」才建模。
6. 练题：选证书 / 类型 →「出题」→ 自己建模 → 填答案 → 批改 → 看「薄弱项清单」。
7. 复看：点「刷新复盘」看周表与命中率；明细在 `logs/apply.log`、`logs/shadow/`。

---

## 4. 白名单、权限与红线

| 模式 | 允许的白名单动作 | 说明 |
|---|---|---|
| `read-only`（默认） | 无 | 只读分析；写动作全部拒绝 |
| `standard` | rename / undo / sketch_relation | 三类低风险动作；仍需 confirm=true 与人工确认 |
| `full` | 同 standard | 仍受白名单与确认门禁约束 |

- 权限只能由人切换：环境变量 `SW_PERMISSION_MODE`，或 `python permissions.py --set standard` 写入 `rules/permission.json`（本机文件不入库；仓库只带 `rules/permission.example.json`，默认只读）。
- 任何请求体里出现 `mode` / `permission_mode` / `elevate` 一律 400 `SELF_APPROVAL_PROHIBITED`。
- 白名单外动作（改尺寸、改特征参数、删配合、删特征、改材料、批量出图）永远拒绝，只提示不代做。
- 每次真实写调用写 `logs/apply.log`；影子快照写 `logs/shadow/<shadow_id>.json`；回读失配时 rename 自动改回原名并带回滚指引。
- V3.1 起：智能体 `run_pipeline` 的 `confirmed=true` 硬门禁不变，且确认后先落 `approval.json`（`mode=chat_confirmed`、`confirmed_by=user_chat`、`spec_sha256`），runner 复核指纹不一致直接拒绝交付（见 8.8）。

---

## 5. 知识库（`knowledge/`，v2.2.0）

`rules/sop_rules.json` 是机器可执行的硬规则；`knowledge/` 是带国标出处与官网来源的设计依据、功能索引与实测经验，出图前/后都参照。

- 三份速查：`01_机械制图国标.md`、`02_SOLIDWORKS官网功能与API.md`、`03_出图规范与自查清单.md`。
- 四份深化：`04_公差配合与形位公差.md`（IT 表、基本偏差、优先配合、GB/T 1182-2018）、`05_钢结构焊接与表面处理.md`（GB 50017 受弯/压弯/焊缝/高强度螺栓摩擦型连接 11.4.2/11.4.3/11.5 + GB 50205 6.3 + GB 50661/55006 + 镀锌）、`06_SOLIDWORKS工程图与自动化进阶.md`（2024 API 签名与位掩码）、`07_出图合规检查清单.md`（逐条门禁与 Top10 拒收项）。
- `kb.json`：**83 条**结构化卡片、**11 类**（国标、公差配合、形位公差、表面结构、焊接、钢结构、表面处理、API、SOLIDWORKS官网、出图清单、实测经验）。
- `kb_search.py`：多词 AND / 相关度排序 / 分类 / 标准号 / 文件过滤 / 统计；V3.1 起显示每条审核状态与内容指纹，`--verify` 做全库来源核验。
- `preflight.py`：**28 项**确定性出图前门禁（`--demo` 自测）。
- `provenance.py`（V3.1）：内容 SHA256 溯源 + 人工审核三态，见 8.6。

```bat
python knowledge\kb_search.py 焊缝
python knowledge\kb_search.py --standard "GB/T 324"
python knowledge\kb_search.py "焊缝 实线侧"
python knowledge\kb_search.py --stats
python knowledge\kb_search.py --verify
python knowledge\preflight.py --demo
python knowledge\provenance.py verify
python knowledge\provenance.py approve GB-T-14689 --by 张工
```

---

## 6. 设计流水线（L2 `pipeline/`，V2.x）

设计单 JSON → 校验 → DFM → 3 个零件（写材质）→ 装配体（配合 + 干涉检查）→ 4 张工程图（带自动尺寸，SLDDRW/PDF/DXF）→ 下料 DXF + 切割清单（Nestbolt 套料）→ 报告。

```bat
python pipeline\runner.py --spec pipeline\specs\bracket_100x80.json
python pipeline\runner.py --spec pipeline\specs\bracket_100x80.json --out pipeline_out\my_run
```

- 设计单样例：`pipeline/specs/bracket_100x80.json`（板式支架：底板 + 立板 + 1~2 片三角筋板，单位 mm）。
- 模块：`spec`（校验/DFM 折算）、`modeler`（建模 + 驱动尺寸 + 材质 + 装配 + 干涉）、`drafting`（工程图 + 自动尺寸）、`cutlist`（下料 DXF + Nestbolt 套料）、`nesting`、`planes`（中英文基准面定位）、`runner`（编排 + 交付判定 + 落盘）、`ai_bridge`（V2.0 LLM 闭环，备用）、`materials`（随附 `materials/gb_steel.sldmat`）。
- 自动尺寸：底板 L/W、4×φd、孔心距、立板 W/H、筋板 B/H、厚度由 `InsertModelAnnotations3` 带入；尺寸位置由 SolidWorks 自动摆放，出图后需人工扫一眼。
- 材质：写 `gb_steel` 牌号（Q235B/Q235/Q345B/45/304），标题栏质量由 SolidWorks 按真实密度现算；材料库缺失自动补装（覆盖前备份）。
- 配合与干涉：基准面距离/重合配合 + `IInterferenceDetectionMgr` 真实几何干涉检查（静态）。
- 套料（V2.3）：`cutlist.build()` 默认按板厚分组调用随附 Nestbolt v0.5.0（MIT，`tools/nestbolt/`），输出 1:1 套料 DXF、张数、利用率、重叠校验；缺二进制如实标注未套料。
- 可选 LLM 草拟（`ai_bridge.py`）：`SW_AI_BASE_URL` / `SW_AI_MODEL` / `SW_AI_API_KEY` → 口语需求 → 草拟设计单 → 人工确认 → 跑流水线 → 摘要回传。设计单必须人确认，LLM 不直接碰 SolidWorks。

**每次运行落盘**：报告 `report.json` / `report.md`、设计单副本、`approval.json`、`trace.json`、`artifacts.json`、`delivery_status.json`（失败时另有 `delivery_blocked.json`）、`drawing_checks/<label>.json`、工程图 PDF/DWG/DXF、下料 DXF、套料 DXF 等（见 8.8）。

---

## 7. 自建智能体（L3 `pipeline/agent.py` / `agent_mcp.py`，工具 17 个）

三种用法共用同一套工具：

1. **WorkBuddy 里直接问（推荐）**：`pipeline/agent_mcp.py` 是 stdio MCP 服务（SERVER_VERSION 3.1.0，无第三方依赖），登记到 `~/.workbuddy/mcp.json`（键 `solidworks-copilot-agent`）后在连接器管理页点「信任」即生效。
2. **命令行交互**（离线规则即可用）：

```bat
python pipeline\agent.py -i
python pipeline\agent.py --ask "拉伸凸台怎么手动做"
python pipeline\agent.py --ask "要一个120x80的L型支架，底板10厚，四个φ11孔离边15，立板120x70x10，一片40x50x8筋板，Q345B热镀锌"
```

对话里回复「确认」→ 写审批记录并自动建模出图；回复「手动做」→ 给带数值的手动步骤；回复「取消」→ 什么都不动。

3. **任意 OpenAI 兼容端点当大脑**（可选）：`chat_llm()` 用 function calling 自动选工具；不可用时退回离线规则并在回复里注明。

工具清单（17 个）：

| 类别 | 工具 | 等级 |
|---|---|---|
| 帮助/状态 | `agent_help`、`sw_status` | verified |
| 手动带教 | `manual_guide`（操作步骤库 14 主题含钣金/焊件 + 报错速查 10 条 + GB 孔规格 + GD&T）、`manual_plan`（按设计单出带数值步骤） | verified |
| 需求与执行 | `parse_requirement`（缺项只问不编）、`run_pipeline`（confirmed 硬门禁；SW 不可用降级 `deck_only`） | verified |
| 体检与速查 | `check_drawing`（PDF/DXF 体检 + 追加 4 项）、`dfm_check`、`gdt_lookup`、`preflight_check`（28 项） | verified |
| 知识库 | `kb_search`（83 条，带审核状态）、`kb_provenance`（单条或全库指纹核验） | verified / stable |
| 交付 | `read_report`（含交付状态与风险分）、`list_outputs`、`install_material_lib` | verified / stable |
| V3.1 新增 | `capability_matrix`（四级标签与 blocked 清单）、`tolerance_chain_check`（极值法 + RSS + MMC） | stable / pilot |

V3.1 约定：`dispatch()` 对任何工具结果统一附 `status`（`ok/needs_input/deck_only/failed`）与 `capability: {id, level}`；调用不存在的工具返回 `code=CAPABILITY_GAP`；工具异常按是否 SW 不可用分为 `deck_only` 或 `failed`。

真机实测（2026-12-24，离线规则模式，SolidWorks 2023 SP1.0）：120×80×10、4×φ11 边距 15、立板 120×70×10、一片 40×50×8 筋板、Q345B 热镀锌 → 解析一次正确 → 确认后流水线 54.2 s、0 错误：配合 6/6、干涉 0 处、自动尺寸 [1,8,0]/[2,1,0]/[0,1,2]、下料合计 1.4460 kg。

---

## 8. 可信交付层（L4，V3.1.0 新增）

只借 4 个 GitHub 同类项目的**设计思路**，不拷代码：

| 来源 | 借鉴什么 | 落到哪 |
|---|---|---|
| wzyn20051216/solidworks-automation-skill（3,611★ MIT） | 「Tool success ≠ Task success」、能力四级标签、交付新鲜度门禁、结构化 Trace、43 个可靠性场景 | `capabilities.*`、`freshness.py`、`trust.py`、`pipeline/runner.py`、`tests/test_reliability.py` |
| Haruhi764/OmniSolidWorks-Skill（184★ MIT） | 图纸 BOM—气泡—尺寸链—图框确定性检查 | `drawing_check.drawing_extra()` |
| vanyu0710/Varen-AI-CAD（67★ AGPL，只学思路） | 审批才动几何、门禁不过拒绝交付并出结构化失败报告、知识库原件 SHA256 + 人工审核 | `approval.json`、`delivery_blocked.json`、`knowledge/provenance.py` |
| almightyshui/Mechanical-AI-Skill（45★ MIT） | 统一状态词表、0–100 风险分、降级 `deck_only`、公差链 | `trust.py`、`risk.py`、`pipeline/tolerance_chain.py` |

### 8.1 能力矩阵（`capabilities.yaml` 源 + `capabilities.json` 镜像 + `capabilities.py`）

- 源文件为 **`capabilities.yaml`**（人读/评审版，需 PyYAML，已写入 `requirements.txt`）；`capabilities.json` 是同内容机器镜像，由 `python capabilities.py export` 同步，单测断言两份内容一致。`capabilities.load()` 默认读 YAML，YAML 缺失时回落 JSON。
- 当前登记 **24 项**：17 个工具（**verified 13 / stable 3 / pilot 1**）+ 7 项 blocked 能力。
- 等级定义：`verified` 有离线确定性测试 + 真机/实跑日志证据；`stable` 有离线测试未真机全链路复核；`pilot` 逻辑与单测通过但缺真实项目样本校准；`blocked` 明确不支持，调用返回 `CAPABILITY_GAP` 并给替代路径。
- 每条带 `evidence`（依据）与 `limitation`（限制）；`capabilities.validate(tool_names)` 双向核对「工具 ↔ 登记」；`gate(id)` 判定是否放行。
- `Agent.dispatch()` 对未知工具返回 `{"ok": false, "status": "failed", "code": "CAPABILITY_GAP", …}`；每个结果附 `capability.level`。
- 命令：`python capabilities.py`（全量矩阵）、`python capabilities.py 尺寸链`（过滤）、`python capabilities.py export`（重写 YAML + JSON 镜像）、`python capabilities.py check`（自校验 JSON 输出）。

7 项 blocked（明确不做）：

| ID | 能力 | 现状 |
|---|---|---|
| `model.general_topology` | 任意拓扑零件自动建模 | 自动建模仅板式支架一种拓扑，其他走 `manual_plan` |
| `model.sheetmetal_auto` | 钣金件自动建模 | 只做识别/带教/参数体检 |
| `model.weldment_auto` | 焊件自动建模 | 只做识别/带教/参数体检 |
| `drawing.gdt_auto_annotate` | 形位公差/粗糙度/配合公差自动标注 | 工程图只带驱动尺寸；可 `gdt_lookup` 速查后人工补标 |
| `assembly.exploded_view` | SolidWorks 原生爆炸视图 | 未实现；交互预览里的爆炸滑块是网页演示，不是 SLDASM 特征 |
| `assembly.motion_simulation` | 运动仿真/动态干涉 | 只有静态几何干涉检查 |
| `review.visual_llm` | 多智能体视觉复核 | 无视觉模型接入；图纸复核走 `drawing_check` 确定性规则 + 人工目检 |

### 8.2 统一状态词表 + 结构化 Trace（`trust.py`）

| 状态 | 含义 |
|---|---|
| `ok` | 全部判定通过，可交付 |
| `needs_input` | 有警示/待人工复核/缺参数，需补信息或人工确认 |
| `deck_only` | 降级模式：只给文档/手动步骤，没有真实建模产物 |
| `failed` | 有阻断性错误（校验失败/门禁不过/产物过期/干涉/工具异常） |

- 映射函数：`from_overall()`（pass→ok、warn/manual/partial→needs_input、fail/ng→failed）、`from_bool()`、`from_legacy()`、`normalize()`、`is_sw_unavailable(exc)`。
- 已接入：`dispatch` 全部结果、`dfm.check_params`（含 `risk`）、`review.weekly_stats / hit_rate_compare / build_report / api_summary`（含 `risk`）、`delivery_gates.evaluate`、`drawing_check.check`、`run_pipeline`、`runner` 报告。
- `Trace`：`run_id / producer / started_at / total_ms / total_steps / failed_steps / status / steps[]`，每步 `seq / name / status / elapsed_ms / inputs_sha256 / detail`；支持 `span()` 上下文管理器（不吞异常）；`write()` 落 JSON。
- `run_pipeline` 降级：SolidWorks 连不上 → 返回 `status=deck_only, code=SW_UNAVAILABLE` + `manual_plan` 手动步骤文本，并注明「未建模、未出图、未伪造成功」；其他异常 `failed`。

### 8.3 交付新鲜度门禁 + 交付清单（`freshness.py`）

- 运行开始时 `snapshot(out_dir)`（相对路径 → bytes/mtime/sha256，排除 `artifacts.json`/`delivery_status.json`/`delivery_blocked.json`/`~$*`）。
- 结束时 `check(out_dir, before, run_start, slack_s=2)`：
  - 本轮开始前已存在、且本轮结束时 sha256 与 mtime 都没变 → 未重写的旧文件 → `STALE_ARTIFACT`；
  - mtime 早于 `run_start − 2s` → 同判 `STALE_ARTIFACT`；
  - 目录为空 → `NO_ARTIFACTS`；目录不存在 → `NO_OUTPUT_DIR`；
  - 全部本轮新写 → `ok`。
- 失败时 runner 把错误写入 `report.errors`，风险分记 `stale`（+40，阻断）→ `status=failed`。
- `artifacts.json`：`generated_at / count / artifacts[{path, bytes, sha256, mtime}] / meta`；`python freshness.py verify <out_dir>` 回读：缺清单 `NO_MANIFEST`、缺件 `MANIFEST_MISSING`、字节或 SHA256 不符 `MANIFEST_TAMPERED`。

### 8.4 0–100 风险分（`risk.py`）

确定性加权，`score` 封顶 100，每个因子写进 `factors[{code, points, detail}]`：

| 因子 | 权重 | 阻断 | 因子 | 权重 | 阻断 |
|---|---|---|---|---|---|
| `error` | 25 | 是 | `drawing_fail` | 20 | 是 |
| `gate_fail` | 25 | 是 | `extra_fail` | 12 | 是 |
| `gate_warn` | 8 | 否 | `extra_warn` | 6 | 否 |
| `gate_manual` | 3 | 否 | `interference` | 20/处 | 是 |
| `dfm_ng` | 10/条 | 否 | `stale` | 40 | 是 |
| `drawing_missing` | 12/处 | 是 | `unreviewed_kb` | 2/条（上限 10 条） | 否 |
| `drawing_mismatch` | 12/处 | 是 | `warning` | 2/条 | 否 |

- 等级：`low` 0–19 / `medium` 20–49 / `high` 50–79 / `critical` 80–100。
- 任一阻断因子命中 → `status=failed`；无阻断但总分 > 0 → `needs_input`；0 分 → `ok`。
- 报告与 `delivery_status.json` 都带 `risk{score, level, status, blocking, factors}`。
- 风险分与统一状态已接入两个非交付入口：
  - `dfm.check_params()`：返回 `status` + `risk`（NG 每条 10 分，如 4 条 NG → 40 分 / `medium` / `needs_input`；全合格 0 分 `ok`；只填部分参数 `partial` → `needs_input` 但 0 分，不把「未评」当通过）；`render_md` 首屏带「交付状态｜风险分」行。
  - `review.py`（T4 复盘）：`weekly_stats()` 失败记录按错因计警示（每类 +2 分，最多 10 类）、无数据 → `needs_input` 不编造；`hit_rate_compare()` 命中率倒退或未满命中 → `needs_input` + 警示分；`build_report()` / `api_summary()` 汇总为统一 `status` + `risk`，并落 `review_status.json`；两份 Markdown 末尾带状态与风险分行。

### 8.5 图纸追加 4 项确定性检查（`drawing_check.drawing_extra()`）

| 检查 ID | 判据 | 结论 |
|---|---|---|
| `X-BOM-BALLOON` | BOM 序号 ↔ 图上气泡一一对应 | BOM 有项缺气泡 / 图上有气泡 BOM 无此项 / BOM 项缺序号 → `fail` |
| `X-DUP-DIM` | 同值同上下文或同位置重复标注 | 重复 → `warn` |
| `X-FRAME-BOUNDS` | 带坐标标注位置 `xp/yp < 0.02` 或 `> 0.98`（越出纸面） | `fail` |
| `X-CHAIN` | 尺寸链各段之和 vs 总尺寸（容差 0.05） | 总≠各段之和 → `fail`；总=各段之和（封闭尺寸链）→ `warn`；某段非数值 → `fail` |

- 数据来源：`extra={"bom": [...], "balloons": [...], "chains": [...], "frame": ...}`，可单独传 `--extra extra.json`，也可放在 `truth` 里；**没给的数据标 `manual`（需人工），不臆断**。
- `check(pdf, truth=None, tol=0.05, extra=None)` 返回新增 `status` 与 `extra_checks{items, status}`；`render_md` 追加「图纸追加检查（V3.1）」表；非图纸垃圾文件判 `fail`。
- `runner` 对每张生成的工程图 PDF 跑一次体检并落 `drawing_checks/<label>.json`，结论计入风险分。

```bat
python drawing_check.py 图.pdf --truth truth.json --extra extra.json --json rep.json --md rep.md
```

### 8.6 知识库溯源与人工审核（`knowledge/provenance.py`）

- 每条 8 字段（`id, cat, standard, title, summary, keywords, file, source`）键排序后算 `content_sha256`；`kb.json` 顶层增 `provenance` 元块。
- 审核三态：`pending_human_review`（默认，全部条目）→ `reviewed`（人工 `approve`）→ `revoked`；另记 `reviewed_by / reviewed_at`。
- 任何写操作前先备份到 `knowledge/backups/kb_YYYYMMDD_HHMMSS_ffffff.json`。
- `approve` 必须给 `--by <审核人>`；条目不存在、未打标或指纹不符一律拒绝；`revoke` 同理。
- `verify` 报告：`total / unstamped / mismatch / reviewed / pending / revoked`；篡改内容 → `mismatch`，缺指纹 → `unstamped`。
- 当前状态（2026-12-26）：**83 条全部打标；reviewed 0 / pending 83 / revoked 0 / unstamped 0 / mismatch 0**。即默认没有一条算「已审核依据」，需人工审核。

```bat
python knowledge\provenance.py verify
python knowledge\provenance.py stamp
python knowledge\provenance.py approve GB-T-14689 --by 张工
python knowledge\provenance.py revoke GB-T-14689 --by 张工
python knowledge\kb_search.py --verify
```

### 8.7 尺寸链 / 公差累积（`pipeline/tolerance_chain.py`）

- 输入：`{"name": "...", "links": [{"name": "A", "nominal": 120, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1}, ...]}`；`dir` 接受 `1/-1`、`"+"/"-"`、`"增环"/"减环"`、`"inc"/"dec"`。
- 极值法（完全互换）：`ES0 = Σ增环 ES − Σ减环 EI`，`EI0 = Σ增环 EI − Σ减环 ES`，`T0 = ES0 − EI0`。
- 均方根法（RSS）：`T0 = sqrt(Σ Ti²)`，按 ±3σ、各环对称独立分布假设，未乘分布系数。
- 输出：`nominal`、`worst{es,ei,tolerance,upper,lower}`、`rss{tolerance,half,upper,lower,assumption}`、各环 `contrib_pct`、`warnings`、`notes`。
- 异常：缺字段 → `needs_input` 并列 `missing`；负公差或公称 ≤ 0 → `failed` 且 `code=INVALID_CHAIN`；空/非对象 → `needs_input`。不补默认数。
- `position_bonus(geo_tol, actual_size, mmc_size, internal_feature=False)`：MMC 位置度奖励公差。
- 内置样例实测：公称 66，极值 +0.1/−0.1 → T 0.20；RSS T 0.123288；贡献比 50% / 30% / 20%。

```bat
python pipeline\tolerance_chain.py                    REM 内置样例
python pipeline\tolerance_chain.py chain.json         REM 算自己的链
```

### 8.8 审批审计链与交付落盘（`pipeline/runner.py` + `pipeline/agent.py`）

- 智能体 `run_pipeline(confirmed=True)`：先写 `approval.json`（`mode=chat_confirmed`、`confirmed=True`、`confirmed_by=user_chat`、`confirmed_at`、`spec_sha256`、`spec_path`），再调 runner；写审批失败直接 `failed`，不建模。
- runner：若目录已有 `approval.json` → 核验 `spec_sha256 == sha256(设计单)`，不一致或记录损坏 → 写 `report.errors`（拒绝交付）；没有 `approval.json`（命令行直跑）→ 记 `mode=cli_direct, confirmed_by=human_cli`。
- 结束时 `compute_delivery()`：新鲜度 → 风险分（汇总 errors/warnings/门禁/DFM/图纸体检/追加检查/干涉/新鲜度）→ `report.status / report.risk / report.freshness`。

| 文件 | 何时生成 | 内容 |
|---|---|---|
| `approval.json` | 每次运行 | 审批记录：mode / confirmed / confirmed_by / confirmed_at / spec_sha256 / spec_path |
| `trace.json` | 每次运行 | run_id、producer、started_at、total_ms、total_steps、failed_steps、status、steps[] |
| `artifacts.json` | 每次运行 | 交付清单：每个文件相对路径、bytes、mtime、sha256；meta 含 approval/spec_sha256 |
| `delivery_status.json` | 每次运行 | status / code（新鲜度失败码或 `HAS_ERRORS`）/ errors / warnings / risk{score,level,blocking,factors} / freshness / artifacts{file,count} / trace / approval / elapsed_s / finished_at |
| `delivery_blocked.json` | 仅 `failed` 时 | 结构化失败报告：status / code / failed_stage（trace 最后一个 failed 步骤）/ errors / blocked_at / next_actions；非 failed 的运行会清掉目录里遗留的旧 `delivery_blocked.json` |
| `drawing_checks/<label>.json` | 每张工程图 PDF | 该图的 `drawing_check` 报告（含追加 4 项） |
| `report.json` / `report.md` | 每次运行 | 流水线报告（头部含交付状态、风险分与因子、新鲜度） |

`failed_stage` 取 trace 里最后一个 `failed` 步骤；`read_report` 工具与报告头都会显示交付状态与风险分。

### 8.9 V3.1 命令速查

```bat
python capabilities.py                              REM 能力矩阵全量（24 项，读 capabilities.yaml）
python capabilities.py 尺寸链                        REM 过滤查询
python capabilities.py export                       REM 重写 capabilities.yaml + capabilities.json 镜像
python capabilities.py check                        REM 能力矩阵自校验（verify/missing/unknown）
python pipeline\tolerance_chain.py                  REM 尺寸链样例
python drawing_check.py 图.pdf --extra extra.json   REM 图纸加 4 项检查
python knowledge\provenance.py verify               REM 83 条指纹与审核状态
python freshness.py verify <输出目录>                REM 回读 artifacts.json
python tests\test_reliability.py                    REM 43 场景清单
python -m pytest tests\test_v31_trust.py tests\test_reliability.py -q
```

---

## 9. 已交付工程项目记录（参数化建模模块）

以下是为具体客户项目做的参数化建模/出图脚本，属于项目资产，不是通用能力（通用自动建模仍只支持板式支架）：

| 版本 | 项目 | 成果 | 验收 | 交付位置 |
|---|---|---|---|---|
| V2.4 | 国标钣金展开：天圆地方（方变圆）、裤形 Y 字三通 | 三维与展开同源（同一三角网），1/2 展开成 2 大片连续料 | 素线实长误差 0 / 自交 0；DXF `$INSUNITS=4` | `D:/deliverables/方变圆/2026-12-24/`、`D:/deliverables/方变圆三通/2026-12-24/` |
| V2.5 | 装配式镀锌波纹钢板锥底粮仓（φ5000×H30000，8 根 □150×150×6 支腿） | 135 实体、1.8883 m³、14823.1 kg | `_verify_silo.py` PASS | `D:/deliverables/粮仓/2026-12-24/` |
| V2.6 | 粮仓螺栓可拆装版 | 顶盖爬梯、3 环护栏、方管斜撑、200 套 M16；663 实体 16014.0 kg | `_verify_silo_v26.py` PASS | `D:/deliverables/粮仓/2026-12-25/` |
| V2.7 | 锥斗/短管法兰螺栓 | 4 片法兰环 + 64 套 M16；795 实体 16551.2 kg | `_verify_silo_v27.py` PASS | `D:/deliverables/粮仓/2026-12-25_V2.7/` |
| V2.8 | 全量整改（环梁空心环箱、檐口对夹法兰、检修门真开洞、护栏门洞、真实截面） | 704 实体、1.4839 m³、11649.002 kg；5 张 A1 图 + 展开图；审图 0 越界 / 0 文字问题 | `VERIFY_V28: PASS`（73 项） | `D:/deliverables/粮仓/2026-12-25_V2.8/` |
| V2.9 | 柱间支撑按市场做法重做（每跨 2 道横撑 + 1 根斜撑、32 块 t12 竖放节点板插板式、96 套 M16×110 水平穿板） | 864 实体（536 六角 + 328 结构）、1.5058 m³、11820.576 kg | `VERIFY_V29: PASS`（73 项） | `D:/deliverables/粮仓/2026-12-25_V2.9/` |
| V3.0 | 节点板 φ18 通孔实建（96 孔）+ 柱间支撑复核计算书（7 项校核，控制项 2×M16 抗剪利用率 21%） | 864 实体、1.5055 m³、11818.269 kg；理论下料 12140.6 kg（差 +2.73%） | `VERIFY_V30: PASS`（76 项） | `D:/deliverables/粮仓/2026-12-25_V3.0/` |

复核命令（只读，约 1 分钟）：

```bat
python _verify_silo_v30.py "D:/deliverables/粮仓/2026-12-25_V3.0/装配式镀锌波纹钢板锥底粮仓_φ5000×H30000_支腿2000_方管150_8根_螺栓可拆装版V3.0_Q235B.SLDPRT"
```

说明：`gen_silo_v26_docs.py / gen_silo_v27_docs.py / gen_silo_cutlist.py / build_grain_silo.py` 引用旧版字段，仅作历史留档；当前粮仓用 V3.0 脚本（`build_silo_bolted.py` + `gen_silo_v30_docs.py` + `_verify_silo_v30.py`）。复核计算书输入为示例占位值，须结构工程师确认后用于施工。旧版全部原样保留在各自目录可逐项对照。

---

## 10. 目录结构

```
solidworks-copilot/
├─ server.py              Flask 本地服务（127.0.0.1:8765，STA Worker + threaded，HTTP/1.0 短连接）
├─ start_copilot.py / start_sidebar.bat / autostart.py
├─ sw_conn.py             SolidWorks COM 连接（makepy 类型化包装 + 早绑定缓存）
├─ com_worker.py          STA COM 专用线程 + Future 队列
├─ sw_state.py            只读状态采集（特征树、草图、选中类型、钣金/焊件参数）
├─ sw_measure.py          质量 / 尺寸测量
├─ sw_actions.py          白名单动作：影子备份、预检、执行、回读、回滚指引
├─ rule_engine.py         本地规则引擎（建议卡、报错速查）
├─ drawing_check.py       交图体检（PDF/DXF 文本层 + ezdxf 几何层 + V3.1 追加 4 项）
├─ selftest.py            一键诊断
├─ review.py              T4 复盘周表与命中率（V3.1 输出带 status + risk，落 review_status.json）
├─ drills/                T3 题库 bank.json + drill_engine.py 批改与薄弱项
├─ delivery_gates.py      G1–G8 交付门禁（V3.1 输出带 status）
├─ permissions.py         三级权限 + 禁止自授权
├─ verification.py        V-01..V-06 真机验收
├─ dfm.py                 GD&T 速查 + 防 NG 参数体检（V3.1 输出带 status + risk）
├─ capabilities.yaml      能力矩阵登记源文件（V3.1：24 项四级标签，人读/评审版）
├─ capabilities.json      能力矩阵机器镜像（与 capabilities.yaml 同内容，export 同步）
├─ capabilities.py        能力矩阵加载（优先 YAML）/ 门禁 / 校验 / 导出 / 文本输出（V3.1）
├─ trust.py               统一状态词表 + 结构化 Trace + sha256 工具（V3.1）
├─ freshness.py           交付新鲜度门禁 + artifacts.json 清单与回读（V3.1）
├─ risk.py                0–100 交付风险分（V3.1）
├─ pipeline/              V2 设计流水线
│  ├─ spec.py / modeler.py / drafting.py / cutlist.py / nesting.py / planes.py
│  ├─ runner.py           编排 + 审批核验 + 交付判定 + 落盘（V3.1）
│  ├─ ai_bridge.py        V2.0 LLM 闭环（备用）
│  ├─ materials.py + materials/gb_steel.sldmat
│  ├─ agent.py            自建智能体：17 工具 + 离线路由 + OpenAI 兼容工具循环 + CLI
│  ├─ agent_mcp.py        自建智能体 MCP 服务（stdio，SERVER_VERSION 3.1.0）
│  ├─ tolerance_chain.py  尺寸链 / 公差累积 + MMC 奖励公差（V3.1）
│  ├─ brace_check.py      粮仓柱间支撑复核计算（V3.0 项目模块）
│  ├─ grain_silo.py / gb_flat.py / gb_pants.py 等参数化几何核心
│  └─ specs/              设计单（bracket_100x80.json）
├─ knowledge/             知识库 v2.2.0（INDEX.md + 01~07 文档 + kb.json 83 条 + kb_search.py + preflight.py 28 项）
│  ├─ provenance.py       内容 SHA256 溯源 + 人工审核（V3.1）
│  └─ backups/            每次写 kb.json 前的自动备份
├─ rules/                 sop_rules.json（43 条）、permission.example.json
├─ tools/nestbolt/        随附 Nestbolt v0.5.0 套料二进制（MIT）
├─ panel/                 index.html（现代浏览器）、ie.html（IE / TaskPane）
├─ addin_taskpane/        C# TaskPane 插件源码、编译与用户级挂载脚本
├─ tests/                 17 个测试文件（含 test_v31_trust.py、test_reliability.py）
├─ logs/                  运行期日志（不入库）
└─ VERSION / CHANGELOG.md / README.md / requirements.txt
```

---

## 11. HTTP 接口（仅本机 `127.0.0.1`）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/` `/ie` | 两版面板 |
| GET | `/api/state` | 当前只读状态 |
| GET | `/api/card` | 建议卡 |
| GET | `/api/snapshot` | 状态 + 建议卡 + `doc_identity`（文档身份与会话号） |
| GET | `/api/error_quick` | 报错速查目录 |
| GET | `/api/selftest` | 一键诊断 |
| POST | `/api/apply` | 白名单动作（需 `confirm=true`） |
| POST | `/api/drawing_check` | 交图体检（PDF / DXF，可带 extra） |
| GET | `/api/drills` `/api/drill` | 题库列表 / 取题 |
| POST | `/api/drill_grade` | 批改（`record=true` 才写历史） |
| GET | `/api/weak_profile` | 薄弱项清单 |
| GET | `/api/review` | 复盘周表与命中率 |
| GET | `/api/permission` | 当前权限模式与白名单 |
| GET/POST | `/api/delivery_gates` | 8 道交付门禁评估 |
| GET | `/api/gdt` | GD&T 速查 |
| POST | `/api/dfm_check` | 防 NG 参数体检 |
| GET/POST | `/api/verification` | 真机验收（POST 可落盘证据） |

---

## 12. 测试与验收

推荐解释器：`C:\Users\zhang\.workbuddy\binaries\python\envs\default\Scripts\python.exe`（Python 3.13.14，含 pytest、reportlab、pywin32、PIL、ezdxf、numpy）。系统 `Python311` 缺 reportlab，跑 `test_drawing_check.py` 会在收集阶段报错。

```bat
cd solidworks-copilot
pip install pytest
python -m pytest -q --deselect tests/test_three_localized.py::test_sw_connection_self_heal
python tests\test_reliability.py
```

| 测试文件 | 覆盖 |
|---|---|
| `tests/test_v31_trust.py`（22 项） | 能力矩阵登记与门禁、状态词表映射、Trace、新鲜度 ok/stale/空目录/旧 mtime、清单回读篡改/缺失、风险分、BOM-气泡/重复标注/越界/尺寸链、`drawing_check` 集成 extra、溯源篡改/审核、尺寸链极值/RSS/MMC、runner 交付落盘与阻断、dispatch 状态与能力、`run_pipeline` 审批/deck_only/fail、`read_report`；**补齐 3 项**：`capabilities.yaml` 为源且与 JSON 镜像一致（含 export 往返）、`dfm.check_params` 的 status + risk 分、`review` 的 status + risk（空日志 / 合成日志 / `review_status.json` / `api_summary`） |
| `tests/test_reliability.py`（43 场景 = 12 正常 N01–N12 + 31 故障注入 F01–F31，4 个 pytest 用例） | 正常：能力矩阵、需求解析、DFM、干净 PDF 体检、追加检查、尺寸链、知识检索与预审、交付落盘；故障：未知工具 `CAPABILITY_GAP`、blocked 门禁、非对象参数、空问题、文件不存在/垃圾文件、气泡缺失/多余/无序号、重复标注、越界、尺寸链开口/闭合/非数值、公差链缺字段/负公差/公称≤0/空/非对象、旧文件/空目录/旧时间戳、清单篡改/缺件/缺失、知识篡改/未打标/审核异常、风险分阻断、`delivery_blocked.json`、未确认/deck_only/failed |
| 既有 15 个测试文件 | 面板建议卡（含属性页进行中）、规则引擎与本地化、交图体检与 DXF 几何、交付门禁/权限/验收/GD&T/DFM、T3/T4、流水线（材质/配合/尺寸/LLM stub）、智能体（需求解析/确认门禁/MCP stdio）、套料 Nestbolt、早绑定基准面、COM Worker、钣金/焊件识别 |

2026-12-26 实测结果：

- `pytest`（排除基线既有失败）：**103 passed, 1 deselected in 25.97s**。
- `tests/test_reliability.py`：**`RELIABILITY: 43/43 pass, 0 fail`**。
- 能力矩阵：`{'total': 24, 'verified': 13, 'stable': 3, 'pilot': 1, 'blocked': 7}`；`validate()` → `{"ok": true, "issues": [], "missing_tools": [], "unknown_tools": []}`；工具数 17。
- 知识库：83 条全部打标；`reviewed 0 / pending 83 / revoked 0 / unstamped 0 / mismatch 0`。
- 尺寸链样例：公称 66，极值 ±0.10（T 0.20），RSS T 0.123288。
- **基线既有失败**：`tests/test_three_localized.py::test_sw_connection_self_heal` 自 V3.0 起失败（断言 `len(made)==2` 实得 3；`_state_safe` 重连路径差异），与 V3.1 无关，未修改该测试，跑全量时显式 `--deselect`。

其他约定：测试在 `tests/_sample_pdf`、`tests/_sample_dxf` 重新生成样例；真实国标 PDF 校准仅在样例文件存在时执行；单测临时改日志目录，不写生产 `logs/`，跑完 `git status` 应干净（`kb.json` 与 `knowledge/backups/` 的变更除外）；面板 JS 语法可用 `node --check` 校验（需本机 Node.js）。

---

## 13. 已知边界汇总

**V3.1 可信交付层边界**

1. 能力等级按 `capabilities.yaml` 登记（`capabilities.json` 为同内容镜像，`export` 同步）；blocked 7 项只返回 `CAPABILITY_GAP` 与替代路径，未实现。
2. 新鲜度门禁靠「本轮是否重写 + 时间戳」判定：能识别「旧文件根本没动」和「时间戳早于本轮」，**识别不了「重写了但里面还是旧数据」**。
3. 风险分是确定性加权（`risk.py WEIGHTS`），不是统计模型；权重可按项目经验调，但调了要重跑测试。
4. 尺寸链 RSS 按 ±3σ、各环对称独立分布假设，未乘分布系数；量产前须用实测数据校准。
5. 图纸追加 4 项检查只在调用方提供 BOM/气泡/尺寸链数据时生效，没给就标 `manual`；依赖 PDF 文本层坐标，扫描件无效。
6. 知识库 83 条默认全部 `pending_human_review`，`kb_search` 会显示「待人工复核」，不等于已审核依据；须人工 `approve`。
7. V3.1 未连接真机 SolidWorks 实跑，全部为离线单测 + 故障注入；`run_pipeline` 的 `deck_only` 降级路径由单测覆盖。

**通用边界**

- 自动建模仍只支持「底板 + 立板 + 1~2 片三角筋板」一种拓扑；工程图只自动带驱动尺寸，形位公差/粗糙度/配合公差/焊接符号/倒角圆角需人工补；自动缩比时标题栏「比例」不自动改写；装配体图不带零件尺寸。
- 干涉检查只查静态几何重叠，不查运动/装配工艺。
- 交图体检是 PDF/DXF 文本层与几何层比对，不做图像识别；扫描件无效。
- 白名单外动作永远拒绝；属性页进行中不出采纳；`sketch_relation` 与 `undo` 缺观测证据时只标 `uncertain`。
- 原生 TaskPane 插件依赖本机 .NET Framework 4.8 的 csc 编译；无管理员权限时用用户级注册脚本。
- 仅监听 `127.0.0.1`；不提供安装包、授权码与多版本兼容层。
- 只做过 1 个真实零件（`real_bracket.SLDPRT`）与 1 张自建工程图的 T0 校准；GB 数值以标准原文为准。

---

## 14. 外部借鉴与来源说明

- 本项目在接收到的 SolidWorks Copilot 交付包基础上继续开发（真机校准、规则补全、交图体检、T3/T4、交付门禁、权限分级、真机验收、GD&T/DFM、文档切换重置、影子备份回读、薄弱项）。原始项目的许可条款以原仓库为准；再分发前请核对原许可。
- V2.3 搬运的 MIT 能力：Nestbolt v0.5.0（`tools/nestbolt/`，含 LICENSE/THIRD_PARTY_NOTICES）、ezdxf（DXF 几何体检与生成）、luckboy0214-tech/solidworks-mcp（早绑定缓存与基准面定位思路）、haunchen/solidworks-mcp（STA COM Worker 思路）。
- V3.1 借鉴的 4 个项目：wzyn20051216/solidworks-automation-skill（MIT）、Haruhi764/OmniSolidWorks-Skill（MIT）、vanyu0710/Varen-AI-CAD（AGPL，仅借设计思路未拷代码）、almightyshui/Mechanical-AI-Skill（MIT）。四份调研记录见 `D:/deliverables/solidworks-copilot优化参考/2026-12-26/`。

---

## 15. 版本

当前版本 `3.1.0`。逐版变更见 `CHANGELOG.md`（V3.1.0 → V3.0.0 → V2.9.0 → … → V1.0.0）。
