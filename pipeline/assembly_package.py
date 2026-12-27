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

_TYPES = ("fix", "mate", "coaxial", "angle", "concentric")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate(parts, mates):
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
            if r not in seen:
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
                    ok = (isinstance(d, (list, tuple)) and len(d) == 3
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


def build_assembly(parts, mates=None, tree=None, out_dir=None, name="assembly",
                   explode=None, timeout=600, instance_placements=None, tolerance_chain=None):
    """构建装配交付包；返回结构化结果（含 manifest 路径）。"""
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    res = {"ok": False, "status": "failed", "out_dir": out_dir, "name": name,
           "architecture": "多零件候选 → 配合求解 → FreeCAD App::Part 装配 → 干涉 → BOM/爆炸 → 人工确认",
           "auto_release_allowed": False, "stages": {}, "artifacts": {}}
    errs = _validate(parts, mates)
    if errs:
        res.update(code=errs[0]["code"], errors=errs, text="装配输入校验失败：%s" % errs[0]["message"])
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
        "约定确定、绕轴旋转自由；仍不含宽度/齿轮/齿条/凸轮/槽/铰链等其余高级配合与子装配",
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
