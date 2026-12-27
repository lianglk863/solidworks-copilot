# -*- coding: utf-8 -*-
"""FreeCAD 无头侧：cadcmd/1 候选 → 原生可编辑特征树（V3.9）。

所有可参数化操作都是 FreeCAD 原生对象（Part::Box / Part::Cylinder / Part::Cut /
Part::MultiFuse + Spreadsheet 表达式），不是导入的静态网格或重跑脚本。
"""
import json
import os
import shutil
import sys
import tempfile
import traceback

import FreeCAD as App
import Part
import Spreadsheet  # noqa: F401


def _safe_out(path, writer):
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    if path.isascii():
        writer(path)
        return
    fd, tmp = tempfile.mkstemp(prefix="fc_cand_", suffix=os.path.splitext(path)[1])
    os.close(fd)
    try:
        writer(tmp)
        shutil.move(tmp, path)
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)


def _hide(obj):
    vo = getattr(obj, "ViewObject", None)
    if vo is not None:
        try:
            vo.Visibility = False
        except Exception:
            pass


def _op_values(op):
    if op["op"] in ("ADD_SKETCH", "CUT_SKETCH"):
        PLANES = {
            "XY": (0.0, 0.0, 1.0), "YX": (0.0, 0.0, -1.0),
            "ZX": (0.0, 1.0, 0.0), "XZ": (0.0, -1.0, 0.0),
            "YZ": (1.0, 0.0, 0.0), "ZY": (-1.0, 0.0, 0.0),
        }
        nx, ny, nz = PLANES[op["plane"]]
        d = float(op["distance"])
        o = op.get("origin") or [0.0, 0.0, 0.0]
        return [("ox", float(o[0])), ("oy", float(o[1])), ("oz", float(o[2])),
                ("dx", nx), ("dy", ny), ("dz", nz), ("depth", d)]
    if op["op"] in ("ADD_BOX", "CUT_BOX"):
        s, c = op["size"], op.get("center") or [0.0, 0.0, 0.0]
        return [("lx", float(s[0])), ("ly", float(s[1])), ("lz", float(s[2])),
                ("cx", float(c[0])), ("cy", float(c[1])), ("cz", float(c[2]))]
    c = op.get("center") or [0.0, 0.0, 0.0]
    return [("r", float(op["radius"])), ("h", float(op["height"])),
            ("cx", float(c[0])), ("cy", float(c[1])), ("cz", float(c[2]))]


def _collect(doc):
    objs = [{"name": o.Name, "type": o.TypeId, "label": o.Label} for o in doc.Objects]
    exprs = {}
    for o in doc.Objects:
        ee = getattr(o, "ExpressionEngine", None)
        if ee:
            exprs[o.Name] = [[str(a), str(b)] for a, b in ee]
    return objs, exprs


def build(payload):
    out_dir = payload.get("out_dir") or tempfile.gettempdir()
    name = payload.get("name") or "candidate_fc"
    ops = payload.get("ops") or []
    csg = bool(payload.get("csg"))
    doc = App.newDocument("candidate_fc")
    doc.UndoMode = 1
    doc.openTransaction("build candidate feature tree")

    # 1) Spreadsheet：模板参数 + 每条命令字段（别名 = op%02d_<field>）
    sh = doc.addObject("Spreadsheet::Sheet", "Params")
    sh.Label = "候选参数表（改单元格驱动特征树）"
    aliases = {}
    row = 1

    def put(alias, value, label=None):
        nonlocal row
        sh.set("A%d" % row, label or alias)
        sh.set("B%d" % row, str(value))
        sh.setAlias("B%d" % row, alias)
        aliases[alias] = {"row": row, "value": value, "label": label or alias}
        row += 1

    for k, v in (payload.get("params") or {}).items():
        put("p_" + str(k), v, "模板参数 %s" % k)
    for i, op in enumerate(ops):
        for fld, val in _op_values(op):
            put("op%02d_%s" % (i, fld), val, "%s[%d].%s" % (op["op"], i, fld))

    # 2) 基体/冻结组件
    base = None
    if payload.get("base_step"):
        s = Part.Shape()
        s.read(payload["base_step"])
        base = doc.addObject("Part::Feature", "BaseTemplate")
        base.Label = "BaseTemplate(%s 冻结基体)" % payload.get("template")
        base.Shape = s
    frozen = []
    for fr in payload.get("frozen") or []:
        s = Part.Shape()
        s.read(fr["step"])
        f = doc.addObject("Part::Feature", fr["label"].replace("-", "_"))
        f.Label = fr["label"]
        f.Shape = s
        frozen.append(f)

    # 3) 原生参数化特征
    sketch_profiles = {}
    for sa in payload.get("sketch_assets") or []:
        s = Part.Shape()
        s.read(sa["face_step"])
        pf = doc.addObject("Part::Feature", "Op%02d_Profile" % int(sa["index"]))
        pf.Label = "Op%02d_%s 草图轮廓（冻结轮廓，位姿/深度参数化）" % (
            int(sa["index"]), sa.get("plane"))
        pf.Shape = s
        sketch_profiles[int(sa["index"])] = pf
    feats = []
    for i, op in enumerate(ops):
        kind = op["op"]
        a = "op%02d_" % i
        if kind in ("ADD_SKETCH", "CUT_SKETCH"):
            pf = sketch_profiles.get(i)
            f = doc.addObject("Part::Extrusion", "Op%02d_Extrude" % i)
            f.Label = "%s[%d] 草图拉伸 %.1f mm（%s）" % (kind, i, abs(float(op["distance"])),
                                                   op.get("plane"))
            f.Base = pf
            f.Solid = True
            f.DirMode = "Custom"
            f.setExpression("Dir.x", "Params." + a + "dx * Params." + a + "depth")
            f.setExpression("Dir.y", "Params." + a + "dy * Params." + a + "depth")
            f.setExpression("Dir.z", "Params." + a + "dz * Params." + a + "depth")
            f.setExpression("Placement.Base.x", "Params." + a + "ox")
            f.setExpression("Placement.Base.y", "Params." + a + "oy")
            f.setExpression("Placement.Base.z", "Params." + a + "oz")
        elif kind in ("ADD_BOX", "CUT_BOX"):
            f = doc.addObject("Part::Box", "Op%02d_Box" % i)
            f.Label = "%s[%d] 盒 %.0f×%.0f×%.0f" % (kind, i, float(op["size"][0]),
                                                  float(op["size"][1]), float(op["size"][2]))
            f.setExpression("Length", "Params." + a + "lx")
            f.setExpression("Width", "Params." + a + "ly")
            f.setExpression("Height", "Params." + a + "lz")
            f.setExpression("Placement.Base.x", "Params.%scx - Params.%slx / 2" % (a, a))
            f.setExpression("Placement.Base.y", "Params.%scy - Params.%sly / 2" % (a, a))
            f.setExpression("Placement.Base.z", "Params.%scz - Params.%slz / 2" % (a, a))
        else:
            f = doc.addObject("Part::Cylinder", "Op%02d_Cyl" % i)
            f.Label = "%s[%d] 圆柱 r%.1f h%.1f" % (kind, i, float(op["radius"]), float(op["height"]))
            f.setExpression("Radius", "Params." + a + "r")
            f.setExpression("Height", "Params." + a + "h")
            f.setExpression("Placement.Base.x", "Params.%scx" % a)
            f.setExpression("Placement.Base.y", "Params.%scy" % a)
            f.setExpression("Placement.Base.z", "Params.%scz - Params.%sh / 2" % (a, a))
        f.addProperty("App::PropertyString", "CadCmd", "Candidate", "来源 cadcmd/1 命令")
        f.CadCmd = kind
        feats.append((kind, f, op))

    # 4) 布尔历史
    built = base
    extras = []
    step_i = 0
    for kind, f, _op in feats:
        if csg:
            if kind.startswith("ADD_"):
                if built is None:
                    built = f
                else:
                    m = doc.addObject("Part::MultiFuse", "Fuse%02d" % step_i)
                    m.Shapes = [built, f]
                    step_i += 1
                    _hide(built)
                    built = m
            else:
                c = doc.addObject("Part::Cut", "Cut%02d" % step_i)
                c.Base = built
                c.Tool = f
                step_i += 1
                _hide(built)
                built = c
        else:
            if kind.startswith("CUT_"):
                c = doc.addObject("Part::Cut", "Cut%02d" % step_i)
                c.Base = built
                c.Tool = f
                step_i += 1
                _hide(built)
                built = c
            else:
                extras.append(f)
    extras.extend(frozen)
    if extras:
        if built is None:
            built = extras[0]
            rest = extras[1:]
        else:
            rest = extras
        for f in rest:
            m = doc.addObject("Part::MultiFuse", "Fuse%02d" % step_i)
            m.Shapes = [built, f]
            step_i += 1
            _hide(built)
            built = m
    if built is None:
        doc.abortTransaction()
        App.closeDocument(doc.Name)
        return {"ok": False, "code": "NO_SOLID", "text": "没有任何可构建的实体"}
    built.Label = "CandidateFinal"
    for _kind, f, _op in feats:
        _hide(f)

    doc.commitTransaction()
    doc.recompute()
    final = doc.getObject(built.Name)
    final_name = built.Name

    def snap():
        shp = final.Shape
        bb = shp.BoundBox
        return {"volume_mm3": round(float(shp.Volume), 3),
                "bbox_mm": [round(bb.XLength, 2), round(bb.YLength, 2), round(bb.ZLength, 2)],
                "solids": len(shp.Solids), "faces": len(shp.Faces)}

    base_snap = snap()

    # 5) 编辑联动实测：选第一条 ADD 图元的主尺寸 +25% → 重算 → undo → redo
    edit_trace = {"applied": None}
    pick = None
    for i, op in enumerate(ops):
        if op["op"] == "ADD_BOX":
            pick = "op%02d_lx" % i
            break
        if op["op"] == "ADD_CYL":
            pick = "op%02d_r" % i
            break
        if op["op"] == "ADD_SKETCH":
            pick = "op%02d_depth" % i
            break
    if pick is None:
        for i, op in enumerate(ops):
            if op["op"] == "CUT_BOX":
                pick = "op%02d_lx" % i
                break
            if op["op"] == "CUT_CYL":
                pick = "op%02d_r" % i
                break
    edit_spec = payload.get("edit") or {}
    if pick:
        alias = edit_spec.get("alias") or pick
        old_val = float(aliases[alias]["value"])
        new_val = float(edit_spec["value"]) if "value" in edit_spec else old_val * 1.25
        doc.openTransaction("edit candidate dimension")
        sh.set("B%d" % aliases[alias]["row"], str(new_val))
        doc.commitTransaction()
        doc.recompute()
        after = snap()
        doc.undo()
        doc.recompute()
        undo = snap()
        doc.redo()
        doc.recompute()
        redo = snap()
        doc.undo()
        doc.recompute()
        edit_trace = {"applied": {"alias": alias, "from": old_val, "to": new_val},
                      "after_edit": after, "after_undo": undo, "after_redo": redo}
        changed = after["volume_mm3"] != base_snap["volume_mm3"]
        restored = abs(undo["volume_mm3"] - base_snap["volume_mm3"]) < 1e-3
        redone = abs(redo["volume_mm3"] - after["volume_mm3"]) < 1e-3
        para_ok = changed and restored and redone
        para_text = ("改 %s %.2f→%.2f：体积 %.1f→%.1f mm³，undo 还原=%.1f，redo=%.1f" % (
            alias, old_val, new_val, base_snap["volume_mm3"], after["volume_mm3"],
            undo["volume_mm3"], redo["volume_mm3"]))
    else:
        para_ok = False
        para_text = "程序没有可编辑的 ADD/CUT 图元（仅模板/门板冻结体），无可联动参数"

    # 6) 收集对象/表达式，保存 FCStd，重新打开核对（证明不是内存对象）
    objects, exprs = _collect(doc)
    fcstd_path = os.path.join(out_dir, name + ".FCStd")
    _safe_out(fcstd_path, doc.saveAs)
    App.closeDocument(doc.Name)
    reopen = {}
    step_path = os.path.join(out_dir, name + ".step")
    try:
        doc2 = App.openDocument(fcstd_path)
        doc2.recompute()
        f2 = doc2.getObject(final_name)
        reopen = {"ok": f2 is not None and not f2.Shape.isNull(),
                  "volume_mm3": round(float(f2.Shape.Volume), 3) if f2 is not None else None,
                  "objects": len(doc2.Objects)}
        if f2 is not None and not f2.Shape.isNull():
            _safe_out(step_path, lambda path: Part.export([f2], path))
            reopen["step"] = step_path
            reopen["step_bytes"] = os.path.getsize(step_path) if os.path.isfile(step_path) else 0
        App.closeDocument(doc2.Name)
    except Exception as e:
        reopen = {"ok": False, "error": repr(e)}
        try:
            App.closeDocument(doc2.Name)
        except Exception:
            pass

    tree = {
        "fcstd": fcstd_path, "name": final_name, "template": payload.get("template"),
        "csg": csg, "undo_mode": 1, "objects": objects, "object_count": len(objects),
        "aliases": aliases, "expressions": exprs,
        "baseline": base_snap, "edit_trace": edit_trace, "reopen": reopen,
        "parametric": {"ok": bool(para_ok), "text": para_text},
        "freeCAD_version": ".".join(App.Version()[:3]),
    }
    return {"ok": True, "fcstd": fcstd_path, "step": step_path, "tree": tree}


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        payload = json.load(f)
    try:
        r = build(payload)
    except Exception as e:
        r = {"ok": False, "code": "CANDIDATE_FC_FAILED", "text": repr(e),
             "trace": traceback.format_exc()[-2500:]}
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
