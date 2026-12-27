# -*- coding: utf-8 -*-
"""工程图：从模型建 GB A3 工程图 → 三视图 → 带出模型尺寸 → 缩放排版 → 技术要求 → SLDDRW / PDF / DXF。

尺寸：建模时草图里的驱动尺寸已标「为工程图标注」（IDisplayDimension.MarkedForDrawing），
这里用 IDrawingDoc.InsertModelAnnotations3(0, 65535, True, True, False, False) 一次带进
所有视图（Types=65535 为全部注解类型、DuplicateDims=True 消除重复、HiddenFeatureDims=False）。
实测只有 65535 能带出尺寸（只传 1/7/127 等子集全部返回空）。

排版：Create3rdAngleViews2 默认把三视图堆在图纸左下（1:1，会压图框/标题栏）。
这里按实测的视图轮廓（含尺寸后的完整轮廓）做两步修正：统一 ScaleDecimal + 按 Position
整体平移到图纸可用区中心（标题栏上方），目标可用区约 340×200 mm。
注意 IView.Position 必须用 VARIANT(VT_ARRAY|VT_R8) 赋值，直接传 tuple 会把 x 丢成 0。
"""
import os
import re
import sys
import time

_sys_path_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _sys_path_root not in sys.path:
    sys.path.insert(0, _sys_path_root)

try:  # Windows 才有 pywin32；非 Windows 仅保证模块可导入，COM 函数调用时报错（CI Linux/macOS）
    import pythoncom
    import win32com.client
except ImportError:  # pragma: no cover - 非 Windows 平台
    pythoncom = None
    win32com = None
from pypdf import PdfReader

from sw_conn import typed

TPL_DIR = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates"
DRW_TPL = os.path.join(TPL_DIR, "gb_a3.drwdot")

# A3 横向可用区（m，sheet 原点在左下角）：中心 (200, 180) mm，最大 340×200 mm
# 用 A3 + 初始 1:1（放不下才缩），标题栏"比例"字段才能和实际一致
TARGET_CENTER = (0.200, 0.180)
MAX_W = 0.340
MAX_H = 0.200
# swInsertAnnotation_e 全部位（实测唯一生效的 Types 值）
ANN_ALL_TYPES = 65535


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


def _view_dim_counts(dr):
    out = []
    for v in _views(dr):
        try:
            out.append(int(v.GetDimensionCount3()))
        except Exception:
            out.append(0)
    return out


def _insert_model_annotations(dr, raw):
    """把模型里标了「为工程图标注」的尺寸带进工程图所有视图。
    返回 (插入注解数, 每视图尺寸数)。带不进时不抛异常，由调用方如实上报 0。"""
    n, counts = 0, []
    try:
        # 先激活首个视图（帮助稳定），再一次性带全部类型的模型注解
        vs = _views(dr)
        if vs:
            try:
                typed("IDrawingDoc", raw).ActivateView(vs[0].GetName2())
            except Exception:
                pass
        ret = typed("IDrawingDoc", raw).InsertModelAnnotations3(0, ANN_ALL_TYPES, True, True, False, False)
        if isinstance(ret, (tuple, list)):
            n = len(ret)
        elif ret:
            n = 1
        counts = _view_dim_counts(dr)
        if not any(counts):
            n = 0
    except Exception:
        pass
    return n, counts


def _layout(dr):
    """缩放 + 平移三视图到图纸可用区（含尺寸后的真实轮廓）；返回排版结果（用于报告核验）。"""
    vs = _views(dr)
    if not vs:
        return {"ok": False, "reason": "没有视图"}
    raw_boxes = []
    for v in vs:
        o = v.GetOutline()
        p = v.Position
        cx, cy = (o[0] + o[2]) / 2.0, (o[1] + o[3]) / 2.0
        raw_boxes.append((float(p[0]), float(p[1]), float(cx), float(cy),
                          float(o[2] - o[0]), float(o[3] - o[1])))
    s = 1.0
    while True:
        # 缩放时轮廓中心按「围绕视图 Position 缩放」估算；s=1 时即真实轮廓，无误差
        x0 = min(b[0] + (b[2] - b[0]) * s - b[4] * s / 2.0 for b in raw_boxes)
        x1 = max(b[0] + (b[2] - b[0]) * s + b[4] * s / 2.0 for b in raw_boxes)
        y0 = min(b[1] + (b[3] - b[1]) * s - b[5] * s / 2.0 for b in raw_boxes)
        y1 = max(b[1] + (b[3] - b[1]) * s + b[5] * s / 2.0 for b in raw_boxes)
        if (x1 - x0) <= MAX_W and (y1 - y0) <= MAX_H:
            break
        s /= 2.0
        if s < 0.05:
            break
    if abs(s - 1.0) > 1e-9:
        for v in vs:
            v.ScaleDecimal = s
    dx = TARGET_CENTER[0] - (x0 + x1) / 2.0
    dy = TARGET_CENTER[1] - (y0 + y1) / 2.0
    for v, b in zip(vs, raw_boxes):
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


def _pdf_dim_tokens(txt):
    """从 PDF 文本里抠出像尺寸数字的独立 token（100 / 80 / 8 / 9 / φ9 …）。"""
    out = []
    for ln in (txt or "").splitlines():
        s = ln.strip().replace(" ", "")
        if s and len(s) <= 10 and re.fullmatch(r"(?:φ|Φ|⌀|%%c|R)?\d+(?:\.\d+)?", s):
            out.append(s)
    return out


def make_drawing(sw, model_path, base_out, notes, label="", with_dims=True):
    """base_out 为不含扩展名的输出前缀，返回生成文件与校验结果。"""
    os.makedirs(os.path.dirname(base_out), exist_ok=True)
    model_path = os.path.abspath(model_path)
    try:
        sw.OpenDoc(model_path, 1)  # 模型必须处于打开状态，Create3rdAngleViews2 才返回 True
    except Exception:
        pass
    raw = None
    for _ in range(6):
        raw = sw.NewDocument(DRW_TPL, 0, 0, 0)
        if raw is not None:
            break
        time.sleep(0.8)
    if raw is None:
        raise RuntimeError("新建工程图失败：%s" % DRW_TPL)
    dr = win32com.client.Dispatch(raw)
    views_ok = bool(dr.Create3rdAngleViews2(model_path))

    # 先把模型里标了出图的尺寸带进所有视图，再按「含尺寸的轮廓」排版
    # 装配体图不带零件尺寸（各件尺寸全带进来会互相压叠，装配图只保留视图+技术要求）
    if with_dims:
        annos_inserted, dims_per_view = _insert_model_annotations(dr, raw)
    else:
        annos_inserted, dims_per_view = 0, []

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
    dims_total = int(sum(dims_per_view)) if dims_per_view else 0
    res = {"label": label, "slddrw": slddrw, "pdf": pdf, "dxf": dxf,
           "views_ok": views_ok, "layout": layout,
           "note_text": note_text, "note_placed": note_placed,
           "annos_inserted": annos_inserted, "dims_per_view": dims_per_view,
           "dims_total": dims_total, "dims_auto": dims_total > 0}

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
    res["pdf_dim_tokens"] = _pdf_dim_tokens(txt)
    res["with_dims"] = bool(with_dims)
    if not with_dims:
        res["dims_auto_note"] = "装配体图未带出零件尺寸（避免各件尺寸互相压叠；总体尺寸需人工补标）"
    elif dims_total > 0:
        res["dims_auto_note"] = "自动带出尺寸 %d 个（视图分布 %s）" % (dims_total, dims_per_view)
    else:
        res["dims_auto_note"] = "模型里没有标为出图的尺寸，视图内未带出尺寸（需在 SW 内补标）"
    return res
