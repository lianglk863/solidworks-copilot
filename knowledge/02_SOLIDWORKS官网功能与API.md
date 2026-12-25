# SOLIDWORKS 官网功能与自动化 API 速查

> 建库日期：2026-12-25。来源：SOLIDWORKS 官网 solidworks.com/products、solidworks.com/product/solidworks-design、solidworks.com/sw/support/api-support.htm、官方帮助 help.solidworks.com（中文简体/英文 API Help）。用于本项目（本机 SOLIDWORKS Premium 2023 SP1.0，COM Revision 31.1.0）后续建模、工程图与自动化出图对标。

## 1. 官网产品线（设计→仿真→制造→协同）

| 类别 | 产品 | 官方定位 |
|---|---|---|
| 设计与工程 | SOLIDWORKS Design | 行业标准 3D CAD：零件/装配/工程图、钣金、焊件、模具、Toolbox 标准件、配置与设计表、AI 辅助 |
| | SOLIDWORKS xDesign / 3D Sculptor | 浏览器端下一代设计 / 有机复杂形体细分建模 |
| | DraftSight | 专业 2D CAD 绘图 |
| | SOLIDWORKS Electrical Schematic / 3D | 电气原理图 / 电气 3D |
| 数据管理与协同 | SOLIDWORKS PDM、3DEXPERIENCE 平台、Cloud Services | 版本控制、CAD 感知云存储、3D 批注评审、跨团队协同 |
| 仿真 | SOLIDWORKS Simulation、Flow Simulation、Plastics | 结构静力/运动、流体传热、注塑；评估性能/可靠性/安全 |
| 制造 | SOLIDWORKS CAM、Inspection、NC Shop Floor Programmer | 基于规则的 CAM、检验文档、CNC 编程 |
| 出图与可视化 | SOLIDWORKS Composer、Visualize | 3D 工程模型转技术插图、照片级渲染 |

## 2. SOLIDWORKS Design 分级能力（Standard / Professional / Premium）

- **3D 设计与建模**：零件与装配体建模、2D 工程图（全系）；焊件/模具/钣金专用工具、可制造性检查、行业标准紧固件库、制造成本分析、CAD 标准与图纸检查（Professional/Premium）。
- **仿真**：零件/装配体线性静力分析、基于时间的运动分析（Premium）。
- **AI**：面向机械设计的 AI Virtual Companions（AURA / LEO），辅助/预测/生成式特性减少重复劳动。
- **云协同**：3D 共享批注、CAD 感知版本管理。

## 3. 机械设计核心功能（官方「机械设计工具概述」对标）

| 任务 | 官方方案 | 本项目对应 |
|---|---|---|
| 草图与零件 | 自下而上（先零件后装配）/ 自上而下（布局驱动）；输入 IGES/DXF/DWG 或 2D 草图转 3D；特征叠加；ScanTo3D 点云转实体 | `build_silo_bolted.py` 参数化 3D 草图 + `FeatureBossThicken` |
| 多实体/多配置 | 单一文档多配置：修改配置对话框 / **系列零件设计表(Excel)** / 手工 / 装配体内派生 | 柱间支撑按跨复用、参数化 DEFAULTS |
| 质量属性 | 质量属性工具：密度、质量、体积、质心 | `CreateMassProperty2`，实测 11,818.269 kg / 1.5055 m³ |
| 焊件 | 2D/3D 草图定义框架 → 结构构件(Structural Member)；角撑板/顶端盖；自动建「默认[按加工]」「默认[按焊接]」派生配置；**焊件切割清单(Cut List)**；库特征多配置 | 本项目方格管 150×150×6、80×80×4 用壁板+节点板手工建，可评估迁移到焊件结构构件 |
| 钣金 | 钣金工具 / 转换成钣金；**平板型式(Flat Pattern)** 自动生成、折弯注释；可不生成工程图直接导平板型式 DXF | `pipeline/gb_flat.py`、`square_round_flat.py`、`tee_flat.py` 数学展开 |
| 装配体 | 布局草图驱动、异型孔向导 + 智能扣件、Toolbox 标准件、子装配体、干涉/碰撞检查、运动算例 | 螺栓按六角头+螺母实体建；V3.0 孔位与穿螺栓同轴 |
| 工程图 | 从零件/装配体生成关联 2D 工程图（标准视图/局部/剖面/断裂/交替位置）；插入模型项目、DimXpert；中心符号线/几何公差/表面粗糙度/自动零件序号；材料明细表 BOM、孔表、修订表、焊件切割清单；DrawCompare 比对 | `pipeline/drafting.py`（GB A3）；本项目直接 ezdxf 生成 5 张 A1 + 展开图 |
| 绘图标准 | 文件属性→绘图标准：自动插入中心标记/中心线/零件序号/尺寸 | 出图前设定 GB 标准 |

## 4. 自动化 API（COM，官方 API Support + API Help）

官方定位：SOLIDWORKS API 是面向 SOLIDWORKS Design 的 **COM 编程接口**，含数百个函数，可由 VB/VBA/VB.NET/C++/C# 及 SOLIDWORKS 宏调用；Python 通过 `win32com.client`（本项目 `sw_conn.py` 用 `GetActiveObject` / `Dispatch`）等价调用。

官方入口：
- API Help：https://help.solidworks.com （选择版本→API Help）
- API 示例/技巧：https://www.solidworks.com/sw/support/api-support.htm
- 培训：SOLIDWORKS API Fundamentals

### 4.1 本项目已验证的 COM 关键接口

| 接口/方法 | 用途 | 实测结论（踩坑） |
|---|---|---|
| `SldWorks.GetActiveObject` / `Revision` | 附着运行中的 SW | 2023 SP1.0 rev `31.1.0`；VBA 弹窗会阻塞 COM，需自动点确定 |
| `IModelDocExtension.SaveAs` | 抓屏出图 | 窗口若被最小化到 (-25600,-25600)，抓屏仅 1502×763，聚焦框裁偏；**先 `ShowWindow(SW_MAXIMIZE)` 再拍**，得 2032×1194 |
| `ISketchManager.CreateLine` + `Insert3DSketch(True)` | 3D 草图外轮廓 + 内环孔 | 同草图画外轮廓+36 边形孔环 → `InsertPlanarRefSurface()`（带内环成孔）→ `EditRebuild3()` → `FeatureBossThicken` 一次加厚出真实通孔，体积差 0.0 mm³；元件数不变 |
| `CreateCircleByCenterParametersXYZR` | — | **不存在**；`CreateCircle(xc,yc,zc,xp,yp,zp)` 在 3D 草图能建但平面曲面失败；`Create3PointArc` 两弧成圆仍失败 |
| `IPartDoc.ExportToDWG2` | 钣金平板型式/面/环/注解视图导 DXF/DWG | `SheetMetalOptions` 位掩码：bit1 平板几何、bit2 隐藏边、bit3 折弯线、bit4 草图、bit5 合并共面、bit12 包围盒、bit13 装饰螺纹；如 1+4+8=13 导平板+折弯线+草图；仅包围盒=2048；2014 FCS 起 |
| `IDrawingDoc.CreateDrawViewFromModelView3(ModelName, ViewName, LocX, LocY, LocZ)` | 按模型视图建工程图视图 | ViewName 含星号如 `*Front`；Loc 单位米；自动缩放受 `swAutomaticScaling3ViewDrawings` 控制；第一角用 `Create1stAngleViews2`，第三角 `Create3rdAngleViews2` |
| `IDrawingDoc.InsertModelAnnotations3` | 带出模型尺寸/注解 | `pipeline/drafting.py` 实测仅 `Types=65535`（全部注解位）能带出尺寸，传 1/7/127 子集全空 |
| `IView.Position` | 工程图视图平移 | 必须 `VARIANT(VT_ARRAY|VT_R8)` 赋值，直接传 tuple 会把 x 丢成 0 |
| `IModelDocExtension.CreateMassProperty2` | 质量/体积/质心 | 密度 7850 kg/m³；验收比对理论下料清单 |
| `IModelDoc2.ShowNamedView2` / `IModelView.RotateAboutCenter` / `ZoomByFactor` / `TranslateBy` | 取景出效果图 | 标定公式：Right 视图 `tx=(15000-zc)*zf/139560` |
| `IModelDoc2.GetTitle`（属性） / `SldWorks.CloseDoc` | 关闭文档 | `GetTitle` 是属性不是方法；关闭后删交付目录 `~$` 锁文件 |

### 4.2 官方工程图/钣金要点（后续出图可迁移）

- 工程图与模型**相互关联**：零件/装配体改动 → 工程图随之更新；剖面视图由现有视图派生。
- 钣金工程图**自动生成平板型式**，带折弯注释；可不经工程图，直接 `ExportToDWG2(..., swExportToDWG_ExportSheetMetal, ...)` 导 *.dxf 供激光下料。
- 焊件「详细切割清单」可整合多个切割清单到一个装配体 BOM（2022 起），适合本项目杆件/节点板下料自动化。
- 2022 几何形位公差「指示器」界面更规范；预定义视图支持钣金平展模式与折弯线可见性切换。

来源索引：
- https://www.solidworks.com/products （全产品线）
- https://www.solidworks.com/product/solidworks-design （Design 功能与分级）
- https://www.solidworks.com/sw/support/api-support.htm （API Support）
- https://help.solidworks.com/2027/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IPartDoc~ExportToDWG2.html
- https://help.solidworks.com/2027/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IDrawingDoc~CreateDrawViewFromModelView3.html
- https://help.solidworks.com/2013/chinese-simplified/Solidworks/sldworks/c_machine_desing_tools_overview.htm （机械设计工具概述）
- https://help.solidworks.com/2015/Chinese-simplified/SolidWorks/Sldworks/c_Weldments_Overview.htm （焊件）
- https://help.solidworks.com/2012/Chinese-simplified/SolidWorks/Sldworks/Creating_Drawings_of_Sheet_Metal_Parts.htm （钣金工程图）
- https://help.solidworks.com/2017/chinese/Solidworks/sldworks/c_drawings_overview.htm （工程图概要）
- https://help.solidworks.com/2026/turkish/SolidWorks/Sldworks/c_solidworks_api.htm （API 定义）
- https://discover.solidworks.com/zh-hans/completion-of-the-intelligent-process-solidworks-2022 （2022 工程图新功能）
