# 粮仓客户项目示例（历史交付链路）

本目录是 V2.6–V3.0 真实客户项目的脚本存档，**不是框架的推荐上手路径**。快速上手请回根目录 `README.md`。

## 目录内容

- `build_grain_silo.py` / `build_silo_bolted.py`：SolidWorks COM 建模（多实体单零件、节点板通孔）。
- `gen_silo_v26_docs.py` … `gen_silo_v30_docs.py`：各版本重量表、切割清单、工程图与文档生成。
- `_verify_silo*.py`：对应版本只读验收（体积/面数/节点板通孔核对）。
- `_finalize_v2*_images.py`、`_render_dxf_v28.py`、`_shots_v2*.py`：效果图与取景收尾。
- `build_gb_pants.py` / `build_gb_square_round.py`：国标件构建示例。

## 运行前提

- Windows + SOLIDWORKS 2023（COM 在线）
- Python 3.11+，依赖见根 `requirements.txt`
- 脚本之间有 `import gen_silo_vXX_docs` 同目录依赖，请**先进入本目录再运行**（`cd examples/grain_silo && python _verify_silo_v30.py <SLDPRT>`）
- 产物写至用户指定的交付目录，不覆盖源文件

本目录不含客户原始图纸或商业敏感数据，仅保留脱敏后的自动化脚本。
