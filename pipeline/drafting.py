# -*- coding: utf-8 -*-
"""工程图：从模型建 GB A3 工程图 → 三视图 → 缩放排版 → 技术要求 → SLDDRW / PDF / DXF。

排版：Create3rdAngleViews2 默认把三视图堆在图纸左下（1:1，会压图框/标题栏）。
这里按实测的视图轮廓做两步修正：统一 ScaleDecimal + 按 Position 整体平移到
图纸可用区中心（标题栏上方），目标可用区约 180×138 mm。

说明：本轮未打通"自动尺寸标注"（SW 的 AutoDimension / InsertModelAnnotations
实测不生成尺寸），图纸里现在有三视图、标题栏（模板自带）、材料与质量、技术要求文字；
尺寸标注仍须在 SW 里人工补。这里如实返回状态，不冒充已标。
"""
import os
import sys

_sys_path_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _sys_path_root not in sys.path:
    sys.path.insert(0, _sys_path_root)

import pythoncom
import win32com.client
from pypdf import PdfReader

from sw_conn import typed

TPL_DIR = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates"
DRW_TPL = os.path.join(TPL_DIR, "gb_a3.drwdot")

# A3 横向可用区（m，sheet 原点在左下角）：中心 (200, 180) mm，最大 330×200 mm
# 用 A3 + 初始 1:1（放不下才缩），标题栏"比例"字段才能和实际一致
TARGET_CENTER = (0.200, 0.180)
MAX_W = 0.330
MAX_H = 0.200


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def _views(dr):
    out = []
    v = typed("IView", dr.GetFirstView)
    nxt = _call(v, "GetNextView")
    while nxt is not None:
        vv = typed("IView", nxt)
        out.append(vv)
        nxt = _call(vv, "GetNextView")
    return out


def _pdf_text(path):
    try:
        r = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in r.pages)
    except Exception:
        return ""


def _layout(dr):
    """缩放 + 平移三视图到图纸可用区；返回排版结果（用于报告核验）。"""
    vs = _views(dr)
    if not vs:
        return {"ok": False, "reason": "没有视图"}
    boxes = []
    for v in vs:
        o = v.GetOutline()
        p = v.Position
        boxes.append((p[0], p[1], o[2] - o[0], o[3] - o[1]))
    s = 1.0
    while True:
        x0 = min(b[0] - b[2] * s / 2 for b in boxes)
        x1 = max(b[0] + b[2] * s / 2 for b in boxes)
        y0 = min(b[1] - b[3] * s / 2 for b in boxes)
        y1 = max(b[1] + b[3] * s / 2 for b in boxes)
        if (x1 - x0) <= MAX_W and (y1 - y0) <= MAX_H:
            break
        s /= 2.0
        if s < 0.05:
            break
    for v in vs:
        v.ScaleDecimal = s
    dx = TARGET_CENTER[0] - (x0 + x1) / 2.0
    dy = TARGET_CENTER[1] - (y0 + y1) / 2.0
    for v, b in zip(vs, boxes):
        # 注意：IView.Position 必须用 VARIANT(VT_ARRAY|VT_R8) 赋值；直接传 tuple 会把 x 丢成 0
        v.Position = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (b[0] + dx, b[1] + dy))
    return {
        "ok": True, "scale": s, "views": len(vs),
        "bbox_mm": [round((x0 + dx) * 1000, 1), round((y0 + dy) * 1000, 1),
                    round((x1 + dx) * 1000, 1), round((y1 + dy) * 1000, 1)],
    }


def _place_note(dr, x_mm=28.0, y_mm=52.0):
    """把图纸上的注释（GetType==6）移到左下空白处。
    InsertNote 返回的对象转 IAnnotation 时不稳，改从 sheet view 的注释枚举里取。"""
    try:
        sv = typed("IView", dr.GetFirstView)
        ann = _call(sv, "GetFirstAnnotation")
        moved = 0
        guard = 0
        while ann is not None and guard < 30:
            guard += 1
            an = typed("IAnnotation", ann)
            try:
                t = _call(an, "GetType")
            except Exception:
                t = None
            if t == 6:
                try:
                    an.SetPosition(x_mm / 1000.0, y_mm / 1000.0, 0.0)
                    moved += 1
                except Exception:
                    pass
            try:
                ann = _call(an, "GetNextAnnotation")
            except Exception:
                break
        return moved > 0
    except Exception:
        return False


def make_drawing(sw, model_path, base_out, notes, label=""):
    """base_out 为不含扩展名的输出前缀，返回生成文件与校验结果。"""
    os.makedirs(os.path.dirname(base_out), exist_ok=True)
    raw = sw.NewDocument(DRW_TPL, 0, 0, 0)
    if raw is None:
        raise RuntimeError("新建工程图失败：%s" % DRW_TPL)
    dr = win32com.client.Dispatch(raw)
    views_ok = bool(dr.Create3rdAngleViews2(model_path))

    layout = {}
    try:
        layout = _layout(dr)
    except Exception as e:
        layout = {"ok": False, "reason": str(e)}

    note_text = ""
    note_placed = False
    if notes:
        note_text = "技术要求：\n" + "\n".join("%d. %s" % (i + 1, n) for i, n in enumerate(notes))
        try:
            dr.InsertNote(note_text)
            note_placed = _place_note(dr)
        except Exception:
            pass

    slddrw = base_out + ".SLDDRW"
    pdf = base_out + ".pdf"
    dxf = base_out + ".dxf"
    res = {"label": label, "slddrw": slddrw, "pdf": pdf, "dxf": dxf,
           "views_ok": views_ok, "layout": layout,
           "note_text": note_text, "note_placed": note_placed, "dims_auto": False}

    ok1 = bool(dr.SaveAs(slddrw))
    ok2 = bool(dr.SaveAs(pdf))
    ok3 = bool(dr.SaveAs(dxf))
    res["slddrw_bytes"] = os.path.getsize(slddrw) if os.path.isfile(slddrw) else 0
    res["pdf_bytes"] = os.path.getsize(pdf) if os.path.isfile(pdf) else 0
    res["dxf_bytes"] = os.path.getsize(dxf) if os.path.isfile(dxf) else 0
    res["saved"] = bool(ok1 and res["slddrw_bytes"] > 0 and ok2 and res["pdf_bytes"] > 0)
    txt = _pdf_text(pdf) if res["pdf_bytes"] else ""
    res["pdf_has_note"] = ("技术要求" in txt) if note_text else None
    res["pdf_has_titleblock"] = ("图样代号" in txt) or ("材质" in txt)
    res["dims_auto_note"] = "工程图未自动标注尺寸：三视图+技术要求+标题栏已出，尺寸需在 SW 内人工补"
    return res
