# 归档与示例目录索引

仓库根目录只保留核心框架与工程配置。一次性脚本、客户项目链路和历史实测报告按下表归档，**不是当前推荐入口**；如需复现历史实验，请按对应目录内脚本说明执行。

| 目录 | 内容 | 说明 |
|---|---|---|
| `examples/grain_silo/` | V2.6–V3.0 粮仓客户项目的建模、图纸、验收与效果图脚本（22 个） | 客户项目实例，仅作参考；脚本间 `import gen_silo_vXX_docs` 依赖同目录，需在该目录下运行；依赖 SolidWorks COM |
| `archive/scripts/` | V3.8–V4.1 一次性实测驱动脚本（4 个） | 历史数据复现用，不保证跨版本兼容 |
| `archive/reports/` | V3.5–V4.1 实测报告与设计说明（12 份） | 历史版本证据，最新状态以根目录 `README.md`、`CHANGELOG.md` 与 `docs/EVIDENCE.md` 为准 |
| （根目录）`sample_state.json` | 会话样例状态 | 3 个测试模块的基线夹具，保留在根目录 |

历史版本的逐条变更记录保留在 `CHANGELOG.md`；当前有效证据索引见 `docs/EVIDENCE.md`。
