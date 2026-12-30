# -*- coding: utf-8 -*-
"""V4.1 SOLIDWORKS 2023 工程图派生视图（剖视 / 局部放大 / 向视）。

真机定位到的三个必要条件（V3.x 失败根因）：
1. NewDocument 用 ANSI/ISO/DIN .drwdot 模板 + PaperSize=8(A3)；gb.drwdot 在本机返回 None；
2. CreateDrawViewFromModelView3 的视图名使用本地化名称 "*前视"（英文 "*Front" 返回 None）；
3. 派生视图前须 ActivateView(base_view_name)，用 ISketchSegment.Select4 选中刚画的剖切线/圆/向视基线，
   再调用 CreateSectionViewAt5 / CreateDetailViewAt4 / CreateAuxiliaryViewAt2。

不修改源零件；输出副本 .SLDDRW，冷重开回读视图 Type（1 图纸 / 7 模板 / 2 剖视 / 3 局部 / 5 向视）。
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline.sw_native_ext import _connect, _typed, _v, _make_block, _sha, _fail


def find_template(prefer=("ansi.drwdot", "iso.drwdot", "din.drwdot")):
    base = r"C:/Program Files/SOLIDWORKS Corp/SOLIDWORKS/data/templates"
    for name in prefer:
        p = os.path.join(base, name)
        if os.path.isfile(p):
            return p
    c = glob.glob(base + "/*.drwdot")
    return c[0] if c else None


def create_base_part(sw, out_dir):
    """无源零件时生成一个带双孔的测试零件，保证派生视图链路可独立复现。"""
    doc = _typed("IModelDoc2", sw.NewPart())
    _make_block(doc, 0.12, 0.08, 0.02)
    top = None
    for b in (_v(_typed("IPartDoc", doc), "GetBodies2", 0, False) or []):
        for fc in (_v(_typed("IBody2", b), "GetFaces") or []):
            f = _typed("IFace2", fc)
            surf = _typed("ISurface", _v(f, "GetSurface"))
            p = _v(surf, "PlaneParams") or []
            if _v(surf, "IsPlane") and len(p) >= 6 and abs(p[2]) > 0.9 and p[5] > 0.015:
                top = f; break
    if top is not None:
        _v(doc, "ClearSelection2", True)
        _v(_typed("IEntity", top), "Select2", False, 0)
        sm = _typed("ISketchManager", doc.SketchManager)
        _v(sm, "InsertSketch", True); sm.AddToDB = True
        sm.CreateCircleByRadius(0.03, 0.04, 0, 0.0055)
        sm.CreateCircleByRadius(0.09, 0.04, 0, 0.0055)
        sm.AddToDB = False; _v(sm, "InsertSketch", True)
        fm = _typed("IFeatureManager", doc.FeatureManager)
        fm.FeatureCut4(True, False, False, 1, 0, 0.012, 0,
            False, False, False, False, 0.0, 0.0, False, False, False, False,
            False, True, True, True, True, False, 0, 0, False, False)
        doc.EditRebuild3()
    part_path = os.path.join(out_dir, "derived_base.SLDPRT")
    if os.path.isfile(part_path):
        os.remove(part_path)
    _v(doc, "SaveAs3", part_path, 0, 1)
    sw.CloseDoc(_v(doc, "GetTitle"))
    return part_path


def derived_views(spec=None, out_dir=None):
    """创建剖视/局部放大/向视并回读视图类型。spec 可指定 part_path、views 子集、base_view_name。"""
    spec = spec or {}
    odir = os.path.abspath(out_dir or spec.get("out_dir") or os.path.join(ROOT, "_v41_verify", "views"))
    os.makedirs(odir, exist_ok=True)
    tpl = spec.get("template") or find_template()
    if not tpl:
        return _fail("DRAWING_TEMPLATE_MISSING", "未找到 .drwdot 工程图模板")
    want = set(spec.get("views") or ("section", "detail", "auxiliary"))
    try:
        sw = _connect()
        part_path = spec.get("part_path")
        src_sha = None
        if part_path and os.path.isfile(part_path):
            src_sha = _sha(part_path)
        else:
            part_path = create_base_part(sw, odir)
        doc = _typed("IModelDoc2", sw.NewDocument(tpl, 8, 0.420, 0.297))
        if doc is None:
            return _fail("DRAWING_NEW_FAILED", "NewDocument 返回 None：%s" % tpl)
        dd = _typed("IDrawingDoc", doc)
        base_name = spec.get("base_view_name") or "*前视"
        view = dd.CreateDrawViewFromModelView3(part_path, base_name, 0.10, 0.15, 0)
        if view is None:
            for alt in ("*Front", "*Isometric", "*等轴测", "*Top"):
                view = dd.CreateDrawViewFromModelView3(part_path, alt, 0.10, 0.15, 0)
                if view is not None:
                    base_name = alt; break
        if view is None:
            return _fail("BASE_VIEW_FAILED", "CreateDrawViewFromModelView3 未能创建主视图")
        vname = _v(view, "Name")
        sm = _typed("ISketchManager", doc.SketchManager)
        made = {}
        for kind in ("section", "detail", "auxiliary"):
            if kind not in want:
                continue
            dd.ActivateView(vname)
            _v(doc, "ClearSelection2", True)
            if kind == "section":
                seg = sm.CreateLine(0.06, 0.11, 0, 0.06, 0.19, 0)
                if seg is not None:
                    _v(_typed("ISketchSegment", seg), "Select4", False, None)
                r = dd.CreateSectionViewAt5(0.25, 0.15, 0, "A", 0, None, 0.0)
            elif kind == "detail":
                seg = sm.CreateCircleByRadius(0.10, 0.15, 0, 0.015)
                if seg is not None:
                    _v(_typed("ISketchSegment", seg), "Select4", False, None)
                r = dd.CreateDetailViewAt4(0.25, 0.24, 0, 0, 2.0, 1.0, "B", 1, True, False, False, 0)
            else:
                seg = sm.CreateLine(0.06, 0.09, 0, 0.14, 0.09, 0)
                if seg is not None:
                    _v(_typed("ISketchSegment", seg), "Select4", False, None)
                r = dd.CreateAuxiliaryViewAt2(0.10, 0.27, 0, False, "C", True, False)
            made[kind] = r is not None
        # 冷重开回读视图类型：1=Sheet, 7=Template, 2=Section, 3=Detail, 5=Auxiliary
        out_path = os.path.join(odir, "sw_derived_views.SLDDRW")
        if os.path.isfile(out_path):
            os.remove(out_path)
        _v(doc, "SaveAs3", out_path, 0, 1)
        sw.CloseDoc(_v(doc, "GetTitle"))
        ok_save = os.path.isfile(out_path) and os.path.getsize(out_path) > 0
        if not ok_save:
            return _fail("DRAWING_SAVE_FAILED", "SaveAs3 未生成目标工程图", target=out_path)
        r = sw.OpenDoc6(out_path, 3, 1, "", 0, 0)
        doc2 = _typed("IModelDoc2", r[0] if isinstance(r, tuple) else r)
        dd2 = _typed("IDrawingDoc", doc2)
        views = []
        cur = _v(dd2, "GetFirstView")
        while cur is not None:
            vv = _typed("IView", cur)
            views.append({"name": _v(vv, "Name"), "type": int(_v(vv, "Type"))})
            cur = _v(vv, "GetNextView")
        sw.CloseDoc(_v(doc2, "GetTitle"))
        types = [v["type"] for v in views]
        expect = {"section": 2, "detail": 3, "auxiliary": 5}
        verified = {k: (expect[k] in types) for k in want}
        ok = bool(ok_save) and all(verified.values())
        return {"ok": ok, "status": "ok" if ok else "failed",
                "code": "OK" if ok else "DERIVED_VIEW_READBACK_FAILED",
                "template": tpl, "base_view_name": base_name, "part": part_path,
                "source_sha256": src_sha, "made": made, "verified": verified,
                "views": views, "out": out_path, "auto_release_allowed": False}
    except Exception as e:
        return _fail("DERIVED_VIEWS_ERROR", repr(e)[:300])


if __name__ == "__main__":
    import json
    print(json.dumps(derived_views(), ensure_ascii=False, indent=1))
