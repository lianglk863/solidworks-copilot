# 变更记录（CHANGELOG）

本项目全部版本的变更明细。版本号规则 `主.次.修订`：主版本改定位，次版本加新能力/新模块，修订版只修缺陷；`VERSION` 文件与最新条目一致。

- 记录格式：每个版本写「新增 / 变更 / 修复 / 测试与验收 / 已知边界」。
- 日期为交付日期（GMT+8）。历史条目保留当时的实测数字与路径，未随之后版本改写；最新状态以本页顶部条目与 `README.md` 为准。
- 当前版本：**4.3.0**（2026-12-31）。

## 版本索引

| 版本 | 日期 | 摘要 |
|---|---|---|
| [4.3.0 产品化与可复现性修复](#430-产品化与可复现性修复--2026-12-31) | 2026-12-31 | 响应外部评审十条发现并复验修复四项可复现性问题：根目录归档 42 文件、README 重写+英文版、pyproject 可编辑安装与依赖上界、CLI doctor、真机证据入库+LF 归一化 SHA256、独立预言机对抗测试 11 项、依赖许可审计（移除 AGPL PyMuPDF）、知识离线审阅包、版本一致性门禁；干净环境 302 收集 / 279 passed / 23 skipped / 0 failed |
| [4.2.0 五维未达标清单逐项补全](#420-五维未达标清单逐项补全--2026-12-30) | 2026-12-30 | `sw_build` 10→14 类操作（polygon/slot/circular_pattern/move_copy_body，SW2023 真机体积精确）；`.SLDASM` 导 STEP（逐零件+OCP 变换合并，SW=OCP 19578.1 mm³）；`drawing_edit` 4→12 操作 + `dwg_edit` 门禁；`b123d_to_sw` 同源双后端（SW/b123d rel 0.0000%）；`gen_planner` 模板生成+人工放行证据包；`measured_samples`/`knowledge_review`/`enterprise`/`plm_adapter`/`cae_open`；能力 87 项（verified 63 / stable 22 / pilot 0 / blocked 2），工具 57 不变 |
| [4.1.1 GitHub Actions 三平台真跑转绿](#411-github-actions-三平台真跑转绿--2026-12-30) | 2026-12-30 | 修复 tier1 CI 三平台失败根因（`fc_runtime` 派生 FreeCAD 无头环境、`step_verify`/`_step_worker` OCP 直连回退、`fc_param` 失败原因不再被覆盖、重开重算用例派生环境）；Actions run `52703096034` windows/macos/ubuntu 三平台全绿（6/6）；VERSION 4.1.1 |
| [4.1.0 六类已知问题收口与商用禁止授权门禁](#410-六类已知问题收口与商用禁止授权门禁--2026-12-30) | 2026-12-30 | SW2023 真机解锁 `model.rib_draft`/`drawing.view_derived`（冷重开回读 Draft/Type=2,3,5），拆出 `drawing.dimxpert_center_symbols` 保持 blocked；35 项 pilot 逐项 L1+L2 校准升级 verified；新增 `sw_derived_view`/`license_check` 与 `sw_license_gate`（11 项受限 fail-closed）、VLM 误报过滤、Windows→WSL Docker 自动对接；能力 4.1.0（74 项：verified 57 / stable 15 / pilot 0 / blocked 2），工具 57 |
| [4.0.0 五项硬差距补齐与 SW2023 原生特征直连](#400-五项硬差距补齐与-sw2023-原生特征直连--2026-12-29) | 2026-12-29 | 移植 MIT `solidworks-automation-skill` 三层验证边界契约与真螺纹子技能、`czuryk/SolidworksMCP` 早绑定 COM；新增 `pipeline/b123d_route.py` + `_b123d_exec_worker.py`（build123d 确定性代码路线，raw 5/5）、`pipeline/vlm_review.py`（本地 qwen2.5vl:3b 数值门前置）、`pipeline/sw_native_ext.py`（HoleWizard5/Sweep/Blend/SweepThread/CosmeticThread，SW2023 8 项操作与冷重开全过）；工具 51→55，能力 version 4.0.0（69 项：verified 16 / stable 15 / pilot 35 / blocked 3），9 项纯 L1 历史 verified 按契约降级 stable；新增 `tests/test_v57_v40_gap_closure.py` |
| [3.18.0 草图轮廓修复层与真实 GPU 命中率复测](#3180-草图轮廓修复层与真实-gpu-命中率复测--2026-12-28) | 2026-12-28 | 新增 `pipeline/sketch_repair.py` 确定性草图轮廓修复层（仅 `make_face` 失败后启用：共线弧→直线、零长边/尖刺清理、自交平面化取最大有效多边形并记丢弃面积）；`_make_face_raw` 内孔绕向改按带符号面积判定；`measure_hit_rate` 命中率拆 raw/repaired/compile 三档 + `benchmarks/run_sketch_repair_eval.py`；真实 GPU 固定 5 样本 raw 0/5→repaired 5/5→compile 5/5、重采样 20 条 raw 6/20→repaired 15/20；能力 2.6；VERSION 3.18.0 |
| [3.18.0 草图轮廓修复层与真实 GPU 命中率复测](#3180-草图轮廓修复层与真实-gpu-命中率复测--2026-12-28) | 2026-12-28 | 新增 `pipeline/sketch_repair.py` 确定性草图轮廓修复层（仅 `make_face` 失败后启用：共线弧→直线、零长边/尖刺清理、自交平面化取最大有效多边形并记丢弃面积）；`_make_face_raw` 内孔绕向改按带符号面积判定；`measure_hit_rate` 命中率拆 raw/repaired/compile 三档 + `benchmarks/run_sketch_repair_eval.py`；真实 GPU 固定 5 样本 raw 0/5→repaired 5/5→compile 5/5、重采样 20 条 raw 6/20→repaired 15/20；能力 2.6；VERSION 3.18.0 |
| [3.17.0 高级/机械配合 + 子装配 + 过程能力标定](#3170-高级机械配合--子装配--过程能力标定--2026-12-27) | 2026-12-27 | `assembly_delivery` 新增 `width/gear/rack/cam/slot/hinge` 六类 FreeCAD 侧确定性配合与 `subassemblies` 子装配（刚体复合、独立复核、fail-closed），`assembly.advanced_mates` blocked→pilot；`tolerance_chain_check` 新增过程能力标定（每环/装配 Cpk、良率/DPMO、σ 预算、实测样本通道 `samples → dist=measured`）与 `benchmarks/run_capability_calibration.py`（粮仓筒身 ±8 假设 → 实测通道 awaiting）；能力 version 2.5（63 项：pilot 35 / blocked 5），VERSION 3.17.0 |
| [3.16.0 同轴心配合与尺寸链真实产品校准](#3160-同轴心配合与尺寸链真实产品校准--2026-12-27) | 2026-12-27 | `assembly_delivery` 新增 `concentric` 同轴心配合（圆柱面轴线识别/自动旋转对齐/`offset_mm`/`flip`/`spin_deg`/几何复核 fail-closed，自由度报告绕轴自转）;`tolerance_chain_check` 在粮仓 V3.0、滚筒筛 V2 共 4 条真实尺寸链上校准（`benchmarks/tolerance_chains/` + 独立参考穷举复核 4/4），能力 pilot→stable;能力 version 2.4（stable 6 / pilot 34），VERSION 3.16.0 |
| [3.15.0 草图翻译器补强与 B/C 遗留处置](#3150-草图翻译器补强与-bc-遗留处置--2026-12-27) | 2026-12-27 | 新增 `cadquery_sketch_translator`（纯 AST，CadQuery 2.6 Sketch 链：`sketch/segment/arc/close/push/circle/rect/assemble/reset/face/finalize/extrude/union/cut` 与 XY/ZX/YZ 等平面）；`sketch_kernel` 增 OCP 2D 面域布尔 `regions_from_ops`/`extrude_regions`；`cadcmd/1` 扩 `ADD_SKETCH/CUT_SKETCH.regions`；沙箱垫片 `shim_sketch/_cq_shim` 同步 2D 面语义；草图转 FreeCAD `Part::Extrusion` 可编辑树；`delivery_package` L1/L2 分档；`photo_pointcloud`+`engine_parity` 两新工具（`photo_to_pointcloud`、`engine_parity`）；`agent.tool_schemas` 注入 `level` 与 pilot/blocked 前缀；装配增 `angle`/自由度/`instance_placements`/`tolerance_chain`；真实 GPU 复测 1536 token `is_neural_inference=true` 5/5、命中率仍 0/5（失败已收敛为模型几何缺陷）；能力 version 2.3（63 项），VERSION 3.15.0 |
| [3.14.0 WSL Linux 全量失败清零](#3140-wsl-linux-全量失败清零--2026-12-27) | 2026-12-27 | 按根因清零 V3.13 遗留 WSL `54 failed + 2 errors`：WSL 锁 `build123d==0.13.0` 去 `nanocct` 混装、补 FreeCAD 1.1.0 AppImage / `opencv-python-headless` / `simplecadapi` / `svglib` / `torch`；修 `addin_bridge` 反斜杠路径、`visual_judge` numpy 导入、`server.py` 文档键大小写、`_fc_drawing_worker` TechDraw 模板多版本路径、`tool_tier1_gate` 显式证据目录；Windows 专有与本机外置资产用例改显式 skipif；CI 锁版并扩可移植集；能力 version 2.2，VERSION 3.14.0 |

| [3.13.0 Docker 容器强隔离 + 许可门禁 + CI](#3130-docker-容器强隔离--模型许可门禁--linuxmacos-ci--2026-12-27) | 2026-12-27 | `sandbox_exec` 增 `isolation="docker"`（--network=none --read-only --memory=1g --pids-limit=64 --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534，WSL2 Docker 29.1.3 真跑 55460.4 mm³、container/network_isolated/filesystem_isolated=true，缺 docker/镜像 fail-closed）；`gen_adapter` 加许可字段与 `commercial_use` 门禁（UPSTREAM_LICENSE_BLOCKED，4 模型全部不可商用）；`.github/workflows/ci.yml`（Linux/macOS 可移植子集 + Docker 隔离 job）、`docker/sandbox.Dockerfile`、`LICENSE` MIT、`THIRD_PARTY_NOTICES.md`；`drafting.py` 非 Windows 可导入；新增 `test_v47_isolation_license.py` 12 项；能力 version 2.1；VERSION 3.13.0 |
| [3.12.0 真实 GPU 推理实测](#3120-真实-gpu-推理实测--2026-12-27) | 2026-12-27 | 本机 RTX 2080 8GB 真跑 CAD-Recode v1.5 + `server.py`：5 基准样本 `is_neural_inference=true`（5/5 自报）、`translate_hit_rate=0.0`、`sandbox_rescue_rate=0.0`；实测暴露并修 3 处契约：`measure_hit_rate.py` 请求体改成 `{model, observation:{points}}`、`server.py` 502 `EMPTY_OUTPUT` 带 `is_neural_inference=true`/`device`/`elapsed_s` 且测量端读回、`extract_model_class.py` 过滤 demo 专用 import；新增 `test_v46_gpu_measure_contract.py` 3 项；VERSION 3.12.0 |
| [3.11.0 沙箱→可编辑特征树回退](#3110-沙箱可编辑特征树回退路径--2026-12-27) | 2026-12-27 | 新增 `pipeline/sandbox_feature.py`（沙箱 trace→cadcmd/1 generic_csg + 体积交叉校验 ≤0.005 + 可选 to_fcstd）；`_cq_shim.py` 记录 CSG 图元 trace；`gen_adapter` 沙箱成功优先 `program_source=sandbox_trace_rebuilt`、失败降级 `sandbox_step`+`editable_rebuild`；`sandbox_execute` 工具返回 `feature_program`/`feature_rebuild`；工具 49/能力 61 不变，VERSION 3.11.0 |
| [3.10.0 装配层级与隔离沙箱](#3100-装配层级多零件配合bom-树爆炸图--隔离沙箱执行2026-12-27) | 2026-12-27 | 新增 `assembly_delivery`（多零件配合求解 fix/mate/coaxial、App::Part 层级装配、干涉、BOM 树、爆炸 FCStd+STEP+SVG）与 `sandbox_execute`（AST 预检+`-I` 子进程+受限运行环境+OCP 内核复检；`gen_adapter` allow_sandbox 承接翻译失败输出）；`tools/cadrecode/measure_hit_rate.py` 命中率测量（桩自检通过，真实 GPU 未跑）；工具 47→49、能力 59→61（version 2.0） |
| [3.9.0 C 路线套件与缺口补齐](#390-c-路线套件与缺口补齐--2026-12-27) | 2026-12-27 | C 路线部署套件（Dockerfile/server/extract/Colab/set_backend）+ CadQuery→`cadcmd/1` 纯 AST 白名单翻译器 `cadquery_translate`（generic_csg，实测拒绝 10 类白名单外输入）；`candidate_delivery` 候选→可编辑 FreeCAD 特征树（Spreadsheet+原生 Part 特征+undo/redo）+ 图纸/BOM/干涉/公差链 + manifest；工具 45→47、能力 57→59（version 1.9）；文档 `CADRECODE_C_ROUTE_DEPLOY.md`、`V3.9.0_C路线与缺口补齐实测报告.md`；全量 197 passed / 1 failed（SW 未启动） |
| [3.8.0 生成式候选与四段门禁](#380-生成式候选与四段门禁--2026-12-27) | 2026-12-27 | 登记并核验 CAD-Recode / UniCAD-MLLM / VGGT-CAD / VGGT（本机无 CUDA、CadQuery/OCP 冲突、权重未缓存 → `UPSTREAM_UNAVAILABLE`）；落地 `cadcmd/1` 受控候选 DSL 与有界修复（40 组损坏样本 85.0%→0.0%）、四段式强制门禁 `gated_pipeline`（skip/auto 拒绝、OCP+独立 STEP 复测、视觉判官、人工四项清单）；工具 42→45、能力 54→57（version 1.8）；实测报告 `V3.8.0_生成式候选与四段门禁实测报告.md` |
| [3.7.0 P1 视觉闭环](#370-p1-视觉闭环--2026-12-27) | 2026-12-27 | 补 P1 三项：独立视觉判官 `visual_judge`（门板/窗/轮廓/STEP 投影 IoU + 差异热图 + 阻断门）、标尺与相机标定 `photo_scale`（无标尺强制「仅比例模型，待标定」、棋盘格内参/PnP/本质矩阵）、公开基准 `benchmark_run`（6 样本、几何/视觉/可编辑性三组指标、门禁准确率 1.0000）；修复 OCP STEP 网格化忽略面 `TopLoc_Location` 导致的投影镜像/错位；工具 39→42、能力 51→54（version 1.7）；实测报告 `V3.7.0_P1闭环实测报告.md` |
| [3.6.0 第一梯队硬门槛](#360-第一梯队硬门槛--2026-12-27) | 2026-12-27 | 直接搬运 FreeCAD 1.1.0 + svglib + ezdxf + reportlab，补跨平台无头内核 `fc_runtime_status`、真参数化特征树 `fc_param_tree`（`.FCStd` + 30 表达式 + UndoMode=1 + 重开重算）、TechDraw 四视图工程图 `fc_drawing`（DXF/SVG/PDF + BOM + 干涉）、证据门禁 `tier1_gate`；工具 35→39、能力 47→51（version 1.6）；三平台 CI 配置落地；实测报告 `V3.6.0_第一梯队硬门槛实测报告.md` |
| [3.5.0 开源补足](#350-开源补足--2026-12-26) | 2026-12-26 | 直接搬运 build123d/OCP/OpenCV/three.js/trimesh 补 6 条不足：新增无头参数化建模 `oss_build`（4 拓扑 + 384 真实冲孔）、系列派生 `oss_series`、照片量取 `oss_photo`、自包含 Web 预览 `oss_preview`；工具 31→35、能力 43→47（verified 14 / pilot 23 / blocked 6），160 passed；实测报告 `V3.5.0_开源补足实测报告.md` |
| [3.4.0 补全](#340-补全--2026-12-26) | 2026-12-26 | 把 V3.4.0 保留 blocked 的 3 项接入并真机实测：钣金自动建模 `sheetmetal_build`（基体法兰 + 边线法兰 + 平板型式）、焊件自动建模 `weldment_build`（矩形草图 + 焊件文件夹 + `.sldlfp` 结构构件）、Motion 运动算例 `motion_sim`（装配体副本：引力 + 恒速旋转/直线马达 → 计算 → 判结果有效性）；工具 28→31，能力矩阵 40→43 项（pilot 14→20 / blocked 9→6，`version: 1.4`），148 passed；真机 17642.48 mm³（2/2）、80220.91 mm³ 4 实体、4/4 仿真结果有效 |
| [3.4.0](#340--2026-12-26) | 2026-12-26 | 真机盘点里「已安装未调用 / 设计没用上」的 SolidWorks 原生功能接入：特征建模总线 `cad_build`、零件导出 `sw_export`（装配体拒绝自动导）、图纸副本补标 `drawing_annotate`、装配体副本爆炸 `assembly_op`、插件盘点 `sw_addins`；3 项 blocked 升 pilot（`model.general_topology`/`drawing.gdt_auto_annotate`/`assembly.exploded_view`），新增 5 项 blocked 如实保留；工具 23→28，能力矩阵 30→40 项，140 passed；真机 SolidWorks 2023 实跑 8/8、2/2、3/3、导出、补标、爆炸 0→1、插件 20/1（钣金/焊件/运动算例由同版补全接入，见上条） |
| [3.3.0](#330--2026-12-26) | 2026-12-26 | 评估里「只借思路、不接代码」的 3 项按建议落地：CADSmith→实体数值硬校验 `solid_metrics`（视觉评判前的数值门）；Multi-Agent-CAD→五角色评审链 `role_review`（规划/几何/实现/修复/独立评判 + 可审计中间产物 + 修复历史）；SOMA→只留功能路线图文档（GPL 不拷代码）；工具 21→23，能力矩阵 28→30 项，129 passed；同日真机 SolidWorks 2023 全链路验证，修复 `drawing_edit` 在 0 层导出图上的标题栏内容保护 |
| [3.2.0](#320--2026-12-26) | 2026-12-26 | 第二梯队 4 个开源项目接入：ISO 286 配合查表 `fits_check` / 尺寸链蒙特卡洛+灵敏度 / 隔离 venv 真 STEP 复测 `step_verify` / 交付契约复测 `contract_verify`（fail-closed，接风险分与交付判定）/ DXF 改图守卫 `drawing_edit`；工具 17→21，能力矩阵 24→28 项，117 passed |
| [3.1.0](#310--2026-12-26) | 2026-12-26 | 可信交付层：能力矩阵 24 项 / 统一状态词表+Trace / 新鲜度门禁+artifacts 清单 / 0–100 风险分 / 图纸追加 4 项检查 / 知识库 SHA256 溯源+人工审核 / 尺寸链 / 审批审计链 / 43 可靠性场景 |
| [3.0.0](#300--2026-12-25) | 2026-12-25 | 粮仓节点板 φ18 通孔实建（96 孔）+ 柱间支撑复核计算书（7 项校核），VERIFY_V30 76 项 PASS |
| [2.9.0](#290--2026-12-25) | 2026-12-25 | 粮仓柱间支撑按市场对标重做：每跨 2 道横撑 + 1 根斜撑、32 块 t12 竖放节点板插板式、96 套 M16×110，864 实体 / 11820.576 kg |
| [2.8.0](#280--2026-12-25) | 2026-12-25 | 粮仓全量整改（P0 结构→P1 装配→P2 图纸→P3 重量）：环梁空心环箱、檐口对夹法兰、检修门真开洞，704 实体 / 11649.002 kg，5 张 A1 图审图 0 越界 / 0 文字问题 |
| [2.7.0](#270--2026-12-25) | 2026-12-25 | 粮仓锥斗/短管法兰螺栓：4 片法兰环 + 64 套 M16，795 实体 / 16551.2 kg |
| [2.6.0](#260--2026-12-25) | 2026-12-25 | 粮仓螺栓可拆装版：顶盖爬梯、护栏、方管斜撑、200 套 M16，663 实体 / 16014.0 kg |
| [2.5.0](#250--2026-12-24) | 2026-12-24 | 装配式镀锌波纹钢板锥底粮仓参数化自动建模：φ5000×H30000、8 根方管支腿，135 实体 / 1.8883 m³ / 14823.1 kg，出下料清单与展开图 DXF |
| [2.4.0](#240--2026-12-24) | 2026-12-24 | 国标钣金展开重做：天圆地方（方变圆）+ 裤形 Y 字三通，三维与展开同源同一三角网 |
| [2.3.0](#230--2026-12-24) | 2026-12-24 | 四项 MIT 开源能力搬运：Nestbolt 套料、ezdxf 几何体检、早绑定+中英文基准面、STA COM Worker |
| [2.2.0](#220--2026-12-24) | 2026-12-24 | 钣金 / 焊件模块接入：只读识别 + SM-01~05 / W-01~05 带教卡 + 面板 + 智能体 + DFM 工艺阈值 |
| [2.1.2](#212--2026-12-24) | 2026-12-24 | 修复草图圆角属性页进行中面板给错建议并出错误采纳按钮（S-07）；面板轮询防雪崩 + 缓存自适应 |
| [2.1.1](#211--2026-12-24) | 2026-12-24 | 修复 SolidWorks 重启后面板不随动：COM 连接探活丢弃重连 + 采集重试，单次采集 3.3 s → 1.9 s |
| [2.1.0](#210--2026-12-24) | 2026-12-24 | 自建智能体：12 个工具 + 离线路由 + OpenAI 兼容工具循环 + 交互 CLI + MCP stdio 服务 |
| [2.0.0](#200--2026-12-24) | 2026-12-24 | V2 流水线补全：工程图自动带尺寸、gb_steel 材质写入、基准面配合 + 真实干涉检查、LLM 确认闭环 |
| [1.0.0](#100--2026-12-24) | 2026-12-24 | 首个正式打包版本：V1 面板基线（只读状态/建议卡/白名单采纳/交图体检/T3/T4/交付门禁/权限分级/真机验收/GD&T/DFM/自启与 TaskPane） |

---

## [4.3.0 产品化与可复现性修复] — 2026-12-31

外部评审结论「工程规范强、产品化与可复现弱」的逐项处置台账见 `docs/GAP_REGISTER.md`。本轮把代码侧能修的全部落地，外部事实（采用度、现场样本、人工审核、商业许可、workflow 授权、法务复核）如实保留。

- **归档与文档**：`git mv` 归档 42 个一次性脚本/客户项目链路/历史报告到 `examples/grain_silo/`、`archive/scripts/`、`archive/reports/`、`docs/`；根目录入库文件 68→27（`sample_state.json` 因 3 个测试依赖保留）；新增 `archive/README.md`、`examples/grain_silo/README.md`。根目录 `README.md` 重写为定位/安装/快速上手/架构/能力边界/证据索引，旧 161k 流水账保留 `archive/README_v42_detail.md`；新增 `README_EN.md`、`docs/ARCHITECTURE.md`、`CONTRIBUTING.md`、`SECURITY.md`、`RELEASE.md`、`.github/ISSUE_TEMPLATE/*`、`.github/PULL_REQUEST_TEMPLATE.md`。
- **可安装性**：新增 `pyproject.toml`（editable install + `core/cad/dev/all` extras + console scripts）、`cli.py`（`doctor/version/panel/mcp/selftest`）、`.env.example`、`examples/quickstart.py`（`--mock` / `--sw` 双模式均实跑）；实测 `pip install -e .` 与 `swcopilot-doctor` PASS（SolidWorks 31.1.0 在线、ODA/CalculiX 如实报缺失）。
- **可复现性**：6 份真机/CI 日志脱敏入库 `evidence/v4.2.0/` + `MANIFEST.json` SHA256；`docs/EVIDENCE.md` 列复现命令；6 条 V4.2 verified 能力 evidence 改为仓库相对路径；新增 `evidence/verify.py`（清单/版本/契约/离线测试）与 `tests/test_v60_adversarial_oracles.py` 11 项独立预言机测试（解析几何/OCP 体积、受保护实体攻击、40 组畸形计划 fuzz、NaN/零方差样本、审计篡改、11 项受限许可 fail-closed、证据 SHA256、知识审阅包署名校验）。对抗测试暴露并修复 `pipeline/measured_samples.py::validate_samples` 对直接传入 NaN/±inf/非正数值未拒绝的缺口。
- **合规与审核**：实测依赖元数据发现 `PyMuPDF` 为 AGPL-3.0/Artifex 双许可且全库 0 import，已从 `pyproject.toml [cad]` 移除（两份 CI 工作流当时仍有安装项，已于当日稍后 `workflow` scope 就绪后全部删除并推送，见下方补推小节）；新增 `docs/LICENSE_AUDIT.md` 与 `tools/license_audit.py`（15 包元数据白名单 + 11 项受限 fail-closed，记录 `svglib` LGPLv3 条件义务）；`pipeline/knowledge_review.py` 新增 `make_packet` / `import_decisions`（离线审阅工作单 + CSV 决策表，未署名/指纹过期拒绝，具名后逐条走 provenance 自动备份）。
- **发布治理**：`tools/version_check.py` 单源版本一致性门禁；`VERSION`/pyproject/能力矩阵/`agent_mcp`/`gated_pipeline` 同步 4.3.0；GitHub 仓库补 description 与 11 个 topics。
- **测试与边界**：全量 `302 passed`（291 + 11 对抗测试）；`evidence/verify.py`、`tools/version_check.py`、`tools/license_audit.py` 全 PASS；远端提交 `4d7ed1e` 触发 Actions run `52911019480`（macOS 首次 runner 15m 超时，`gh run rerun --failed` 后 5m37s 通过），三平台全绿。仍保留：0 stars/0 forks、SW 仅 2023 真机、CI 仅 6 项可移植门禁、`.github/workflows/ci.yml` 当时未推（当日稍后已补推，见下方小节）、现场 ≥30 条实测样本与 83 条知识人工审核、ODA/PLM 外部依赖及商用前法务复核。

### 可复现性回归修复（2026-12-31 追加，提交 `07ec319`）

外部评审把仓库克隆到干净 venv 严格按 README 复现，暴露 4 项问题，已全部修复并复验：
- **依赖上界**：`pyproject.toml` 锁 `build123d>=0.13,<0.14` 与 `cadquery-ocp>=7.9,<8.1`（0.15 绑定 nanocct 与 OCP 8.x 不兼容，导致 50 项失败）；`dev` extra 补齐全量离线测试几何依赖；新增 `gpu = ["torch>=2.2"]`；README/EN 与 `docs/EVIDENCE.md` 修正「仅 `[dev]` 不需要 `[cad]`」的错误表述与过时 291 数字。
- **证据清单**：`.gitignore` 放行 `!evidence/**/*.log` 并 `git add -f` 补入 4 份真机日志；新增 `.gitattributes`（`evidence/** text eol=lf`），`evidence/verify.py` 与 `tests/test_v60` 按 LF 归一化计算 SHA256（根因：Windows `core.autocrlf=true` 让 checkout 变 CRLF，两份 `.txt` 归一化后原本即匹配）；`ci_cross_platform.txt` 更新为真实全绿 run `52913683355` 并重算 `MANIFEST.json` 6 项哈希。
- **残留测试**：`test_v46` 裸 `import torch` 改 `pytest.importorskip("torch")`；`test_v37` 的 `SKIP_ASSETS` 补检 `_v36_verify/param` 目录。
- **CI 合规与门禁**：`tier1_cross_platform.yml` 删除 `pymupdf`，安装改 `pip install -e ".[dev]"`，新增 `evidence/verify.py` 与 `test_v60` 证据清单检查；本地 `ci.yml` 同步清理（当时远端仍缺 `workflow` scope，见下方补推小节）。
- **复验**：评审克隆全量 302 收集 / **279 passed / 23 skipped / 0 failed**（EXIT=0，748.9 s），`evidence/verify.py` `ok=true`；新提交触发 Actions run `52925202760` 三平台全绿。详细报告 `D:\deliverables\solidworks-copilot补齐\2026-12-31\V4.3_可复现性回归修复报告_20261231.md`。

### `ci.yml` 补推与 CI 门禁修复（2026-12-31 追加，提交 `a422e5a`）

`gh auth status` 确认 token scopes 已含 `workflow`；远端此前只有 `tier1_cross_platform.yml`，`ci.yml` 被 `.git/info/exclude` 排除且从未入库。本轮解除排除、纳入版本控制并推送：
- 远端 `ci.yml` 正式上线，安装命令不含 `pymupdf`，锁定 `cadquery-ocp==8.0.1.2.0` / `build123d==0.13.0`，并新增 `evidence/verify.py` 与 `test_v60` 证据清单检查。
- 首次上线真跑（run `52939996012`）在 ubuntu/macos 的 `portable-suite` 暴露 5 个未列入忽略清单的 FreeCAD 依赖测试文件（`v44/v48/v49/v51/v53`），`docker-isolation` 作业成功；补入忽略清单后重新推送复验。提交 `c6ffd85` 触发 run `52941508707`（`ci.yml`：ubuntu/macos portable-suite + docker-isolation 全 success）与 run `52941508669`（`tier1_cross_platform.yml`：三平台 v36-gate 全 success），无 `pymupdf` 安装项。

### macOS portable-suite 排查与单源命令（2026-12-31 追加）

- **实证**：CI `macos-latest`（macos-26-arm64 / Python 3.12.10 arm64）的 `portable-suite` 在 run `52941508707`、`52943978539` 均 success（含 8 项 `--ignore` 与 `SWCOPILOT_STEP_PYTHON` 隔离 venv）。本机跑不了的根因是复现条件与 CI 不一致：README/`docs/EVIDENCE.md` 此前只给 `python -m pytest -q`（全量，含 8 个强依赖 FreeCAD 1.1 无头运行时的文件，macOS 无 FreeCAD 时报 `FREECAD_RUNTIME_MISSING`），且未写 SimpleCADAPI 隔离 venv 与 macOS 平台前提。
- **平台前提**：`simplecadapi==2.3.0.post1` 与 `torch==2.14.1` 的 macOS wheel 仅 `macosx_14_0_arm64`（Apple Silicon + macOS 14+，cp310–cp313），Intel Mac 或 macOS <14 无预编译 wheel。
- **单源命令**：`cli.py` 新增 `PORTABLE_IGNORE` 与 `swcopilot portable-suite`（`--info` 输出忽略清单与 STEP 后端诊断，额外参数透传 pytest）；`ci.yml` 改为调用 `python -m cli portable-suite`，README/EN 与 `docs/EVIDENCE.md` 同步补齐 macOS 复现步骤。顺带修正 `cli.py::CAD_MODULES` 中已移除的 `fitz` 为 `svgelements`。

## [4.2.0 五维未达标清单逐项补全] — 2026-12-30

- **新增（建模与导出，维度4）**：`pipeline/sw_build.py` `FEATURE_TYPES` 10→14：`polygon`（`ISketchManager.CreatePolygon`）、`slot`（`CreateSketchSlot`）、`circular_pattern`（`FeatureCircularPattern4`，Spacing 为总张角弧度；种子 mark 4、轴边 mark 1；圆边无顶点时用 `ICurve.CircleParams` 定位轴）、`move_copy_body`（`InsertMoveCopyBody2`，实体用 `AddSelectionListObject`）。新增 `pipeline/sw_assembly_step.py`（逐零件 `SaveAs3` + `Transform2.ArrayData` + OCP `BRepBuilderAPI_Transform`/`TopoDS_Compound` + AP214 + `BRepGProp` 体积比对；`auto_release_allowed=False`），`sw_export` 对 `.SLDASM + step/stp` 路由到装配合并（IGES/STL 仍 `ASSEMBLY_EXPORT_REFUSED`）。`pipeline/drawing_edit.py` `OPS` 4→12（新增 text/line/circle/arc/polyline/centerline/center_mark/linear_dim/move/rotate/copy/delete）；新增 `pipeline/dwg_edit.py`（ODA File Converter，缺失返回 `DWG_CONVERTER_MISSING`）。
- **新增（输入与生成式，维度5）**：`pipeline/b123d_to_sw.py`（`plan_to_b123d_code` / `dual_build`：同一 `sw_build` 计划分别产出 SW 原生 `.SLDPRT` 与 build123d→STEP，并按体积 rel ≤0.5% 与包围盒差 ≤0.2 mm 比对）；`pipeline/gen_planner.py`（4 模板 flange/bushing/hex_nut/slot_plate + 参数解析 + 可选 LLM 规划 + 证据包 `pending_human_release` → `approve_release`，`auto_release_allowed=False`）。
- **新增（工艺实测与审核，维度6）**：`pipeline/measured_samples.py`（≥30 条门禁、Cp/Cpk/Ppk ddof=1、重复 sample_id 拒绝、状态仅 `awaiting_measured_samples` / `measured_samples_applied`、CLI `eval`/`import`）；`pipeline/knowledge_review.py`（summary/todo/approve/check，逐条走 `knowledge/provenance.py approve`，无 `--by` 拒批）。
- **新增（企业与开放求解器，维度7）**：`pipeline/enterprise.py`（SQLite 多租户、viewer/editor/approver/admin RBAC、token 只存 SHA256、哈希链审计 `verify_audit_chain`）；`pipeline/plm_adapter.py`（`LocalVault` 检入检出/审批禁自审批/历史 + `RestPlmBackend` 缺配置返回 `PLM_NOT_CONFIGURED`）；`pipeline/cae_open.py`（CalculiX `ccx` 子进程隔离、`.dat` 解析、GPL 边界声明）。
- **真机/实跑证据**（`E:/sw_gap_probe/_v42_five_dims/`）：`_run.log` — polygon 10392.3 mm³、slot 2902.65 mm³、circular_pattern 47249.55 mm³、move_copy_body 6283.19 mm³ 均与解析一致；`_asmstep.log` — 3 实例装配 → 61697 字节、4 OCP solids、SW 19578.1 = OCP 19578.1 mm³；`_dual.log` — flange 47249.55 vs 47249.5535、plate 45500.73 vs 45500.731（rel 0.0000%）；`_gen_final.log` — `圆法兰 od=120 t=12 id=50 6个Φ9孔` 特征树 4 项、体积 107574.42 mm³ 精确、证据包 released；drawing_edit 12 op 落盘回读、36/12 条实测样本两态、83 条知识审核状态与 sha_check 均见离线实跑输出；本机无 ODA File Converter、无 ccx，对应路径如实返回 `DWG_CONVERTER_MISSING` / 不可用。
- **变更**：`VERSION` 4.2.0；`pipeline/agent_mcp.py` `SERVER_VERSION` 4.2.0；`pipeline/gated_pipeline.py` version 4.2.0；`capabilities.yaml/.json` version 4.2.0，entries 74→87（新增 13 条 `kind: capability`：6 条 verified + 7 条 stable），counts = total 87 / verified 63 / stable 22 / pilot 0 / blocked 2，工具仍 57；`capabilities.render_text` 修正为仅 `level == blocked` 条目进「明确不支持」，非 blocked 能力条目单列一节。
- **测试与验收**：新增 `tests/test_v59_five_dim_closure.py` 15 项（新 op 校验、sw_export 装配路由、drawing_edit 12 op、DWG fail-closed、b123d 双后端 mock/codegen、gen 模板与人工放行、measured_samples 三态、knowledge_review、enterprise RBAC/篡改、PLM vault/REST、cae_open）；同步 8 个既有测试文件版本号/能力计数断言；子集回归 `test_v59 + test_v31/v33/v34/v35/v36/v37/v38/v57` 共 **93 passed**（241.06 s，日志 `_subset_test.log`）；全量回归 **291 passed**（615.15 s，基线 276）。既有 3 处按新能力更新断言：`test_v34_sw_full` 装配 `.SLDASM+step` 改为受控合并（IGES/STL 仍拒绝，mock 走新路由）；`test_v32_open_adapters` 的 `rotate_entity` 改为受保护实体仍先 `PROTECTED_LAYER`，并以白名单外 `mirror_entity` 验 `UNSUPPORTED_OP`；`sw_export` 的 `CAPABILITY_GAP` 文案改为仅 IGES/STL 未接入、替代路径指向 STEP 合并。
- **推送与 CI**：V4.2.0 已推送远端 `main`（`ce4e138..9089a22`，2 个提交：`d870296` 功能、`9089a22` 测试与文档）；push 触发的 `Tier1 cross-platform headless gate` run `52765051579` 三平台全绿（windows-latest 2m36s / ubuntu-latest 1m25s / macos-latest 7m22s，各 6 项）。`gh` token 仍缺 `workflow` scope，`.github/workflows/ci.yml` 仍未推。
- **已知边界（不伪称解决）**：装配 STEP 为扁平几何无层级/配合/PMI；DWG 需客户自装 ODA File Converter；`addin.licensed_modules`、`drawing.dimxpert_center_symbols` 仍 blocked；筒身 ≥30 条现场实测样本与 83 条知识人工审核仍需真实数据/人工完成；企业能力为可选单机 SQLite 模块，REST PLM 需客户配置；仍仅 SW2023 真机，`gh` token 缺 `workflow` scope 使 `.github/workflows/ci.yml` 未推，仓库 0 stars/0 forks 属外部真实采用度。

## [4.1.1 GitHub Actions 三平台真跑转绿] — 2026-12-30

- **修复**：`pipeline/fc_runtime.py` 从 `FREECAD_HOME` 派生 Linux/macOS 无头环境（`PYTHONPATH=<home>/lib:<home>/Mod:<home>/bin`、`LD_LIBRARY_PATH`/`DYLD_LIBRARY_PATH=<home>/lib`）并注入探测与 worker 子进程；新增 `subprocess_env()`；CLI 探测失败退出码非 0。`pipeline/step_verify.py` 的 `backend_python()` 在无隔离 venv 且当前解释器可 `import OCP` 时回退 `sys.executable`；`pipeline/_step_worker.py` 新增 OCP 直连 STEP 检查（兼容 OCP 7.x/8.x：`TopTools_IndexedMapOfShape` / `collections.IndexedMap_TopoDS_Shape_*`、`TopoDS.*_s` / `TopoDS.Face()`、`Bnd_Box.Get()` / `CornerMin/CornerMax`）。`pipeline/fc_param.py` 不再无条件覆盖 `text`（失败原因保留并拼接摘要），STEP 复测异常同步置 `ok=False`。`tests/test_v36_tier1_gate.py::test_v36_fcstd_reopen_recompute` 改用 `fc_runtime.subprocess_env(info)`。
- **真跑证据**：GitHub Actions `Tier1 cross-platform headless gate` run `52703096034`（commit `9789019`）：windows-latest ✓ 2m53s、macos-latest ✓ 6m26s、ubuntu-latest ✓ 1m32s，三平台各 6/6 通过；前一轮 run `52700538429`（commit `310ac0d`）windows-latest 已 ✓、ubuntu/macos 各 1 failed 5 passed 且失败项已在本轮修复。WSL 同一 STEP 对比：OCP 直连与 SimpleCADAPI 输出一致（4 solids / 22 面 / 42 唯一边 / 28 顶点 / 840000.0 mm³ / 163920.0 mm²）。本机回归：Windows `tests/test_v36_tier1_gate.py` 6 passed、`test_v32/test_v33` 合并 32 passed；WSL 全量 `245 passed, 31 skipped`（267.60 s）。
- **版本**：`VERSION` 4.1.0→4.1.1、`pipeline/agent_mcp.py` `SERVER_VERSION` 4.1.1、`capabilities.json`/`capabilities.yaml` version 4.1.1（能力 74 项、工具 57 不变）。
- **已知边界（不伪称解决）**：`.github/workflows/ci.yml` 仍因 `gh` OAuth token 缺 `workflow` scope 不能推送；`addin.licensed_modules`/`drawing.dimxpert_center_symbols` 保持 blocked；筒身 ≥30 条实测样本缺失；单机单用户无企业多租户审计。

## [4.1.0 六类已知问题收口与商用禁止授权门禁] — 2026-12-30

- **新增**：`pipeline/sw_derived_views.py`（SW2023 派生视图）、`pipeline/sw_license_gate.py`（商用许可审计 11 项受限对象，fail-closed）、`benchmarks/run_pilot_calibration.py`（35 项 pilot 逐项 L1+L2 校准）、`tests/test_v58_v41_closure.py`、`_v41_verify/v41_native_verify.json`、`v41_derived_verify.json`、`v41_vlm_calibration.json`。
- **变更**：`pipeline/sw_native_ext.py` 新增 `draft_native`/`rib_draft_native`，修正侧面选择 `Select2(True, 2)` 与 `SaveAs3` 文件存在性判定；`pipeline/agent.py` 注册 `sw_derived_view`/`license_check`（工具 55→57）；`pipeline/vlm_review.py` 增确定性误报过滤与多视图共识；`pipeline/sandbox_exec.py` 自动对接 WSL Docker 并转换 `-v` 路径；`capabilities.yaml`/`.json` 升级 4.1.0/schema 2.1（74 项：verified 57 / stable 15 / pilot 0 / blocked 2）；`VERSION`/`agent_mcp.SERVER_VERSION`/`gated_pipeline` → 4.1.0，历史测试等级与计数断言同步。
- **真机与实测**：拔模 200000.0→207080.739 mm³、冷重开 Draft 特征持久化；带拔模筋 200000.0→205878.727 mm³、冷重开 `draft_enabled=True / 5.0° / 30.0 mm`；派生视图剖视/局部/向视冷重开 `IView.Type=2/3/5` 全匹配；VLM 三视图 `ok=true / high=0 / defects=[]`；WSL Docker 容器隔离 `55460.399 mm³`。
- **已知边界（不伪称解决）**：`addin.licensed_modules` 与 `drawing.dimxpert_center_symbols` 保持 `CAPABILITY_GAP`；筒身 ±8 mm 实测样本 ≥30 条缺失，`awaiting_measured_samples` 保持；GitHub OAuth 缺 `workflow` scope，CI workflow 未推、Actions 未真跑；无真 macOS/裸 Linux 与企业多租户审计；所有 CC-BY-NC/未核验权重与商业插件在商用模式下 fail-closed 拦截，须另行取得授权。

## [4.0.0 五项硬差距补齐与 SW2023 原生特征直连] — 2026-12-29

- **新增**：`pipeline/_b123d_exec_worker.py`（AST 白名单仅 `build123d`/`math`，`RESULT_JSON:` 前缀绕开 OCCT stdout 污染）、`pipeline/b123d_route.py`（代码→OCP 内核+STEP 独立复测+数值门→视觉复核→人工确认四段门禁）、`pipeline/vlm_review.py`（本地 ollama `qwen2.5vl:3b`，数值门前置、短英文 JSON schema、结构化 findings + 差异热图、高严重度 fail-closed）、`pipeline/sw_native_ext.py`（`hole_wizard` / `threaded_hole` / `native_features`）、`capabilities.verify_contract()`、`tests/test_v57_v40_gap_closure.py`。
- **变更**：`pipeline/agent.py` 注册 4 个新工具（51→55）；`capabilities.yaml`/`.json` 升级 `4.0.0` / schema `2.0`，补 `verified_versions`、`backend_catalog`、`three_layer_validation`、`portfolio_origin`；`model.hole_wizard` 与 `review.visual_llm`→verified，`model.sweep_loft_rib_draft` 拆为 `model.sweep_loft`(verified) + `model.rib_draft`(blocked)；按契约把 9 项仅 L1 单测证据的历史 verified 降为 stable；`VERSION`/`agent_mcp.SERVER_VERSION`/`gated_pipeline`→4.0.0 并同步旧测试断言。
- **测试与验收**：`_b123d_bench_full.log` raw_compiled 5/5、raw_hit_rate 1.0、四段门禁 5/5 `pending_human_confirmation`；`_vlm_verify` 数值门 passed、3 视图 JSON 返回、误报由高严重度门阻断；`_sw_native_ext_verify/SW2023_原生扩展实机验证.json` SW rev 31.1.0、8 项操作 + 8 个零件冷重开全过、副本源 SHA 不变；`capabilities.validate()` 与 `verify_contract()` 均 `ok=True`。
- **已知边界**：`model.rib_draft`（InsertRib2/DraftBody2 在 SW2023 早绑定 COM 未持久化）、`drawing.view_derived`（派生视图探针未跑通）、`addin.licensed_modules`（商业求解器许可）保持 blocked；VLM 3B 量化模型有误报，不自动放行；开源发布远端建仓与 push 属对外动作，待单独确认账户与仓库名。

## [3.18.0 草图轮廓确定性修复层与真实 GPU 命中率复测] — 2026-12-28

**新增**
- `pipeline/sketch_repair.py`（确定性草图轮廓修复，仅 `sketch_kernel.make_face` 首次构造失败后启用，原错误照旧抛出）：
  - 弧退化：共线三点弧→直线（`collinear_arc_to_line`）/非投影段拆分（`collinear_arc_split_to_lines`）、零长边丢弃（`zero_line_dropped`）、退化弧清掉（`degenerate_arc_dropped/degenerate_arc_to_line`）；
  - 折线清理：相邻同向共线合并（`collinear_merge`）、原路折返尖刺删除/部分折返（`backtrack_merged`），环尾-环首同样处理，迭代至稳定（上限 `MAX_PASSES=16`）；
  - 自交平面化：弧按弓高 ≤0.05 mm 离散 → shapely `make_valid` → 取最大有效多边形（外环+内孔还原），动作串记 `parts/kept_area/dropped_area/holes`；带洞面域无效时 `_resolve_region` 整体平面化兜底（`hole_region_resolved`）。
- `benchmarks/run_sketch_repair_eval.py`：对源码集合分别以 raw（关修复）/repaired（开修复）translate，可选 `--compile` 走 build123d 编译+STEP 复检，输出三档命中率（不混算）。
- 测试：`tests/test_v56_sketch_repair.py` 5 项（共线弧退化、自交保最大块、带符号绕向零修复、开关 fail-closed、真实 V3.15/V3.17 夹具 raw 0/5→repaired 5/5 且可编译）。

**变更**
- `pipeline/sketch_kernel.py`：`_loop_signed_area`（弧采样带符号面积）；`_make_face_raw` 内孔绕向改按带符号面积判定（布尔还原环 Orientation 恒 FORWARD 不可靠，曾致多孔面假无效）；`set_repair_enabled()` 对照开关；`_REPAIR_EVENTS`/`repair_log()` 透传修复动作。
- `pipeline/cadquery_sketch_translator.py`：translate 成功结果透传 `repaired`/`sketch_repairs`；`moveTo` 改为相对 push 偏移。
- `tools/cadrecode/measure_hit_rate.py`：行记 `repaired`/`repair_actions`；报告增 `raw_translate_hits`/`repaired_translate_hits`/`raw_translate_hit_rate`/`repaired_only_rate`/`compile_checked`/`compile_hits`/`compile_hit_rate`。
- `capabilities.yaml`/`.json` version 2.5→**2.6**（63 项计数不变：pilot 35 / blocked 5），`cadquery_translate` evidence/limitation 改写；`VERSION`/`agent_mcp.SERVER_VERSION`/`gated_pipeline` → 3.18.0。
- `requirements.txt` 新增 `shapely>=2.0`（自交轮廓平面化；缺库时该项自动跳过只做纯几何规则——WSL 环境首跑即因缺 shapely 暴露 5 failed，`pip install shapely` 2.2.0 后 15 passed 并全量重跑通过）。
- `tests/test_v48_sketch_translator.py` 两项真实夹具断言、`tests/test_v46_gpu_measure_contract.py` 口径断言随行为更新；其余测试版本/能力版本断言同步 3.18.0/2.6。

**实测（RTX 2080 / CAD-Recode v1.5 / is_neural_inference=true / 1536 token）**
- 固定 5 样本（`measure_hit_rate --compile-check`，117.17 s）：raw **0/5** → repaired **5/5** → compile **5/5**；动作 8 条（collinear_arc_to_line ×5、self_intersection_resolved ×3），丢弃面积已记账。
- 输入侧重采样 4 种子（101/202/303/404）×5 件 = 20 条独立点云：raw **6/20** → repaired **15/20** → compile **15/20**；5 条仍拒（4 几何：共线弧/零长边/面无效；1 语法截断）。固定种子 5 条与 V3.15 夹具逐字节相同（贪心解码确定性）。
- 双端全量：见 `2026-12-28_草图修复层与GPU命中率复测` 报告 §5。

**已知边界**
- 修复是确定性几何整形、非无损：丢弃碎片面积如实记录（drum_screen 707.71+138.92、bracket_plate 17.84、box_flange 73.19、csg_block_hole 19.06 mm²），repaired 不等于「模型输出合法」，仍须编译校验/视觉判官/人工确认。
- 仅构造失败才触发，不放松 AST 白名单、不执行模型代码；修不了的仍 fail-closed（重采样 5/20）。
- 重采样只换输入点云采样种子（非模型权重变化）；样本为 5 个基准件，与官方 DeepCAD/Fusion360 评测分布不同。
- 权重 CC-BY-NC-4.0 非商用约束不变。

## [3.17.0 高级/机械配合与子装配 + 过程能力标定] — 2026-12-27

**新增**
- `assembly_delivery`（`pipeline/_fc_assembly_worker.py` `solve_mates`、`pipeline/assembly_package.py` `_validate/_validate_subassemblies/build_assembly`、`pipeline/agent.py` schema）：
  - `width` 宽度：`_world_planes/_width_faces` 选「夹住 a 包围盒中心、min(面积) 最大、同分取间距最小」的平行面，b 沿法向居中，`offset_mm`/`axis` 可选。
  - `gear` 齿轮：`ratio` 或 `teeth_a/teeth_b`（默认外啮合反向），`angle_a`/`phase_deg`，两轮各自绕轴（`_pick_axis`）自转。
  - `rack` 齿条：`pitch_radius_mm` 或 `module_mm×teeth_pinion/2`，位移 = `sign`·r·θ，沿 `travel_axis`（轴对齐），`base_at` 可选基准位。
  - `cam` 凸轮：`profile`（[[deg,lift],…] 周期分段线性）或 `lift_mm`（简谐），从动件沿 `travel_axis` 位移 `offset_mm + lift(θ) − lift(0)`；`base_at`。
  - `slot` 槽：`slot:{start,end}`（a 局部坐标）+ `distance_mm`（clamp 到槽长），销轴 `axis_b` 对准槽法向（自动取 a 上最大垂直平面或 `normal`），可选 `flip`/`spin_deg`。
  - `hinge` 铰链：同轴心 + `angle_deg` + `limits_deg`（超限 `MATE_HINGE_LIMIT`）。
  - `subassemblies:[{name,parts,mates}]`：组内独立求解 → `Part.makeCompound` 刚体伪零件 → 父级求解 → 刚体变换复合展开到叶零件。
  - 旋转叠加统一为「基底朝向 `base_locked` ∘ 按序登记自转 `spins`」：同轴心 `spin_deg` 与 gear/rack/cam 转角可叠加、轮次迭代不累积；绝对角度配合（angle/fix(rot)）仍与其它来源冲突判 `MATE_CONFLICT`。
  - 求解后独立复核 `advanced_verify`：width 中心误差、gear 转角关系误差、rack/凸轮从动位移、slot 点到线距离/行内/垂直度、hinge twist；不过 → `MATE_ADVANCED_VERIFY_FAILED` / `MATE_HINGE_VERIFY_FAILED`。
  - `dof_analysis`：hinge 绕轴转动已约束（dof=0）；gear 记约束；rack/cam 从动件滑移轴与 slot 滑移+自转如实计入自由度。
- `tolerance_chain_check`：`capability` 块（每环 Cpk/来源、装配均值漂移+方差传播、正态近似良率/DPMO、σ 预算）；实测样本通道 `samples`/`process.samples` → `dist="measured"`（ddof=1，MC 从样本经验分布重抽样；<2 或方差 0 → needs_input）；`render_text` 输出能力行。
- `benchmarks/run_capability_calibration.py` + `benchmarks/tolerance_chains/capability_report.json` + `process_data/silo_shell_height_samples.template.csv`：4 条链能力核算 + 筒身 ±8 假设 what-if（Cpk 1.0/1.33/1.67 → σ 2.667/2.005/1.597，装配 σ 2.884/2.286/1.938）+ 实测样本替换通道。
- 测试：`tests/test_v53_advanced_mates.py`（6 项）、`tests/test_v54_capability_calibration.py`（4 项）。

**变更**
- `capabilities.yaml`/`.json` version 2.4→**2.5**：`assembly.advanced_mates` blocked→**pilot**（FreeCAD 侧确定性实现；SW 原生高级配合与柔性装配仍未接入），计数 verified 17 / stable 6 / pilot 35 / blocked 5；`assembly_delivery`、`tolerance_chain_check` 证据与 limitation 更新。
- `VERSION`/`agent_mcp.SERVER_VERSION`/`gated_pipeline` version → 3.17.0；相应测试断言同步（计数、版本、blocked 集合）。
- `benchmarks/run_tolerance_calibration.py` 只取含 `links` 的链夹具（不再误读报告 JSON）。

**已知边界**
- 高级配合是 FreeCAD 侧确定性运动学，不是 SolidWorks 原生配合：齿轮无齿形接触/侧隙，凸轮无力/弹簧，槽仅直线槽且按点落位，子装配为刚体（无柔性）。
- 过程能力：4 条链均无实测样本，Cpk 只是假设口径（均匀假设隐含 0.577）；筒身 ±8 mm 仍为假设，等待 `silo_shell_height_samples.csv` 实测数据。
- 未做：sweep_loft_rib_draft、hole_wizard、view_derived、licensed_modules、visual_llm 五项 blocked；35 项 pilot 逐项校准；GPU 命中率 0/5。

## [3.16.0 同轴心配合与尺寸链真实产品校准] — 2026-12-27

### 新增 / 变更
- 装配同轴心配合 `concentric`（`pipeline/_fc_assembly_worker.py`、`pipeline/assembly_package.py`、`pipeline/agent.py` schema）：
  圆柱面提取 `_cylinders()`（同轴同半径归组、侧面积排序）+ 轴线选择 `_pick_axis()`（`axis_a/axis_b` 可给 `"X"|"Y"|"Z"` 或 `{dir,origin}`，省略取最大圆柱面组）；
  自动旋转 `Rb_new = Q·Rb`（最小旋转，`flip` 反向）+ `spin_deg` 绕轴自转；平移使两轴线重合且 b 圆柱中点 = a 圆柱中点 + `offset_mm`；
  求解后用最终 placement 独立复核轴线距离与夹角（`MATE_CONCENTRIC_VERIFY_FAILED`）；无圆柱面 `MATE_NO_CYLINDER`、轴筛不到 `MATE_AXIS_NOT_FOUND`、输入非法 `MATE_BAD_AXIS` / `MATE_BAD_CONCENTRIC`；
  自由度 `dof_analysis` 对同轴件报 `free_rotation_axes=[绕轴]`、`constraints` 与 `dof_note`（轴向为确定性地中点对齐约定，非额外约束）；与同零件 `angle` 视为朝向冲突 `MATE_CONFLICT`。
- `tools` 不变（51）；`agent.tool_schemas()` 的 `assembly_delivery` 描述与 `mates` schema 同步说明 `concentric` 及参数。
- 能力矩阵 `capabilities.yaml` / `.json` version 2.3→2.4：`tolerance_chain_check` pilot→stable（真实产品校准完成）；`assembly_delivery`、`assembly.advanced_mates` limitation 同步；计数 verified 17 / stable 6 / pilot 34 / blocked 6（63 项）。
- 尺寸链真实产品校准：`benchmarks/tolerance_chains/`（`liangcang_v30_total_height.json`、`liangcang_v30_bolt_clearance.json`、`drum_screen_v2_center_height.json`、`drum_screen_v2_discharge_clearance.json`、`calibration_report.json`）+ `benchmarks/run_tolerance_calibration.py`（独立参考：2^n 角点穷举极值 / 解析 σ / 解析均值 / 设计基准核对）。
- 新增 `tests/test_v51_concentric_mate.py`（4 项）、`tests/test_v52_tolerance_calibration.py`（4 项）；5 个测试文件的版本断言 3.15.0→3.16.0，`test_v31_trust.py` 等级断言与 7 个测试文件的能力计数同步。

### 实测结果
- `concentric`：φ10×18 销轴入 φ12 孔 → 落位 (30,10,0)，轴线距离 0 / 夹角 0，干涉 0，销轴 dof=1（仅 rz 自由）；轴向沿 X 的销轴自动绕 −Y 转 90° 进 Z 向孔；`offset_mm=20` 落位 z=20、`spin_deg=90` 相位正确；过盈销 r7 被 `ASSEMBLY_INTERFERENCE` 拦住。
- 尺寸链：4/4 链全过。粮仓 V3.0 总高 11 环 = 30000（极值 ±12.6 mm、RSS 16.446、σ_MC 4.756 vs 解析 4.748）；M16 穿孔链 = 2.00~2.70 mm（RSS 0.5077、σ_MC 0.1464 vs 解析 0.1466、Cpk 0.799、超差 0）；滚筒筛 V2 中心高 430+500=930（±1.6）；排料净空 500−452=48 mm（极值 45.2~50.8，验收 ≥20 恒成立）。
- 详见 `V3.16.0_同轴配合与尺寸链真实产品校准实测报告.md`。

### 已知边界
- `concentric` 为 FreeCAD 侧确定性配合（非 SolidWorks 原生配合）；轴向位置是「中点对齐 + offset_mm」约定，机械上的沿轴滑移未建模为约束；绕轴相位只有 `spin_deg`，与 `angle` 不叠加；圆柱面按几何识别，锥面/球面无自动轴线；宽度/齿轮/齿条/凸轮/槽/铰链、子装配与柔性装配仍未接入（`assembly.advanced_mates` 保持 blocked）。
- 尺寸链校准验证的是算法在真实产品链上的正确性；公差值为标准表（GB/T 1800.2 / GB/T 1804-m / GB/T 3103.1）或报告声明的工程假设，**非实测工艺数据**，未标定过程能力 Cpk，不含焊接变形/热影响。

---

## [3.15.0 草图翻译器补强与 B/C 遗留处置] — 2026-12-27

### 新增 / 变更
- `pipeline/cadquery_sketch_translator.py`（纯 AST 白名单，绝不执行模型代码）：支持 CAD-Recode 真实输出形态 `Workplane('XY'/'ZX'/'YZ'/'YX'/'XZ'/'ZY', origin=...).sketch().segment().arc().close().push().circle().rect().assemble().reset().face().finalize().extrude().union().cut()`；按 CadQuery 2.6 真实语义区分 `Sketch.face(b, mode='a'/'s')`（2D 面域并/差，对照本机 `cadquery/sketch.py` 核实）与 `Workplane.face(selector)`（3D 选面）；输出 `ADD_SKETCH/CUT_SKETCH`（带 `regions`，兼容 `loops`）。
- `pipeline/sketch_kernel.py`：新增 `regions_from_ops()`（OCP `BRepAlgoAPI_Fuse/Cut/Common` 2D 面布尔 + 环还原 line/arc3/circle）、`extrude_regions()`（多面域拉伸融合）。
- `pipeline/cad_candidate.py`：`ADD_SKETCH/CUT_SKETCH` 校验/编译支持 `regions`；`pipeline/cadquery_translator.py`：`MAX_AST_NODES` 500→4000，检测 `.sketch(`/`.arc(` 路由到 Sketch 翻译器。
- `pipeline/shim_sketch.py` + `pipeline/_cq_shim.py`：沙箱垫片同步 2D `face_ops` 面布尔（`pending_regions`），与翻译支线共用 `sketch_kernel`；保留 V3.11 CSG trace 通道。
- `pipeline/candidate_fc.py`：草图面资产支持多 region 复合，`ADD_SKETCH/CUT_SKETCH` → FreeCAD `Part::Extrusion`（深度/方向表达式驱动，undo/redo 实测）。
- `pipeline/delivery_package.py`：`build_delivery` 标 `delivery_tier="L1_editable"`；新增 `build_delivery_from_step()` 标 `delivery_tier="L2_step_only"`、无特征树/图纸/BOM、`auto_release_allowed=False`。
- `pipeline/photo_pointcloud.py` + 工具 `photo_to_pointcloud`（pilot）：已标定正交视图 1/2 张 → 256×3 [-1,1]³ 点云 + `domain_shift_report`；无定标 `CALIBRATION_REQUIRED`；明确非 VGGT/SfM。
- `pipeline/engine_parity.py` + 工具 `engine_parity`（pilot）：翻译支线 vs 沙箱支线体积/包围盒相对差 ≤0.005，失败码 `PARITY_MISMATCH` 等。
- `pipeline/agent.py`：`tool_schemas()` 注入 `level` 字段并对 pilot/blocked 描述加 `[PILOT/未达生产可用，须人工确认]` / `[BLOCKED/当前不支持]` 前缀；`assembly_delivery` 增 `angle` 配合、`dof_analysis`、`instance_placements`、`tolerance_chain`。
- `pipeline/assembly_package.py` + `pipeline/_fc_assembly_worker.py`：新增单轴角度配合（`angle`/`fix(rot)`，冲突 fail-closed `MATE_CONFLICT`）、逐零件自由度报告、`qty>1` 显式实例偏移实体化（逐实例干涉/爆炸；默认 `qty_realization="bom_only"`）、可选装配尺寸链门禁（`ASSEMBLY_TOLERANCE_CHAIN_FAILED`）。
- `tools/cadrecode/measure_hit_rate.py`：`--max-new-tokens`、`--codes-out`、`--compile-check` 已接入复测。
- 能力矩阵 `capabilities.yaml` / `.json` version 2.2→2.3（63 项：verified 17 / stable 5 / pilot 35 / blocked 6）；VERSION 3.15.0。

### 测试与验收
- 新增 `tests/test_v48_sketch_translator.py`（7 项）、`tests/test_v49_assembly_deepening.py`（5 项）、`tests/test_v50_photo_pointcloud.py`（3 项）；真实输出夹具 `tests/fixtures/cadrecode_v315_full_outputs.json`（5 条完整输出）与 `cadrecode_v312_outputs.json`（5 条截断输出）。
- 真实 GPU 复测（RTX 2080，CAD-Recode v1.5，1536 token）：`is_neural_inference=true` 5/5、`http_ok=5`、源码 5/5 语法 OK；`translate_hit_rate=0.0`、`combined_rate=0.0`；失败全为模型输出自身几何非法（自交多边形 3 例、共线三点弧 2 例），双引擎同因拒绝。
- 详见 `V3.15.0_草图翻译器补强与BC遗留处置实测报告.md`。
- 双端全量回归（用例总数 239）：Windows **238 passed / 1 skipped / 0 failed**（510.88 s）；WSL2 **217 passed / 22 skipped / 0 failed**（189.33 s）。`tests/test_nesting.py` 的 2 个真调用 Nestbolt 用例补 `skipif(sys.platform != "win32")`（Windows PE 在 WSL 互操作下读不到 Linux `/tmp` 图纸）；`pipeline/agent_mcp.SERVER_VERSION`、`pipeline/gated_pipeline` trace 版本与 5 个测试文件的版本断言同步 3.15.0。

### 已知边界
- 翻译器覆盖提升不等于命中率提升：0/5 仍为 0/5，受模型输出质量与 `domain_shift` 制约；CAD-Recode 权重 CC-BY-NC-4.0 非商用限制不变。
- `photo_pointcloud` 仅正交轮廓挤出/视觉壳近似，不还原凹陷/内腔，`domain_shift` 仅统计描述。
- 高级机械配合、多视图 VGGT/SfM、视觉 LLM 复核、6 项 blocked + 35 项 pilot 校准仍未完成；macOS 真机与 GitHub 远端推送未做（对外动作）。

---

## [3.14.0 WSL Linux 全量失败清零] — 2026-12-27

### 新增 / 变更
- `.github/workflows/ci.yml`：锁定 `build123d==0.13.0`（避免 0.15 的 nanocct 与 cadquery-ocp 8.0.1 混装）、补 `opencv-python-headless`/`torch==2.14.1`/`svglib`/`svgelements`，另建独立 venv 装 `simplecadapi==2.3.0.post1` 并设 `SWCOPILOT_STEP_PYTHON`（与主环境 OCP 混装会触发 `TopoDS.Compound_s` 缺失），可移植集由 15 个文件扩至除 FreeCAD 依赖 3 文件外的全量。
- `capabilities.yaml` version 2.1→2.2，`fc_runtime_status` 补 WSL2 FreeCAD 1.1.0 真机证据与 1.0.2 无头 HLR 限制。

### 修复
- `pipeline/addin_bridge.py::_existing`：安装探测路径的 Windows 反斜杠在 Linux 上归一化。
- `pipeline/visual_judge.py`：`import numpy as np` 与 `import cv2` 解耦，缺 OpenCV 不再引发 `NameError: np`。
- `server.py::doc_identity_key`：按 Windows 大小写/斜杠不敏感语义归一化文档键，Linux 不再误判同文档切换。
- `pipeline/_fc_drawing_worker.py`：兼容 FreeCAD 1.1（`data/.../ISO/`）、1.0 AppImage（`share/.../ISO/` 与 `share/.../Templates/`）的 TechDraw A3 模板布局，缺失时明确 `TECHDRAW_TEMPLATE_MISSING`。
- `pipeline/agent.py::tool_tier1_gate`：支持显式 `param_dir/drawing_dir`，不依赖硬编码 `_v36_verify`。
- `tests/`：Windows 专有（COM/win32com/Nestbolt PE）与依赖本机实拍照片、滚筒筛 STEP、`_v3x_verify` 产物、改前规则备份的用例加显式 `skipif`；`test_v42_c_route.py` 接受 Python 3.12 的 `AST_TOO_LARGE`。

### 测试与验收
- WSL2 Ubuntu 26.04（Python 3.12 + FreeCAD 1.1.0 AppImage + sw312 venv + 独立 simplecadapi venv）：全量 **200 passed / 24 skipped / 0 failed**（182.33 s），V3.13 的 54 failed + 2 errors 全部清零。
- Windows 本机（Python 3.13 + FreeCAD 1.1.0 + SolidWorks 2023）：全量 **223 passed / 1 skipped / 0 failed**（485.68 s），无回归。
- 实测报告 `V3.14.0_WSL全量失败清零实测报告.md`。

### 已知边界
- 24 项跳过均为显式声明：Windows COM/PE 专有 7 项，或依赖未入库的本机照片/STEP/验证产物 17 项，不是假通过。
- macOS 仍未真机实跑；GitHub 仓库无远端，CI 未触发；FreeCAD 1.0.2 AppImage 的无头 `TechDraw` 投影不可用，Linux 须用 1.1+。

## [3.13.0 Docker 容器强隔离 + 模型许可门禁 + Linux/macOS CI] — 2026-12-27

### 新增
- **Docker 容器强隔离（`pipeline/sandbox_exec.py`）**：
  - `execute_cadquery(..., isolation="process"|"docker"|"auto")`，默认 `process` 行为不变；`docker` 为容器执行，不可用时 fail-closed 返回 `SANDBOX_DOCKER_UNAVAILABLE`（无 CLI）/ `SANDBOX_DOCKER_IMAGE_MISSING`（镜像不在），**不降级**；`auto` 才回退 `process` 且 `isolation` 字段如实标 `process_guarded`。
  - `CONTAINER_FLAGS`：`--rm --network=none --read-only --memory=1g --memory-swap=1g --pids-limit=64 --cpus=1 --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534 --tmpfs /tmp:rw,noexec,nosuid,size=16m`；`build_docker_argv()` 把仓库 `pipeline` 以 `:ro` 挂到 `/app/pipeline`，临时目录挂 `/work`，`python -I -B /app/pipeline/_sandbox_exec_worker.py`。
  - `docker_status()` / `docker_image()`（镜像默认 `sw-sandbox:py312-ocp801`，`SW_SANDBOX_DOCKER_IMAGE` 覆盖）/ `process_isolation()` / `container_isolation()` / `sandbox_info().docker`。
  - `docker/sandbox.Dockerfile`：`python:3.12-slim` + `cadquery-ocp==8.0.1.2.0` + `numpy` + `libgl1/libglib2.0-0/libgomp1/libx11-6/libxext6/libxrender1`（`ARG APT_MIRROR` 可换 apt 源）。
- **模型许可门禁（`pipeline/gen_adapter.py`）**：`UPSTREAM_MODELS` 每项加 `license_spdx / commercial_use_allowed / commercial_block_reason`；`license_info(model)`；`propose_from_upstream(..., commercial_use=False)` 在商用请求且模型不可商用（NC/未核验）时、调用任何推理后端之前返回 `UPSTREAM_LICENSE_BLOCKED`；所有返回统一带 `license` 与 `commercial_use`；`upstream_catalog()` 增 `license_gate`；`agent.tool_cad_candidate_propose` 与 `gated_pipeline` 透传 `commercial_use`。
- **CI / 开源发布准备**：`.github/workflows/ci.yml`（`portable-suite`：ubuntu-latest + macos-latest 跑 15 个可移植测试文件；`docker-isolation`：ubuntu-latest 构建镜像并跑真实容器用例）；`LICENSE`（MIT，自有代码）；`THIRD_PARTY_NOTICES.md`（CC-BY-NC 权重/代码不随仓库分发）。

### 变更
- `pipeline/drafting.py`：顶层 `import pythoncom / import win32com.client` 改为 `try/except ImportError`，非 Windows 可导入（COM 函数仍只在 Windows 可用）；Linux/macOS 测试收集不再因缺 pywin32 失败。
- `capabilities.yaml` version `2.0`→`2.1`；更新 `sandbox_execute`（容器强隔离证据/限制）、`upstream_catalog`（许可门禁）、`cadquery_translate`（本机已真跑 0/5）三条 evidence/limitation；`capabilities.json` 重新导出（61 项不变）。
- 版本：`VERSION`、`pipeline/agent_mcp.py`、`pipeline/gated_pipeline.py` → `3.13.0`；对应的 5 个测试文件版本断言同步；`tests/test_v33_advisory_adapters.py` / `tests/test_v34_fab_motion.py` 的 capabilities version 断言改 `2.1`。

### 测试与实测
- 新增 `tests/test_v47_isolation_license.py` 12 项：argv 隔离参数全覆盖、容器/进程 isolation 元数据契约、显式 docker 无 CLI/无镜像 fail-closed（且不产生 STEP）、`auto` 无 docker 回退 process 并诚实标注、非法 isolation 拒绝、真实容器隔离（有 docker+镜像才跑）、许可目录字段与门禁汇总、商用拦截且后端调用 0 次、研究用途放行并携带 license、agent 工具透传 commercial_use、未知模型处理。
- WSL2 Linux 真机（Ubuntu 26.04 / Python 3.12.16 / OCP 8.0.1.2.0 / Docker 29.1.3）：`test_v47` 12 passed（含 `test_docker_real_container_isolation`）；可移植子集 15 文件 113 passed / 7 skipped (41.52 s)；全量 224 项 161 passed / 54 failed / 7 skipped / 2 errors——失败均为既有跨平台欠账（FreeCAD 未装 3+、win32com 4、未入库 `_v3x_verify` 产物 5、cv2 缺失 4、OCP 8.0.1.2.0 版本差异 12、其它断言 26），未在本轮修复，明细见交付报告。
- Windows 全量：**223 passed / 1 skipped in 473.91 s（rc=0）**（`实测产物/_win_pytest_full2.log`；1 skipped 为 Windows 无 docker 的容器用例，Linux WSL 已真跑）。

### 已知边界
- Windows 本机 PATH 无 docker：默认仍 `process_guarded`；容器强隔离需 Linux/macOS 或 Docker Desktop 且镜像已构建。
- 容器模式仍不隔离 CPU 侧信道/内核漏洞；`--network=none` 只断网络，不限制只读挂载内可读的源码。
- `commercial_use_allowed=false` 是 fail-closed 默认：换成可商用权重后才可改 true，并须补对应证据。
- 本仓库测试有 19 个文件依赖 Windows COM / FreeCAD 本地安装 / 未入库 `_v3x_verify` 产物，干净 Linux 上不可全绿；`ci.yml` 只跑实测可移植的 15 个文件。
- 未推送 GitHub 远端（对外动作）；`LICENSE` 为 MIT 仅覆盖自有代码，CAD-Recode 权重/代码/数据集 CC-BY-NC-4.0 不随仓库分发。

---

## [3.12.0 真实 GPU 推理实测] — 2026-12-27

### 新增（实测数据，非新工具）
- 本机 RTX 2080 8GB（驱动 560.94 / CUDA 12.6）真跑官方 `filapro/cad-recode-v1.5`（3,087,786,824 B，SHA256 `6fe6acab9baf5ce03cc529750ea0adba14d0e25df642d8642993952061a05d6c` 与 HF LFS 一致）+ `Qwen/Qwen2-1.5B` tokenizer；专用环境 `D:\workbuddy_envs\cadrecode_gpu`（torch 2.14.1+cu126、transformers 4.47.1、bf16；RTX 2080（sm_75）无 flash-attn 走默认注意力，加载 7.87 s，显存 5562/8192 MiB）。
- `measure_hit_rate.py --with-sandbox` 真实结果（`report.json`）：`samples=5, http_ok=4, code_outputs=4, server_flagged_rows=5, server_claims_neural=5, is_neural_inference=true, counts={TRANSLATE_FAILED:4, HTTP_ERROR:1}, translate_hit_rate=0.0, sandbox_rescue_rate=0.0, combined_rate=0.0, elapsed_s=124.98`。
- 逐样本：drum_screen 768 token 打满未出结束标记 → 502 `EMPTY_OUTPUT`；bracket_plate `AST_TOO_LARGE`（627>500）；box_flange `UNSUPPORTED_CADQUERY`（`ZX` 平面）；csg_block_hole `UNSUPPORTED_CADQUERY`（`.sketch()`）；csg_plate_boss `AST_TOO_LARGE`（696>500）；沙箱 4 条全失败（`CQ_SHIM_UNSUPPORTED`×2、`SANDBOX_EXEC_ERROR`×2）。模型真实输出风格是 `Workplane('ZX'/'XY', origin=…).sketch().segment(...).arc(...).close().assemble().finalize().extrude(...)`。

### 修复（真实首跑暴露的契约问题）
- `tools/cadrecode/measure_hit_rate.py`：请求体由顶层 `points` 改为 `{"model": "cad_recode", "observation": {"points": [...]}}`（与 `server.py`/`gen_adapter._call_http_backend` 同契约，原写法被真实服务 400 `BAD_POINTS` 5/5 拒）；`HTTPError` 读响应体解析 `code/is_neural_inference/backend_kind` 存 `http_status`；报告级 `is_neural_inference` 改为“所有带自报字段的回答都为 true”（新增 `code_outputs`、`server_flagged_rows`）；`--self-test` 桩服务改为同契约校验（不符回 400）。
- `tools/cadrecode/server.py`：`EMPTY_OUTPUT` 502 响应补 `device/elapsed_s/is_neural_inference=true` 与 `backend_kind=cad_recode_v1.5_<dev>`，并记入 `/health` 的 `recent`。
- `tools/cadrecode/extract_model_class.py`：抽取时过滤 demo 可视化/评测 import（`open3d/trimesh/skimage/cadquery/matplotlib/scipy/pytorch3d/numpy`，实测去掉 8 行），产出模块只依赖 `torch`/`transformers`，直接可被 `server.py` 导入。

### 测试
- 新增 `tests/test_v46_gpu_measure_contract.py` 3 项：抽取过滤 demo import；请求体契约 + 502 自报读回 + 报告级 `is_neural_inference=true`；`server.infer` 直接单测 `EMPTY_OUTPUT`（`is_neural_inference=true`）与成功路径。
- `measure_hit_rate.py --self-test` 复跑：5 样本、`TRANSLATED 1 / TRANSLATE_FAILED 4`、`stub=true`、`is_neural_inference=false`。
- 版本断言同步 3.11.0→3.12.0（5 个测试文件）。

### 已知边界
- 5 个样本来自本项目基准模板（drum_screen/bracket_plate/box_flange/csg_block_hole/csg_plate_boss），不是官方 DeepCAD/Fusion360 测试集；点云为面积加权随机采样（官方用 FPS 排序），结论仅代表「本机 + 本基准 + 768 token」。
- 命中率 0 表示翻译器/沙箱当前覆盖不了模型真实输出的草图-段-弧-拉伸风格，不代表模型无能力；`server.py` 的 768 token 上限对长程序会截断（1/5）。
- 权重/模型码 CC-BY-NC-4.0（非商用，仅研究评估）；本仓库不内嵌官方源码与权重。

## [3.11.0 沙箱→可编辑特征树回退路径] — 2026-12-27

### 新增
- `pipeline/sandbox_feature.py`：`program_from_trace(trace)`（trace→cadcmd/1 generic_csg，走 `cad_candidate.validate_program` 全量校验）；`rebuild(sandbox, out_dir, name, compile_check=True, to_fcstd=False)`：主环境重编译 + 与沙箱 STEP 体积相对差 ≤0.005 交叉校验，通过返回 `program`（`program_source="sandbox_trace_rebuilt"`）并可 `to_fcstd` 出原生可编辑 FCStd；失败 fail-closed 返回 `fallback_step`（`SANDBOX_TRACE_MISSING` / `SANDBOX_TRACE_NOT_REPRESENTABLE` / `SANDBOX_REBUILD_COMPILE_FAILED` / `SANDBOX_VOLUME_MISMATCH` / `SANDBOX_VOLUME_UNKNOWN` / `SANDBOX_RESULT_REQUIRED`），`program=None`、`program_source="sandbox_step"`。
- `pipeline/_cq_shim.py`：每个 `Workplane` 带 `trace`（ADD_BOX/ADD_CYL/CUT_BOX/CUT_CYL，中心与几何计算同源：`_profile_items`/`_ops_from_items`）；`box/cylinder/extrude/cutBlind/cut/union/translate` 维护，`sphere/cutThruAll/含 CUT 的工具`置 None。
- `pipeline/_sandbox_exec_worker.py` + `pipeline/sandbox_exec.py`：成功结果透出 `trace`、`trace_ok`。
- `pipeline/gen_adapter.py`：`allow_sandbox=True` 沙箱成功后先 `sandbox_feature.rebuild`；可重建返回 `program` + `volume_check` + `editable_rebuild`，不可重建保持 `sandbox_step` 并在 `editable_rebuild{code,text}` 写明降级原因。
- `pipeline/agent.py`：`sandbox_execute` 工具返回加 `feature_rebuild{available,code,how}`，可重建时附 `feature_program`。
- `pipeline/fc_drawing.py` + `pipeline/delivery_package.py`：图纸 BOM 门禁 `bom_min`——`generic_csg` 单件候选按 `max(1, len(bom_names))` 校验（BOM 只含 ADD 组件），模板候选仍 ≥3（默认模板候选负结果不变）；`gate` 增 `bom_min` 字段。

### 测试
- 新增 `tests/test_v45_sandbox_feature.py` 5 项：trace 重建→FCStd 编辑联动（55460.4→70460.4、undo/redo）；不可表达降级 STEP 候选；校验/体积失配 fail-closed；上游与工具暴露；沙箱重建程序跑 `candidate_delivery` 整包（ok=True，gate ok，`bom_min=1`，产物齐全）。
- 更新 `tests/test_v44_assembly_sandbox.py` 1 处断言（`sandbox_step`→`sandbox_trace_rebuilt` + 体积校验）；`tests/test_v43_gap_closure.py` 的 gate 断言改为逐项 + `bom_min==3`。三文件合跑 15 passed。
- 版本断言同步 3.10.0→3.11.0（5 个测试文件）。

### 已知边界
- 仅重建轴对齐 CSG 图元；球体/贯穿/旋转/倒角/扫掠/`.val()` 原始形一律降级 L2 STEP 候选，不冒充可编辑。
- 交叉校验只比体积（≤0.005），不比拓扑。
- 沙箱隔离级别不变（`process_guarded`，非容器/非网络隔离）。

## [3.10.0 装配层级与隔离沙箱] — 2026-12-27

### 新增
- `pipeline/assembly_package.py` + `pipeline/_fc_assembly_worker.py` + 工具 `assembly_delivery`：多零件（cadcmd/1 候选或 STEP）+ 轴对齐配合（fix/mate/coaxial）确定性求解，冲突/欠约束 fail-closed；FreeCAD `App::Part` 层级装配 FCStd；两两干涉（容差 1e-3 mm³）；BOM 树（子装配层级 + qty + 体积/质量占位）；爆炸视图 FCStd/STEP/等轴测 SVG；manifest 含 SHA256 与 limits。
- `pipeline/sandbox_exec.py` + `pipeline/_sandbox_exec_worker.py` + `pipeline/_cq_shim.py` + 工具 `sandbox_execute`：AST 白名单预检（宿主+子进程双重）、`python -I` 子进程、临时 cwd、最小环境、超时强杀、受限 builtins 与导入白名单（仅 cadquery、math）、导出 STEP 后回交 OCP 内核复检；isolation 字段如实标注 `process_guarded` / `network_isolated=false` / `filesystem_isolated=false`。本机 CadQuery 与 OCP 8.0.1 不兼容，执行引擎为 OCP 直连垫片（box/cylinder/sphere/circle/rect/extrude/cutBlind/cutThruAll/cut/union/faces(>Z/<Z)/workplane/translate/val），未实现构造返回 `CQ_SHIM_UNSUPPORTED`。
- `pipeline/gen_adapter.py`：`propose_from_upstream(..., allow_sandbox=True)` 在翻译器拒绝时转沙箱执行，成功返回 `program_source=sandbox_step` 的 STEP 候选（`auto_release_allowed=False`），失败返回 `SANDBOX_CANDIDATE_FAILED`。
- `tools/cadrecode/measure_hit_rate.py`：真实几何表面采样 256×3 归一化点云 → `/infer` → 翻译器分类统计，记录服务端 `is_neural_inference`；`--self-test` 用本地桩服务校验口径。

### 测试
- 新增 `tests/test_v44_assembly_sandbox.py` 6 项；旧测试计数/版本断言同步（工具 49、能力 61、version 2.0、VERSION 3.10.0）。
- 真实 GPU 命中率：未取得（魔搭免费 A10 需网页登录交互式 notebook，本机无 token/无 CUDA/无权重），报告列为未完成项，不编造数字。

### 已知边界
- 沙箱为进程级隔离，非容器、非网络隔离；强隔离需在 Docker（--network=none --read-only --memory=1g --pids-limit=64）跑同一 worker。
- 配合仅轴对齐平移（不含角度/自由度分析/装配公差链）；BOM 质量按 Q235B 占位密度估算；qty>1 仅 BOM 计数，装配 FCStd 中每零件一个 Part::Feature。

## [3.9.0 C 路线套件与缺口补齐] — 2026-12-27

### 新增 / 能力登记
- **C 路线（CAD-Recode 部署接入）**：`pipeline/cadquery_translator.py`（纯 AST 白名单翻译 CadQuery→`cadcmd/1` `generic_csg`，不执行输入代码，白名单外 fail-closed）；`cad_candidate` 新增 `generic_csg` 虚拟模板（ADD/CUT 顺序 CSG，体积与解析值一致）；`gen_adapter` HTTP 后端支持 `{"cadquery_code": ...}` 返回（自动翻译，失败 `UPSTREAM_TRANSLATE_FAILED`）；`tools/cadrecode/` 部署套件（Dockerfile 锁 `cadquery-ocp==7.7.2` + `pytorch 2.5.1-cuda12.4`、`server.py` 只做点云→源码文本不 exec、`extract_model_class.py` 从官方 demo.ipynb 抽类、`colab_cadrecode.ipynb`、`set_backend.py` 写前备份）。
- **缺口补齐（P0 可编辑性 / 工程交付面）**：`pipeline/candidate_fc.py` + `_fc_candidate_worker.py`（cadcmd/1→原生 FreeCAD 特征树：Spreadsheet 别名 + `Part::Box/Cylinder/Cut/MultiFuse` 表达式 + 冻结模板基体/门板 + undo/redo + 重开核对 + FreeCAD 导出 STEP）；`pipeline/delivery_package.py`（内核编译 + 可编辑 FCStd + 体积一致性 + TechDraw 四视图/尺寸/BOM/干涉 + 可选公差链 + manifest SHA256）；`_fc_drawing_worker.py` 泛化对象选择（不再硬编码滚筒筛三个对象名，支持 `view_objects`/`bom_objects`/`section_origin`）；`fc_drawing.make_drawing` 透传这些字段。
- 新工具 2 个：`cadquery_translate`、`candidate_delivery`（45→47）；能力矩阵 57→59（version 1.9，pilot 29→31）；`VERSION`/`agent_mcp.SERVER_VERSION` 3.9.0；`gated_pipeline` trace version 3.9.0。
- 文档：`CADRECODE_C_ROUTE_DEPLOY.md`（模型事实/GPU 需求/免费渠道/隔离/步骤/实测与未实测）、`V3.9.0_C路线与缺口补齐实测报告.md`。

### 修复
- `cadquery_translator`：`ast.parse` 对超深嵌套抛 `RecursionError` → 捕获返回 `AST_TOO_DEEP`（仍 fail-closed）。
- `_fc_candidate_worker`：`Part::MultiFuse` 属性是 `Shapes`（不是 `Base/Tools`）；FreeCAD 原生导出 STEP 供独立复测；关闭文档前先采集对象/表达式表。
- `delivery_package`：`candidate_fc` 表达式计数按各对象表达式数求和（原误计为"含表达式的对象数"）；模板缺省候选（无 ADD/CUT）图纸 BOM 只有 1 条会如实 `DRAWING_GATE_FAILED`，不伪造通过。
- 旧测试版本/计数断言同步（3.9.0 / 1.9 / 工具 47 / 能力 59），V3.8 归档 trace 版本断言兼容 3.8.0 与 3.9.0。

### 测试与验收
- `tests/test_v42_c_route.py` 4 passed：翻译+编译体积+10 类拒绝+不执行输入；HTTP `cadquery_code` 接线（成功/白名单外/恶意 import）；GPU 服务契约（validate_points/extract_code/syntax_check/health）；部署资产与 `set_backend` 备份。
- `tests/test_v43_gap_closure.py` 4 passed：CSG 候选交付包全链路（内核→FCStd 编辑联动 undo/redo→STEP 独立复测→4 视图/2 尺寸/3 BOM/0 干涉→manifest SHA256）；公差链+工具 dispatch；模板候选 `bracket_plate`+ADD_BOX+CUT_CYL 原生特征树；非法程序拒绝。
- 全量回归：**197 passed / 1 failed**（唯一失败 `tests/test_selftest.py::test_endpoints`：本机 SolidWorks 未启动，与 V3.6–V3.8 同一环境依赖）。新增 8 项全过。

### 已知边界
- **未做真 CAD-Recode GPU 推理**：本机无 CUDA、无 3.08 GB 权重、OCP 8.0.1 与要求的 7.7.2 冲突；需按 `CADRECODE_C_ROUTE_DEPLOY.md` 在免费 GPU（魔搭 A10 24G 36h 等）跑一次并统计白名单命中率。
- 照片→256×3 点云的多视图重建（VGGT/SfM）未接入；CAD-Recode 权重/代码 CC-BY-NC-4.0 非商用。
- 翻译器只覆盖 XY 平面轴对齐 box/cylinder 单根 CSG 链；其它 CadQuery 语法需走隔离沙箱 STEP 候选（不可编辑）或人工。
- 模板候选基体为冻结 STEP（模板内部参数化仍走 `fc_param_tree`），ADD_FRONT_DOOR 为冻结组件；公差链/材料/未注公差须人工给数据确认；交付包不替代视觉判官与人工确认。
- 开源仓库、Linux/macOS CI 真跑、多零件装配层级未做（P2/需拍板）。

## [3.8.0 生成式候选与四段门禁] — 2026-12-27

- **新增**：`pipeline/gen_adapter.py`（开源生成式/反求 CAD 目录：`CAD-Recode` ICCV2025 CC-BY-NC-4.0、`UniCAD-MLLM` arXiv:2606.05058、`VGGT-CAD` arXiv:2609.21225 IR=0.3020、`VGGT` CVPR2025；运行前置探测与显式接线口，拒绝直接执行模型 Python 源码字符串）；`pipeline/cad_candidate.py`（`cadcmd/1` 受控命令 DSL、build123d/OCP 编译、STEP/GLB 导出与磁盘复检、有界修复、几何感知选帧、参考物定标候选假设族）；`pipeline/gated_pipeline.py`（AI 出候选 → 几何内核校验 → 视觉判官打分 → 人工确认四段式强制门禁 + `pipeline_trace.json` + `confirm_trace` 事后盖章）。
- **变更**：工具注册 42→45（新增 `upstream_catalog` / `cad_candidate_propose` / `gated_pipeline`），能力矩阵 54→57（version 1.8，`pilot` 26→29），`VERSION` 与 `agent_mcp.SERVER_VERSION` 同步 3.8.0；前序测试中的硬编码工具数/能力数/版本号同步更新。
- **修复**：`execute_with_repair` 在 raw 程序已合法且要求导出时曾提前返回未导出的内存结果，导致主流程取 `final["step"]` 报 `KeyError`；现改为导出编译后再返回。`gen_adapter.propose_from_upstream` 先拒绝字符串源码再检查运行前置；`runtime_probe` 的 `ready` 判定修正为「GPU 需要时满足 CUDA + 权重已缓存」。
- **测试与验收**：`_run_v38_measure.py` 实跑：上游 `UPSTREAM_UNAVAILABLE` / `UNSAFE_CODE_REJECTED`；40 组损坏命令 raw 失效率 85.0% → 有界修复 0.0%（修复 34 组）；四段门禁 7 组候选内核 7/7 + 隔离子进程独立 STEP 复测 7/7，视觉 V2 0.7819 放行 / V1 0.3206 阻断；`skip_gates/auto_release` → `GATE_BYPASS_DENIED`；无人工确认阻断，四项清单 + operator 齐备后 `allow`；无标尺强制「仅比例模型，待标定」并阻断绝对毫米。
- **接线补完（同版）**：`gen_adapter` 新增 `register_backend`/`unregister_backend`/`config_backends`/`provider_status`，支持进程内 callable 与 `SW_AI_NEURAL_BACKEND_CONFIG` 指向的 HTTP JSON 推理服务；`gated_pipeline._stage1_propose` 修复「神经候选未纳入候选集」缺口，合法输出以 `neural_<model>` 进入内核/视觉/人工三段；新增 `tools/neural_infer_server_example.py`（`mock_probe` 明确非神经推理）、`config/neural_backends.example.json`、`NEURAL_BACKEND_GUIDE.md`、`tests/test_v39_neural_backend.py`。
- **B 方式 HTTP 接入实测（同版）**：正式启用 `config/neural_backends.json`（`cad_recode` → `http://127.0.0.1:8090/infer`，`enabled=true`），HTTP 骨架服务常驻；`_run_v40_http_e2e.py` 实跑默认配置：`neural_cad_recode`（0.8053）与 `cand_00`（0.8034）过内核 + 独立 STEP 复测 + 视觉判官，人工确认前 `delivery_gate=block`，四项清单 + operator 后 `allow`，`skip_gates/auto_release` → `GATE_BYPASS_DENIED`，无标尺探针 `block`。修复两处真实缺陷：① `gen_adapter._call_http_backend` 未采纳服务端自报的 `backend_kind`/`is_neural_inference`，按模板写 `http_json` 时会把 `mock_probe` 误标为 `is_neural_inference=True`；② `visual_judge.judge` 只取 `argmax(area)` 单扇，左右对称双扇面积近等（338212 vs 334042）导致选侧偶然性——旧候选另一扇实测 teal_iou 0.8262，却因取到镜像扇跌至 0.4926 被误拒；改为 `panel_components` 取前 2 扇并按 (teal/window/contour) 加权分配对取最优。V2 0.7819 不变、V1 0.3222 仍拒。新增 `tests/test_v40_http_b_wiring.py`（镜像稳定 + HTTP 全链放行）。
- **镜像三层修复（V4.1 同版）**：`visual_judge.py` 落地 `panel_group()`（双扇满足并排/纵向重叠≥70%/面积比≥0.6 才作为整门组，组框一次仿射、窗取组框内暗块并集保留左右位置）、`outer_union()`（填充全部外轮廓，修掉多连通域只填最大块的 argmax 缺陷）、`chirality_decision()`（|identity−mirror|≤0.02 → `symmetric_ambiguous` 不宣称方向正确；镜像更优 → `MIRROR_MISMATCH` 阻断）、`asymmetric_anchor_gate()`（层2 锚点门：同侧通过，异侧 `ANCHOR_SIDE_MISMATCH`、缺锚点 `ANCHOR_UNSUPPORTED` 均阻断，未配置如实标 `not_configured/anchor_supported=False`）；`judge()` 改用整门固定对应，`panel_pairing` 降为诊断明细；`agent.visual_judge` 增加可选 `anchor_specs`，`gated_pipeline` 透传 `visual_anchors`。实测：候选 0.7888（0.8176/0.6715/0.9295）放行、V2 0.7490 放行、V1 0.5387 拒绝；合成手性夹具 `chiral_ok`/`MIRROR_MISMATCH`；锚点门同侧/异侧/缺失三分支实测。新增 `tests/test_v41_mirror_chirality.py`（6 passed）；全量回归 189 passed / 1 failed（唯一失败仍为本机 SolidWorks 未启动）。
- **已知边界**：公开模型均未完成 GPU+权重+兼容 CadQuery/OCP 实跑接线，候选层为本地受控参数假设族而非神经推理；「干净重渲染 CAD → 车间手机随手拍」域迁移未验证；视觉判官沿用 V3.7 主色面板/观察窗代理与包围盒归一化；左右近似对称件不宣称方向正确，真判左右反装须配置层2锚点且候选渲染保留锚点细节；人工确认不替代企业投产签审。

## [3.7.0 P1 视觉闭环] — 2026-12-27

- **新增**：`pipeline/visual_judge.py`（OpenCV 5.0 颜色掩膜与轮廓 IoU、OCP STEP/GLB 正交三维投影、绿蓝红差异热图、`delivery_gate` 数值门）；`pipeline/photo_scale.py`（参考物绝对毫米定标、无标尺强制标注与阻断、棋盘格 `calibrateCamera`、PnP、本质矩阵位姿先验、多视图尺度一致性）；`pipeline/benchmark.py` + `benchmarks/manifest.json`（6 样本公开基准，几何/视觉/可编辑性三组指标与失败率披露）。
- **变更**：工具注册 39→42（新增 `visual_judge` / `photo_scale` / `benchmark_run`），能力矩阵 51→54（version 1.7，`pilot` 23→26），`VERSION` 与 `agent_mcp.SERVER_VERSION` 同步 3.7.0。
- **修复**：OCP STEP 三角化此前以单位 `TopLoc_Location()` 读取面网格，忽略装配/实体的面定位，造成 `right`/`iso` 视图相对 GLB 镜像错位；改为取 `face.Location()` 并对节点施加 `Transformation()` 后，GLB 与 STEP 三视图轮廓 IoU 全部 1.0000。
- **测试与验收**：`tests/test_v37_p1_closure.py` 7 passed in 23.55s；实跑判官 V2 0.7819 放行 / V1 0.3206 阻断；定标 559.0 mm 误差 0.0%；4 视角标定 fx 1192.2（真值 1200，偏差 0.65%）、RMS 0.17 px；基准 6/6 判定正确。
- **已知边界**：视觉判官以门板主色与观察窗为结构代理，仅做包围盒相似归一化、无相机内参/透视矫正；真实带标尺样本目前仅滚筒筛正面一张，其余为合成正交多视角；不做密集 MVS/SfM 重建；Linux/macOS 仍未真机实跑。

## [3.6.0 第一梯队硬门槛] — 2026-12-27

### 新增 / 能力登记
直接搬运 FreeCAD 1.1.0（LGPL-2.1+）+ svglib 2.6 + ezdxf 1.4.4 + reportlab 5.0 + svgelements 1.9.6，补齐三项第一梯队硬门槛：
- `fc_runtime_status`：跨平台无头内核探测（FreeCAD 1.1.0 / OCCT，5 模块齐备、`solidworks_dependent=False`），配套 `.github/workflows/tier1_cross_platform.yml` 三平台 CI 配置。
- `fc_param_tree`：FreeCAD 原生参数化特征树（Spreadsheet 别名/派生公式 + 7 草图 6 约束 + Part 特征链 + 3 个参数化代理对象 + `UndoMode=1`），输出 `.FCStd` / STEP / `param_tree.json`；改 φ904→1004、长 860→920、孔排 3→4、箍 3→4 全联动，undo/redo 全还原；重开 FCStd 改 φ904→1104 自动重算。
- `fc_drawing`：TechDraw 主/左/俯 + A-A 剖视四视图 + 2 个有效尺寸 + 3 条 BOM + 精确 B-Rep 干涉检查（5 实体 0 处），导出 DXF / SVG / 中文 A3 PDF，目视检查无越界。
- `tier1_gate`：按实测证据汇总三项硬门槛等级，Linux/macOS 标 pending，不把 CI 配置谎报为实测。
- 工具 35→39，能力矩阵 47→51（verified 17 / stable 5 / pilot 23 / blocked 6，`version: 1.6`），`VERSION` 与 `agent_mcp.SERVER_VERSION` 同步 3.6.0。

### 测试与验收
`tests/test_v36_tier1_gate.py` 6 项全部通过（35.20 s）；全量回归 165 passed / 1 failed（154.46 s，唯一失败 `test_selftest.py::test_endpoints` 因本机 SolidWorks 未启动，与 V3.6 新链路无关）。详见 `V3.6.0_第一梯队硬门槛实测报告.md`。

### 已知边界
Linux/macOS 仅落地 CI 配置未真机实跑；材料 Q235B 与公差 GB/T 1804-m 为参照值；不产出 SolidWorks 原生 `.SLDDRW`；P1（独立视觉判官、标尺/相机标定、公开基准集）未计入本门禁。

## [3.5.0 开源补足] — 2026-12-26

针对 V3.4.0 复盘列出的 6 条不足，直接搬运/学习开源项目落地无头补足层，并逐项实跑验证；不改 V3.1–V3.4 既有 SW COM 行为。

### 新增 / 能力登记

| # | 工具 / 模块 | 开源后端（许可） | 补足 | 实测 |
|---|---|---|---|---|
| 1 | `oss_build` / `pipeline/oss_build.py` | build123d 0.13 (Apache-2.0) + OCP/OpenCascade 8.0 (LGPL-2.1+) + trimesh 5.1 (MIT) | 不足 1/2/4/6：无 SW/GUI 无头建模、4 种参数化拓扑、真实 B-Rep 错排冲孔、STEP+GLB 导出 + `step_verify` 独立数值门 | 4 模板全 ok：`bracket_plate` 4 实体 0.91 s、`drum_screen` 13 实体 464 面 384 真冲孔 23.24 s、`box_flange` 2 实体 0.89 s、`frame_weld` 13 实体 1.38 s；STEP 复测 `valid=True` 且实体数/包围盒一致 |
| 2 | `oss_series` / `pipeline/oss_series.py` | build123d | 不足 4：参数系列派生 | TCQY63/80/100 三变体包围盒 760×900×1700 / 1000×1000×1700 / 1120×1140×1700，13 实体全部复测一致 |
| 3 | `oss_photo` / `pipeline/oss_photo.py` | OpenCV 5.0 (Apache-2.0) | 不足 3：照片轮廓与尺寸半自动量取 | 滚筒筛单扇门 559.0×1057.0 mm（人工 559×1060，误差 0.3%）；门窗 243.9×456.3 mm（人工 250×452，误差 2.4%/1.0%）；六边形 6 顶点 |
| 4 | `oss_preview` / `pipeline/oss_preview.py` + `assets/three.min.js` | three.js r128 (MIT) + trimesh | 不足 5：Z-up 自包含交互 HTML + 无头 Edge 多视角 PNG | 7.89 MB 单文件 HTML（227,880 三角面）+ 5 视角 PNG 全部出图，绕开 SW 内置视图侧翻 |

### 真机暴露并当场修的坑

- build123d 0.13 `export_step` 在 OCP 8.0.1 上报 `TCollection_ExtendedString` 类型错 → 改用 OCP 原生 `STEPControl_Writer`。
- 径向钻孔工具须一次 `rotate(Axis Y, 90 - deg(a))`；分两次绕 Y/Z 会偏轴、体积差 3.7 倍。
- `Shape.rotate` 绕世界原点，斜撑须先原点建模、旋转后再平移（修复前框架包围盒外扩至 -462 mm）。
- `agent.py` 将 `pipeline/` 加入 `sys.path` 导致相对导入失败 → OSS 模块改 `try: from . import … except ImportError: import …` 双模式。
- Edge 无头 `--screenshot` 中文输出路径静默失败 → ASCII 临时目录 + Python 搬回，URL percent-encoding。

### 测试与验收

新增 `tests/test_v35_oss_bridge.py` 11 项；能力矩阵 43→47（verified 14 / stable 4 / pilot 23 / blocked 6，`version: 1.5`），工具 31→35；MCP 与 `VERSION` 同步 3.5.0；全量 pytest 见 `V3.5.0_开源补足实测报告.md` 与 `_v35_pytest.log`。

### 已知边界

无头层不产出原生 `.SLDPRT/.SLDDRW`；照片定标仍须人工给 `reference_mm`，不做透视矫正与视觉语义闭环（`review.visual_llm` 仍 blocked）；SW COM 原 `connect(close_all=True)` 副作用未改（新路径绕开而非修复）；TCQY 系列为参数派生机制演示，高度未按型号样本逐项调校；Linux 实机未测。

---

## [3.4.0 补全] — 2026-12-26

把上一轮 V3.4.0 保留 blocked 的三项——钣金自动建模（`model.sheetmetal_auto`）、焊件自动建模（`model.weldment_auto`）、运动仿真（`assembly.motion_simulation`）——在真机 SolidWorks 2023 上逐项试探 COM 接口 → 写成 3 个模块 + 3 个智能体工具 → 经 `agent.dispatch` 真机全流程复验，三项均由 blocked 升 pilot；不改 V3.4.0 其余 5 个工具、V3.1–V3.3 模块、V3.0 粮仓、V2 流水线既有行为；`review.visual_llm` 等其余 6 项仍如实登记 blocked。

### 版本概览

| # | 能力（原 blocked） | 新工具 / 模块 | 要点 | 真机结果（SolidWorks 2023 SP1.0 / 31.1.0） |
|---|---|---|---|---|
| 1 | `model.sheetmetal_auto` 钣金自动建模 | `sheetmetal_build`（`pipeline/sw_sheetmetal.py`） | 新建零件：顶/前/右基准面 `CreateCornerRectangle` 保持草图编辑态 → `InsertSheetMetalBaseFlange2`（官方 19 参固定实参）→ 按**基体包围盒**找 x0/x1/y0/y1 边 → `InsertSketchForEdgeFlange`→`EditSketch`→重选边→`SketchUseEdge`→画梯形轮廓→`InsertSheetMetalEdgeFlange2`（13 参，外缘弯曲/无释放槽/内虚拟尖角）；0~4 条法兰；校验特征树 `SMBaseFlange`/`EdgeFlange` 且体积增大才保存 | 100×60×2 + y0 边法兰 20 mm 90° → **2/2 ok**，体积 12000 → **17642.48 mm³**，bbox `[-10,-4,-27,110,60,0]`，特征树 `SheetMetal/SMBaseFlange/EdgeFlange/FlatPattern`；80×50×1.5 + y0/x1 两法兰各 15 mm → **3/3 ok**，6000 → 8539.12 → 10126.06 mm³；`dispatch` 再验 2/2 ok（`v34c_sheet.SLDPRT`） |
| 2 | `model.weldment_auto` 焊件自动建模 | `weldment_build`（`pipeline/sw_weldment.py`） | 新建零件：矩形草图 4 条 `CreateLine` → `InsertSketch(True)` → `InsertWeldmentFeature()` 建焊件文件夹 → 选 4 段取 `ISketchSegment` → `CreateStructuralMemberGroup()`，`Segments = VARIANT(VT_ARRAY\|VT_DISPATCH, …)` → 角接 `miter/butt1/butt2/none`、镜像轮廓、`GapWithinGroup` → 校验 `GetSegmentsCount()==4` → `InsertStructuralWeldment5(轮廓路径, 1, False, VARIANT[组], 配置名)`；轮廓库根读 `GetUserPreferenceStringValue(29)` 回退默认，文件须相对 `.sldlfp`、禁盘符/`..` | 200×100 矩形 + `iso/square tube.sldlfp` 配置 `20 x 20 x 2` → **ok**，**80220.91 mm³**，bbox `[-10,-10,-10,210,110,10]`，实体 **4**，特征 `WeldmentFeature + WeldMemberFeat`（`square tube 20 x 20 x 2(1)`），保存 138620 B（`v34c_weld.SLDPRT`）；`dispatch` 再验 ok |
| 3 | `assembly.motion_simulation` 运动仿真 | `motion_sim`（`pipeline/sw_motion.py`） | 复制 `.SLDASM` 副本（默认 `<stem>_motion.SLDASM`，拒绝同源/已存在）→ `GetMotionStudyManager()`：无算例零参 `CreateMotionStudy` → 按名 `GetMotionStudy` → `Activate` → `CreateDefinition(74 引力/78 旋转马达/77 直线马达)` → `CreateFeature` → `SetDuration`（回读差 ≤0.05）→ `Calculate` 轮询至停（超时 20 s 则 `Stop` 判失败）→ `GetTime` + `GetResults(1).IsOutOfDate` 判结果有效 → 保存 → `CloseDoc` 重开 `Activate` + 0.3 s 读回要素数；源文件 SHA256 不变 | `bracket.SLDASM` 副本：引力 9.8 + `gusset-1` 平面旋转马达 0.5 rad/s × 2.0 s → **4/4 ok**，`Calculate` 2.31 s、`GetTime=2.0`、`IsOutOfDate=False`、运动要素 `旋转马达1/引力`，保存 `v34c_motion.SLDASM`，重开读回 2 要素，源 SHA 不变；直线马达 `upright-1` 平面 0.05 m/s × 1.0 s → `AEMLinearMotor` 1/1 ok；`dispatch` 再验 4/4 ok |

### 真机暴露并当场修的坑

- `InsertSheetMetalBaseFlange2` 在草图已退出/传入草图对象/`DirToUse=0`/`UseDefaultRelief=True`/`ThickenDir=True` 等组合下均返回 None → 必须**保持草图编辑态** + 官方示例固定参数（厚 2 mm/半径 4 mm/深 20 mm/自动平板型式 `True` 等）才成功。
- 边线法兰须按官方流程：先 `InsertSketchForEdgeFlange(edge, angle, False)` → `skf.Select2(False,0)` → `d.EditSketch()` → 重选边 `Select4` → `SketchUseEdge(False)` → 取活动草图首段引用线画梯形轮廓（关闭/重开 `AddToDB`/`DisplayWhenAdded`）→ `InsertSketch2(True)` → `InsertSheetMetalEdgeFlange2`；`d.EditSketch` 是方法必须带括号。
- `_find_bottom_edge` 不能用当前包围盒（加过一条法兰后外包盒被撑大导致第二条边找错/返回 None）→ 改用基体法兰完成时的包围盒；支持 x0/x1/y0/y1 四条边、最多 4 条法兰。
- 焊件组 `Segments` 传 tuple/list/裸 IDispatch 都会静默变成 0 段 → 必须 `VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [seg._oleobj_, …])`；`InsertStructuralWeldment5` 的 Groups 同样须 VARIANT 数组（传 tuple 返回 None）。
- 运动算例管理器多为「零参方法属性访问即执行」：`GetMotionStudyCount`/`GetMotionStudyNames` 是属性；`CreateMotionStudy("名")` 带参报「找不到成员」，零参访问可建但返回包装会抛错（try/except 忽略后查名单）；`GetDuration` 是 float 属性不可调用、`SetDuration` 才是方法；`st.Activate/st.Calculate/st.Stop` 零参属性访问即执行。
- `GetResults(2)` 恒返回 True；`GetResults(1)` 才反映有效性（`GetResults(0)/(3)` 返回 None）→ 以 `GetResults(1).IsOutOfDate == False` 且 `GetTime > 0` 判有效。
- 保存重开后首读 `GetMotionFeaturesCount` 为 0（惰性）→ `Activate` + 0.3 s 后读回 2 个。
- `IComponent2.GetBody()`（不是 `GetBody2`）可能返回列表；面/曲面用 `ISurface.IsPlane()/IsCylinder()` 判类型；马达 `DirectionReference` 须用选中面对象、`RelativeComponent` 用 `IComponent2`、`ReverseDirection` 反向。

### 新增文件

| 文件 | 作用 |
|---|---|
| `pipeline/sw_sheetmetal.py` | `validate_spec`（plane/thickness/bend_radius/rect/flanges 纯校验与归一）+ `sheetmetal_build(spec, out_path, mock)`；返回 `{ok,status,code,out_path,steps,final{out_path,saved,bytes,vol_mm3,bbox_mm,features},mock,text}` |
| `pipeline/sw_weldment.py` | `validate_spec`（profile.file/size + rect + corner/angle/connected/mirror_profile/allow_protrusion 纯校验与归一）+ `weldment_build(spec, out_path, mock)`；`PROFILE_NOT_FOUND`（needs_input） |
| `pipeline/sw_motion.py` | `validate_spec`（duration/gravity/motor{kind,component,face,speed,reverse}/study 纯校验与归一）+ `motion_sim(file_path, spec, out_path, mock)`；返回 `{ok,status,code,out_path,saved,bytes,source_unchanged,study,study_created,motion_features,steps,saved_check,mock,text}` |
| `tests/test_v34_fab_motion.py` | 8 项离线测试：三模块 spec 校验/归一、mock（`deck_only`）与路径拒绝、`PROFILE_NOT_FOUND`、三工具 `dispatch`、矩阵 43 项/31 工具/pilot 20/blocked 6/version 1.4 绑定断言、MCP 指令含三工具名 |

### 修改文件

| 文件 | 改动 |
|---|---|
| `pipeline/agent.py` | 新增 `sheetmetal_build`/`weldment_build`/`motion_sim` 包装与 3 条 `TOOL_SPECS`（required：`sheetmetal_build`/`weldment_build` 为 `spec`+`out_path`，`motion_sim` 为 `file_path`+`spec`）、`agent_help` 第 14 条；工具 28→31 |
| `pipeline/agent_mcp.py` | `INSTRUCTIONS` 补 3 个新工具用法（`SERVER_VERSION` 仍 3.4.0） |
| `capabilities.yaml` + `capabilities.json` | `version: '1.3'` → `'1.4'`；新增 `sheetmetal_build`/`weldment_build`/`motion_sim` 三项 pilot 工具；`model.sheetmetal_auto`、`model.weldment_auto`、`assembly.motion_simulation` 由 blocked 升 pilot（写明 evidence/limitation）；`export` 同步（43 项） |
| `tests/test_v31_trust.py`、`tests/test_v32_open_adapters.py`、`tests/test_v33_advisory_adapters.py`、`tests/test_v34_sw_full.py`、`tests/test_reliability.py` | 计数与门禁同步：矩阵 43 项（verified 13 / stable 4 / pilot 20 / blocked 6）、工具 31、`version 1.4`；blocked 门禁样例改用 `model.sweep_loft_rib_draft` 等剩余 6 项 |
| `README.md` | 工具 28→31、矩阵 40→43 项（pilot 20 / blocked 6 / version 1.4）、机制表新增 23–25 行、8.1 blocked 表删 3 项并进升 pilot 表、新增 8.14 真机补全记录、测试结果 148 passed、目录树/边界同步 |

### 测试与验收

- `pytest -q -p no:cacheprovider --deselect tests/test_three_localized.py::test_sw_connection_self_heal`：**148 passed, 1 deselected in 134.50s**（V3.4 原 140 + 补全新增 8）。
- `tests/test_v34_fab_motion.py` + `tests/test_v34_sw_full.py`：**19 passed in 3.61s**。
- `python capabilities.py export && check`：43 项，`{"ok": true}`；矩阵 `{'total': 43, 'verified': 13, 'stable': 4, 'pilot': 20, 'blocked': 6}`。
- 真机经 `agent.dispatch` 三工具均 `ok/status=ok/capability.level=pilot`（结果文件 `E:\WorkBuddyData\workspaces\2026-12-23-16-20-10\_v34_scratch\v34c_dispatch_result.json`）。

### 已知边界（V3.4 补全未接入，保持如实）

- 钣金：仅矩形底板 + x0/x1/y0/y1 直边法兰（0~4 条）；异形轮廓草图、褶边/卷边/转折/闭合角/成形工具/展开 DXF 未接入。
- 焊件：单组矩形闭合路径 + 轮廓库 `.sldlfp` 相对路径/配置名；多组不同型材、非矩形路径、裁剪/延伸、角撑板/顶端盖、焊缝、切割清单未接入；真机仅验证 `iso/square tube.sldlfp` 的 `20 x 20 x 2`。
- 运动算例：引力 + 单个恒速旋转/直线马达 + 时长 + 计算；弹簧/阻尼/力/扭矩/接触/表达式驱动/多马达未接入；只判结果有效性（`GetTime>0` 且 `GetResults(1).IsOutOfDate=False`），不解析/不导出曲线数据；只写装配体副本。
- 完整报告：`D:\deliverables\solidworks-copilot优化参考\2026-12-26\V3.4.0_补全_钣金焊件运动仿真接入报告.md`。

---

## [3.4.0] — 2026-12-26

把真机 SolidWorks 2023 盘点里「已安装但调用次数为 0 的插件 / 设计里没用上的原生功能」逐项真机实测：跑得通的接成 5 个新工具并升 3 项能力，跑不通的照实登记 blocked（fail-closed，不谎报）。不改 V3.0 粮仓、V2 流水线、V3.1–V3.3 既有模块行为；`review.visual_llm`、钣金/焊件自动建模、运动仿真仍 blocked（后三项已由同版 [3.4.0 补全] 接入并真机实测，见上条；`review.visual_llm` 及另外 5 项子项仍 blocked）。

### 真机 SolidWorks 2023 实测（SOLIDWORKS Premium 2023 SP1.0，RevisionNumber 31.1.0，PID 32880）

| 能力 | 真机做法 | 结果 |
|---|---|---|
| `cad_build`（`pipeline/sw_build.py`） | 新建零件逐特征建并回读 | ① 8/8：extrude(−40..40×40×10)=32000 → cut φ8 通孔 31497.35 → linear_pattern n=2 30994.69 → mirror(右视) 29989.38 → fillet R5 29935.73 → chamfer C2 29915.73 → props 图号/名称/材料 → configuration L80；特征树 6 项；保存；② revolve 25132.74 → cut 24877.37（2/2）；③ extrude 60000 → cut 59214.6 → shell 17438.11（3/3）；经 `dispatch("cad_build")` 再验 4/4（50×20×6+φ8 → 5698.41 mm³，属性/配置读回） |
| `sw_export`（`pipeline/sw_export.py`） | 零件 `SaveAs3` 导三格式 + 核对源 SHA；装配体走拒绝 | STEP 36644 B、IGES 87412 B、STL 21084 B，源文件 SHA256 不变；`.SLDASM + step` → `ASSEMBLY_EXPORT_REFUSED` + `CAPABILITY_GAP` + 替代（装配体导 STEP 会让 SW 2023 崩溃，真机复现） |
| `drawing_annotate`（`pipeline/sw_drawing.py`） | 图纸副本追加原生标注/表格并回读 | `base.SLDDRW` 副本：note / gtol 0.05\|A / 粗糙度 3.2 / 焊接符号成功，`prpsheet_note`（该件无属性）与 `hole_table`（草图圆孔）如实 `needs_input`（4/6）；`bracket.SLDDRW` 副本：BOM + 自动球标成功，视图注解 0→3（2/2）；带属性件 `v34_link`：`$PRPSHEET` 读回 `图号=SWC-V34-LINK`、`材料=Q345B`（2/2） |
| `assembly_op`（`pipeline/sw_assembly.py`） | 装配体副本 `AutoExplode` 读回 | 爆炸视图数 0→1、`IsExploded=True`、副本保存、源 SHA 不变；`mate/gear_mate/subassembly/motion_study` → `OPS_INVALID` |
| `sw_addins`（`pipeline/addin_bridge.py`） | 安装目录 + 进程模块表 + `LoadAddIn` | 安装 20 个模块、进程已加载 1 个（`design_check` → `dsgnchku.dll`）、其余 `installed_not_loaded`；不把 `fworks.dll`/`cmotionsw_wrapper.dll` 误判为插件；`probe` 声明许可边界 |

### 真机暴露并当场修复

- `CreateMassProperty2` 偶发返回 None → 回退 `CreateMassProperty`。
- 草图无驱动尺寸 `FeatureRevolve2` 返回 None → 矩形/圆/闭合轮廓统一补驱动尺寸。
- 旋转轴中心线过短（1 mm）`CreateCenterLine` 返回 None 且不建线，旋凸台随之失败 → 轴中心线两端至少延长 12 mm、返回 None 加倍重试、仍失败显式报错；驱动尺寸只标轮廓实线（跳过构造线）。
- `FeatureCut4` 为 28 个参数（29 个 TypeError）；`IFeatureManager` 无 `InsertFeatureShell`，用 `IModelDoc2.InsertFeatureShell`；`FeatureLinearPattern4` 需特征 mark=4、方向边 mark=1；`InsertMirrorFeature` 需特征 mark=1、基准面 mark=2；`IGtol.SetFrameValues2` 为 6 个参数；`AddConfiguration2` 后配置名从 `GetConfigurationNames` 属性读回。
- 多配置文档激活态下 `Create3rdAngleViews2` 返回 False（出图需切回默认配置，记为限制）。

### 新增文件

| 文件 | 行数 | 作用 |
|---|---|---|
| `pipeline/sw_build.py` | 755 | 特征建模总线：`validate_plan` 纯校验（10 类 op + 边界/数量上限）+ `build_part(plan, out_path, mock, keep_open, sw)`；逐特征执行、失败即停不保存、`out_path` 已存在拒绝；返回 `steps/final{bbox_mm,vol_mm3,features,properties,configurations}` |
| `pipeline/sw_export.py` | 116 | `validate_export` / `export_file`：STEP(.step)/IGES(.igs)/STL(.stl)；装配体拒绝 + `CAPABILITY_GAP` + 替代；源 SHA256 前后比对 |
| `pipeline/sw_drawing.py` | 359 | `validate_ops` / `annotate_drawing`：note、prpsheet_note、gtol、surface_finish、weld_symbol、bom、balloons、hole_table；未接入 op（section_view/detail_view/auxiliary_view/centerline/center_mark/datum/dimxpert）→ `OPS_INVALID`；只写副本 |
| `pipeline/sw_assembly.py` | 150 | `validate_ops` / `assembly_op`：仅 `explode`；未接入 op 明确拒绝；只写副本 |
| `pipeline/addin_bridge.py` | 248 | 20 个模块清单 + `classify`/`inventory`/`loaded_modules`/`resolve_addin_dll`/`load_addin_dll`/`tool_sw_addins(list/load/probe)` |
| `tests/test_v34_sw_full.py` | 367 | 11 项离线测试：清单校验 30 条非法特征、导出/标注/爆炸校验与拒绝、插件 classify、工具 28 个、矩阵 40 项、dispatch 5 工具、MCP/VERSION 3.4.0 |

### 修改文件

| 文件 | 改动 |
|---|---|
| `pipeline/agent.py` | 新增 `cad_build`/`sw_export`/`drawing_annotate`/`assembly_op`/`sw_addins` 包装函数、5 条 `TOOL_SPECS`（含 required）、`agent_help` 第 13 条；工具 23→28 |
| `pipeline/agent_mcp.py` | `SERVER_VERSION` 3.3.0 → 3.4.0；`INSTRUCTIONS` 补 5 个新工具 |
| `capabilities.yaml` + `capabilities.json` | `version: '1.3'`；新增 5 工具 pilot + `model.general_topology`/`drawing.gdt_auto_annotate`/`assembly.exploded_view` 升 pilot + 新增 5 项 blocked（`model.sweep_loft_rib_draft`/`model.hole_wizard`/`drawing.view_derived`/`assembly.advanced_mates`/`addin.licensed_modules`）；`export` 同步（40 项） |
| `VERSION` | 3.3.0 → 3.4.0 |
| `tests/test_v31_trust.py`、`tests/test_v32_open_adapters.py`、`tests/test_v33_advisory_adapters.py` | 计数同步：40 项 / pilot 14 / blocked 9 / 工具 28 / 版本 3.4.0 / yaml version 1.3 |
| `README.md` | 标题与第 0 节改 V3.4.0（新增 18–22 行机制表）、第 7 节 28 工具加 V3.4 行、第 8.1 节 40 项与 9 blocked + 升 pilot 表、新增 8.13 真机接入记录、目录树/测试表/结果/边界/版本同步 |

### 测试与验收

- `pytest -q -p no:cacheprovider --deselect tests/test_three_localized.py::test_sw_connection_self_heal`：**140 passed, 1 deselected in 100.77s**（V3.3 基线 129 + V3.4 新增 11）。
- `python capabilities.py export && check`：40 项，`{"ok": true, "issues": []}`。
- 能力矩阵：`{'total': 40, 'verified': 13, 'stable': 4, 'pilot': 14, 'blocked': 9}`。

### 已知边界（V3.4 未接入，如实 blocked）

- 扫描/放样/筋/拔模；异型孔向导（`HoleWizard5` 真机返回 None；孔仍是草图圆，孔表只对异型孔向导孔有效）；剖视/局部放大/向视/中心线/中心符号/基准符号/DimXpert；高级/机械配合、子装配、运动算例；方程式（`GetEquationMgr()` 报「找不到成员」）、传感器、设计表、宏/事件回调、Toolbox 标准件、PDM 集成；各专业插件求解器（需各自许可，仅盘点/显式加载）；装配体自动导出 STEP（会崩溃 → 拒绝）；视觉复核。
- 完整报告：`D:\deliverables\solidworks-copilot优化参考\2026-12-26\V3.4.0_融合交付报告.md`。

---

## [3.3.0] — 2026-12-26

把第二梯队评估里定为「只借思路、不接代码」的 3 个项目，**按评估建议逐项落到系统**（不是只写建议，也不是拷代码）：CADSmith → 实体数值硬校验 `solid_metrics`；Multi-Agent-CAD → 五角色评审链 `role_review`；SOMA → 只留功能路线图文档，仓库不含任何 SOMA 代码。不改 V3.0 粮仓、V2 流水线、V3.2 接入模块的既有行为；`review.visual_llm` 仍为 blocked。

### 真机 SolidWorks 验证补丁（2026-12-26 同日）

首轮真机验证（SolidWorks 2023 SP，RevisionNumber `31.1.0`，COM 早绑定 typelib 31；设计单 `pipeline/specs/bracket_100x80.json`，输出 `D:\deliverables\接收项目\2026-12-23\pipeline_out\bracket_100x80_realmachine_20261226`）暴露并修复 1 处缺陷：

- **修复 `drawing_edit` 在真机 SW 导出图上的保护缺口**：SolidWorks 导出的工程图 DXF 所有实体都在 `0` 层（标题栏「审核/校对/设计/标记/签章…」是 `0` 层 MTEXT，含 `\U+XXXX` 转义），原来只按图层名判定受保护内容，移动「签名」文字被放行。现增加**内容级**受保护实体识别（`PROTECTED_TEXT_TOKENS` + `\U+XXXX` 解码；TEXT/MTEXT/ATTRIB/ATTDEF 文字与 INSERT 块名）+ 计划级拒绝 `PROTECTED_ENTITY` / `PROTECTED_TEXT` + 结果级保存后重读盘比对受保护实体指纹（变了删副本报 `PROTECTED_ENTITY_CHANGED`）。
- 真机复测（`drawings/base.dxf`）：识别受保护实体 18 个；`add_text`/`add_line` 在 `0` 层正常写副本 `base_rev1.dxf`（新增 2、删除 0，原图 SHA 不变，再跑自动 `base_rev2.dxf`）；`move_entity B9（签\U+540D）` → `PROTECTED_ENTITY` 且不留副本。
- 真机全链路证据：`runner.py` 真机 143.66 s / 0 错误 / 配合 9 条全生效 / 干涉 0 处 / 契约复测 22-22；真机 SLDPRT 经 SolidWorks `SaveAs3` 导出 STEP 3 件 → `step_verify` 3×5 项、`solid_metrics` 3×10 项全过（隔离 venv OCP 回读体积与 SW 一致：61964.248 / 48000 / 3600 mm³）；`role_review` 真机输出 verdict pass（22/22 + 实体数值门 6/6、0 分歧）；`fits_check`/`tolerance_chain` 以真机量测尺寸（φ9、100/12）锚定；工具层 `dispatch` 7 个新工具全 ok。
- 边界：SLDASM→STEP 经 `SaveAs3` 导出时 SolidWorks 2023 崩溃（已重启恢复，未重试）；本次 100×80 支架工程图自动尺寸 0 个（3 条 warning → 风险分 6/100、状态 `needs_input`）；标题栏边框 LINE 仍在 `0` 层不做几何区保护。
- 回归：`tests/test_v32_open_adapters.py` 14 项（含新断言）；全量 **129 passed, 1 deselected**；`test_reliability.py` **43/43**。报告：`D:\deliverables\solidworks-copilot优化参考\2026-12-26\V3.3.0_真机SolidWorks验证报告.md`。

### 版本概览

| # | 来源（许可） | 评估建议 | 落地 | 要点 |
|---|---|---|---|---|
| 1 | CADSmith（许可证未核实，只借思路） | 实体生成后先量数值做硬校验；视觉评判需 Anthropic API 暂缓 | `pipeline/solid_metrics.py` + 工具 `solid_metrics` | 硬规则 6 项（BREP 有效/≥1 实体/体积>0/面积>0/包围盒三向>0/面数≥4）+ 可选期望 5 项；数值门不过 `SOLID_METRICS_FAILED`，禁止进视觉评审或交付；`visual_layer` 固定 blocked |
| 2 | Multi-Agent-CAD（MIT，环境冲突只借思路） | 五角色分工、独立评判者、可审计中间产物与修复历史、视觉复核流程 | `pipeline/role_review.py` + 工具 `role_review` | 规划/几何/实现/修复/独立评判五角色各写一份 JSON 到 `<out_dir>/role_review/`；审计报告 + SHA256 清单；修复历史逐轮留痕（默认只诊断，给 `repair_hook` 才修并复测）；评判者只吃 `(out_dir, spec, step_path)` 自己重测；分歧记录、评判者为准 |
| 3 | SOMA（GPL-3.0，不拷代码） | 只当功能路线图参考，不进代码库 | `docs/SOMA_roadmap_功能路线图.md` | 功能方向 + 优先级 + 现状 + 差距 + 合规提醒；无任何 SOMA 代码/资源；路线图功能均标未实现 |

### 新增文件

| 文件 | 行数 | 作用 |
|---|---|---|
| `pipeline/solid_metrics.py` | 209 | `check(file_path, expect=None, tol_mm=0.05, tol_rel=0.005, python=None)`、`render_text()`；复用 `step_verify.measure`（隔离 venv SimpleCADAPI/OCP 只读重开 STEP）；返回 `metrics{brep_valid, solids, faces, edges, vertices, bbox_size_mm, volume_mm3, surface_area_mm2, surface_type_counts, edge_type_counts, center_of_mass}`、`checks[]`、`passed`、`failed`、`visual_layer`、`next_step`；CLI `--expect-bbox --volume-mm3 --area-mm2 --solids --faces --tol-mm --tol-rel --json` |
| `pipeline/role_review.py` | 517 | `review(out_dir, spec=None, step_path=None, repair_hook=None, max_rounds=2, timeout=120)`；五个角色函数 `_role_planner / _role_geometry / _role_executor / _role_repair / _role_judge`；`render_report()` 生成 `audit_report.md`、`render_text()`；CLI `<out_dir> --spec --step --max-rounds --json` |
| `docs/SOMA_roadmap_功能路线图.md` | 35 | SOMA 功能路线图（只作参考）：爆炸视图、剖面、参数滑块、动画、FEM、技能规则包、多格式导出，逐项标优先级/现状/差距/边界；明写 GPL-3.0 不拷贝代码 |
| `tests/test_v33_advisory_adapters.py` | 376 | 12 项单测：数值硬校验（真 STEP + fail-closed）；五角色评审（通过/篡改/修复钩子/未解决/钩子异常/输入非法/STEP 数值门/CLI）；SOMA 路线图与无代码引用；能力矩阵 30 项/工具 23；dispatch；MCP/VERSION 3.3.0 |

### 修改文件

| 文件 | 改动 |
|---|---|
| `pipeline/agent.py`（+47 行） | 新增工具 `solid_metrics(file_path, expect, tol_mm, tol_rel)`、`role_review(out_dir, spec, step_path, max_rounds)`（21→23 个）；`TOOL_SPECS` 两条含描述与参数 schema；`agent_help` 增第 12 条 |
| `pipeline/agent_mcp.py` | `SERVER_VERSION` 3.2.0 → 3.3.0；`INSTRUCTIONS` 补 `solid_metrics`、`role_review` |
| `capabilities.yaml` + `capabilities.json` | `version: '1.2'`；登记 `solid_metrics`（pilot）、`role_review`（pilot），各带 evidence/limitation；`review.visual_llm` 仍 blocked，evidence/limitation 更新为「已建数值门前置与五角色评审挂点，视觉层未接入」；`export` 同步 JSON（30 项） |
| `VERSION` | 3.2.0 → 3.3.0 |
| `tests/test_v31_trust.py` | 计数随登记更新：能力矩阵 `total 30 / verified 13 / stable 4 / pilot 6 / blocked 7`，导出条目 30 |
| `tests/test_v32_open_adapters.py` | 计数与版本随 V3.3 更新：能力矩阵 30 项、`len(TOOL_SPECS)==23`、`SERVER_VERSION=="3.3.0"` |
| `README.md` | 标题/第 0 节改 V3.3.0（新增第 15–17 行机制表）；第 7 节工具表加 V3.3 行（23 个）；第 8.1 节改 30 项/version 1.2；新增 8.11 节（3 项目建议→落地映射、用法、验收数字、命令）；第 10–15 节同步（目录树加 `docs/` 与两新模块、测试表 129、V3.3 边界 6 条、来源 3 项、版本 3.3.0） |

### 新增

#### 1) 实体数值硬校验 `solid_metrics`（CADSmith「实体生成后先量数值」→ 自写）
- 数值门在视觉评判之前：先量数值，硬规则不过直接 `failed/SOLID_METRICS_FAILED`，**禁止进入视觉评审或交付**。
- 硬规则 6 项（不给期望也能判）：`brep_valid`、`has_solid`（≥1）、`volume_positive`、`area_positive`、`bbox_positive`（三向 >0）、`faces_ge_4`。
- 可选期望：`bbox_mm`（降序比 ±`tol_mm` 默认 0.05）、`solids`、`faces`（精确）、`volume_mm3`、`surface_area_mm2`（相对 ±`tol_rel` 默认 0.5%）；未知键 `UNKNOWN_METRIC`、格式错 `BAD_EXPECT`（都 `needs_input`，fail-closed）。
- 文件问题原样透传 `step_verify.measure`：`FILE_NOT_FOUND`/`NOT_STEP`（needs_input）、`STEP_READ_FAILED`/`BACKEND_UNAVAILABLE`/`BACKEND_TIMEOUT`（failed）。
- `visual_layer` 固定 `{status:"blocked", capability:"review.visual_llm"}`：数值过 ≠ 视觉过，不调用任何视觉/LLM API。
- 实测：100×80×10 盒子 STEP → 实体 1、面 6、边 12、顶点 8、bbox [100,80,10]、体积 80000、面积 19600，硬规则 6/6 + 期望 5/5 = 12/12；`--expect-bbox 100,90,10 --faces 8` → 列 `bbox_mm`、`faces` 失败。

#### 2) 五角色评审链 `role_review`（Multi-Agent-CAD 角色分工/独立评判者/可审计产物 → 自写）
- 定位：对**已生成**的输出目录做交付后审计（规划 → 几何 → 实现 → 修复 → 独立评判者），不改模型、不改 DXF；除 `<out_dir>/role_review/` 外不写文件。
- `01_planner.json`：按契约列验收点与期望值（每件板的可读/闭合/包围盒/面积/孔数/孔径/孔在内/标注 + 总重 + 下料单总重 + 交付物），附契约 SHA256。
- `02_geometry.json`：独立子进程重开 DXF 实测（复用 `contract_verify`）；给 `step_path` 则加 `solid_metrics` 数值门。
- `03_executor.json`：清点应交付产物 `report.json` + 3 件 DXF 的存在/字节/SHA256，另记可选产物 `cutlist.json`、`report.md`。
- `04_repair_history.json`：问题单 + 逐轮修复历史。默认只诊断（每项给针对性建议、动作记 `none`）；调用方给 `repair_hook(round, issues, out_dir)` 才调用并复测；钩子抛异常记 `hook_error`；`max_rounds` 0~3（默认 2）；`max_rounds=0` 只留问题单。
- `05_judge.json`：独立评判者只吃 `(out_dir, spec, step_path)`，不复用其它角色结果，自己重新起子进程重测并重算产物指纹，给 `pass/reject`；写明 `independent: true`、`received_only`。
- 汇总：`audit_report.md`（人读）+ `summary.json`；`audit_manifest` 列 6 个文件的字节与 SHA256（单测逐字节核对）。
- 结论：评判者为准；与前面角色不一致记 `disagreements`（`producers_pass_judge_reject` / `producers_issue_judge_pass` / `open_issues_but_judge_pass`）。不通过 `JUDGE_REJECTED`；评判者过但有未解决项 `AUDIT_UNRESOLVED`；输入缺 `NO_OUTPUT_DIR` / `NO_SPEC` / `CONTRACT_INCOMPLETE` / `BAD_ROUNDS`（`needs_input`）。
- 实测：真实历史输出 `pipeline_out\bracket_100x80_20261224_082136` → 五角色 ok、22/22、0 问题、0 轮修复、0 分歧，verdict=pass，审计产物落该目录 `role_review\`；篡改孔径 → `C-01.hole_d_mm` 被几何角色报出、评判者 `JUDGE_REJECTED`；`repair_hook` 改回 → 1 轮修复历史 + 1 条 `producers_issue_judge_pass` 分歧、最终通过。

#### 3) SOMA 功能路线图（GPL-3.0，只作参考，不拷代码）
- `docs/SOMA_roadmap_功能路线图.md`：7 个功能方向（爆炸视图、剖面、参数滑块、动画导出、FEM、技能规则包、多格式导出）逐项标优先级、现状、差距、风险；排期建议；合规提醒。
- 仓库源码（`pipeline/`、`knowledge/`、`rules/`）无任何 SOMA 代码引用（单测核对无 `import soma` / `from soma`）。

#### 4) 工具与能力矩阵
- 智能体工具 21 → **23**：新增 `solid_metrics`、`role_review`。
- 能力矩阵 28 → **30 项**：工具 23 个 = verified 13 / stable 4 / pilot 6 + blocked 7（未变）；`review.visual_llm` 仍 blocked。

### 测试与验收（2026-12-26，Python 3.13.14）

- 新增 `tests/test_v33_advisory_adapters.py`：**12 passed in 49.34s**（含隔离 venv 真生成 STEP）。
- 全量（排除基线既有失败）：**129 passed, 1 deselected in 89.77s**（V3.2 为 117 passed）。
- `tests/test_reliability.py`：**43/43 pass, 0 fail**。
- `capabilities.py check` → `{"ok": true, "issues": [], "missing_tools": [], "unknown_tools": []}`；计数 `{'total': 30, 'verified': 13, 'stable': 4, 'pilot': 6, 'blocked': 7}`。
- 基线既有失败不变：`tests/test_three_localized.py::test_sw_connection_self_heal` 自 V3.0 起失败，本轮未动该测试。

### 已知边界

见 `README.md` 第 13 节「V3.3.0 接入边界」：`solid_metrics` 依赖隔离 venv、硬规则只是底线、视觉层仍 blocked；`role_review` 是审计链不是生成链、默认只诊断不改产物、评判者与几何角色共用同一套确定性检查（不是另一个模型）；SOMA 只有路线图文档、功能未实现；未拷 CADSmith / Multi-Agent-CAD 任何代码；本轮未连真机 SolidWorks。

---

## [3.2.0] — 2026-12-26

把第二梯队评估里点名的 4 个开源项目**实际接入系统**（不是只写调研）：cad-design-review、SimpleCADAPI、datumguard、cad-ai-agent。全部接在 V3.1 的可信交付层（L4）上，给尺寸链补概率与灵敏度、给 STEP 补独立复测、给交付前补 fail-closed 契约复测、给图纸修改补副本守卫。不改 V3.0 粮仓与 V2 流水线既有模型逻辑。

### 版本概览

| # | 来源（许可） | 接入机制 | 模块 | 要点 |
|---|---|---|---|---|
| 1 | cad-design-review（MIT） | 尺寸链蒙特卡洛 + 灵敏度 | `pipeline/tolerance_chain.py` | 默认 20000 样本、固定种子 20261226；均匀/正态（正态必须给 Cpk）；合格率、建模 Cpk、三列灵敏度 |
| 2 | cad-design-review（MIT） | ISO 286-1:2010 / GB/T 1800.1 配合查表与选配 | `pipeline/fits_check.py` + `standards/iso286-1-2010.json` | 0<D≤500、IT5–IT11、孔 33/轴 29 代号；超子集 `needs_input`，不猜 |
| 3 | SimpleCADAPI（Apache-2.0） | STEP 独立复测 | `pipeline/step_verify.py` + `_step_worker.py` | 隔离 venv 子进程只读重开，BRepCheck 有效性 + bbox/体积/面积/拓扑 + 期望比对 |
| 4 | datumguard（MIT，只借做法） | 交付契约复测（fail-closed） | `pipeline/contract_verify.py` + `_dxf_measure_worker.py`，接 `runner.py` / `risk.py` | 独立进程重开下料 DXF 按设计单契约逐项实测；缺件 `CONTRACT_UNVERIFIED`，不符 `CONTRACT_FAILED` |
| 5 | cad-ai-agent（许可未标，只借架构） | DXF 改图守卫 | `pipeline/drawing_edit.py` | 4 种白名单操作只写 `_rev<N>.dxf` 副本；受保护图层两级强制；输出 diff 与指纹 |

### 新增文件

| 文件 | 行数 | 作用 |
|---|---|---|
| `pipeline/fits_check.py` | 286 | `deviations(code, size, hole)`、`calculate(designation, size)`、`recommend(basis, kind, size, min, max)`、`check(payload)`、`render_text()`；CLI：位置参数配合代号 / `--hole --shaft --size` / `--recommend BASIS TYPE --min --max` |
| `pipeline/step_verify.py` | 170 | `backend_python()`（显式 > `SWCOPILOT_STEP_PYTHON` > `2026-12-23\venvs\simplecadapi`）、`measure()`、`verify(path, expect, tol_mm=0.05, tol_rel=0.005)`、`render_text()`；CLI `--expect-bbox --volume-mm3 --area-mm2 --solids --tol-mm --tol-rel --json` |
| `pipeline/_step_worker.py` | 73 | 隔离 venv 探针：`simplecadapi.kernel.ocp_export.export_step_shapes` 不参与，只用 `inspect.brep.inspect_step_rbrepinspection` 读回；`SENTINEL = "__STEP_PROBE__ "` 单行 JSON 回传，OCP 标准输出重定向吞掉 |
| `pipeline/contract_verify.py` | 246 | `contract_from_spec(spec)`、`evaluate(contract, measured, cutlist)`、`verify_dir(out_dir, spec=None)`、`render_text()`；CLI `<out_dir> --spec --json` |
| `pipeline/_dxf_measure_worker.py` | 87 | 独立进程 ezdxf 重开：逐文件闭合外轮廓（面积/包围盒）、圆（直径/位置）、文本、按图层统计；`SENTINEL = "__DXF_MEASURE__ "` |
| `pipeline/drawing_edit.py` | 345 | `PROTECTED_TOKENS`、`is_protected_layer()`、`check_plan()`（干跑）、`apply_plan(src, plan, out_path)`、`render_text()`；CLI `plan src --out --dry-run --json` |
| `standards/iso286-1-2010.json` | 813 | ISO 286-1:2010 公差数据（上游 `RamunasSab/cad-design-review` 的 `references/iso-286-1-2010.json` 原样下载，10.6 KB） |
| `standards/LICENSE.cad-design-review.txt` | 21 | 上游 MIT 许可全文（数据再分发保留） |
| `tests/test_v32_open_adapters.py` | 435 | 14 项单测（覆盖全部 V3.2 模块与集成点，含真 STEP 生成与真实历史输出回放） |
| `E:\...\2026-12-23\venvs\simplecadapi\`（项目外） | — | 隔离 venv：Python 3.13.14 + SimpleCADAPI 2.3.0.post1（安装后约 493 MB）；不入主环境、不进 `requirements.txt` |

### 修改文件

| 文件 | 改动 |
|---|---|
| `pipeline/tolerance_chain.py`（+172 行） | 新增 `DEFAULT_MC_SAMPLES=20000` / `MAX_MC_SAMPLES=1000000` / `DEFAULT_MC_SEED=20261226`；`_mc_setup()` 校验 `mc.samples/seed/dist/cpk/spec/requirement`；`_monte_carlo()` 用 `np.random.default_rng(seed)` 抽样，返回均值/σ/分位/抽样范围/`out_of_spec_pct`/`cpk`/`worst_case_pass`；`check()` 输出增 `mc` 与 `sensitivity`（`variance_pct / worst_case_pct / corr`，按方差贡献降序）；`render_text()` 增三行；`links` 记录带入 `dist`/`cpk` |
| `risk.py`（+19 行） | `WEIGHTS` 增 `contract_fail: 25`、`contract_incomplete: 8`；`BLOCKING` 增 `contract_fail`；`score(..., contract=None)`：契约 `failed` 且无其他阻断时扣 25 并阻断，`needs_input` 扣 8 不阻断 |
| `pipeline/runner.py`（+55 行） | 新增第 5.2 步「交付契约复测（独立进程重开 DXF）」写 `report["contract_verify"]`；`compute_delivery` 把契约 `failed` 写进 `errors`、`needs_input` 写进 `warnings` 并传 `contract=` 给 `risk.score`；`_write_report` 增契约行；`write_delivery_files` 的 `delivery_status.json` 增 `contract{status,code,passed,failed,detail,source}`，`code` 判定增 `CONTRACT_FAILED`，`delivery_blocked.json` 的 `next_actions` 在 `CONTRACT_FAILED` 时追加核对指引 |
| `pipeline/agent.py`（+90 行） | 新增工具 `fits_check` / `step_verify` / `contract_verify` / `drawing_edit`（17→21 个）；`tolerance_chain_check` 透传新字段并附文本；`agent_help` 补第 10/11 条；`result_summary` 增交付契约复测行 |
| `pipeline/agent_mcp.py` | `SERVER_VERSION` 3.1.0 → 3.2.0；`INSTRUCTIONS` 补 4 个新工具、尺寸链新字段与状态说明 |
| `capabilities.yaml` + `capabilities.json` | `version: '1.1'`、`updated: 2026-12-26`；`tolerance_chain_check` 证据/限制更新；登记 `fits_check`（stable）、`step_verify` / `contract_verify` / `drawing_edit`（pilot），每条带 evidence 与 limitation；`export` 同步生成 JSON 镜像（28 项） |
| `VERSION` | 3.1.0 → 3.2.0 |
| `requirements.txt` | 追加 `numpy>=1.26  # 尺寸链蒙特卡洛抽样（V3.2）` |
| `tests/test_v31_trust.py` | 两处硬编码随登记数更新：能力矩阵计数改为 `total 28 / verified 13 / stable 4 / pilot 4 / blocked 7`，导出条目 28 |
| `README.md` | 标题与第 0 节改 V3.2.0；第 7 节工具表 17→21；第 8 节补 8.4 契约扣分、8.7 蒙特卡洛+灵敏度、8.8 落盘新字段、新增 8.10 接入表与验证命令；第 10–15 节同步（目录树、测试表 117、V3.2 边界 8 条、来源 4 项、版本 3.2.0） |

### 新增

#### 1) 尺寸链蒙特卡洛 + 灵敏度（cad-design-review → `tolerance_chain.py`）
- 默认各环独立均匀分布 `U(−tol_minus, +tol_plus)`（σ = 总公差 / √12）；`"dist":"normal"` 须显式给 `"cpk"`（σ = 半公差 / (3·Cpk)），**缺 Cpk 判 `needs_input`，不设默认**。
- 固定种子可复现；`samples` 默认 20000、上限 1000000；非法样本数/种子/分布名判 `needs_input`。
- 给 `spec:{value,tol}` 或 `requirement:{min,max}` 时返回 `out_of_spec_pct`、建模 `cpk`、`worst_case_pass`；超差进 `warnings`。
- 灵敏度每环给 `variance_pct`（σi²/Σσ²）、`worst_case_pct`（Ti/ΣT）、`corr`（与闭环值的皮尔逊相关系数），按方差贡献降序——直接告诉设计者哪一环最该收紧。
- 实测（内置样例，20000 样本）：σ 0.035419（理论 0.035590），灵敏度 段2 65.8% / 槽 23.7% / 段1 10.5%；`spec 66±0.12` → 合格率 100%、Cpk 1.126。

#### 2) ISO 286 配合查表与选配（cad-design-review 数据 → `fits_check.py`）
- 已验证子集：0 < D ≤ 500 mm、IT5–IT11，孔 33 个 / 轴 29 个基本偏差代号；偏差计算用 `Decimal`，按标准公式处理 j/js 与 k/m/n/p/r/s 的 Δ 修正。
- `calculate` 返回孔/轴上下偏差（µm）、极限尺寸（mm）、有符号间隙/过盈（µm 与 mm）、配合类型 `clearance / transition / interference`；`recommend` 按基准制 × 配合类型 × 尺寸区间筛 `first_choice` 候选，无候选 `NO_MATCH_IN_VERIFIED_SUBSET`。
- 已知值核对：φ50 H7/g6 → 孔 [0,+25]、轴 [−25,−9] µm，间隙 [9,50] µm；H7/k6@50 → [−18,+23]（过渡）；H7/p6@25 → [−35,−1]；H7/s6@50 → [−59,−18]（过盈）；`H13/g6`、`H7/z9`、D=600 全部被拒（闭世界，不编值）。

#### 3) STEP 独立复测（SimpleCADAPI → `step_verify.py`）
- 只认磁盘上的 STEP 文件，隔离 venv 子进程只读重开，不回写、不改模型。
- 返回：`valid`（BRepCheck）、实体数、`bbox_size_mm`、`volume_mm3`、`surface_area_mm2`、面/边类型统计。
- 给 `expect` 时逐项比对（`bbox_mm` 降序比允差 `tol_mm` 默认 0.05 mm；`volume_mm3`/`surface_area_mm2` 相对允差 `tol_rel` 默认 0.5%；`solids` 精确相等），未知期望键 `UNKNOWN_EXPECT`（`needs_input`）。
- 失败闭世界：BREP 无效/无实体/实测不符 → `failed/STEP_CHECK_FAILED`；垃圾文件 → `failed/STEP_READ_FAILED`；文件不存在 → `needs_input/FILE_NOT_FOUND`；venv 缺失 → `failed/BACKEND_UNAVAILABLE`；超时 → `failed/BACKEND_TIMEOUT`。
- 实测：100×80×10 长方体 STEP（15488 字节）→ 1 实体、6 面 12 边 8 顶点、bbox [100,80,10]、体积 80000、面积 19600，全部通过；改期望即列失配项。

#### 4) 交付契约复测（datumguard 模式 → `contract_verify.py` + `runner.py` + `risk.py`）
- `contract_from_spec(spec)` 从设计单取三件板（C-01 底板 / C-02 立板 / C-03 三角筋板）的 `bbox_mm`、`t_mm`、`qty`、`holes_n`、`hole_d_mm`、`outline_area_mm2`、`net_area_mm2`、标注关键字与单重，外加 `total_kg`。
- 独立子进程（ezdxf）重开下料 DXF 实测；`evaluate()` 逐项比：可读、外轮廓闭合、包围盒、轮廓面积、孔数、孔径、孔在轮廓内、标注文本、单重、与 `cutlist.json` 总重对账。
- fail-closed：缺 DXF → `failed/CONTRACT_UNVERIFIED`；实测不符 → `failed/CONTRACT_FAILED` 并列 `failed` 项与期望/实测；未给设计单 → `needs_input/NO_SPEC`；目录不存在 `NO_OUTPUT_DIR`。
- 接进交付链：`run_pipeline` 在第 5.2 步自动跑；失败写 `report["errors"]` 并让 `delivery_status.json` 的 `code=CONTRACT_FAILED`、`delivery_blocked.json` 带核对指引；`risk.score` 新增 `contract_fail`（25，阻断）与 `contract_incomplete`（8）。
- 实测：真实历史输出 `pipeline_out\bracket_100x80_20261224_082136` **22/22 项通过**（0.9197 kg 对 `cutlist.json` 0.9198 kg）；改孔径 5.0、改轮廓、删标注均 `CONTRACT_FAILED`；缺 DXF `CONTRACT_UNVERIFIED`。

#### 5) DXF 改图守卫（cad-ai-agent 架构 → `drawing_edit.py`）
- 只认 4 种白名单操作：`add_text / add_line / move_entity / delete_entity`，最多 200 条，其余 `UNSUPPORTED_OP`；`add_*` 必须给图层。
- 受保护图层两级强制：① 计划校验阶段命中 `PROTECTED_TOKENS`（TITLE/SEAL/REVISION/TITLEBLOCK/STAMP/BORDER/FRAME/SIGNATURE 与 标题栏/图框/会签/盖章/签章/签署/审核/批准/修订/签名/签字）→ `PROTECTED_LAYER`；② 保存副本后重新打开，比对受保护图层几何指纹（签名计数 + 每层 SHA256），变了就删副本并判 `failed/PROTECTED_LAYER_CHANGED`；原图 SHA256 前后不一致 → `failed/SOURCE_CHANGED`。
- 只写副本：默认 `<原名>_rev<N>.dxf`（自动递增不覆盖），显式 `out_path` 等于原图 → `OVERWRITE_REFUSED`，目标已存在 → `OUTPUT_EXISTS`；`--dry-run` 只校验不写盘。
- 返回 `diff{added, removed, by_layer, samples}` 与 `protected{layers, unchanged, sha256}`、前后 SHA256。
- 实测：受保护层上加/移/删全部拒绝且不留副本；合法 4 条操作只改副本，`protected.unchanged=True`，原图 SHA256 不变；再改一次自动出 `_rev2.dxf`。

#### 6) 工具与能力矩阵
- 智能体工具 17 → **21**：新增 `fits_check`、`step_verify`、`contract_verify`、`drawing_edit`。
- 能力矩阵 24 → **28 项**：工具 21 个 = verified 13 / stable 4 / pilot 4 + blocked 7（未变）。

### 修复

- `tolerance_chain` 校验顺序：`tol_total` 原来在 `_mc_setup` 里被提前引用（`KeyError`），改为在函数内按 `tol_minus + tol_plus` 现算。
- 尺寸链「正态分布缺 Cpk 不报错」：`links` 记录原先丢掉 `dist`/`cpk`，已带入，实测缺 Cpk 正确返回 `needs_input`。
- `step_verify.backend_python` 首次实现把非 Windows 路径拼成 `bin/bin/python`、`_step_worker` 误用 `box`（需 `box.wrapped`）与不存在的 `simplecadapi.__version__`，均已修正并实跑通过。

### 测试与验收（2026-12-26，Python 3.13.14）

- 新增 `tests/test_v32_open_adapters.py`：**14 passed in 15.00s**。
- 全量（排除基线既有失败）：**117 passed, 1 deselected in 39.72s**（V3.1 为 103 passed）。
- `tests/test_reliability.py`：**43/43 pass, 0 fail**。
- `capabilities.py check` → `{"ok": true, "issues": [], "missing_tools": [], "unknown_tools": []}`；计数 `{'total': 28, 'verified': 13, 'stable': 4, 'pilot': 4, 'blocked': 7}`。
- 基线既有失败不变：`tests/test_three_localized.py::test_sw_connection_self_heal` 自 V3.0 起失败，本轮未动该测试。

### 已知边界

见 `README.md` 第 13 节「V3.2.0 接入边界」：配合表只覆盖已验证子集；蒙特卡洛为建模抽样、Cpk 为建模值；STEP 复测依赖隔离 venv；契约只核对 DXF 可独立量出的量；改图只支持 DXF 4 种白名单操作；cad-ai-agent 许可未标只借架构未拷代码；本轮未连真机 SolidWorks。

---

## [3.1.0] — 2026-12-26

把 GitHub 调研的 4 个同类项目（wzyn20051216/solidworks-automation-skill、Haruhi764/OmniSolidWorks-Skill、vanyu0710/Varen-AI-CAD、almightyshui/Mechanical-AI-Skill）的可借鉴做法**逐项融进系统**（只借设计思路，不拷代码）。不改 V3.0 粮仓与 V2 流水线既有模型逻辑。V3.1 的定位是**可信交付层**：解决「工具跑完 ≠ 任务完成」——每个结果带统一状态、带证据、可追溯，门禁不过拒绝交付并输出结构化失败报告。

### 版本概览

| # | 机制 | 模块 | 要点 |
|---|---|---|---|
| 1 | 能力矩阵（四级标签） | `capabilities.yaml` / `capabilities.py`（`capabilities.json` 镜像） | 24 项 = 17 工具（verified 13 / stable 3 / pilot 1）+ 7 项 blocked；未登记或 blocked → `CAPABILITY_GAP` |
| 2 | 统一状态词表 | `trust.py` | `ok / needs_input / deck_only / failed`，全部工具与体检结果统一带 `status` |
| 3 | 结构化 Trace | `trust.py` + `pipeline/runner.py` | 每步 name/status/耗时/输入指纹，落 `trace.json` |
| 4 | 交付新鲜度门禁 | `freshness.py` | 本轮未重写的旧文件 → `STALE_ARTIFACT` 拒绝交付；空目录 `NO_ARTIFACTS`；缺目录 `NO_OUTPUT_DIR` |
| 5 | 交付清单与回读 | `freshness.py` | `artifacts.json`（路径/字节/mtime/SHA256）+ `verify` 查缺件/篡改 |
| 6 | 0–100 风险分 | `risk.py` | 确定性加权、因子可解释；命中阻断因子 → `failed` |
| 7 | 图纸追加 4 项检查 | `drawing_check.py` | `X-BOM-BALLOON` / `X-DUP-DIM` / `X-FRAME-BOUNDS` / `X-CHAIN` |
| 8 | 知识库溯源与人工审核 | `knowledge/provenance.py` | 83 条内容 SHA256；默认全部 `pending_human_review`，人工 `approve --by` 才算已审核 |
| 9 | 尺寸链 / 公差累积 | `pipeline/tolerance_chain.py` | 极值法 + 均方根法（±3σ 假设）+ MMC 位置度奖励公差 |
| 10 | 审批审计链与失败报告 | `pipeline/runner.py`、`pipeline/agent.py` | 确认后先落 `approval.json` 绑定设计单指纹；失败落 `delivery_blocked.json` |

### 新增文件

| 文件 | 作用 |
|---|---|
| `capabilities.yaml` | 能力矩阵**源文件**（人读/评审版，PyYAML）：v1.0，24 项（17 工具 + 7 blocked），每条带 `kind / level / title / evidence / limitation`；顶部 `policy` 写明「Tool success != Task success」 |
| `capabilities.json` | 能力矩阵**机器镜像**（与 YAML 同内容，由 `python capabilities.py export` 同步，单测断言一致） |
| `capabilities.py` | 矩阵加载（优先 YAML、缺失回落 JSON）、`gate(id)` 门禁、`validate(tool_names)` 工具↔登记双向校验、`matrix()`、`render_text()`、`export()`；CLI：全量/过滤查询、`export`、`check` |
| `trust.py` | `STATUSES` 四态、`from_bool / from_overall / from_legacy / normalize`、`sha256_text / sha256_obj / sha256_file`、`is_sw_unavailable(exc)`、`Trace`（`add / span / to_dict / write / summary`） |
| `freshness.py` | `snapshot()`、`manifest()`、`write_manifest()`、`check()`、`verify_manifest()`；CLI `verify <out_dir>` |
| `risk.py` | `WEIGHTS`、`BLOCKING`、`LEVEL_BOUNDS`、`level_of()`、`score()`、`render_text()` |
| `pipeline/tolerance_chain.py` | 尺寸链 `check(chain)`（极值法 + RSS + 各环贡献比）、`position_bonus()`（MMC）；CLI 读 JSON 或内置样例 |
| `knowledge/provenance.py` | `content_hash()`、`stamp()`、`verify()`、`approve()`、`revoke()`、`_backup()`；CLI `verify / stamp / approve / revoke` |
| `tests/test_v31_trust.py` | 22 项单测：覆盖 V3.1 全部新增模块与集成点（含 3 项缺口收尾：YAML 源与 JSON 镜像一致、dfm 的 status+risk、review 的 status+risk） |
| `tests/test_reliability.py` | 43 个可靠性场景（12 正常 N01–N12 + 31 故障注入 F01–F31），4 个 pytest 汇总用例 |
| `knowledge/backups/kb_20261226_105847.json` | 首次给 kb.json 打指纹前的自动备份（原件 55 KB） |

### 修改文件

| 文件 | 改动 |
|---|---|
| `drawing_check.py`（+210 行） | 抽取尺寸时保留文本坐标 `xp/yp`；新增 `drawing_extra()` 与 4 项检查；`check(pdf, truth, tol, extra)` 增 `extra` 参数、返回 `status` 与 `extra_checks`；`render_md` 追加「图纸追加检查（V3.1）」表；CLI 增 `--extra` |
| `pipeline/runner.py`（+162 行） | 开头 `before = freshness.snapshot(out_dir)` 与 `run_start`；建 `trust.Trace`；审批核验；新增「5.1 交图体检」步骤（每张 PDF 跑 `drawing_check.check` 并落 `drawing_checks/<label>.json`）；`compute_delivery()`；`write_delivery_files()`；报告头新增交付状态/风险分/新鲜度 |
| `pipeline/agent.py`（+159 行） | 新增工具 `capability_matrix` / `tolerance_chain_check` / `kb_provenance`（12→14→17 个）；`dispatch` 统一附 `status` 与 `capability`、未知工具 `CAPABILITY_GAP`、异常分 `deck_only`/`failed`；`run_pipeline` 确认后写 `approval.json`、SW 不可用降级 `deck_only`；`parse_requirement / check_drawing / dfm_check / preflight_check / kb_search / read_report` 补 `status`；`result_summary` 增交付状态与风险分；`dfm_check` 透传 `risk`、JSON 解析失败补 `status` |
| `pipeline/agent_mcp.py` | `SERVER_VERSION` 2.1.0 → 3.1.0；`INSTRUCTIONS` 补 3 个新工具与状态词表说明 |
| `dfm.py` | `check_params()` 返回增 `status` + `risk`（NG 每条 10 分；全合格 `ok`/0 分；部分未评 `needs_input` 且不把「未评」当通过）；`render_md` 首屏加「交付状态｜风险分」行 |
| `review.py` | `weekly_stats()` / `hit_rate_compare()` / `build_report()` / `api_summary()` 增统一 `status` + `risk`：失败记录按错因计警示（每类 +2 分，最多 10 类）；无数据 `needs_input` 不编造；命中率倒退或未满命中记警示；`build_report` 落 `review_status.json`；两份 Markdown 末尾带状态/风险分行 |
| `requirements.txt` | 新增 `pyyaml>=6.0`（读 `capabilities.yaml`） |
| `delivery_gates.py` | `evaluate()` 返回增 `status`（pass → ok，fail → failed，其余 needs_input） |
| `knowledge/kb.json` | 83 条全部追加 `content_sha256 / review_status="pending_human_review" / reviewed_by=null / reviewed_at=null`，顶层加 `provenance` 元块；条目内容未改 |
| `knowledge/kb_search.py` | `format_entry` 显示审核状态与内容指纹前 16 位；`--verify` 调 `provenance.verify` |
| `README.md`、`CHANGELOG.md` | 重写为 V3.1.0 完整版（结构重排，内容全量保留；本次备份见 `D:/deliverables/接收项目/2026-12-23/backup/README_CHANGELOG_before_rewrite_20261226/`） |
| `VERSION` | 3.0.0 → 3.1.0 |

### 新增

#### 1) 能力矩阵（四级标签）`capabilities.yaml` 源 + `capabilities.json` 镜像 + `capabilities.py`
- 24 项能力：17 个工具 = **verified 13**（agent_help / sw_status / manual_guide / manual_plan / parse_requirement / run_pipeline / check_drawing / dfm_check / gdt_lookup / kb_search / preflight_check / read_report / list_outputs）+ **stable 3**（install_material_lib / capability_matrix / kb_provenance）+ **pilot 1**（tolerance_chain_check）+ **blocked 7**（model.general_topology、model.sheetmetal_auto、model.weldment_auto、drawing.gdt_auto_annotate、assembly.exploded_view、assembly.motion_simulation、review.visual_llm）。
- 等级定义写入文件：verified = 有离线确定性测试 + 真机/实跑日志证据；stable = 有离线测试未真机全链路复核；pilot = 逻辑与单测通过但缺真实项目样本校准；blocked = 明确不支持，返回 `CAPABILITY_GAP` 并给替代路径。
- `validate(tool_names)` 双向核对「工具 ↔ 登记」：登记了但不存在的工具、存在但未登记的工具都列出；`gate(id)` 对 blocked/未登记返回 `{"allowed": false, "code": "CAPABILITY_GAP", "reason", "alternative"}`。
- 智能体新工具 `capability_matrix(query)`；`dispatch` 对未知工具返回 `code=CAPABILITY_GAP`（不谎报成功），每个结果附 `capability: {id, level}`。
- 修正能力矩阵中 `manual_guide` 的证据文案：实际操作步骤库为 `GUIDE_LIBRARY` 14 主题（含钣金/焊件）+ 报错速查 10 条 + GB 孔规格 + GD&T，原文误写 17 主题。
- 源文件落地为 `capabilities.yaml`（与 `capabilities.json` 内容一致）：`load()` 优先读 YAML、缺失回落 JSON；`export()` 同步写两份；CLI 增 `export` / `check`；新增依赖 `pyyaml>=6.0`。

#### 2) 统一状态词表 + 结构化 Trace `trust.py`
- `STATUSES = ("ok", "needs_input", "deck_only", "failed")`；`from_overall`（pass/ok/all_passed→ok，fail/failed/ng→failed，warn/manual/partial/needs_input→needs_input）、`from_bool`、`from_legacy`（need_confirm→needs_input；ok→ok 否则 failed）、`normalize`。
- `is_sw_unavailable(exc)`：异常文本含 solidworks/sldworks/rpc/win32com/coinitialize/没有检测到正在运行/连不上/activeobject 等 → 判为「连不上 SW」可降级。
- `Trace`：`run_id / producer / started_at / total_ms / total_steps / failed_steps / status / steps[]`，每步 `seq / name / status / elapsed_ms / inputs_sha256 / detail`；`span()` 上下文管理器记录耗时且不吞异常；`write()` 落 JSON；`summary()` 输出一行摘要。
- 接入：`dispatch` 全部结果带 `status`；`dfm.check_params`、`delivery_gates.evaluate`、`drawing_check.check`、`runner` 报告、`run_pipeline` 均输出统一 `status`。
- `run_pipeline`：SolidWorks 连不上 → 返回 `status=deck_only, code=SW_UNAVAILABLE` + `manual_plan` 手动步骤，注明「未建模、未出图、未伪造成功」；其他异常 `failed`。

#### 3) 交付新鲜度门禁 + 交付清单 `freshness.py` + `pipeline/runner.py`
- `snapshot(out_dir)`：相对路径（posix）→ `{bytes, mtime, sha256}`；排除 `artifacts.json`、`delivery_status.json`、`delivery_blocked.json`、`~$*`。
- `check(out_dir, before, run_start, slack_s=2)`：「本轮前已存在且 sha256 与 mtime 均未变」或「mtime 早于 run_start−slack_s」→ `STALE_ARTIFACT` 拒绝交付；空目录 `NO_ARTIFACTS`；目录不存在 `NO_OUTPUT_DIR`；通过时 `checked` 为文件数。
- `write_manifest` / `verify_manifest`：`artifacts.json`（`generated_at / count / artifacts[{path, bytes, sha256, mtime}] / meta`）；回读发现 `NO_MANIFEST` / `MANIFEST_MISSING` / `MANIFEST_TAMPERED`。
- `runner`：开头快照 → 结束 `compute_delivery()` 把新鲜度失败写入 `report.errors`、汇总风险分、写 `report.status / risk / freshness` → `write_delivery_files()` 落 `trace.json` / `artifacts.json` / `delivery_status.json`，`failed` 时落 `delivery_blocked.json`（`code / failed_stage / errors / next_actions`）。
- `runner` 新增「5.1 交图体检」步骤：对每张生成的工程图 PDF 跑 `drawing_check.check()`，写 `drawing_checks/<label>.json` 并纳入风险分。

#### 4) 0–100 风险分 `risk.py`
- `WEIGHTS`：error 25 / warning 2 / gate_fail 25 / gate_warn 8 / gate_manual 3 / dfm_ng 10 / drawing_missing 12 / drawing_mismatch 12 / drawing_fail 20 / extra_fail 12 / extra_warn 6 / interference 20 / stale 40 / unreviewed_kb 2。
- `BLOCKING = {error, gate_fail, drawing_missing, drawing_mismatch, drawing_fail, extra_fail, interference, stale}`；命中任一 → `status=failed`；否则总分 > 0 → `needs_input`，0 分 → `ok`；分数封顶 100。
- 等级 `LEVEL_BOUNDS`：low 0–19 / medium 20–49 / high 50–79 / critical 80–100。输出 `{score, level, status, blocking, factors[{code, points, detail}], max}`。

#### 5) 图纸追加 4 项确定性检查 `drawing_check.drawing_extra()`
- `X-BOM-BALLOON`：BOM 序号 ↔ 图上气泡一一对应（缺气泡 / 多气泡 / BOM 项缺序号 → fail）。
- `X-DUP-DIM`：同值同上下文或同位置重复标注 → warn。
- `X-FRAME-BOUNDS`：带坐标标注位置 `xp/yp < 0.02` 或 `> 0.98`（越出纸面）→ fail。
- `X-CHAIN`：各段之和 ≠ 总尺寸 → fail；总 = 各段之和（封闭尺寸链）→ warn；段值非数值 → fail。
- 数据来源 `extra={bom, balloons, chains, frame}`（可写在 `truth` 内）；没给的数据标 `manual` 不臆断；`check()` 返回 `extra_checks{items, status}` 与总体 `status`；非图纸垃圾文件判 fail。

#### 6) 知识库溯源与人工审核 `knowledge/provenance.py` + `kb.json`
- 83 条全部打 `content_sha256`（`id/cat/standard/title/summary/keywords/file/source` 8 字段键排序规范指纹）+ `review_status`（默认全部 `pending_human_review`）+ `reviewed_by / reviewed_at`；`kb.json` 顶层加 `provenance` 元块（version / updated / fields / default_status / policy）。
- 审核三态：`pending_human_review → reviewed / revoked`；`verify / stamp / approve --by / revoke --by`；`approve` 必须给审核人且校验指纹；每次写前自动备份到 `knowledge/backups/kb_YYYYMMDD_HHMMSS_ffffff.json`。
- `kb_search.format_entry` 显示「审核: 待人工复核 / 已人工审核 / 审核已撤销｜内容指纹: …」；`kb_search --verify`；智能体新工具 `kb_provenance(entry_id)`；`kb_search` 文本首行注明已审核/待复核条数并返回 `review_status`。

#### 7) 尺寸链 / 公差累积 `pipeline/tolerance_chain.py`
- 极值法：`ES0 = Σ增环 ES − Σ减环 EI`、`EI0 = Σ增环 EI − Σ减环 ES`、`T0 = ES0 − EI0`；均方根法 `T0 = sqrt(Σ Ti²)`（±3σ、各环对称独立分布假设，未乘分布系数）；各环 `contrib_pct`。
- `dir` 接受 `1 / -1 / "+" / "-" / "增环" / "减环" / "inc" / "dec"`。
- 缺字段 → `needs_input` 列 `missing`；负公差或公称 ≤ 0 → `failed` 且 `code=INVALID_CHAIN`；空 / 非对象 → `needs_input`；不补默认数。
- `position_bonus(geo_tol, actual_size, mmc_size, internal_feature=False)`：MMC 位置度奖励公差（孔/轴）。
- 智能体新工具 `tolerance_chain_check(chain)`（标 `pilot`）。

#### 8) 审批审计链 `approval.json`
- `run_pipeline(confirmed=True)` 先落 `approval.json`（`mode=chat_confirmed`、`confirmed=True`、`confirmed_by=user_chat`、`confirmed_at`、`spec_sha256`、`spec_path`），写入失败直接 `failed` 不建模。
- `runner` 读已有审批记录核验 `spec_sha256 == sha256(设计单)`，不一致或记录损坏 → 记入 `report.errors` 拒绝交付；无审批记录的 CLI 直跑记 `mode=cli_direct, confirmed_by=human_cli`。

#### 9) 缺口收尾补丁（同日）：`capabilities.yaml`、`dfm.py` 与 `review.py` 接入状态词表与风险分
- 能力矩阵补齐用户点名的 YAML 文件：`capabilities.yaml` 为源，`capabilities.json` 为镜像，`export` 同步，单测断言两份相等。
- `dfm.check_params()` 接入 `risk.score(dfm=...)`：每条 NG +10 分（如 4 条 NG → 40 分 / `medium` / `needs_input`）；全合格 0 分 `ok`；只填部分参数（`partial`，NG=0，skip>0）→ 0 分但 `status=needs_input`（未评≠通过）；入参非对象 → `needs_input`；`render_md` 与智能体 `dfm_check` 透传 `risk`。
- `review.py` 接入 `risk.score`：周表失败记录按错因计警示（每类 +2 分，最多 10 类；如 2 类失败 → 4 分 / `low` / `needs_input`）；空日志 `needs_input` 且 0 分；命中率对比在「改后低于改前」或「改后仍有未命中」时记警示，当前 18/18 全命中 → `ok` / 0 分；`build_report()` 合并两份结果为总 `status` + `risk` 并落 `review_status.json`；`api_summary()` 返回 `status` 与 `risk`；两份 Markdown 末尾加状态/风险分行。

### 变更

- `pipeline/agent.py` 工具数 14 → 17；`agent_mcp.py` `SERVER_VERSION` 2.1.0 → 3.1.0。
- `dfm.check_params`、`delivery_gates.evaluate`、`drawing_check.check`、`run_pipeline` 的返回在原有字段之外追加 `status`（原有字段与调用方式保持兼容）。
- `runner` 报告头新增「交付状态」「风险分」「交付新鲜度」行；`read_report` 读到 `delivery_status.json` 时追加交付状态与风险分。
- `kb_search` 输出新增审核状态与内容指纹行；`kb.json` 只追加字段，不改条目内容。
- `README.md`、`CHANGELOG.md` 由累积式补丁重写为完整文档；旧版原件已备份。
- 新增第三方依赖 `pyyaml>=6.0`（仅用于读能力矩阵 `capabilities.yaml`；YAML 缺失时自动回落 `capabilities.json`，无 PyYAML 也可跑）。

### 测试与验收（2026-12-26，Python 3.13.14 全依赖环境）

- `python -m pytest -q --deselect tests/test_three_localized.py::test_sw_connection_self_heal` → **103 passed, 1 deselected in 25.97s**（既有 77 + `test_v31_trust.py` 22 + `test_reliability.py` 4 个汇总用例）。
- 缺口收尾实测：`dfm.check_params` 合规 → `/100 0 分 ok`，4 条 NG → `40/100 medium needs_input`，只填 wall_mm → `needs_input` 0 分；`review.weekly_stats` 空日志 → `needs_input` 0 分，2 类失败合成日志 → `4/100 low needs_input`；`hit_rate_compare` 18/18 → `ok` 0 分；`build_report` 产出 `review_status.json`。
- `python tests/test_reliability.py` → **`RELIABILITY: 43/43 pass, 0 fail`**（12 正常 + 31 故障注入）。
- 能力矩阵：`{'total': 24, 'verified': 13, 'stable': 3, 'pilot': 1, 'blocked': 7}`；`validate()` → `{"ok": True, "issues": [], "missing_tools": [], "unknown_tools": []}`；`python capabilities.py` 可读全量清单。
- 知识库溯源：`python knowledge/provenance.py verify` → 83 条全部打标；`reviewed 0 / pending 83 / revoked 0 / unstamped 0 / mismatch 0`（默认不冒充已审核）。
- 尺寸链样例：公称 66，极值 +0.10 / −0.10 → T 0.20；RSS T 0.123288；贡献比 50% / 30% / 20%。
- 基线既有失败：`tests/test_three_localized.py::test_sw_connection_self_heal` 在 V3.0 基线即失败（`assert len(made)==2` 实得 3；`_state_safe` 重连路径差异），与 V3.1 无关，未修改该测试，跑全量时显式排除。
- 环境提示：系统 `Python311` 缺 reportlab，跑 `tests/test_drawing_check.py` 会收集报错；用 `.workbuddy\binaries\python\envs\default\Scripts\python.exe`（3.13.14）。

### 已知边界

- 7 项 blocked 能力未实现，调用只返回 `CAPABILITY_GAP` 与替代路径。
- 新鲜度门禁按「本轮是否重写 + 时间戳」判定：能识别旧文件未动与时间戳早于本轮，识别不了「重写了但内容仍是旧数据」。
- 风险分为确定性加权，非统计模型；尺寸链 RSS 按 ±3σ 对称独立分布假设，量产后须用实测数据校准。
- 图纸追加 4 项检查只在调用方提供 BOM/气泡/尺寸链数据时生效，否则标 `manual`；依赖 PDF 文本层坐标，扫描件无效。
- 知识库 83 条默认全部 `pending_human_review`，须人工 `approve` 才算已审核依据。
- V3.1 全部为离线单测 + 故障注入验收，未连接真机 SolidWorks 实跑；`deck_only` 降级路径由单测覆盖。
- `dfm` 与 `review` 的风险分是同一套 `risk.WEIGHTS` 的确定性映射：DFM 的 NG 不阻断交付（只 +10 分/条 → `needs_input`）；复盘失败按错因每类 +2 分，不代表质量统计显著性。

---

## 历史版本

## [3.0.0] — 2026-12-25
V2.9 之后两项增量（不改 V2.9 柱间支撑构造与 V2.8 全部整改）：① 节点板 φ18 孔由「图纸/清单说明」升级为**模型真实通孔**（96 个）；② 新增**柱间支撑复核计算书**（初版，输入参数可替换 JSON）。

### 1) 节点板 φ18 通孔实建（`pipeline/grain_silo.py` + `build_silo_bolted.py`）
- DEFAULTS 增 `brace_hole_sides=36`；新增 `hole_poly(c)`（n / 外接圆 R / 单孔面积）与 `hole_loop(s,y,c)`；`brace_layout()` 每块节点板增 `holes` 字段（= 锚点 anchors，与穿螺栓同源），返回值附 `hole` 参数；下料表节点板备注标「通孔已建实体」。
- `_poly3d(d, pts_mm, thick_mm, label, holes_mm=None)`：同一 3D 草图内画外轮廓 + 孔环（36 边）→ `InsertPlanarRefSurface()`（带内环成孔）→ `FeatureBossThicken` 一次加厚出真实通孔。验证探针：4 孔板 151 面、2 孔板 78 面、体积与理论差 0.0 mm³。
- 孔形：正 36 边形近似圆孔，内切圆 φ18（对边 18.00，外接 φ18.07），单孔面积 255.12 mm²（π×9² 的 100.3%）；96 孔（纯横撑 16×2 + 共用 16×4）扣材料 293,894.7 mm³ = 2.307 kg。
- 32 块板实测面数 16×78 + 16×151（孔壁面 3,456 个）；实体总数不变 **864**（536 六角 + 328 结构）。
- 孔位表（清单第六节）：纯横撑板 (55,0)(115,0)；共用板（斜撑臂向上）另 (44.53,117.28)(93.11,152.50)，镜像板 y 取负。

### 2) 柱间支撑复核计算书（`pipeline/brace_check.py`）
- 风（βz·μs·μz·w0×D×H）+ 地震（γ0·α1·0.85·m·g）取大值 → 8 跨均摊 → 斜撑轴力 N=V/cos35.94° → 7 项校核：长细比 λ≤150、受压稳定 φAf（b 类截面 φ 公式）、抗拉 Af、端部 2×M16 抗剪、承压、节点板净截面、围焊 hf6。
- 示例输入（占位，须工程师确认）：w0=0.45 kN/m²、μz=1.42（B 类 30m）、μs=0.80、βz=1.00、α1=0.08（7 度 0.10g 小震）、m=11818.269 kg → Fw=76.68 kN（控制）、FE=7.88 kN；V=9.585 kN；N=11.84 kN；λ=65.9；稳定 202.5 kN；控制项 2×M16 抗剪 56.3 kN（利用率 21.0%），体系弹性储备约 4.8 倍。
- 输出 `柱间支撑复核计算书_V3.0.md` + `柱间支撑复核输入参数_V3.0.json`（改键即复算）。
- 声明限制：初版，不替代签章设计；支腿/环梁/筒壁/基础/整体稳定不在范围；未计满仓偏心、温度、施工工况。

### 3) 图纸/清单/效果图/验收
- `gen_silo_v30_docs.py`：重量表节点板扣孔（理论合计 12,142.9 → 12,140.6 kg）；清单新增「六、V3.0 节点板 φ18 通孔与孔位表」，原六改七；DXF 图号 LC-V3.0-01～05、技术要求新增第 14 条（节点板孔口径 + 计算书）、明细栏 14 行备注、节点 C 说明更新；审图 5 张 **0 越界 / 0 文字问题**，节点 C 与第 5 张放大目视通过。
- `_verify_silo_v30.py`（只读）：V2.9 的 73 项 + 新增 A5（总体积 = V2.9 实测 − 96 孔体积，±5000 mm³）、D12（节点板面数 16×78+16×151）、D13（holes=anchors 96 孔）= **76 项全 PASS，`VERIFY_V30: PASS`**。
- 成品 1.5055 m³、11818.269 kg（密度 7,850），与理论 12,140.6 kg 差 +2.73%。
- 效果图从 V3.0 成品重拍（`_test/_shots_v30all.py` + `_finalize_v30_images.py`）→ `效果图_V3.0/` 12 PNG + `手机版/` 12 JPG。
- 成品目录：`D:/deliverables/粮仓/2026-12-25_V3.0/`；V2.9/V2.8 旧版原样保留。
- `knowledge/` 联网建库（2026-12-25）：机械制图国标（GB/T 14689/14690/14691/14692/4457.4/4458.4/1800/1804/1182/131/4459.1/324 等）、SOLIDWORKS 官网功能与 COM API、出图规范与自查清单、30 条 kb.json + kb_search.py + preflight.py；智能体新增 kb_search / preflight_check 两个工具（共 14 个）。
- `knowledge/` 深化 v2.0.0（2026-12-25）：联网核实 GB/T 1800.2-2020 IT 数值表/基本偏差/基孔制 13 组优先配合、GB/T 1804 全表、GB/T 4458.5、GB/T 1182-2018 14 特征与 MMR/LMR/RPR、GB/T 131-2006、GB 50017-2017 7.2.1/7.4.6/11.3/附录 D、GB/T 13912-2020、SOLIDWORKS 2024 API Help（CreateDrawViewFromModelView3/InsertBomTable4/ExportToDWG2 位掩码/Create3DBoundingBox）与官网 AI Virtual Companions/Cloud 能力；新增 04~07 四份深化文档，kb.json 30→61 条（11 类），kb_search.py 增多词 AND/相关度排序/--file/--stats（旧调用兼容），preflight.py 增 P9~P16（共 17 项门禁，正反例实测通过）；README/INDEX 同步。
- `knowledge/` 增补 v2.1.0（2026-12-25）：联网核实并补入钢结构与焊接国标条文——GB 50017-2017 6.1 受弯构件强度（抗弯/抗剪 fv=125/局部承压/折算）、8.1.1 拉弯压弯、11.2.1 全熔透对接焊缝、11.2.2 直角角焊缝 βf=1.22 与 he=0.7hf/lw=实长−2hf、11.2.6 长焊缝 60hf 折减/180hf 上限、11.4.2 高强度螺栓摩擦型连接（μ 表 0.45/0.40/0.30 与 P 表 8.8/10.9 级）、表 4.4.5 焊条 ff^w（E43=160…）、7.4.7 受拉长细比 400 与 17.3.13 交叉支撑 λ>130 只计拉杆；GB 50661-2011 8.2.3 无损检测 100%/20%、GB 50205-2020 5.2 强条与焊脚/坡口偏差、GB 55006-2021 通用规范强条（含 4.2.4 镀锌冷弯型钢不取冷弯效应）。`05` 文档增第 6~9 节，kb.json 61→76 条，preflight.py 增 P17~P21 并将 P13 扩到受拉构件（共 21 项，新旧正反例实测通过），07/INDEX/README 同步。
- `knowledge/` 增补 v2.2.0（2026-12-25）：联网核实并扩写高强度螺栓摩擦型连接——`05` 第 8 节细化为 8.1~8.6：11.4.2-1 孔型系数 k（1.0/0.85/0.7/0.6）+ 0.9=1/1.111 + 板束总厚>10d 宜试验 + 预拉力 P 推导（0.9³/1.2·fu·Ae）、11.4.2-2/-3 单栓抗拉 0.8P 与拉剪直线相关、孔前传力 50% 净截面（`N'=N(1−0.5n1/n)`、拼接板 `0.5N(1−0.5n2/n)`、净截面断裂 ≤0.7fu）、11.4.3 承压型（平方和 + Nc/1.2、螺纹有效截面）、11.5.3/11.5.4 直接动载须摩擦型/承压型禁用动载/100~150℃ 降 10%、8.3.2/11.5.2 孔径孔距边距端距、GB 50205-2020 4.7/6.3 施工验收（扭矩系数 0.110~0.150、Tc=k·Pc·d、强条 6.3.1、终拧 1~48h、丝扣外露 2~3 扣、扩孔 ≤1.2d、镀层 ≥40μm）。kb.json 76→83 条并补「高强度螺栓」检索别名，preflight.py 增 P22~P28（共 28 项，新旧正反例 17/9、6/6、7/7 与全量 29/29 实测通过），07/INDEX/README 同步。

## [2.9.0] — 2026-12-25
用户指正：V2.8 柱间斜撑「每跨 2 根 □80 方管并排对齐」「水平连接板焊腿切向面 + 螺栓拧入方管底壁」不对，要求按市场同类产品修复。本版只改**柱间支撑**（形体 + 连接方式），V2.8 的 P0/P1/P2/P3 整改全部保留。864 实体（536 六角件 + 328 结构件），1.5058 m³，11,820.576 kg，`_verify_silo_v29.py` 73 项全 PASS（`VERIFY_V29: PASS`）。

### 市场对标（检索依据）
- 江苏国粮工程 36 英尺装配式钢板仓（φ10.97 m，24 根 HM244×175 柱）：横撑【14a 槽钢、斜撑 L63×6 角钢；立柱连接板折边后与立柱连接，横撑/斜撑与连接板螺栓连接；
- 新世机械 2SZ-1414 全钢锥斗装配式钢板仓：柱腿横拉 6.3# 角钢、斜拉 5# 角钢；
- 专利 CN210713251U：斜撑方钢管端部开口插在连接板（节点板）上，端部封板、高强螺栓；XTD Steel：节点板车间焊柱、支撑现场与节点板栓接；
- GB 5083 / GB 50191 柱承式钢筒仓：钢支柱应设柱间支撑，每个筒仓不宜少于两道，斜杆与柱中心线交点宜在基础顶面附近。

### 改动（V2.8 → V2.9，`pipeline/grain_silo.py` + `build_silo_bolted.py`）
- **每跨 2 根并排斜撑 → 上下 2 道横撑（水平系杆）+ 1 根斜撑**：横撑 □80×80×4 16 根 @ z285 / z1675，长 1653；斜撑 □80×80×4 8 根 z370→1590，坡度 35.94°，长 2049，绕环同向 8 根。两杆不再同高对齐。
- **水平连接板 180×70×10 → 竖放节点板 t12（插板式）**：32 块（每腿每层 1 块，每跨 4 块），贴支腿面 s=0 向跨内伸 160、半高 80；纯横撑节点 16 块矩形 160×160（25,600 mm²）；横撑+斜撑共用节点 16 块「矩形横撑臂+斜撑臂」凸包五边形（46,972 mm²，外包约 207×230；顶点 (0,−80)(160,−80)(176.5,114.1)(82.6,243.7)(0,183.8)）。节点板与支腿车间围焊 hf6。
- **螺栓拧入方管底壁 → 方管开槽插板 + M16×110 水平穿螺栓**：方管端面垂直各自杆轴平切，端面距腿面 15，套在节点板上；每端 2×M16×110（沿杆轴 55/115，共 96 套），水平穿节点板 + 方管两侧壁，六角头/螺母外露（192 个六角实体）。96 个锚点全在板内，锚点到板边最小 44.5 mm（扣 φ18 半孔 35.5 mm）。
- 斜撑与同跨横撑外皮最小净距 13.85 mm（轴线采样距 93.85−80）；支撑最高 z1755 < 环梁底 1784，最低 z205 > 底脚板顶 12。
- 删：V2.8 斜撑 16 根（64 片壁板）、连接板 32 块、旧六角头 64 个。新增：节点板 32 + 方管壁板 96 + 六角 192。
- 实体 704 → **864**（六角 408 → 536，结构 296 → 328）；质量 11,649.002 → **11,820.576 kg**（+171.574）；体积 1.5058 m³；理论下料 11,989.6 → 12,142.9 kg（差 +2.73%）。
- 构建说明：新增 192 个任意朝向六角实体用 3D 草图多边形 → 平面曲面 → 双面加厚（`_poly3d`），SW 每加厚一次全量重建，192 个共约 19 分钟；六角件逐个生成（`_hex_safe` 失败自检+姿态扰动重试）。

### 图纸与清单（`gen_silo_v29_docs.py`）
- `下料与螺栓清单_V2.9.md`：重量表 29 行（横撑/斜撑/两种节点板单列）+ 下料表 **30 项** + 螺栓表 **296 套**（柱间支撑 96 套 M16×110）+ 拆装顺序 + 五、V2.9 市场对标对照。
- `装配图与连接节点详图_V2.9.dxf`：5 张 A1（R2010），气球 13 改「横撑/斜撑 □80×80×4 + 节点板」，平面/立面/夹层平面画 2 道横撑 + 斜撑 + 32 块节点板；**Sheet 3 节点 C 重画「C 柱间支撑节点（插板式）1:5」**（五边形节点板 + 横撑/斜撑方管 + 4×M16×110 + 尺寸 160/85 + 4 引线 + 说明）；明细栏 13/14 行更新。
- 审图：`_render_dxf_v28.py` 5 张渲染 **越界实体 0 / 文字问题 0**，节点 C 放大目视通过。

### 效果图（`_finalize_v29_images.py`，12 张）
`_test/_shots_v29all.py` 从 V2.9 成品一次拍完 12 个镜头 → `效果图_V2.9/` 12 PNG + `手机版/` 12 JPG：01 整机轴测 ～ 12 顶盖爬梯入口；其中 06/07/08 专门展示「两道横撑 + 单斜撑 + 插板节点板 + 穿螺栓」。

### 验收（`_verify_silo_v29.py`）
- A 总体 4 项；B 既有六角 344 个分层落位；C 既有结构 200 个逐类；D 柱间支撑（D1 节点板 bbox 32/32、D2 面积 25600/46972、D3 s=0 贴腿面、D4 96 锚点、D5 96 壁板、D6 杆长/坡度、D7 六角 192/192、D8 轴向、D9 竖向边界、D10 净距、D11 对称）；E 竖向 10 处零缝。
- 总：`checks=73 pass=73 fail=0`，`SUMMARY bodies=864 hex=536 struct=328 vol=1.5058 m3 mass=11820.576 kg density=7850.0 theory=12142.9 kg diff=+2.73%`，`VERIFY_V29: PASS`。

## [2.8.0] — 2026-12-25
按对 V2.7 成品的逐项审计结论，按 **P0 结构 → P1 装配 → P2 图纸 → P3 重量** 顺序全量整改。整机 704 实体（408 六角螺栓件 + 296 结构件）、1.4839 m³、11649.002 kg，`_verify_silo_v28.py` 73 项全 PASS（`VERIFY_V28: PASS`）。

### P0 结构（改形体）
- **环梁改空心环箱**（3 件）：下翼缘 φ5000/φ4520×14（z1784–1798，32×φ18 对 8 块支腿顶板）、腹板 φ4744/φ4720×178（z1798–1976）、上翼缘 φ5000/φ4080×14（z1976–1990，48×φ18 @φ4180）。上翼缘整圈托住筒身底 z1990（彻底解决 V2.7 筒壁 r2461 悬空在 r2302 环梁外的问题）；顶板螺母落入空腔 z1798–1812；环梁由实心 5.21 t 降为 1.36 t。
- **檐口改上下两片对夹法兰**：下片（筒身顶）z28472–28486、上片（伞顶檐口）z28486–28500，均 φ5000/φ4760×14，48×φ18 @φ4860（r2430，在筒壁外）；48 套 M16×55 头 z28500–28514、螺母 z28458–28472。伞顶壳体檐口 z28500 直接坐实（消除 4.3 mm 悬空），螺栓整体移出筒壁。
- **顶部护栏留 17° 门洞 + 顶盖爬梯穿洞**：环杆改 −40×4 扁钢 3 道（z28610–28650 / 29060–29100 / 29610–29650），+X 留 2×8.5° 门洞；立柱 16 根 □40×40×3 站屋面 r2468、柱底 z28523.8 不再穿入伞顶板；顶盖爬梯 2 斜梁 −40×12 r2480→r320（z28506.6→29800.3）+ 8 根 □20×20 踏棍（r2345→455，均在门洞内）。
- **检修门移至 −X 侧并在筒身真实开洞**：筒身中段 z2350–3300 在 −X 侧切掉 4 个整波（中段包络 x −2403.2–2488）；门框 760×1070×12（洞 640×950）贴波峰外侧 x −2500–−2488；门板 670×970×30；2 组铰链（各 3 件：门侧页板 + 框侧页板 + φ22×100 销轴）；锁盒 80×80×32。检修门（−X）与外爬梯（+X）互不遮挡。

### P1 装配（8 条穿模/悬空/缝）
- 8 根支腿 □150×150×6 随 8×45° 径向旋转（z12–1774，中心圆 r2380，外角 r2456 < 筒内谷 r2462）；底脚板 220×220×12 径向旋转、4×φ18 @±92 在方管外侧；支腿顶板 220×220×10 z1774–1784。
- 斜撑 16 根 □80×80×4（每跨 2 根错开 ±40 不交叉，z212→1700）：每根由 4 片壁板（2×(80×4)+2×(72×4)）围成共 64 片，互不重叠。
- 斜撑连接板 32 块 180×70×10：A 端板顶 z183.5、B 端板顶 z1671.5，与斜杆最低棱零缝贴合；64 套 M16×45 六角头（z159.5–173.5 / z1647.5–1661.5）全部落在板轮廓内、孔边距 ≥0.5 mm。
- 环箍 6 道 −60×12（r2488–2500，内缘贴波峰）；搭接板 12 块 160×140×8（6 道×±X 两侧），2×φ18 距 80，24 个 M16 六角头外露 x ±2508–±2522。
- 上口法兰 φ4480/φ3900×14（z1962–1976）上贴环梁上翼缘底；48 套 M16 头 z1948–1962 / 螺母 z1990–2004 @φ4180。
- 出料口 3 片法兰 φ680/φ392×14（z116–130 / 250–264 / 264–278）+ 短管 φ400×4（z130–250），上下口各 8×M16 @φ572（相位 22.5°）。
- 爬梯支架 12 块 120×40×10 与 6 道环箍同高；外爬梯 2 竖杆 □40×40×3（x2620）长 29200 + 91 根踏棍 □20×20×400（z400–29200，间距 320）；护栏立柱、环杆、顶盖斜梁全部按真实空心/扁钢截面。
- 竖向尺寸链 10 处接触面零缝（≤0.05 mm）：0→12→1774→1784→1798→1976→1990→28472→28486→28500→30000。

### P2 图纸（5 张 A1 重出 + 下料展开）
- 新增 `gen_silo_v28_docs.py`（ezdxf R2010，A1 841×594）：出 `装配图与连接节点详图_V2.8.dxf` 5 张图幅（总装立面 1:100 含 16 件号气球；平面 + 基础锚栓 1:50；节点 A–F 含重画的檐口对夹法兰 E；节点 G–J 含锥斗上口 H、出料口 I、检修门 J；技术要求 13 条 + 明细 22 行 + 螺栓统计 8 行）与 `下料展开图_V2.8.dxf`（锥斗/伞顶/顶帽扇形环、短管、环箍条料）+ `下料与螺栓清单_V2.8.md`（重量核算 28 项、下料 28 项、螺栓 264 套、拆装顺序）。
- 新增 `_render_dxf_v28.py`：5 张图幅逐张渲染并程序化审图，终态 **越界实体 0 / 文字问题 0**（修掉平面引线成团、节点 B/C/E 引线穿格、H 圆出框、J 比例错、黑体缺 `−`/`²` 出豆腐块）。
- 新增 `_finalize_v28_images.py`：最终模型截图去蓝色坐标标记两轮阈值、旋转转正、内容裁边、特写聚焦裁切 → 10 张 PNG + 10 张手机版 JPG。

### P3 重量
- 净重 16551.2 kg → **11649.002 kg**（−4902.2 kg，−29.6%），体积 2.1084 → 1.4839 m³，折算密度 7850.0 kg/m³；理论下料表同口径 11989.6 kg，偏差 +340.6 kg（+2.92%）。虚高来源：实心环梁 5.21 t→空心环箱 1.36 t；护栏/爬梯立柱实心方钢→−40×4 扁钢与 □40×40×3 空心管；斜撑按 □80×80×4 空心计。

### 验收与交付
- 新增 `_verify_silo_v28.py`：只读打开成品 73 项断言（总体 4、六角件 14 组、结构件 33 类、落位/包围盒 6、竖向零缝 10 等），`VERIFY_V28: PASS`。
- 交付目录 `D:/deliverables/粮仓/2026-12-25_V2.8/`：SLDPRT、下料清单、两份 DXF、`交付说明_V2.8.md`、效果图 10 PNG + 手机版 10 JPG。V2.7 旧版原样保留可逐项对照。
- 已知边界：仍为单零件多实体；螺纹孔/垫圈/密封垫/焊缝/基础未建；筒板未分 24 片；DXF 为施工参考级 2D 示意。

## [2.7.0] — 2026-12-25
- 锥斗与出料短管改为法兰螺栓连接：新增 4 片法兰环 + 64 套 M16，整机 795 实体、2.1084 m³、16551.2 kg，验收 PASS。
  - 锥斗上口法兰环 φ4480/φ3850×14（z1975–1989），48×φ18 均布 φ4180，48 套 M16×50（头在下、螺母顶环梁底）。
  - 锥斗下口法兰环 + 短管上口法兰环 φ680/φ396×14 对夹（z250–264 / z233–247），8 套 M16×60 贯穿。
  - 短管下口法兰环 φ680/φ396×14（z130–144），8 套 M16×45。
- `pipeline/grain_silo.py`：DEFAULTS 增 V2.7 法兰参数 10 项，derive() 增 z_htf0/1、z_hbf0/1、z_pf0/1、z_obf0/1 与螺栓极坐标列表。
- `build_silo_bolted.py`：新增步骤 21（上口法兰 48 孔 + 96 六角）、22（锥斗下口 + 短管上口对夹 8 套）、23（短管下口 8 套）。
- 新增 `gen_silo_v27_docs.py`（BOM 22 项 / 螺栓 264 套 / DXF 新增 H、I 节点）、`_verify_silo_v27.py`（分层计数全 PASS）。
- 已知边界：仍为单零件多实体；环梁未钻螺纹孔，螺栓杆/垫圈/密封垫未建；筒板竖缝、门铰、爬梯支架螺栓仍未建。

## [2.6.0] — 2026-12-25
- 新增 `build_silo_bolted.py`：粮仓螺栓可拆装版（663 实体、2.0400 m³、16014.0 kg，验收 PASS）。
- 顶盖新增爬梯（2 斜梁 + 7 踏棍）；顶部护栏改为上/中/踢脚 3 环 + 16 根立柱。
- 斜撑由 −60×6 扁钢改 □80×80×4 空心方管（4 片 3D 加厚板围成），两端 150×150×10 连接板 + 2×M16。
- 螺栓节点：底脚板 4×M16 / 支腿顶板 4×M16 / 斜撑端 2×M16 / 檐口法兰环 48×M16 / 环箍搭接板 2×M16，共 200 套（400 个六角实体）。
- 新增 `gen_silo_v26_docs.py`（下料与螺栓清单、装配图与 7 个节点详图 DXF）、`_verify_silo_v26.py`。
- 已知边界：仍为单零件多实体而非装配体；筒板竖缝、锥斗/出料口法兰、门铰、爬梯支架螺栓未建。

## [2.5.0] — 2026-12-24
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

## [2.4.0] — 2026-12-24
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

## [2.3.0] — 2026-12-24
按顺序把 4 项 MIT 开源能力搬进系统，均为真机/测试目录空跑验证：

- **1. Nestbolt 补下料套料**：随附官方 `tools/nestbolt/bin/nestbolt.exe` v0.5.0（Windows x64，MIT，SHA256 `93cb0aed…50c`，连同 LICENSE/THIRD_PARTY_NOTICES）。新增 `pipeline/nesting.py`：按板厚分组、组合 DXF（`$INSUNITS=4`、`--layers OUTLINE,HOLES` 识别孔）、调 `nestbolt nest` 排样、回读 `report.json`/`layout.json`/`library.json` 建立 part_id→件号映射、输出每组 1:1 套料 DXF + 张数/利用率/重叠校验/逐件放置表（`nesting.json`/`nesting.md`）。`cutlist.build()` 默认接入并同步 `nesting_note`，`runner.py` 记录套料日志；缺二进制如实降级。
- **2. ezdxf 补 DXF 检查**：`drawing_check.dxf_geometry_check()` 增加单位 `$INSUNITS`、轮廓封闭性、重复/零长线段、圆/弧、折弯线层、几何包围盒 1:1 比例核对，写入报告 `dxf_geometry` 段与 Markdown；修正 `cutlist._write_dxf` 未设 `$INSUNITS`（ezdxf 默认 6 英寸）导致 CAM 误判的真实缺陷，显式设 4(mm)。
- **3. 早绑定/基准面定位（luckboy0214-tech/solidworks-mcp 借鉴）**：`sw_conn.py` 记忆命中的类型库主版本、新增 `_IFACE_CACHE` 接口构造器缓存 + `warmup()`/`binding_info()`/`is_early_bound()`；新增 `pipeline/planes.py`：中文/英文候选名直选 + RefPlane 索引 #1 front/#2 top/#3 right 兜底，覆盖零件基准面、装配配合面名与原点；`modeler.py` 改经 planes 选面，不再硬编码中文面名。
- **4. STA COM Worker 线程（haunchen/solidworks-mcp 借鉴）**：新增 `com_worker.STAComWorker`（单例 `sw-com-worker` STA 线程 + `CoInitialize`/`CoUninitialize` + Future 队列 + 探活重连 + `submit`/`submit_async`/`call_with_sw`/`call_with_sw_async`）；`server.py` 默认启用并改 `threaded=True`，COM 收敛到 worker，缓存加 `_CACHE_LOCK` 防并发重复采集，`SW_NO_WORKER=1` 可退回直连。
- 单测：新增 `test_nesting.py` 5 组（含真调用 Nestbolt）、`test_dxf_geometry.py` 4 组、`test_planes_binding.py` 5 组、`test_com_worker.py` 4 组；既有 11 组单测全部回归通过。
- 真机：Nestbolt 按 6mm/8mm 分组 4/4 件全放、valid=true、overlap=0；`binding_info` typelib=31/早绑定/17 接口缓存，`resolve_planes` 正确；面板 `COM STA Worker: 启用（sw-com-worker）`，快照 /api/snapshot 3 ms 级、/api/selftest 10 项全过。
- 备份：`D://deliverables//接收项目//2026-12-23//backup//20261224_开源四项接入前//`；探针见 `backup/probe_nest_20261224/`、`backup/probe_planes_20261224/`。

## [2.2.0] — 2026-12-24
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

## [2.1.2] — 2026-12-24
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


## [2.1.1] — 2026-12-24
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


## [2.1.0] — 2026-12-24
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

## [2.0.0] — 2026-12-24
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


## [1.0.0] — 2026-12-24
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
