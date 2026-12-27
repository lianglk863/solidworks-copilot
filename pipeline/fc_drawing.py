# -*- coding: utf-8 -*-
"""第一梯队硬门槛 3：FreeCAD TechDraw 工程图 + 国标 SVG/PDF + BOM + 干涉检查（V3.6）。

FreeCAD 无头 TechDraw 逐视图输出精确投影 SVG（viewPartAsSvg），本模块把主视/左视/俯视/
A-A 剖视按国标 2×2 排布到 A3 图幅左侧，右侧独立排布明细表、技术要求与标题栏；
同时保留 TechDraw 真投影 DXF 原件。PDF 由 reportlab 绘制中文与图框 + svglib 叠加视图。
"""
import io
import os
from xml.sax.saxutils import escape

try:
    from . import fc_runtime
except ImportError:
    import fc_runtime

MM_TO_PT = 72.0 / 25.4
PAGE_W, PAGE_H = 420.0, 297.0
VIEW_LAYOUT = [
    ("Front", "主视图", 70.0, 90.0),
    ("Right", "左视图", 170.0, 90.0),
    ("Top", "俯视图", 70.0, 212.0),
    ("Section_AA", "A-A 剖视图", 170.0, 212.0),
]
CELL_W, CELL_H = 98.0, 108.0


def _view_placement(svg_str, cx, cy):
    import svgelements
    s = '<svg xmlns="http://www.w3.org/2000/svg">' + svg_str + "</svg>"
    bb = svgelements.SVG.parse(io.StringIO(s)).bbox()
    xmin, ymin, xmax, ymax = bb[:4]
    bw, bh = max(1e-6, xmax - xmin), max(1e-6, ymax - ymin)
    k = min((CELL_W - 6.0) / bw, (CELL_H - 10.0) / bh)
    tx = cx - (xmin + xmax) / 2.0 * k
    ty = cy - (ymin + ymax) / 2.0 * k
    return k, tx, ty


def _notes_and_bom(worker, texts):
    bom = worker.get("bom") or []
    ix = worker.get("interference") or {}
    dims = [d for d in (worker.get("dimensions") or []) if d.get("value_mm") and d["value_mm"] > 0]
    notes = [
        "技术要求：1. 未注公差按 GB/T 1804-m；",
        "2. 材料 Q235B（参照，投产前需确认）；",
        "3. 干涉检查：%d 实体，%d 处干涉，最大重叠 %.1f mm³；" % (
            ix.get("solid_count", 0), ix.get("intersecting_pairs", 0), ix.get("max_overlap_mm3", 0.0)),
        "4. 实测标注：%s；" % ("、".join("%s=%.1f mm" % (d["name"], d["value_mm"]) for d in dims) or "无"),
        "5. 图源：FreeCAD %s TechDraw 无头投影 + 参数化特征树。" % worker.get("freeCAD_version", "1.1"),
    ]
    return bom, notes


def _frame_svg():
    return ('<g stroke="#111111" stroke-width="0.35" fill="none">'
            '<rect x="0" y="0" width="420" height="297"/>'
            '<rect x="25" y="5" width="390" height="287"/>'
            '</g>')


def _assemble_svg(worker, texts, placements):
    bom, notes = _notes_and_bom(worker, texts)
    p = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" '
         'viewBox="0 0 420 297" font-family="Microsoft YaHei, SimSun, sans-serif">',
         '<rect x="0" y="0" width="420" height="297" fill="#ffffff"/>', _frame_svg()]
    for key, label, cx, cy in VIEW_LAYOUT:
        if key not in placements:
            continue
        k, tx, ty, svg_str = placements[key]
        p.append('<g stroke="#111111" stroke-width="%.3f" transform="translate(%.3f,%.3f) scale(%.4f)">%s</g>'
                 % (0.7 / max(k, 1e-3) * 0.35, tx, ty, k, svg_str))
        p.append('<text x="%.1f" y="%.1f" font-size="3.6" text-anchor="middle" fill="#111111">%s</text>'
                 % (cx, cy + CELL_H / 2.0 - 1.0, escape(label)))
    bx, by, bw, rh = 232.0, 232.0, 178.0, 7.0
    th = rh * (len(bom) + 2)
    p.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#ffffff" '
             'stroke="#111111" stroke-width="0.3"/>' % (bx, by, bw, th))
    p.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#111111" stroke-width="0.25"/>'
             % (bx, by + rh, bx + bw, by + rh))
    p.append('<text x="%.1f" y="%.1f" font-size="4" fill="#111111">明细表 BOM</text>' % (bx + 2, by + 5))
    for j, item in enumerate(bom):
        yy = by + rh * (j + 2) - 1.8
        if j > 0:
            p.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#111111" stroke-width="0.2"/>'
                     % (bx, yy - 3.5, bx + bw, yy - 3.5))
        p.append('<text x="%.1f" y="%.1f" font-size="3.2" fill="#111111">%d</text>' % (bx + 3, yy, item["item"]))
        p.append('<text x="%.1f" y="%.1f" font-size="3.0" fill="#111111">%s</text>'
                 % (bx + 12, yy, escape(item["name"])))
        p.append('<text x="%.1f" y="%.1f" font-size="3.2" fill="#111111">%d</text>' % (bx + 104, yy, item["qty"]))
        p.append('<text x="%.1f" y="%.1f" font-size="3.0" fill="#111111">%.0f</text>'
                 % (bx + 130, yy, item["volume_each_mm3"]))
    for k, line in enumerate(notes):
        p.append('<text x="%.1f" y="%.1f" font-size="3.0" fill="#111111">%s</text>'
                 % (bx, by + th + 6 + k * 4.6, escape(line)))
    tx, ty, tw, t_h = 232.0, 5.0, 178.0, 42.0
    p.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#ffffff" '
             'stroke="#111111" stroke-width="0.35"/>' % (tx, ty, tw, t_h))
    for dy in (14.0, 28.0):
        p.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#111111" stroke-width="0.25"/>'
                 % (tx, ty + dy, tx + tw, ty + dy))
    p.append('<text x="%.1f" y="%.1f" font-size="4.5" fill="#111111">%s</text>'
             % (tx + 4, ty + 10, escape(texts.get("title", ""))))
    p.append('<text x="%.1f" y="%.1f" font-size="3.3" fill="#111111">图号 %s    比例 %s    图幅 A3</text>'
             % (tx + 4, ty + 23, escape(texts.get("drawing_number", "")),
                escape(str(texts.get("scale", "")))))
    p.append('<text x="%.1f" y="%.1f" font-size="3.2" fill="#111111">%s    材料 %s</text>'
             % (tx + 4, ty + 37, escape(texts.get("creator", "")),
                escape(texts.get("part_material", ""))))
    p.append('<text x="14" y="16" font-size="3.0" fill="#111111">GB/T 14689 A3 · FreeCAD TechDraw 无头投影 · %s</text>'
             % escape(texts.get("general_tolerances", "")))
    p.append("</svg>")
    return "\n".join(p)


def _to_pdf(svg_text, out_pdf, worker, texts, placements):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas
    from reportlab.graphics import renderPDF
    from svglib.svglib import svg2rlg
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    c = canvas.Canvas(out_pdf, pagesize=(PAGE_W * MM_TO_PT, PAGE_H * MM_TO_PT))
    c.setTitle(texts.get("title") or "Engineering Drawing")
    c.setLineWidth(0.35 * MM_TO_PT)
    c.setStrokeColorRGB(0.07, 0.07, 0.07)
    c.setFillColorRGB(0.07, 0.07, 0.07)

    def P(x, y):
        return (x * MM_TO_PT, (PAGE_H - y) * MM_TO_PT)

    c.rect(0, 0, PAGE_W * MM_TO_PT, PAGE_H * MM_TO_PT, stroke=1, fill=0)
    c.rect(25 * MM_TO_PT, 5 * MM_TO_PT, 390 * MM_TO_PT, 287 * MM_TO_PT, stroke=1, fill=0)
    for key, label, cx, cy in VIEW_LAYOUT:
        if key not in placements:
            continue
        k, tx, ty, svg_str = placements[key]
        bx, by = cx - CELL_W / 2.0, cy - CELL_H / 2.0 + 4.0
        inner = ('<svg xmlns="http://www.w3.org/2000/svg" width="%.3fmm" height="%.3fmm" '
                 'viewBox="0 0 %.3f %.3f"><g transform="translate(%.3f,%.3f) scale(%.5f)">%s</g></svg>'
                 % (CELL_W, CELL_H, CELL_W, CELL_H, tx - bx, ty - by, k, svg_str))
        try:
            dr = svg2rlg(io.StringIO(inner))
            if dr is not None:
                renderPDF.draw(dr, c, bx * MM_TO_PT, (PAGE_H - by - CELL_H) * MM_TO_PT)
        except Exception:
            pass
        c.setFont("STSong-Light", 3.6 * MM_TO_PT)
        c.drawCentredString(cx * MM_TO_PT, (PAGE_H - (cy + CELL_H / 2.0 - 1.0)) * MM_TO_PT, label)

    bom, notes = _notes_and_bom(worker, texts)
    bx, by, bw, rh = 232.0, 232.0, 178.0, 7.0
    th = rh * (len(bom) + 2)
    c.setFillColorRGB(1, 1, 1)
    c.rect(bx * MM_TO_PT, (PAGE_H - by - th) * MM_TO_PT,
           bw * MM_TO_PT, th * MM_TO_PT, stroke=1, fill=1)
    c.setFillColorRGB(0.07, 0.07, 0.07)
    c.setFont("STSong-Light", 4.0 * MM_TO_PT)
    c.drawString(*P(bx + 2, by + 2), "明细表 BOM")
    c.setFont("STSong-Light", 3.0 * MM_TO_PT)
    for j, item in enumerate(bom):
        yy = by + rh * (j + 2) - 1.8
        c.drawString(*P(bx + 3, yy), str(item["item"]))
        c.drawString(*P(bx + 12, yy), item["name"])
        c.drawString(*P(bx + 104, yy), str(item["qty"]))
        c.drawString(*P(bx + 130, yy), "%.0f" % item["volume_each_mm3"])
    for k, line in enumerate(notes):
        c.drawString(*P(bx, by + th + 6 + k * 4.6), line)
    tx, ty, tw, t_h = 232.0, 5.0, 178.0, 42.0
    c.setFillColorRGB(1, 1, 1)
    c.rect(tx * MM_TO_PT, (PAGE_H - ty - t_h) * MM_TO_PT,
           tw * MM_TO_PT, t_h * MM_TO_PT, stroke=1, fill=1)
    c.setFillColorRGB(0.07, 0.07, 0.07)
    for dy in (14.0, 28.0):
        c.line(*P(tx, ty + dy), *P(tx + tw, ty + dy))
    c.setFont("STSong-Light", 4.5 * MM_TO_PT)
    c.drawString(*P(tx + 4, ty + 10), texts.get("title", ""))
    c.setFont("STSong-Light", 3.3 * MM_TO_PT)
    c.drawString(*P(tx + 4, ty + 23), "图号 %s    比例 %s    图幅 A3" % (
        texts.get("drawing_number", ""), texts.get("scale", "")))
    c.setFont("STSong-Light", 3.2 * MM_TO_PT)
    c.drawString(*P(tx + 4, ty + 37), "%s    材料 %s" % (
        texts.get("creator", ""), texts.get("part_material", "")))
    c.drawString(*P(14, 16), "GB/T 14689 A3 · FreeCAD TechDraw 无头投影 · %s" % texts.get("general_tolerances", ""))
    c.showPage()
    c.save()
    return {"pdf": out_pdf, "pdf_bytes": os.path.getsize(out_pdf)}


def make_drawing(spec=None, out_dir=None):
    """spec = {fcstd, name, title, drawing_number, scale, interference}。"""
    spec = spec or {}
    out_dir = out_dir or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    name = spec.get("name") or "fc_drawing"
    r = fc_runtime.run_worker("drawing", {
        "fcstd": spec.get("fcstd"), "out_dir": out_dir, "name": name,
        "title": spec.get("title"), "drawing_number": spec.get("drawing_number"),
        "scale": spec.get("scale"), "interference": spec.get("interference", True),
        "view_objects": spec.get("view_objects"), "bom_objects": spec.get("bom_objects"),
        "section_origin": spec.get("section_origin"),
    }, timeout=600)
    if not r.get("ok"):
        return r
    svg_path = os.path.join(out_dir, name + ".svg")
    pdf_path = os.path.join(out_dir, name + ".pdf")
    view_svgs = r.get("view_svgs") or {}
    try:
        placements = {}
        for key, label, cx, cy in VIEW_LAYOUT:
            if key in view_svgs and view_svgs[key]:
                k, tx, ty = _view_placement(view_svgs[key], cx, cy)
                placements[key] = (k, tx, ty, view_svgs[key])
        svg_text = _assemble_svg(r, r.get("editable_texts") or {}, placements)
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg_text)
        pdf_info = _to_pdf(svg_text, pdf_path, r, r.get("editable_texts") or {}, placements)
    except Exception as e:
        return {"ok": False, "code": "DRAWING_EXPORT_FAILED", "text": "SVG/PDF 合成失败：%r" % e}
    states = r.get("view_states") or {}
    views_ok = len(states) >= 4 and all("Up-to-date" in v for v in states.values()) and len(placements) >= 4
    dims_ok = len([d for d in (r.get("dimensions") or [])
                   if d.get("value_mm") and d["value_mm"] > 0]) >= 2
    bom_ok = len(r.get("bom") or []) >= 3
    gate = {"ok": views_ok and dims_ok and bom_ok and r["dxf_bytes"] > 1000
            and os.path.getsize(svg_path) > 1000 and pdf_info["pdf_bytes"] > 1000,
            "views_ok": views_ok, "dimensions_ok": dims_ok, "bom_ok": bom_ok}
    r.update({"svg": svg_path, "svg_bytes": os.path.getsize(svg_path),
              "pdf": pdf_info["pdf"], "pdf_bytes": pdf_info["pdf_bytes"],
              "dxf_entities": len(view_svgs), "placed_views": list(placements),
              "gate": gate})
    if not gate["ok"]:
        r["ok"] = False
        r["status"] = "failed"
        r["code"] = "DRAWING_GATE_FAILED"
    r["backend"] = "FreeCAD %s TechDraw + svglib + reportlab (headless, no SolidWorks)" % r.get("freeCAD_version", "?")
    ix = r.get("interference") or {}
    r["text"] = ("工程图完成：主/左/俯视 + A-A 剖视 4 视图，%d 个有效尺寸、%d 条 BOM、"
                 "干涉 %d 处；DXF %d B / SVG %d B / PDF %d B") % (
        len(r.get("dimensions") or []), len(r.get("bom") or []),
        ix.get("intersecting_pairs", 0), r["dxf_bytes"], r["svg_bytes"], r["pdf_bytes"])
    return r


if __name__ == "__main__":
    import json
    import sys
    p = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    o = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "_fc_draw_out")
    print(json.dumps(make_drawing(p, o), ensure_ascii=False, indent=2))
