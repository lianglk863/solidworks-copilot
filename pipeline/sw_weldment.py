# -*- coding: utf-8 -*-
"""焊件建模（V3.4.0）：在 SolidWorks 真机新建零件并生成「结构构件（焊件）」。

流程（对应 SolidWorks 官方 Insert Structural Weldment 示例）：
  草图矩形（4 段线）→ InsertWeldmentFeature 建「焊件」文件夹 → 选中 4 段草图线 →
  CreateStructuralMemberGroup 填 Segments（须用 VARIANT 数组传 IDispatch，tuple 赋值会静默变 0 段）/
  Angle / CornerTreatmentType / MirrorProfile → InsertStructuralWeldment5(轮廓库路径,
  ConnectedSegmentsOption, AllowProtrusion, [组], 轮廓配置名) → 成功判据：特征树出现
  WeldMemberFeat、实体数 4、体积/包围盒符合方管截面×周长量级。

轮廓库根目录运行时读 `sw.GetUserPreferenceStringValue(29)`（swFileLocationsWeldmentProfiles，
本机为 C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS\\data\\weldment profiles），
`profile.file` 写相对根目录的 .sldlfp（如 `iso/square tube.sldlfp`），`profile.size` 写该
库文件里的配置名（如 `20 x 20 x 2`；留空用库默认配置）。

真机验证记录（SW 2023 SP1.0）：
  iso/square tube.sldlfp + 200×100 矩形草图 → 4 根方管 80220.91 mm³、包围盒 [-10,-10,-10,210,110,10]、
  实体 4、特征 焊件(WeldmentFeature)+WeldMemberFeat；带配置名 `20 x 20 x 2` 名称含配置名；保存 138414 B。
"""

import math
import os

PLANES = ("top", "front", "right")
MAX_DIM_MM = 5000.0
MIN_DIM_MM = 1.0
MAX_SIZE_LEN = 60
MAX_ANGLE_DEG = 360.0
CORNERS = {"miter": 1, "butt1": 2, "butt2": 3, "none": 0}   # swSolidworksWeldmentEndCondOptions_e
CONNECTED = {"simple_cut": 1}                                # swConnectedSegmentsOption_e
DEFAULT_PROFILE_ROOT = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\data\weldment profiles"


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


def _chk_profile(prof, errs):
    if isinstance(prof, str):
        prof = {"file": prof, "size": ""}
    if not isinstance(prof, dict):
        errs.append("profile 必须是 {file, size} 对象或相对路径字符串")
        return None
    f = str(prof.get("file") or "").strip().replace("\\", "/")
    if not f or not f.lower().endswith(".sldlfp"):
        errs.append("profile.file 必须是 .sldlfp 相对路径（如 iso/square tube.sldlfp）")
    elif f.startswith("/") or ".." in f.split("/") or ":" in f:
        errs.append("profile.file 必须是轮廓库根目录下的相对路径，不能带盘符或 ..")
    size = prof.get("size", "")
    if size is None:
        size = ""
    if not isinstance(size, str) or len(size) > MAX_SIZE_LEN:
        errs.append("profile.size 必须是字符串（≤%d 字符，轮廓库配置名）" % MAX_SIZE_LEN)
        size = ""
    return {"file": f, "size": size.strip()}


def validate_spec(spec):
    """校验焊件规格，返回 (norm, errs)。纯函数，离线可测。"""
    errs = []
    if not isinstance(spec, dict):
        return None, ["spec 必须是对象：{profile, plane, rect, corner, angle}"]
    plane = str(spec.get("plane") or "front").strip().lower()
    if plane not in PLANES:
        errs.append("plane 只能是 top/front/right")
    rect = _chk_rect(spec.get("rect"), "rect", errs)
    profile = _chk_profile(spec.get("profile"), errs)
    corner = str(spec.get("corner") or "miter").strip().lower()
    if corner not in CORNERS:
        errs.append("corner 只能是 miter/butt1/butt2/none")
    angle = _num(spec.get("angle", 0.0), 0.0, MAX_ANGLE_DEG, "angle", errs, allow_zero=True)
    connected = str(spec.get("connected") or "simple_cut").strip().lower()
    if connected not in CONNECTED:
        errs.append("connected 只能是 simple_cut")
    mirror = spec.get("mirror_profile", True)
    if not isinstance(mirror, bool):
        errs.append("mirror_profile 必须是布尔值")
    protrude = spec.get("allow_protrusion", False)
    if not isinstance(protrude, bool):
        errs.append("allow_protrusion 必须是布尔值")
    if errs:
        return None, errs
    return {"plane": plane, "rect": rect, "profile": profile, "corner": corner, "corner_code": CORNERS[corner],
            "angle": angle, "connected": connected, "connected_code": CONNECTED[connected],
            "mirror_profile": mirror, "allow_protrusion": protrude}, []


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def _profile_root(sw):
    try:
        root = str(sw.GetUserPreferenceStringValue(29) or "")
    except Exception:
        root = ""
    if root and os.path.isdir(root):
        return root
    return DEFAULT_PROFILE_ROOT


def _profile_path(sw, rel_file):
    root = _profile_root(sw)
    path = os.path.join(root, *rel_file.split("/"))
    return path, os.path.isfile(path)


def weldment_build(spec, out_path, mock=False):
    """焊件自动建模：矩形草图 → 焊件 + 结构构件（单组全部 4 段），保存为 out_path 新 .SLDPRT。"""
    norm, errs = validate_spec(spec)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "SPEC_INVALID", "errors": errs,
                "text": "焊件规格不合法，未执行：" + "；".join(errs)}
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
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path,
                "steps": [{"i": 0, "type": "weldment", "profile": norm["profile"], "ok": True, "mock": True}],
                "final": {"out_path": out_path, "saved": False},
                "text": "演练模式（mock）：焊件规格合法（%s），未连接 SolidWorks，未生成文件。" % norm["profile"]["file"]}

    import sw_build
    import trust
    r = None
    try:
        import sw_conn
        from sw_conn import typed
        from win32com.client import VARIANT
        import pythoncom
        sw = sw_conn.connect()
        prof_path, exists = _profile_path(sw, norm["profile"]["file"])
        if not exists:
            return {"ok": False, "status": "needs_input", "code": "PROFILE_NOT_FOUND",
                    "text": "找不到焊件轮廓库文件：%s" % prof_path}
        r = sw_build._Runner(sw)
        r.new_part()
        d = r.d
        fm = r.fm()
        smd = r.sm()
        steps = []
        st = {"i": 0, "type": "weldment", "ok": False, "profile_path": prof_path,
              "size": norm["profile"]["size"], "corner": norm["corner"]}
        try:
            r._new_sketch(norm["plane"])
            rc = norm["rect"]
            x0, y0 = rc["x0"] / 1000.0, rc["y0"] / 1000.0
            x1, y1 = (rc["x0"] + rc["L"]) / 1000.0, (rc["y0"] + rc["W"]) / 1000.0
            segs = []
            for a, b in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
                s = smd.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
                if s is None:
                    raise RuntimeError("草图线创建失败：%s→%s" % (a, b))
                segs.append(s)
            smd.InsertSketch(True)          # 退出草图，后续按对象 Select4
            fw = fm.InsertWeldmentFeature()
            if fw is None:
                raise RuntimeError("InsertWeldmentFeature 返回 None")
            st["weldment_folder"] = str(_call(fw, "Name"))
            d.ClearSelection2(True)
            picked = 0
            for s in segs:
                ok = s.Select4(picked > 0, None)
                if ok:
                    picked += 1
            if picked != len(segs):
                raise RuntimeError("草图段选择不全：%d/%d" % (picked, len(segs)))
            selmgr = typed("ISelectionMgr", d.SelectionManager)
            objs = []
            for i in range(picked):
                o = selmgr.GetSelectedObject6(i + 1, 0)
                if o is None:
                    raise RuntimeError("取不到第 %d 个选中草图段" % (i + 1))
                objs.append(typed("ISketchSegment", o)._oleobj_)
            g = fm.CreateStructuralMemberGroup()
            if g is None:
                raise RuntimeError("CreateStructuralMemberGroup 返回 None")
            g.Segments = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, objs)
            g.Angle = math.radians(norm["angle"])
            g.ApplyCornerTreatment = norm["corner"] != "none"
            g.CornerTreatmentType = norm["corner_code"]
            g.MirrorProfile = norm["mirror_profile"]
            g.MirrorProfileAxis = 2          # swMirrorProfileOrAlignmentAxis_Vertical
            g.GapWithinGroup = 0.0
            seg_count = int(g.GetSegmentsCount())
            st["segments"] = seg_count
            if seg_count != picked:
                raise RuntimeError("结构构件组只接收了 %d/%d 段草图线" % (seg_count, picked))
            groups = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [g._oleobj_])
            ft = fm.InsertStructuralWeldment5(prof_path, norm["connected_code"], norm["allow_protrusion"],
                                              groups, norm["profile"]["size"])
            if ft is None:
                raise RuntimeError("InsertStructuralWeldment5 返回 None（轮廓 %s，配置 %r）" % (prof_path, norm["profile"]["size"]))
            st["feature"] = str(_call(ft, "Name"))
            feats = r._model_feats()
            member = [f for f in feats if f["type"] == "WeldMemberFeat"]
            if not member:
                raise RuntimeError("特征树未出现 WeldMemberFeat：%s" % [f["type"] for f in feats])
            bodies = typed("IPartDoc", d).GetBodies2(0, True) or []
            st["bodies"] = len(bodies)
            st["ok"] = True
        except Exception as e:
            st["error"] = "%s" % (e,)
        final = {"out_path": out_path, "saved": False, "bytes": 0, "vol_mm3": r._vol_mm3(),
                 "bbox_mm": r._bbox_mm(), "features": r._model_feats()}
        saved = False
        if st["ok"]:
            try:
                parent = os.path.dirname(out_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                saved = (d.SaveAs3(out_path, 0, 1) == 0) and os.path.isfile(out_path)
                final["saved"] = saved
                final["bytes"] = os.path.getsize(out_path) if saved else 0
            except Exception as e:
                st["ok"] = False
                st["error"] = "保存失败：%s" % (e,)
        steps.append(st)
        status = "ok" if (st["ok"] and saved) else ("needs_input" if not st["ok"] else "failed")
        txt = "焊件建模%s：%s；轮廓 %s（配置 %r）；体积 %s mm³，包围盒 %s，实体 %s 个，特征树 %d 项%s。" % (
            "完成" if status == "ok" else "未完成",
            ("成功" if st["ok"] else ("失败：" + str(st.get("error")))),
            norm["profile"]["file"], norm["profile"]["size"], final["vol_mm3"], final["bbox_mm"],
            st.get("bodies"), len(final["features"]),
            ("，已保存 " + out_path) if saved else "，未保存")
        return {"ok": status == "ok", "status": status, "out_path": out_path, "steps": steps,
                "final": final, "mock": False, "text": txt}
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "out_path": out_path, "steps": [], "mock": False,
                "text": ("SolidWorks 不可用，未建模：%s" % e) if st == "deck_only" else ("焊件建模异常：%r" % (e,))}
    finally:
        if r is not None:
            r.close()
