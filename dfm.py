# -*- coding: utf-8 -*-
"""防 NG 设计参数计算器（DFM）：纯确定性规则，只提示不改模型。

思路来源：yaohuihu2222/quanzhou-cnc-dfm-skill 的「防 NG 设计规则库 + 参数计算器」。
数据来自 rules/sop_rules.json 的 dfm_rules；所有阈值仅作入门提示，须按工艺/标准原文复核。
"""
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))


def _doc():
    with open(os.path.join(ROOT, "rules", "sop_rules.json"), "r", encoding="utf-8") as f:
        import json
        return json.load(f)


def _num(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
        return v if v == v else None  # 排除 NaN
    except (TypeError, ValueError):
        return None


def _compare(a, op, b):
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b}.get(op, False)


def check_params(params):
    """输入参数字典，逐条按 dfm_rules 判定；返回 items + 汇总。缺项标 skip，不臆断。"""
    if not isinstance(params, dict):
        return {"error": "params 必须是对象"}
    data = (_doc().get("dfm_rules") or {})
    items = []
    for r in data.get("rules", []):
        val = _num(params.get(r["param"]))
        if val is None:
            items.append({"id": r["id"], "name": r["name"], "param": r["param"],
                          "status": "skip", "msg": "未提供参数 %s" % r["param"], "rule": r["rule"]})
            continue
        thr = float(r["threshold"])
        ok = _compare(val, r["op"], thr)
        items.append({
            "id": r["id"], "name": r["name"], "param": r["param"], "value": val,
            "threshold": thr, "op": r["op"], "unit": r.get("unit", "mm"),
            "status": "pass" if ok else "ng",
            "msg": "合格" if ok else r["msg"], "rule": r["rule"],
        })
    # 相对比例规则：如孔边距 ≥ 1.2×孔径
    for r in data.get("relative_rules", []):
        vals = [_num(params.get(k)) for k in r["params"]]
        if any(v is None or v <= 0 for v in vals):
            items.append({"id": r["id"], "name": r["name"], "status": "skip",
                          "msg": "缺参数 %s" % "/".join(r["params"]), "rule": r["rule"]})
            continue
        ok = vals[0] >= r["ratio"] * vals[1]
        items.append({
            "id": r["id"], "name": r["name"], "status": "pass" if ok else "ng",
            "msg": "合格" if ok else "%s（%.3g vs ≥%.3g）" % (r["msg"], vals[0], r["ratio"] * vals[1]),
            "rule": r["rule"],
        })
    cnt = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "ng", "skip")}
    overall = "ng" if cnt["ng"] else ("partial" if cnt["skip"] else "pass")
    return {"overall": overall, "count": cnt, "items": items,
            "note": data.get("note", ""), "disclaimer": "提示值仅作入门参考，须按实际工艺与标准原文复核"}


def gdt_catalog():
    """返回 GD&T 几何公差提示目录，供面板/建议卡引用。"""
    g = _doc().get("gdt_checks") or {}
    return {
        "standard": g.get("standard", ""),
        "symbols": g.get("symbols", []),
        "datum_rules": g.get("datum_rules", []),
        "drawing_prompt": g.get("drawing_prompt", ""),
        "note": g.get("note", ""),
    }


def render_md(rep):
    if "error" in rep:
        return "参数错误：%s\n" % rep["error"]
    c = rep["count"]
    lines = ["# 防 NG 设计参数体检", "",
             "结论：**%s**　|　合格 %d · NG %d · 未评 %d" % (
                 {"pass": "全部合格", "ng": "存在 NG 风险", "partial": "部分参数未评"}[rep["overall"]],
                 c["pass"], c["ng"], c["skip"]), "",
             "| 编号 | 检查项 | 状态 | 说明 | 规则 |", "|---|---|---|---|---|"]
    label = {"pass": "合格", "ng": "NG", "skip": "未评"}
    for i in rep["items"]:
        lines.append("| %s | %s | %s | %s | %s |" % (
            i["id"], i["name"], label[i["status"]], i["msg"].replace("|", "／"), i["rule"]))
    lines += ["", "> %s" % rep.get("disclaimer", "")]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    import json
    sample = {"wall_mm": 1.2, "edge_dist_mm": 8, "hole_pitch_mm": 20, "fillet_r_mm": 0.4, "hole_d_mm": 6}
    print(render_md(check_params(sample)))
