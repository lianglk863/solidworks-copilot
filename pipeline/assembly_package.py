# -*- coding: utf-8 -*-
"""装配层级交付（V3.10）：多零件约束求解 → App::Part 装配 → BOM 树 → 干涉 → 爆炸图。

输入：
  parts  : [{name, program?|step?, material?}]     cadcmd/1 候选（现场编译 STEP）或现成 STEP
  mates  : [{"type":"fix","part":..,"at":[x,y,z]},
            {"type":"mate","a":..,"b":..,"gap":0,"dx":0,"dy":0},
            {"type":"coaxial","a":..,"b":..,"dx":0,"dy":0},     （轴对齐平移配合：按包围盒中心）
            {"type":"angle","part":..,"axis":"Z","deg":90},
            {"type":"concentric","a":..,"b":..,"offset_mm":0,"flip":false,
             "axis_a":"Z"|{"dir":[..],"origin":[..]},"axis_b":...}]  （V3.16 同轴心：圆柱轴线重合）
            {"type":"hinge","a":..,"b":..,"angle_deg":0,"limits_deg":[lo,hi]?,"offset_mm":0}  （V3.17 铰链）
            {"type":"width","a":..,"b":..,"axis":"X"?, "offset_mm":0}                    （宽度：b 在 a 两平行面间居中）
            {"type":"gear","a":..,"b":..,"teeth_a":20,"teeth_b":40|"ratio":-0.5,"angle_a":0,"phase_deg":0}
            {"type":"rack","a":..,"b":..,"pitch_radius_mm":.. | "module_mm"+ "teeth_pinion","angle_deg":..,"travel_axis":"X","sign":1}
            {"type":"cam","a":..,"b":..,"profile":[[deg,lift]..]|"lift_mm":..,"angle_deg":..,"travel_axis":"Z","offset_mm":0}
            {"type":"slot","a":..,"b":..,"slot":{"start":[..],"end":[..]},"distance_mm":..,"normal":[..]?,"axis_b":"Z"?}
  subassemblies: [{name, parts:[零件名...], mates:[...]}]   子装配：组内独立求解后作刚体，被顶层 mates 当作一个零件引用
  tree   : {"name":..,"children":[{"name":..,"children":[...]} | {"part":..,"qty":n}]}
  explode: {"mode":"direction"|"radial","direction":[0,0,1],"spacing_mm":40}

确定性约束求解（不动角度）：贴面 mate 令 b 的世界 zmin = a 的世界 zmax + gap 并对齐 XY
中心；coaxial 只约束 XY（按包围盒中心）；concentric 按圆柱面轴线对齐（旋转 b 使两轴同向，
平移使两轴线重合，b 圆柱中点落在 a 圆柱中点 + offset_mm 处）；fix 给绝对位置。同一零件同分量被给出不同值 → MATE_CONFLICT；
有零件分量未被约束 → ASSEMBLY_UNDER_CONSTRAINED（fail-closed，不默认摆 0）。
干涉超阈（>1e-3 mm³）→ ASSEMBLY_INTERFERENCE。所有产物写 manifest，auto_release_allowed=False。
"""
import hashlib
import json
import os
import time

try:
    from . import cad_candidate, fc_runtime, tolerance_chain as tolerance_chain_mod
except ImportError:
    import cad_candidate
    import fc_runtime
    import tolerance_chain as tolerance_chain_mod

_TYPES = ("fix", "mate", "coaxial", "angle", "concentric", "hinge", "width", "gear", "rack", "cam", "slot")


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _bad_axis_shape(ax):
    """axis 语义校验：None / "X|Y|Z" / {dir:[..], origin?:[..]}；返回 True 表示非法。"""
    if ax is None:
        return False
    if isinstance(ax, str):
        return ax.strip().upper() not in ("X", "Y", "Z")
    if isinstance(ax, dict):
        d = ax.get("dir")
        ok_str = isinstance(d, str) and d.strip().upper() in ("X", "Y", "Z")
        ok_vec = (isinstance(d, (list, tuple)) and len(d) == 3 and all(_is_num(t) for t in d)
                  and any(abs(float(t)) > 1e-12 for t in d))
        if not (ok_str or ok_vec):
            return True
        o = ax.get("origin")
        if o is not None and not (isinstance(o, (list, tuple)) and len(o) == 3 and all(_is_num(t) for t in o)):
            return True
        return False
    return True


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate(parts, mates, extra_names=None):
    errs = []
    if not isinstance(parts, list) or len(parts) < 2:
        errs.append({"code": "ASSEMBLY_NEEDS_MULTIPLE_PARTS", "message": "至少 2 个零件"})
        return errs
    seen = set()
    for i, p in enumerate(parts):
        if not isinstance(p, dict) or not p.get("name"):
            errs.append({"code": "PART_BAD_ENTRY", "index": i, "message": "零件需为 {name, program|step}"})
            continue
        if p["name"] in seen:
            errs.append({"code": "PART_DUPLICATE_NAME", "index": i, "name": p["name"]})
        seen.add(p["name"])
        if not (isinstance(p.get("program"), dict) or p.get("step")):
            errs.append({"code": "PART_NO_SOURCE", "index": i, "name": p["name"],
                         "message": "零件需给 cadcmd/1 program 或 STEP 路径"})
    known = seen | set(extra_names or [])
    for i, m in enumerate(mates or []):
        if not isinstance(m, dict) or m.get("type") not in _TYPES:
            errs.append({"code": "MATE_BAD_TYPE", "index": i, "message": "配合类型须为 %s" % (", ".join(_TYPES))})
            continue
        if m["type"] == "angle" and m.get("part") is None and m.get("b") is None:
            errs.append({"code": "MATE_BAD_ANGLE", "index": i, "message": "angle 配合须给 part 或 b"})
            continue
        refs = ([m.get("part")] if m["type"] == "fix"
                else [m.get("part") or m.get("b")] if m["type"] == "angle"
                else [m.get("a"), m.get("b")])
        for r in refs:
            if r not in known:
                errs.append({"code": "MATE_UNKNOWN_PART", "index": i, "part": r})
        if m["type"] == "angle" and m.get("deg") is None:
            errs.append({"code": "MATE_BAD_ANGLE", "index": i, "message": "angle 配合须给 deg"})
        if m["type"] == "concentric":
            # V3.16 同轴心：轴线对齐（圆柱面自动识别或显式 axis_a/axis_b）
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_CONCENTRIC", "index": i, "message": "concentric 的 a 与 b 不能是同一零件"})
            for key in ("axis_a", "axis_b"):
                ax = m.get(key)
                if ax is None:
                    continue
                if isinstance(ax, str):
                    if ax.strip().upper() not in ("X", "Y", "Z"):
                        errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "%s 只接受 X/Y/Z 或 {dir,origin}" % key})
                elif isinstance(ax, dict):
                    d = ax.get("dir")
                    ok_str = isinstance(d, str) and d.strip().upper() in ("X", "Y", "Z")
                    ok = ok_str or (isinstance(d, (list, tuple)) and len(d) == 3
                                    and all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in d)
                                    and any(abs(float(t)) > 1e-12 for t in d))
                    if not ok:
                        errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "%s.dir 须为三元非零数值数组" % key})
                    o = ax.get("origin")
                    if o is not None and not (isinstance(o, (list, tuple)) and len(o) == 3
                                              and all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in o)):
                        errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "%s.origin 须为三元数值数组" % key})
                else:
                    errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "%s 只接受 X/Y/Z 或 {dir,origin}" % key})
            off = m.get("offset_mm", m.get("offset"))
            if off is not None and (isinstance(off, bool) or not isinstance(off, (int, float))):
                errs.append({"code": "MATE_BAD_CONCENTRIC", "index": i, "message": "offset_mm 须为数值"})
            spin = m.get("spin_deg")
            if spin is not None and (isinstance(spin, bool) or not isinstance(spin, (int, float))):
                errs.append({"code": "MATE_BAD_CONCENTRIC", "index": i, "message": "spin_deg 须为数值（度）"})
        # ---- V3.17 高级/机械配合输入校验 ----
        if m["type"] == "hinge":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_HINGE", "index": i, "message": "hinge 的 a 与 b 不能是同一零件"})
            if m.get("angle_deg") is not None and not _is_num(m.get("angle_deg")):
                errs.append({"code": "MATE_BAD_HINGE", "index": i, "message": "hinge.angle_deg 须为数值（度）"})
            lim = m.get("limits_deg")
            if lim is not None and not (isinstance(lim, (list, tuple)) and len(lim) == 2
                                        and all(_is_num(x) for x in lim) and float(lim[0]) <= float(lim[1])):
                errs.append({"code": "MATE_BAD_HINGE", "index": i, "message": "hinge.limits_deg 须为 [min, max] 数值对"})
            for key in ("axis_a", "axis_b"):
                if _bad_axis_shape(m.get(key)):
                    errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "hinge.%s 只接受 X/Y/Z 或 {dir,origin}" % key})
        if m["type"] == "width":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_WIDTH", "index": i, "message": "width 的 a 与 b 不能是同一零件"})
            ax = m.get("axis")
            if ax is not None and (_bad_axis_shape(ax) or isinstance(ax, dict)):
                errs.append({"code": "MATE_BAD_WIDTH", "index": i, "message": "width.axis 只接受 X/Y/Z 或三元向量（面法向）"})
            off = m.get("offset_mm", m.get("offset"))
            if off is not None and not _is_num(off):
                errs.append({"code": "MATE_BAD_WIDTH", "index": i, "message": "width.offset_mm 须为数值"})
        if m["type"] == "gear":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_GEAR", "index": i, "message": "gear 的 a 与 b 不能是同一零件"})
            has_ratio = _is_num(m.get("ratio")) and abs(float(m.get("ratio"))) > 1e-12
            has_teeth = _is_num(m.get("teeth_a")) and _is_num(m.get("teeth_b")) and m.get("teeth_a") > 0 and m.get("teeth_b") > 0
            if not (has_ratio or has_teeth):
                errs.append({"code": "MATE_BAD_GEAR", "index": i, "message": "gear 须给 teeth_a/teeth_b（>0）或显式 ratio（非零）"})
            for key in ("angle_a", "angle", "phase_deg"):
                if m.get(key) is not None and not _is_num(m.get(key)):
                    errs.append({"code": "MATE_BAD_GEAR", "index": i, "message": "gear.%s 须为数值" % key})
            if _bad_axis_shape(m.get("axis_a") or m.get("axis")):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "gear.axis_a/axis 只接受 X/Y/Z 或三元向量"})
        if m["type"] == "rack":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_RACK", "index": i, "message": "rack 的 a 与 b 不能是同一零件"})
            pr_ok = _is_num(m.get("pitch_radius_mm")) and m.get("pitch_radius_mm") > 0
            mt_ok = (_is_num(m.get("module_mm")) and m.get("module_mm") > 0
                     and _is_num(m.get("teeth_pinion", m.get("teeth"))) and m.get("teeth_pinion", m.get("teeth")) > 0)
            if not (pr_ok or mt_ok):
                errs.append({"code": "MATE_BAD_RACK", "index": i, "message": "rack 须给 pitch_radius_mm>0，或 module_mm×teeth_pinion/2"})
            for key in ("angle_deg", "angle", "sign"):
                if m.get(key) is not None and not _is_num(m.get(key)):
                    errs.append({"code": "MATE_BAD_RACK", "index": i, "message": "rack.%s 须为数值" % key})
            ta = m.get("travel_axis", m.get("direction", "X"))
            if _bad_axis_shape(ta) or isinstance(ta, dict):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "rack.travel_axis 须为 X/Y/Z 或轴对齐三元向量"})
            if _bad_axis_shape(m.get("axis_a") or m.get("axis")):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "rack.axis_a/axis 只接受 X/Y/Z 或三元向量"})
        if m["type"] == "cam":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_CAM", "index": i, "message": "cam 的 a 与 b 不能是同一零件"})
            prof = m.get("profile")
            if prof is not None:
                ok_p = (isinstance(prof, (list, tuple)) and len(prof) >= 2
                        and all(isinstance(it, (list, tuple)) and len(it) == 2 and all(_is_num(x) for x in it) for it in prof))
                if not ok_p:
                    errs.append({"code": "MATE_BAD_CAM", "index": i, "message": "cam.profile 须为 ≥2 个 [angle_deg, lift_mm] 数值对"})
            elif not (_is_num(m.get("lift_mm")) and m.get("lift_mm") >= 0):
                errs.append({"code": "MATE_BAD_CAM", "index": i, "message": "cam 须给 profile 升程表或 lift_mm≥0"})
            for key in ("angle_deg", "angle", "offset_mm"):
                if m.get(key) is not None and not _is_num(m.get(key)):
                    errs.append({"code": "MATE_BAD_CAM", "index": i, "message": "cam.%s 须为数值" % key})
            ta = m.get("travel_axis", m.get("direction", "Z"))
            if _bad_axis_shape(ta) or isinstance(ta, dict):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "cam.travel_axis 须为 X/Y/Z 或轴对齐三元向量"})
        if m["type"] == "slot":
            if m.get("a") == m.get("b"):
                errs.append({"code": "MATE_BAD_SLOT", "index": i, "message": "slot 的 a 与 b 不能是同一零件"})
            sl = m.get("slot")
            ok_s = (isinstance(sl, dict) and isinstance(sl.get("start"), (list, tuple)) and isinstance(sl.get("end"), (list, tuple))
                    and len(sl["start"]) == 3 and len(sl["end"]) == 3 and all(_is_num(x) for x in list(sl["start"]) + list(sl["end"])))
            if not ok_s:
                errs.append({"code": "MATE_BAD_SLOT", "index": i, "message": "slot.slot 须为 {start:[x,y,z], end:[x,y,z]}（a 局部坐标）"})
            if m.get("distance_mm") is not None and not _is_num(m.get("distance_mm")):
                errs.append({"code": "MATE_BAD_SLOT", "index": i, "message": "slot.distance_mm 须为数值"})
            if m.get("spin_deg") is not None and not _is_num(m.get("spin_deg")):
                errs.append({"code": "MATE_BAD_SLOT", "index": i, "message": "slot.spin_deg 须为数值"})
            nr = m.get("normal")
            if nr is not None and (not isinstance(nr, (list, tuple)) or len(nr) != 3 or not all(_is_num(x) for x in nr)
                                   or all(abs(float(x)) < 1e-12 for x in nr)):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "slot.normal 须为三元非零向量（a 局部坐标）"})
            if _bad_axis_shape(m.get("axis_b")):
                errs.append({"code": "MATE_BAD_AXIS", "index": i, "message": "slot.axis_b 只接受 X/Y/Z 或 {dir,origin}"})
    return errs


def _validate_tree(tree, names):
    errs = []
    used = []

    def walk(node, depth):
        if depth > 12:
            errs.append({"code": "TREE_TOO_DEEP", "message": "BOM 树层级过深"})
            return
        for ch in node.get("children") or []:
            if "part" in ch:
                if ch["part"] not in names:
                    errs.append({"code": "TREE_UNKNOWN_PART", "part": ch["part"]})
                q = ch.get("qty", 1)
                if not isinstance(q, int) or isinstance(q, bool) or not (1 <= q <= 10000):
                    errs.append({"code": "TREE_BAD_QTY", "part": ch.get("part"), "qty": q})
                used.append(ch["part"])
            else:
                walk(ch, depth + 1)

    walk(tree, 0)
    for n in names:
        if n not in used:
            errs.append({"code": "TREE_PART_UNUSED", "part": n})
    return errs


def _validate_subassemblies(parts, subassemblies, mates):
    """V3.17 子装配校验：名称唯一/不与零件重名、成员存在且不共享、组内配合合法、父级配合可引用子装配名。"""
    errs = []
    subdefs = {}
    if not subassemblies:
        return subdefs, errs
    part_names = [p["name"] for p in parts if isinstance(p, dict) and p.get("name")]
    shared = {}
    for i, s in enumerate(subassemblies):
        if not isinstance(s, dict) or not s.get("name") or not isinstance(s.get("parts"), list) or s.get("mates") is None:
            errs.append({"code": "SUBASSEMBLY_BAD_ENTRY", "index": i,
                         "message": "子装配须为 {name, parts:[零件名...], mates:[...]}"})
            continue
        nm = s["name"]
        if nm in subdefs or nm in part_names:
            errs.append({"code": "SUBASSEMBLY_DUPLICATE_NAME", "index": i, "name": nm})
            continue
        mem = list(s["parts"])
        if len(mem) < 2 or len(set(mem)) != len(mem):
            errs.append({"code": "SUBASSEMBLY_BAD_PARTS", "index": i, "name": nm,
                         "message": "子装配须至少 2 个不重复的成员零件"})
            continue
        miss = [n for n in mem if n not in part_names]
        if miss:
            errs.append({"code": "SUBASSEMBLY_UNKNOWN_PART", "index": i, "name": nm, "parts": miss})
            continue
        for n in mem:
            if n in shared:
                errs.append({"code": "SUBASSEMBLY_PART_SHARED", "index": i, "part": n,
                             "subassemblies": [shared[n], nm]})
            else:
                shared[n] = nm
        sub_errs = _validate([{"name": n, "step": "_member_"} for n in mem], s.get("mates") or [])
        for e in sub_errs:
            errs.append(dict(e, subassembly=nm))
        subdefs[nm] = s
    if subdefs:
        # 顶层 mates 也校验一遍（已知名 = 零件 ∪ 子装配）
        top_errs = _validate([{"name": p, "step": "_"} for p in part_names], mates or [], extra_names=list(subdefs))
        for e in top_errs:
            errs.append(e)
    return subdefs, errs


def build_assembly(parts, mates=None, tree=None, out_dir=None, name="assembly",
                   explode=None, timeout=600, instance_placements=None, tolerance_chain=None,
                   subassemblies=None):
    """构建装配交付包；返回结构化结果（含 manifest 路径）。subassemblies 见 _validate_subassemblies。"""
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    res = {"ok": False, "status": "failed", "out_dir": out_dir, "name": name,
           "architecture": "多零件候选 → 配合求解 → FreeCAD App::Part 装配 → 干涉 → BOM/爆炸 → 人工确认",
           "auto_release_allowed": False, "stages": {}, "artifacts": {}}
    subdefs, sub_errs = _validate_subassemblies(parts, subassemblies, mates)
    extra = list(subdefs)
    errs = sub_errs if sub_errs else _validate(parts, mates, extra_names=extra)
    if errs:
        res.update(code=errs[0]["code"], errors=errs,
                   text="装配输入校验失败：%s" % errs[0].get("message", errs[0].get("code")))
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res
    tree = tree or {"name": name, "children": [{"part": p["name"], "qty": 1} for p in parts]}
    errs = _validate_tree(tree, [p["name"] for p in parts])
    if errs:
        res.update(code=errs[0]["code"], errors=errs, text="BOM 树校验失败：%s" % errs[0]["code"])
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res

    # 1) 零件几何就绪：program → STEP（真实内核编译）；step → 直接读
    wparts = []
    for p in parts:
        if isinstance(p.get("program"), dict):
            comp = cad_candidate.compile_program(p["program"],
                                                 out_dir=os.path.join(out_dir, "parts"),
                                                 name=p["name"], export=True)
            if not comp.get("ok"):
                res.update(code=comp.get("failure_code") or "PART_COMPILE_FAILED",
                           text="零件 %s 编译失败：%s" % (p["name"], comp.get("text")))
                res["manifest"] = _write_manifest(out_dir, name, res)
                return res
            step = comp["step"]
        else:
            step = os.path.abspath(p["step"])
            if not os.path.isfile(step):
                res.update(code="PART_STEP_MISSING", text="零件 %s STEP 不存在：%s" % (p["name"], step))
                res["manifest"] = _write_manifest(out_dir, name, res)
                return res
        wparts.append({"name": p["name"], "step": step, "material": p.get("material")})
    res["stages"]["parts_ready"] = {"ok": True, "count": len(wparts),
                                    "steps": {w["name"]: w["step"] for w in wparts}}

    # 2) FreeCAD 无头：求解 + 装配 + BOM + 干涉 + 爆炸
    payload = {"out_dir": out_dir, "name": name, "parts": wparts, "mates": mates or [],
               "tree": tree, "explode": explode or {}}
    if instance_placements is not None:
        payload["instance_placements"] = instance_placements
    if subdefs:
        payload["subassemblies"] = [{"name": s["name"], "parts": list(s["parts"]), "mates": s.get("mates") or []}
                                    for s in subdefs.values()]
    r = fc_runtime.run_worker("assembly", payload, timeout=timeout)
    if not r.get("ok"):
        res["stages"]["assembly_worker"] = {"ok": False, "code": r.get("code") or "ASSEMBLY_WORKER_FAILED",
                                           "text": r.get("text") or r.get("error"),
                                           "errors": r.get("errors")}
        res.update(code=r.get("code") or "ASSEMBLY_WORKER_FAILED",
                   text=r.get("text") or str(r.get("error") or "")[:300],
                   floating=r.get("floating") or [], errors=r.get("errors"), worker=r)
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res

    res["stages"]["mate_solve"] = {"ok": True, "placed": r["placement"],
                                   "rotation": r.get("rotation"),
                                   "rot_constrained": r.get("rot_constrained"),
                                   "trace_count": len((r.get("solve") or {}).get("trace") or []),
                                   "concentric_verify": r.get("concentric_verify") or [],
                                   "advanced_verify": r.get("advanced_verify") or [],
                                   "subassemblies": r.get("subassemblies") or [],
                                   "floating": []}
    res["stages"]["dof_analysis"] = dict(r.get("dof_analysis") or {})
    res["qty_realization"] = r.get("qty_realization") or "bom_only"
    if tolerance_chain is not None:
        tc = tolerance_chain_mod.check(tolerance_chain)
        res["stages"]["tolerance_chain"] = tc
        if not tc.get("ok"):
            res["code"] = "ASSEMBLY_TOLERANCE_CHAIN_FAILED"
            res["text"] = "装配尺寸链校验未过：%s" % (tc.get("code") or tc.get("detail"))
            res["manifest"] = _write_manifest(out_dir, name, res)
            return res
    res["stages"]["assembly_fcstd"] = {"ok": bool((r.get("reopen") or {}).get("ok")),
                                       "fcstd": r["fcstd"], "reopen": r.get("reopen"),
                                       "objects": r.get("objects")}
    ix = r.get("interference") or {}
    res["stages"]["interference"] = {"ok": ix.get("clean", False), "checked": ix.get("checked"),
                                     "intersecting_pairs": ix.get("intersecting_pairs"),
                                     "pairs": ix.get("pairs"),
                                     "text": "两两干涉检查 %d 对重叠（容差 %s mm³）" % (
                                         ix.get("intersecting_pairs") or 0, ix.get("tolerance_mm3"))}
    res["stages"]["bom_tree"] = {"ok": True, "tree": r.get("bom_tree"), "rows": r.get("bom_rows"),
                                 "totals": r.get("totals")}
    ex = r.get("exploded") or {}
    res["stages"]["exploded_view"] = {"ok": bool(ex.get("ok")), "mode": ex.get("mode"),
                                      "spacing_mm": ex.get("spacing_mm"), "offsets": ex.get("offsets"),
                                      "fcstd": ex.get("fcstd"), "step": ex.get("step"),
                                      "svg": ex.get("svg"), "error": ex.get("error") or ex.get("svg_error")}
    res["totals"] = r.get("totals")
    res["dof_analysis"] = r.get("dof_analysis")
    res["advanced_verify"] = r.get("advanced_verify") or []
    res["subassemblies"] = r.get("subassemblies") or []
    res["assembly_bbox_mm"] = r.get("assembly_bbox_mm")
    for k, pth in (("assembly_fcstd", r.get("fcstd")), ("exploded_fcstd", ex.get("fcstd")),
                   ("exploded_step", ex.get("step")), ("exploded_svg", ex.get("svg"))):
        if pth and os.path.isfile(pth):
            res["artifacts"][k] = pth

    fails = [k for k, v in res["stages"].items() if v.get("ok") is False]
    if "interference" in fails:
        res["code"] = "ASSEMBLY_INTERFERENCE"
        res["text"] = "装配完成但检出 %d 对零件干涉：%s" % (
            ix.get("intersecting_pairs") or 0,
            ", ".join("%s×%s %.1f mm³" % (p["a"], p["b"], p["volume_mm3"]) for p in (ix.get("pairs") or [])[:5]))
    elif fails:
        res["code"] = "ASSEMBLY_STAGE_FAILED"
        res["text"] = "装配阶段未过：%s" % ", ".join(fails)
    else:
        res["ok"] = True
        res["status"] = "ok"
        res["text"] = ("装配交付包完成：%d 零件 / %d 实例，%d 条配合求解无冲突，干涉 0 处，BOM %d 行，"
                       "爆炸图（%s，间距 %.0f mm）FCStd+STEP+SVG；仍需人工确认" % (
                           len(wparts), (r.get("totals") or {}).get("instances", 0),
                           len(mates or []), len(r.get("bom_rows") or []),
                           ex.get("mode"), float(ex.get("spacing_mm") or 0.0)))
    for p in res["artifacts"].values():
        if os.path.isfile(p):
            res.setdefault("artifact_sha256", {})[os.path.basename(p)] = _sha256(p)
    res["manifest"] = _write_manifest(out_dir, name, res)
    return res


def _write_manifest(out_dir, name, res):
    path = os.path.join(out_dir, name + "_assembly_manifest.json")
    data = dict(res)
    data["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    data["limits"] = [
        "AI 候选初模不得跳过硬门禁直接投产；仍需人工确认",
        "平移配合仅轴对齐（fix/mate/coaxial）；角度配合仅显式 angle/fix(rot) 绕单轴；同轴心配合 concentric 取两侧圆柱面轴线"
        "（自动选最大圆柱面组或 axis_a/axis_b 指定），旋转到同向并令两轴线重合，轴向位置按「b 圆柱中点 = a 圆柱中点 + offset_mm」"
        "约定确定、绕轴旋转自由",
        "V3.17 高级/机械配合（FreeCAD 侧确定性求解，非 SolidWorks 原生配合）：width 取 a 最大一对平行相对平面沿法向居中；"
        "gear 按 ratio（默认 −teeth_a/teeth_b 外啮合反向）把主动轮转角传给从动轮；rack 齿条位移 = sign·节圆半径·θ；"
        "cam 升程表/简谐升程驱动从动件；slot 销轴对准槽法向并落在槽线起点+距离（clamp 到槽长）；hinge = 同轴心 + 相对转角 + 可选限位；"
        "subassemblies 组内独立求解后作刚体复合。全部配合在求解后用最终 placement 复核（MATE_*_VERIFY_FAILED fail-closed）；"
        "齿轮齿形/啮合接触、凸轮接触力/弹簧、槽间隙、柔性装配与 SolidWorks 原生高级配合仍未接入",
        "dof_analysis 报告各零件未约束的平移/旋转自由度；无 angle/fix(rot) 时旋转自由度未解，identity 朝向仅是默认初值",
        "qty>1 默认仅 BOM 计数（qty_realization=bom_only），不生成重复实体也不做实例间干涉；"
        "需给 instance_placements={part:[[dx,dy,dz],...]} 才实体化并逐实例干涉",
        "BOM 质量按 Q235B 密度 7.85e-6 kg/mm³ 占位估算，投产前按实际材料确认",
        "爆炸图用于看结构关系，不是装配工艺/干涉的最终依据",
    ]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    return path


if __name__ == "__main__":
    print(json.dumps({"module": "assembly_package", "tools": ["build_assembly"]}, ensure_ascii=False))
