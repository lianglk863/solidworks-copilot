# 架构总览（V4.2.0）

## 设计原则

1. **Tool success != Task success**：工具调用成功不等于工程任务完成；每条能力在 `capabilities.yaml` 中标 `verified / stable / pilot / blocked`，`verified` 必须同时具备 L1 离线确定性测试与 L2 真机/实跑回读证据。
2. **Fail-closed**：缺失外部依赖、越权、受保护图层、格式白名单外输入一律返回显式错误码与替代路径，不降级为"假装成功"。
3. **单源计划、双后端校验**：声明式 `sw_build` 计划可走 SW COM 原生特征树，也可由 `b123d_to_sw` 翻译成 build123d→STEP，再以体积/包围盒做一致性比对。
4. **人工放行不可跳过**：生成式证据包 `pending_human_release`、知识审核 `--by`、审批禁自审批，均由人做最终决定。

## 分层

| 层 | 模块 | 职责 |
|---|---|---|
| 入口层 | `cli.py`、`server.py`、`pipeline/agent_mcp.py`、`pipeline/agent.py` | CLI、本机面板、MCP stdio、57 个工具的统一 dispatch |
| 建模层 | `pipeline/sw_build.py`、`pipeline/sw_native_ext.py`、`pipeline/b123d_to_sw.py`、`pipeline/b123d_route.py` | SW2023 COM 14 类特征、原生孔/螺纹/扫描/放样、同源双后端 |
| 导出层 | `pipeline/sw_export.py`、`pipeline/sw_assembly_step.py` | 零件 STEP/IGES/STL；装配 STEP 逐零件导出 + `Transform2` 变换合并 + OCP AP214 + 体积回读 |
| 图纸层 | `pipeline/drawing_check.py`、`pipeline/drawing_edit.py`、`pipeline/dwg_edit.py`、`pipeline/fc_drawing.py` | 交图体检、DXF 12 类白名单改图与受保护图层/实体指纹、DWG ODA 门禁、TechDraw |
| 生成与审核层 | `pipeline/gen_planner.py`、`pipeline/gated_pipeline.py`、`pipeline/role_review.py`、`pipeline/vlm_review.py` | 模板/LLM 计划、四段门禁、五角色评审、视觉复核（仅辅助） |
| 工艺与知识层 | `pipeline/tolerance_chain.py`、`pipeline/measured_samples.py`、`pipeline/knowledge_review.py`、`knowledge/provenance.py` | 尺寸链与 Cpk、≥30 条样本门禁、83 条知识指纹与人工审核 |
| 企业层 | `pipeline/enterprise.py`、`pipeline/plm_adapter.py`、`permissions.py` | SQLite 多租户 RBAC、哈希链审计、本机文件库/REST PLM 骨架 |
| 合规与证据层 | `capabilities.py`、`pipeline/sw_license_gate.py`、`pipeline/cae_open.py`、`docs/LICENSE_AUDIT.md` | 能力矩阵同步与契约、商用许可 fail-closed、开源求解器子进程隔离 |

## 关键数据流

```
需求文本 / 参数
  → gen_planner.parse_params / plan_from_template（或 LLM 计划）
  → sw_build.validate_plan（声明式白名单 + 数值边界）
  → ① sw_build.build_part → SW2023 COM → .SLDPRT 原生特征树
    ② b123d_to_sw.plan_to_b123d_code → AST 白名单子进程 → STEP
  → 双后端体积 rel ≤0.5% / 包围盒三边差 ≤0.2 mm
  → 证据包 pending_human_release → 人工 approve_release → released
```

```
DXF 改图 → check_plan 干跑 → apply_plan 只写副本
         → 受保护图层 + 受保护实体两级指纹前后比对 → diff 输出
```

```
装配 STEP → 逐零件 SaveAs3 + Component2.Transform2.ArrayData
         → OCP BRepBuilderAPI_Transform + TopoDS_Compound → AP214
         → BRepGProp 体积 vs SW GetMassProperties 比对（≤1%）
         → auto_release_allowed=False（需人工复核层级/配合/PMI 缺失）
```

## 已知架构边界

- SolidWorks 只支持 Windows；CI 只能在 ubuntu/windows/macos 跑 6 项可移植门禁，SW 真机能力不能进 CI。
- 装配 STEP 为扁平几何，不保留组件名层级、配合与 PMI；IGES/STL 装配仍拒绝。
- `enterprise.py` 为可选单机 SQLite 模块，默认部署仍是单机单用户；REST PLM 为骨架。
- 所有证据等级由代码与真机日志支撑，但外部采用度、现场实测样本与人工审核不是代码可伪造的。
