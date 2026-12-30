# -*- coding: utf-8 -*-
"""第一梯队硬门槛 2：FreeCAD 原生参数化特征树（V3.6）。

与 V3.5「改参数重跑脚本」的本质区别：
- Spreadsheet::Sheet 别名参数 + 派生公式；
- Sketcher 几何约束（Coincident / Diameter / DistanceX/Y）绑定表达式；
- Part::Extrusion / Part::Cut / Draft 阵列 / Part::FeaturePython 构成可编辑依赖链；
- UndoMode=1 原生事务撤销/重做；输出原生可编辑 .FCStd + STEP + 依赖图 JSON。
"""
import json
import os

try:
    from . import fc_runtime
except ImportError:
    import fc_runtime


def verify_edit_trace(trace):
    """校验参数联动 + undo/redo 是否真实成立，返回 (ok, reasons)。"""
    reasons = []
    base = trace.get("baseline") or {}
    after = trace.get("after_edit") or {}
    undo = trace.get("after_undo") or {}
    redo = trace.get("after_redo") or {}
    if not (base and after and undo and redo):
        return False, ["缺少 edit/undo/redo 快照"]
    for key in ("drum_od", "drum_len", "drum_inner_d", "hoop_pitch",
                "hole_rows", "ring_radius", "volume_mm3", "faces"):
        if base.get(key) == after.get(key):
            reasons.append("参数联动未生效: %s" % key)
        if base.get(key) != undo.get(key):
            reasons.append("undo 未还原: %s (%s != %s)" % (key, undo.get(key), base.get(key)))
        if after.get(key) != redo.get(key):
            reasons.append("redo 未恢复: %s (%s != %s)" % (key, redo.get(key), after.get(key)))
    return (len(reasons) == 0), reasons


def build_param_tree(spec=None, out_dir=None, verify=True):
    """spec = {params:{...}, edit:{...}, name:'...'}；无 SolidWorks 依赖。"""
    spec = spec or {}
    out_dir = out_dir or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    payload = {
        "params": spec.get("params") or {},
        "edit": spec.get("edit") or {},
        "name": spec.get("name") or "fc_param_drum",
        "out_dir": out_dir,
    }
    r = fc_runtime.run_worker("param", payload, timeout=600)
    if not r.get("ok"):
        return r
    tree = r.get("tree") or {}
    ed = dict(tree.get("edit_trace") or {})
    if tree.get("baseline"):
        ed["baseline"] = tree["baseline"]
    linked, reasons = verify_edit_trace(ed)
    r["parametric"] = {
        "ok": linked and tree.get("expression_count", 0) > 0 and tree.get("undo_mode") == 1,
        "reasons": reasons,
        "expression_count": tree.get("expression_count", 0),
        "constraint_count": tree.get("constraint_count", 0),
        "sketch_count": tree.get("sketch_count", 0),
        "object_count": tree.get("object_count", 0),
        "undo_mode": tree.get("undo_mode"),
        "undo_redo_verified": bool(ed.get("after_undo")),
    }
    if not r["parametric"]["ok"] and spec.get("edit"):
        r["ok"] = False
        r["status"] = "failed"
        r["code"] = "PARAM_LINK_FAILED"
        r["text"] = "参数联动/undo-redo 门禁未通过：%s" % "; ".join(reasons)
        return r
    if verify:
        try:
            try:
                from . import step_verify
            except ImportError:
                import step_verify
            v = step_verify.verify(r["step"])
            ins = v.get("inspection") or {}
            counts = ins.get("counts") or {}
            r["step_verify"] = {"ok": bool(v.get("ok")), "status": v.get("status"),
                                "valid": ins.get("valid"), "solids": counts.get("solid"),
                                "shells": counts.get("shell"), "bbox_mm": ins.get("bbox_size_mm"),
                                "backend": v.get("backend")}
            if not v.get("ok"):
                r["ok"] = False
                r["status"] = "failed"
                r["text"] = "STEP 独立复测失败：%s" % v.get("text", "")
        except Exception as e:
            r["step_verify"] = {"ok": False, "error": repr(e)}
            r["ok"] = False
            r["status"] = "failed"
            r["code"] = "STEP_VERIFY_EXCEPTION"
            r["text"] = "STEP 独立复测异常：%r" % (e,)
    r["backend"] = "FreeCAD %s / OCCT headless (no SolidWorks)" % (r.get("runtime", {}).get("version") or "?")
    base = tree.get("baseline") or {}
    summary = ("参数化特征树完成：%d 对象 / %d 草图 / %d 约束 / %d 表达式，"
               "UndoMode=%d；基线 筛筒 φ%.0f×%.0f、%d 实体；%s") % (
        r["parametric"]["object_count"], r["parametric"]["sketch_count"],
        r["parametric"]["constraint_count"], r["parametric"]["expression_count"],
        r["parametric"]["undo_mode"], base.get("drum_od", 0), base.get("drum_len", 0),
        base.get("solids", 0),
        ("参数联动与 undo/redo 实测通过" if r["parametric"]["undo_redo_verified"] else "未执行编辑回退实测"))
    # V4.1.1：失败时必须保留失败原因（此前无条件覆盖 text，把 STEP 复测失败伪装成成功文案）
    if r["ok"]:
        r["text"] = summary
    else:
        r["text"] = "%s；%s" % (r.get("text") or "失败", summary)
    return r


if __name__ == "__main__":
    import sys
    p = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    o = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "_fc_param_out")
    print(json.dumps(build_param_tree(p, o), ensure_ascii=False, indent=2))
