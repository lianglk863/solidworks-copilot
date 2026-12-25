# SOLIDWORKS 工程图与自动化 API 进阶（深化篇）

> 深化：2026-12-25。承接 `02_SOLIDWORKS官网功能与API.md`，按 SOLIDWORKS 2024/2027 官方 API Help 核对工程图视图、BOM、钣金导出、焊件切割清单的**精确方法签名与位掩码**，并给出 Python COM 出图决策表。所有签名来自 help.solidworks.com 实抓。

## 1. 官网最新能力与授权分级（solidworks.com/product/solidworks-design 实抓）

- **AI Virtual Companions**：AURA（机械设计）、LEO（知识与经验），提供 assistive / predictive / generative AI 能力用于工程图与装配设计，按 Token 消耗计量。
- **云协同与 3DEXPERIENCE**：CAD-aware 云存储与版本管理、浏览器内 3D 共享与批注（无需额外 viewer）、单一数据源协同；全部 Design 许可含 Cloud Services。
- **工程图**：fast、associative、production-ready，支持 2D 工程图、3D 注释（MBD）与 CAM 对接；CAD Standards and Drawings Checking 在 Professional/Premium 提供。
- **三档能力要点**：Standard（零件/装配/2D 工程图、Toolbox 标准件库）→ Professional（焊件/模具/钣金专用工具、可制造性检查、成本分析、线性静力仿真、运动分析）→ Premium（ECAD-MCAD、线束/管路/钣金展开套料、高级仿真、渲染、增材/3 轴 NC）。
- **对本项目的定位**：本项目走 COM 参数化建模 + ezdxf 直接出 A1 DXF 的路线，不依赖 SW 交互式工程图模块；如需接入 SW 原生工程图/BOM，按第 2~4 节接口执行。

## 2. 工程图视图 API（IDrawingDoc，单位：米）

### 2.1 从模型视图建视图

```csharp
View CreateDrawViewFromModelView3(string ModelName, string ViewName,
                                  double LocX, double LocY, double LocZ)
```
- `ModelName`：模型完整路径，须含 `.sldprt` / `.sldasm`；已打开可用 `IModelDoc2.GetPathName` 获取。
- `ViewName`：必须与模型视图名**完全一致且含前导星号**，标准视图如 `"*Front"`。
- `LocX/LocY/LocZ`：视图中心在图幅上的坐标（米）。
- 视图比例受 `swAutomaticScaling3ViewDrawings` 控制；图幅无视图时会按此设置自动改图纸比例。
- 返回 `IView` 对象；自 SOLIDWORKS 2005 SP2 (rev 13.2) 起可用。

### 2.2 相关视图方法（同接口 See Also 实抓）

| 方法 | 用途 |
|---|---|
| `Create1stAngleViews2` / `Create3rdAngleViews2` | 一次生成第一角 / 第三角标准三视图（**中国默认第一角** → 用 1st） |
| `CreateSectionView` / `CreateSectionViewAt4` | 剖视图 |
| `CreateDetailViewAt3` | 局部放大图 |
| `CreateAuxiliaryViewAt2` | 斜视图/辅助视图 |
| `CreateUnfoldedViewAt3` | 展开视图 |
| `CreateFlatPatternViewFromModelView2` | 钣金平板型式视图 |
| `CreateViewport3` | 视口 |

### 2.3 注释与明细表

- `IDrawingDoc.InsertModelAnnotations3`：把模型尺寸/注释插入工程图；**本项目实测单次上限 65535**（见 `02` 节）。官方示例：「Insert Model Annotations (C#/VB.NET/VBA)」。
- `IModelDocExtension.InsertBomTable4`（SOLIDWORKS 2024 FCS, rev 32，在零件或装配体中插 BOM）：
  ```csharp
  object InsertBomTable4(string TemplateName, int X, int Y, int BomType,
      string ConfigurationName, bool Hidden, int IndentedNumberingType,
      bool DetailedCutList, bool DissolvePartLevelRows)
  ```
  `TemplateName` 为 `.sldbomtbt`（位于 `<安装目录>\lang\<语言>`）；**`ConfigurationName` 不能为空字符串**（空串不会回退到 Default）；BomType 用 `swBomType_e`，缩进编号用 `swNumberingType_e`。
- `IView.InsertBomTable4`（工程图视图内插 BOM，自 2013 rev 21）：
  ```csharp
  BomTableAnnotation InsertBomTable4(bool UseAnchorPoint, double X, double Y,
      int AnchorType, int BomType, string Configuration, string TableTemplate,
      bool Hidden, int IndentedNumberingType, bool DetailedCutList)
  ```
  `BomType = swBomType_TopLevelOnly` 时**不要传 Configuration**，改用 `IBomFeature.GetConfigurations/SetConfigurations`。

## 3. 钣金展开导出 DXF：`IPartDoc.ExportToDWG2`（2024 Help 实抓）

```csharp
bool ExportToDWG2(string FilePath, string ModelName, int Action,
    bool ExportToSingleFile, object Alignment, bool IsXDirFlipped,
    bool IsYDirFlipped, int SheetMetalOptions, object Views)
```

- `Action`：`swExportToDWG_e`（导出钣金 = `swExportToDWG_ExportSheetMetal`；另有导出注解视图/选面选环等）。
- `Alignment`：12 个 double 数组：`[0..2]` 新原点 xyz、`[3..5]` 新 x 方向、`[6..8]` 新 y 方向、`[9..11]` 所选面/环法向；传 12 个 0 = 默认方向。最后 3 项仅 `swExportToDW_ExportSelectedFacesOrLoops` 有效。钣金导出自动约束平板法向对齐 2D 图纸法向。
- `SheetMetalOptions` 位掩码（仅 `Action = ExportSheetMetal` 有效），逐位含义：

| 位 | 值 | 含义 |
|---|---:|---|
| Bit 1 | 1 | 导出平板型式几何 |
| Bit 2 | 2 | 包含隐藏边 |
| Bit 3 | 4 | 导出折弯线 |
| Bit 4 | 8 | 包含草图 |
| Bit 5 | 16 | 合并共面 |
| Bit 6 | 32 | 导出库特征 |
| Bit 7 | 64 | 导出成形工具 |
| Bit 8~11 | — | 保留（0） |
| Bit 12 | 2048 | 导出包围盒 |

组合示例：平板几何 + 折弯线 + 草图 = `1 + 4 + 8 = 13`；仅包围盒 = `2048`。**多实体钣金（多个平板型式特征）须先选中再调用**。本方法取代旧版 `IExportToDWG`。

## 4. 焊件与切割清单

- 焊件结构构件生成后自动归组 `Cut-List-Item` 文件夹（类型 `SUBWELDFOLDER`）；更新切割清单后可生成 3D 包围盒供下料：
  ```csharp
  modDocExt.SelectByID2("Cut-List-Item5", "SUBWELDFOLDER", 0,0,0, false, 0, null, 0);
  modDocExt.Create3DBoundingBox();
  ```
- BOM 明细表 `DetailedCutList = true` 可输出详细切割清单，`DissolvePartLevelRows` 可打散零件级行（仅详细切割清单为 true 时有效）。

## 5. Python COM 出图决策表（结合本项目实测）

| 场景 | 推荐路线 | 依据/避坑 |
|---|---|---|
| 大型焊接钢结构 + 自定义 A1 多张装配/节点/展开图 | **Python COM 建模 + ezdxf 直接绘图**（本项目 V2.4~V3.0 路线） | 完全可控、可按国标写图层/线型/标题栏/明细栏，易做 0 越界/0 文字问题确定性审图 |
| 关联 3D 模型自动投影的三视图/剖视/局部放大 | `Create1stAngleViews2` / `CreateDrawViewFromModelView3` / `CreateDetailViewAt3` + `InsertModelAnnotations3` | 注意视图名含 `*`，单位米，注解数 ≤65535 |
| 装配体/焊件自动生成明细表 | `IView.InsertBomTable4` 或 `IModelDocExtension.InsertBomTable4` | 模板 `.sldbomtbt` 必须与表类型一致；配置名不可空；TopLevelOnly 不传配置 |
| 钣金平板型式下料 DXF | `IPartDoc.ExportToDWG2`，`SheetMetalOptions` 按位组合 | 多平板型式先选中；按位设 1/4/8/16/2048 |
| 需要稳定无人值守的批量出图 | `win32com.client.GetActiveObject("SldWorks.Application")` + `_test/_sw_watch.py` 自动点掉「Microsoft Visual Basic for Applications」弹窗 | COM 会被 VBA 弹窗阻塞；SLDWORKS 窗口须 `ShowWindow(SW_MAXIMIZE)` 否则抓屏分辨率不足导致裁偏 |

### 5.1 本项目已验证的 COM/环境坑（汇总，避免重复踩）

1. `selftest.py` 无 `__main__`，须 `run_selftest(connect_fn=sw_conn.connect)` 才跑真机 COM 项。
2. `sw_conn` 中 `doc.GetTitle` 是**属性**不是方法。
3. SolidWorks 2023 无 `CreateCircleByCenterParametersXYZR`；3D 草图圆孔用「同草图外轮廓 + 36 边形内环 → `InsertPlanarRefSurface` → `FeatureBossThicken`」实建通孔（见 `D:/workbuddy_memory/lessons.md` V3.0 条目）。
4. 关闭文档后须清交付目录 `~$` 锁文件；导出成品哈希在 CloseDoc 前后核对一致。
5. `InsertModelAnnotations3` 单次上限 65535；`CreateDrawViewFromModelView3` 的标准视图名带前导 `*`。

## 来源索引（联网实抓）

- `IDrawingDoc.CreateDrawViewFromModelView3`（含相关视图方法列表）：https://help.solidworks.com/2024/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDrawingDoc~CreateDrawViewFromModelView3.html
- `IPartDoc.ExportToDWG2`（含 12 元素 Alignment 与 SheetMetalOptions 逐位说明）：https://help.solidworks.com/2024/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IPartDoc~ExportToDWG2.html
- `IModelDocExtension.InsertBomTable4`（2024 rev 32）：https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~InsertBomTable4.html
- `IView.InsertBomTable4`（2013 rev 21）：https://help.solidworks.com/2018/English/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IView~InsertBomTable4.html
- 焊件切割清单 3D 包围盒示例：https://help.solidworks.com/2019/English/api/sldworksapi/Create_3D_Bounding_Box_Example_CSharp.htm
- SOLIDWORKS Design 官网产品页（AI Virtual Companions、Cloud、分级）：https://www.solidworks.com/product/solidworks-design
- 官方 API 支持入口：https://www.solidworks.com/sw/support/api-support.htm 、https://help.solidworks.com
