# -*- coding: utf-8 -*-
"""防 NG 设计参数计算器（DFM）：纯确定性规则，只提示不改模型。

思路来源：yaohuihu2222/quanzhou-cnc-dfm-skill 的「防 NG 设计规则库 + 参数计算器」。
数据来自 rules/sop_rules.json 的 dfm_rules；所有阈值仅作入门提示，须按工艺/标准原文复核。
"""
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in __import__("sys").path:
    __import__("sys").path.insert(0, ROOT)
import risk as risk_mod  # noqa: E402  V3.1 统一风险分（与 runner/图纸体检同一套权重）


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


def _process_items(params, data):
    """钣金/焊件工艺规则：只当调用方传了相关参数才评估（不影响原有 DFM 参数集）。"""
    items = []
    for group in ("sheet_metal", "weldment"):
        for r in ((data.get("process_rules") or {}).get(group) or []):
            keys = r.get("params") or []
            if not any(k in params for k in keys):
                continue
            vals = {k: _num(params.get(k)) for k in keys}
            missing = [k for k in keys if vals[k] is None or vals[k] <= 0]
            if missing:
                items.append({"id": r["id"], "name": r["name"], "status": "skip",
                              "msg": "缺参数 %s" % "/".join(missing), "rule": r.get("rule")})
                continue
            if r.get("check") == "ratio":
                a, b = vals[keys[0]], vals[keys[1]]
                need = float(r.get("ratio", 1.0)) * b
                ok = a >= need - 1e-9
                msg = ("合格（%.3g ≥ %.3g）" % (a, need)) if ok else ("%s（当前 %.3g < 需 %.3g）" % (r.get("msg", ""), a, need))
            else:
                t, rr = vals.get("thickness_mm"), vals.get("bend_r_mm")
                target = [k for k in keys if k not in ("thickness_mm", "bend_r_mm")][0]
                mult = 4.0 if target.startswith("slot") else 2.5
                need = mult * t + rr
                ok = vals[target] >= need - 1e-9
                msg = ("合格（%.3g ≥ %.3g）" % (vals[target], need)) if ok else ("%s（当前 %.3g < 需 %.3g）" % (r.get("msg", ""), vals[target], need))
            items.append({"id": r["id"], "name": r["name"], "status": "pass" if ok else "ng", "msg": msg, "rule": r.get("rule")})
    return items


def check_params(params):
    """输入参数字典，逐条按 dfm_rules 判定；返回 items + 汇总。缺项标 skip，不臆断。"""
    if not isinstance(params, dict):
        rk = risk_mod.score()
        rk["status"] = "needs_input"   # 入参错误 = 缺信息，不代表体检通过
        return {"error": "params 必须是对象", "status": "needs_input", "risk": rk}
    full = _doc()
    data = (full.get("dfm_rules") or {})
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
    # 钣金/焊件工艺规则（传了相关参数才评估，不影响旧参数集）
    items += _process_items(params, full)
    cnt = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "ng", "skip")}
    overall = "ng" if cnt["ng"] else ("partial" if cnt["skip"] else "pass")
    # V3.1 统一状态词表 + 0–100 风险分：pass→ok；NG / 缺参数需补信息→needs_input（NG 每 10 分，不阻断交付）
    rk = risk_mod.score(dfm={"count": cnt})
    status = "ok" if overall == "pass" else ("failed" if rk["blocking"] else "needs_input")
    rk["status"] = status
    return {"overall": overall, "status": status, "risk": rk, "count": cnt, "items": items,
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
                 c["pass"], c["ng"], c["skip"])]
    rk = rep.get("risk")
    if rk:
        lines.append("交付状态：%s　|　风险分：%d/100（%s）%s" % (
            rep.get("status", rk.get("status")), rk.get("score", 0),
            risk_mod.LEVEL_CN.get(rk.get("level"), rk.get("level") or "-"),
            "　｜阻断交付" if rk.get("blocking") else ""))
    lines += ["",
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
