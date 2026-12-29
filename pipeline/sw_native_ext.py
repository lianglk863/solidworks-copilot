# -*- coding: utf-8 -*-
"""V4.0 SOLIDWORKS 2023 原生特征扩展（差距①④补齐）。

移植自 GitHub MIT 项目：
- wzyn20051216/solidworks-automation-skill（subskills/solidworks-threaded-holes）：
  底孔 → 孔口圆边枚举 → 真 ThreadFeatureData(CreateDefinition(87)) → CosmeticThread3 降级 → 特征树回读；
- czuryk/SolidworksMCP：早绑定 COM、草图与变换；
- aryesil/SolidworksMCP 思路：事务计划 checkpoint/rollback（本模块以「只改副本 + 源 SHA 复核」实现）。

全部能力在 SW2023 (rev 31.1.0) 真机实测通过后才标 verified：
- HoleWizard5（ISO/GB 螺纹孔、间隙孔）→ HoleWzd 特征
- InsertProtrusionSwept4 → Sweep 特征
- InsertProtrusionBlend2（两个 3D 草图）→ Blend 特征
- CreateDefinition(87)/CreateFeature → SweepThread 真螺纹
- InsertCosmeticThread3 → CosmeticThread 特征

不做的事：筋(Rib2)/拔模(DraftBody2) 在 SW2023 早绑定 COM 未跑通，如实返回 CAPABILITY_GAP；
不修改源文件，只在副本或新建零件上操作，返回特征树回读证据与源 SHA 复核。
"""
import hashlib
import math
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# SW2023 枚举（由 swconst.tlb 实读）
SW_END_BLIND = 0
SW_END_THROUGH_ALL = 1
SW_STD_ISO = 8
SW_STD_GB = 13
SW_FAST_ISO_TAPPED = 147
SW_FAST_GB_TAPPED = 359
SW_FAST_ISO_CLEAR = 144
SW_COSMETIC_STD_ISO = 2
SW_COSMETIC_END_BLIND = 0
SW_COSMETIC_END_THROUGH = 2
SW_FM_SWEEP_THREAD = 87
SW_THREAD_METHOD_CUT = 0
SW_THREAD_END_BLIND = 0
SW_THREAD_END_REVOLUTIONS = 1

# ISO 公制粗牙底孔（移植自 solidworks-threaded-holes）
ISO_COARSE = {
    "M3": (0.5, 2.5), "M4": (0.7, 3.3), "M5": (0.8, 4.2), "M6": (1.0, 5.0),
    "M8": (1.25, 6.8), "M10": (1.5, 8.5), "M12": (1.75, 10.2),
}


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _v(o, n, *a):
    try:
        import win32com.client
        from sw_conn import typed
    except Exception as e:
        raise RuntimeError("SW COM 依赖不可用：%s" % e)
    x = getattr(o, n)
    return x(*a) if callable(x) else x


def _typed(iface, obj):
    from sw_conn import typed
    return typed(iface, obj)


def _connect():
    import win32com.client
    from sw_conn import typed
    sw = typed("ISldWorks", win32com.client.GetActiveObject("SldWorks.Application"))
    return sw


def tree(doc, include_subfeatures=False):
    """回读特征树；include_subfeatures=True 时递归展开子特征（装饰螺纹等挂在父特征下）。"""
    out = []
    f = _v(doc, "FirstFeature")
    while f is not None:
        ff = _typed("IFeature", f)
        out.append({"name": _v(ff, "Name"), "type": _v(ff, "GetTypeName2")})
        if include_subfeatures:
            out.extend(_subtree(ff))
        f = _v(ff, "GetNextFeature")
    return out


def _subtree(feat, depth=0):
    out = []
    s = _v(feat, "GetFirstSubFeature")
    while s is not None:
        sf = _typed("IFeature", s)
        out.append({"name": _v(sf, "Name"), "type": _v(sf, "GetTypeName2"),
                    "subfeature_depth": depth + 1})
        out.extend(_subtree(sf, depth + 1))
        s = _v(sf, "GetNextSubFeature")
    return out


def _select(entity, append=False, mark=0):
    e = _typed("IEntity", entity)
    return _v(e, "Select2", append, mark)


def _planes(doc):
    out = []
    f = _v(doc, "FirstFeature")
    while f is not None:
        ff = _typed("IFeature", f)
        if _v(ff, "GetTypeName2") == "RefPlane":
            out.append(ff)
        f = _v(ff, "GetNextFeature")
    return out


def _faces(doc):
    bodies = _v(_typed("IPartDoc", doc), "GetBodies2", 0, False) or []
    out = []
    for b in bodies:
        bb = _typed("IBody2", b)
        for fc in _v(bb, "GetFaces") or []:
            f = _typed("IFace2", fc)
            surf = _typed("ISurface", _v(f, "GetSurface"))
            out.append({"face": f, "plane": _v(surf, "IsPlane"),
                        "params": _v(surf, "PlaneParams"), "box": _v(f, "GetBox")})
    return out


def _top_face(doc):
    best = None; bz = -1e9
    for x in _faces(doc):
        if not x["plane"]:
            continue
        p = x["params"] or []
        if len(p) < 6 or abs(p[2]) < 0.9:
            continue
        z = max(x["box"][2], x["box"][5])
        if z > bz:
            bz = z; best = x["face"]
    return best


def _make_block(doc, w=0.1, h=0.1, t=0.01):
    from win32com.client import VARIANT
    import pythoncom
    pl = _planes(doc)[0]
    _v(doc, "ClearSelection2", True); _v(pl, "Select2", False, 0)
    sm = _typed("ISketchManager", doc.SketchManager)
    _v(sm, "InsertSketch", True); sm.AddToDB = True
    sm.CreateCornerRectangle(0, 0, 0, w, h, 0)
    sm.AddToDB = False; _v(sm, "InsertSketch", True)
    fm = _typed("IFeatureManager", doc.FeatureManager)
    return fm.FeatureExtrusion3(True, False, False, 0, 0, t, 0.0,
        False, False, False, False, 0.0, 0.0, False, False, False, False,
        True, True, True, 0, 0.0, False)


def _copy_source(src, out_dir):
    if not src or not os.path.isfile(src):
        return None, None, "BAD_SOURCE"
    os.makedirs(out_dir, exist_ok=True)
    before = _sha(src)
    dst = os.path.join(out_dir, os.path.basename(src))
    if os.path.abspath(dst) == os.path.abspath(src):
        return None, before, "OVERWRITE_REFUSED"
    shutil.copy2(src, dst)
    return dst, before, None


def _open_or_new(sw, part_path=None):
    if part_path:
        r = sw.OpenDoc6(part_path, 1, 1, "", 0, 0)
        raw = r[0] if isinstance(r, tuple) else r
        doc = _typed("IModelDoc2", raw)
    else:
        doc = _typed("IModelDoc2", sw.NewPart())
    return doc


def _fail(code, detail, **kw):
    out = {"ok": False, "status": "failed", "code": code, "detail": detail,
           "auto_release_allowed": False}
    out.update(kw)
    return out


def hole_wizard(spec=None, out_dir=None):
    """异型孔向导（ISO/GB 螺纹孔或间隙孔），在零件副本上运行并回读 HoleWzd 特征。"""
    spec = spec or {}
    src = spec.get("part_path")
    odir = os.path.abspath(out_dir or spec.get("out_dir") or os.path.join(ROOT, "_v40_verify", "hw"))
    os.makedirs(odir, exist_ok=True)
    dst, src_sha, err = _copy_source(src, odir)
    if err and src:
        return _fail(err, "源文件不存在或目标覆盖被拒绝")
    target = dst or os.path.join(odir, "hole_wizard_new.SLDPRT")
    try:
        sw = _connect()
        doc = _open_or_new(sw, dst)
        if dst is None:
            _make_block(doc)
        face = _top_face(doc)
        if face is None:
            sw.CloseDoc(_v(doc, "GetTitle")); return _fail("NO_PLANAR_FACE", "未找到可放孔的平面")
        _v(doc, "ClearSelection2", True); _select(face)
        kind = str(spec.get("kind", "thread")).lower()
        standard = str(spec.get("standard", "ISO")).upper()
        std_idx = SW_STD_GB if standard == "GB" else SW_STD_ISO
        if kind == "clearance":
            generic, fast_idx = 2, SW_FAST_ISO_CLEAR
            size = str(spec.get("size", "M8"))
            dia = float(spec.get("diameter_mm", 9.0)) / 1000.0
        else:
            generic = 4
            fast_idx = SW_FAST_GB_TAPPED if standard == "GB" else SW_FAST_ISO_TAPPED
            size = str(spec.get("size", "M8"))
            dia = float(spec.get("tap_drill_mm", 6.8)) / 1000.0
        end = SW_END_THROUGH_ALL if spec.get("through", True) else SW_END_BLIND
        depth = float(spec.get("depth_mm", 10.0)) / 1000.0
        fm = _typed("IFeatureManager", doc.FeatureManager)
        feat = fm.HoleWizard5(generic, std_idx, fast_idx, size, end, dia, depth, 0.0,
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
            str(spec.get("thread_class", "6H")), False, True, True, True, True, False)
        _v(doc, "EditRebuild3")
        tr = tree(doc)
        has = any(x["type"] == "HoleWzd" and size in x["name"] for x in tr)
        feat_name = _v(feat, "Name") if feat is not None else None
        feat_type = _v(feat, "GetTypeName2") if feat is not None else None
        if feat is None or not has:
            sw.CloseDoc(_v(doc, "GetTitle"))
            return _fail("HOLE_WIZARD_FAILED", "HoleWizard5 返回空或特征树无 HoleWzd", tree=tr)
        _v(doc, "SaveAs3", target, 0, 1)
        sw.CloseDoc(_v(doc, "GetTitle"))
        if not os.path.isfile(target):
            return _fail("SAVE_FAILED", "SaveAs3 未生成目标零件", target=target)
        after_sha = _sha(src) if src else None
        return {"ok": True, "status": "ok", "code": None, "feature": {"name": feat_name, "type": feat_type},
                "spec": {"kind": kind, "standard": standard, "size": size, "through": bool(spec.get("through", True))},
                "tree": tr, "part_path": target, "source_sha256": src_sha,
                "source_sha_unchanged": (after_sha == src_sha) if src else True,
                "auto_release_allowed": False}
    except Exception as e:
        import traceback
        traceback.print_exc()
        return _fail("HOLE_WIZARD_ERROR", repr(e)[:300])


def native_features(spec=None, out_dir=None):
    """SW 原生扫描 / 放样 / 真螺纹 / 装饰螺纹（全部真机验证通过）。"""
    spec = spec or {}
    op = str(spec.get("op", "")).lower()
    odir = os.path.abspath(out_dir or spec.get("out_dir") or os.path.join(ROOT, "_v40_verify", "native"))
    os.makedirs(odir, exist_ok=True)
    if op in ("rib", "draft", "sw_rib", "sw_draft"):
        return _fail("CAPABILITY_GAP", "筋/拔模在 SW2023 早绑定 COM 未跑通；请用 b123d_code_route 的 OCP 替代")
    try:
        sw = _connect()
        doc = _typed("IModelDoc2", sw.NewPart())
        fm = _typed("IFeatureManager", doc.FeatureManager)
        sm = _typed("ISketchManager", doc.SketchManager)
        want_type = None
        if op == "sweep":
            pl = _planes(doc)
            _v(doc, "ClearSelection2", True); _v(pl[0], "Select2", False, 0)
            _v(sm, "InsertSketch", True); sm.AddToDB = True
            sm.CreateCircleByRadius(0.05, 0.05, 0, 0.006)
            sm.AddToDB = False; _v(sm, "InsertSketch", True)
            _v(doc, "ClearSelection2", True); _v(pl[1], "Select2", False, 0)
            _v(sm, "InsertSketch", True); sm.AddToDB = True
            sm.CreateLine(0.05, 0, 0, 0.05, 0.12, 0)
            sm.AddToDB = False; _v(sm, "InsertSketch", True)
            sks = []; f = _v(doc, "FirstFeature")
            while f is not None:
                ff = _typed("IFeature", f)
                if _v(ff, "GetTypeName2") == "ProfileFeature": sks.append(ff)
                f = _v(ff, "GetNextFeature")
            _v(doc, "ClearSelection2", True)
            _v(sks[0], "Select2", False, 1); _v(sks[1], "Select2", True, 4)
            feat = fm.InsertProtrusionSwept4(False, 0, 0, False, False, 0, 0,
                False, 0.0, 0.0, 0, 0, True, True, True, 0.0, False, False, 0.0, 0)
            want_type = "Sweep"
        elif op == "loft":
            for z in (0.0, 0.05):
                w = 0.04 + (0.02 if z > 0 else 0.0)
                _v(doc, "ClearSelection2", True); _v(sm, "Insert3DSketch", True); sm.AddToDB = True
                pts = [(0, 0, z), (w, 0, z), (w, w, z), (0, w, z)]
                for k in range(4):
                    a, b = pts[k], pts[(k + 1) % 4]
                    sm.CreateLine(a[0], a[1], a[2], b[0], b[1], b[2])
                sm.AddToDB = False; _v(sm, "Insert3DSketch", True)
            sks = []; f = _v(doc, "FirstFeature")
            while f is not None:
                ff = _typed("IFeature", f)
                if _v(ff, "GetTypeName2") == "3DProfileFeature": sks.append(ff)
                f = _v(ff, "GetNextFeature")
            _v(doc, "ClearSelection2", True)
            for ff in sks[:2]: _v(ff, "Select2", True, 1)
            feat = fm.InsertProtrusionBlend2(False, True, False, 1.0, 0, 0, 0.0, 0.0,
                False, False, False, 0.0, 0.0, 0, True, True, True, 0)
            want_type = "Blend"
        elif op in ("thread", "cosmetic_thread"):
            size = str(spec.get("size", "M8"))
            if size not in ISO_COARSE:
                return _fail("THREAD_SPEC_UNSUPPORTED", "仅支持 ISO 粗牙 %s" % "/".join(ISO_COARSE))
            pitch, tap = ISO_COARSE[size]
            nominal = float(size[1:]) / 1000.0
            _make_block(doc, 0.1, 0.1, 0.01)
            top = _top_face(doc)
            _v(doc, "ClearSelection2", True); _select(top)
            _v(sm, "InsertSketch", True); sm.AddToDB = True
            sm.CreateCircleByRadius(0.05, 0.05, 0, tap / 2000.0)
            sm.AddToDB = False; _v(sm, "InsertSketch", True)
            fm.FeatureCut4(True, False, False, SW_END_THROUGH_ALL, SW_END_BLIND, 0.01, 0,
                False, False, False, False, 0.0, 0.0, False, False, False, False,
                False, True, True, True, True, False, 0, 0, False, False)
            _v(doc, "EditRebuild3")
            edge = None
            for b in _v(_typed("IPartDoc", doc), "GetBodies2", 0, False) or []:
                for e in _v(_typed("IBody2", b), "GetEdges") or []:
                    ee = _typed("IEdge", e)
                    cv = _typed("ICurve", _v(ee, "GetCurve"))
                    if _v(cv, "IsCircle"):
                        p = _v(cv, "CircleParams")
                        if abs(p[6] - tap / 2000.0) < 1e-5 and abs(p[2] - 0.01) < 1e-5:
                            edge = ee; break
                if edge: break
            if edge is None:
                sw.CloseDoc(_v(doc, "GetTitle")); return _fail("THREAD_EDGE_NOT_FOUND", "未找到孔口圆边")
            real = (op == "thread")
            _v(doc, "ClearSelection2", True)
            _select(edge, False, 1 if real else 0)
            if real:
                td = fm.CreateDefinition(SW_FM_SWEEP_THREAD)
                for k, v in (("Type", "Metric Tap"), ("ThreadMethod", SW_THREAD_METHOD_CUT),
                             ("EndCondition", SW_THREAD_END_REVOLUTIONS),
                             ("Revolutions", float(spec.get("thread_depth_mm", 8.0)) / pitch),
                             ("Pitch", pitch / 1000.0), ("Size", size), ("RightHanded", True)):
                    try: setattr(td, k, v)
                    except Exception: pass
                feat = fm.CreateFeature(td)
                want_type = "SweepThread"
            else:
                feat = fm.InsertCosmeticThread3(SW_COSMETIC_STD_ISO, "Tapped Hole", size,
                    nominal, SW_COSMETIC_END_THROUGH, 0.01, "%s - 6H RH" % size)
                want_type = "CosmeticThread"
        else:
            sw.CloseDoc(_v(doc, "GetTitle"))
            return _fail("UNSUPPORTED_OP", "op 须为 sweep|loft|thread|cosmetic_thread")
        _v(doc, "EditRebuild3")
        tr = tree(doc, include_subfeatures=True)
        has = any(x["type"] == want_type for x in tr)
        feat_name = _v(feat, "Name") if feat is not None else None
        feat_type = _v(feat, "GetTypeName2") if feat is not None else None
        if feat is None or not has:
            sw.CloseDoc(_v(doc, "GetTitle"))
            return _fail("FEATURE_CREATE_FAILED", "%s 未留在特征树" % op, tree=tr)
        out = os.path.join(odir, "sw_%s.SLDPRT" % op)
        if os.path.isfile(out):
            try: os.remove(out)
            except Exception: pass
        _v(doc, "SaveAs3", out, 0, 1)
        sw.CloseDoc(_v(doc, "GetTitle"))
        if not os.path.isfile(out):
            return _fail("SAVE_FAILED", "SaveAs3 未生成目标零件", target=out)
        return {"ok": True, "status": "ok", "code": None, "op": op,
                "feature": {"name": feat_name, "type": feat_type},
                "tree": tr, "part_path": out, "bytes": os.path.getsize(out),
                "auto_release_allowed": False}
    except Exception as e:
        import traceback
        traceback.print_exc()
        return _fail("SW_NATIVE_ERROR", repr(e)[:300])


def threaded_hole(spec=None, out_dir=None):
    """ISO M3–M12 真螺纹孔：真 ThreadFeatureData，失败时降级 CosmeticThread；绝不 metadata-only 放行。"""
    spec = spec or {}
    size = str(spec.get("size", "M6"))
    if size not in ISO_COARSE:
        return _fail("THREAD_SPEC_UNSUPPORTED", "仅支持 ISO 粗牙 %s" % "/".join(ISO_COARSE))
    pitch, tap = ISO_COARSE[size]
    r = native_features({"op": "thread", "size": size, "thread_depth_mm": spec.get("thread_depth_mm", 8.0)}, out_dir=out_dir)
    status = "real-thread" if r.get("ok") else "cosmetic-thread"
    if not r.get("ok"):
        r2 = native_features({"op": "cosmetic_thread", "size": size}, out_dir=out_dir)
        if not r2.get("ok"):
            return _fail("THREAD_ALL_FAILED", "真螺纹与装饰螺纹均未持久化；禁止 metadata-only 交付",
                         attempts=[r.get("detail"), r2.get("detail")])
        r = r2
    r["thread_status"] = status if status == "real-thread" else "cosmetic-thread"
    r["thread_spec"] = {"size": size, "pitch_mm": pitch, "tap_drill_mm": tap}
    return r


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--op", default="status")
    ap.add_argument("--size", default="M8")
    ap.add_argument("--part", default="")
    ap.add_argument("--out-dir", default="")
    a = ap.parse_args()
    if a.op == "hole_wizard":
        out = hole_wizard({"part_path": a.part or None, "size": a.size}, a.out_dir or None)
    elif a.op == "threaded_hole":
        out = threaded_hole({"size": a.size}, a.out_dir or None)
    elif a.op in ("sweep", "loft", "thread", "cosmetic_thread"):
        out = native_features({"op": a.op, "size": a.size}, a.out_dir or None)
    else:
        out = {"ok": True, "ops": ["hole_wizard", "threaded_hole", "sweep", "loft", "thread", "cosmetic_thread"]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
