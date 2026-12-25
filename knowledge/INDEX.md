# 机械制图与 SOLIDWORKS 自动化知识库

> 建库：2026-12-25；**深化 v2.0.0 / v2.1.0 / v2.2.0：2026-12-25**（v2.2.0 扩写高强度螺栓摩擦型连接）。联网学习国标（GB/T 制图标准、GB 50017/50661/50205/55006）与 SOLIDWORKS 官网功能/2024 API，结合本项目 V2.5→V3.0 实测经验固化。以后每接机械出图任务，先查本库再动手。

## 目录

| 文件 | 内容 | 何时查 |
|---|---|---|
| `01_机械制图国标.md` | 图幅/比例/字体/投影/图线/尺寸注法/公差配合/形位公差/表面粗糙度/螺纹/焊缝符号、五类高频错误 | 出图定标准、标注、审图 |
| `02_SOLIDWORKS官网功能与API.md` | 官网产品线、Design 分级、机械设计功能、COM API 关键接口与实测踩坑、官方入口 | 建模选型、写自动化脚本、排障 |
| `03_出图规范与自查清单.md` | 出图前/中/后门禁、历次固化经验、快速调用命令 | 每张图交付前逐条过 |
| `04_公差配合与形位公差.md` | GB/T 1800.1/.2 IT 数值表与基本偏差、13 组优先配合、GB/T 1804 全表、GB/T 4458.5、GB/T 1182-2018 14 特征与 MMR/LMR/RPR、GB/T 131-2006 | 定配合/未注公差/形位/粗糙度 |
| `05_钢结构焊接与表面处理.md` | GB 50017-2017 轴压稳定/长细比/板件宽厚比/11.3 角焊缝构造、受弯与拉弯压弯（6.1/8.1）、焊缝强度计算（11.2 含 βf/长焊缝折减）、**高强度螺栓摩擦型连接（第 8 节 8.1~8.6：11.4.2 单栓/μ/P/孔型系数 k/拉剪直线相关/孔前传力净截面、11.4.3 承压型分界、11.5 孔径孔距构造与动载禁用、GB 50205 6.3 施工验收）**、受拉长细比与交叉支撑、GB 50661/50205/55006 质量等级与验收、普通螺栓、GB/T 13912 镀锌、与 `brace_check.py` 七项对应 | 受力构件/焊接/螺栓/镀锌校核 |
| `06_SOLIDWORKS工程图与自动化进阶.md` | 官网 AI Virtual Companions/Cloud/授权分级；2024 API 精确签名（CreateDrawViewFromModelView3、InsertBomTable4、ExportToDWG2 位掩码、Create3DBoundingBox）+ Python COM 决策表与避坑 | 写 SW 工程图/BOM/展开导出脚本 |
| `07_出图合规检查清单.md` | **28 项**参数门禁（含高强螺栓摩擦型 P22~P28）、图面/结构/DXF 一致性逐条核对、常见拒收项 Top 10、交付前命令 | 每张图逐条过 |
| `kb.json` | **83 条**结构化知识卡片（11 类；id/分类/标准号/关键词/要点/来源），v2.2.0 | 程序检索的数据源 |
| `kb_search.py` | 确定性检索（多词 AND + 相关度排序 + 分类/标准号/文件过滤 + 统计） | 关键词/标准号/分类查询 |
| `preflight.py` | **28 项**确定性出图前合规预检（P1~P8 + P9/P9b/P10~P16 + P17~P21 + P22~P28 高强螺栓摩擦型） | 出图前参数门禁 |

## 检索用法

```bash
cd /d D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot
python knowledge/kb_search.py 焊缝
python knowledge/kb_search.py "焊缝 实线侧"          # 多词 AND + 相关度排序
python knowledge/kb_search.py --standard "GB/T 324"
python knowledge/kb_search.py --cat 公差配合
python knowledge/kb_search.py --file 04_ --json      # 按来源文件过滤
python knowledge/kb_search.py --stats                # 统计分类与条目
python knowledge/kb_search.py --list
python knowledge/preflight.py --demo                 # V3.0 实测参数 8/8 PASS
python knowledge/preflight.py --json "{\"fit_code\":\"H7/g6\",\"slenderness\":65.9,\"member\":\"压件\",\"ra\":6.3}"
```

## 接入出图流程（怎么用起来）

1. **出图前**：按 `03_出图规范与自查清单.md` 第 1 节核对参数；用 `kb_search.py` 查相关标准（如焊缝、配合、螺纹）。
2. **建模/写脚本**：按 `02` 节选 SW 功能与 COM 接口，避开已记录踩坑（加厚重建耗时、3D 草图圆孔失败、窗口未最大化抓屏裁偏、`InsertModelAnnotations3` 仅 65535）。
3. **出图后**：`_render_dxf_v28.py` 审图 0 越界/0 文字问题；按 `03` 节第 3 节逐条核尺寸、焊缝、明细、计算书、效果图。
4. **交付前**：只读验收 `VERIFY_Vx: PASS` + `selftest` + `delivery-no-pseudoblock` 闸门；同步版本/记忆。

与现有规则库的关系：`rules/sop_rules.json`（43 条建模/出图规则 + gdt_checks/dfm_rules/process_rules）是**机器可执行的硬规则**；本知识库是**带国标出处与官网来源的设计依据与经验索引**，二者互补，出图时同时参照。

## 来源（联网核实）

- SOLIDWORKS 官网：https://www.solidworks.com/products 、https://www.solidworks.com/product/solidworks-design 、https://www.solidworks.com/sw/support/api-support.htm
- SOLIDWORKS 官方帮助：https://help.solidworks.com
- 国家标准全文公开系统：https://openstd.samr.gov.cn 、https://std.samr.gov.cn
- 详细逐条出处见 `01`、`02` 末尾「来源索引」。
