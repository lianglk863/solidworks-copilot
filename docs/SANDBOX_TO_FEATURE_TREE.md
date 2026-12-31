# 沙箱 → 可编辑特征树：回退路径（V3.11.0，2026-12-27）

对应 B/C 矛盾清单的**矛盾 1「可编辑性回退」**：V3.10 沙箱支线只回 STEP、`program=None`，进不了 `candidate_delivery`（只吃 `program`）。
本版在沙箱执行时**同源记录 CSG 图元（trace）**，把沙箱结果按阶梯重建回 `cadcmd/1`，能重建则回到可编辑特征树，不能重建**明确降级为 STEP 候选（L2）**，不冒充。

## 一、回退路径（逐级降级，全部 fail-closed）

```
模型给的 CadQuery 源码
   │
   ├─ L0 翻译支线（V3.9，不变）：cadquery_translator 纯 AST 白名单 → cadcmd/1 generic_csg
   │        → candidate_delivery → 原生可编辑特征树 + 图纸 + BOM
   │
   └─ 翻译拒绝 且 allow_sandbox=True → sandbox_execute（子进程 + 受限 builtins/导入）
          垫片 _cq_shim 执行时逐条记 trace：ADD_BOX / ADD_CYL / CUT_BOX / CUT_CYL
          （中心/尺寸与几何计算同一套坐标：`Workplane._profile_items` → `_ops_from_items`）
           │
           ├─ L1 沙箱 trace 重建（本版）sandbox_feature.program_from_trace(trace)
           │      → cadcmd/1 generic_csg 程序（过 cad_candidate.validate_program 全部校验）
           │      → sandbox_feature.rebuild()：主环境 build123d/OCP 重编译，
           │        体积须与沙箱 STEP 相对差 ≤ 0.005（交叉校验垫片几何 vs 主内核几何）
           │      → 通过：program_source="sandbox_trace_rebuilt"，program 可交
           │        candidate_delivery(program=...) 出原生 Part::Box/Cylinder/Cut 特征树
           │
           └─ L2 降级 STEP 候选（fail-closed，不冒充可编辑）：trace 缺失/不可表达/校验不过/编译失败/体积对不上
                  → program=None，program_source="sandbox_step"，只有 STEP；
                    可作零件进 assembly_delivery(parts=[{step}])，但没有可编辑特征树
```

触发 L2 的情况（实测均命中）：
- 模型输出最后取原始形：`result = w.val()`（不是 Workplane，trace 丢失）→ `SANDBOX_TRACE_MISSING`
- 用了无界构造：`cutThruAll()`（贯穿任意深度，`generic_csg` 无无界图元）→ `SANDBOX_TRACE_MISSING`
- 用了非 CSG 图元：`sphere()`（`generic_csg` 只有 box/cylinder）→ `SANDBOX_TRACE_MISSING`
- trace 但校验不过：CUT 先于 ADD（`CUT_BEFORE_BASE`）、未知图元 → `SANDBOX_TRACE_NOT_REPRESENTABLE`
- 重建编译失败：`SANDBOX_REBUILD_COMPILE_FAILED`
- 体积交叉校验不一致：`SANDBOX_VOLUME_MISMATCH`
- 结果缺体积无法校验：`SANDBOX_VOLUME_UNKNOWN`
- 传入的不是成功的沙箱结果：`SANDBOX_RESULT_REQUIRED`

## 二、代码与接口

| 文件 | 改动 |
|---|---|
| `pipeline/_cq_shim.py` | 每个 `Workplane` 挂 `trace`：`box/cylinder` 追加 ADD、`extrude` 追加 ADD（`both=True` 两个方向都记）、`cutBlind` 追加 CUT、`cut(other)` 把纯 ADD 工具的 trace 转成 CUT、`union` 合并 ADD、`translate` 平移全部中心；`sphere`/`cutThruAll`/含 CUT 的工具作 cut 时 `trace=None`；`_profile_items` 让几何与 trace 共用同一套坐标（不另算一份） |
| `pipeline/_sandbox_exec_worker.py` | 从 `result` 取 `trace`（`result.val()` 原始形时为 None），成功返回加 `trace` / `trace_ok` |
| `pipeline/sandbox_exec.py` | 成功返回透出 `trace` / `trace_ok` |
| `pipeline/sandbox_feature.py`（新） | `program_from_trace(trace)`、`rebuild(sandbox, out_dir, name, compile_check=True, to_fcstd=False)` |
| `pipeline/gen_adapter.py` | `allow_sandbox=True` 沙箱成功后先 `sandbox_feature.rebuild`：成功返回 `program` + `program_source="sandbox_trace_rebuilt"` + `volume_check`；失败保持 `program_source="sandbox_step"` 并在 `editable_rebuild` 里给降级码与说明 |
| `pipeline/agent.py` | `sandbox_execute` 工具返回里加 `feature_rebuild{available, code, how}`；可重建时附 `feature_program`，文本追加“可编辑回退：…” |
| `pipeline/fc_drawing.py` + `pipeline/delivery_package.py` | 图纸 BOM 门禁阈值可传 `bom_min`：`generic_csg` 单件候选（BOM 只含 ADD 组件、CUT 刀具不入表）按组件数校验 `max(1, len(bom_names))`；模板候选仍 ≥3（V3.10 默认模板候选 1 行 BOM → `DRAWING_GATE_FAILED` 的负结果不变）；`gate` 新增 `bom_min` 字段 |
| `capabilities.yaml` | `sandbox_execute` limitation 补 trace 重建与 L2 降级说明（工具 49 / 能力 61 计数不变，version 保持 2.0） |

对外接线：
- 直接调 `sandbox_execute` → 看 `feature_rebuild.available`；`True` 就把 `feature_program` 交给 `candidate_delivery(program=...)`；`False` 就把 `step` 交给 `assembly_delivery(parts=[{"name":..., "step":...}])`。
- 走上游模型 `gen_adapter.propose_from_upstream(..., allow_sandbox=True)` → 看 `program_source`：`sandbox_trace_rebuilt`（可编辑）或 `sandbox_step`（L2，看 `editable_rebuild.code`）。
- 严格重建 + 体积交叉校验 + 直接出 FCStd：`sandbox_feature.rebuild(sandbox_result, out_dir=..., to_fcstd=True)`。

## 三、实测（2026-12-27，V3.11.0）

样本：`box(100,60,10) + faces('>Z').workplane().circle(15).cutBlind(-5) + cylinder(8,30).cut`

| 环节 | 结果 |
|---|---|
| 沙箱执行 | `ok=True`，`trace_ok=True`，trace 3 条：`ADD_BOX [100,60,10]`、`CUT_CYL r=15 h=5 c=[0,0,2.5]`、`CUT_CYL r=8 h=30 c=[0,0,0]` |
| trace → 程序 | `["BUILD_TEMPLATE","ADD_BOX","CUT_CYL","CUT_CYL"]`，`validate_program` 通过 |
| 体积交叉校验 | 主内核重编译 **55460.4 mm³** vs 沙箱 STEP **55460.399 mm³**，相对差 **1.8e-08** ≤ 0.005（解析值 55460.4） |
| 可编辑 FCStd | `candidate_fc.to_fcstd` ok：6 对象、5 个原生特征（`Part::Box/Cylinder/Cut/MultiFuse`）、16 别名单元格、16 条表达式、`UndoMode=1`；FCStd 8,297 B；STEP 独立复测通过 |
| 编辑联动 | 改 `op00_lx` 100→125：体积 **55460.4 → 70460.4 mm³**（+25×60×10=+15000，正确）；undo 回 55460.4；redo 回 70460.4 |
| 降级路径 | `cutThruAll` / `sphere` / `result = w.val()` 三种均：沙箱 ok、`trace=None` → `SANDBOX_TRACE_MISSING` → `program=None`、`program_source="sandbox_step"`、STEP 保留 |
| L1 全程交付 | `delivery_package.build_delivery(rb["program"])`：**ok=True，5.1 s**；`kernel_compile/editable_fcstd/volume_consistency/drawing` 全 ok；体积一致性 55460.4 vs 55460.399（相对差 0.0）；图纸 gate `views_ok/dimensions_ok/bom_ok` 全 True、`bom_min=1`、BOM 1 行「ADD_BOX[0] 盒 100×60×10」、尺寸 2 个（`Dim_Front_L`/`Dim_Right_L`）；产物 DXF 29,537 B / SVG 8,236 B / PDF 4,878 B / STEP 23,155 B / GLB 29,740 B / FCStd 8,294 B / manifest SHA256 6 项、`auto_release_allowed=False` |
| 对抗用例 | CUT 先于 ADD → `SANDBOX_TRACE_NOT_REPRESENTABLE`（`CUT_BEFORE_BASE`）；未知图元 `ADD_SPHERE` → 同上；篡改沙箱体积 ×2 → `SANDBOX_VOLUME_MISMATCH`（`relative_diff≈0.5`）→ 降级 |
| 上游路径 | `gen_adapter.propose_from_upstream(allow_sandbox=True)`：可表达样本 → `program_source="sandbox_trace_rebuilt"` + `volume_check.ok`；`sphere` 样本 → `program_source="sandbox_step"` + `editable_rebuild.code="SANDBOX_TRACE_MISSING"` |
| 工具返回 | `agent.dispatch("sandbox_execute", …)`：可表达 → `feature_rebuild.available=True` 且带 `feature_program`；不可表达 → `available=False`、无 `feature_program`、`how` 写明降级 L2 |
| 测试 | `tests/test_v45_sandbox_feature.py` 5 项（含 L1 全程 `candidate_delivery`）；`tests/test_v44_assembly_sandbox.py` 同步断言（6 项）；`tests/test_v43_gap_closure.py` 的 gate 断言改为逐项 + `bom_min==3`；三文件合跑 **15 passed in 57.33s**；全量回归 **209 passed / 0 failed in 481.18s**（`_v311_pytest.log`；本次 `test_selftest::test_endpoints` 也通过，本机 SolidWorks 当时可用） |

## 四、诚实边界

1. **只重建 CSG 图元**（轴对齐 `ADD_BOX/ADD_CYL/CUT_BOX/CUT_CYL`）。带旋转、扫掠、倒角、圆角、球体、无界贯穿、草图约束的输出，**一律 L2 STEP 候选**，不假装可编辑。
2. **交叉校验只比体积**（相对差 ≤0.005），不比拓扑/坐标逐面；极端形状（同体积不同形状）理论上可能漏检；宁可保守（阈值 0.5%）。
3. L2 的 STEP 候选**没有可编辑特征树**——这是公式化的事实，不是缺陷掩饰：`program=None` 时 `candidate_delivery` 会回 `PROGRAM_REQUIRED`。
   - 附带发现并修掉的一处门禁适配：V3.9 的图纸 BOM 门禁硬编码「≥3 行」，而 `generic_csg` 单件候选只有 ADD 组件进 BOM（CUT 刀具不入表），实测首跑被 `bom_ok=False` 拦下（`bom_count=1`）。改为 `generic_csg` 按 `max(1, len(bom_names))` 校验、模板候选仍 ≥3（默认模板候选 1 行 BOM 的负结果不变），不是放弃门禁。
4. 沙箱隔离级别不变：`process_guarded`，非容器/非网络隔离（本机无 Docker，未变）。
5. 本版**没有**新增工具/能力条目（仍 49 工具 / 61 能力 / version 2.0）；真实 GPU 推理仍未跑（无 CUDA/无 token）。
6. 这次改动只解决「沙箱支线不再丢可编辑性」这一条（矛盾 1 的 L1 补丁）；矛盾 2/3/4/5/6 的边界不变（见 `B_C路线矛盾与边界清单_20261227.md`）。
