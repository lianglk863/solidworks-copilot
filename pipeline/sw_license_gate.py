# -*- coding: utf-8 -*-
"""V4.1 商用许可与授权门禁总表（什么禁止商用、必须获得授权、替代路径）。

设计原则：
- fail-closed：未在白名单显式允许商用的模型/求解器，commercial_use=True 一律拒绝并返回授权路径；
- 不绕过任何商业许可：安装 ≠ 已加载 ≠ 有许可；本模块只做判定与门禁，不破解、不代激活；
- 与 gen_adapter.UPSTREAM_MODELS 的 CC-BY-NC 门禁一致，并扩展到 SW 商业插件。
"""
from __future__ import annotations

from pipeline import gen_adapter

# 开源可商用依赖（仅列出与本系统直接相关者，条件型许可标注义务）
OPEN_COMMERCIAL_OK = [
    {"name": "solidworks-copilot 自有代码", "license": "MIT",
     "obligation": "保留版权与许可声明；无担保"},
    {"name": "build123d", "license": "Apache-2.0", "obligation": "保留 NOTICE"},
    {"name": "OCP / OpenCascade", "license": "LGPL-2.1+",
     "obligation": "动态链接、保留许可与源码获取途径；静态链接需提供目标文件重链接能力"},
    {"name": "FreeCAD", "license": "LGPL-2.1+", "obligation": "同上；不修改其 LGPL 库时可正常商用分发"},
    {"name": "OpenCV / ezdxf / Shapely / numpy / PyYAML / Flask / reportlab / pypdf",
     "license": "Apache-2.0 / MIT / BSD 类", "obligation": "保留许可声明"},
    {"name": "Qwen2.5-VL 3B（本地 ollama 视觉复核）", "license": "Apache-2.0",
     "obligation": "权重不随仓库分发；遵循模型卡与 Qwen 许可；仅作辅助复核不自动放行"},
    {"name": "Three.js / moondream（已弃用默认后端）", "license": "MIT / Apache-2.0",
     "obligation": "保留许可声明"},
]

# 禁止商用或必须另行获得授权的项目
LICENSE_REGISTRY = [
    {"id": "cad_recode", "category": "model_weights",
     "name": "CAD-Recode v1.5（权重/代码/数据集）", "license": "CC-BY-NC-4.0",
     "commercial_allowed": False,
     "authorization": "向 filaPro/cad-recode 版权方取得商业授权，或替换为可商用权重/自训模型",
     "alternative": "pipeline/b123d_route.py（通用 LLM 写 build123d + AST 白名单 + OCP 编译）"},
    {"id": "unicad_mllm", "category": "model_weights",
     "name": "UniCAD-MLLM", "license": "UNVERIFIED（论文承诺开源，商用许可未核验）",
     "commercial_allowed": False,
     "authorization": "取得版权方书面商用许可并核验权重许可后再登记",
     "alternative": "b123d_code_route"},
    {"id": "vggt_cad", "category": "model_weights",
     "name": "VGGT-CAD", "license": "UNVERIFIED（代码/权重仓库与许可均未确认）",
     "commercial_allowed": False,
     "authorization": "确认公开发布与商用许可后另行评估",
     "alternative": "b123d_code_route"},
    {"id": "vggt_1b_weights", "category": "model_weights",
     "name": "VGGT-1B 原始权重", "license": "非商用（代码与权重分离）",
     "commercial_allowed": False,
     "authorization": "改用 Meta 另授权发布的 VGGT-1B-Commercial 权重并签署相应协议",
     "alternative": "b123d_code_route / 自训几何模型"},
    {"id": "qwen2_1_5b_base", "category": "model_weights",
     "name": "Qwen2-1.5B（CAD-Recode 基座）", "license": "随上游 Qwen 许可（未内嵌）",
     "commercial_allowed": False,
     "authorization": "按 Qwen 商用条款单独核验并获取许可",
     "alternative": "不依赖该基座的 b123d_code_route"},
    {"id": "addin.simulation", "category": "commercial_cad_plugin",
     "name": "SOLIDWORKS Simulation（静力/热/疲劳求解器）", "license": "Dassault Systèmes 商业插件许可",
     "commercial_allowed": False,
     "authorization": "从 Dassault Systèmes / 授权经销商购买 Simulation 许可并激活本机许可证",
     "alternative": "离线开源 FEA（如 CalculiX，需另行集成与工程验证）"},
    {"id": "addin.motion", "category": "commercial_cad_plugin",
     "name": "SOLIDWORKS Motion（运动算例求解器）", "license": "商业插件许可",
     "commercial_allowed": False,
     "authorization": "购买 Motion 许可并激活",
     "alternative": "FreeCAD 侧确定性运动学（仅运动学，不含动力学求解）"},
    {"id": "addin.flow_simulation", "category": "commercial_cad_plugin",
     "name": "SOLIDWORKS Flow Simulation", "license": "商业插件许可",
     "commercial_allowed": False,
     "authorization": "购买 Flow Simulation 许可并激活",
     "alternative": "开源 CFD（如 OpenFOAM，需另行集成与验证）"},
    {"id": "addin.plastics", "category": "commercial_cad_plugin",
     "name": "SOLIDWORKS Plastics", "license": "商业插件许可",
     "commercial_allowed": False,
     "authorization": "购买 Plastics 许可并激活",
     "alternative": "暂无等价开源替代，需外部授权"},
    {"id": "solidworks_host", "category": "commercial_cad_plugin",
     "name": "SOLIDWORKS 2023 本体（COM 自动化宿主）", "license": "Dassault Systèmes 商业软件",
     "commercial_allowed": False,
     "authorization": "合法购买/订阅 SOLIDWORKS 许可；自动化调用不免除宿主许可义务",
     "alternative": "FreeCAD / OCP 无头路线（不产出原生 SLDPRT/SLDDRW）"},
    {"id": "rockandsalt_reference", "category": "reference_only",
     "name": "rockandsalt/solidworks_mcp", "license": "AGPL-3.0",
     "commercial_allowed": False,
     "authorization": "仅参考能力边界，未复制任何代码；若直接集成须满足 AGPL-3.0 源码披露义务或获取商业授权",
     "alternative": "保持只借思路、不复制代码"},
]


def get_entry(item_id):
    for e in LICENSE_REGISTRY:
        if e["id"] == item_id:
            return e
    # 同步 gen_adapter 模型目录
    meta = gen_adapter.license_info(item_id) if hasattr(gen_adapter, "license_info") else None
    if meta:
        return {"id": item_id, "category": "model_weights", "name": meta.get("name", item_id),
                "license": meta.get("license_spdx"),
                "commercial_allowed": bool(meta.get("commercial_use_allowed")),
                "authorization": meta.get("commercial_block_reason"),
                "alternative": "b123d_code_route"}
    return None


def check_commercial_use(item_id, commercial_use=True):
    """统一商用许可门禁：commercial_use=True 且非显式允许 → LICENSE_REQUIRED / UPSTREAM_LICENSE_BLOCKED。"""
    entry = get_entry(item_id)
    if entry is None:
        return {"ok": False, "status": "needs_input", "code": "LICENSE_UNKNOWN",
                "detail": "未登记的许可对象，fail-closed 按禁止商用处理", "id": item_id,
                "authorization": "先完成许可核验并登记后再申请商用放行"}
    if not commercial_use or entry["commercial_allowed"]:
        return {"ok": True, "status": "ok", "code": "LICENSE_OK", "id": item_id,
                "license": entry["license"], "commercial_use": bool(commercial_use)}
    code = "UPSTREAM_LICENSE_BLOCKED" if entry["category"] == "model_weights" else "LICENSE_REQUIRED"
    return {"ok": False, "status": "blocked", "code": code, "id": item_id,
            "name": entry["name"], "license": entry["license"],
            "detail": "禁止商用或须先取得授权：%s" % entry["authorization"],
            "authorization": entry["authorization"], "alternative": entry["alternative"],
            "auto_release_allowed": False}


def audit():
    """输出完整许可清单与门禁摘要（交付文档直接引用）。"""
    return {
        "ok": True,
        "open_commercial_ok": OPEN_COMMERCIAL_OK,
        "restricted": LICENSE_REGISTRY,
        "summary": {
            "restricted_total": len(LICENSE_REGISTRY),
            "model_weights_blocked": sum(1 for e in LICENSE_REGISTRY if e["category"] == "model_weights"),
            "commercial_plugin_blocked": sum(1 for e in LICENSE_REGISTRY if e["category"] == "commercial_cad_plugin"),
            "reference_only": sum(1 for e in LICENSE_REGISTRY if e["category"] == "reference_only"),
        },
        "gate_rule": "commercial_use=True 且未在白名单显式允许商用 → fail-closed 拒绝；"
                     "必须取得版权方授权或改用可商用替代路线",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(audit(), ensure_ascii=False, indent=1))
