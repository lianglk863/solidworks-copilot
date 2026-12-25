## V2.7.0 — 2026-12-25

- 锥斗与出料短管改为法兰螺栓连接：新增 4 片法兰环 + 64 套 M16，整机 795 实体、2.1084 m³、16551.2 kg，验收 PASS。
  - 锥斗上口法兰环 φ4480/φ3850×14（z1975–1989），48×φ18 均布 φ4180，48 套 M16×50（头在下、螺母顶环梁底）。
  - 锥斗下口法兰环 + 短管上口法兰环 φ680/φ396×14 对夹（z250–264 / z233–247），8 套 M16×60 贯穿。
  - 短管下口法兰环 φ680/φ396×14（z130–144），8 套 M16×45。
- `pipeline/grain_silo.py`：DEFAULTS 增 V2.7 法兰参数 10 项，derive() 增 z_htf0/1、z_hbf0/1、z_pf0/1、z_obf0/1 与螺栓极坐标列表。
- `build_silo_bolted.py`：新增步骤 21（上口法兰 48 孔 + 96 六角）、22（锥斗下口 + 短管上口对夹 8 套）、23（短管下口 8 套）。
- 新增 `gen_silo_v27_docs.py`（BOM 22 项 / 螺栓 264 套 / DXF 新增 H、I 节点）、`_verify_silo_v27.py`（分层计数全 PASS）。
- 已知边界：仍为单零件多实体；环梁未钻螺纹孔，螺栓杆/垫圈/密封垫未建；筒板竖缝、门铰、爬梯支架螺栓仍未建。

## V2.6.0 — 2026-12-25

- 新增 `build_silo_bolted.py`：粮仓螺栓可拆装版（663 实体、2.0400 m³、16014.0 kg，验收 PASS）。
- 顶盖新增爬梯（2 斜梁 + 7 踏棍）；顶部护栏改为上/中/踢脚 3 环 + 16 根立柱。
- 斜撑由 −60×6 扁钢改 □80×80×4 空心方管（4 片 3D 加厚板围成），两端 150×150×10 连接板 + 2×M16。
- 螺栓节点：底脚板 4×M16 / 支腿顶板 4×M16 / 斜撑端 2×M16 / 檐口法兰环 48×M16 / 环箍搭接板 2×M16，共 200 套（400 个六角实体）。
- 新增 `gen_silo_v26_docs.py`（下料与螺栓清单、装配图与 7 个节点详图 DXF）、`_verify_silo_v26.py`。
- 已知边界：仍为单零件多实体而非装配体；筒板竖缝、锥斗/出料口法兰、门铰、爬梯支架螺栓未建。

# 变更记录

## V2.5.0 — 2026-12-24

新增「装配式镀锌波纹钢板锥底粮仓」参数化自动建模：照客户来图照片，先查同类真实产品/规范（GB 50322-2011《粮食钢板筒仓设计规范》、锦邦/雪莱装配式镀锌波纹钢板锥底仓、US5836480 方管支腿锥底仓）定结构，再用 SolidWorks COM 一次自动建出 φ5000 × 总高 30000、支腿高 2000、8 根 150×150×6 方管腿的整仓多实体零件，并自动出下料清单与展开图 DXF。

### 新增
- `pipeline/grain_silo.py`：纯几何核心。主参数（直径/总高/支腿高/腿数/方管截面等）→ `derive()` 派生 30+ 构件坐标；`corrugated_ring_points()` 96 波竖向波纹薄壁截面；`cone_shell_profile()` / `roof_shell_profile()` 等壁厚锥壳截面（含仓顶+顶帽合一 6 点轮廓）；`cut_list()` / `cut_list_markdown()` 生成 14 项构件下料表。
- `build_grain_silo.py`：SolidWorks 2023 建模。12 组构件：8 方管腿、8 底脚板、支腿顶环梁、6 道环向加强箍、出料口短管、顶部护栏环、下锥斗（≈45°）、伞形仓顶+顶帽、外爬梯（2 竖杆+88 踏棍）、检修门、96 波波纹筒身、16 根 X 向斜撑（3D 草图平面曲面+中面加厚）。
- `gen_silo_cutlist.py`：输出 `下料清单.md` + `下料展开图.dxf`（1:1 mm，CUT 层闭合轮廓：锥斗/仓顶/顶帽扇形环、波纹板条带、环箍/护栏环/出料口展开条）。
- `_verify_silo.py`：成品只读验收（包围盒、135 实体逐组数量核对、外凸归属、体积/质量/密度）。

### 实测结果
- 成品：`D:/deliverables/粮仓/2026-12-24/装配式镀锌波纹钢板锥底粮仓_φ5000×H30000_支腿2000_方管150_8根_Q235B.SLDPRT`（1,575,465 B）。
- 验收 PASS：包围盒 X[-2500, 2640] × Y[-2500, 2500] × Z[0, 30000] mm（外径 5000、总高 30000；+X 向 2640 为外挂爬梯/门）；135 实体 = 8 腿 + 8 板 + 1 环梁 + 6 箍 + 1 出料口 + 1 护栏 + 1 锥斗 + 1 仓顶 + 2 竖杆 + 88 踏棍 + 1 门 + 1 筒身 + 16 斜撑，逐组对齐；体积 1.8883 m³、净质量 14823.1 kg（Q235B）；仓容 527.3 m³。
- 出图：`下料清单.md`、`下料展开图.dxf`（12 个闭合多段线、$INSUNITS=4）、5 张效果图；交付说明见 `D:/deliverables/粮仓/2026-12-24/交付说明.md`。

### 关键踩坑（全部写入代码注释）
- **草图自动推理是前面一系列「莫名失败」的真凶**：多实体文档里新草图会被自动加几何关系/吸附到旧几何，回转与薄环拉伸静默返回 None。新建文档后设 `SketchManager.AddToDB=True、DisplayWhenAdded=False、InferenceMode=False` 后全流程一次通过。
- 多实体文档中「双同心圆薄环（径向厚 ≤25mm）普通拉伸」必失败 → 薄环改单圆 + `FeatureExtrusionThin2` 薄壁拉伸（画内径、壁厚向外）；≥30mm 的环（环梁 355、护栏 40）仍用双圆环拉伸。
- 同文档回转特征最多 4 个（第 5 个起 `FeatureRevolve2` 返回 None，`EditRebuild3` 无效），且一次回转只接受 1 个闭合轮廓（多轮廓必失败）→ 只留 2 个回转（锥斗、伞顶+顶帽合一），其余圆环件全走拉伸；回转须建在爬梯竖杆等附件拉伸之前。
- 锥壳内偏移法向应为 `(nz,nr)=(dr,-dz)/L·t`（对扩张锥斗、收缩仓顶都指向筒内）；写成 `(-dz,dr)` 会使轮廓自交、回转失败。
- 双圆环拉伸的径向厚阈值 25/30mm、`FeatureCut4` 在切除多实体薄环场景返回 None（未采用）、`TranslateBy` 单位为视图无量纲比例（截图平移用）等均留在 `_probe_*.py` 探针脚本作证（脚本已进 .gitignore）。

## V2.4.0 — 2026-12-24

按国标钣金图纸重做「方变圆（天圆地方）」与「方变圆三通（裤形 Y 字分叉）」，并把三维模型与下料展开统一到同一套三角网，纠正此前「凭参数自造几何、展开切碎」的方法论错误。

### 流程纠正（第一步先查真实图纸）
- 用户指出：自动化做图纸应先检索同类真实设计图纸作依据，再结合需求尺寸建模；此前凭参数直接造几何（方变圆切 4 片扇形、三通 24 块碎三角拼焊）与真实钣金放样不符，已全部作废重做。
- 查到的国标/行业依据：《新编钣金展开计算手册》图 7-28/7-29「方口裤形三通管」、图 4-10「裤形三通管展开图」；《汽车车身识图·复杂钣金件的展开》图 4-9「天圆地方」；中望 CAD 机械版「天圆地方」展开、banjinquan.com 钣金放样、SolidWorks 快速展开模板论文。
- 用户确认口径：三通为「裤衩形 Y 字分叉」，重做依据为「按国标钣金展开」。

### 方变圆（天圆地方）— `pipeline/gb_flat.py` + `build_gb_square_round.py`
- 表面 = 4 个等腰三角平面 + 4 个斜圆锥面，圆周 12 等分、三角形素线法；沿对称素线 **1/2 展开成 2 大片连续料**（不再切 4 片独立扇形）。
- 三维与展开同源：16 三角网 → 逐三角平面曲面 → 缝合 → 中面加厚 2mm，1 个连续薄壳。
- 实测：200×200×300.3mm、壁厚 2mm、Q235B 质量 3.0421kg；素线实长误差 0、自交 0。
- 成品：`D:/deliverables/方变圆/2026-12-24/方变圆_国标天圆地方_方200x200_圆160_高300_壁2_Q235B.SLDPRT` + `方变圆_国标天圆地方_1比2展开_中性层.dxf`。

### 方变圆三通（裤形 Y 字分叉）— `pipeline/gb_pants.py` + `build_gb_pants.py`
- 底 200×200 方口进，顶部两个 Ø160 圆口向左右斜张；沿 x=0 对称面分左右两半、共享分叉脊（相贯结合线），每半 **1 大块连续展开料**，共 2 大块镜像（不再是 24 块碎三角）。
- 自动搜索圆口相位对齐，保证展开无自交且素线总长最短；三维与展开同源，2 个连续半壳。
- 实测：365×201×299.6mm、壁厚 2mm、Q235B 质量 3.9912kg；素线实长误差 3e-13、自交 0。
- 成品：`D:/deliverables/方变圆三通/2026-12-24/方变圆三通_国标裤形Y字_方200x200_双圆160_高300_壁2_Q235B.SLDPRT` + `方变圆三通_国标裤形_1比2展开_中性层.dxf`。

### 验证与踩坑
- 两份 DXF 体检全过：`$INSUNITS=4`（mm）、2 条闭合 CUT 轮廓、0 零长、0 重复线；SolidWorks 真机打开截图复核形态，无破面自交。
- 关键坑：`FeatureBossThicken(厚, 2, ...)` 选项 2 为中面双向加厚，每侧取传入值 → 中面总厚 = 2×传入值，故 2mm 板须传 `T/2000`（传 `T/1000` 会做成 4mm）；用「三角网面积×板厚」反推体积核实壁厚。`gb_pants` 三角带须按标准 zigzag（每步仅引入 1 新顶点）且两环点名不取模，否则展开自交或无解。
- 旧版全部改名为 `【作废勿用】` 前缀留档、未删除；交付说明各一份；SolidWorks 文档已关闭清 `~$` 锁。

## V2.3.0 — 2026-12-24

按顺序把 4 项 MIT 开源能力搬进系统，均为真机/测试目录空跑验证：

- **1. Nestbolt 补下料套料**：随附官方 `tools/nestbolt/bin/nestbolt.exe` v0.5.0（Windows x64，MIT，SHA256 `93cb0aed…50c`，连同 LICENSE/THIRD_PARTY_NOTICES）。新增 `pipeline/nesting.py`：按板厚分组、组合 DXF（`$INSUNITS=4`、`--layers OUTLINE,HOLES` 识别孔）、调 `nestbolt nest` 排样、回读 `report.json`/`layout.json`/`library.json` 建立 part_id→件号映射、输出每组 1:1 套料 DXF + 张数/利用率/重叠校验/逐件放置表（`nesting.json`/`nesting.md`）。`cutlist.build()` 默认接入并同步 `nesting_note`，`runner.py` 记录套料日志；缺二进制如实降级。
- **2. ezdxf 补 DXF 检查**：`drawing_check.dxf_geometry_check()` 增加单位 `$INSUNITS`、轮廓封闭性、重复/零长线段、圆/弧、折弯线层、几何包围盒 1:1 比例核对，写入报告 `dxf_geometry` 段与 Markdown；修正 `cutlist._write_dxf` 未设 `$INSUNITS`（ezdxf 默认 6 英寸）导致 CAM 误判的真实缺陷，显式设 4(mm)。
- **3. 早绑定/基准面定位（luckboy0214-tech/solidworks-mcp 借鉴）**：`sw_conn.py` 记忆命中的类型库主版本、新增 `_IFACE_CACHE` 接口构造器缓存 + `warmup()`/`binding_info()`/`is_early_bound()`；新增 `pipeline/planes.py`：中文/英文候选名直选 + RefPlane 索引 #1 front/#2 top/#3 right 兜底，覆盖零件基准面、装配配合面名与原点；`modeler.py` 改经 planes 选面，不再硬编码中文面名。
- **4. STA COM Worker 线程（haunchen/solidworks-mcp 借鉴）**：新增 `com_worker.STAComWorker`（单例 `sw-com-worker` STA 线程 + `CoInitialize`/`CoUninitialize` + Future 队列 + 探活重连 + `submit`/`submit_async`/`call_with_sw`/`call_with_sw_async`）；`server.py` 默认启用并改 `threaded=True`，COM 收敛到 worker，缓存加 `_CACHE_LOCK` 防并发重复采集，`SW_NO_WORKER=1` 可退回直连。
- 单测：新增 `test_nesting.py` 5 组（含真调用 Nestbolt）、`test_dxf_geometry.py` 4 组、`test_planes_binding.py` 5 组、`test_com_worker.py` 4 组；既有 11 组单测全部回归通过。
- 真机：Nestbolt 按 6mm/8mm 分组 4/4 件全放、valid=true、overlap=0；`binding_info` typelib=31/早绑定/17 接口缓存，`resolve_planes` 正确；面板 `COM STA Worker: 启用（sw-com-worker）`，快照 /api/snapshot 3 ms 级、/api/selftest 10 项全过。
- 备份：`D://deliverables//接收项目//2026-12-23//backup//20261224_开源四项接入前//`；探针见 `backup/probe_nest_20261224/`、`backup/probe_planes_20261224/`。

## V2.2.0 — 2026-12-24

钣金 / 焊件两个选项卡接入系统（识别 + 建议卡 + 面板 + 智能体 + DFM），真机验证通过：

- `sw_state.py`：`_scan_features` 增加模块信号（`SM_*/WELD_*` 特征类型集合、3D 草图、`CutListFolder`、`WeldmentFeature` 焊件文件夹），从 `ISheetMetalFeatureData` 只读板厚 / 折弯半径 / K 因子；新增纯函数 `summarize_module()` 输出 `state.module` + `state.module_info`；`_sel_kind` 补 边线/面/顶点/实体/特征/曲线 等类型。
- `rule_engine.py`：新增钣金卡 SM-01 基体法兰 / SM-02 半径<板厚 / SM-03 边线法兰 / SM-04 平板型式 / SM-05 孔边到折弯线 ≥ 2.5T+R；焊件卡 W-01 3D 草图/结构构件 / W-03 剪裁延伸 / W-04 角撑板·端盖·焊缝 / W-05 切割清单；钣金/焊件属性页进行中给模块核对卡且 `actions=[]`；普通零件草图卡补钣金/焊件去向提示。
- `sw_actions.py`：`summarize_state` 带 `module`。
- `rules/sop_rules.json`：新增 SM-01~05、W-01~05（共 43 条）与 `process_rules`（R≥T、孔 2.5T+R、槽 4T+R、焊脚 0.7T，经验值）。
- `dfm.py`：`check_params` 仅在传入钣金/焊件参数时追加 `process_rules` 评估（旧参数集结果不变）。
- `pipeline/agent.py`：`manual_guide` 新增钣金、焊件 2 个主题（共 17 个）与 SM-/W- 规则提示；`sw_status` 输出模块信息；离线路由补关键词。
- `panel/index.html`、`panel/ie.html`：新增「模块」行（钣金件：板厚/R/K/法兰/平板型式；焊件：构件/剪裁/角撑板/端盖/焊缝/切割清单）与 边线/面/顶点/实体 等选中类型标签。
- 真机实测：临时新建钣金件（基体法兰）→ `module=sheet_metal`，读到板厚 2 / R2 / K0.5，特征 `SheetMetal`、`SMBaseFlange`、`FlatPattern`；临时新建焊件（焊件 + 结构构件）→ `module=weldment`，`members=1`，特征 `WeldmentFeature`、`WeldMemberFeat`；临时文档均关闭不保存，原「零件6」未动。
- 单测：新增 `tests/test_sheetmetal_weldment_20261224.py`（7 组）；既有 11 组单测全部回归通过。
- 发布：`release/solidworks-copilot-v2.2.0.zip`；服务重启后 PID 31364。

## V2.1.2 — 2026-12-24

修复：手动作图（草图圆角）时面板**给错建议并出错误的「采纳」按钮**——草图1 画了 100×50 矩形，在「绘制圆角」属性页里选了 4 个角点（圆角<1>~<4>，R10 预览，未确认），面板显示「选中 4 个对象」并出 S-03「先补几何关系」，给出 加「水平」/「竖直」/「等长」/「对称」4 个采纳按钮。

### 根因

1. `sw_state._selection()` 只数选中数量、不看类型，也没区分「窗口选区」和「属性页命令的临时选区」：圆角属性页里的 4 个圆角项被当成 4 个草图实体。
2. `rule_engine` 欠定义分支 `nsel >= 2` 就无条件给 水平/竖直/等长/对称：对草图点、对圆弧（圆角）都无效；该矩形 4 条边本来就已水平/竖直，真正欠定义的是相对原点的定位。
3. `sw_actions._precheck()` 只检查「在草图中 + 有选中」，没拦属性页进行中、也没拦关系与选中类型不匹配。
4. 属性页确认后（4 直线 + 4 圆弧仍欠定义）面板仍会说「角点与原点重合」——圆角后角点已被圆弧替代，且应先补 R 半径。

### 修复

- `sw_state.py`：新增 `_active_command()`（`IModelDocExtension.GetActivePropertyManagerPage` + `ISldWorks.GetRunningCommandInfo`，空闲返回 None）；`_selection()` 增加 `kinds`（直线/圆弧/草图线段/草图点/原点）；新增 `_sketch_geometry()` 汇总当前草图（直线数/圆弧数/是否轴对齐/包围盒 mm）；`collect_state()` 输出 `active_command` 与 `active_sketch.geometry`，原有字段不变（真机单次采集 2.28 s）。
- `rule_engine.py`：新增 S-07「属性页/圆角：先确认命令并标半径，再补定位」。① `active_command` 进行中优先出卡且 `actions=[]`：圆角/倒角→提示核对半径、勾「标注每个圆角的尺寸」、✓ 确认；其它命令→通用「先确认或取消」卡；② 欠定义分支按几何与选区类型说话：轴对齐矩形→只缺定位（重合/定位尺寸），带圆弧→先标 R 再定位，选中点不给水平/竖直（角点+原点只给「重合」），直线+圆弧不给水平/竖直；③ 无 `kinds` 的旧数据保持原行为。
- `sw_actions.py`：`summarize_state()` 带 `active_command` / `selection_kinds`；`_precheck()` 拦截「属性页/命令进行中」以及「水平/竖直非直线、等长/垂直/平行/相切不足 2 段、对称缺中心线」；`_execute()` 加属性页进行中二次防线。
- `panel/index.html`、`panel/ie.html`：「选中」行显示类型构成（如 `草图点×4`），有命令时新增「命令」行（`圆角 · 属性页进行中`）。
- `rules/sop_rules.json`：新增 S-07；`tests/test_panel_advice_20261224.py` 7 组单测（属性页卡/几何欠定义/选区类型/预检/假对象几何、选区、命令探测）。

### 附带修复：面板轮询防雪崩 + 缓存自适应（真机实测暴露）

- 现象：改完上面后连测 `/api/snapshot` 延迟达到 28 s，静态页也要排队 29 s。原因：几何摘要让单次采集从 ~1.0 s 涨到 ~1.7 s，面板 `setInterval(refresh, 2000)` 固定 2 s 且无防重入——上一请求没回来下一请求照发，单线程 Flask（COM 需 STA）里排成雪崩；缓存 TTL 固定 2 s 又让每个 tick 都触发新采集。
- `panel/index.html`：`refresh()` 加 `_refreshing` 防重入闸（上一轮未返回就跳过本轮，try/finally 解锁）；`panel/ie.html`：同样加 `_refreshing` + 20 s 兜底解锁。
- `server.py`：缓存时间戳 `t` 改记「采集完成时刻」，`_state_ttl()` 按实测耗时自适应 `dur*1.4+0.1`（夹在 2~5 s）；采集完成后的下一次轮询直接命中缓存（4 ms 级），只在过期时真采一次。
- `sw_state.py`：`geometry` 只在草图 `status=="under"` 时采集（完全定义的草图省约 0.3 s）。
- 实测（重启 PID 41140 后）：连续 12 次快照耗时 `0.003 s ×9 / 1.30 s / 2.74 s（与面板轮询撞车排队）`，静态页 0.14 s；`/` 与 `/ie` 均已带 `_refreshing`。原 `server.py` 基线见 git `b4cf54b` 与 `backup/server.py.bak_20261224_1210`。

### 实测

- 真机（SolidWorks 2023 SP1.0，零件6 · 草图1 · 4 条直线 100×50 欠定义 raw=2，无选中、无命令进行中）：`/api/snapshot` 返回 `selection {count:0, kinds:[]}`、`active_command: null`、`geometry {segments:4, lines:4, arcs:0, axis_aligned:true, bbox_mm:[-19.81,-3.15,80.19,46.85]}`；建议卡 S-01 改为「轮廓方向已定（4 条直线已水平/竖直），欠定义多半是缺相对原点的定位」+ 重合/定位尺寸。
- 属性页进行中分支已用假对象单测覆盖（圆角/倒角/通用命令，`actions=[]`）；待用户复现「绘制圆角」属性页 4 项时做一次真机确认。
- 回归：`test_panel_advice_20261224` 7 项、`test_rule_engine_t2` 5 项、`test_three_localized` 4 项、`test_selftest`、`test_five_ports`、`test_t3_t4` 全过。面板服务已由自启守护（PID 20584）重启载入新代码。


## V2.1.1 — 2026-12-24

修复：手动作图时右侧 SolidWorks Copilot 面板「不随动」——状态一直停在「未在编辑模型 / 还没有打开任何文档」，建议卡停在 S-00「还没有打开任何文档」。

### 根因

- 服务端 `get_sw()` 永久缓存 SolidWorks COM 连接；SolidWorks 被重启后（本轮为修 `InsertModelAnnotations3` 退化重启过一次）旧代理失效，`ActiveDoc` 取不到文档，异常被采集器 `_safe` 吞掉 → 面板每次轮询都得到「无文档」。
- 叠加两个慢点：单次状态采集 3.3 s（特征树遍历两趟各约 1.4 s），状态缓存 5 s，即使连接正常随动也要 5–8 s。

### 修复

- `server.py`：新增 `_sw_alive()` / `_drop_sw()`；`get_sw()` 复用缓存连接前先探活（`RevisionNumber` + `GetDocuments`），失效自动丢弃重连；新增 `_collect_with_retry()`，采到空文档且连接已死时立刻重连重采一次；采集抛错同样丢弃连接。状态缓存 5 s → 2 s。
- `sw_state.py`：`_scan_features()` 一趟特征树遍历同时取特征列表与活动草图名（原两趟），单次采集 3.3 s → 1.9 s；返回字段与顺序不变。
- `tests/test_three_localized.py` 新增「本地化4 COM 连接自愈」：死连接丢弃重连、活连接复用、采集中途断线重采、「真的没开文档」不误判。

### 实测（SolidWorks 2023 SP1.0，草图1 欠定义 + 选中 4 个对象）

- 重启服务后 `/api/snapshot` 返回：doc `零件6`（part）、active_sketch `草图1` 欠定义 raw=2、selection 4、features 5 项；建议卡 S-03「定位用几何关系，不急着堆尺寸」（当前状态/老手判断/下一步/一个坑/验收 5 栏齐全）。
- 单测 9 组全过。


## V2.1.0 — 2026-12-24

定位明确为 **AI 设计辅助人工作图**：新增自建智能体（会答、会带、确认后替你干），去掉对本机 Ollama qwen3:8b 的依赖（模型已按用户要求删除）。

### 新增

- **`pipeline/agent.py` 自建智能体**：12 个工具（sw_status / manual_guide / manual_plan / parse_requirement / run_pipeline / check_drawing / dfm_check / gdt_lookup / read_report / list_outputs / install_material_lib / agent_help）；15 个 SW 2023 中文界面手动操作主题 + 报错速查 + GB 孔规格 + GD&T 速查；口语需求确定性解析（缺项只问不编）；按设计单生成带数值的手动步骤；`run_pipeline(confirmed=True)` 硬门禁，未确认只回确认清单。三种入口：离线路由（无任何 LLM/key 可用）、OpenAI 兼容 function calling 工具循环、交互 CLI（`-i` / `--ask`）。
- **`pipeline/agent_mcp.py` MCP 服务（stdio，无第三方依赖）**：供 WorkBuddy 等 MCP 客户端当大脑调用同一套工具；已登记到 `~/.workbuddy/mcp.json`（键 `solidworks-copilot-agent`，备份 `backup/workbuddy_mcp.json.bak_20261224`）。
- **`tests/test_agent.py` 12 项离线单测**：需求解析三例（完整/第二样例/缺项不编数）、手动指导、手动方案数值、确认门禁、离线路由计划-确认-取消-不误触、LLM function calling stub 循环与端点不可达降级、MCP stdio 往返（initialize/tools list/tools call/未知方法）。

### 实测（SolidWorks 2023 SP1.0，离线规则模式）

- 120×80×10、4×φ11 边距 15、立板 120×70×10、1 片 40×50×8、Q345B 热镀锌：状态查询 → 手动指导 → 需求解析一次正确 → 手动方案（孔心 (±45,±25)、孔距 90×50、质量估算 0.754/0.659/0.063 kg）→ 确认后 54.2 s、0 错误：材质 Q345B 0.7238/0.6594/0.0628 kg、配合 6/6、干涉 0、自动尺寸 [1,8,0]/[2,1,0]/[0,1,2]、下料 1.4460 kg。日志 `logs/agent_demo_20261224.log`，输出 `pipeline_out/bracket_120x80_20261224_111253`。
- 环境处置：Ollama `qwen3:8b` 已删（释放 5.2 GB，`ollama list` 为空）；SolidWorks 长会话退化导致 `InsertModelAnnotations3` 静默失效，重启 SLDWORKS.exe 后恢复（已写入 README 边界）。

### 说明

- `pipeline/ai_bridge.py`（V2.0 两段式草稿+汇报）保留但退为备用；新流程请用 `agent.py` / `agent_mcp.py`。
- 本机云端 key 现状：DeepSeek/QClaw 401、DashScope 账号欠费停用 → LLM 工具调用仅通过 stub 单测验证代码路径；日常直接问 WorkBuddy（MCP）或离线 CLI。

## V2.0.0 — 2026-12-24

V2 设计流水线补全版：工程图自动带出尺寸、材质写入让标题栏质量现算、装配加配合并用真实干涉检查替代解析预判、接真实 LLM 端点跑通「口语需求 → 设计单 → 人确认 → 流水线 → 报告回传 AI」闭环。V1 面板功能不变。

### V2 补全（本轮）

- **工程图自动尺寸**：建模草图里加驱动尺寸（底板 L/W、4×φd 孔径、孔心距 X/Y 两向；立板 W/H；筋板 B/H），`IDisplayDimension.MarkedForDrawing=True` 标为出图，工程图画图时 `InsertModelAnnotations3(0, 65535, True, True, False, False)` 一次带进所有视图。尺寸按设计单参数自动变化（100×80 出 100/80/φ9/76/56；120×80 出 120/80/φ11/90/50）。
- **材质写入 + 标题栏质量**：新增 `pipeline/materials.py` 与随附 `pipeline/materials/gb_steel.sldmat`（Q235B/Q235/Q345B/45/304，含密度）；建模后用 `IPartDoc.SetMaterialPropertyName2` 写入并回读牌号/密度/质量，写入失败直接记为错误。标题栏材质与质量由 SolidWorks 按真实密度现算（Q235B 底板 0.486 / 立板 0.377 / 筋板 0.028 kg；Q345B 底板 0.724 / 立板 0.659 / 筋板 0.063 kg），与下料清单一致。材料库缺失时自动从随附文件补装到 SW 自定义材料目录（覆盖前先备份）。
- **装配配合 + 真实干涉检查**：装配体除坐标定位外增加 9 条基准面配合（立板 3 条：上视距离 T、右视重合、前视距离 W；每片筋板 3 条：前视距离 UT、上视距离 T、右视距离起点 gx），底板固定；每条配合后校验实例原点，不符自动 `EditUndo2` 撤销并翻转换边重试。干涉检查改用 `IInterferenceDetectionMgr`（真实几何，重合接触面不计），取代原解析预判 `_clash`；报告列出配合表与干涉结果。
- **LLM 闭环（真实端点实测）**：`pipeline/ai_bridge.py` 新增 `run_loop()` / `spec_summary()` / `_digest()` / `summarize()` / `release_llm()` 与 CLI `--text/--out/--dir/--yes`；流程为草拟设计单 → 打印摘要 → 人工确认（未确认不建模，硬门禁）→ 落盘设计单 → 本地 Ollama 先卸载模型腾内存 → 跑流水线 → 摘要把数字回传 LLM → 输出中文汇报。已用本机 Ollama `qwen3:8b`（`http://127.0.0.1:11434/v1`）实测闭环 111.9 s 跑通；云端 DeepSeek 端点代码路径已通但本机环境里的两个 key 均 401 无效（改用有效 key 即可，无需改代码）。
- **报告改版**：`report.md` 增加材质/密度/质量列、装配实例原点对照、配合明细表、干涉结论、每张图的自动尺寸分布与数量；「已知边界」如实重写。
- **装配体工程图**：不再带出零件工序尺寸（各件尺寸全带入会互相压叠），只保留三视图 + 技术要求 + 标题栏（质量为各件求和）。
- **稳健性**：`AddComponent5` 偶发返回 None → 路径规范化 + 失败重试并激活装配体文档；`NewDocument` 失败重试；`SketchManager` 在加完直径尺寸后旧包装失效 → 重新获取后再标孔距尺寸。
- **测试**：`tests/test_pipeline.py` 扩到 11 项（材质映射、期望原点与配合方案、原点容差、尺寸 token、LLM 闭环 stub、确认门禁/非法设计单/流水线异常三分支），8 组单测全过。

### 实测记录（真机 SOLIDWORKS Premium 2023 SP1.0）

- 样例 `bracket_100x80`：全流程 55.9 s，0 错误；配合 9/9 生效、原点 4/4 一致、干涉 0 处、体积 1.171642e-04 m³ 与三件之和一致；四张工程图自动尺寸 [1,8,0]/[2,1,0]/[0,1,2]（底板 100/80/φ9×4/76/56/8、立板 100/60/8、筋板 30/40/6）；标题栏 Q235B、0.486/0.377/0.028 kg；下料合计 0.9198 kg。
- LLM 闭环（Ollama `qwen3:8b`，120×80×10、4×φ11 边距 15、立板 120×70×10、筋板 40×50×8×1、Q345B）：口语需求解析为合法设计单 → 确认 → 流水线 58.9 s 全过（配合 6/6、干涉 0、标题栏质量 0.724/0.659/0.063 与下料 1.446 kg 一致）→ LLM 汇报回传成功。
- 渲染 PDF 目检：底板/立板/筋板/装配体三视图均在 A3 图框可用区内，技术要求在左下不压图框，未见尺寸错值。

### 已知边界（V2）

- 尺寸位置由 SolidWorks 自动摆放，个别贴近图线；倒角/圆角、形位公差、粗糙度、公差配合、焊接符号未自动标注。
- 标注尺寸后，原 100×80 底板由 1:1 变为需要 0.5 缩比（视图含尺寸后更宽），标题栏「比例」字段在缩比时不会自动改写（装配体图 1:2 时同样）；缩比档位只有 1/2 步进。
- 装配只支持「底板 + 立板 + 1~2 片三角筋板」这一种拓扑；干涉检查只查静态几何重叠。
- 下料只出每件 DXF 与清单，未做套料排样。
- LLM 草拟依赖外部端点（本机 Ollama 或兼容网关），且设计单必须经人工确认；LLM 汇报只引用流水线摘要数字，不参与建模决策。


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
