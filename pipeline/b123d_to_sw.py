# -*- coding: utf-8 -*-
"""同源双后端：一份声明式特征计划 → SW 原生特征树（.SLDPRT）+ build123d/OCP STEP，双路几何比对（V4.2）。

补齐的缺口：build123d 路线此前只出 STEP/OCP，进不了 SolidWorks 原生特征树。现在同一份计划：
  - 后端 A：`sw_build.build_part()` → SW2023 原生草图/特征/特征树（.SLDPRT），回读体积/包围盒；
  - 后端 B：`plan_to_b123d_code()` 生成 build123d 代码 → `b123d_route.compile_code()`（AST 白名单子进程）
    → STEP，回读体积/包围盒；
  - 比对：体积相对误差 ≤0.5% 且排序后的包围盒三边差 ≤0.2mm 才算 dual_ok。
支持的计划子集（其余 op 如实返回 UNSUPPORTED_FOR_DUAL，不静默跳过）：
  extrude(rect|circle) / cut(circle|rect；through 或给 depth) / polygon / slot /
  circular_pattern（仅对单个 cut 特征，绕拉伸轴等分）。
"""
import math
import os

try:
    from . import sw_build
except Exception:
    import sw_build

DUAL_OPS = ("extrude", "cut", "polygon", "slot", "circular_pattern")


def _shape_expr_for_add(f):
    """给 extrude / polygon / slot 生成 build123d 表达式（z 从 0 到 depth）。"""
    t = f["type"]
    if t == "extrude" and f.get("rect"):
        r = f["rect"]
        return ("Box(%.6f, %.6f, %.6f).move(Location((%.6f, %.6f, %.6f)))" % (
            r["L"], r["W"], f["depth"], r["x0"] + r["L"] / 2.0, r["y0"] + r["W"] / 2.0, f["depth"] / 2.0))
    if t == "extrude" and f.get("circle"):
        c = f["circle"]
        return ("Cylinder(%.6f, %.6f).move(Location((%.6f, %.6f, %.6f)))" % (
            c["r"], f["depth"], c["cx"], c["cy"], f["depth"] / 2.0))
    if t == "polygon":
        # build123d 的 extrude(sketch, amount) 从草图平面 z=0 向 +z 长 amount，无需再抬 z
        return ("extrude(RegularPolygon(%.6f, %d), %.6f).move(Location((%.6f, %.6f, 0)))" % (
            f["circumradius"], int(f["sides"]), f["depth"], f["cx"], f["cy"]))
    if t == "slot":
        d = f["width"]
        x1, y1, x2, y2 = f["x1"], f["y1"], f["x2"], f["y2"]
        L = math.hypot(x2 - x1, y2 - y1)
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        return ("((Box(%.6f, %.6f, %.6f).move(Location((%.6f, 0, %.6f))) + "
                "Cylinder(%.6f, %.6f).move(Location((%.6f, 0, %.6f))) + "
                "Cylinder(%.6f, %.6f).move(Location((%.6f, 0, %.6f)))).rotate(Axis.Z, %.6f)"
                ".move(Location((%.6f, %.6f, 0))))" % (
                    L, d, f["depth"], L / 2.0, f["depth"] / 2.0,
                    d / 2.0, f["depth"], 0.0, f["depth"] / 2.0,
                    d / 2.0, f["depth"], L, f["depth"] / 2.0,
                    ang, x1, y1))
    raise ValueError("内部错误：无表达式 %s" % t)


def _shape_expr_for_cut(f, top_z):
    """cut 的切除体表达式（z 覆盖已建实体高度）。"""
    if f.get("circle"):
        c = f["circle"]
        r = c["r"]
        zc = top_z / 2.0
        hh = max(top_z * 2.0, 1.0)
        return ("Cylinder(%.6f, %.6f).move(Location((%.6f, %.6f, %.6f)))" % (r, hh, c["cx"], c["cy"], zc))
    if f.get("rect"):
        r = f["rect"]
        hh = max(top_z * 2.0, 1.0)
        return ("Box(%.6f, %.6f, %.6f).move(Location((%.6f, %.6f, %.6f)))" % (
            r["L"], r["W"], hh, r["x0"] + r["L"] / 2.0, r["y0"] + r["W"] / 2.0, top_z / 2.0))
    raise ValueError("内部错误：cut 无轮廓")


def plan_to_b123d_code(plan):
    """把声明式特征计划编译为 build123d 代码（受控子集）。返回 (code, errors)。"""
    feats, errs = sw_build.validate_plan(plan)
    if errs:
        return None, ["PLAN_INVALID: " + "；".join(errs)]
    errs = []
    for i, f in enumerate(feats):
        if f["type"] not in DUAL_OPS:
            errs.append("特征[%d] %s 不在双后端子集（%s）" % (i, f["type"], "/".join(DUAL_OPS)))
        if f.get("plane", "top") != "top" and f["type"] in ("extrude", "cut", "polygon", "slot"):
            errs.append("特征[%d] plane=%s：双后端只支持 top 基准面" % (i, f.get("plane")))
        if f["type"] == "circular_pattern" and i == 0:
            errs.append("特征[0] circular_pattern 需要前面的 cut 特征")
    if errs:
        return None, errs

    lines = ["from build123d import *", "import math", "part = None"]
    cur_top = 0.0
    # 记录每个 cut 在特征树里的名字（SW 命名：切除-拉伸N），用于 circular_pattern.feature 引用
    cut_idx = 0
    cut_expr = {}
    for i, f in enumerate(feats):
        t = f["type"]
        if t in ("extrude", "polygon", "slot"):
            ex = _shape_expr_for_add(f)
            if i == 0 or not cut_expr and "part is None" in "\n".join(lines[-2:]):
                pass
            lines.append("part = (%s) if part is None else (part + (%s))" % (ex, ex))
            if f.get("depth"):
                cur_top = max(cur_top, float(f["depth"]))
        elif t == "cut":
            cut_idx += 1
            name = "切除-拉伸%d" % cut_idx
            ex = _shape_expr_for_cut(f, cur_top)
            lines.append("cut_shape = %s" % ex)
            lines.append("part = part - cut_shape")
            cut_expr[name] = ex
        elif t == "circular_pattern":
            nm = f.get("feature", "")
            if nm not in cut_expr:
                errs.append("特征[%d] circular_pattern 引用的特征 %s 不在双后端 cut 列表（%s）" % (
                    i, nm, "、".join(cut_expr) or "无"))
                continue
            n = int(f["n"])
            lines.append("for _k in range(%d):" % n)
            lines.append("    _a = math.radians(%.6f) * _k" % (f.get("angle_deg", 360.0) / n))
            lines.append("    part = part - (%s).rotate(Axis.Z, math.degrees(_a))" % cut_expr[nm])
    if errs:
        return None, errs
    lines.append("result = part")
    return "\n".join(lines) + "\n", []


def dual_build(plan, out_dir, name="dual_part", python=None, mock=False):
    """同源双后端构建：SW 原生 .SLDPRT + build123d STEP，并做几何一致性比对。

    mock=True 只编译不执行（返回 code 与校验结果），不连接 SolidWorks。
    """
    code, errs = plan_to_b123d_code(plan)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "PLAN_UNSUPPORTED", "errors": errs,
                "text": "计划不在双后端子集：" + "；".join(errs)}
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    prt = os.path.join(out_dir, name + ".SLDPRT")
    stp = os.path.join(out_dir, name + ".step")
    for p in (prt, stp):
        if os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass
    if mock:
        return {"ok": True, "status": "deck_only", "code": None, "b123d_code": code,
                "slprt": prt, "step": stp, "text": "mock：只编译 build123d 代码，未执行任何后端。"}

    import b123d_route
    import sw_build as sb
    sw_r = sb.build_part(plan, prt)
    b_r = b123d_route.compile_code(code, stp, python=python)
    res = {"sw": {k: sw_r.get(k) for k in ("ok", "status", "code", "text", "out_path")},
           "b123d": {k: b_r.get(k) for k in ("ok", "status", "code", "volume_mm3", "bbox_mm", "solids", "detail")},
           "b123d_code": code, "slprt": prt, "step": stp}
    if not sw_r.get("ok") or not b_r.get("ok"):
        res.update({"ok": False, "status": "failed", "code": "BACKEND_FAILED",
                    "text": "双后端未都成功：SW=%s b123d=%s" % (sw_r.get("status"), b_r.get("status"))})
        if not sw_r.get("ok"):
            res["sw"]["text"] = sw_r.get("text")
        return res
    sw_vol = float(sw_r["final"]["vol_mm3"])
    b_vol = float(b_r["volume_mm3"])
    bb_sw = sw_r["final"]["bbox_mm"]   # [xmin,ymin,zmin,xmax,ymax,zmax]
    sw_ext = sorted([bb_sw[3] - bb_sw[0], bb_sw[4] - bb_sw[1], bb_sw[5] - bb_sw[2]])
    b_ext = sorted([float(x) for x in b_r["bbox_mm"]])
    dvol = abs(sw_vol - b_vol) / max(sw_vol, 1e-9)
    dbb = max(abs(a - b) for a, b in zip(sw_ext, b_ext))
    ok = dvol <= 0.005 and dbb <= 0.2
    res.update({
        "ok": ok, "status": "ok" if ok else "needs_review", "code": None if ok else "GEOMETRY_MISMATCH",
        "sw_volume_mm3": sw_vol, "b123d_volume_mm3": b_vol, "vol_rel_err": round(dvol, 6),
        "sw_bbox_sorted_mm": [round(x, 3) for x in sw_ext], "b123d_bbox_sorted_mm": [round(x, 3) for x in b_ext],
        "bbox_max_diff_mm": round(dbb, 4),
        "auto_release_allowed": False,
        "text": "双后端一致：SW 原生 SLDPRT（体积 %s mm³）↔ build123d STEP（%s mm³，rel=%.4f%%），包围盒三边差 %.3f mm" % (
            sw_vol, b_vol, dvol * 100, dbb) if ok else
               "双后端几何不一致：SW %s vs b123d %s（rel=%.4f%%，bbox差 %.3f mm）" % (sw_vol, b_vol, dvol * 100, dbb),
    })
    return res
