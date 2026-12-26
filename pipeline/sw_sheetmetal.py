# -*- coding: utf-8 -*-
"""钣金建模（V3.4.0）：在 SolidWorks 真机新建零件并生成「基体法兰 + 边线法兰」。

- 基体法兰：草图矩形（闭合轮廓）→ IFeatureManager.InsertSheetMetalBaseFlange2，
  草图保持编辑态不退出（退出草图后真机返回 None），参数用 SolidWorks 官方示例的
  「无自定义折弯表 + 默认折弯系数」，成功判据：特征树出现 SMBaseFlange + SheetMetal +
  FlatPattern（自动生成平板型式），体积≈矩形面积×板厚。
- 边线法兰：选底板边线 → InsertSketchForEdgeFlange → EditSketch → SketchUseEdge →
  按官方示例画法兰轮廓（斜边梯形）→ InsertSheetMetalEdgeFlange2，成功判据：
  特征树出现 EdgeFlange 且体积增大、包围盒在法兰方向外扩。
- 只写 out_path 新文件（不覆盖已有文件）；返回结构 {ok,status,code,steps,final,text}。

真机验证记录（SW 2023 SP1.0，COM 31.1.0）：
  基体法兰 100×60×2mm → 12000 mm³，特征 钣金/基体-法兰1/平板型式；
  再加 y0 边 90° 长 20mm 边线法兰 → 17870.8 mm³，特征多出「边线-法兰1」(EdgeFlange)。
"""

import math
import os
import time

PLANES = ("top", "front", "right")
EDGES = ("y0", "y1", "x0", "x1")          # 底板四条边（按包围盒最小/最大侧）
MAX_FLANGES = 4
MAX_DIM_MM = 5000.0
MIN_DIM_MM = 1.0
MAX_FLANGE_MM = 1000.0
MIN_THICK_MM = 0.1
MAX_THICK_MM = 100.0
MAX_RADIUS_MM = 500.0

# InsertSheetMetalBaseFlange2 固定参数（非几何项，沿用 SolidWorks 官方示例 VBA）
_BF_FIXED = {
    "thicken_dir": False,        # 加厚方向（False 与示例一致：板厚朝 -Z）
    "extrude_dist1": 0.02,
    "extrude_dist2": 0.01,
    "flip_extru_dir": False,
    "end_condition1": 0,
    "end_condition2": 0,
    "dir_to_use": 1,
    "use_default_relief": False,
    "relief_type": 2,
    "relief_width": 0.0001,
    "relief_depth": 0.0001,
    "relief_ratio": 0.5,
    "use_relief_ratio": True,
    "merge": False,
    "use_feat_scope": True,
    "use_auto_select": True,
}

# 边线法兰选项：swInsertEdgeFlangeUseDefaultRadius(1) + UseDefaultRelief(128)
_EF_OPTIONS = 129
_BEND_OUTSIDE = 3                # swFlangePositionTypeBendOutside
_RELIEF_NONE = 4                 # swSheetMetalReliefNone
_INNER_VIRTUAL_SHARP = 2         # swFlangeDimTypeInnerVirtualSharp


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _num(v, lo, hi, label, errs, allow_zero=False):
    if not _is_num(v):
        errs.append("%s 必须是数字" % label)
        return None
    f = float(v)
    low_ok = (f >= lo) if allow_zero else (f > lo)
    if not low_ok or f > hi:
        errs.append("%s 超出范围（%s, %s]：%r" % (label, lo, hi, v))
        return None
    return f


def _chk_rect(rect, p, errs):
    if not isinstance(rect, dict):
        errs.append(p + " 必须是 {x0,y0,L,W} 对象（mm）")
        return None
    x0 = _num(rect.get("x0", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".x0", errs, allow_zero=True)
    y0 = _num(rect.get("y0", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".y0", errs, allow_zero=True)
    L = _num(rect.get("L"), MIN_DIM_MM, MAX_DIM_MM, p + ".L", errs)
    W = _num(rect.get("W"), MIN_DIM_MM, MAX_DIM_MM, p + ".W", errs)
    if None in (x0, y0, L, W):
        return None
    return {"x0": x0, "y0": y0, "L": L, "W": W}


def validate_spec(spec):
    """校验钣金规格，返回 (norm, errs)。纯函数，离线可测。"""
    errs = []
    if not isinstance(spec, dict):
        return None, ["spec 必须是对象：{thickness, bend_radius, plane, rect, flanges}"]
    plane = str(spec.get("plane") or "front").strip().lower()
    if plane not in PLANES:
        errs.append("plane 只能是 top/front/right")
    thickness = _num(spec.get("thickness"), MIN_THICK_MM, MAX_THICK_MM, "thickness", errs)
    bend_radius = _num(spec.get("bend_radius", 2.0), 0.0, MAX_RADIUS_MM, "bend_radius", errs, allow_zero=True)
    rect = _chk_rect(spec.get("rect"), "rect", errs)
    flanges = []
    raw_fl = spec.get("flanges")
    if raw_fl is not None:
        if not isinstance(raw_fl, list):
            errs.append("flanges 必须是数组（最多 %d 项）" % MAX_FLANGES)
        elif len(raw_fl) > MAX_FLANGES:
            errs.append("flanges 最多 %d 项" % MAX_FLANGES)
        else:
            for i, f in enumerate(raw_fl):
                p = "flanges[%d]" % i
                if not isinstance(f, dict):
                    errs.append(p + " 必须是对象")
                    continue
                edge = str(f.get("edge") or "").strip().lower()
                if edge not in EDGES:
                    errs.append(p + ".edge 只能是 y0/y1/x0/x1")
                length = _num(f.get("length"), MIN_DIM_MM, MAX_FLANGE_MM, p + ".length", errs)
                angle = _num(f.get("angle", 90.0), 1.0, 180.0, p + ".angle", errs)
                radius = _num(f.get("radius", 0.0), 0.0, MAX_RADIUS_MM, p + ".radius", errs, allow_zero=True)
                flanges.append({"edge": edge, "length": length, "angle": angle, "radius": radius})
    picked_edges = [x["edge"] for x in flanges if x.get("edge")]
    if len(picked_edges) != len(set(picked_edges)):
        errs.append("flanges 同一条边只能加一次")
    if errs:
        return None, errs
    return {"plane": plane, "thickness": thickness, "bend_radius": bend_radius, "rect": rect,
            "flanges": flanges}, []


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def _feat_names(r):
    return [f["name"] for f in r._model_feats()]


def _find_bottom_edge(r, edge_key, bb):
    """按「基体法兰刚完成时」的包围盒在底板底面上找指定边。

    y0=最小 y 侧沿 X 的边，x0=最小 x 侧沿 Y 的边；必须传基体法兰的包围盒（加过边线法兰后
    外包盒会被法兰轮廓撑大，用当前包围盒会找错边）。
    """
    xmin, ymin, zmin, xmax, ymax, zmax = bb
    tol = 0.4
    best = None
    for e in r._edges():
        try:
            a, b = r._edge_pts(e)
        except Exception:
            continue
        if abs(a[2] - b[2]) > tol:
            continue
        ax, ay, bx, by = a[0], a[1], b[0], b[1]
        if edge_key == "y0":
            cond = abs(ay - ymin) <= tol and abs(by - ymin) <= tol and abs(ax - bx) > 1.0
        elif edge_key == "y1":
            cond = abs(ay - ymax) <= tol and abs(by - ymax) <= tol and abs(ax - bx) > 1.0
        elif edge_key == "x0":
            cond = abs(ax - xmin) <= tol and abs(bx - xmin) <= tol and abs(ay - by) > 1.0
        else:  # x1
            cond = abs(ax - xmax) <= tol and abs(bx - xmax) <= tol and abs(ay - by) > 1.0
        if not cond:
            continue
        score = abs(a[2] - zmin)      # 优先选底面（z 最小）的边
        if best is None or score < best[0]:
            best = (score, e, a, b)
    return best


def _base_flange(r, d, fm, smd, spec):
    """建基体法兰（草图保持编辑态不退出）。返回特征名。"""
    rect = spec["rect"]
    smd.CreateCornerRectangle(rect["x0"] / 1000.0, rect["y0"] / 1000.0, 0.0,
                              (rect["x0"] + rect["L"]) / 1000.0, (rect["y0"] + rect["W"]) / 1000.0, 0.0)
    fx = _BF_FIXED
    ft = fm.InsertSheetMetalBaseFlange2(
        spec["thickness"] / 1000.0, fx["thicken_dir"], spec["bend_radius"] / 1000.0,
        fx["extrude_dist1"], fx["extrude_dist2"], fx["flip_extru_dir"],
        fx["end_condition1"], fx["end_condition2"], fx["dir_to_use"], None,
        fx["use_default_relief"], fx["relief_type"], fx["relief_width"], fx["relief_depth"],
        fx["relief_ratio"], fx["use_relief_ratio"], fx["merge"], fx["use_feat_scope"], fx["use_auto_select"])
    if ft is None:
        raise RuntimeError("InsertSheetMetalBaseFlange2 返回 None（基体法兰未生成）")
    name = str(_call(ft, "Name"))
    types = [f["type"] for f in r._model_feats()]
    if "SMBaseFlange" not in types:
        raise RuntimeError("调用返回 %s 但特征树没有 SMBaseFlange：%s" % (name, types))
    return name


def _add_flange(r, d, fm, smd, edge_obj, edge_key, length, angle_deg, radius_mm):
    """在 edge_obj 上加一条边线法兰（步骤同 SolidWorks 官方 Edge Flange 示例）。"""
    from sw_conn import typed
    from win32com.client import VARIANT
    angle = math.radians(angle_deg)
    names_before = set(_feat_names(r))
    vol0 = r._vol_mm3() or 0.0

    d.ClearSelection2(True)
    if not typed("IEntity", edge_obj).Select4(False, None):
        raise RuntimeError("选不中边 %s" % edge_key)
    skf = d.InsertSketchForEdgeFlange(edge_obj, angle, False)
    if skf is None:
        raise RuntimeError("InsertSketchForEdgeFlange 返回 None（边 %s）" % edge_key)
    if not skf.Select2(False, 0):
        raise RuntimeError("选不中新边线法兰草图")
    d.EditSketch()
    d.ClearSelection2(True)
    if not typed("IEntity", edge_obj).Select4(False, None):
        raise RuntimeError("编辑草图时选不中边 %s" % edge_key)
    if not smd.SketchUseEdge(False):
        raise RuntimeError("SketchUseEdge 失败")
    raw_sk = d.GetActiveSketch2()
    if raw_sk is None:
        raise RuntimeError("取不到活动草图")
    sk = typed("ISketch", raw_sk)
    segs = sk.GetSketchSegments() or []
    if not segs:
        raise RuntimeError("边线法兰草图里没有引用边线")
    ln0 = typed("ISketchLine", typed("ISketchSegment", segs[0]))
    p, q = ln0.GetStartPoint2(), ln0.GetEndPoint2()
    L = length / 1000.0
    size = abs(q.X - p.X)
    if size <= 1e-9:
        raise RuntimeError("引用边线长度异常：%r" % size)
    f1, f2 = 0.1, 1.25
    pts = [(p.X, p.Y), (p.X, p.Y + L), (p.X + f1 * size, p.Y + f2 * L),
           (q.X - f1 * size, p.Y + f2 * L), (q.X, p.Y + L), (q.X, q.Y)]
    d.SetAddToDB(True)
    d.SetDisplayWhenAdded(False)
    try:
        for k in range(len(pts) - 1):
            d.CreateLine2(pts[k][0], pts[k][1], 0.0, pts[k + 1][0], pts[k + 1][1], 0.0)
    finally:
        d.SetDisplayWhenAdded(True)
        d.SetAddToDB(False)
    d.InsertSketch2(True)

    vfe = VARIANT(pythoncom_vt_array_dispatch(), [typed("IEdge", edge_obj)._oleobj_])
    vsel = VARIANT(pythoncom_vt_array_dispatch(), [sk._oleobj_])
    ef = fm.InsertSheetMetalEdgeFlange2(vfe, vsel, _EF_OPTIONS, angle, radius_mm / 1000.0,
                                        _BEND_OUTSIDE, L, _RELIEF_NONE, 0.0, 0.0, 0.0,
                                        _INNER_VIRTUAL_SHARP, None)
    if ef is None:
        raise RuntimeError("InsertSheetMetalEdgeFlange2 返回 None（edge=%s）" % edge_key)
    new_name = str(_call(ef, "Name"))
    new_feats = [f for f in r._model_feats() if f["name"] not in names_before]
    new_types = [f["type"] for f in new_feats]
    if "EdgeFlange" not in new_types:
        raise RuntimeError("特征树未出现 EdgeFlange（新特征：%s）" % new_feats)
    vol1 = r._vol_mm3() or 0.0
    if vol1 <= vol0:
        raise RuntimeError("边线法兰后体积未增大：%s → %s" % (vol0, vol1))
    return new_name, new_types


def pythoncom_vt_array_dispatch():
    """延迟取 VARIANT 数组类型常量（离线 mock/校验不需要 pythoncom）。"""
    import pythoncom
    return pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH


def sheetmetal_build(spec, out_path, mock=False):
    """钣金自动建模：基体法兰 + 0..4 条边线法兰，保存为 out_path 新 .SLDPRT。"""
    norm, errs = validate_spec(spec)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "SPEC_INVALID", "errors": errs,
                "text": "钣金规格不合法，未执行：" + "；".join(errs)}
    if not out_path:
        return {"ok": False, "status": "needs_input", "code": "OUT_PATH_REQUIRED",
                "text": "缺少 out_path（新零件保存路径 .SLDPRT）"}
    out_path = os.path.abspath(str(out_path))
    if not out_path.lower().endswith(".sldprt"):
        return {"ok": False, "status": "needs_input", "code": "BAD_EXTENSION", "text": "out_path 必须是 .SLDPRT：%s" % out_path}
    if os.path.isdir(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUT_PATH_IS_DIR", "text": "out_path 是目录：%s" % out_path}
    if os.path.exists(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUTPUT_EXISTS", "text": "out_path 已存在，拒绝覆盖：%s" % out_path}
    if mock:
        steps = [{"i": 0, "type": "base_flange", "ok": True, "mock": True}]
        for i, fl in enumerate(norm["flanges"], start=1):
            steps.append({"i": i, "type": "edge_flange", "edge": fl["edge"], "ok": True, "mock": True})
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path, "steps": steps,
                "final": {"out_path": out_path, "saved": False},
                "text": "演练模式（mock）：基体法兰 + %d 条边线法兰，未连接 SolidWorks，未生成文件。" % len(norm["flanges"])}

    import sw_build
    import trust
    r = None
    try:
        import sw_conn
        sw = sw_conn.connect()
        r = sw_build._Runner(sw)
        r.new_part()
        d = r.d
        fm = r.fm()
        smd = r.sm()
        steps = []
        t0 = time.time()
        st = {"i": 0, "type": "base_flange", "ok": False}
        try:
            r._new_sketch(norm["plane"])
            st["feature"] = _base_flange(r, d, fm, smd, norm)
            st["ok"] = True
        except Exception as e:
            st["error"] = "%s" % (e,)
        st["vol_mm3"] = r._vol_mm3()
        st["bbox_mm"] = r._bbox_mm()
        st["elapsed_s"] = round(time.time() - t0, 2)
        steps.append(st)
        ok_base = st["ok"]
        base_bb = st.get("bbox_mm")
        if ok_base:
            for j, fl in enumerate(norm["flanges"], start=1):
                t1 = time.time()
                fs = {"i": j, "type": "edge_flange", "edge": fl["edge"], "length_mm": fl["length"],
                      "angle_deg": fl["angle"], "ok": False}
                try:
                    hit = _find_bottom_edge(r, fl["edge"], base_bb)
                    if hit is None:
                        raise RuntimeError("底板上找不到边 %s（底板包围盒 %s）" % (fl["edge"], base_bb))
                    fs["edge_pts_mm"] = [list(hit[2]), list(hit[3])]
                    name, types = _add_flange(r, d, fm, smd, hit[1], fl["edge"], fl["length"], fl["angle"], fl["radius"])
                    fs["feature"] = name
                    fs["feature_types"] = types
                    fs["ok"] = True
                except Exception as e:
                    fs["error"] = "%s" % (e,)
                fs["vol_mm3"] = r._vol_mm3()
                fs["bbox_mm"] = r._bbox_mm()
                fs["elapsed_s"] = round(time.time() - t1, 2)
                steps.append(fs)
                if not fs["ok"]:
                    break
        ok_all = all(s["ok"] for s in steps) and len(steps) == 1 + len(norm["flanges"])
        saved = False
        size = 0
        if ok_all:
            try:
                parent = os.path.dirname(out_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                saved = (d.SaveAs3(out_path, 0, 1) == 0) and os.path.isfile(out_path)
                size = os.path.getsize(out_path) if saved else 0
            except Exception as e:
                steps.append({"i": len(steps), "type": "save", "ok": False, "error": "%s" % (e,)})
                ok_all = False
        final = {"out_path": out_path, "saved": saved, "bytes": size, "vol_mm3": r._vol_mm3(),
                 "bbox_mm": r._bbox_mm(), "features": r._model_feats()}
        status = "ok" if (ok_all and saved) else ("needs_input" if not ok_all else "failed")
        done = sum(1 for s in steps if s.get("ok"))
        txt = "钣金建模%s：%d/%d 项成功%s；体积 %s mm³，包围盒 %s；特征树 %d 项。" % (
            "完成" if status == "ok" else "未完成", done, len(steps),
            ("，已保存 " + out_path) if saved else "，未保存",
            final["vol_mm3"], final["bbox_mm"], len(final["features"]))
        bad = [s for s in steps if not s.get("ok")]
        if bad:
            txt += " 失败：" + "；".join("%s:%s" % (s.get("type"), s.get("error")) for s in bad)
        return {"ok": status == "ok", "status": status, "out_path": out_path, "steps": steps,
                "final": final, "mock": False, "text": txt}
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "out_path": out_path, "steps": [], "mock": False,
                "text": ("SolidWorks 不可用，未建模：%s" % e) if st == "deck_only" else ("钣金建模异常：%r" % (e,))}
    finally:
        if r is not None:
            r.close()
