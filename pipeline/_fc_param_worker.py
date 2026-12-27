# -*- coding: utf-8 -*-
"""FreeCAD 无头侧：真参数化特征树构建 + 表达式联动 + 事务 undo/redo 验证。

由 pipeline/fc_runtime.py 在 FreeCAD 自带 Python 中调用，输入/输出均为 JSON 文件。
所有几何基于 FreeCAD 原生对象：Spreadsheet::Sheet（参数与派生表达式）、
Sketcher::SketchObject（几何与尺寸约束）、Part::Extrusion / Part::Cut、
Draft 原生参数化阵列、Part::FeaturePython（参数化冲孔）。
"""
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import FreeCAD as App
import Part
import Sketcher
import Spreadsheet  # noqa: F401
import TechDraw  # noqa: F401
import Draft

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DEFAULTS = {
    "drum_od": 904.0,
    "drum_wall": 6.0,
    "drum_len": 860.0,
    "front_open_d": 800.0,
    "front_flange_d": 1040.0,
    "flange_t": 18.0,
    "bolt_hole_d": 18.0,
    "bolt_pcd": 980.0,
    "bolt_n": 16,
    "hoop_w": 28.0,
    "hoop_t": 10.0,
    "hoop_n": 3,
    "hole_r": 5.0,
    "hole_cols": 16,
    "hole_rows": 3,
    "hole_margin": 45.0,
    "body_z": 930.0,
    "body_y": 0.0,
}

DERIVED = {
    "drum_r": "=drum_od / 2",
    "drum_inner_d": "=drum_od - 2 * drum_wall",
    "drum_inner_r": "=drum_inner_d / 2",
    "front_open_r": "=front_open_d / 2",
    "bolt_r": "=bolt_pcd / 2",
    "hoop_od": "=drum_od + 2 * hoop_t",
    "hoop_id": "=drum_od",
    "flange_bore_d": "=drum_od",
    "hole_span": "=drum_len - 2 * hole_margin",
    "hoop_pitch": "=hole_span / (hoop_n - 1)",
}


from fc_proxy import PerforatedTube, BoltPattern, HoopArray


def _safe_out(path, writer):
    """Edge/FreeCAD 对中文路径偶发静默失败：先落 ASCII 临时文件再搬回。"""
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    if path.isascii():
        writer(path)
    else:
        fd, tmp = tempfile.mkstemp(prefix="fc_export_", suffix=os.path.splitext(path)[1])
        os.close(fd)
        try:
            writer(tmp)
            shutil.move(tmp, path)
        finally:
            if os.path.isfile(tmp):
                os.remove(tmp)


def _circle_sketch(doc, name, dia_expr, dia_value, plane="XZ", z=0.0):
    """默认 XZ 截面（法向 +Y），与滚筒筛筒轴沿 Y 一致；Z 仍为竖直向上。"""
    sk = doc.addObject("Sketcher::SketchObject", name)
    if plane == "XZ":
        sk.Placement = App.Placement(App.Vector(0, 0, z), App.Rotation(App.Vector(1, 0, 0), -90.0))
    elif abs(z) > 1e-9:
        sk.Placement.Base = App.Vector(0, 0, z)
    g = sk.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), dia_value / 2.0), False)
    sk.addConstraint(Sketcher.Constraint("Coincident", g, 3, -1, 1))
    c = sk.addConstraint(Sketcher.Constraint("Diameter", g, dia_value))
    sk.setExpression("Constraints[%d]" % c, dia_expr)
    return sk, (g, c)


def _snap(doc, sh, sk_out, ext_out, ext_in, holes, hoops, flange_cut):
    doc.recompute()
    bb = holes.Shape.BoundBox
    return {
        "drum_od": round(sk_out.Geometry[0].Radius * 2.0, 3),
        "drum_len": round(float(ext_out.LengthFwd.Value), 3),
        "drum_inner_d": round(float(sh.get("drum_inner_d")), 3),
        "hoop_pitch": round(float(sh.get("hoop_pitch")), 3),
        "hole_rows": int(holes.Rows),
        "hole_radius": round(float(holes.HoleRadius.Value), 3),
        "ring_radius": round(float(holes.RingRadius.Value), 3),
        "bbox_mm": [round(bb.XLength, 2), round(bb.YLength, 2), round(bb.ZLength, 2)],
        "volume_mm3": round(holes.Shape.Volume, 2),
        "faces": len(holes.Shape.Faces),
        "solids": len(holes.Shape.Solids),
        "hoop_count": int(hoops.Count),
        "hoop_faces": len(hoops.Shape.Faces),
        "flange_faces": len(flange_cut.Shape.Faces),
    }


def build(payload):
    p = dict(DEFAULTS)
    p.update({k: v for k, v in (payload.get("params") or {}).items() if k in DEFAULTS})
    out_dir = payload.get("out_dir") or tempfile.gettempdir()
    edit = payload.get("edit") or {}
    name = payload.get("name") or "fc_param_drum"
    doc = App.newDocument("fc_param")
    doc.UndoMode = 1  # 启用原生事务撤销/重做

    sh = doc.addObject("Spreadsheet::Sheet", "Params")
    sh.Label = "参数表（改这里驱动全树）"
    row = 1
    aliases = []
    for k in list(DEFAULTS) + list(DERIVED):
        sh.set("A%d" % row, k)
        sh.set("B%d" % row, str(DERIVED[k]) if k in DERIVED else str(p[k]))
        sh.setAlias("B%d" % row, k)
        aliased = "Params." + k
        aliases.append((k, aliased, DERIVED[k] if k in DERIVED else p[k]))
        row += 1
    doc.recompute()

    # 1. 草图与尺寸约束（全部绑定参数表别名）
    sk_out, g_out = _circle_sketch(doc, "Sketch_DrumOuter", "Params.drum_od", p["drum_od"])
    sk_in, _ = _circle_sketch(doc, "Sketch_DrumInner", "Params.drum_inner_d",
                              p["drum_od"] - 2 * p["drum_wall"])
    sk_ho, _ = _circle_sketch(doc, "Sketch_HoopOuter", "Params.hoop_od",
                              p["drum_od"] + 2 * p["hoop_t"])
    sk_hi, _ = _circle_sketch(doc, "Sketch_HoopInner", "Params.hoop_id", p["drum_od"] - 1)
    sk_fo, _ = _circle_sketch(doc, "Sketch_FlangeOuter", "Params.front_flange_d", p["front_flange_d"])
    sk_fi, _ = _circle_sketch(doc, "Sketch_FlangeInner", "Params.flange_bore_d", p["drum_od"])
    sk_bh, _ = _circle_sketch(doc, "Sketch_BoltHole", "Params.bolt_hole_d", p["bolt_hole_d"])
    # 螺栓孔圆心距原点 = bolt_pcd / 2
    c_dx = sk_bh.addConstraint(Sketcher.Constraint("DistanceX", -1, 1, 0, 3, p["bolt_pcd"] / 2.0))
    sk_bh.addConstraint(Sketcher.Constraint("DistanceY", -1, 1, 0, 3, 0.0))
    sk_bh.setExpression("Constraints[%d]" % c_dx, "Params.bolt_r")

    # 2. 特征链
    ext_out = doc.addObject("Part::Extrusion", "DrumOuterBlank")
    ext_out.Base = sk_out; ext_out.DirMode = "Normal"; ext_out.Solid = True
    ext_out.setExpression("LengthFwd", "Params.drum_len")

    ext_in = doc.addObject("Part::Extrusion", "DrumInnerBlank")
    ext_in.Base = sk_in; ext_in.DirMode = "Normal"; ext_in.Solid = True
    ext_in.setExpression("LengthFwd", "Params.drum_len + 4")

    drum = doc.addObject("Part::Cut", "DrumTube")
    drum.Base = ext_out; drum.Tool = ext_in

    holes = doc.addObject("Part::FeaturePython", "DrumPerforation")
    PerforatedTube(holes)
    holes.Label = "错排真实冲孔(参数化)"
    holes.BaseShape = drum
    holes.setExpression("HoleRadius", "Params.hole_r")
    holes.setExpression("RingRadius", "Params.drum_r - 0.5")
    holes.setExpression("Cols", "Params.hole_cols")
    holes.setExpression("Rows", "Params.hole_rows")
    holes.setExpression("Length", "Params.drum_len")
    holes.setExpression("Margin", "Params.hole_margin")

    f_out = doc.addObject("Part::Extrusion", "FlangeOuterBlank")
    f_out.Base = sk_fo; f_out.DirMode = "Normal"; f_out.Solid = True
    f_out.setExpression("LengthFwd", "Params.flange_t")
    f_in = doc.addObject("Part::Extrusion", "FlangeInnerBlank")
    f_in.Base = sk_fi; f_in.DirMode = "Normal"; f_in.Solid = True
    f_in.setExpression("LengthFwd", "Params.flange_t + 4")
    flange = doc.addObject("Part::Cut", "FrontFlange")
    flange.Base = f_out; flange.Tool = f_in

    flange_cut = doc.addObject("Part::FeaturePython", "FlangeWithBoltHoles")
    BoltPattern(flange_cut)
    flange_cut.Label = "法兰螺栓孔阵列(参数化)"
    flange_cut.BaseShape = flange
    flange_cut.setExpression("HoleRadius", "Params.bolt_hole_d / 2")
    flange_cut.setExpression("PCD", "Params.bolt_pcd")
    flange_cut.setExpression("Count", "Params.bolt_n")
    flange_cut.setExpression("Thick", "Params.flange_t + 4")

    ho = doc.addObject("Part::Extrusion", "HoopOuterBlank")
    ho.Base = sk_ho; ho.DirMode = "Normal"; ho.Solid = True
    ho.setExpression("LengthFwd", "Params.hoop_w")
    hi = doc.addObject("Part::Extrusion", "HoopInnerBlank")
    hi.Base = sk_hi; hi.DirMode = "Normal"; hi.Solid = True
    hi.setExpression("LengthFwd", "Params.hoop_w + 4")
    hoop_base = doc.addObject("Part::Cut", "HoopBase")
    hoop_base.Base = ho; hoop_base.Tool = hi

    hoops = doc.addObject("Part::FeaturePython", "HoopArray")
    HoopArray(hoops)
    hoops.Label = "加强箍阵列(参数化)"
    hoops.BaseShape = hoop_base
    hoops.setExpression("Count", "Params.hoop_n")
    hoops.setExpression("Pitch", "Params.hoop_pitch")
    hoops.setExpression("StartY", "Params.hole_margin - Params.hoop_w / 2")

    # 统一装配定位到机身中心高度
    for obj in (holes, flange_cut, hoops):
        obj.setExpression("Placement.Base.z", "Params.body_z")

    doc.recompute()
    base_snap = _snap(doc, sh, sk_out, ext_out, ext_in, holes, hoops, flange_cut)

    # 3. 参数联动实测：事务修改 -> 重算 -> undo -> redo（证明是真特征树而非重跑脚本）
    edit_trace = {"applied": edit}
    if edit:
        doc.openTransaction("edit parameters")
        for k, v in edit.items():
            if k in DEFAULTS:
                sh.set("B%d" % (list(DEFAULTS).index(k) + 1), str(v))
        doc.commitTransaction()
        doc.recompute()
        edit_trace["after_edit"] = _snap(doc, sh, sk_out, ext_out, ext_in, holes, hoops, flange_cut)
        doc.undo(); doc.recompute()
        edit_trace["after_undo"] = _snap(doc, sh, sk_out, ext_out, ext_in, holes, hoops, flange_cut)
        doc.redo(); doc.recompute()
        edit_trace["after_redo"] = _snap(doc, sh, sk_out, ext_out, ext_in, holes, hoops, flange_cut)
        # 还原到基线状态保存
        doc.undo(); doc.recompute()
        edit_trace["undo_count"] = doc.RedoCount

    # 4. 保存原生 FCStd + STEP + 依赖图
    fcstd_path = os.path.join(out_dir, name + ".FCStd")
    step_path = os.path.join(out_dir, name + ".step")
    _safe_out(fcstd_path, doc.saveAs)
    export_objs = [holes, flange_cut, hoops]
    _safe_out(step_path, lambda path: Part.export(export_objs, path))

    exprs = {}
    for o in doc.Objects:
        if getattr(o, "ExpressionEngine", None):
            exprs[o.Name] = [[str(a), str(b)] for a, b in o.ExpressionEngine]
    tree = {
        "document": doc.Name, "fcstd": fcstd_path, "step": step_path,
        "undo_mode": doc.UndoMode,
        "parameters": aliases, "expressions": exprs,
        "objects": [{"name": o.Name, "type": o.TypeId, "label": o.Label} for o in doc.Objects],
        "object_count": len(doc.Objects), "constraint_count": len(sk_out.Constraints) + len(sk_bh.Constraints),
        "expression_count": sum(len(v) for v in exprs.values()),
        "sketch_count": len([o for o in doc.Objects if o.TypeId == "Sketcher::SketchObject"]),
        "baseline": base_snap, "edit_trace": edit_trace,
        "freeCAD_version": ".".join(App.Version()[:3]),
    }
    tree_path = os.path.join(out_dir, name + "_param_tree.json")
    with open(tree_path, "w", encoding="utf-8") as f:
        json.dump(tree, f, ensure_ascii=False, indent=2, default=str)
    App.closeDocument(doc.Name)
    return {"ok": True, "fcstd": fcstd_path, "step": step_path,
            "param_tree": tree_path, "tree": tree}


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        payload = json.load(f)
    try:
        r = build(payload)
    except Exception as e:
        r = {"ok": False, "code": "FC_PARAM_BUILD_FAILED", "text": repr(e),
             "trace": traceback.format_exc()[-2500:]}
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
