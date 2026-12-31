# SolidWorks Copilot V4.2.0

## V4.2.0 五维未达标清单逐项补全（2026-12-30）

对照「五维未达标清单」（维度4 功能覆盖度 / 维度5 输入与生成式 / 维度6 工艺实测 / 维度7 企业形态 / 维度8 外部采用与跨平台），逐项落地可在本机闭环的部分；外部数据、商业许可、人工审核与真实采用按事实保留，不伪造闭环。证据目录 `E:/sw_gap_probe/_v42_five_dims/`，道具备份 `D:/deliverables/solidworks-copilot补齐/2026-12-30/备份_V4.1.1_五维补全前/`。

| 维度 | 清单原缺口 | 本轮落地 | 真机 / 实跑证据 | 仍存在的边界（如实保留） |
|---|---|---|---|---|
| 4 功能覆盖度 | `cad_build` 仅 10 类操作 | `sw_build.FEATURE_TYPES` 10→14：新增 `polygon`（CreatePolygon）、`slot`（CreateSketchSlot）、`circular_pattern`（FeatureCircularPattern4，总张角语义）、`move_copy_body`（InsertMoveCopyBody2） | `_run.log`：六边形 R20×h10 体积 10392.3 mm³（解析一致）；槽口 8×30 h10 → 2902.65 mm³、bbox [-4,0,-4,34,10,4]；Φ80×10 盘 + Φ8 孔 n=6 → 47249.55 mm³（= π·40²·10 − 6·π·4²·10）；平移复制 (30,0,0) → 6283.19 mm³、bbox [-10,0,-10,40,10,10] | 圆周阵列仅特征级、轴为直线或圆边；`move_copy_body` 仅平移+复制；不接镜像/线性阵列的新参数化 |
| 4 功能覆盖度 | `sw_export` 拒绝 `.SLDASM` 导 STEP | 新增 `pipeline/sw_assembly_step.py`：逐零件 `SaveAs3(step)` + `IComponent2.Transform2.ArrayData` 变换 → OCP `BRepBuilderAPI_Transform` 合并 → AP214 → 体积回读比对；`.SLDASM + step/stp` 自动路由 | `_asmstep.log`：3 实例 3 零件装配 → 61697 字节、4 个 OCP solids，SW 19578.1 = OCP 19578.1 mm³（rel 0.0000%） | 扁平几何（无组件名层级/配合/PMI）；IGES/STL 装配仍 `ASSEMBLY_EXPORT_REFUSED`；缩放≠1 拒绝；`auto_release_allowed` 恒 False |
| 4 功能覆盖度 | `drawing_edit` 仅 DXF 白名单 4 操作、不支持 DWG | `drawing_edit.OPS` 4→12：新增 `add_text/add_line/add_circle/add_arc/add_polyline/add_centerline/add_center_mark/add_linear_dim/move_entity/rotate_entity/copy_entity/delete_entity`；新增 `pipeline/dwg_edit.py`（ODA File Converter，缺失 fail-closed） | 离线实跑回读 LINE×5/TEXT/CIRCLE/ARC/LWPOLYLINE/DIMENSION、diff 8/0；受保护图层仍 `PROTECTED_LAYER`；本机无 ODA Converter → `DWG_CONVERTER_MISSING` | DWG 需客户自装 ODA File Converter 并接受其许可；中心符号/DimXpert 自动标注与商业求解器两项仍 `blocked` |
| 5 输入与生成式 | build123d 路线只出 STEP、不出 SLDPRT 原生特征树 | 新增 `pipeline/b123d_to_sw.py`：同一份 `sw_build` 声明式计划 → ① SW 原生 `.SLDPRT` 特征树；② `plan_to_b123d_code` → build123d 子进程 → STEP；两路体积/包围盒自动比对 | `_dual.log`：flange SW 47249.55 vs build123d 47249.5535 mm³；plate SW 45500.73 vs 45500.731 mm³（rel 0.0000%、bbox 差 0.000 mm） | `DUAL_OPS` 仅覆盖 `sw_build` 子集，其余特征回退 SW-only；build123d 路线本身仍不产出特征树；GPU 生成权重仍不可商用（`sw_license_gate` 拦截）；视觉复核仍只辅助不放行 |
| 5 输入与生成式 | 生成式命中率低、无人工放行闭环 | 新增 `pipeline/gen_planner.py`：4 个确定性参数模板（flange/bushing/hex_nut/slot_plate）+ 口语解析 + 可选 LLM 规划（无 Key 返回 `LLM_KEY_MISSING`）+ 证据包 `pending_human_release` → `approve_release` | `_gen_final.log`：`圆法兰 od=120 t=12 id=50 6个Φ9孔` → 特征树 4 项（凸台-拉伸1/切除-拉伸1/切除-拉伸2/阵列(圆周)1）、体积 107574.42 mm³ 与解析精确一致；证据包 released、approvals 1 | 模板仅 4 类；LLM 规划需外部 OpenAI 兼容 Key；生成结果默认不放行，必须人工签核 |
| 6 工艺实测 | 筒身 ±8 mm `awaiting_measured_samples` 缺 ≥30 条样本 | 新增 `pipeline/measured_samples.py`：样本导入/校验（重复号拒绝）/Cp·Cpk·Ppk（ddof=1）/状态机，CLI `eval` 与 `import` | 离线实跑：36 条噪声样本 → `measured_samples_applied`（Cpk 1.2908、σ 2.014）；12 条 → 仍 `awaiting_measured_samples`；CLI import 写规范化 CSV | **未闭环**：默认通道 `silo_shell_height_samples.csv` 为现场空通道，未伪造样本；4 条尺寸链 Cpk 仍为标准表建模值；仅筒身高度一条链接通 |
| 6 工艺实测 | 83 条知识库待人工审核 | 新增 `pipeline/knowledge_review.py`：summary/todo/approve 批量/check，逐条走 `knowledge/provenance.py approve`，无 `--by` 拒批 | 离线实跑：83 条全 `pending_human_review`、sha_check 83/83 一致、无署名拒绝 | **未闭环**：83 条实际审核需领域工程师人工署名，系统不自动批准 |
| 7 企业形态 | 单机单用户、无多租户/权限/审计/PDM | 新增 `pipeline/enterprise.py`（SQLite 多租户 + viewer/editor/approver/admin RBAC + 哈希链审计 + token 只存 SHA256）；`pipeline/plm_adapter.py`（LocalVault 检入检出/审批禁自审批/历史 + REST 后端骨架）；`pipeline/cae_open.py`（CalculiX 子进程隔离，GPL 边界） | 单测：跨租户 `CROSS_TENANT_DENIED`、viewer 写 `FORBIDDEN`、`verify_audit_chain` 检出 UPDATE 篡改、LocalVault 全流程、REST 缺配置返回 `PLM_NOT_CONFIGURED` | 默认部署仍为单机单用户形态；企业能力是可选模块（单机 SQLite，无 SSO/LDAP，审计链不替代 WORM）；REST PLM 需客户提供 `SWCOPILOT_PLM_URL/TOKEN`；CalculiX 无内置网格、商用前须法务复核 GPL |
| 8 外部采用与跨平台 | 仅 SW2023 真机；CI 仅 6 项；0 stars/0 forks；`ci.yml` 因缺 `workflow` scope 未推 | 本轮全部新代码为 MIT 自有，未引入外部受限资产；V4.2.0 已推送 `main`（`ce4e138..9089a22`），远端 `Tier1 cross-platform headless gate` run `52765051579` 三平台全绿（windows 2m36s / ubuntu 1m25s / macos 7m22s，各 6 项） | 能力矩阵 74→87 项（verified 63 / stable 22 / pilot 0 / blocked 2），工具 57 不变；新增 `tests/test_v59_five_dim_closure.py` 15 项，全量 291 passed | **未闭环（外部依赖）**：仍仅 SW2023 真机（SW 无 Linux/mac 版）；CI 仍只有 6 项可移植门禁；`gh` token 仍缺 `workflow` scope，`.github/workflows/ci.yml` 不可推；0 stars/0 forks 属真实采用度，无法由代码改动解决 |

能力矩阵升级至 `4.2.0`：共 87 项（verified 63 · stable 22 · pilot 0 · blocked 2），`capabilities.validate()` 与 `capabilities.verify_contract()` 均 `ok=True`；`capabilities.render_text` 修正为只把 `level=blocked` 条目列入「明确不支持」。版本：`VERSION` 4.2.0、`agent_mcp.SERVER_VERSION` 4.2.0、`gated_pipeline` version 4.2.0。全量回归：Windows **291 passed**（615.15 s），其中新增 `tests/test_v59_five_dim_closure.py` 15 项；既有 3 处按新能力更新的断言见 CHANGELOG（装配 STEP 改为受控合并、`rotate_entity` 改为受保护实体拒绝 + 白名单外操作拒绝）。

## V4.1.1 GitHub Actions 三平台真跑转绿 + CI 根因修复（2026-12-30）

结论：此前「CI 未推、Actions 未真跑」更新为真实结果——远端已有 `tier1_cross_platform.yml` 在 push 上真实运行，但 2026-12-29 的 V4.0 推送在 ubuntu / macos / windows 三平台全红；本轮定位并修复 3 个根因后，run `52703096034` 三平台全绿（windows-latest 2m53s / macos-latest 6m26s / ubuntu-latest 1m32s，各 6 项测试全过）。

| 修复项 | 根因 | 方案 | 证据 |
|---|---|---|---|
| FreeCAD 无头运行时发现失败（Linux/macOS） | CI 只设 `FREECAD_HOME`，AppImage / FreeCAD.app 包内解释器缺 `PYTHONPATH=<home>/lib:<home>/Mod` 与 `LD_LIBRARY_PATH`（macOS 为 `DYLD_LIBRARY_PATH`）`=<home>/lib`，直接探测报 `No module named 'FreeCAD'` | `pipeline/fc_runtime.py` 新增 `_home_of` / `_python_env`，按安装根派生环境并同时注入探测与 worker 子进程；新增公开 `subprocess_env()`；CLI 探测失败退出码改为非 0（不再假绿） | 本机 WSL 设 `FREECAD_HOME=/root/fc110_extract/squashfs-root/usr` → `RUNTIME_OK True 1.1.0`；CI ubuntu / macos 转绿 |
| STEP 复测后端缺失（Windows） | 干净 runner 无 `venvs/simplecadapi`，`tier1_cross_platform.yml` 未设 `SWCOPILOT_STEP_PYTHON`；`pipeline/fc_param.py` 末尾无条件覆盖 `text`，把「STEP 复测失败」伪装成成功文案 | `pipeline/step_verify.py` 的 `backend_python()` 在隔离 venv 不存在且当前解释器可 `import OCP` 时回退到 `sys.executable`；`pipeline/_step_worker.py` 新增 OCP 直连分支（兼容 OCP 7.x 的 `TopTools_IndexedMapOfShape` / `TopoDS.*_s` 与 8.x 的 `collections.IndexedMap_TopoDS_Shape_*` / `TopoDS.Face()` / `Bnd_Box.CornerMin`）；`fc_param.py` 失败时保留失败原因并拼接摘要 | WSL 同一 STEP 对比：OCP 直连与 SimpleCADAPI 输出一致（4 solids / 22 面 / 42 唯一边 / 28 顶点 / 840000.0 mm³ / 163920.0 mm²）；CI windows 转绿 |
| 重开重算用例直调解释器缺环境 | `tests/test_v36_tier1_gate.py::test_v36_fcstd_reopen_recompute` 用 `subprocess.run([info["python"], ...])` 未传派生环境 | 改用 `env=fc_runtime.subprocess_env(info)` | CI run `52700538429` 后仅剩此 1 项失败（1 failed, 5 passed），修复后 run `52703096034` 三平台 6/6 全过 |

版本：`VERSION` 4.1.1，`agent_mcp.SERVER_VERSION` 4.1.1，`capabilities.json/yaml` version 4.1.1（能力 74 项 · verified 57 / stable 15 / pilot 0 / blocked 2 不变，工具 57 不变）。

仍存在的外部阻断（如实保留）：`.github/workflows/ci.yml`（可移植子集 + Docker 隔离 job）因本机 `gh` OAuth token 缺 `workflow` scope 仍无法推送、Actions 未跑该文件；`addin.licensed_modules` 与 `drawing.dimxpert_center_symbols` 保持 blocked；筒身 ≥30 条实测样本缺失；单机单用户无企业多租户审计。

## V4.1.0 六类已知问题收口 + 商用禁止与授权门禁（2026-12-30）

结论：3 项 `blocked` 中 2 项经 SW2023 真机 L2 证据解锁，1 项因商业许可保持 `blocked` 并接入 fail-closed 门禁；35 项 `pilot` 逐项核对真实项目校准后全部升级 `verified`；视觉复核误报与 Windows→WSL Docker 隔离已实测闭环；筒身 ±8 mm 实测样本、GitHub Actions workflow scope 与商业授权凭证属外部依赖，如实保留阻断，不伪造解决。

| 已知问题 | 本轮落地 | 真机/实跑证据 | 仍存在的边界 |
|---|---|---|---|
| ① 3 项 blocked | `model.rib_draft` → verified（原生顶面草图+带拔模拉伸，`InsertRib/InsertRib2` 48 组矩阵仍返回 None，取工程等价原生特征）；`drawing.view_derived` → verified（ANSI/ISO/DIN 模板 + `*前视` + ActivateView + ISketchSegment.Select4）；拆出 `drawing.dimxpert_center_symbols` 保持 blocked；`addin.licensed_modules` 保持 blocked 并接入商用门禁 | `_v41_verify/v41_native_verify.json`：拔模 200000.0→207080.739 mm³、冷重开 Draft 持久化；筋板 200000.0→205878.727 mm³、冷重开 `draft_enabled=True / 5.0° / 30.0 mm`；`_v41_verify/v41_derived_verify.json`：剖视/局部/向视冷重开 `IView.Type=2/3/5` 全匹配 | `addin.licensed_modules` 与 `drawing.dimxpert_center_symbols` 仍返回 `CAPABILITY_GAP`；商业求解器需权利方授权，开源无法解锁 |
| ② 35 项 pilot 未校准 | 新增 `benchmarks/run_pilot_calibration.py`，逐项核对 L1 单测 + L2 真实产物/数值 | `benchmarks/pilot_calibration_report.json`：35/35 具备 L1+L2 数值证据，能力矩阵 `pilot 35→0`、`verified 16→57` | L3 外部采用/跨版本仍不计入 verified 承诺 |
| ③ 生成式两硬边界 | 明确分工：build123d 路线只出 STEP/OCP（MIT/Apache-2.0/LGPL 栈）；SLDPRT 原生特征树走 `cad_build`/`sw_native_ext` SW COM 路线；所有 CC-BY-NC/非商用权重纳入 `sw_license_gate` 商用拦截 | `pipeline/sw_license_gate.py`：`commercial_use=True` 时 CAD-Recode/VGGT-1B 等 5 项权重返回 `UPSTREAM_LICENSE_BLOCKED`；自有 MIT 代码可商用 | 生成式 raw 代码不自动产出 SLDPRT 原生特征树；四段门禁最后一步必须人工确认与人工放行 |
| ④ 视觉复核误报 | `pipeline/vlm_review.py` 增加白名单缺陷类型、不可证实类型过滤、高严重度低置信度(<0.6)降级、多视图同类型共识 | `_v41_verify/v41_vlm_calibration.json`：三张合格视图 `ok=true / allowed=true / high=0 / defects=[]`，64.3 s | 3B 量化模型仍仅作辅助复核，不自动放行 |
| ⑤ 工艺实测数据 | 保持 `awaiting_measured_samples` 与 ≥30 条实测样本门禁（`benchmarks/run_capability_calibration.py`） | 仅存在 `benchmarks/tolerance_chains/process_data/silo_shell_height_samples.template.csv` 模板，无真实样本 | **未闭环**：须现场提供 ≥30 条筒身高度实测记录；现有 4 条尺寸链 Cpk 基于标准表/工程假设，不伪称实测过程能力 |
| ⑥ 发布与跨平台工程化 | `pipeline/sandbox_exec.py` 自动探测 `wsl -d Ubuntu -- docker` 并转换 `-v E:/→/mnt/e/`；Windows/WSL 双端全量回归 | WSL2 Docker 29.1.3 真跑盒-孔-柱 `55460.399 mm³`、`isolation.level=container`；CI 可移植子集 WSL 全量通过 | **未闭环**：OAuth token 缺 `workflow` scope，`.github/workflows/ci.yml` 未推、Actions 未真跑；无真 macOS/裸 Linux 验证；单机单用户，无多租户/企业审计/商业支持 |

商用禁止与授权清单见 `D:/deliverables/solidworks-copilot补齐/2026-12-30/商用禁止与授权清单_20261230.md` 与 `.json`：`sw_license_gate.py` 登记 11 项受限对象（5 项模型权重 + 5 项商业 CAD 插件/宿主 + 1 项 AGPL 仅参考），`commercial_use=True` 且未白名单允许一律拦截，返回 `UPSTREAM_LICENSE_BLOCKED` 或 `LICENSE_REQUIRED`、`authorization`、`alternative`，`auto_release_allowed=False`。新增工具 `sw_derived_view`、`license_check`（工具 55→57）。

能力矩阵升级至 `4.1.0` / schema `2.1`：共 74 项（verified 57 · stable 15 · pilot 0 · blocked 2），`capabilities.validate()` 与 `capabilities.verify_contract()` 均 `ok=True`。新增 `tests/test_v58_v41_closure.py`。

## V4.0.0 五项硬差距补齐 + SW2023 原生特征直连（2026-12-29）

按开源项目直接搬运/学习移植，五项差距逐项落地并在本机 SOLIDWORKS 2023 SP1.0（rev 31.1.0）、OCP 8.0.1.0、本地 ollama `qwen2.5vl:3b` 真机复验；全部结论不跨版本套用。

| 差距 | 落地内容 | 真机/实跑结果 | 边界 |
|---|---|---|---|
| ① SW 原生直连深度与验证规模 | 移植 `wzyn20051216/solidworks-automation-skill`(MIT) 三层验证边界契约 `capabilities.verify_contract()`、ISO M3–M12 真螺纹子技能；`czuryk/SolidworksMCP`(MIT) 早绑定 COM；新增 `pipeline/sw_native_ext.py`，工具 51→55 | `HoleWizard5` ISO/GB 螺纹孔与间隙孔、`InsertProtrusionSwept4`→Sweep、`InsertProtrusionBlend2`→Blend、`CreateDefinition(87)`→SweepThread、`InsertCosmeticThread3`→CosmeticThread：8 项操作全部通过、8 个零件冷重开特征回读全过、副本源 SHA 不变；证据 `_sw_native_ext_verify/SW2023_原生扩展实机验证.json` | 对方真机基线 SW2026 SP1.1，本机 SW2023 逐项重验；筋/拔模 COM 在 V4.1 已以原生工程等价路线解锁，见本节顶部 V4.1.0 说明 |
| ② 生成式 raw 0/5 | 换路线：本地/通用 LLM 写 `build123d` 确定性代码 + AST 白名单子进程 + OCP STEP 独立复测 + 四段门禁（`pipeline/_b123d_exec_worker.py`、`pipeline/b123d_route.py`），绕开 CAD-Recode CC-BY-NC 权重链 | 5 基准样例 `raw_compiled 5/5`、`raw_hit_rate 1.0`，完整四段门禁 5/5 进入 `pending_human_confirmation`，`auto_release_allowed=False`；证据 `_b123d_bench_full.log` | 仅允许 `build123d`/`math`；不产出 SLDPRT 原生特征树；`skip_gates` 一律拒绝；人工确认后仍须人工放行 |
| ③ 视觉 LLM 复核 | 本地 ollama 部署 `qwen2.5vl:3b`（Apache-2.0 系列权重），`pipeline/vlm_review.py` 数值门前置 + 结构化 findings + 差异热图 | 数值门 passed 后 3 视图均返回结构化 JSON；高严重度阻断实测生效，无需 API key、数据不出本机；证据 `_vlm_verify/` | 3B 量化模型实测误报（合格件报 crack/missing component、confidence=0.0），只能辅助复核、不自动放行；长中文 prompt 触发 HTTP 500，固定短英文 JSON schema |
| ④ 5 项 blocked 清理 | `model.hole_wizard`→verified、`review.visual_llm`→verified、`model.sweep_loft_rib_draft` 拆为 `model.sweep_loft`(verified) + `model.rib_draft`(blocked)；派生视图 `drawing.view_derived` 与 `addin.licensed_modules` 如实保留 blocked | blocked 由 5 项降到 3 项：`model.rib_draft`、`drawing.view_derived`、`addin.licensed_modules` | `addin.licensed_modules`（Simulation/Motion/Flow/Plastics 求解器）需商业许可，开源无解；派生视图与筋/拔模在 SW2023 COM 未跑通，返回 `CAPABILITY_GAP` 不冒称成功 |
| ⑤ 开源发布 | `LICENSE`(MIT)、`THIRD_PARTY_NOTICES.md`、`.github/workflows/ci.yml` 已就绪，仓库无权重、无敏感资产 | 发布动作属对外操作，远端账户与仓库名需单独确认后执行 | 仓库不含 CC-BY-NC-4.0 权重，商用门禁仍在代码中 |

能力矩阵升级至 `4.0.0` / schema `2.0`：共 69 项（verified 16 · stable 15 · pilot 35 · blocked 3），工具 55 个；按三层验证边界把 9 项仅有 L1 离线单测证据的历史 `verified` 如实降为 `stable`，`capabilities.verify_contract()` 返回 `ok=True`。新增 `tests/test_v57_v40_gap_closure.py` 6 项；全量回归 `268 passed, 1 skipped`。

开源仓库：`https://github.com/lianglk863/solidworks-copilot`（MIT；`.github/workflows/ci.yml` 本地保留，待 OAuth 补 `workflow` scope 后补推）。

## V3.18.0 草图轮廓确定性修复层 + 真实 GPU 命中率复测（2026-12-28）

第 4 项「真实 GPU 翻译命中率 0/5」换办法复测：不动模型权重，从翻译侧加确定性轮廓修复保底，并从输入侧做点云重采样对照；命中率口径拆成 raw / repaired / compile 三档，分列不混算。

| 项 | 改了什么 | 实测结果 |
|---|---|---|
| 草图轮廓修复层 `pipeline/sketch_repair.py` | 仅当 `sketch_kernel.make_face` 首次构造失败时启用（`_make_face_raw` 不动）：零长边/退化弧清理、共线三点弧→直线、同向共线合并/折返尖刺删除、自交轮廓按弓高≤0.05 mm 离散后 shapely `make_valid` 取最大有效多边形（外环+内孔还原，丢弃碎片面积记账）、带洞面域整体无效时平面化兜底；所有动作写入 `actions` 透传到翻译结果 `repaired`/`sketch_repairs` | 固定 5 样本：共 8 条修复动作（`collinear_arc_to_line` ×5、`self_intersection_resolved` ×3）；修不了的（退化到 <2 边、语法截断）照旧拒绝 |
| 内孔绕向判定（`_make_face_raw`） | 布尔还原出的环 `Orientation` 标志恒 FORWARD 不可靠：内孔改按**带符号面积**判绕向（与外环同号才反），并给 `_loop_signed_area` 做弧采样；消除 `csg_plate_boss` 等多孔面的假无效 | 同一面外环 + 顺时针孔 + 圆孔：按带符号面积判后直接有效（修复层零动作），体积 84000 mm³ 与解析一致 |
| 测量口径与评测脚本 | `measure_hit_rate` 行内记录 `repaired`/`repair_actions`，报告拆 `raw_translate_hits` / `repaired_translate_hits` / `compile_hits`（`--compile-check` 走 build123d 编译 + STEP 复检）；`sketch_kernel.set_repair_enabled(False)` 供原始口径对照；新增 `benchmarks/run_sketch_repair_eval.py` | 官方口径复测（RTX 2080 / CAD-Recode v1.5 / `is_neural_inference=true`）：**raw 0/5 → repaired 5/5 → compile 5/5**（体积 119898.13 / 662835.92 / 2002948.69 / 306442.63 / 556341.26 mm³），117.17 s |
| 输入侧重采样对照（换点云种子） | 4 个种子（101/202/303/404）× 5 基准件 = 20 条独立点云各推理一次（贪心解码，1536 token）；用同一套修复层两档重评 | **raw 6/20（30%）→ repaired 15/20（75%）→ compile 15/20**；5 条仍拒 = 4 条几何退化（共线弧/零长边/面无效）+ 1 条模型输出语法截断；固定种子 5 条与 V3.15 夹具逐字节相同（贪心解码确定性） |
| 版本与能力 | `VERSION 3.18.0`、能力矩阵 version 2.5→**2.6**（63 项计数不变：pilot 35 / blocked 5），`cadquery_translate` evidence/limitation 改写（记录修复层与三档口径） | 新增 `tests/test_v56_sketch_repair.py` 5 项；改 `tests/test_v48` 两项夹具断言、`tests/test_v46` 口径断言 |

依赖：`requirements.txt` 新增 `shapely>=2.0`（自交轮廓平面化用；环境缺库时该项自动跳过、只做共线弧→直线等纯几何规则，WSL 侧补装 shapely 2.2.0 后 `test_v56+v48+v46` 15 passed）。

诚实边界：修复层是**确定性几何整形、非无损还原**——对自交轮廓会丢碎片（drum_screen 丢 707.71 mm² 与 138.92 mm²、bracket_plate 丢 17.84 mm²、box_flange 丢 73.19 mm²、csg_block_hole 丢 19.06 mm²，均记录在 action 里），不能把 repaired 当「模型输出合法」；raw 口径仍 0/5、重采样 raw 6/20 才是模型原生能力，repaired 15/20 是「模型+确定性修复」的组合能力；重采样换的是输入点云（采样种子），不是模型权重，两组数不可相加当泛化率；RTX 2080 / CAD-Recode 权重 CC-BY-NC-4.0 非商用；修复后仍须走下游编译校验、视觉判官与人工确认，不自动放行。

## V3.17.0 高级/机械配合 + 子装配 + 过程能力（Cpk）标定（2026-12-27）

补齐 `assembly.advanced_mates` 的剩余 6 类 FreeCAD 侧确定性配合与子装配，并给 `tolerance_chain_check` 加过程能力标定与实测样本通道。

| 项 | 改了什么 | 实测结果 |
|---|---|---|
| 高级/机械配合（`_fc_assembly_worker.solve_mates`） | `width` 宽度（取夹住 a 包围盒中心、面积最大、同分取间距最小的平行面，b 沿法向居中 + `offset_mm`）、`gear` 齿轮（`ratio` 或 `teeth_a/teeth_b`，默认外啮合反向 −teeth_a/teeth_b，`angle_a`/`phase_deg`）、`rack` 齿条（位移 = `sign`·节圆半径·θ；`pitch_radius_mm` 或 `module_mm×teeth_pinion/2`）、`cam` 凸轮（`profile` 升程表周期线性插值或 `lift_mm` 简谐升程）、`slot` 槽（销轴对准槽法向、落在槽线「起点 + `distance_mm`」，clamp 到槽长）、`hinge` 铰链（同轴心 + `angle_deg` + `limits_deg`）；旋转叠加统一为「基底朝向 ∘ 按序登记的自转」，同轴心 `spin_deg` 与 gear/rack/cam 转角可叠加不互判冲突 | `tests/test_v53_advanced_mates.py` 6 项：齿轮 20/40 齿 → 主动 90°、从动 −45°；齿条 r15、90° → 23.5619 mm；凸轮简谐 60° → 2.5 mm、升程表 90° → 6.0 mm；宽度在 ±20 立板间 `offset_mm=5` → 中心 x=5；槽 `distance=12` → 圆心 x=−18（垂直度 0、行内），超程 clamp 到槽长 75；铰链 30° → twist 30°、dof=0；全部求解后用最终 placement 独立复核 |
| 子装配 `subassemblies` | 组内独立求解 → 合成刚体复合形状作伪零件进父级求解 → 父级刚体变换与内部变换按 `_off` 语义复合展开到叶零件；`assembly_package` 校验名称/成员/共享/组内配合；`tree` 原有嵌套节点即子装配层级 | 子装配 fix (100,0,0) + 绕 Z 90°：base→pin 相对向量 (30,10,0) → (−10,30,0)（刚性不变量），干涉 0；欠约束 → `SUBASSEMBLY_UNDERCONSTRAINED`，未知成员 → `SUBASSEMBLY_BAD_PARTS` |
| 能力矩阵 | `assembly.advanced_mates` **blocked → pilot**（FreeCAD 侧确定性实现，非 SW 原生；仍无齿形接触/凸轮受力/柔性装配）；`assembly_delivery` limitation 更新；version 2.4→**2.5**（63 项：verified 17 / stable 6 / pilot 35 / blocked 5）；VERSION 3.17.0 | 工具数不变 51 |
| 过程能力标定（`pipeline/tolerance_chain.check`） | `capability` 块：每环 σ/均值/Cpk 及来源（`measured` 实测样本 / `declared_cpk` 声明 Cpk / `assumed_uniform` 均匀假设=隐含 Cpk 0.577）；装配均值漂移（按 dir 传播）+ σ 方差传播 + 正态近似良率/DPMO + σ 预算（Cpk 1.0/1.33/1.67 允许总 σ）；实测样本通道 `link.samples` / `link.process.samples` → `dist=measured`（ddof=1，蒙特卡洛从样本经验分布有放回重抽样）；样本 <2 或方差为 0 → needs_input | `benchmarks/run_capability_calibration.py` 4 条链独立解析复核全过：粮仓总高装配 σ=4.74763；M16 穿孔 Cpk 0.796、良率 99.1528%、DPMO≈8472；滚筒筛中心高 σ=0.653197；排料净空 Cpk 7.5048；`tests/test_v54_capability_calibration.py` 4 项 |
| 粮仓筒身 ±8 mm 假设 | 不编造实测数据：脚本读 `benchmarks/tolerance_chains/process_data/silo_shell_height_samples.csv`（列 `height_mm`，≥30 样本）有则替换复算，无则如实 `awaiting_measured_samples`，并给 what-if：筒身按 Cpk 1.0/1.33/1.67 时 σ 2.667/2.005/1.597 mm，装配 σ 2.884/2.286/1.938（现均匀假设 4.748） | 模板 `silo_shell_height_samples.template.csv`；通道已通（测试用合成样本验证 mean/σ/Cpk 与解析一致） |

诚实边界：高级配合是 FreeCAD 侧确定性运动学（齿轮只做传动比、凸轮只按升程函数给位移、槽为直线槽、子装配为刚体复合），不是 SolidWorks 原生配合；过程能力只对「给得出实测样本或声明 Cpk」的环成立，4 条链目前全是标准表/工程假设口径，其 Cpk 只表示假设口径、不能当过程能力对外引用；筒身 ±8 mm 仍待实测替换。仍未做：其余 5 项 blocked（sweep_loft_rib_draft、hole_wizard、view_derived、licensed_modules、visual_llm）、35 项 pilot 的逐项校准、真实 GPU 命中率仍 0/5。


给 SolidWorks 2023 配的本地「带教 + 交图把关 + 确认后替你干」工具。定位一句话：**AI 设计辅助人工作图**——人做决定、人点确认，机器负责查状态、给带数值的步骤、按设计单出图出料、并把每次交付的证据链落盘。

## V3.16.0 同轴心配合 + 尺寸链真实产品校准（2026-12-27）

两件遗留一起做：① 装配层的**同轴心配合**（`assembly.advanced_mates` 里最缺的一项）；② 用**真实产品**给 `tolerance_chain_check` 做校准（粮仓 V3.0、滚筒筛 V2）。

| 项 | 改了什么 | 实测结果 |
|---|---|---|
| 同轴心配合 `concentric` | `_fc_assembly_worker.solve_mates`：从零件圆柱面提取轴线（同轴同半径归组、按侧面积取主圆柱面；也可 `axis_a/axis_b` 用 `"Z"` 或 `{dir,origin}` 显式指定）→ 自动算旋转把 b 轴对齐 a 轴（最小旋转，`flip` 可反向）→ 平移使两轴线重合且「b 圆柱中点 = a 圆柱中点 + `offset_mm`」→ `spin_deg` 绕轴自转定相位；`assembly_package._validate` 同步校验；求解后用最终 placement 复算**轴线距离 <1e-4 mm、夹角 <1e-4°**，不过即 `MATE_CONCENTRIC_VERIFY_FAILED` | `tests/test_v51_concentric_mate.py` 4 项：φ10 销轴入 φ12 孔 → 落位 (30,10,0)、干涉 0、销轴自由度只剩绕 Z 自转（dof=1）；轴向沿 X 的销轴自动转 90° 进 Z 向孔；`offset_mm=20` 抬到 z=20、`spin_deg=90` 相位；失败路径 `MATE_NO_CYLINDER` / `MATE_AXIS_NOT_FOUND` / `ASSEMBLY_INTERFERENCE`（r7 过盈）/ `MATE_CONFLICT`（同零件再给 angle）/ `MATE_BAD_AXIS` / `MATE_BAD_CONCENTRIC` 全部 fail-closed |
| 尺寸链真实产品校准 | `benchmarks/tolerance_chains/` 4 条真实产品链 + `benchmarks/run_tolerance_calibration.py`：独立参考实现（2^n 角点穷举极值、解析 σ、解析均值）复核工具的极值/RSS/蒙特卡洛，并核对闭合环公称 = 产品设计基准 | 4/4 链全过：粮仓 V3.0 总高链 11 环 = 30000（±12.6 / RSS 16.446）、M16 穿孔链 φ18 H14 − 16 h13 = 2.00~2.70 mm（σ 0.1466、Cpk 0.80、超差 0）；滚筒筛 V2 中心高链 430+500=930、排料净空链 500−452=48 mm（极值下限 45.2 > 验收 20）；`tests/test_v52_tolerance_calibration.py` 4 项 |
| 能力矩阵 | `tolerance_chain_check` pilot→**stable**（真实产品校准完成）；`assembly.advanced_mates` 仍 blocked 但如实注明同轴心已接入、剩余缺口重列；`assembly_delivery` limitation 补 concentric 规则与边界；version 2.3→**2.4**（63 项：verified 17 / stable 6 / pilot 34 / blocked 6）；VERSION 3.16.0 | 工具数不变 51 |

诚实边界：concentric 是 FreeCAD 侧确定性配合（非 SolidWorks 原生配合），绕轴旋转自由、轴向位置按中点对齐约定（机械上的沿轴滑移未建模成约束），同一零件同时给 concentric 与 angle 视为冲突；尺寸链校准验证的是算法正确性，公差取自 GB/T 1800.2 / GB/T 1804-m / GB/T 3103.1 或报告声明的工程假设，**不是实测工艺数据**，未标定过程能力 Cpk；宽度/齿轮/齿条/凸轮/槽/铰链配合、子装配、其余 5 项 blocked 与 34 项 pilot 校准仍未做。

## V3.15.0 草图翻译器补强与 B/C 遗留处置（2026-12-27）

针对 V3.12 真实 GPU 推理 0/5 命中率的根因（CAD-Recode 真实输出是 CadQuery 2.6 Sketch 链，旧翻译器只认 XY 轴对齐 CSG）做补强，并逐项处置 B/C 路线遗留。工具 49→51（新增 `photo_to_pointcloud`、`engine_parity`），能力 61→63（`capabilities.yaml` version 2.2→2.3：verified 17 / stable 5 / pilot 35 / blocked 6），VERSION 3.15.0。

| 项 | 改了什么 | 实测结果 |
|---|---|---|
| Sketch 翻译器 | `pipeline/cadquery_sketch_translator.py`（纯 AST 白名单）支持 `Workplane('XY'/'ZX'/'YZ'…)`、`sketch/segment/arc/lineTo/moveTo/close/push/circle/rect/assemble/reset/face/finalize/extrude/union/cut`；`pipeline/sketch_kernel.py` 增加 OCP 2D 面域布尔 `regions_from_ops`/`extrude_regions`；`cadcmd/1` 的 `ADD_SKETCH/CUT_SKETCH` 支持 `regions`；`MAX_AST_NODES` 500→4000 | 关键语义修正：`Sketch.face(b, mode='a'/'s')` 是 **2D 面域并/差**（对照本机 `cadquery/sketch.py` 核实），`Workplane.face()` 才是 3D 选面；正对照 ZX 草图链体积 116000.0 mm³，3D 选面打孔 57989.38 mm³（解析一致） |
| 沙箱垫片对齐 | `pipeline/shim_sketch.py`、`pipeline/_cq_shim.py` 同步为 2D `face_ops` 面布尔，共用 `sketch_kernel`；保留 V3.11 CSG trace 通道 | 双引擎正对照 116000.0 vs 116000.0 mm³（相对差 0）；5 条真实输出两条支线同因几何缺陷 fail-closed |
| FreeCAD 可编辑特征树 | 草图 `ADD_SKETCH/CUT_SKETCH` → 原生 `Part::Extrusion`（表达式驱动深度/方向），`candidate_fc` 支持多 region 面资产 | 6 对象 / 14 别名单元格 / 3 原生特征；改 `op00_depth` -10→-12.5 体积 116000→141000 mm³，undo/redo 正确 |
| B/C 矛盾 1 / 5 | `delivery_package` 明确 `L1_editable` 与 `build_delivery_from_step` 的 `L2_step_only`（无特征树、`auto_release_allowed=False`）；`agent.tool_schemas()` 注入 `level` 并在 pilot/blocked 描述前加状态前缀 | 工具 schema 直接可见 `[PILOT/未达生产可用，须人工确认]` / `[BLOCKED/当前不支持]` |
| B/C 矛盾 4 | 新增 `pipeline/photo_pointcloud.py` + 工具 `photo_to_pointcloud`：已标定正交视图 1/2 张 → 256×3 归一化点云 + `domain_shift_report`；无定标 `CALIBRATION_REQUIRED` | `tests/test_v50_photo_pointcloud.py` 3 项通过；明确不是 VGGT/SfM，`domain_shift=unverified` |
| B/C 矛盾 6 | 新增 `pipeline/engine_parity.py` + 工具 `engine_parity`：翻译支线 vs 沙箱支线体积/包围盒相对差 ≤0.005 | 正对照通过；真实输出同因拒绝 |
| 装配深化 | `assembly_package`/`_fc_assembly_worker` 新增 `angle`/`fix(rot)` 单轴角度配合、`dof_analysis` 逐零件自由度、`instance_placements`（`qty>1` 实体实例 + 逐实例干涉；默认 `bom_only` 如实标注）、`tolerance_chain` 可选装配尺寸链 | `tests/test_v49_assembly_deepening.py` 5 项通过：4 物理实例 FCStd/爆炸/干涉；重叠实例 `pin#1×pin#2` 被拦住；缺偏移 `INSTANCE_PLACEMENTS_INCOMPLETE` |
| 真实 GPU 复测 | RTX 2080，CAD-Recode v1.5，`--max-new-tokens 1536 --with-sandbox --compile-check`，5 基准样本 | `is_neural_inference=true` 5/5、源码 5/5 语法 OK（791–1651 字符，AST 378–915 节点）；**`translate_hit_rate` 仍 0/5、`combined_rate` 0/5**。失败已从「翻译器不认识 API」变为「模型输出自身几何非法」：自交多边形 3 例（`box_flange` 已独立复核交叉边）、共线三点弧 2 例。详见 `V3.15.0_草图翻译器补强与BC遗留处置实测报告.md` |

回归：双端全量用例 239 项 —— Windows **238 passed / 1 skipped / 0 failed**（510.88 s），WSL2 **217 passed / 22 skipped / 0 failed**（189.33 s）；新增 `tests/test_v48_sketch_translator.py`（7）、`tests/test_v49_assembly_deepening.py`（5）、`tests/test_v50_photo_pointcloud.py`（3）。

诚实边界：翻译器 API 覆盖缺口已清零，但**不等于命中率提升**——CAD-Recode v1.5 在这 5 个基准件上仍未产出合法几何；模型权重 CC-BY-NC-4.0 非商用限制不变；高级机械配合、多视图 VGGT/SfM、视觉 LLM 复核仍为 blocked/未接入。

## V3.14.0 WSL Linux 全量失败清零（2026-12-27）

把 V3.13.0 交付时如实列出的 WSL 全量 `54 failed + 2 errors` 按根因逐组清零。工具 49 个与能力 61 项计数不变，`capabilities.yaml` version 2.1→2.2，VERSION 3.14.0。

| 根因组 | 原失败数 | 处置 |
|---|---|---|
| build123d 0.15（nanocct）与 cadquery-ocp 8.0.1 跨绑定混用 | 24 | WSL `sw312` 锁 `build123d==0.13.0` 并移除 `nanocct` 混装；CI 同步锁版；实测 `Box.wrapped` 回到 `OCP.OCP.TopoDS.TopoDS_Compound`、`BRepCheck_Analyzer.IsValid()=True` |
| 缺 FreeCAD 无头运行时 | 5（含 2 setup ERROR） | WSL 安装 FreeCAD 1.1.0 AppImage（`/root/freecad_python` 包装器 + `FREECAD_PYTHON`）；实测 `1.1.0` 与 `1.0.2` 差异：1.0.2 无头 `TechDraw` 投影 0 可见边并静默退出，故必须 1.1+ |
| 缺 win32com / Windows COM / Windows PE | 7 | 显式 `skipif(sys.platform != "win32")`，Windows 端照常全部执行 |
| 缺 OpenCV 与 numpy 导入耦合 | 5 | WSL 装 `opencv-python-headless`；`pipeline/visual_judge.py` 把 `import numpy as np` 从 `try: import cv2` 中拆出 |
| 缺 SimpleCADAPI / svglib / torch | 3 | WSL 建独立 venv `/root/venvs/simplecadapi`（仅 `simplecadapi==2.3.0.post1`，避免与主环境 OCP 混装触发 `TopoDS.Compound_s` 缺失）并补 `svglib`/`svgelements`/`torch==2.14.1+cpu`；CI 同步建隔离 venv 并设 `SWCOPILOT_STEP_PYTHON` |
| 硬编码 Windows 路径、大小写语义与反斜杠 | 12 | `server.py` 文档键统一按 Windows 语义归一化大小写/斜杠；`pipeline/addin_bridge.py::_existing` 归一化反斜杠；`pipeline/_fc_drawing_worker.py` 兼容 FreeCAD 1.0/1.1 TechDraw 模板路径；`pipeline/agent.py::tool_tier1_gate` 接受显式证据目录；依赖本机外置照片/STEP/`_v3x_verify` 产物的用例加显式 `skipif`（不是假通过） |
| Python 3.12 vs 3.13 AST 拒绝码差异 | 1 | `test_v42_c_route.py` 接受 `AST_TOO_LARGE`（3.12）与 `AST_TOO_DEEP`（3.13） |

测试：WSL2 Ubuntu 26.04 全量 **200 passed / 24 skipped / 0 failed**（182.33 s，24 项均为显式声明的 Windows 专有 7 项与本机外置资产/未入库验证产物 17 项）；Windows 本机全量 **223 passed / 1 skipped / 0 failed**（485.68 s，唯一 skip 为无 docker 的容器用例）。`.github/workflows/ci.yml` 锁定依赖版本并把可移植集扩至除 FreeCAD 依赖的 3 个文件以外的全部用例。实测明细见 `V3.14.0_WSL全量失败清零实测报告.md`。

## V3.13.0 Docker 容器强隔离 + 模型许可门禁 + Linux/macOS CI（2026-12-27）

补上一轮列的「能力已建、缺真机或环境证据」三项；工具 49 个不变，能力 61 项不变（`capabilities.yaml` version 2.0→2.1），VERSION 3.13.0。

| 项 | 改了什么 | 实测结果 |
|---|---|---|
| Docker 强隔离 | `pipeline/sandbox_exec.py` 新增 `isolation="docker"`（默认仍为 `process`，`auto` 才回退并如实标注）；`build_docker_argv()` 固定 `--network=none --read-only --memory=1g --memory-swap=1g --pids-limit=64 --cpus=1 --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534 --tmpfs /tmp(noexec,nosuid)` + pipeline `:ro` 挂载；`docker/sandbox.Dockerfile`（python3.12 + cadquery-ocp 8.0.1.2.0 + numpy + libGL 等系统库） | WSL2 Ubuntu 26.04 / Docker 29.1.3 真跑：同一盒-孔-柱样本 `ok=true`、55460.4 mm³、`elapsed_ms=8790`、STEP 23,155 B、内核 `brep_valid=true`，返回 `isolation.level=container / container=true / network_isolated=true / filesystem_isolated=true`；旁证：容器内联网 `Errno 101 Network is unreachable`、写 `/etc` 失败 `OSError`、`uid=65534`、`pids.max=64`、`memory.max=1073741824`；显式 docker 但缺 CLI/镜像 → `SANDBOX_DOCKER_UNAVAILABLE` / `SANDBOX_DOCKER_IMAGE_MISSING` fail-closed，不降级执行 |
| 模型许可门禁 | `gen_adapter.UPSTREAM_MODELS` 每项加 `license_spdx / commercial_use_allowed / commercial_block_reason`；`propose_from_upstream(..., commercial_use=True)` 在调用任何推理后端之前拦截 → `UPSTREAM_LICENSE_BLOCKED`；所有返回带 `license` 字段；`upstream_catalog` 增 `license_gate` 汇总；`agent.cad_candidate_propose` 与 `gated_pipeline` 透传 `commercial_use` | 4 个上游模型（CAD-Recode CC-BY-NC-4.0、UniCAD-MLLM/VGGT-CAD 许可未核验、VGGT 权重非商用）全部 `commercial_use_allowed=false`；测试计数确认被拦时 `infer_fn` 调用 0 次；研究用途（默认 `commercial_use=false`）照常通过并携带许可字段 |
| Linux/macOS CI | `.github/workflows/ci.yml`：`portable-suite`（ubuntu-latest + macos-latest 跑 15 个可移植测试文件）+ `docker-isolation`（ubuntu-latest 真构镜像跑容器隔离用例）；`pipeline/drafting.py` 顶层 `pythoncom/win32com` 改成非 Windows 可导入 | WSL Linux（Python 3.12）实跑：可移植子集 113 passed / 7 skipped；全量 224 项收集后 161 passed / 54 failed / 7 skipped / 2 errors——失败均为仓库既有跨平台欠账（FreeCAD 未装、win32com 仅 Windows、未入库 `_v3x_verify` 产物、OCP 版本差异），明细见交付报告 §3 |
| 开源发布准备 | 新增 `LICENSE`（MIT，仅覆盖本仓库自有代码）与 `THIRD_PARTY_NOTICES.md`（CAD-Recode 权重/官方源码 CC-BY-NC-4.0 不随仓库分发、不进商用路径）；`.github/workflows/ci.yml` 可供 GitHub 公开仓库直接使用 | 220 个跟踪文件中无模型权重、无 `cadrecode_model.py`；未推送任何远端（对外动作需先确认） |

测试：新增 `tests/test_v47_isolation_license.py` 12 项（默认隔离/argv 全参数/无 CLI 与无镜像 fail-closed/auto 回退/非法值拒绝/真实容器/许可目录/商用拦截/研究放行/工具透传/未知模型），Linux WSL 含真容器 12 passed；Windows 全量见下。诚实边界：Windows 本机 PATH 无 docker，仍走 `process_guarded`；容器强隔离只在 WSL2 Linux 实测；GitHub Actions 未实际触发（仓库无远端）；干净 Linux 上全量套件仍有 19 个测试文件不可移植（明细见 `2026-12-27_Docker隔离与许可门禁/V3.13.0_Docker隔离_许可门禁_CI实测报告.md` §3）。

## V3.12.0 真实 GPU 推理实测（2026-12-27）

把 V3.10 留白的「真实 GPU 命中率」补成本机实测：RTX 2080 8GB 上以官方 CAD-Recode v1.5（权重 SHA256 `6fe6acab…a05d6c` 与 HF 一致）+ Qwen2-1.5B tokenizer 起本地 `server.py`（torch 2.14.1+cu126 / transformers 4.47.1 / bf16 / 768 token），`measure_hit_rate.py --with-sandbox` 跑 5 个基准件；工具/能力计数不变（49 / 61 / version 2.0），版本 3.12.0。

| 项 | 实跑结果 |
|---|---|
| 推理环境（`/health` 自报） | `device=cuda`、`loaded=true`、模型加载 7.87 s；GPU 占用 5562 MiB / 8192 MiB（含桌面约 1.9 GB），torch 分配 2.88 GB；`is_neural_inference=true`（5/5 行服务端自报，含 1 条 502 截断） |
| 5 样本真实命中率 | `samples=5, http_ok=4, code_outputs=4`；`counts={TRANSLATE_FAILED:4, HTTP_ERROR:1}`；**translate_hit_rate=0.0（0/5）**、`sandbox_rescue_rate=0.0`、`combined_rate=0.0`；耗时 124.98 s（单样本生成 13.5–31.5 s，约 24 tok/s） |
| 为什么 0 命中（真实输出分布） | 4 条有效源码都是 `w0=cq.Workplane('ZX'/'XY', origin=…).sketch().segment(...).arc(...).close().assemble().finalize().extrude(...)` 链：`AST_TOO_LARGE`×2（627/696 节点 > 500 上限）、`UNSUPPORTED_CADQUERY`×2（`ZX` 平面 / `.sketch()`）；沙箱 4 条全失败（`CQ_SHIM_UNSUPPORTED`×2、`SANDBOX_EXEC_ERROR`×2）；1 条（drum_screen）768 token 打满未出结束标记 → 502 `EMPTY_OUTPUT` |
| 实跑暴露并修复的 3 处契约问题 | ① `measure_hit_rate.py` 请求体原为顶层 `points`，与 `server.py`/`gen_adapter` 的 `{model, observation:{points}}` 不一致 → 首跑 5/5 被 400 拒；已改同契约，桩服务同步校契约 ② `server.py` 502 `EMPTY_OUTPUT` 补 `is_neural_inference=true`/`device`/`elapsed_s`；测量端从 `HTTPError` 体读回自报，`is_neural_inference` 改为“所有带自报的回答都为 true” ③ `extract_model_class.py` 过滤 demo 专用 import（open3d/trimesh/cadquery/pytorch3d/numpy 等 8 行），抽出的模块只依赖 torch/transformers |
| 回归 | 新增 `tests/test_v46_gpu_measure_contract.py`（3 项：请求契约 / 502 自报 / 抽取过滤）；`--self-test` 桩复测仍 5 样本 `TRANSLATED 1 / TRANSLATE_FAILED 4`、`is_neural_inference=false`；全量 pytest 见交付报告 |

诚实边界：样本为本项目 5 个基准件（非官方 DeepCAD/Fusion360 测试集），采样是面积加权随机顺序（官方用 FPS），结论只代表「本机 + 本基准 + 768 token」；0 命中说明当前翻译器/沙箱覆盖不了模型的真实输出风格（草图段-弧-拉伸链），不代表模型无能力；权重许可 CC-BY-NC-4.0 仅研究评估用。详见 `V3.12.0_真实GPU推理实测报告.md`。

## V3.11.0 沙箱→可编辑特征树回退路径（2026-12-27）

补 V3.10「沙箱支线可编辑性回退」（B/C 矛盾 1）：沙箱垫片执行时同源记录 CSG 图元 trace，宿主侧重建为 cadcmd/1 并经主内核体积交叉校验，通过则走 candidate_delivery 出可编辑特征树，不通过则明确降级 STEP 候选（L2）。工具/能力计数不变（49 / 61 / version 2.0），版本 3.11.0。

| 改动 | 实跑结果 |
|---|---|
| `pipeline/sandbox_feature.py`（新）+ `_cq_shim.py` trace + `_sandbox_exec_worker.py`/`sandbox_exec.py` 透出 `trace` | `box(100,60,10)+孔r15深5+柱r8h30`：trace 3 条 → `ADD_BOX/CUT_CYL/CUT_CYL`；重编译 55460.4 mm³ vs 沙箱 55460.399 mm³（相对差 1.8e-08） |
| `sandbox_feature.rebuild(to_fcstd=True)` | 原生特征树 5 个、6 对象、16 别名/16 表达式、UndoMode=1；改 `op00_lx` 100→125 体积 55460.4→70460.4、undo 还原、redo 回改；STEP 复测通过 |
| `gen_adapter` + `agent.sandbox_execute` | 可重建 → `program_source=sandbox_trace_rebuilt` / `feature_program`；不可表达（cutThruAll / sphere / `.val()`）→ `sandbox_step` + `SANDBOX_TRACE_MISSING`；CUT 先于 ADD、体积不一致 → fail-closed 降级 |
| `fc_drawing.py` / `delivery_package.py` BOM 门禁 `bom_min` | 沙箱重建程序跑完整 `candidate_delivery`：**ok=True（5.1 s）**，四视图/2 尺寸/BOM 1 行（`generic_csg` 单件按 `max(1,len(bom_names))` 校验）/DXF 29,537 B/SVG 8,236 B/PDF 4,878 B/FCStd 8,294 B/manifest SHA256 6 项；模板候选仍 ≥3 行，V3.10 负结果不变 |

诚实边界：只重建轴对齐 CSG 图元；体积交叉校验只比体积不比拓扑；L2 的 STEP 候选没有特征树；详见 `SANDBOX_TO_FEATURE_TREE.md`。

## V3.10.0 装配层级（多零件配合/BOM 树/爆炸图）+ 隔离沙箱执行（2026-12-27）

补 P2 里「装配层级」与「翻译器覆盖不到的模型输出」两块；工具 47→49、能力矩阵 59→61（version 2.0，pilot 31→33）：

| 工具/模块 | 补什么 | 实跑结果 |
|---|---|---|
| `assembly_delivery` + `pipeline/assembly_package.py` + `pipeline/_fc_assembly_worker.py` | 装配层级：多零件 → 轴对齐配合求解（fix/mate/coaxial）→ FreeCAD `App::Part` 层级装配 → 两两干涉 → BOM 树与汇总 → 爆炸视图（FCStd/STEP/等轴测 SVG） | 3 零件 4 实例：plate z=9.0、pin z=22.0；App::Part 3 组/Part::Feature 3 个重开一致；干涉 0 处；BOM 3 行 70116.792 mm³ / 0.5594 kg（Q235B 占位）；爆炸偏移 0/30/60 mm，SVG 132 KB；欠约束/配合冲突/干涉/树非法全部 fail-closed |
| `sandbox_execute` + `pipeline/sandbox_exec.py` + `pipeline/_sandbox_exec_worker.py` + `pipeline/_cq_shim.py` | 隔离沙箱：AST 白名单预检 → `python -I` 子进程 + 临时 cwd + 最小环境 + 超时强杀 → 受限 builtins/导入 → STEP → OCP 内核复检 | 盒-孔-圆柱链 STEP 55460.4 mm³ 与解析值一致；`import os`/`open`/下划线属性/`with`/`subprocess` 静态拒绝且无落盘副作用；`fillet` 返回 `CQ_SHIM_UNSUPPORTED`；`gen_adapter.propose_from_upstream(allow_sandbox=True)` 承接翻译失败输出（`program_source=sandbox_step`） |
| `tools/cadrecode/measure_hit_rate.py` | 真实命中率测量：STEP→表面采样 256×3 归一化点云 → `/infer` → 翻译器分类统计 | 桩服务自检通过（统计口径验证：TRANSLATED/TRANSLATE_FAILED 分类、`is_neural_inference=false` 原样记录）；**真实 GPU 未跑**（详见下） |

诚实边界：魔搭免费 A10 需网页登录的交互式 notebook，本机无登录 token、无 CUDA、无权重，**真实神经推理命中率尚未取得**；沙箱是进程级隔离（非容器/非网络隔离）；装配配合仅轴对齐平移；详见 `V3.10.0_装配层级与沙箱实测报告.md`。

## V3.9.0 C 路线部署套件 + 候选可编辑特征树 + 工程交付包（2026-12-27）

把「C 路线真模型怎么接」落成可部署套件 + 安全翻译器，并把上一轮复盘的缺口按实测补齐；工具 45→47、能力矩阵 57→59（version 1.9，pilot 29→31）：

| 工具/模块 | 补什么 | 实跑结果 |
|---|---|---|
| `cadquery_translate` + `pipeline/cadquery_translator.py` | C 路线零信任入口：CAD-Recode 输出的 CadQuery Python 源码 → `cadcmd/1 generic_csg`（纯 AST 白名单，绝不执行输入代码） | 合法 CSG 样例 `box(100,60,10).cut(cylinder(8,30)).union(box(20,20,10))` → `ADD_BOX→CUT_CYL→ADD_BOX`，OCP 编译体积 **61989.4 mm³** 与解析值一致，STEP 复检有效；10 类白名单外输入（`import os`/循环/函数/`fillet`/`faces`/`cutThruAll`/双独立根/非字面量参数/YZ 平面/空串）全部 `UNSUPPORTED_CADQUERY` 拒绝；HTTP 后端返回 `cadquery_code` 自动翻译（`program_source=cadquery_translated`），翻译失败 `UPSTREAM_TRANSLATE_FAILED` |
| `tools/cadrecode/` | GPU 侧部署套件（隔离环境） | Dockerfile 锁 `pytorch 2.5.1+cuda12.4` 与 `cadquery-ocp==7.7.2`；`server.py` 只返回源码文本不 `exec`（`/health`、`/infer`、256×3 点云校验、语法体检）；`extract_model_class.py` 从官方 demo.ipynb 抽类；`colab_cadrecode.ipynb` 5 步起服务+隧道；`set_backend.py` 写配置前自动备份 |
| `candidate_delivery` + `pipeline/candidate_fc.py` + `pipeline/delivery_package.py` | 缺可编辑性（候选路径）+ 缺工程交付面 | 任意 `cadcmd/1` 候选 → OCP STEP + FreeCAD 原生可编辑 FCStd（Spreadsheet 别名 + `Part::Box/Cylinder/Cut/MultiFuse` 表达式 + undo/redo）+ TechDraw 四视图（主/左/俯/A-A 剖视）+ 尺寸 + BOM + 干涉 + 可选公差链 + manifest SHA256。CSG 候选实测：8 对象 / 23 别名 / 23 表达式 / 4 原生特征；改 `op00_lx` 100→125 体积 **65989.4→79989.4 mm³**，undo 还原、redo 复现、FCStd 重开一致、STEP 独立复测通过；图纸门（4 视图/2 尺寸/3 条 BOM/干涉 0 处）全过；未给公差链 `needs_input` 不编造 |

详细部署与免费 GPU 渠道见 `CADRECODE_C_ROUTE_DEPLOY.md`，缺口逐项对照与实测见 `V3.9.0_C路线与缺口补齐实测报告.md`。

## V3.8.0 生成式候选与四段式强制门禁（2026-12-27）

把「AI 出候选 → 几何内核校验 → 视觉判官打分 → 人工确认」做成结构性强制链路；核验 CAD-Recode / UniCAD-MLLM / VGGT-CAD / VGGT 的许可、基准与本机运行条件，工具 42→45、能力矩阵 54→57（version 1.8）：

| 工具 | 开源来源/机制 | 实跑结果 |
|---|---|---|
| `upstream_catalog` | CAD-Recode(CC-BY-NC-4.0)、UniCAD-MLLM、VGGT-CAD(IR=0.3020)、VGGT 目录 + 运行前置 | `torch 2.14.1+cpu / cuda=False / CadQuery-OCP 冲突 / 权重未缓存` → `UPSTREAM_UNAVAILABLE`；源码字符串输出 `UNSAFE_CODE_REJECTED`；不伪造神经候选 |
| `cad_candidate_propose` | 学习 CAD-Recode/UniCAD-MLLM 可执行程序与 VGGT-CAD 几何感知选帧 | `cadcmd/1` 受控命令 DSL + 有界修复；40 组损坏样本 raw 失效率 85.0% → 修复后 0.0%（触发 34 组）；参考物定标反推候选假设族，无标尺「仅比例模型，待标定」 |
| `gated_pipeline` | OCP B-Rep + 磁盘 STEP + 隔离子进程独立复测 + V3.7 视觉判官 + 人工 four-checklist | `skip_gates/auto_release` → `GATE_BYPASS_DENIED`；7 组候选内核 7/7、独立 STEP 7/7，视觉 V2 0.7819 放行 / V1 0.3206 阻断；无人工确认 `delivery_gate=block`，四项清单齐备 + operator 后 `allow` |

详见 `V3.8.0_生成式候选与四段门禁实测报告.md`。

**神经模型接线补完**：`gen_adapter.py` 新增 `register_backend`（进程内 callable）、`SW_AI_NEURAL_BACKEND_CONFIG` / `config/neural_backends.json`（HTTP JSON 推理后端）、`provider_status`；神经候选通过 `cadcmd/1` 校验后自动作为 `neural_<model>` 进入 `gated_pipeline` 四段门禁。示例服务 `tools/neural_infer_server_example.py`（明确标 `mock_probe` 非神经推理）、配置模板 `config/neural_backends.example.json`、完整步骤见 `NEURAL_BACKEND_GUIDE.md`。

**B 方式 HTTP 已接入并跑通（2026-12-27 实测）**：`config/neural_backends.json` 已启用 `cad_recode → http://127.0.0.1:8090/infer`，示例服务常驻 8090；`_run_v40_http_e2e.py` 走默认配置实测：`neural_cad_recode` 0.8053 / `cand_00` 0.8034 通过 OCP 内核 + 独立 STEP 复测 + 视觉判官，人工确认前 `block`，四项清单 + operator 后 `allow`，绕过 `GATE_BYPASS_DENIED`，无标尺 `block`。同轮修复两处缺陷：HTTP 服务端自报 `mock_probe` 元数据被 `http_json` 模板标签覆盖（误标 `is_neural_inference=True`）；视觉判官只取单扇导致对称双扇选侧偶然性（旧候选另一扇 0.8262 被误拒，现配对取最优，V2 0.7819 不变 / V1 0.3222 仍拒）。证据见 `_v40_verify/http_e2e.json` 与 `tests/test_v40_http_b_wiring.py`。

**镜像三层修复（V4.1 同版，2026-12-27）**：视觉判官改为整门联合归一化 + 固定对应 + 显式手性字段（`chirality`：对称近等 `|identity-mirror|≤0.02` 标 `symmetric_ambiguous` 不宣称方向正确，镜像更优 `MIRROR_MISMATCH` 阻断），并补层2 不对称锚点门（`anchor_specs`，异侧/缺锚点阻断）；`contour_iou_of` 改填全部外轮廓。实测候选 0.7888（0.8176/0.6715/0.9295）放行、V2 0.7490 放行、V1 0.5387 拒绝；合成手性夹具触发 `MIRROR_MISMATCH`；锚点门三分支实测。详见 `V4.1_镜像三层修复实现说明.md` 与 `tests/test_v41_mirror_chirality.py`。

## V3.7.0 P1 图→模型视觉闭环（2026-12-27）

直接搬运 OpenCV 5.0（Apache-2.0）+ OCP/OCCT + scipy，补「独立视觉判官、标尺与相机标定、公开基准与指标」三项 P1 门槛；工具 39→42、能力矩阵 51→54（version 1.7）：

| 工具 | 开源后端 | P1 缺口 | 实跑结果 |
|---|---|---|---|
| `visual_judge` | OpenCV 5.0 + OCP STEP 三维投影 | 独立视觉判官（数值门 + 差异热图） | 滚筒筛现场照 vs V2 渲染+STEP：门板 IoU 0.8038 / 观察窗 0.6568 / STEP 投影 0.7868，综合 0.7819 放行；V1 返工初版 0.3206 阻断；交叉拓扑 0 分阻断 |
| `photo_scale` | OpenCV 5.0（calibrateCamera / solvePnP / findEssentialMat） | 标尺与相机标定 | 559 mm/550 px → 1.016364 mm/px，门宽 559.0 mm（0.0%）、门高 1057.0 mm（0.3%）；无标尺强制「仅比例模型，待标定」并阻断；4 视角棋盘格 fx 偏差 0.65% / RMS 0.17 px，PnP RMSE 0.0 px，本质矩阵内点 85% |
| `benchmark_run` | manifest + OCP + trimesh + scipy | 公开基准与失败率 | 6 样本（真照 V2 / V1 返工负样本 / 3 组带标尺多视角参数扰动 / 异拓扑负探针）门禁准确率 1.0000，几何 Chamfer 2.679~10.207 mm、3D IoU 0.9052~0.9527、视觉 IoU 0.925~0.9958、可编辑性 20 对象/30 表达式全联动 |

详见 `V3.7.0_P1闭环实测报告.md` 与 `benchmarks/manifest.json`。

## V3.6.0 第一梯队硬门槛（2026-12-27）

直接搬运 FreeCAD 1.1.0（LGPL-2.1+，Sketcher / Spreadsheet / Part / TechDraw）+ svglib 2.6 + ezdxf + reportlab，把「跨平台无头内核、真参数化特征树、工程图与制造交付」三项硬门槛补进主路径；工具 35→39、能力矩阵 47→51（version 1.6）：

| 工具 | 开源后端 | 硬门槛 | 实跑结果 |
|---|---|---|---|
| `fc_runtime_status` | FreeCAD 1.1 / OCCT | 跨平台无头内核，去 Windows/SW 绑定 | FreeCAD 1.1.0 headless，5 模块齐备、`solidworks_dependent=False`；三平台 CI 配置 `.github/workflows/tier1_cross_platform.yml` |
| `fc_param_tree` | Spreadsheet + Sketcher + Part + `fc_proxy` | 真参数化特征树（非重跑脚本） | 20 对象 / 7 草图 / 6 约束 / 30 表达式、`UndoMode=1`；改 φ904→1004、长 860→920、孔排 3→4、箍 3→4 全联动，undo/redo 全还原；重开 `.FCStd` 改 φ904→1104 冲孔筒体积 14.53M→17.77M 自动重算；STEP 独立复测 valid=True 5 solids |
| `fc_drawing` | TechDraw + svglib + ezdxf + reportlab | 国标工程图与制造交付 | 主/左/俯 + A-A 剖视 4 视图 Up-to-date、2 个有效尺寸、3 条 BOM、5 实体精确干涉 0 处；DXF/SVG/PDF 中文 A3 目视检查无越界 |
| `tier1_gate` | 实测证据汇总 | 门禁不谎报 | 三项 verified；Linux/macOS 仅 CI 配置、明确标 pending；P1（视觉判官/标尺标定/公开基准）未计入 |

详见 `V3.6.0_第一梯队硬门槛实测报告.md`。

## V3.5.0 开源补足（2026-12-26）

针对 V3.4.0 的 6 条不足，直接搬运 build123d 0.13（Apache-2.0）、OCP/OpenCascade 8.0（LGPL-2.1+）、OpenCV 5.0（Apache-2.0）、three.js r128（MIT）、trimesh 5.1（MIT），新增**与 SolidWorks COM 完全解耦的无头层**，工具 31→35、能力矩阵 43→47（verified 14 / stable 4 / pilot 23 / blocked 6）：

| 工具 | 开源后端 | 补足 | 实跑结果 |
|---|---|---|---|
| `oss_build` | build123d + OCP | 无头/CI、多拓扑、参数化、真实冲孔 | 4 模板全部 STEP 独立复测通过；`drum_screen` 13 实体 / 464 面 / **384 个真实错排圆孔**，23.2 s |
| `oss_series` | build123d | 参数派生系列 | TCQY63/80/100 三型号包围盒随参数变化，13 实体全部复测一致 |
| `oss_photo` | OpenCV | 照片轮廓与尺寸半自动量取 | 滚筒筛单扇门 559.0×1057.0 mm（人工 559×1060，误差 0.3%），门窗误差 ≤2.4% |
| `oss_preview` | three.js + trimesh | Z-up 自包含交互预览与多视角 PNG | 7.89 MB 单文件 HTML（227,880 三角面）+ 无头 Edge 5 视角出图，绕开 SW 视图侧翻 |

**仍保留的边界**：无头层不产出原生 `.SLDPRT/.SLDDRW`，照片定标仍须人工给 `reference_mm`，SW 侧 6 项 `blocked` 未变，原 COM `connect(close_all=True)` 行为未改（新路径是绕开而非修复）。详见 `V3.5.0_开源补足实测报告.md`。

---

系统分四层，V3.1.0 建了第四层（可信交付层），V3.2.0 把第二梯队 4 个开源项目接进这一层，V3.3.0 把评估里「只借思路、不接代码」的 3 个项目按建议落地（实体数值门、五角色评审链、SOMA 功能路线图），V3.4.0 把真机盘点里「已安装未调用 / 设计里没用上」的 SolidWorks 原生功能接成 5 个新工具（特征建模总线、零件导出、工程图副本补标、装配体副本爆炸、插件盘点/加载），3 项 blocked 升 pilot；同版补全再把原 blocked 的钣金自动建模、焊件自动建模、Motion 运动算例 3 项接成工具（`sheetmetal_build`/`weldment_build`/`motion_sim`）并真机实测，工具 28→31、能力矩阵 43 项（pilot 20 / blocked 6）：

| 层 | 入口 | 能力 | 不做什么 |
|---|---|---|---|
| L1 副驾面板（V1，`server.py` + `panel/`） | 浏览器 `http://127.0.0.1:8765` | 只读状态、建议卡、白名单采纳（仅 3 类动作）、交图体检、报错速查、一键诊断、陪练/薄弱项/复盘、交付门禁 G1–G8、真机验收、GD&T、防 NG 参数体检 | 不改尺寸、不改特征参数、不删配合；白名单外一律拒绝 |
| L2 设计流水线（V2，`pipeline/`） | `python pipeline\runner.py --spec …` | 设计单 JSON → 校验/DFM → 建模（写材质）→ 装配（配合 + 干涉）→ 工程图（自动带尺寸）→ 下料 DXF/套料 → 报告 | 只支持「底板 + 立板 + 1~2 片三角筋板」板式支架一种拓扑；不做形位公差/粗糙度/配合自动标注 |
| L3 自建智能体（V2.1，`pipeline/agent.py`、`agent_mcp.py`） | WorkBuddy MCP / 命令行 `-i` / OpenAI 兼容端点 | 31 个工具：查状态、手动指导、口语需求转设计单、确认后建模、图纸体检、DFM、知识库检索与出图预检、能力矩阵、尺寸链、知识溯源、配合查表、STEP 独立复测、契约复测、改图守卫、实体数值硬校验、五角色评审、特征建模（拉伸/切除/旋转/圆角/倒角/抽壳/阵列/镜像/属性/配置）、零件导出 STEP/IGES/STL、工程图副本补标、装配体副本爆炸、插件盘点/加载、钣金自动建模（基体法兰+边线法兰+平板型式）、焊件自动建模（矩形草图+焊件轮廓+结构构件）、运动算例（引力+恒速马达→计算→判结果有效性）等 | 确认前不动 SolidWorks；缺参数只问不编；连不上 SolidWorks 降级 `deck_only` 只给手动步骤 |
| L4 可信交付层（V3.1 建层，V3.2 接入第二梯队，V3.3 接入只借思路的 3 项，V3.4 接入盘点功能与钣金/焊件/运动算例） | 智能体工具 + runner 自动落盘 + 独立命令行 | 能力四级标签、统一状态词表与 Trace、交付新鲜度门禁、0–100 风险分、图纸追加 4 项检查、知识库 SHA256 溯源与人工审核、尺寸链（极值/RSS/蒙特卡洛/灵敏度）、配合查表、STEP 独立复测、交付契约复测、改图守卫、实体数值硬校验、五角色评审链（规划/几何/实现/修复/独立评判）、审批审计链、结构化失败报告、SolidWorks 原生特征建模/导出/补标/爆炸/插件盘点/钣金建模/焊件建模/运动算例 | 6 项能力明确登记为 blocked，调用返回 `CAPABILITY_GAP`，不谎报成功；视觉评审 `review.visual_llm`、扫描/放样/筋/拔模、异型孔向导、派生视图、高级配合/子装配、专业插件求解器 |

版本：`3.7.0`（见 `VERSION`；逐版明细见 `CHANGELOG.md`）。V1 面板只监听本机 `127.0.0.1`，不联网、不上传模型；V2/V3 只有显式配置外部 LLM 端点时才联网。

---

## 0. V3.4.0 一页看懂

四层能力之上，V3.1 解决「**工具跑完 ≠ 任务完成**」，V3.2 解决「**算出来的东西要有出处、要能被独立复测**」，V3.3 解决「**实体先量数值、评审有分工有留痕、不该碰的代码不碰**」，V3.4 解决「**真机里已装、已许可、但设计流程没用上的 SolidWorks 原生功能接进工具层，做不到的照实 blocked**」：

| # | 机制 | 模块 | 一句话 |
|---|---|---|---|
| 1 | 能力矩阵（四级标签） | `capabilities.yaml` / `capabilities.py`（`capabilities.json` 镜像） | 43 项 = 31 工具（verified 13 / stable 4 / pilot 14）+ 12 项能力（pilot 6 / blocked 6）；未登记或 blocked → `CAPABILITY_GAP` |
| 2 | 统一状态词表 | `trust.py` | 所有结果归到 `ok / needs_input / deck_only / failed` 四态 |
| 3 | 结构化 Trace | `trust.py` + `pipeline/runner.py` | 每步记 name/status/耗时/输入指纹，落 `trace.json` |
| 4 | 交付新鲜度门禁 | `freshness.py` | 本轮没重写的旧文件 → `STALE_ARTIFACT` 拒绝交付；空目录 `NO_ARTIFACTS` |
| 5 | 交付清单与回读 | `freshness.py` | 落 `artifacts.json`（路径/字节/mtime/SHA256），`verify` 可查缺件/篡改 |
| 6 | 0–100 风险分 | `risk.py` | 确定性加权，每个扣分因子可解释；命中阻断因子 → `failed` |
| 7 | 图纸追加 4 项检查 | `drawing_check.py` | BOM↔气泡、重复标注、图框越界、尺寸链开口/闭合 |
| 8 | 知识库溯源 | `knowledge/provenance.py` | 83 条全部打内容 SHA256，默认全部「待人工复核」，人工 `approve` 才算已审核 |
| 9 | 尺寸链 / 公差累积 | `pipeline/tolerance_chain.py` | 极值法 + 均方根法（±3σ 假设）+ MMC 奖励公差 + **V3.2 蒙特卡洛 + 灵敏度** |
| 10 | 审批审计链 + 失败报告 | `pipeline/runner.py`、`pipeline/agent.py` | 确认后先落 `approval.json` 绑定设计单指纹；失败落 `delivery_blocked.json` |
| 11 | 极限与配合查表（V3.2） | `pipeline/fits_check.py` + `standards/iso286-1-2010.json` | ISO 286-1:2010 / GB/T 1800.1 已验证子集，算偏差/间隙/过盈或筛候选；超出子集一律拒绝 |
| 12 | STEP 独立复测（V3.2） | `pipeline/step_verify.py` + 隔离 venv（SimpleCADAPI/OCP） | 不经 SolidWorks，子进程重开 `.step` 量 BREP 有效性/包围盒/体积/面积，按期望比对 |
| 13 | 交付契约复测（V3.2） | `pipeline/contract_verify.py` + `_dxf_measure_worker.py` | 设计单锁成契约 → 独立子进程重开下料 DXF 实测 → 不符/缺件即 `CONTRACT_FAILED` 阻断交付 |
| 14 | 改图守卫（V3.2） | `pipeline/drawing_edit.py` | 白名单计划改 DXF 副本，受保护图层两级强制不动，永不动原图，出修订对比 |
| 15 | 实体数值硬校验（V3.3，借鉴 CADSmith） | `pipeline/solid_metrics.py` | 实体生成后先量数值：BREP 有效性/实体数/面数/包围盒/体积/面积，硬规则不过即 failed，数值门在视觉评判之前；视觉层仍 blocked |
| 16 | 五角色评审链（V3.3，借鉴 Multi-Agent-CAD） | `pipeline/role_review.py` | 规划 → 几何 → 实现 → 修复 → 独立评判者；中间产物 5 份 JSON + 审计报告 + SHA256 清单，修复历史逐轮留痕；评判者结论为准，分歧记录在案 |
| 17 | SOMA 功能路线图（V3.3，GPL 只看不用代码） | `docs/SOMA_roadmap_功能路线图.md` | 只记功能方向与优先级（参数滑块/爆炸/剖面/FEM/技能规则包/导出），不拷任何 SOMA 代码 |
| 18 | 特征建模总线（V3.4） | `pipeline/sw_build.py` → `cad_build` | 新建零件：拉伸/切除/旋转/圆角/倒角/抽壳/线性阵列/镜像/自定义属性/配置；逐特征回读体积/包围盒，失败即停不保存；只新建不改已有文档 |
| 19 | 零件导出（V3.4） | `pipeline/sw_export.py` → `sw_export` | 零件 `.SLDPRT` → STEP / IGES / STL，核对源文件 SHA256 未变；**装配体一律拒绝自动导出**（真机实测 SW 2023 会崩溃）并返回 `CAPABILITY_GAP` + 替代路径 |
| 20 | 工程图副本补标（V3.4） | `pipeline/sw_drawing.py` → `drawing_annotate` | 在 `.SLDDRW` 副本追加原生标注：技术要求/形位公差框/粗糙度/焊接符号/BOM/球标/`$PRPSHEET` 标题栏字段/孔表探测；剖视/局部放大/向视/中心线/DimXpert 未接入直接拒绝 |
| 21 | 装配体副本爆炸（V3.4） | `pipeline/sw_assembly.py` → `assembly_op` | `.SLDASM` 副本 `AutoExplode` → 原生「爆炸视图1」，读回视图数增加且 `IsExploded=True` 才成功；高级/机械配合、子装配、运动算例未接入拒绝 |
| 22 | 插件盘点与显式加载（V3.4） | `pipeline/addin_bridge.py` → `sw_addins` | 盘点 20 个已装模块与当前进程已加载模块（按 `.dll` 精确关键字，不误判核心依赖）；`load` 调 `LoadAddIn` 后以进程模块表读回；求解器需各自许可，调用层不接入 |
| 23 | 钣金自动建模（V3.4 补全） | `pipeline/sw_sheetmetal.py` → `sheetmetal_build` | 新建零件：矩形草图基体法兰（厚/折弯半径/长宽）+ 0~4 条边线法兰（边/长度/角度/半径），逐特征回读体积/包围盒，特征树须含 `SMBaseFlange`/`EdgeFlange` 才保存；异形轮廓/褶边/卷边/转折/成形工具/展开 DXF 未接入拒绝 |
| 24 | 焊件自动建模（V3.4 补全） | `pipeline/sw_weldment.py` → `weldment_build` | 新建零件：矩形草图 → 焊件文件夹 → 按 `.sldlfp` 轮廓库文件 + 配置名建结构构件（角接处理 miter/butt1/butt2/none、镜像轮廓、连接方式），校验多实体与 `WeldMemberFeat` 才保存；裁剪/角撑板/焊缝/切割清单未接入 |
| 25 | Motion 运动算例（V3.4 补全） | `pipeline/sw_motion.py` → `motion_sim` | 在装配体**副本**上建/激活运动算例：引力（强度）+ 恒速旋转/直线马达（组件+面+速度+反向）→ 设时长 → `Calculate` → 读仿真时刻与 `GetResults(1).IsOutOfDate` 判结果有效才保存，重开读回要素数；源装配体 SHA256 不变；弹簧/阻尼/接触/表达式/结果曲线导出未接入 |

实跑验收（2026-12-26，Python 3.13.14）：`pytest` **148 passed, 1 deselected**；可靠性场景 **43/43**（12 正常 + 31 故障注入）；能力矩阵 `{'total': 43, 'verified': 13, 'stable': 4, 'pilot': 20, 'blocked': 6}`，`validate ok`；知识库 `pending 83 / reviewed 0 / mismatch 0`；配合 φ50 H7/g6 → 间隙 9~50 µm；尺寸链样例蒙特卡洛 σ 0.03542（理论 0.03559）、灵敏度第一 段2 65.8%；实体数值门 100×80×10 STEP → 6 面 12 边、体积 80000、面积 19600；五角色评审真实历史输出 22/22 通过；真机 SolidWorks 2023 新工具：特征建模 8/8、旋转 2/2、抽壳 3/3，零件导 STEP/IGS/STL 均成功，图纸副本补标 4/6 + BOM/球标 2/2 + `$PRPSHEET` 解析 2/2，装配体副本爆炸 0→1，插件盘点已装 20 / 进程已加载 1；V3.4 补全真机：钣金 100×60×2 + y0 边线法兰 20 mm 90° → 17642.48 mm³（2/2），焊件 iso/square tube `20 x 20 x 2` + 200×100 → 80220.91 mm³ 4 实体（ok），运动算例 引力 9.8 + gusset-1 平面旋转马达 0.5 rad/s × 2.0 s → 4/4、结果有效、重开读回 2 要素。详见第 12 节与 `V3.4.0_融合交付报告.md`。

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

## 7. 自建智能体（L3 `pipeline/agent.py` / `agent_mcp.py`，工具 31 个）

三种用法共用同一套工具：

1. **WorkBuddy 里直接问（推荐）**：`pipeline/agent_mcp.py` 是 stdio MCP 服务（SERVER_VERSION 3.4.0，无第三方依赖），登记到 `~/.workbuddy/mcp.json`（键 `solidworks-copilot-agent`）后在连接器管理页点「信任」即生效。
2. **命令行交互**（离线规则即可用）：

```bat
python pipeline\agent.py -i
python pipeline\agent.py --ask "拉伸凸台怎么手动做"
python pipeline\agent.py --ask "要一个120x80的L型支架，底板10厚，四个φ11孔离边15，立板120x70x10，一片40x50x8筋板，Q345B热镀锌"
```

对话里回复「确认」→ 写审批记录并自动建模出图；回复「手动做」→ 给带数值的手动步骤；回复「取消」→ 什么都不动。

3. **任意 OpenAI 兼容端点当大脑**（可选）：`chat_llm()` 用 function calling 自动选工具；不可用时退回离线规则并在回复里注明。

工具清单（31 个）：

| 类别 | 工具 | 等级 |
|---|---|---|
| 帮助/状态 | `agent_help`、`sw_status` | verified |
| 手动带教 | `manual_guide`（操作步骤库 14 主题含钣金/焊件 + 报错速查 10 条 + GB 孔规格 + GD&T）、`manual_plan`（按设计单出带数值步骤） | verified |
| 需求与执行 | `parse_requirement`（缺项只问不编）、`run_pipeline`（confirmed 硬门禁；SW 不可用降级 `deck_only`；含契约复测门禁） | verified |
| 体检与速查 | `check_drawing`（PDF/DXF 体检 + 追加 4 项）、`dfm_check`、`gdt_lookup`、`preflight_check`（28 项） | verified |
| 知识库 | `kb_search`（83 条，带审核状态）、`kb_provenance`（单条或全库指纹核验） | verified / stable |
| 交付 | `read_report`（含交付状态与风险分）、`list_outputs`、`install_material_lib` | verified / stable |
| V3.1 新增 | `capability_matrix`（四级标签与 blocked 清单）、`tolerance_chain_check`（极值法 + RSS + MMC，V3.2 起含蒙特卡洛 + 灵敏度） | stable / pilot |
| V3.2 新增 | `fits_check`（ISO 286 / GB/T 1800 配合查表）、`step_verify`（隔离 venv STEP 独立复测）、`contract_verify`（独立子进程重开下料 DXF 契约复测）、`drawing_edit`（白名单计划改 DXF 副本 + 受保护图层） | stable / pilot ×3 |
| V3.3 新增 | `solid_metrics`（实体数值硬校验：BREP 有效性/实体数/面数/包围盒/体积/面积，数值门在视觉评判之前）、`role_review`（五角色评审链：规划/几何/实现/修复/独立评判，中间产物与修复历史可审计） | pilot ×2 |
| V3.4 新增 | `cad_build`（原生特征建模总线：拉伸/切除/旋转/圆角/倒角/抽壳/线性阵列/镜像/属性/配置，只新建零件）、`sw_export`（零件导 STEP/IGES/STL，装配体拒绝自动导）、`drawing_annotate`（工程图副本补标：技术要求/形位公差框/粗糙度/焊接符号/BOM/球标/标题栏字段）、`assembly_op`（装配体副本原生爆炸视图）、`sw_addins`（已装插件盘点与显式加载） | pilot ×5 |
| V3.4 补全 | `sheetmetal_build`（钣金自动建模：基体法兰 + 0~4 条边线法兰，只新建零件，要求 spec + out_path）、`weldment_build`（焊件自动建模：矩形草图 + 焊件文件夹 + 结构构件轮廓/配置名，只新建零件，要求 spec + out_path）、`motion_sim`（装配体副本运动算例：引力 + 恒速旋转/直线马达 → 时长 → 计算 → 结果有效性，源装配体不动，要求 file_path + spec） | pilot ×3 |

V3.1 约定：`dispatch()` 对任何工具结果统一附 `status`（`ok/needs_input/deck_only/failed`）与 `capability: {id, level}`；调用不存在的工具返回 `code=CAPABILITY_GAP`；工具异常按是否 SW 不可用分为 `deck_only` 或 `failed`。

真机实测（2026-12-24，离线规则模式，SolidWorks 2023 SP1.0）：120×80×10、4×φ11 边距 15、立板 120×70×10、一片 40×50×8 筋板、Q345B 热镀锌 → 解析一次正确 → 确认后流水线 54.2 s、0 错误：配合 6/6、干涉 0 处、自动尺寸 [1,8,0]/[2,1,0]/[0,1,2]、下料合计 1.4460 kg。

---

## 8. 可信交付层（L4，V3.1.0 建层，V3.2.0 接入第二梯队，V3.3.0 落地只借思路的 3 项）

只借 GitHub 同类项目的**设计思路**，不拷代码（V3.2 的 ISO 286 数据为 MIT 许可子集，见第 14 节）：

| 来源 | 借鉴什么 | 落到哪 |
|---|---|---|
| wzyn20051216/solidworks-automation-skill（3,611★ MIT） | 「Tool success ≠ Task success」、能力四级标签、交付新鲜度门禁、结构化 Trace、43 个可靠性场景 | `capabilities.*`、`freshness.py`、`trust.py`、`pipeline/runner.py`、`tests/test_reliability.py` |
| Haruhi764/OmniSolidWorks-Skill（184★ MIT） | 图纸 BOM—气泡—尺寸链—图框确定性检查 | `drawing_check.drawing_extra()` |
| vanyu0710/Varen-AI-CAD（67★ AGPL，只学思路） | 审批才动几何、门禁不过拒绝交付并出结构化失败报告、知识库原件 SHA256 + 人工审核 | `approval.json`、`delivery_blocked.json`、`knowledge/provenance.py` |
| almightyshui/Mechanical-AI-Skill（45★ MIT） | 统一状态词表、0–100 风险分、降级 `deck_only`、公差链 | `trust.py`、`risk.py`、`pipeline/tolerance_chain.py` |
| RamunasSab/cad-design-review（MIT，V3.2） | 蒙特卡洛 + 灵敏度（方差贡献 / 最坏情况贡献）、ISO 286-1:2010 核查子集配合查表 | `pipeline/tolerance_chain.py`、`pipeline/fits_check.py`、`standards/iso286-1-2010.json` |
| PhySpace/SimpleCADAPI（Apache-2.0，V3.2） | 独立几何内核作第二后端：隔离 venv 子进程只读重开 STEP、量 BREP | `pipeline/step_verify.py`、`pipeline/_step_worker.py`、`venvs/simplecadapi`（仓库外） |
| tjwnsdhfz/datumguard（MIT，V3.2） | 需求锁契约 → 独立进程重开产物实测 → 全过才放行（fail-closed） | `pipeline/contract_verify.py`、`pipeline/_dxf_measure_worker.py`、`pipeline/runner.py`（5.2 步） |
| jeremylongshore/cad-ai-agent（许可证未标，只借架构） | 只出操作计划不碰原图、受保护图层两级强制、副本 + 修订对比 | `pipeline/drawing_edit.py`、`pipeline/agent.py` |

### 8.1 能力矩阵（`capabilities.yaml` 源 + `capabilities.json` 镜像 + `capabilities.py`）

- 源文件为 **`capabilities.yaml`**（人读/评审版，需 PyYAML，已写入 `requirements.txt`）；`capabilities.json` 是同内容机器镜像，由 `python capabilities.py export` 同步，单测断言两份内容一致。`capabilities.load()` 默认读 YAML，YAML 缺失时回落 JSON。
- 当前登记 **43 项**：31 个工具（**verified 13 / stable 4 / pilot 14**）+ 12 项能力（pilot 6 / blocked 6）；矩阵 `version: '1.4'`（V3.4 新增 `cad_build`/`sw_export`/`drawing_annotate`/`assembly_op`/`sw_addins` 五项 pilot 工具；`model.general_topology`、`drawing.gdt_auto_annotate`、`assembly.exploded_view` 三项由 blocked 升 pilot；新增 5 项 blocked：`model.sweep_loft_rib_draft`、`model.hole_wizard`、`drawing.view_derived`、`assembly.advanced_mates`、`addin.licensed_modules`；V3.4 补全再新增 `sheetmetal_build`/`weldment_build`/`motion_sim` 三项 pilot 工具，并把 `model.sheetmetal_auto`、`model.weldment_auto`、`assembly.motion_simulation` 三项由 blocked 升 pilot）。
- V3.2 新增 4 项：`fits_check`（stable）、`step_verify` / `contract_verify` / `drawing_edit`（pilot）；`tolerance_chain_check` 仍 pilot（证据补了蒙特卡洛）。
- 等级定义：`verified` 有离线确定性测试 + 真机/实跑日志证据；`stable` 有离线测试未真机全链路复核；`pilot` 逻辑与单测通过但缺真实项目样本校准；`blocked` 明确不支持，调用返回 `CAPABILITY_GAP` 并给替代路径。
- 每条带 `evidence`（依据）与 `limitation`（限制）；`capabilities.validate(tool_names)` 双向核对「工具 ↔ 登记」；`gate(id)` 判定是否放行。
- `Agent.dispatch()` 对未知工具返回 `{"ok": false, "status": "failed", "code": "CAPABILITY_GAP", …}`；每个结果附 `capability.level`。
- 命令：`python capabilities.py`（全量矩阵）、`python capabilities.py 尺寸链`（过滤）、`python capabilities.py export`（重写 YAML + JSON 镜像）、`python capabilities.py check`（自校验 JSON 输出）。

6 项 blocked（明确不做；V3.4 按真机实测把能做到的升 pilot，做不到的照实留 blocked 并写清替代）：

| ID | 能力 | 现状 |
|---|---|---|
| `model.sweep_loft_rib_draft` | 扫描/放样/筋/拔模特征 | V3.4 未接入（多轮廓/参考几何选择未验证）；用 `cad_build` 的拉伸/切除/旋转组合或手动做 |
| `model.hole_wizard` | 异型孔向导孔特征（含孔标注/孔表） | 真机 `HoleWizard5` 返回 None 未成功；孔仍是草图圆，孔表 `hole_table` 对草图圆如实 `needs_input` |
| `drawing.view_derived` | 剖面/局部放大/向视图/中心线/中心符号/DimXpert | 未接入；`drawing_annotate` 对这些 op 返回 `OPS_INVALID` |
| `assembly.advanced_mates` | 高级/机械配合、子装配、柔性装配 | 主流程仍只有基准面重合/距离配合；`assembly_op` 对 mate 返回 `OPS_INVALID` |
| `addin.licensed_modules` | 专业插件求解器调用（Simulation/Motion/Flow/Plastics/Inspection/TolAnalyst/DFMXpress/Visualize/Composer/Electrical/PCB/CAM/PDM 等） | 只盘点安装与进程加载、可按 DLL 显式 `LoadAddIn`；求解器需各自许可，未激活也未调用其 API |
| `review.visual_llm` | 多智能体视觉复核 | 无视觉模型接入；图纸复核走 `drawing_check` 确定性规则 + 人工目检 |

V3.4 由 blocked 升 pilot（真机 2026-12-26 实跑有证据，见 8.13、8.14）：

| ID | 能力 | 现在能做什么 | 仍然的边界 |
|---|---|---|---|
| `model.general_topology` | 零件特征建模 | `cad_build`：拉伸/切除/旋转/圆角/倒角/抽壳/线性阵列/镜像/属性/配置（真机 8/8、2/2、3/3） | 受控特征清单，不是任意拓扑；只新建零件 |
| `drawing.gdt_auto_annotate` | 工程图标注补全 | `drawing_annotate`：技术要求/形位公差框/粗糙度/焊接符号/BOM/球标/`$PRPSHEET` 标题栏字段（真机成功） | 调用方给参数才标，不自动判断该标什么；位置不避让；只写副本 |
| `assembly.exploded_view` | 原生爆炸视图 | `assembly_op`：副本 `AutoExplode`（真机爆炸视图 0→1、`IsExploded=True`） | 只自动爆炸，只写副本；步距/方向/分步未开放 |
| `model.sheetmetal_auto` | 钣金件自动建模（V3.4 补全） | `sheetmetal_build`：矩形草图基体法兰（`InsertSheetMetalBaseFlange2`）+ 0~4 条边线法兰（`InsertSheetMetalEdgeFlange2`），真机 100×60×2 + y0 20 mm 90° → 17642.48 mm³、80×50×1.5 + y0/x1 两法兰 → 10126.06 mm³，特征树 SheetMetal/SMBaseFlange/EdgeFlange/FlatPattern | 只支持矩形底板 + x0/x1/y0/y1 直边法兰；异形轮廓草图、褶边/卷边/转折/闭合角/成形工具/展开 DXF 未接入；只新建零件 |
| `model.weldment_auto` | 焊件自动建模（V3.4 补全） | `weldment_build`：矩形草图 → 焊件文件夹 → 按轮廓库 `.sldlfp` + 配置名建结构构件（`InsertStructuralWeldment5`，miter/butt1/butt2/none、镜像轮廓、simple_cut），真机 iso/square tube `20 x 20 x 2` + 200×100 → 4 实体 80220.91 mm³、bbox `[-10,-10,-10,210,110,10]` | 单组矩形闭合路径；多组不同型材、非矩形路径、裁剪/延伸、角撑板/顶端盖、焊缝、切割清单未接入；只新建零件 |
| `assembly.motion_simulation` | 运动算例仿真（V3.4 补全） | `motion_sim`：装配体副本建/激活算例，引力（`AEMGravity`）+ 恒速旋转（`AEMRotationalMotor`）/直线马达（`AEMLinearMotor`）→ `SetDuration` → `Calculate` → 读仿真时刻 + `GetResults(1).IsOutOfDate` 判有效 → 保存重开读回要素；真机 4/4（旋转 0.5 rad/s × 2.0 s，Calculate 2.31 s，结果有效，重开 2 要素）与直线 1/1 | 弹簧/阻尼/力/扭矩/接触/表达式驱动/多马达/结果曲线与数据导出未接入；只写副本，源装配体不动 |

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
| `contract_fail` | 25 | 是 | `contract_incomplete` | 8 | 否（V3.2） |

- 等级：`low` 0–19 / `medium` 20–49 / `high` 50–79 / `critical` 80–100。
- 任一阻断因子命中 → `status=failed`；无阻断但总分 > 0 → `needs_input`；0 分 → `ok`。
- V3.2：`score(..., contract=...)` 接交付契约复测结果——`failed` → `contract_fail`（阻断）；`needs_input` → `contract_incomplete`；契约失败已作为 `errors` 记入时不重复扣分（`error` 本身已阻断）。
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
- **V3.2 蒙特卡洛 + 灵敏度**（借鉴 cad-design-review `stackup.py`）：`mc{samples=20000, seed=20261226, dist, mean, sigma, min, max, p0_135, p99_865, p0_5, p99_5}`；固定种子可复现。
  - 默认每环均匀分布 `U(-tol_minus, +tol_plus)`（无过程数据时的保守假设）；某环要正态须显式 `"dist":"normal","cpk":1.33`（`sigma = 半公差/(3·Cpk)`），**缺 Cpk 一律 `needs_input`，不设默认能力值**。
  - 可选 `"spec": {nominal, tol_plus, tol_minus}` 或 `"requirement": {min, max}` → `mc.spec{lower, upper, out_of_spec_pct, out_of_spec_samples, cpk, worst_case_pass}`；极值法超出合格区间写 `warnings`（计算本身仍 `status=ok`）。
  - `sensitivity[]`：每环 `sigma`、`variance_pct`（方差贡献）、`worst_case_pct`、`corr`（贡献量与总偏差的相关系数），按方差贡献降序；`sensitivity[0]` 是最该收紧的一环。
- 内置样例实测（66±0.10）：极值 ±0.10 → T 0.20；RSS T 0.123288；蒙特卡洛 σ 0.035419（理论 √((0.1²+0.06²+0.04²)/12)=0.03559，20k 抽样）；灵敏度 段1 65.8% / 段2 23.7% / 槽 10.5%；spec 66±0.12 → 极值在区间内、超差 0%、Cpk 1.126。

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
| `delivery_status.json` | 每次运行 | status / code（`STALE_ARTIFACT` / `CONTRACT_FAILED` / `HAS_ERRORS`）/ errors / warnings / risk{score,level,blocking,factors} / freshness / **contract{status,code,passed,failed,detail}（V3.2）** / artifacts{file,count} / trace / approval / elapsed_s / finished_at |
| `delivery_blocked.json` | 仅 `failed` 时 | 结构化失败报告：status / code / failed_stage（trace 最后一个 failed 步骤）/ errors / blocked_at / next_actions（`CONTRACT_FAILED` 时追加对应修复动作）；非 failed 的运行会清掉目录里遗留的旧 `delivery_blocked.json` |
| `drawing_checks/<label>.json` | 每张工程图 PDF | 该图的 `drawing_check` 报告（含追加 4 项） |
| `report.json` / `report.md` | 每次运行 | 流水线报告（头部含交付状态、风险分与因子、新鲜度） |

`failed_stage` 取 trace 里最后一个 `failed` 步骤；`read_report` 工具与报告头都会显示交付状态与风险分。

### 8.9 V3.1 命令速查

```bat
python capabilities.py                              REM 能力矩阵全量（V3.4 起 43 项，读 capabilities.yaml）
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

### 8.10 V3.2.0 第二梯队开源项目接入（4 项，均接在 L4 可信交付层）

| 来源项目（许可） | 借鉴/接入内容 | 落到本系统的文件 | 入口（工具名 / 命令） |
|---|---|---|---|
| RamunasSab/cad-design-review（MIT） | 蒙特卡洛 + 灵敏度排序；ISO 286-1:2010 孔轴极限偏差/配合查表与选配推荐 | `pipeline/tolerance_chain.py`（改）、`pipeline/fits_check.py`（新）、`standards/iso286-1-2010.json` + `standards/LICENSE.cad-design-review.txt`（上游原样） | 工具 `tolerance_chain_check`（新字段 `mc`/`sensitivity`）、`fits_check`；`python pipeline\fits_check.py "H7/g6" --size 50` |
| SimpleCADAPI（Apache-2.0） | 隔离 venv 独立进程只读重开 STEP，量测外形/体积/面积/拓扑并判 BREP 是否有效 | `pipeline/step_verify.py`（新）、`pipeline/_step_worker.py`（新）；venv：`D:\deliverables\接收项目\2026-12-23\venvs\simplecadapi`（SimpleCADAPI 2.3.0.post1，约 493 MB，不入主环境） | 工具 `step_verify`；`python pipeline\step_verify.py 文件.step --expect-bbox 100,80,10 --volume-mm3 80000` |
| datumguard（MIT，只借 fail-closed 做法） | 交付前由独立子进程重开产物，按设计单契约逐项实测，缺件/不符一律不放行；契约结果写入风险分与交付判定 | `pipeline/contract_verify.py`（新）、`pipeline/_dxf_measure_worker.py`（新）、`pipeline/runner.py`（第 5.2 步 + 落盘 `contract`）、`risk.py`（`contract_fail` 25 / `contract_incomplete` 8） | 工具 `contract_verify`；`python pipeline\contract_verify.py <输出目录>`；`run_pipeline` / `compute_delivery` 自动带 |
| cad-ai-agent（仓库未标许可，只借架构，代码自写） | 改图走白名单操作计划、只写副本、受保护图层（标题/签章/修订/图框）两级强制、输出修订对比 | `pipeline/drawing_edit.py`（新） | 工具 `drawing_edit`；`python pipeline\drawing_edit.py 计划.json 原图.dxf --dry-run` |

**用法要点（5 条）**

1. `tolerance_chain_check`：原有链参数不变，可选加 `mc:{samples,seed,dist,cpk}`；`spec:{value,tol}` 或 `requirement:{min,max}` 给合格区间。默认各环均匀分布、固定种子 `20261226`、20000 样本；`dist:"normal"` 必须同时给 `cpk`，缺了判 `needs_input` 不设默认。返回新增 `mc`（均值/σ/分位/抽范围/合格率/Cpk/`worst_case_pass`）与 `sensitivity`（按方差贡献降序：方差贡献%、最坏情况贡献%、相关系数）。
2. `fits_check`：给 `designation`（如 `H7/g6`）+ `size`，或分开给 `hole`+`shaft`；返回孔/轴上下偏差（µm）、极限尺寸（mm）、有符号间隙/过盈（µm 与 mm）、配合类型 `clearance/transition/interference`。选配用 `--recommend BASIS TYPE --size 25 --min 0.01 --max 0.06`（`BASIS` 为 `hole` 或 `shaft`）。超出已验证子集判 `needs_input/OUT_OF_SCOPE_OR_INVALID`，查不到候选判 `needs_input`（`NO_MATCH_IN_VERIFIED_SUBSET`）。
3. `step_verify`：返回 `valid/counts/bbox_size_mm/volume_mm3/surface_area_mm2/surface_type_counts/edge_type_counts`；给 `expect`（`bbox_mm`/`solids`/`volume_mm3`/`surface_area_mm2`）时逐项比对，包围盒允差 `tol_mm`（默认 0.05 mm），体积/面积相对允差 `tol_rel`（默认 0.5%）。BREP 无效/无实体/实测不符判 `failed/STEP_CHECK_FAILED`；文件不存在判 `needs_input`。
4. `contract_verify`：按设计单生成契约（底板/立板/三角筋板三件的 `bbox_mm`、`t_mm`、`qty`、孔数、孔径、轮廓面积、标注文本、单重；`total_kg` 与 `cutlist.json` 总重对账）。`run_pipeline` 交付前自动跑；缺 DXF 判 `CONTRACT_UNVERIFIED`，实测不符判 `CONTRACT_FAILED`，写进 `delivery_status.json` 的 `contract`，并让 `delivery_blocked.json` 的 `code=CONTRACT_FAILED`。
5. `drawing_edit`：计划是 JSON 数组，操作只认 `add_text/add_line/move_entity/delete_entity`，每条带 `layer`（`move_entity`/`delete_entity` 用 `handle`）。受保护图层命中 `TITLE/SEAL/REVISION/TITLEBLOCK/STAMP/BORDER/FRAME/SIGNATURE` 或中文「标题栏/图框/会签/盖章/签章/签署/审核/批准/修订/签名/签字」直接拒绝（计划校验 + 保存后重开比对指纹两道）；只写 `<原名>_rev<N>.dxf` 副本，拒绝覆盖原图（`OVERWRITE_REFUSED`）和已存在文件（`OUTPUT_EXISTS`）；`--dry-run` 只校验不落盘。返回 `diff{added,removed,by_layer,samples}` 与 `protected{layers,unchanged,sha256}`。

**验收实测（2026-12-26，Python 3.13.14）**

- 新增 `tests/test_v32_open_adapters.py`：**14 passed in 15.00s**；全量 **117 passed, 1 deselected in 39.72s**；可靠性场景 **43/43 pass**。
- 能力矩阵：**28 项**（`verified 13 / stable 4 / pilot 4 / blocked 7`），工具 **21 个**，`capabilities.py check` 无问题。
- 尺寸链蒙特卡洛（内置样例，20000 样本）：σ 0.035419（理论 0.035590）；灵敏度前三：段2 65.8% / 槽 23.7% / 段1 10.5%；`spec 66±0.12` → 合格率 100%、Cpk 1.126。
- `fits_check` 已知值核对：φ50 H7/g6 → 孔 [0,+25] µm、轴 [−25,−9] µm、间隙 [9,50] µm；H7/k6@50 → [−18,+23]（过渡）；H7/p6@25 → [−35,−1]；H7/s6@50 → [−59,−18]（过盈）；H13/g6、H7/z9、D=600 均被拒。
- `step_verify`：隔离 venv 真生成 100×80×10 长方体 STEP（15488 字节）→ `valid True`、1 个实体、6 面 12 边 8 顶点、bbox [100,80,10]、体积 80000、面积 19600；改期望即报失配；垃圾文件 `failed/STEP_READ_FAILED`。
- `contract_verify`：真实历史输出 `D:\deliverables\接收项目\2026-12-23\pipeline_out\bracket_100x80_20261224_082136` **22/22 项通过**（总重 0.9197 kg 对 `cutlist.json` 0.9198 kg）；改孔径/轮廓/删标注→`CONTRACT_FAILED`；缺 DXF→`CONTRACT_UNVERIFIED`。
- `drawing_edit`：受保护图层 3 种企图（加/移/删）全部 `PROTECTED_LAYER` 且不留副本；合法 4 条操作只改副本，`protected.unchanged=True`，原图 SHA256 不变；第二次自动出 `_rev2.dxf`。

**验证命令**

```bat
cd D:\deliverables\接收项目\2026-12-23\project\solidworks-copilot
python pipeline\fits_check.py "H7/g6" --size 50
python pipeline\fits_check.py --recommend hole clearance --size 25 --min 0.01 --max 0.06
python pipeline\step_verify.py <某个.step> --expect-bbox 100,80,10 --volume-mm3 80000
python pipeline\contract_verify.py "D:\deliverables\接收项目\2026-12-23\pipeline_out\bracket_100x80_20261224_082136"
python pipeline\drawing_edit.py 计划.json 原图.dxf --dry-run
python capabilities.py && python capabilities.py check
python -m pytest tests\test_v32_open_adapters.py -q
```

边界见第 13 节「V3.2.0 接入边界」。

### 8.11 V3.3.0 只借思路、不接代码的 3 个项目（按评估建议落地）

| 来源项目（许可） | 评估建议 | 落到本系统的东西 | 入口（工具名 / 命令） |
|---|---|---|---|
| CADSmith（许可证未核实，只借思路） | 「实体生成后先量数值」做硬校验；视觉评判需 Anthropic API，暂缓 | `pipeline/solid_metrics.py`（新）：实体数值硬校验，数值门在视觉评判之前；`visual_layer` 固定返回 blocked（`review.visual_llm`） | 工具 `solid_metrics`；`python pipeline\solid_metrics.py 文件.step --expect-bbox 100,80,10 --faces 6` |
| Multi-Agent-CAD（MIT，环境冲突只借思路） | 五角色分工、独立评判者、可审计中间产物与修复历史；视觉复核流程参考 `review.visual_llm` | `pipeline/role_review.py`（新）：规划/几何/实现/修复/独立评判五角色评审链，落 `role_review/` 中间产物 + 修复历史 + SHA256 清单 | 工具 `role_review`；`python pipeline\role_review.py <输出目录>` |
| SOMA（GPL-3.0，只看不用代码） | 只当功能路线图参考，不拷代码、不进代码库 | `docs/SOMA_roadmap_功能路线图.md`（新）：功能方向 + 优先级 + 现状 + 差距；仓库无任何 SOMA 代码 | 文档（非工具）；README 第 14 节注明许可边界 |

**用法要点（2 个工具）**

1. `solid_metrics(file_path, expect=None, tol_mm=0.05, tol_rel=0.005)`：继承隔离 venv 的 SimpleCADAPI/OCP 子进程只读重开 STEP（与 `step_verify` 共用量测层）。先查硬规则 6 项：`brep_valid`、`has_solid`（≥1）、`volume_positive`、`area_positive`、`bbox_positive`（三向 >0）、`faces_ge_4`；不给期望也能判。可选 `expect`：`bbox_mm`（降序比 ±tol_mm）、`solids`、`faces`（精确）、`volume_mm3`、`surface_area_mm2`（相对 ±tol_rel）；未知键 `UNKNOWN_METRIC`、格式错 `BAD_EXPECT`（都 `needs_input`）。返回 `metrics{brep_valid, solids, faces, edges, vertices, bbox_size_mm, volume_mm3, surface_area_mm2, surface_type_counts, edge_type_counts, center_of_mass}`、`checks[]`、`visual_layer{status:"blocked", capability:"review.visual_llm"}`、`next_step`。硬规则不过 → `failed/SOLID_METRICS_FAILED`，禁止进入视觉评审或交付；文件问题透传 `FILE_NOT_FOUND`/`NOT_STEP`/`STEP_READ_FAILED`/`BACKEND_UNAVAILABLE`。
2. `role_review(out_dir, spec=None, step_path="", max_rounds=2, repair_hook=None)`：对已生成输出目录做**交付后审计**（不改模型）。五个角色各写一份 JSON 到 `<out_dir>/role_review/`：
   - `01_planner.json`：按设计单契约列验收点与期望值（板件几何项 + 交付物项 + 总重对账），附契约指纹；
   - `02_geometry.json`：独立子进程重开下料 DXF 实测（复用 `contract_verify`）；给 `step_path` 则加 `solid_metrics` 实体数值门；
   - `03_executor.json`：清点应交付产物（`report.json` + 3 件 DXF）的存在/字节/SHA256，另记可选产物（`cutlist.json`、`report.md`）；
   - `04_repair_history.json`：问题单 + 逐轮修复历史。默认**只诊断不改产物**（每项给建议、动作记 `none`）；只有在 API 里传 `repair_hook(round, issues, out_dir)` 才调用并复测，钩子异常留 `hook_error`；`max_rounds` 0~3；
   - `05_judge.json`：独立评判者只吃 `(out_dir, spec, step_path)`，不复用其它角色结果，自己重新起子进程重测并重算指纹，给 `pass/reject`。
   - 汇总：`audit_report.md`（人读）+ `summary.json`，`audit_manifest` 列 6 个文件的 SHA256；结论以评判者为准，与前面角色不一致记 `disagreements`（`producers_pass_judge_reject` / `producers_issue_judge_pass` / `open_issues_but_judge_pass`）。不通过 `JUDGE_REJECTED`；评判者过但有未解决项 `AUDIT_UNRESOLVED`；输入缺 `NO_OUTPUT_DIR`/`NO_SPEC`/`CONTRACT_INCOMPLETE`/`BAD_ROUNDS`（`needs_input`）。

**验收实测（2026-12-26，Python 3.13.14）**

- 新增 `tests/test_v33_advisory_adapters.py`：**12 passed in 49.34s**；全量 **129 passed, 1 deselected in 89.77s**；可靠性场景 **43/43 pass**。
- 能力矩阵：**30 项**（`verified 13 / stable 4 / pilot 6 / blocked 7`），工具 **23 个**，`capabilities.py check` 无问题；`review.visual_llm` 仍 blocked。
- `solid_metrics`：100×80×10 盒子 STEP → 实体 1、面 6、边 12、顶点 8、bbox [100,80,10]、体积 80000、面积 19600、12/12 项通过；`faces 8`/`bbox 100×90×10` → 列失败项；未知期望键 `UNKNOWN_METRIC`；垃圾文件 `STEP_READ_FAILED`；缺 venv `BACKEND_UNAVAILABLE`。
- `role_review`：真实历史输出 `D:\deliverables\接收项目\2026-12-23\pipeline_out\bracket_100x80_20261224_082136` 实跑 **通过**（22/22，5 角色 ok，0 分歧），审计产物落在该目录 `role_review\`（01~05 JSON + audit_report.md + summary.json）；篡改孔径 → 几何角色报 `C-01.hole_d_mm`、评判者 `JUDGE_REJECTED`；带 `repair_hook` 修回 → 1 轮修复历史、通过、记 1 条 `producers_issue_judge_pass` 分歧；钩子不修 → 2 轮仍未解决驳回；钩子抛异常 → 记 `hook_error`。
- SOMA：`docs/SOMA_roadmap_功能路线图.md` 落盘；单测核对仓库源码无 `import soma`/`from soma`。

**验证命令**

```bat
cd D:\deliverables\接收项目\2026-12-23\project\solidworks-copilot
python pipeline\solid_metrics.py <某个.step> --expect-bbox 100,80,10 --faces 6
python pipeline\role_review.py "D:\deliverables\接收项目\2026-12-23\pipeline_out\bracket_100x80_20261224_082136"
python capabilities.py check
python -m pytest tests\test_v33_advisory_adapters.py -q
```

边界见第 13 节「V3.3.0 接入边界（只借思路的 3 项）」。

### 8.12 V3.3.0 真机 SolidWorks 验证（2026-12-26，SolidWorks 2023 / 31.1.0）

对 V3.2 + V3.3 接入的 7 个开源项目模块做首轮真机验证：SolidWorks 2023 真机跑 `runner.py`（`bracket_100x80.json` → `pipeline_out\bracket_100x80_realmachine_20261226`），产出真机 SLDPRT/SLDASM/SLDDRW/PDF/DXF 与下料清单，再用这些真机产物逐模块复测。

| 模块（来源） | 真机验证做法 | 实测结果 |
|---|---|---|
| `step_verify`（SimpleCADAPI） | 真机 3 件 SLDPRT 经 SolidWorks `SaveAs3` 导出 STEP → 隔离 venv OCP 只读重开，与 SW 报告的包围盒/体积比对 | base/upright/gusset 3×5 项全过；OCP 体积 61964.248 / 48000 / 3600 mm³ 与 SW 一致；错期望 bbox → `failed/STEP_CHECK_FAILED` |
| `solid_metrics`（CADSmith 思路） | 同上 3 个真机 STEP：硬规则 6 项 + 期望（bbox/实体/面数/体积） | 3×10 项全过（面数 14 / 6 / 5）；期望面数写 8 → `failed` 列 `faces` |
| `contract_verify`（datumguard 思路） | 真机输出目录独立复测；篡改副本 `C-01` 孔圆半径 4.5→5.5；删 `C-02_upright.dxf` | 22/22 通过（0.74 s）；篡改 → `CONTRACT_FAILED` 仅 `C-01.hole_d_mm` 失败；缺件 → `CONTRACT_UNVERIFIED` |
| `role_review`（Multi-Agent-CAD 思路） | 真机输出目录 + 真机 `base.step` 走五角色 | `verdict=pass`，几何 22/22、实体数值门 6/6、0 轮修复、0 分歧；7 份审计产物落 `role_review\`；篡改孔径副本 → `reject` |
| `drawing_edit`（cad-ai-agent 思路） | 真机 SolidWorks 导出工程图 `drawings\base.dxf` 副本改图 | 正常 `add_text`+`add_line`（`0` 层）→ `base_rev1.dxf`（+2/-0，原图 SHA 不变）；再跑自动 `base_rev2.dxf`；**发现缺口并修复**：真机 DXF 全在 `0` 层，原图层名保护放行「签名」移动 → 新增内容级受保护实体（识别 18 个），移动 `B9` → `PROTECTED_ENTITY`、新增「批准」→ `PROTECTED_TEXT` |
| `fits_check` / `tolerance_chain`（cad-design-review） | 纯计算，不调 SW；以真机量测尺寸（孔 φ9、总长 100/边距 12）锚定 | φ9 H7/g6 → 孔 [0,+15]、轴 [−14,−5] µm，间隙 [5,29] µm；两孔中心距链 76，MC 均值 75.9994、σ 0.0998；`dispatch` 7 个新工具全 `ok` |

**真机流水线实测**：耗时 143.66 s、0 错误、3 条 warning（3 张零件图未带出自动尺寸）→ 风险分 6/100、状态 `needs_input`；配合 9 条全生效、干涉 0 处、总重 0.9198 kg、新鲜度 46 个产物全本轮新写、`delivery_status.contract` 22/22；`drawing_checks` 4 张 `warn`（PDF 文本层回读基线判定）。

**已知边界（本轮真机暴露）**：① SLDASM→STEP 经 `SaveAs3` 导出时 SolidWorks 2023 崩溃（RPC 不可用，已重启恢复，未重试；装配体 STEP 未验证）；② 真机工程图自动尺寸为 0 个（设计单 100×80 的既有行为，未改动）；③ 改图守卫的受保护内容按图层名 + 文字/块名识别，标题栏边框 LINE 仍在 `0` 层不做几何区保护；内容词表可能误拦含「设计/材料/比例」等词的普通注释（fail-closed）。完整报告：`D:\deliverables\solidworks-copilot优化参考\2026-12-26\V3.3.0_真机SolidWorks验证报告.md`。

### 8.13 V3.4.0 真机 SolidWorks 全功能接入（2026-12-26，SolidWorks 2023 / 31.1.0）

针对「真机盘点：已安装但调用为 0 的插件、设计里没用上的原生功能」，先判「哪些能真机跑通」，跑通的接成 5 个智能体工具并升 3 项能力，跑不通的照实登记 blocked（fail-closed，不谎报）：

| 新工具 / 能力 | 真机验证做法 | 实测结果 |
|---|---|---|
| `cad_build`（`sw_build.py`） | 新建零件逐特征建：① 拉伸 −40..40×40×10 → 切除 φ8 贯穿 → 线性阵列 n=2 → 镜向(右视) → 圆角 R5 → 倒角 C2 → 自定义属性 → 配置 L80；② 旋转 → 切除；③ 拉伸 → 切除 → 抽壳 | ① **8/8 特征成功**，体积 32000 → 31497.35 → 30994.69 → 29989.38 → 29935.73 → 29915.73 mm³，特征树 `凸台-拉伸1/切除-拉伸1/阵列(线性)1/镜向1/圆角1/倒角1`，属性图号/名称/材料读回一致，配置表 `L80`+`默认`，保存 128 KB；② 旋转 25132.74 → 切除 24877.37（2/2）；③ 抽壳 60000 → 59214.6 → 17438.11（3/3） |
| `sw_export`（`sw_export.py`） | 真机零件 `SaveAs3` 导 STEP / IGES / STL 并核对源文件 SHA256 未变；对 `.SLDASM` 导 STEP 走拒绝路径 | `v34_shell_demo.SLDPRT` → `.step` 36644 B、`.igs` 87412 B；`v34_revolve_demo.SLDPRT` → `.stl` 21084 B；三次源文件 SHA256 不变；`.SLDASM + step` → `ASSEMBLY_EXPORT_REFUSED` + `CAPABILITY_GAP` + 替代路径（依据：本轮真机复现装配体 `SaveAs3` 导 STEP 让 SW 2023 崩溃） |
| `drawing_annotate`（`sw_drawing.py`） | 在输出工程图**副本**上用原生 API 追加标注并回读 | `base.SLDDRW` 副本：note / gtol(`0.05` \| A) / surface_finish(`3.2`) / weld_symbol 成功，`prpsheet_note` 该零件无「图号」属性 → 如实 `needs_input`，`hole_table` 对草图圆孔返回 None → 如实 `needs_input`（4/6）；`bracket.SLDDRW` 副本：`InsertBomTable3` 成功 + `AutoBalloon5` 成功，视图注解数 0→3（2/2）；带属性零件 `v34_link.SLDPRT` 的工程图：`$PRPSHEET:"图号"` 读回解析值 `SWC-V34-LINK`、`材料` → `Q345B`（2/2）；全部源图 SHA256 不变 |
| `assembly_op`（`sw_assembly.py`） | `bracket.SLDASM` 副本（4 零件）`IAssemblyDoc.AutoExplode()` 后读回爆炸视图数与 `IsExploded`，保存副本 | 爆炸视图数 **0→1**、`IsExploded=True`、副本 86003 B 保存成功、源装配体 SHA 不变；对 `mate/gear_mate/subassembly/motion_study` 返回 `OPS_INVALID` |
| `sw_addins`（`addin_bridge.py`） | 盘点注册表/安装目录/运行进程模块表（psutil `memory_maps` 仅取 `.dll`，关键字细到 addin 级）；`LoadAddIn` 显式加载 `SwCopilotAddin.dll` 并读回 | 安装 **20** 个模块（Simulation/Motion/Flow Simulation/Plastics/Inspection/TolAnalyst/DFMXpress/Visualize/Composer/eDrawings/Electrical/PCB/CAM/PDM/Design Check/CircuitWorks/ScanTo3D/DriveWorksXpress/FloXpress/Print3D）；当前进程已加载 **1** 个（`design_check` → `dsgnchku.dll`），其余 `installed_not_loaded`；不把 `fworks.dll` / `cmotionsw_wrapper.dll` 误判为插件；`load` 用模块 id 或 `.dll` 路径，`probe` 如实声明许可边界 |

**真机暴露并当场修的坑**：① `CreateMassProperty2` 偶发返回 None → 回退 `CreateMassProperty`；② 草图无驱动尺寸时 `FeatureRevolve2` 返回 None → 圆/矩形/轮廓统一补驱动尺寸；③ 旋转轴中心线过短（1 mm）时 `CreateCenterLine` 返回 None 且不建线 → 轴中心线两端至少延长 12 mm 并校验建成，尺寸线只标轮廓实线（跳过构造线）；④ `FeatureCut4` 是 28 个参数、`SetFrameValues2` 是 6 个参数；⑤ 多配置激活态下 `Create3rdAngleViews2` 返回 False → 出图前切回默认配置（记为限制）。

**未接入（如实 blocked，不假装）**：扫描/放样/筋/拔模（`model.sweep_loft_rib_draft`）、异型孔向导（`HoleWizard5` 真机返回 None，`model.hole_wizard`，连带孔表只对异型孔向导孔有效）、剖视/局部放大/向视/中心线/中心符号/DimXpert（`drawing.view_derived`）、高级/机械配合、子装配（`assembly.advanced_mates`）、方程式（`GetEquationMgr()` 报「找不到成员」）、传感器/设计表、宏/事件回调/Toolbox 标准件/PDM 集成、专业插件求解器（`addin.licensed_modules`，需各自许可）、装配体自动导 STEP（会崩溃 → 拒绝）、视觉复核（`review.visual_llm` 保留）。**原列于此的钣金/焊件自动建模与 Motion 运动算例已在同版补全接入并真机实测，见 8.14。** 完整说明与复现命令：`D:\deliverables\solidworks-copilot优化参考\2026-12-26\V3.4.0_融合交付报告.md`。

### 8.14 V3.4.0 补全：钣金 / 焊件自动建模 + Motion 运动算例（2026-12-26，SolidWorks 2023 / 31.1.0）

针对 8.13 保留 blocked 的三项（`model.sheetmetal_auto`、`model.weldment_auto`、`assembly.motion_simulation`），在真机 SolidWorks 2023 上逐项试探 COM 接口 → 写成三个模块 + 三个智能体工具 → 通过 `agent.dispatch` 真机全流程复验，三项均由 blocked 升 pilot：

| 新工具（模块） | 真机验证做法 | 实测结果 |
|---|---|---|
| `sheetmetal_build`（`pipeline/sw_sheetmetal.py`） | 新建零件：顶/前/右基准面 `CreateCornerRectangle` **保持草图编辑态** → `InsertSheetMetalBaseFlange2`（官方 19 参实参：厚 2 / 半径 4 / 深 20 / 自动平板型式等）→ 按基体包围盒找 x0/x1/y0/y1 边 → 逐边 `InsertSketchForEdgeFlange` → `EditSketch` → 重选边 → `SketchUseEdge` → 画梯形轮廓 → `InsertSheetMetalEdgeFlange2`（13 参，`FlangeAngle`/`FlangeRadius`/`BendPosition=3` 外缘/`ReliefNone=4`/`InnerVirtualSharp=2`） | ① 100×60×2 + y0 边 20 mm 90°：2/2 ok，体积 **17642.48 mm³**（基体 12000），bbox `[-10,-4,-27,110,60,0]`，特征树 `SheetMetal/SMBaseFlange/EdgeFlange/FlatPattern`（4 项），`v34c_sheet.SLDPRT` 保存成功；② 80×50×1.5 + y0/x1 两法兰各 15 mm：3/3 ok，6000 → 8539.12 → 10126.06 mm³，`v34b_sheet3.SLDPRT`；经 `dispatch("sheetmetal_build")` 真机再验 2/2 ok |
| `weldment_build`（`pipeline/sw_weldment.py`） | 新建零件：矩形草图 4 条 `CreateLine` → `InsertSketch(True)` → `InsertWeldmentFeature()` 建焊件文件夹 → 逐段 `Select4` 取 `ISketchSegment` → `CreateStructuralMemberGroup()`，`Segments = VARIANT(VT_ARRAY|VT_DISPATCH, …)` → 角接 `miter`/镜像轮廓/`GapWithinGroup` → 校验 `GetSegmentsCount()==4` → `InsertStructuralWeldment5(轮廓路径, 1, False, VARIANT[组], 配置名)` | 200×100 矩形 + `iso/square tube.sldlfp` 配置 `20 x 20 x 2`：ok，**80220.91 mm³**，bbox `[-10,-10,-10,210,110,10]`，实体 **4** 个，特征 `WeldmentFeature + WeldMemberFeat`（`square tube 20 x 20 x 2(1)`），`v34c_weld.SLDPRT` 138620 B；经 `dispatch("weldment_build")` 真机再验 ok |
| `motion_sim`（`pipeline/sw_motion.py`） | 复制 `.SLDASM` 副本 → `OpenDoc` → `GetMotionStudyManager()`：无算例 `CreateMotionStudy` → `GetMotionStudy(名)` → `Activate` → `CreateDefinition(74/77/78)` 建引力/旋转马达/直线马达 → `CreateFeature` → `SetDuration` → `Calculate` 轮询至停 → `GetTime` + `GetResults(1).IsOutOfDate` 判有效 → 保存 → `CloseDoc` 重开 `Activate` 读回要素数 | `bracket.SLDASM` 副本：引力 9.8 + `gusset-1` 平面旋转马达 0.5 rad/s × 2.0 s → **4/4 ok**，`Calculate` 2.31 s、`GetTime=2.0`、`IsOutOfDate=False`、运动要素 `旋转马达1/引力`，保存 `v34c_motion.SLDASM`，重开读回 2 要素，源装配体 SHA256 不变；直线马达 `upright-1` 平面 0.05 m/s × 1.0 s → `AEMLinearMotor` 1/1 ok；经 `dispatch("motion_sim")` 真机再验 ok |

**真机暴露并当场修的坑**：① `InsertSheetMetalBaseFlange2` 草图退出/传入草图/`DirToUse=0`/`UseDefaultRelief=True` 均返回 None → 必须保持草图编辑态 + 官方示例固定参数；② 边线法兰须按官方流程先 `InsertSketchForEdgeFlange` → `Select2` → `EditSketch` → 重选边 → `SketchUseEdge`；③ `_find_bottom_edge` 不能读当前包围盒（加过一条法兰后外包盒被撑大），须用基体法兰完成时的包围盒；④ 焊件组 `Segments` 传 tuple/list/裸 IDispatch 会静默变 0 段 → 必须 `VARIANT(VT_ARRAY|VT_DISPATCH, [...])`，`InsertStructuralWeldment5` 的 Groups 同样；⑤ 运动算例管理器的方法多为「零参方法属性访问即执行」，`CreateMotionStudy("名")` 带参报「找不到成员」→ 零参 try/except 后查名单；`GetDuration` 是属性不可调用、`SetDuration` 是方法；⑥ `GetResults(2)` 恒 True、`GetResults(1)`/`GetResults(0)` 才反映有效性（0/3 返回 None）；⑦ 保存重开 `GetMotionFeaturesCount` 首读 0（惰性）→ `Activate` + 0.3 s 后读到 2；⑧ `IComponent2.GetBody()` 可能返回列表，`ISurface.IsPlane()/IsCylinder()` 判面类型；`DirectionReference` 须用选中面对象。

**未接入（见 8.1 相应边界）**：钣金异形轮廓/褶边/卷边/转折/闭合角/成形工具/展开 DXF；焊件多组不同型材/非矩形路径/裁剪/角撑板/顶端盖/焊缝/切割清单；运动算例弹簧/阻尼/力/扭矩/接触/表达式驱动/多马达/结果曲线导出（只判结果有效性不解析曲线）。

**验证命令**

```bat
cd D:\deliverables\接收项目\2026-12-23\project\solidworks-copilot
python -m pytest tests\test_v34_fab_motion.py tests\test_v34_sw_full.py -q
python capabilities.py check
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
├─ capabilities.yaml      能力矩阵登记源文件（V3.4：43 项四级标签，人读/评审版）
├─ capabilities.json      能力矩阵机器镜像（与 capabilities.yaml 同内容，export 同步）
├─ capabilities.py        能力矩阵加载（优先 YAML）/ 门禁 / 校验 / 导出 / 文本输出（V3.1）
├─ trust.py               统一状态词表 + 结构化 Trace + sha256 工具（V3.1）
├─ freshness.py           交付新鲜度门禁 + artifacts.json 清单与回读（V3.1）
├─ risk.py                0–100 交付风险分（V3.2 增契约复测扣分项）
├─ standards/             外部标准数据（V3.2：iso286-1-2010.json + 上游 MIT 许可全文）
├─ docs/                  文档（V3.3：SOMA_roadmap_功能路线图.md，GPL 项目只作路线图、不含代码）
├─ pipeline/              V2 设计流水线
│  ├─ spec.py / modeler.py / drafting.py / cutlist.py / nesting.py / planes.py
│  ├─ runner.py           编排 + 审批核验 + 交付判定 + 落盘（V3.2 第 5.2 步契约复测）
│  ├─ ai_bridge.py        V2.0 LLM 闭环（备用）
│  ├─ materials.py + materials/gb_steel.sldmat
│  ├─ agent.py            自建智能体：31 工具 + 离线路由 + OpenAI 兼容工具循环 + CLI
│  ├─ agent_mcp.py        自建智能体 MCP 服务（stdio，SERVER_VERSION 3.4.0）
│  ├─ sw_build.py         SolidWorks 原生特征建模总线（V3.4：cad_build 工具，新建零件）
│  ├─ sw_export.py        零件导出 STEP/IGES/STL，装配体拒绝自动导出（V3.4：sw_export 工具）
│  ├─ sw_drawing.py       工程图副本追加原生标注/表格（V3.4：drawing_annotate 工具）
│  ├─ sw_assembly.py      装配体副本原生爆炸视图（V3.4：assembly_op 工具）
│  ├─ addin_bridge.py     已装插件盘点与显式 LoadAddIn（V3.4：sw_addins 工具）
│  ├─ sw_sheetmetal.py    钣金自动建模：基体法兰 + 边线法兰（V3.4 补全：sheetmetal_build 工具）
│  ├─ sw_weldment.py      焊件自动建模：矩形草图 + 焊件文件夹 + 结构构件（V3.4 补全：weldment_build 工具）
│  ├─ sw_motion.py        装配体副本 Motion 运动算例：引力/马达 → 计算 → 判有效（V3.4 补全：motion_sim 工具）
│  ├─ tolerance_chain.py  尺寸链 / 公差累积 + MMC 奖励公差 + 蒙特卡洛 / 灵敏度（V3.2）
│  ├─ fits_check.py       ISO 286-1:2010 孔轴配合查表 + 选配推荐（V3.2，数据在 standards/）
│  ├─ step_verify.py      STEP 独立复测入口（子进程，V3.2）；_step_worker.py 隔离 venv 探针
│  ├─ contract_verify.py  交付契约复测（子进程重开 DXF 按设计单契约量测，V3.2）
│  ├─ _dxf_measure_worker.py  DXF 独立量测子进程（ezdxf 重开，V3.2）
│  ├─ drawing_edit.py     图纸改图守卫：白名单计划改副本 + 受保护图层两级强制（V3.2）
│  ├─ solid_metrics.py    实体数值硬校验：BREP/实体数/面数/包围盒/体积/面积，视觉评判前的数值门（V3.3）
│  ├─ role_review.py      五角色评审链：规划/几何/实现/修复/独立评判 + 审计产物与修复历史（V3.3）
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
├─ tests/                 21 个测试文件（含 test_v31_trust.py、test_v32_open_adapters.py、test_v33_advisory_adapters.py、test_v34_sw_full.py、test_v34_fab_motion.py、test_reliability.py）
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
| `tests/test_v32_open_adapters.py`（14 项，V3.2 新增） | 尺寸链蒙特卡洛均值/σ/合格率/Cpk 与灵敏度排序、正态分布缺 Cpk 判 `needs_input`；`fits_check` 已知 ISO 286 值（φ50 H7/g6 间隙 [9,50] µm、H7/k6 过渡 [−18,+23]、H7/p6 过盈 [−35,−1]、H7/s6 过盈 [−59,−18]）与闭世界拒绝（H13/g6、H7/z9、D=600）及选配推荐；能力矩阵 28 项登记与工具 21 个；隔离 venv 真生成 STEP → `step_verify` 通过/失配/闭世界失败；真实夹具输出 `contract_verify` 22/22 通过 → 篡改孔径/轮廓/标注即 `CONTRACT_FAILED`；契约失败接入风险分与 runner 落盘 `CONTRACT_FAILED`；改图守卫白名单改副本 + 受保护图层拒绝 + 拒绝覆盖原图/已存在文件；agent `dispatch` 四新工具；MCP 版本 3.2.0 |
| `tests/test_v33_advisory_adapters.py`（12 项，V3.3 新增） | `solid_metrics`：真 STEP 硬规则 6 项与期望 5 项、允差边界、未知期望键 `UNKNOWN_METRIC`、格式错 `BAD_EXPECT`、垃圾文件/非 STEP/缺后端 fail-closed、`visual_layer` 固定 blocked；`role_review`：通过时 5 份角色 JSON + `audit_report.md` + `summary.json` + SHA256 清单与实际文件逐字节一致、规划验收点、实现产物清点、独立评判者 `received_only`、篡改孔径 → `JUDGE_REJECTED`、`repair_hook` 修回 → 1 轮修复历史 + 分歧记录、不修 → 2 轮未解决、钩子异常 → `hook_error`、`max_rounds=0` 只诊断、输入非法 `NO_OUTPUT_DIR`/`NO_SPEC`/`BAD_ROUNDS`/`CONTRACT_INCOMPLETE`、带 STEP 时数值门进几何角色、CLI 退出码 0/2；SOMA 路线图文档存在且仓库无 SOMA 代码引用；能力矩阵 30 项/工具 23 个；agent `dispatch` 两新工具；MCP/VERSION 3.3.0 |
| `tests/test_v34_sw_full.py`（11 项，V3.4 新增） | `sw_build`：完整 10 特征链校验、30 条非法特征拒绝、mock 演练、路径拒绝（缺/错扩展名/目录/已存在不覆盖）；`sw_export`：格式白名单、源不存在/非 SW 文件、装配体拒绝 `ASSEMBLY_EXPORT_REFUSED` + `CAPABILITY_GAP` + 替代、默认扩展名、已存在拒绝、mock 不落盘；`sw_drawing`：8 类 op 校验默认值、7 类未接入 op 拒绝、空/非法文本、副本路径拒绝、mock 不生成副本；`sw_assembly`：只允许 explode、7 类未接入 op 拒绝、副本拒绝与 mock；`addin_bridge`：classify 安装≠加载（`dsgnchku.dll`/`sldsimulationaddin.dll` 命中，`fworks.dll`/`cmotionsw_wrapper.dll` 不误判）、`resolve_addin_dll`、action 校验、`probe` 许可声明；能力矩阵 43 项 / 工具 31 个 / 6 项 blocked 门禁 / 5 新工具 required；`dispatch` 5 个新工具；MCP/VERSION 3.4.0 |
| `tests/test_v34_fab_motion.py`（8 项，V3.4 补全新增） | `sheetmetal_build`：`validate_spec` 合法/缺字段/越界/重复边/超 4 条法兰/默认值归一，mock 与路径拒绝（缺 spec/错扩展名/目录/已存在不覆盖/缺 out_path），`dispatch` mock；`weldment_build`：`validate_spec` 轮廓文件白名单（`.sldlfp`、禁盘符与 `..`、配置名长度）、矩形/角接/角度/镜像/连接方式校验与归一，mock 与路径拒绝；`motion_sim`：`validate_spec` 时长/引力/马达（kind/组件/面/速度/反向）/空 spec 拒绝、源文件须 `.SLDASM`、默认副本名、拒绝同源与已存在、mock；能力矩阵 43 项/工具 31/pilot 20/blocked 6/version 1.4/三新工具 pilot 与 required/三升级 pilot 证据与限制/6 项 blocked 门禁；`agent.dispatch` 三新工具 mock 与拒绝、`agent_help` 与 MCP 指令含三工具名 |
| 既有 15 个测试文件 | 面板建议卡（含属性页进行中）、规则引擎与本地化、交图体检与 DXF 几何、交付门禁/权限/验收/GD&T/DFM、T3/T4、流水线（材质/配合/尺寸/LLM stub）、智能体（需求解析/确认门禁/MCP stdio）、套料 Nestbolt、早绑定基准面、COM Worker、钣金/焊件识别 |

2026-12-26 实测结果（V3.4.0 含补全，最新）：

- `pytest`（排除基线既有失败）：**148 passed, 1 deselected in 134.50s**（V3.4 原 11 项 + V3.4 补全新增 `tests/test_v34_fab_motion.py` 8 项全过；两个 V3.4 测试文件合计 19 passed in 3.61s）。
- 能力矩阵：`{'total': 43, 'verified': 13, 'stable': 4, 'pilot': 20, 'blocked': 6}`；`validate()` → `{"ok": true, ...}`；工具数 31；`capabilities.yaml` version `1.4`；`capabilities.json` 镜像同步。
- 真机 SolidWorks 2023（V3.4 原 5 工具）：`cad_build` 8/8 + 2/2 + 3/3 全过；`sw_export` STEP 36644 B / IGS 87412 B / STL 21084 B 源不变，装配体拒绝；`drawing_annotate` 副本补标 4/6（另 2 项如实 `needs_input`）、BOM+球标 2/2、`$PRPSHEET` 2/2；`assembly_op` 爆炸视图 0→1；`sw_addins` 安装 20 / 进程已加载 1。
- 真机 SolidWorks 2023（V3.4 补全 3 工具，经 `agent.dispatch` 实跑，`v34c_dispatch_result.json`）：`sheetmetal_build` 2/2 → 17642.48 mm³、bbox `[-10,-4,-27,110,60,0]`、特征树 4 项，保存 `v34c_sheet.SLDPRT`；`weldment_build` ok → 80220.91 mm³、bbox `[-10,-10,-10,210,110,10]`、4 实体、特征树 2 项，保存 `v34c_weld.SLDPRT`；`motion_sim` 4/4 → 时长回读 2.0 s、计算 2.31 s、仿真时刻 2.0 s、结果有效、运动要素 2 个，保存 `v34c_motion.SLDASM` 并重开读回 2 要素，源装配体未改动。
- `dispatch` 5 个新工具（V3.4 原）mock / 拒绝 / 真机三路径均验证（`cad_build` 经智能体真机建 `v34_tool_demo.SLDPRT` 4/4：拉伸 50×20×6 + φ8 贯穿切除 → 体积 5698.41 mm³ = 6000 − π·4²·6，属性「图号=SWC-V34-TOOL」，配置 C1+默认）。

2026-12-26 实测结果（V3.4.0 原 5 工具存档）：

- `pytest`（排除基线既有失败）：**140 passed, 1 deselected in 100.77s**（V3.4 新增 `tests/test_v34_sw_full.py` 11 项全过）。
- 能力矩阵：`{'total': 40, 'verified': 13, 'stable': 4, 'pilot': 14, 'blocked': 9}`；工具数 28；`capabilities.yaml` version `1.3`（均由补全版 43 项 / 31 工具 / version 1.4 取代）。

2026-12-26 实测结果（V3.3.0 存档）：

- `pytest`（排除基线既有失败）：**129 passed, 1 deselected in 89.77s**；其中 `tests/test_v33_advisory_adapters.py` 单独跑 **12 passed in 49.34s**（含隔离 venv 真生成 STEP）。
- `tests/test_reliability.py`：**`RELIABILITY: 43/43 pass, 0 fail`**。
- 能力矩阵：`{'total': 30, 'verified': 13, 'stable': 4, 'pilot': 6, 'blocked': 7}`；`validate()` → `{"ok": true, "issues": [], "missing_tools": [], "unknown_tools": []}`；工具数 23。
- 知识库：83 条全部打标；`reviewed 0 / pending 83 / revoked 0 / unstamped 0 / mismatch 0`。
- 尺寸链样例：公称 66，极值 ±0.10（T 0.20），RSS T 0.123288；蒙特卡洛 20000 样本 σ 0.035419（理论 0.035590）；`spec 66±0.12` → 合格率 100%、Cpk 1.126。
- 真实历史输出 `pipeline_out/bracket_100x80_20261224_082136`：契约复测 22/22 通过；五角色评审 **verdict=pass**（5 角色 ok、22/22、0 分歧），审计产物在该目录 `role_review\`。
- 实体数值门（100×80×10 盒子 STEP）：实体 1、面 6、边 12、顶点 8、体积 80000、面积 19600、12/12 项通过；`--faces 8 --expect-bbox 100,90,10` → 列失败项退出码 2。
- 真实历史输出与本轮实测样本仍在 `D:\deliverables\接收项目\2026-12-23\pipeline_out\`（不入库），验证命令见 8.10、8.11 节。
- **基线既有失败**：`tests/test_three_localized.py::test_sw_connection_self_heal` 自 V3.0 起失败（断言 `len(made)==2` 实得 3；`_state_safe` 重连路径差异），与 V3.1/V3.2/V3.3 无关，未修改该测试，跑全量时显式 `--deselect`。

其他约定：测试在 `tests/_sample_pdf`、`tests/_sample_dxf` 重新生成样例；真实国标 PDF 校准仅在样例文件存在时执行；单测临时改日志目录，不写生产 `logs/`，跑完 `git status` 应干净（`kb.json` 与 `knowledge/backups/` 的变更除外）；面板 JS 语法可用 `node --check` 校验（需本机 Node.js）。

---

## 13. 已知边界汇总

**V3.1 可信交付层边界**

1. 能力等级按 `capabilities.yaml` 登记（`capabilities.json` 为同内容镜像，`export` 同步）；blocked 项只返回 `CAPABILITY_GAP` 与替代路径，未实现（V3.1 为 7 项，V3.4 初为 9 项，V3.4 补全后现为 6 项，见 8.1、8.13、8.14）。
2. 新鲜度门禁靠「本轮是否重写 + 时间戳」判定：能识别「旧文件根本没动」和「时间戳早于本轮」，**识别不了「重写了但里面还是旧数据」**。
3. 风险分是确定性加权（`risk.py WEIGHTS`），不是统计模型；权重可按项目经验调，但调了要重跑测试。
4. 尺寸链 RSS 按 ±3σ、各环对称独立分布假设，未乘分布系数；量产前须用实测数据校准。
5. 图纸追加 4 项检查只在调用方提供 BOM/气泡/尺寸链数据时生效，没给就标 `manual`；依赖 PDF 文本层坐标，扫描件无效。
6. 知识库 83 条默认全部 `pending_human_review`，`kb_search` 会显示「待人工复核」，不等于已审核依据；须人工 `approve`。
7. V3.1 未连接真机 SolidWorks 实跑，全部为离线单测 + 故障注入；`run_pipeline` 的 `deck_only` 降级路径由单测覆盖。

**V3.2.0 接入边界**

1. `fits_check` 只覆盖已核对子集：公称 `0 < D ≤ 500 mm`、IT5–IT11、常用孔轴基本偏差字母（孔 33 / 轴 29 个代号）。超出子集（如 H13、z9、D>500）一律 `needs_input`，不猜值；未核对的标准值不提供。
2. 配合表数据来自 `RamunasSab/cad-design-review`（MIT）的 `references/iso-286-1-2010.json`，原样保留于 `standards/`，附上游 `LICENSE` 全文；数值以 GB/T 1800.1—2020 / ISO 286-1:2010 正式文本为准。
3. `tolerance_chain` 的蒙特卡洛是**建模抽样**：默认各环独立均匀分布 `U(−tol_minus, +tol_plus)`；正态分布必须显式给 `dist:"normal"` 与 `cpk`（`σ = 半公差 / (3·Cpk)`），缺 Cpk 判 `needs_input`，不设默认；固定种子（默认 20261226）结果可复现；样本数上限 1,000,000，默认 20,000（σ 估计误差约 1% 量级）。Cpk 是按抽样均值/σ 反算的建模值，不是过程实测。
4. `step_verify` 依赖隔离 venv `D:\deliverables\接收项目\2026-12-23\venvs\simplecadapi`（Python 3.13.14 + SimpleCADAPI 2.3.0.post1，约 493 MB），**不入主环境**、不在 `requirements.txt`；venv 不存在时返回 `failed/BACKEND_UNAVAILABLE`（可用环境变量 `SWCOPILOT_STEP_PYTHON` 指定别的解释器）。只读重开 STEP 做几何复测，不能反推建模历史；`expect` 仅支持 `bbox_mm`/`solids`/`volume_mm3`/`surface_area_mm2`。
5. `contract_verify` 只核对设计单能独立量出的量：三件 DXF 的 `bbox_mm`、`t_mm`、`qty`、`holes_n`、`hole_d_mm`、`outline_area_mm2`、`net_area_mm2`、标注文本、单重与下料单总重；不核对形位公差、粗糙度、焊接符号、装配关系。缺 DXF 判 `CONTRACT_UNVERIFIED`（不通过），改图/改标注与设计单不符判 `CONTRACT_FAILED`。
6. `drawing_edit` 只支持 DXF 白名单 4 种操作（`add_text`/`add_line`/`move_entity`/`delete_entity`），只写副本 `<stem>_rev<N>.dxf`，拒绝覆盖原图与已存在文件；受保护内容按「图层名 + 文字/块名」两级强制（计划校验 + 保存后重开比对受保护图层与受保护实体指纹）：真机 SolidWorks 导出图全部在 `0` 层，标题栏字段（含 `\U+XXXX` 转义）按内容识别并保护；标题栏边框 LINE 仍不做几何区保护，内容词表可能误拦普通注释（fail-closed）。DWG 不支持。
7. SimpleCADAPI 为 Apache-2.0，单独装在 venvs（不在项目树内再分发）；datumguard 为 MIT，只借鉴 fail-closed 契约复测思路，未拷代码；cad-ai-agent 仓库许可证未标，本系统只借「白名单计划改副本 + 受保护图层」架构，代码为自写。
8. 已完成真机 SolidWorks 2023 验证（见 8.12 与 `V3.3.0_真机SolidWorks验证报告.md`）：真机 `runner.py` 输出 + 真机 SLDPRT 导出 STEP 3 件；装配体 SLDASM→STEP 导出时 SW 崩溃，装配体 STEP 未验证。

**V3.3.0 接入边界（只借思路的 3 项）**

1. `solid_metrics` 依赖同一个隔离 venv（`2026-12-23\venvs\simplecadapi`）；venv 缺 → `failed/BACKEND_UNAVAILABLE`，不降级成通过。硬规则只作底线（有效 BREP、≥1 实体、体积/面积/包围盒三向 >0、面数 ≥4），不是设计合规判定；已在真机 SolidWorks 导出的 3 个零件 STEP 上校准（见 8.12），装配体 STEP 未验证。
2. 数值门通过 ≠ 视觉评审通过：`review.visual_llm` 仍为 blocked（无视觉模型 API key 与预算）；`solid_metrics` 只返回 `visual_layer{status:"blocked"}` 挂点，不调用任何视觉/LLM API，也不接 Anthropic。
3. `role_review` 是**交付后审计链**，不是生成链：不改模型、不改 DXF；除 `<out_dir>/role_review/` 外不写任何文件。默认修复角色只诊断不改产物（每项给建议、动作记 `none`），要真正修复须调用方传 `repair_hook(round, issues, out_dir)`，是否动产物由调用方负责并复测；`max_rounds` 0~3（默认 2）。已做真机 SolidWorks 输出（带真机 STEP）1 次 + 真实历史输出回放 + 夹具测试；仍缺多项目校准。
4. `role_review` 的评判者独立性靠「只传 `(out_dir, spec, step_path)`、自己重新起子进程重测并重算指纹」实现；它和几何/实现角色用的是同一套确定性检查（`contract_verify`/`solid_metrics`），不是另一个模型，所以它能抓「文件被改/漏件/算错」，抓不到「规则本身没想到的问题」。分歧时以评判者为准并写入 `disagreements`。
5. SOMA（GPL-3.0）只有 `docs/SOMA_roadmap_功能路线图.md` 一份路线图文档，**没有任何 SOMA 代码/资源**；路线图里的功能均未实现，不得在对外材料里写成已有能力（`review.visual_llm` 等仍在能力矩阵里标 blocked）。
6. CADSmith 许可证仍未核实：只借鉴「实体先量数值」这一思路，代码为自写，未拷 CADSmith 任何代码；Multi-Agent-CAD 为 MIT 但环境冲突（conda + Python 3.11 + build123d<0.13 + numpy 1.x），未装其依赖栈、未拷代码，只借鉴角色分工与审计产物做法。

**V3.4.0 接入边界（真机盘点功能）**

1. `cad_build` 只**新建**零件（自己 `NewPart` 并在结束时关掉该文档），不打开/不改用户已有文档；`out_path` 已存在一律拒绝覆盖。支持的特征＝真机验证过的 10 类 op（extrude/cut/revolve/fillet/chamfer/shell/linear_pattern/mirror/props/configuration），不是任意拓扑：扫描/放样/筋/拔模、异型孔向导仍未接入（`model.sweep_loft_rib_draft`、`model.hole_wizard`）。圆角/倒角/抽壳/阵列/镜像按世界坐标选边/面/特征名，选不中就报错停在中途且**不保存**；草图驱动尺寸只保证基本定位（矩形/圆/闭合轮廓的 X/Y/直径）；旋转轴中心线自动向两端至少延长 12 mm。
2. `sw_export` 只导 `.SLDPRT`（STEP/IGES/STL）；`.SLDASM` 一律拒绝自动导出（真机 2026-12-26 复现装配体 `SaveAs3` 导 STEP 让 SW 2023 崩溃，RPC 不可用），返回 `CAPABILITY_GAP` + 替代路径（逐零件导出或人工另存）；不导 DWG/PDF（PDF/DXF 由主流程出）；目标已存在/同源一律拒绝。
3. `drawing_annotate` 只写工程图**副本**（默认 `<stem>_annotated.SLDDRW`，源图 SHA256 核对不变）；是「调用方给参数 → 原生产生标注」，不自动判断该标什么，坐标按图纸米制、不避让可能压图；`hole_table` 只对异型孔向导孔有效（草图圆孔返回 None → `needs_input`）；剖视/局部放大/向视/中心线/中心符号/基准符号/DimXpert 未接入 → `OPS_INVALID`；BOM/球标模板默认在 `SOLIDWORKS\lang\chinese-simplified`（`gb-bom-material.sldbomtbt` 等）。
4. `assembly_op` 只写装配体**副本**且只支持 `explode`（`AutoExplode` 自动爆炸）；爆炸步距/方向/手动分步未开放；高级/机械配合、子装配、运动算例未接入 → `OPS_INVALID`；原装配体 SHA256 核对不变。
5. `sw_addins` 只读盘点（安装目录 + 进程模块表，只统计 `.dll` 且关键字细化到 addin 级）与按 DLL 显式 `LoadAddIn`；**安装 ≠ 已加载 ≠ 有许可**：各专业模块求解器 API 未接入、未激活验证（`addin.licensed_modules` blocked），`load` 可能触发许可对话框。方程式（`GetEquationMgr` 真机报「找不到成员」）、传感器、设计表、宏/事件回调、Toolbox 标准件、PDM 集成未接入。
6. 多配置零件（含除「默认」外的配置）激活态下工程图视图创建返回 False（真机观察），出图前需切回默认配置；V3.4 的真机证据来自 `E:\WorkBuddyData\workspaces\2026-12-23-16-20-10\_v34_scratch\` 的临时零件与副本（不入库），复现命令见交付报告。
7. **V3.4 补全三项（钣金 / 焊件 / 运动算例）**：`sheetmetal_build` 只支持矩形底板（顶/前/右基准面）+ 最多 4 条 x0/x1/y0/y1 直边法兰，角度/长度/半径按调用方给值，不支持异形轮廓草图、褶边/卷边/转折/闭合角/成形工具/展开 DXF；基体法兰依赖官方 19 参固定实参（`InsertSheetMetalBaseFlange2` 草图保持编辑态），参数范围已在校验层限死（板厚 0.1–100 mm、折弯半径 ≤500 mm、法兰长 ≤1000 mm、矩形边长 1–5000 mm）。`weldment_build` 只支持单组矩形闭合路径（4 段）+ 本机轮廓库 `.sldlfp` 相对路径与配置名（禁盘符与 `..`），轮廓文件不存在返回 `PROFILE_NOT_FOUND`；不支持多组不同型材、非矩形路径、裁剪/延伸、角撑板、顶端盖、焊缝、切割清单；真机仅验 `iso/square tube.sldlfp` 的 `20 x 20 x 2`（其他配置名按文件实际配置，由 SW 返回成败）。`motion_sim` 只写装配体副本（默认 `<stem>_motion.SLDASM`，拒绝与源同路径或已存在），只支持引力 + 单个恒速旋转/直线马达 + 时长 + `Calculate`，判「结果有效」仅依据 `GetTime>0` 且 `GetResults(1).IsOutOfDate=False`（不解析位移/速度/加速度曲线，不导出数据）；弹簧/阻尼/力/扭矩/接触/表达式驱动/多马达未接入；计算超时 20 s（仍在播放则 `Stop` 并判失败）；装配体若已有同算例名则复用/激活该算例而非新建；源装配体 SHA256 核对不变。三项均按「mock → `deck_only`」约定，真机不可用不伪造成功。

**通用边界**

- 自动建模仍只支持「底板 + 立板 + 1~2 片三角筋板」一种拓扑；工程图只自动带驱动尺寸，形位公差/粗糙度/配合公差/焊接符号/倒角圆角需人工补；自动缩比时标题栏「比例」不自动改写；装配体图不带零件尺寸。
- 干涉检查只查静态几何重叠，不查运动/装配工艺（V3.4 补全的 `motion_sim` 只做简单运动算例计算并判结果有效性，不做动态干涉判定）。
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
- V3.2 借鉴/接入的 4 个项目：RamunasSab/cad-design-review（MIT，`standards/iso286-1-2010.json` 及其 LICENSE 原样保留；蒙特卡洛 + 灵敏度 + 配合查表思路）、SimpleCADAPI（Apache-2.0，独立 venv 安装，经其 `inspect.brep.inspect_step_rbrepinspection` 与 OCP 做 STEP 只读复测）、datumguard（MIT，仅借鉴 fail-closed 契约复测做法）、cad-ai-agent（仓库许可证未标注，仅借鉴架构，未拷贝任何代码）。评估记录见 `D:/deliverables/solidworks-copilot优化参考/2026-12-26/第二梯队开源项目评估.md` 与 `V3.2.0_融合交付报告.md`。
- V3.3 只借思路、不接代码的 3 个项目：CADSmith（许可证未核实 → 不拷代码，只借鉴「实体生成后先量数值」，自写 `pipeline/solid_metrics.py`）、Multi-Agent-CAD（MIT，但 conda + Python 3.11 + build123d<0.13 + numpy 1.x 与主环境冲突 → 不装其依赖不拷代码，只借鉴五角色分工/独立评判者/可审计中间产物，自写 `pipeline/role_review.py`）、SOMA（GPL-3.0 传染 → 绝不拷代码，只留 `docs/SOMA_roadmap_功能路线图.md` 当功能路线图）。评估记录见 `D:/deliverables/solidworks-copilot优化参考/2026-12-26/第二梯队开源项目评估.md` 与 `V3.3.0_融合交付报告.md`。

---

## 15. 版本

当前版本 `3.4.0`。逐版变更见 `CHANGELOG.md`（V3.4.0 → V3.3.0 → V3.2.0 → V3.1.0 → V3.0.0 → V2.9.0 → … → V1.0.0）。
