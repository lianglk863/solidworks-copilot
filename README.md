# SolidWorks Copilot V3.1.0

给 SolidWorks 2023 配的本地「带教 + 交图把关」工具（V1 面板）+「设计单到工程图/下料」的参数化生成流水线（V2 `pipeline/`）+「会答、会带、确认后替你干」的自建智能体（V2.1 `pipeline/agent.py`、`agent_mcp.py`）+ 钣金/焊件模块识别与带教（V2.2）+ 四项 MIT 开源能力搬运（V2.3：Nestbolt 套料、ezdxf 几何体检、早绑定与中英文基准面、STA COM Worker）+ 国标钣金展开参数化建模（V2.4：天圆地方、裤形 Y 字三通）+ 装配式波纹钢板锥底粮仓参数化建模与下料（V2.5）。定位：**AI 设计辅助人工作图**。

V1 面板只在本机 `127.0.0.1:8765` 运行，不联网、不上传模型；V2 流水线可选接本机/云端 OpenAI 兼容 LLM 端点（不配也能用手填设计单）。

版本：`3.1.0`（见 `VERSION`、`CHANGELOG.md`）

**V3.1 可信交付层（2026-12-26）**：把 GitHub 四个同类项目的做法融进系统——① 能力矩阵 `capabilities.json` + `capabilities.py`（17 工具 + 7 项 blocked：verified 13 / stable 3 / pilot 1 / blocked 7；未登记/blocked → `CAPABILITY_GAP`，不谎报）；② 统一状态词表 + 结构化 Trace `trust.py`（ok / needs_input / deck_only / failed）；③ 交付新鲜度门禁 `freshness.py`（旧文件拒绝交付 `STALE_ARTIFACT` + `artifacts.json` 落盘清单 + SHA256 回读）；④ 0–100 风险分 `risk.py`；⑤ 图纸追加 4 项确定性检查（BOM—气泡一致 / 重复标注 / 纸面边界 / 尺寸链）；⑥ 知识库溯源 `knowledge/provenance.py`（83 条内容指纹 + 人工审核三态，默认全部待人工复核）；⑦ 尺寸链/公差累积 `pipeline/tolerance_chain.py`（极值法 + 均方根法 + MMC 奖励公差）+ `tolerance_chain_check` 工具；⑧ `runner` 落 `approval.json` / `trace.json` / `artifacts.json` / `delivery_status.json` / `delivery_blocked.json`；⑨ 智能体新增 3 工具（共 17 个），`run_pipeline` 确认时写审批记录、SW 不可用降级 `deck_only` 只给手动步骤；⑩ `tests/test_v31_trust.py` 19 项 + `tests/test_reliability.py` **43 场景（12 正常 + 31 故障注入）** 全过。

**粮仓 V3.0.0 节点板通孔实建 + 支撑复核（2026-12-25）**：在 V2.9 基础上两项增量。① **节点板 φ18 通孔实建**：`grain_silo.hole_poly()/hole_loop()` 生成 36 边形孔环（对边 18.0 = φ18），`brace_layout()` 每块节点板增 `holes`（= 穿螺栓锚点，96 孔 = 纯横撑 16×2 + 共用 16×4）；`build_silo_bolted._poly3d(..., holes_mm=)` 在同一 3D 草图内画外轮廓 + 孔环 → 平面曲面（带内环）→ 一次加厚成真实通孔（验证：2 孔板 78 面、4 孔板 151 面、体积差 0.0 mm³）；96 孔扣材料 2.307 kg，实体总数仍 864，11818.269 kg / 1.5055 m³。② **柱间支撑复核** `pipeline/brace_check.py`：风（βz·μs·μz·w0·D·H）+ 地震（γ0·α1·0.85·mg）取大 → 8 跨均摊 → 斜撑轴力 → 7 项校核（长细比 λ=65.9≤150、稳定 φAf=202.5 kN、抗拉、2×M16 抗剪 56.3 kN（控制，利用率 21%）、承压、节点板净截面、围焊 hf6），体系弹性储备 ≈4.8 倍；输入为示例占位值（`柱间支撑复核输入参数_V3.0.json` 可改键复算，须结构工程师确认后用于施工）。`gen_silo_v30_docs.py` 重量表扣孔（理论 12,142.9→12,140.6 kg）、清单新增第六节孔位表、DXF 图号 LC-V3.0-xx + 技术要求第 14 条；`_verify_silo_v30.py` **76 项全 PASS（VERIFY_V30）**；`_finalize_v30_images.py` 出 12 张效果图+手机版。成品与 `交付说明_V3.0.md` 在 `D:/deliverables/粮仓/2026-12-25_V3.0/`。

V3.0 复查命令（只读，约 1 分钟）：

    cd D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot
    python _verify_silo_v30.py "D:/deliverables/粮仓/2026-12-25_V3.0/装配式镀锌波纹钢板锥底粮仓_φ5000×H30000_支腿2000_方管150_8根_螺栓可拆装版V3.0_Q235B.SLDPRT"

验收输出 `VERIFY_V30: PASS`（76 项：总体 5 / 既有六角 344 分层落位 / 既有结构 200 逐类 / 柱间支撑 D1–D13（含 D12 面数 16×78+16×151、D13 96 孔=锚点）/ 竖向 10 处零缝）。V2.9 旧版在 `D:/deliverables/粮仓/2026-12-25_V2.9/` 原样保留。

**国标钣金展开（V2.4）**：先检索同类真实设计图纸作依据，再按《新编钣金展开计算手册》展开。`pipeline/gb_flat.py` + `build_gb_square_round.py` 做「天圆地方」方变圆（4 等腰三角平面 + 4 斜圆锥面、圆周 12 等分、三角形素线法、沿对称素线 1/2 展开成 2 大片连续料）；`pipeline/gb_pants.py` + `build_gb_pants.py` 做「裤形 Y 字三通」（底方口、双斜张圆口、沿对称面共享分叉脊，每半 1 大块连续展开料）。三维与展开同源（同一套三角网 → 平面曲面 → 缝合 → 中面加厚），加厚参数按 `T/2000` 传入以得到实际板厚 T。


**装配式波纹钢板锥底粮仓（V2.5）**：照来图照片先查 GB 50322-2011《粮食钢板筒仓设计规范》与锦邦/雪莱装配式镀锌波纹钢板锥底仓、US5836480 方管支腿锥底仓定结构，再参数化建模。`pipeline/grain_silo.py` 派生全部构件坐标、96 波波纹薄壁截面、等壁厚锥壳截面与 14 项下料表；`build_grain_silo.py` 在 SolidWorks 2023 里一次建出 φ5000×H30000、支腿 2000、8 根 150×150×6 方管腿的 12 组构件（方管腿/底脚板/环梁/6 环箍/出料口/护栏/锥斗/伞顶+顶帽/外爬梯 2 竖杆+88 踏棍/检修门/96 波波纹筒身/16 根 X 斜撑），共 135 个实体；`gen_silo_cutlist.py` 出 `下料清单.md` + `下料展开图.dxf`；`_verify_silo.py` 只读逐组验收。实测包围盒 5140×5000×30000 mm、1.8883 m³、Q235B 净质量 14823.1 kg，验收 PASS。建模要点：新建文档即设 `SketchManager.AddToDB=True、DisplayWhenAdded=False、InferenceMode=False` 关闭草图自动推理（否则多实体文档里回转/薄环拉伸静默失败）；薄环走 `FeatureExtrusionThin2` 单圆薄壁拉伸；同文档回转 ≤4 个且每次仅 1 条闭合轮廓，故只保留锥斗与伞顶+顶帽两个回转。成品与交付说明在 `D:/deliverables/粮仓/2026-12-24/`。


**粮仓螺栓可拆装版（V2.6）**：`build_silo_bolted.py` 在 V2.5 基础上加顶盖爬梯、3 环 + 16 立柱护栏、□80×80×4 方管斜撑 + 连接板、200 套 M16 螺栓节点（663 实体 / 16014.0 kg）；`gen_silo_v26_docs.py` 出下料螺栓清单与装配节点图 DXF；`_verify_silo_v26.py` 验收 PASS。成品在 `D:/deliverables/粮仓/2026-12-25/`。

**锥斗/短管法兰螺栓（V2.7）**：`build_silo_bolted.py` 步骤 21–23 新增 4 片法兰环 + 64 套 M16（锥斗上口 φ4480×14 / 48×M16×50 接环梁底；锥斗下口 + 短管上口 φ680×14 对夹 8×M16×60；短管下口 φ680×14 / 8×M16×45），795 实体 / 16551.2 kg；`gen_silo_v27_docs.py` 出 H、I 两节点与 264 套螺栓统计；`_verify_silo_v27.py` PASS。成品 `D:/deliverables/粮仓/2026-12-25_V2.7/`。

**粮仓 V2.8.0 全量整改（P0 结构 → P1 装配 → P2 图纸 → P3 重量）**：按审计结论重改形体而非改标注。P0：环梁改空心环箱（下翼缘 φ5000/φ4520×14 + 腹板 φ4744/φ4720×178 + 上翼缘 φ5000/φ4080×14，上翼缘整圈托住筒身底 z1990）；檐口改上下两片对夹法兰 φ5000/φ4760×14 + 48×M16×55（移出筒壁，伞顶檐口坐实）；顶部护栏改 −40×4 扁钢 3 道 + +X 17° 门洞、顶盖爬梯 2 斜梁 + 8 踏棍穿洞；检修门移 −X 并在筒身中段真实切 4 波洞口（门框 760×1070、门板 670×970、2 组铰链、锁盒）。P1：8 条穿模/悬空/缝全修（支腿/底脚/顶板径向旋转、斜撑 16 根 □80×80×4 各 4 片壁板、32 块连接板与杆零缝贴合 + 64×M16 全落板内、环箍 6 道 + 12 块搭接板、上口法兰 48×M16、出料口 3 片法兰 + 短管）。P3：全部按真实截面，净重 16551.2→11649.002 kg（1.4839 m³，理论表 11989.6 kg 差 +2.92%）。整机 **704 实体 = 408 六角件 + 296 结构件**。P2：`gen_silo_v28_docs.py` 出 5 张 A1 装配图与节点详图 DXF + 下料展开图 DXF + `下料与螺栓清单_V2.8.md`；`_render_dxf_v28.py` 逐张渲染审图终态 0 越界 / 0 压字；`_finalize_v28_images.py` 生成 10 张效果图 PNG + 手机版 JPG。

V2.8 复查命令（只读，约 1 分钟）：

    cd D://deliverables//接收项目//2026-12-23//project//solidworks-copilot
    python _verify_silo_v28.py "D://deliverables//粮仓//2026-12-25_V2.8//装配式镀锌波纹钢板锥底粮仓_φ5000×H30000_支腿2000_方管150_8根_螺栓可拆装版V2.8_Q235B.SLDPRT"

验收输出 `VERIFY_V28: PASS`（73 项：总体 4 / 六角件 25 个标高组逐点落位 / 结构件 33 类计数 / 斜撑 32 块板包围盒逐块对齐 / 10 处竖向接触面零缝）。成品与 `交付说明_V2.8.md` 在 `D:/deliverables/粮仓/2026-12-25_V2.8/`；V2.7 旧版在 `2026-12-25_V2.7/` 原样保留。注意：`gen_silo_v26_docs.py / gen_silo_v27_docs.py / gen_silo_cutlist.py / build_grain_silo.py` 引用旧版字段，仅作历史留档，请用 V2.8 脚本。

**粮仓 V2.9.0 柱间支撑整改（市场对标重做，2026-12-25）**：用户指正 V2.8 斜撑「每跨 2 根 □80 并排对齐」「水平连接板焊腿切向面 + 螺栓拧入方管底壁」不对。按国粮 36 英尺钢板仓（横撑槽钢/斜撑角钢，连接板折边与柱连接、横撑斜撑与连接板栓接）、新世 2SZ-1414（柱腿横拉/斜拉角钢）、专利 CN210713251U（方管端部插板 + 高强螺栓）、GB 5083/GB 50191（柱间支撑不宜少于两道）重做：`grain_silo.brace_layout()` 改为每跨**上/下 2 道横撑 □80×80×4（z285 / z1675，长 1653）+ 1 根斜撑（z370→1590，坡度 35.94°，长 2049）绕环同向**；**32 块 t12 竖放节点板**（贴腿面 s=0 向跨内伸 160、半高 80；纯横撑 160×160 矩形 16 块、横撑+斜撑共用五边形 16 块）；方管端面垂直杆轴平切、距腿面 15 插在节点板上；每端 2×**M16×110 水平穿节点板 + 方管两侧壁**（96 套、六角 192 个外露）；与支腿围焊 hf6。`build_silo_bolted.py` 新增 `_poly3d`（3D 草图多边形→平面曲面→双面加厚）与 `_hex3d_pts/_hex_safe`；864 实体（536 六角 + 328 结构）、1.5058 m³、11,820.576 kg。`gen_silo_v29_docs.py` 出清单（下料 30 项 / 螺栓 296 套）与 5 张 A1 图（节点 C 改画「柱间支撑节点（插板式）1:5」）；`_render_dxf_v28.py` 审图 0 越界 / 0 文字问题；`_finalize_v29_images.py` 出 12 张效果图 + 手机版；`_verify_silo_v29.py` 73 项全 PASS。成品与 `交付说明_V2.9.md` 在 `D:/deliverables/粮仓/2026-12-25_V2.9/`。

V2.9 复查命令（只读，约 1 分钟）：

    cd D://deliverables//接收项目//2026-12-23//project//solidworks-copilot
    python _verify_silo_v29.py "D://deliverables//粮仓//2026-12-25_V2.9//装配式镀锌波纹钢板锥底粮仓_φ5000×H30000_支腿2000_方管150_8根_螺栓可拆装版V2.9_Q235B.SLDPRT"

验收输出 `VERIFY_V29: PASS`（73 项：总体 4 / 既有六角 344 分层落位 / 既有结构 200 逐类 / 柱间支撑 D1–D11（32 节点板、96 壁板、192 六角、锚点、净距、对称）/ 竖向 10 处零缝）。V2.8 旧版在 `D:/deliverables/粮仓/2026-12-25_V2.8/` 原样保留。

**四项 MIT 开源能力搬运（V2.3）怎么接进系统**：

1. **Nestbolt 补下料套料** `pipeline/nesting.py` + 随附 `tools/nestbolt/bin/nestbolt.exe`（官方 v0.5.0 Windows x64，SHA256 校验通过，MIT；`THIRD_PARTY_NOTICES` 一并保留）。`cutlist.build()` 默认按板厚分组调用 Nestbolt 真实排样，把板件外轮廓 + 孔导出为 mm 组合 DXF（`--layers OUTLINE,HOLES` 保证孔被识别），回读 `report.json`/`layout.json`/`library.json`，输出每组 1:1 套料 DXF（`NEST_*mm_sheet-N.dxf`）、张数、用料利用率、重叠校验与逐件放置表，写入 `nesting.json`/`nesting.md` 并并入切割清单报告。找不到二进制时如实标注未套料，不编造成功。
2. **ezdxf 补 DXF 几何层检查** `drawing_check.dxf_geometry_check()`：在原有文本层尺寸比对之外，检查 `$INSUNITS` 单位（4=mm）、轮廓封闭性、重复/零长线段、圆/弧、折弯线层（BEND/折弯/SCORE）与几何包围盒对模型真值的 1:1 比例；结果写入报告的 `dxf_geometry` 段与 Markdown。顺带修正下料 DXF 的单位缺陷：`ezdxf.new()` 默认 `$INSUNITS=6`（英寸），现显式设 4（mm）。
3. **早绑定缓存 + 中英文基准面定位** `sw_conn.py`、`pipeline/planes.py`（借鉴 luckboy0214-tech/solidworks-mcp）：makepy 类型库版本记忆 + `_IFACE_CACHE` 接口类缓存 + `warmup()` 预热；基准面按「中文/英文候选名直选 → 特征树 RefPlane 索引 #1 前视/#2 上视/#3 右视兜底」定位，装配配合面名也走中英文候选，不再硬编码中文面名。
4. **STA COM Worker 线程** `com_worker.py`（借鉴 haunchen/solidworks-mcp）：全部 COM 调用收敛到单一 `sw-com-worker` STA 线程（`CoInitialize` + Future 队列 + 探活重连），HTTP 线程只投递可调用对象；`server.py` 默认启用并改为 `threaded=True`，静态页/缓存命中即时返回，COM 串行排队，缓存加 `_CACHE_LOCK` 防并发重复采集。`SW_NO_WORKER=1` 可退回旧单线程直连模式。

---

## 1. 能做什么

| 模块 | 面板入口 | 说明 |
|---|---|---|
| 当前状态（只读） | 顶部卡片 | 活动文档、模块（钣金/焊件：板厚/R/K/法兰/平板型式 或 构件/剪裁/焊缝/切割清单）、草图状态、选中数（带类型：直线/圆弧/草图点/边线/面/实体等）、属性页命令（进行中时显示）、特征列表、质量属性 |
| 建议卡 | 顶部卡片 | 本地规则引擎按状态出建议；有动作时出蓝色「采纳」按钮；绘制圆角等属性页进行中时不出采纳，改给「先确认命令/标半径」卡（S-07）；钣金/焊件按模块给 SM-01~05 / W-01~05 带教卡，属性页进行中同样不出采纳 |
| 白名单采纳 | 建议卡按钮 / 底部「撤销上一步」 | 只放行 3 类：加几何关系、重命名特征、撤销；必须人工确认 |
| 交图体检 | 上传 PDF / DXF →「开始体检」 | 读文本层尺寸与模型真值比对查漏标/错标；DXF 另做 ezdxf 几何体检（单位 $INSUNITS、轮廓封闭性、重复/零长线、折弯线层、1:1 比例）；只读不改图 |
| 报错速查 | 下拉症状 →「出建议卡」 | 症状映射到规则号与处理建议 |
| 一键诊断 | 「运行诊断」 | 逐项检查 COM 只读调用与依赖可用性 |
| 陪练模式（T3） | 选证书 / 类型 →「出题」 | CSWA / CSWP × 轴 / 板 / 支架 / 箱体 共 8 题；按评分点批改 |
| 薄弱项清单 | 「薄弱项清单」 | 扣分点映射到规则号，按失分次数 / 丢分 / 优先级排序并推荐练习题 |
| 复盘沉淀（T4） | 「刷新复盘」 | `logs/apply.log` 错因周表 + 改前 / 改后规则命中率对比 |
| 交付门禁（G1–G8） | 「评估 8 道交付门禁」 | 无自动判据者标 `manual`，不自动放行 |
| 真机验收（V-01..V-06） | 「采集并保存真机验收记录」 | 按「输入 → 判据 → 实测证据」输出并落盘 |
| GD&T 速查 | 「GD&T 速查」 | 8 种形位公差符号与基准 A / B / C 规则 |
| 防 NG 参数体检 | 填 5 个参数 →「参数体检」 | 壁厚 / 孔边距 / 孔间距 / 圆角 / 孔径：5 条绝对阈值 + 2 条比例；留空跳过 |
| 文档切换重置 | 自动 | 换文档即清状态缓存、建议卡会话号 +1、清旧文档体检结果 |
| 复制给 AI | 底部「复制给 AI」 | 把状态与建议卡复制到剪贴板，贴给任意对话 AI；AI 只出建议，落地仍走「采纳」 |

规则库：`rules/sop_rules.json` 共 43 条规则（29 条基础 + D-07 / D-08 / M-01 / S-07 + 钣金 SM-01~05 + 焊件 W-01~05）以及 GD&T、DFM 检查参数与钣金/焊件工艺阈值（`process_rules`）。

**机械制图与 SOLIDWORKS 自动化知识库（`knowledge/`，2026-12-25 联网建库并深化 v2.2.0）**：`rules/sop_rules.json` 是机器可执行的硬规则；`knowledge/` 是带国标出处与官网来源的设计依据、功能索引与实测经验，以后每张机械图出图前/后都参照。三份速查（`01_机械制图国标.md`、`02_SOLIDWORKS官网功能与API.md`、`03_出图规范与自查清单.md`）+ 四份深化（`04_公差配合与形位公差.md` 数值表与公差原则、`05_钢结构焊接与表面处理.md` GB 50017 受弯/压弯/焊缝强度/第 8 节高强度螺栓摩擦型连接（11.4.2/11.4.3/11.5+GB 50205 6.3）/支撑与 GB 50661/50205/55006 质量验收/角焊缝/镀锌、`06_SOLIDWORKS工程图与自动化进阶.md` 2024 API 签名与位掩码、`07_出图合规检查清单.md` 逐条门禁与 Top10 拒收项）；`kb.json` 83 条结构化卡片（11 类）；`kb_search.py` 支持多词 AND/相关度排序/分类/标准号/文件过滤/统计；`preflight.py` 28 项确定性出图前门禁。

```bat
cd /d D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot
python knowledge/kb_search.py 焊缝
python knowledge/kb_search.py --standard "GB/T 324"
python knowledge/kb_search.py "焊缝 实线侧"
python knowledge/kb_search.py --stats
python knowledge/preflight.py --demo
```

**钣金 / 焊件模块（V2.2）怎么接进系统**：

1. **只读识别**：`sw_state._scan_features` 一趟遍历里按特征类型（`SheetMetal/SMBaseFlange/EdgeFlange/FlatPattern…`、`WeldmentFeature/WeldMemberFeat/WeldmentTrimFeature/…`、3D 草图）判定 `state.module`（`sheet_metal` / `weldment` / `part`），并从 `ISheetMetalFeatureData` 读真实板厚 / 折弯半径 / K 因子；`WeldmentFeature` 只要点过焊件命令就会出现（真机实测），所以还没结构构件时也能识别。焊件的结构构件类型 `WeldMemberFeat` 也是真机实测确认。
2. **规则卡**：钣金按「基体法兰(SM-01) → 折弯半径<板厚告警(SM-02) → 边线法兰(SM-03) → 平板型式(SM-04) → 孔边到折弯线 ≥ 2.5T+R(SM-05)」出卡；焊件按「3D 草图/结构构件(W-01) → 剪裁/延伸(W-03) → 角撑板/端盖/焊缝(W-04) → 切割清单(W-05)」出卡。参数全来自只读状态，读不到就写「未读到」，不编数。
3. **属性页进行中**：边线法兰 / 结构构件 / 剪裁等属性页打开时给模块专属核对卡，不出任何「采纳」按钮。
4. **选中类型**：面板「选中」行支持 边线/面/顶点/实体/特征/曲线 等类型（以前只认草图对象）。
5. **智能体**：`manual_guide` 新增 2 个主题（钣金、焊件，共 17 个）；`dfm_check` 传 `thickness_mm / bend_r_mm / hole_to_bend_mm / slot_to_bend_mm / weld_leg_mm / thin_mm` 时按工艺阈值评估（旧参数集不受影响）。
6. **边界**：当前只做「识别 + 指导 + 体检」，不自动建钣金/焊件；自动建模流水线仍限「底板+立板+1~2 片三角筋板」拓扑。

---

## 2. 快速开始（Windows 10/11）

环境：64 位 Python 3.10–3.13（本机实测 3.13）；SolidWorks 2023 已启动且至少打开一个文档。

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

环境变量：`SW_PORT`（默认 8765）、`SW_MOCK=1`（等价 `--mock`）、`SW_PERMISSION_MODE`（见第 4 节）。

---

## 3. 日常使用顺序

1. 在 SolidWorks 里正常画（进入草图、选中实体、拉凸台……），面板约 2 秒自动刷新。SolidWorks 关掉重开后服务端会自动重连（无需重启面板或服务）。
2. 看「当前状态」与「建议卡」；有蓝色按钮时点击 → 确认弹窗 → 执行。**正在用属性页命令（如草图圆角）时不会有采纳按钮**：先把属性页 ✓ 确认或 ✕ 取消，再看新卡；写前预检也会拦下「属性页进行中」或「关系与选中类型不匹配」的采纳。
3. 执行结果会显示回读校验状态（`verified` 已核对 / `mismatch` 已自动改回 / `uncertain` 无观测证据）；做错点「撤销上一步」。

4. 交图前：上传 PDF 或 DXF →「开始体检」→「评估 8 道交付门禁」→「采集并保存真机验收记录」。
5. 练题：选证书 / 类型 →「出题」→ 自己建模 → 填答案 → 批改 → 看「薄弱项清单」。
6. 复看：点「刷新复盘」看周表与命中率；明细在 `logs/apply.log`、`logs/shadow/`。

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
- 每次真实写调用写 `logs/apply.log`；影子快照写 `logs/shadow/<shadow_id>.json`；回读失配时 rename 自动改回原名，响应带回滚指引（重命名不进 SolidWorks 撤销栈）。

---

## 5. 目录结构

```
solidworks-copilot/
├─ server.py              Flask 本地服务（127.0.0.1:8765，STA Worker + threaded，HTTP/1.0 短连接）
├─ tools/nestbolt/        随附 Nestbolt v0.5.0 套料二进制（MIT，含 LICENSE/THIRD_PARTY_NOTICES）
├─ sw_conn.py             SolidWorks COM 连接（makepy 类型化包装）
├─ sw_state.py            只读状态采集
├─ sw_measure.py          质量 / 尺寸测量
├─ sw_actions.py          白名单动作：影子备份、预检、执行、回读、回滚指引
├─ rule_engine.py         本地规则引擎（建议卡、报错速查）
├─ com_worker.py          STA COM 专用线程 + Future 队列（haunchen 借鉴）
├─ drawing_check.py       交图体检（PDF/DXF 文本层 + ezdxf 几何层）
├─ selftest.py            一键诊断
├─ review.py              T4 复盘周表与命中率
├─ drills/                T3 题库 bank.json + drill_engine.py 批改与薄弱项
├─ delivery_gates.py      G1–G8 交付门禁
├─ permissions.py         三级权限 + 禁止自授权
├─ verification.py        V-01..V-06 真机验收
├─ dfm.py                 GD&T 速查 + 防 NG 参数体检
├─ pipeline/              V2 设计流水线（spec/modeler/drafting/cutlist/runner/ai_bridge + materials/gb_steel.sldmat）
│  ├─ agent.py            自建智能体：工具集 + 离线路由 + OpenAI 兼容工具调用循环 + 交互 CLI
│  └─ agent_mcp.py        自建智能体 MCP 服务（stdio），WorkBuddy 等客户端直接当大脑用
├─ rules/                 sop_rules.json、permission.example.json
├─ knowledge/             机械制图与 SOLIDWORKS 自动化知识库（INDEX.md + 3速查/4深化 + kb.json 83条/kb_search.py/preflight.py 28项）
├─ panel/                 index.html（现代浏览器）、ie.html（IE / TaskPane）
├─ addin_taskpane/        C# TaskPane 插件源码、编译与用户级挂载脚本
├─ start_copilot.py       一键拉起服务（+ 挂载插件）
├─ start_sidebar.bat      侧栏小窗启动
├─ autostart.py           用户级自启与守护
├─ tests/                 7 组单测
├─ logs/                  运行期日志（不入库）
└─ VERSION / CHANGELOG.md / requirements.txt
```

---

## 6. HTTP 接口（仅本机）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/` `/ie` | 两版面板 |
| GET | `/api/state` | 当前只读状态 |
| GET | `/api/card` | 建议卡 |
| GET | `/api/snapshot` | 状态 + 建议卡 + `doc_identity`（文档身份与会话号） |
| GET | `/api/error_quick` | 报错速查目录 |
| GET | `/api/selftest` | 一键诊断 |
| POST | `/api/apply` | 白名单动作（需 `confirm=true`） |
| POST | `/api/drawing_check` | 交图体检（PDF / DXF） |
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

## 7. 测试

```bat
cd solidworks-copilot
python tests\test_drawing_check.py
python tests\test_dxf_check.py
python tests\test_selftest.py
python tests\test_rule_engine_t2.py
python tests\test_t3_t4.py
python tests\test_five_ports.py
python tests\test_three_localized.py
python tests\test_pipeline.py
python tests\test_agent.py
python -m pytest tests\test_v31_trust.py tests\test_reliability.py -q
```

- V3.1 新增：`tests/test_v31_trust.py`（能力矩阵 / 状态词表+Trace / 新鲜度 / 风险分 / 图纸追加检查 / 溯源 / 尺寸链 / 交付落盘，19 项）与 `tests/test_reliability.py`（43 场景：12 正常 + 31 故障注入，`python tests\test_reliability.py` 可单独打印清单与 `RELIABILITY: 43/43 pass`）。
- 已知基线：`tests/test_three_localized.py::test_sw_connection_self_heal` 在部分环境存在 1 项历史失败（与 V3.1 改动无关，V3.0 基线即如此）。

- 测试在 `tests/_sample_pdf`、`tests/_sample_dxf` 重新生成样例；真实国标 PDF 校准仅在样例文件存在时执行，不存在自动跳过。
- 单测会临时改日志目录，不写生产 `logs/`；跑完 `git status` 应保持干净。
- 面板 JS 语法可用 `node --check` 校验（需本机有 Node.js）。

---

## 8. 已知边界

- 只做过 1 个真实零件（`real_bracket.SLDPRT`）与 1 张自建工程图的 T0 校准；GB 数值以标准原文为准。
- 交图体检是 PDF / DXF 文本层尺寸比对，不是图像识别；扫描件无效。
- 不做自动建模、不改尺寸、不改特征参数、不删配合；门禁无自动判据项只标 `manual`。
- `sketch_relation` 与 `undo` 的回读校验在缺少观测证据时只标 `uncertain`，不冒充成功。
- 原生 TaskPane 插件依赖本机 .NET Framework 4.8 的 csc 编译；无管理员权限时使用用户级注册脚本。
- 仅监听 `127.0.0.1`；不提供安装包、授权码与多版本兼容层（V1 为源码 + 脚本运行）。
- V3.1 边界：能力等级按 `capabilities.json` 登记（evidence 字段写依据），blocked 能力只返回 `CAPABILITY_GAP` 不提供实现；新鲜度门禁按「本轮是否重写 + 时间戳」判定，无法识别「本轮重写了但内容仍是旧数据」；尺寸链 RSS 按 ±3σ 对称独立分布假设、未乘分布系数，量产前须用实测数据校准；知识库 83 条默认全部 `pending_human_review`，须人工 `provenance.py approve` 后才标 `reviewed`；风险分是确定性加权（`risk.py WEIGHTS`），不是统计模型；`review.visual_llm`、原生爆炸视图、运动仿真、钣金/焊件自动建模、形位公差自动标注均登记为 blocked，未实现。

---

## 9. 来源说明

本项目在接收到的 SolidWorks Copilot 交付包基础上继续开发（真机校准、规则补全、交图体检、T3/T4、交付门禁、权限分级、真机验收、GD&T/DFM、文档切换重置、影子备份回读、薄弱项）。原始项目的许可条款以原仓库为准；再分发前请核对原许可。

---

## V2 设计流水线（pipeline/，2026-12-24；V2.0.0 补全同日）

在 V1 只读副驾之外，新增一条端到端生成流水线：
设计单 JSON → 校验 → DFM → 3 个零件（写材质）→ 装配体（配合 + 干涉检查）→ 4 张工程图（带自动尺寸，SLDDRW/PDF/DXF）→ 下料 DXF + 切割清单 → 报告。

    cd solidworks-copilot
    python pipeline\runner.py --spec pipeline\specs\bracket_100x80.json

- 设计单样例：`pipeline/specs/bracket_100x80.json`（板式支架：底板 + 立板 + 筋板，单位 mm）。当前只支持这一种板式支架拓扑。
- 模块：`spec`（校验/DFM 折算）/ `modeler`（建模 + 草图驱动尺寸 + 材质写入 + 装配配合 + 干涉检查）/ `drafting`（工程图 + 自动带尺寸 + 排版）/ `cutlist`（下料 DXF 与清单）/ `runner`（编排 + 报告）/ `ai_bridge`（LLM 闭环）/ `materials`（材质库映射与安装，随附 `materials/gb_steel.sldmat`）。
- **自动尺寸**：底板 L/W、4×φd、孔心距 76/56（随参数变化）、立板 W/H、筋板 B/H、厚度；工程图由 `InsertModelAnnotations3` 带入。尺寸位置由 SW 自动摆放，出图后需人工扫一眼。
- **材质与标题栏质量**：写 `gb_steel` 自定义材料库牌号（Q235B/Q235/Q345B/45/304），SW 按真实密度算质量；首次运行若 SW 自定义材料目录缺 `gb_steel.sldmat` 会自动从 `pipeline/materials/` 补装（覆盖前备份）。
- **配合与干涉**：基准面距离/重合配合（底板固定）+ `IInterferenceDetectionMgr` 真实几何干涉检查，替代解析预判。
- **LLM 闭环（可选）**：设置 `SW_AI_BASE_URL` / `SW_AI_MODEL` / `SW_AI_API_KEY` 指向 OpenAI 兼容端点（本机 Ollama 或云端）：

        set SW_AI_BASE_URL=http://127.0.0.1:11434/v1
        set SW_AI_MODEL=qwen3:8b
        set SW_AI_API_KEY=ollama
        python pipeline\ai_bridge.py --text "要一个 120x80 的 L 型支架：底板 10 厚，4 个 φ11 孔离边 15，立板 120x70x10，一片 40x50x8 筋板，Q345B 热镀锌"

  流程：口语需求 → LLM 草拟设计单（必须过校验）→ 打印摘要 → **人工确认 y/N**（`--yes` 仅演示用）→ 跑流水线 → 摘要回传 LLM → 中文汇报。本机实测 `qwen3:8b` 闭环 111.9 s；云端点只需换 base_url / model / key。
- 已知边界：尺寸位置自动摆放、倒角/圆角/形位公差/粗糙度/公差配合未自动标注；自动缩比例时标题栏「比例」不自动改写；装配体图不带零件尺寸（需人工补总体尺寸）；干涉只查静态重叠；下料已接 Nestbolt 按板厚分组套料（1:1 套料 DXF + 利用率 + 重叠校验；不含共线切割/报价/余料优化）；LLM 只做「草拟设计单 + 读报告写人话」，设计单必须人确认，不直接碰 SolidWorks。

## 自建智能体（V2.1.0，2026-12-24）——AI 设计辅助人工作图

`pipeline/agent.py` 把「查状态 / 手动指导 / 需求转设计单 / 确认后自动建模 / 图纸体检 / DFM / 报告解读」做成同一套工具（12 个），三种用法共用：

1. **在 WorkBuddy 里直接问（推荐，不需要任何额外 LLM key）**：`pipeline/agent_mcp.py` 已登记到 `~/.workbuddy/mcp.json`（键名 `solidworks-copilot-agent`，原配置备份在 `backup/workbuddy_mcp.json.bak_20261224`）。在连接器管理页右上角自定义连接器里点「信任」后生效，然后直接在对话里说：
   - 「我现在 SolidWorks 什么状态 / 草图是不是完全定义」
   - 「拉伸凸台怎么手动做 / 工程图怎么带尺寸 / 材质在哪写 / 欠定义怎么办 / M8 孔多大」
   - 「要一个 120x80 的 L 型支架：底板 10 厚，四个 φ11 孔离边 15，立板 120x70x10，一片 40x50x8 筋板，Q345B 热镀锌」→ 出设计单摘要 → 你说「确认」才建模；说「手动做」给你带数值的手把手步骤。
2. **命令行交互**（离线规则即可用）：

        python pipeline\agent.py -i
        python pipeline\agent.py --ask "拉伸凸台怎么手动做"
        python pipeline\agent.py --ask "要一个120x80的L型支架…"

   对话里回复「确认」→ 自动建模出图（约 55 s，4 张工程图 + 3 张下料 DXF + 报告）；回复「手动做」→ 按你的尺寸给手动步骤；回复「取消」→ 什么都不动。
3. **接任意 OpenAI 兼容端点当大脑**（可选）：设 `SW_AI_BASE_URL` / `SW_AI_MODEL` / `SW_AI_API_KEY`，`chat_llm()` 用 function calling 自动选工具（stub 单测已覆盖；本机 Ollama qwen3:8b 已按要求删除，云端 DeepSeek/DashScope 现有 key 均无效，换成有效 key 即可，不改代码）。LLM 不可用时自动退回离线规则并在回复里注明。

工具清单：`sw_status`（只读状态）、`manual_guide`（17 个手动主题，含钣金/焊件 + 报错速查 + GB 孔规格 + GD&T）、`manual_plan`（按设计单生成带数值的手动步骤）、`parse_requirement`（确定性解析，缺项只问不编）、`run_pipeline`（**confirmed 硬门禁**，未确认只回确认清单）、`check_drawing`、`dfm_check`、`gdt_lookup`、`read_report`、`list_outputs`、`install_material_lib`、`agent_help`。

真机实测（离线规则模式，SolidWorks 2023 SP1.0）：120×80×10、4×φ11 边距 15、立板 120×70×10、1 片 40×50×8 筋板、Q345B 热镀锌 → 需求解析一次正确 → 先给出手动方案（含孔心坐标、拉伸深度、质量估算）→ 确认后流水线 54.2 s、0 错误：配合 6/6、干涉 0 处、体积校验通过、工程图自动尺寸 [1,8,0]/[2,1,0]/[0,1,2]、标题栏 Q345B 质量 0.724/0.659/0.063 kg、下料合计 1.4460 kg。日志 `logs/agent_demo_20261224.log`，输出 `pipeline_out/bracket_120x80_20261224_111253`。

已知边界：离线规则模式只认内置意图与支架类需求句式，自由问答需接 WorkBuddy(MCP) 或 LLM 端点；手动指导文本按 SW 2023 中文界面写，不同版本菜单名可能略有差异；自动建模仍限「底板+立板+1~2 片三角筋板」拓扑（钣金/焊件目前只做识别+带教+体检，不自动建模）。**SolidWorks 长时间运行后 `InsertModelAnnotations3` 可能静默返回空（工程图提示未带出自动尺寸）——重启 SolidWorks 再跑即恢复（2026-12-24 实测）。**

---

## V3.1 可信交付层（2026-12-26）—— 从「能出结果」到「结果可信、可追溯、不谎报」

把 GitHub 上 4 个同类项目的做法逐项落进本系统（只借设计思路，不拷代码）：

| 借鉴来源 | 落地模块 | 融进系统的做法 |
|---|---|---|
| wzyn20051216/solidworks-automation-skill（3,611★ MIT）「Tool success ≠ Task success」 | `capabilities.json` / `capabilities.py`、`freshness.py`、`trust.py`、`pipeline/runner.py`、`tests/test_reliability.py` | ① 能力矩阵四级标签：24 项 = **13 verified / 3 stable / 1 pilot / 7 blocked**，17 个工具全部登记（未登记工具 → `CAPABILITY_GAP`）；② 交付新鲜度门禁：本轮开始前快照目录，结束时「旧文件未重写」或 mtime 早于本轮 → `STALE_ARTIFACT` 拒绝交付；③ `artifacts.json` 落盘清单（路径/字节/mtime/SHA256）+ `verify_manifest()` 回读防篡改；④ 结构化 `trace.json`；⑤ 43 个可靠性场景（12 正常 + 31 故障注入） |
| Haruhi764/OmniSolidWorks-Skill（184★ MIT）OmniGB Core | `drawing_check.drawing_extra()` | 图纸追加 4 项确定性检查：`X-BOM-BALLOON`（BOM 序号 ↔ 图上气泡一一对应、缺气泡/多气泡/缺序号 fail）、`X-DUP-DIM`（同值同上下文/同位置重复标注 warn）、`X-FRAME-BOUNDS`（带坐标标注越出纸面 fail）、`X-CHAIN`（各段之和≠总尺寸 fail、总=各段之和=封闭链 warn）；数据没给就标 manual 需人工 |
| vanyu0710/Varen-AI-CAD（67★ AGPL，只学思路）审批与证据链 | `approval.json`、`knowledge/provenance.py` | ① 智能体确认后先落 `approval.json`（mode=chat_confirmed + 设计单 SHA256 指纹），runner 核验指纹不一致直接拒绝交付；CLI 直跑记 `cli_direct`；② 知识库 83 条全部打 `content_sha256`（8 字段内容指纹），审核三态 `pending_human_review → reviewed / revoked`，只有人工 `approve --by <审核人>` 才算已审核，篡改即 `mismatch` |
| almightyshui/Mechanical-AI-Skill（45★ MIT）状态词表 + 风险分 + 绝不编造 | `trust.py`、`risk.py`、`pipeline/agent.py` | ① 统一状态词表 `ok / needs_input / deck_only / failed`：所有工具结果、`dfm_check`、`delivery_gates`、`drawing_check`、`run_pipeline` 都带 `status`；② SW 不可用 → `run_pipeline` 降级 `deck_only`（给手动步骤，明确「未建模、未出图、未伪造成功」）；③ 0–100 风险分（`risk.py WEIGHTS`，每因子可解释，阻断因子→failed，分数封顶 100）；④ 尺寸链/公差 `pipeline/tolerance_chain.py`（极值法 + RSS ±3σ 假设 + MMC 位置度奖励公差） |

### 交付目录新增文件（runner 每次运行自动落盘）

| 文件 | 内容 |
|---|---|
| `approval.json` | 审批记录：mode / confirmed / spec_sha256 / at |
| `trace.json` | 结构化执行轨迹：每步 name/status/耗时 ms/inputs_sha256/detail，含 failed_steps |
| `artifacts.json` | 交付清单：每个文件的相对路径、字节、mtime、SHA256 |
| `delivery_status.json` | 交付判定：`status`(ok/needs_input/deck_only/failed) + `code`(STALE_ARTIFACT/HAS_ERRORS/…) + risk + freshness + 错误/警告 |
| `delivery_blocked.json` | 仅 failed 时生成：code、failed_stage、errors、next_actions（结构化失败报告） |
| `drawing_checks/<label>.json` | 每张工程图 PDF 的 `drawing_check` 体检报告（含追加 4 项） |

### 新工具 / 新命令

- 智能体新增 3 个工具（共 **17** 个）：`capability_matrix(query)`、`tolerance_chain_check(chain)`、`kb_provenance(entry_id)`；`agent_mcp.py` SERVER_VERSION → 3.1.0。
- 命令行：

        python pipeline\tolerance_chain.py                  # 内置样例：极值法+均方根
        python drawing_check.py 图.pdf --extra extra.json  # extra={bom,balloons,chains}
        python knowledge\kb_search.py --verify             # 83 条指纹与审核状态
        python knowledge\provenance.py approve GB-T-14689 --by 张工
        python freshness.py verify <输出目录>              # 回读 artifacts.json
        python tests\test_reliability.py                   # 43 场景打印清单

### 实测（2026-12-26，Python 3.13.14 全依赖环境）

- `pytest`（排除 V3.0 基线既有失败 `test_sw_connection_self_heal`）：**100 passed**（既有 77 + `test_v31_trust.py` 19 + `test_reliability.py` 4 个汇总用例；43 场景全过输出 `RELIABILITY: 43/43 pass, 0 fail`）。
- 能力矩阵：`{'total': 24, 'verified': 13, 'stable': 3, 'pilot': 1, 'blocked': 7}`，`validate()` ok、`missing_tools=[]`。
- 知识库溯源：83 条全部打标、`reviewed 0 / pending 83 / revoked 0`、`mismatch 0`（默认全部待人工复核，不冒充已审核）。
- blocked 清单（明确不做，调用返回 `CAPABILITY_GAP`）：任意拓扑自动建模、钣金自动建模、焊件自动建模、形位公差/粗糙度/配合公差自动标注、原生爆炸视图、运动仿真、多智能体视觉复核。
