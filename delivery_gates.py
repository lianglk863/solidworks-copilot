# -*- coding: utf-8 -*-
"""交付门禁（8 delivery gates）：把 C-01 12 项自检归组为出门前的 8 道硬性检查门。

思路来源：redstonedust/dsh-solidworks-copilot 的「8 个交付门禁 + 模板 + 勾证据」。
本地化原则：
- 纯确定性规则，不依赖大模型、不依赖 SolidWorks；
- 每道门 = 判据 + 证据来源 + 关联规则号，逐门给 pass / warn / manual / fail；
- 能用交图体检报告自动判定的门自动判定，其余如实标 manual（需人工在 SW 内核对），绝不编造通过。
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))

# 8 道门禁，与 C-01 12 项自检、rules 编号一一对应；auto 表示可由体检报告自动判据
GATES = [
    {"id": "G1", "title": "所有草图完全定义", "criterion": "无欠定义(blue)/过定义(red)草图",
     "evidence": "状态采集 active_sketch.status / under_sketches", "rule": "S-04", "auto": "state"},
    {"id": "G2", "title": "无重建错误图标", "criterion": "特征树无红叉/黄叹号、无重建失败",
     "evidence": "SW 特征树目视 + 重建(Ctrl+Q)", "rule": "C-01", "auto": None},
    {"id": "G3", "title": "特征树命名清晰", "criterion": "关键特征已按用途重命名，非默认「拉伸1」堆叠",
     "evidence": "状态采集 features[].name", "rule": "F-03", "auto": "state"},
    {"id": "G4", "title": "材料 + 密度 + 质量核对", "criterion": "材料牌号与密度已设，质量/重心核对过",
     "evidence": "状态采集 mass / material + 质量属性对话框", "rule": "C-01", "auto": "state"},
    {"id": "G5", "title": "干涉检查通过", "criterion": "装配无红色干涉体积",
     "evidence": "评估→干涉检查；状态采集 assembly_check.interference", "rule": "A-04", "auto": "state"},
    {"id": "G6", "title": "视图数与方向、图框比例正确", "criterion": "视图够表达形状，第一角投影，比例与图框一致",
     "evidence": "图纸目视 + 标题栏", "rule": "D-01/D-06", "auto": None},
    {"id": "G7", "title": "尺寸/公差/形位/粗糙度齐全", "criterion": "无漏标错标，公差/形位(GDT)/粗糙度写全",
     "evidence": "交图体检 missing/mismatch + 12 项清单第 9 项", "rule": "D-03/D-05", "auto": "check"},
    {"id": "G8", "title": "导出后标注值回读核对", "criterion": "PDF/DXF 导出后回读文本层与模型真值一致",
     "evidence": "交图体检 source_format 与 missing/mismatch", "rule": "C-01/D-03", "auto": "check"},
]


def _check_driven(gate, check_report):
    """由交图体检报告自动判定的门。"""
    rep = check_report or {}
    missing = rep.get("missing") or []
    mismatch = rep.get("mismatch") or []
    cl = rep.get("checklist") or []
    if gate["id"] == "G7":
        if missing or mismatch:
            return "fail", "检出漏标 %d、错标 %d" % (len(missing), len(mismatch))
        row9 = next((r for r in cl if r.get("no") == 9), None)
        if row9 and row9.get("status") == "manual":
            return "warn", "尺寸标注比对通过；公差/形位/粗糙度需人工确认"
        return "pass", "尺寸比对无漏标错标"
    if gate["id"] == "G8":
        fmt = rep.get("source_format")
        if not fmt or fmt == "unknown":
            return "manual", "尚未做导出回读体检"
        if missing or mismatch:
            return "fail", "%s 回读发现漏标 %d、错标 %d" % (fmt.upper(), len(missing), len(mismatch))
        return "pass", "%s 回读与真值一致" % fmt.upper()
    return "manual", "无自动判据"


def _state_driven(gate, state):
    """由状态采集自动判定的门；数据缺失时如实 manual。"""
    st = state or {}
    if gate["id"] == "G1":
        sk = st.get("active_sketch")
        under = st.get("under_sketches") or []
        if sk and sk.get("status") in ("under", "over"):
            return "fail", "当前草图 %s（%s）" % (sk.get("status"), sk.get("status_raw"))
        if under:
            return "warn", "存在 %d 个欠定义草图" % len(under)
        if sk and sk.get("status") == "fully":
            return "pass", "当前草图完全定义"
        return "manual", "未在草图编辑；请逐张核对草图约束状态"
    if gate["id"] == "G3":
        feats = st.get("features") or []
        if not feats:
            return "manual", "未采集到特征树"
        generic = [f.get("name") for f in feats if (f.get("name") or "").endswith(("1", "2"))
                   and any(k in (f.get("name") or "") for k in ("拉伸", "切除", "Extrude", "Cut"))]
        if generic:
            return "warn", "仍有默认命名特征：%s" % "、".join(generic[:3])
        return "pass", "特征命名无默认占位"
    if gate["id"] == "G4":
        mass = st.get("mass") or {}
        mat = st.get("material")
        if mass.get("mass_kg") is not None and mat:
            return "pass", "材料 %s · 质量 %.4f kg（仍需核对密度与重心）" % (mat, mass["mass_kg"])
        if mass.get("mass_kg") is not None or mat:
            return "warn", "材料或质量仅设置其一：material=%s, mass=%s" % (mat, mass.get("mass_kg"))
        return "manual", "未采集材料/质量，请在 SW 质量属性核对"
    if gate["id"] == "G5":
        chk = st.get("assembly_check") or {}
        if chk.get("interference"):
            return "fail", "干涉：%s" % chk["interference"]
        if "interference" in chk and not chk["interference"]:
            return "pass", "干涉检查无红色"
        return "manual", "非装配体或未做干涉检查"
    return "manual", "无自动判据"


def evaluate(state=None, check_report=None):
    """逐门评估，返回 8 道门禁结果与汇总（不修改入参、不写文件）。"""
    items = []
    for g in GATES:
        auto = g["auto"]
        if auto == "check" and check_report:
            status, evidence = _check_driven(g, check_report)
        elif auto == "state" and state:
            status, evidence = _state_driven(g, state)
        else:
            status, evidence = "manual", g["evidence"]
        items.append({
            "id": g["id"], "title": g["title"], "rule": g["rule"],
            "criterion": g["criterion"], "evidence": evidence, "status": status,
            "auto": bool(auto and ((auto == "check" and check_report) or (auto == "state" and state))),
        })
    cnt = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "warn", "fail", "manual")}
    if cnt["fail"]:
        overall = "fail"
    elif cnt["warn"]:
        overall = "warn"
    elif cnt["manual"]:
        overall = "manual"
    else:
        overall = "pass"
    return {"overall": overall, "status": "ok" if overall == "pass" else ("failed" if overall == "fail" else "needs_input"),
            "total": len(items), "count": cnt, "gates": items}


def render_md(rep):
    label = {"pass": "通过", "warn": "警示", "fail": "不通过", "manual": "需人工"}
    c = rep["count"]
    lines = [
        "# 交付门禁清单（8 道）",
        "",
        "结论：**%s**　|　通过 %d · 警示 %d · 不通过 %d · 需人工 %d" % (
            label[rep["overall"]], c["pass"], c["warn"], c["fail"], c["manual"]),
        "",
        "说明：自动判据仅覆盖可采集项；标「需人工」的门须在 SolidWorks 内目视/重建核对，不自动放行。",
        "",
        "| 门 | 检查项 | 判据 | 状态 | 证据 | 规则 |",
        "|---|---|---|---|---|---|",
    ]
    for g in rep["gates"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            g["id"], g["title"], g["criterion"], label[g["status"]],
            g["evidence"].replace("|", "／"), g["rule"]))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    r = evaluate()
    print(render_md(r))
