# 机械制图与 SOLIDWORKS 自动化知识库

> 建库：2026-12-25。联网学习国标（GB/T 制图标准）与 SOLIDWORKS 官网功能/API，结合本项目 V2.5→V3.0 实测经验固化。以后每接机械出图任务，先查本库再动手。

## 目录

| 文件 | 内容 | 何时查 |
|---|---|---|
| `01_机械制图国标.md` | 图幅/比例/字体/投影/图线/尺寸注法/公差配合/形位公差/表面粗糙度/螺纹/焊缝符号、五类高频错误 | 出图定标准、标注、审图 |
| `02_SOLIDWORKS官网功能与API.md` | 官网产品线、Design 分级、机械设计功能、COM API 关键接口与实测踩坑、官方入口 | 建模选型、写自动化脚本、排障 |
| `03_出图规范与自查清单.md` | 出图前/中/后门禁、历次固化经验、快速调用命令 | 每张图交付前逐条过 |
| `kb.json` | 30 条结构化知识卡片（id/分类/标准号/关键词/要点/来源） | 程序检索的数据源 |
| `kb_search.py` | 确定性检索脚本 | 关键词/标准号/分类查询 |

## 检索用法

```bash
cd /d D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot
python knowledge/kb_search.py 焊缝
python knowledge/kb_search.py --standard "GB/T 324"
python knowledge/kb_search.py --cat 国标
python knowledge/kb_search.py --cat 实测经验
python knowledge/kb_search.py --list
python knowledge/kb_search.py 孔 --json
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
