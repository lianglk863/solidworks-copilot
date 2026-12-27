# -*- coding: utf-8 -*-
"""FreeCAD 无头侧：TechDraw 工程图（三视图 + 剖视 + 尺寸）+ 干涉检查 + BOM。"""
import json
import os
import shutil
import sys
import tempfile
import traceback

import FreeCAD as App
import Part
import TechDraw

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fc_proxy  # noqa: F401  保证 FCStd 中参数化代理反序列化


def _safe_out(path, writer):
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    if path.isascii():
        writer(path)
    else:
        fd, tmp = tempfile.mkstemp(prefix="fc_draw_", suffix=os.path.splitext(path)[1])
        os.close(fd)
        try:
            writer(tmp)
            shutil.move(tmp, path)
        finally:
            if os.path.isfile(tmp):
                os.remove(tmp)


def _add_dim(doc, page, view, name, dim_type, edge_idx, x, y):
    d = doc.addObject("TechDraw::DrawViewDimension", name)
    d.Type = dim_type
    d.References2D = [(view, "Edge%d" % edge_idx)]
    d.X, d.Y = x, y
    page.addView(d)
    doc.recompute()
    val = None
    try:
        val = round(float(d.getRawValue()), 3)
    except Exception:
        val = None
    return {"name": name, "view": view.Name, "type": dim_type,
            "edge": edge_idx, "value_mm": val, "state": list(d.State)}


def build(payload):
    fcstd = payload.get("fcstd")
    out_dir = payload.get("out_dir") or tempfile.gettempdir()
    name = payload.get("name") or "fc_drawing"
    scale = float(payload.get("scale") or 0.12)
    title = payload.get("title") or "滚筒清理筛 参数化装配图"
    drw_no = payload.get("drawing_number") or "TCQY80-00-00"
    do_interference = bool(payload.get("interference", True))
    if not fcstd or not os.path.isfile(fcstd):
        return {"ok": False, "code": "FCSTD_MISSING", "text": "缺少 FCStd 输入：%r" % fcstd}

    doc = App.openDocument(fcstd)
    doc.UndoMode = 1
    doc.recompute()

    # FreeCAD 1.1(Windows) 用 data/Mod/TechDraw/Templates/ISO/；1.0 AppImage(Linux) 用 share/Mod/TechDraw/Templates/
    fcroot = os.path.dirname(App.getHomePath())
    tmpl_name = "A3_Landscape_ISO5457_minimal.svg"
    tmpl_cands = [
        os.path.join(fcroot, "data", "Mod", "TechDraw", "Templates", "ISO", tmpl_name),
        os.path.join(fcroot, "data", "Mod", "TechDraw", "Templates", tmpl_name),
        os.path.join(fcroot, "share", "Mod", "TechDraw", "Templates", "ISO", tmpl_name),
        os.path.join(fcroot, "share", "Mod", "TechDraw", "Templates", tmpl_name),
        os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates", tmpl_name),
    ]
    tmpl_path = next((p for p in tmpl_cands if os.path.isfile(p)), "")
    if not tmpl_path:
        import glob as _glob
        hits = _glob.glob(os.path.join(fcroot, "**", tmpl_name), recursive=True)
        tmpl_path = hits[0] if hits else tmpl_cands[0]
    if not os.path.isfile(tmpl_path):
        return {"ok": False, "code": "TECHDRAW_TEMPLATE_MISSING",
                "text": "未找到 TechDraw A3 模板：%r" % tmpl_cands}
    page = doc.addObject("TechDraw::DrawPage", "Sheet")
    tmpl = doc.addObject("TechDraw::DrawSVGTemplate", "A3Template")
    tmpl.Template = tmpl_path
    texts = dict(tmpl.EditableTexts)
    texts.update({
        "title": title, "drawing_number": drw_no, "scale": "1:%g" % (1.0 / scale),
        "creator": "SolidWorks Copilot / FreeCAD 1.1", "date_of_issue": "2026-12-27",
        "general_tolerances": "GB/T 1804-m", "part_material": "Q235B(参照,待确认)",
        "document_type": "装配图", "sheet_number": "1/1", "revision_index": "A",
    })
    tmpl.EditableTexts = texts
    page.Template = tmpl
    page.Scale = scale

    mode = payload.get("object_mode") or "auto"
    want = payload.get("view_objects") or ("DrumPerforation", "FlangeWithBoltHoles", "HoopArray")
    objs = [doc.getObject(n) for n in want]
    objs = [o for o in objs if o is not None and not o.Shape.isNull()]
    if not objs:
        # 通用模式（V3.9）：取依赖图的顶层实体（不再硬编码滚筒筛对象名）
        top = [o for o in doc.Objects
               if hasattr(o, "Shape") and not o.Shape.isNull() and not o.InList]
        if len(top) > 1:
            top = [max(top, key=lambda x: x.Shape.Volume)]
        objs = top
    if not objs:
        App.closeDocument(doc.Name)
        return {"ok": False, "code": "NO_SOLIDS", "text": "FCStd 中无有效最终实体"}
    bom_names = payload.get("bom_objects")
    if bom_names:
        bom_objs = [doc.getObject(n) for n in bom_names]
        bom_objs = [o for o in bom_objs if o is not None and hasattr(o, "Shape") and not o.Shape.isNull()]
        if not bom_objs:
            bom_objs = list(objs)
    else:
        bom_objs = list(objs)

    specs = [
        ("Front", "主视图", App.Vector(0, -1, 0), 105.0, 185.0),
        ("Right", "左视图", App.Vector(1, 0, 0), 285.0, 185.0),
        ("Top", "俯视图", App.Vector(0, 0, 1), 105.0, 80.0),
    ]
    views = {}
    for key, label, direction, x, y in specs:
        v = doc.addObject("TechDraw::DrawViewPart", "View_" + key)
        v.Source = objs
        v.Direction = direction
        v.X, v.Y = x, y
        v.Caption = label
        v.HardHidden = False
        page.addView(v)
        views[key] = v
    doc.recompute()

    # 剖视 A-A（沿轴向纵剖）
    sec = doc.addObject("TechDraw::DrawViewSection", "Section_AA")
    sec.BaseView = views["Front"]
    sec.SectionNormal = App.Vector(1, 0, 0)
    sec.Direction = App.Vector(1, 0, 0)
    bb0 = objs[0].Shape.BoundBox
    xmin, ymin, zmin, xmax, ymax, zmax = bb0.XMin, bb0.YMin, bb0.ZMin, bb0.XMax, bb0.YMax, bb0.ZMax
    for o in objs[1:]:
        b = o.Shape.BoundBox
        xmin, ymin, zmin = min(xmin, b.XMin), min(ymin, b.YMin), min(zmin, b.ZMin)
        xmax, ymax, zmax = max(xmax, b.XMax), max(ymax, b.YMax), max(zmax, b.ZMax)
    so = payload.get("section_origin") or [(xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0]
    sec.SectionOrigin = App.Vector(float(so[0]), float(so[1]), float(so[2]))
    sec.X, sec.Y = 285.0, 80.0
    sec.Caption = "A-A 剖视图"
    page.addView(sec)
    doc.recompute()

    # 自动尺寸标注：从主视/左视可见边中挑最长直线与最大圆弧
    dims = []
    for vkey in ("Front", "Right"):
        v = views[vkey]
        edges = v.getVisibleEdges()
        line_i, line_len = None, 0.0
        circ_i, circ_r = None, 0.0
        for i, e in enumerate(edges):
            cname = type(e.Curve).__name__
            if cname == "Line" and e.Length > line_len:
                line_i, line_len = i, e.Length
            elif cname == "Circle" and e.Curve.Radius > circ_r:
                circ_i, circ_r = i, e.Curve.Radius
        vx, vy = float(v.X), float(v.Y)
        if line_i is not None:
            dm = _add_dim(doc, page, v, "Dim_%s_L" % vkey, "Distance",
                          line_i, vx, vy - 52.0)
            if dm["value_mm"] and dm["value_mm"] > 0:
                dims.append(dm)
        if circ_i is not None:
            dm = _add_dim(doc, page, v, "Dim_%s_D" % vkey, "Diameter",
                          circ_i, vx + 58.0, vy + 30.0)
            if dm["value_mm"] and dm["value_mm"] > 0:
                dims.append(dm)

    # 导出 TechDraw 真投影 DXF + 各视图 SVG
    dxf_path = os.path.join(out_dir, name + ".dxf")
    _safe_out(dxf_path, lambda p: TechDraw.writeDXFPage(page, p))
    view_svgs = {}
    for vkey, v in list(views.items()) + [("Section_AA", sec)]:
        try:
            view_svgs[vkey] = TechDraw.viewPartAsSvg(v)
        except Exception as e:
            view_svgs[vkey] = "<!-- svg error: %s -->" % repr(e)

    # 装配干涉检查（精确 B-Rep 布尔交集体积）
    interference = {"checked": False, "pairs": [], "max_overlap_mm3": 0.0}
    if do_interference:
        solids = []
        for o in bom_objs:
            sh = o.Shape
            parts = sh.Solids if len(sh.Solids) > 1 else [sh]
            for i, s in enumerate(parts):
                solids.append((o.Name if len(parts) == 1 else "%s#%d" % (o.Name, i + 1), s))
        for i in range(len(solids)):
            for j in range(i + 1, len(solids)):
                n1, s1 = solids[i]
                n2, s2 = solids[j]
                if not s1.BoundBox.intersect(s2.BoundBox):
                    continue
                try:
                    ov = s1.common(s2).Volume
                except Exception:
                    ov = -1.0
                if ov > 1e-3:
                    interference["pairs"].append({"a": n1, "b": n2, "overlap_mm3": round(ov, 2)})
                    interference["max_overlap_mm3"] = max(interference["max_overlap_mm3"], round(ov, 2))
        interference["checked"] = True
        interference["solid_count"] = len(solids)
        interference["intersecting_pairs"] = len(interference["pairs"])

    # BOM 明细表
    bom = []
    for o in bom_objs:
        bb = o.Shape.BoundBox
        qty = int(o.Count) if (o.Name == "HoopArray" and hasattr(o, "Count")) else 1
        vol = o.Shape.Volume if qty == 1 else (o.Shape.Volume / qty)
        bom.append({"item": len(bom) + 1, "name": o.Label, "object": o.Name,
                    "qty": qty, "volume_each_mm3": round(vol, 1),
                    "bbox_mm": [round(bb.XLength, 1), round(bb.YLength, 1), round(bb.ZLength, 1)],
                    "material": "Q235B(参照,待确认)"})

    view_states = {k: list(v.State) for k, v in list(views.items()) + [("Section_AA", sec)]}
    App.closeDocument(doc.Name)
    return {"ok": True, "dxf": dxf_path, "dxf_bytes": os.path.getsize(dxf_path),
            "view_svgs": view_svgs, "view_states": view_states,
            "dimensions": dims, "bom": bom, "interference": interference,
            "template": tmpl_path, "editable_texts": texts, "scale": scale,
            "freeCAD_version": ".".join(App.Version()[:3])}


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        payload = json.load(f)
    try:
        r = build(payload)
    except Exception as e:
        r = {"ok": False, "code": "FC_DRAWING_FAILED", "text": repr(e),
             "trace": traceback.format_exc()[-2500:]}
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
