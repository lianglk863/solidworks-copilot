# -*- coding: utf-8 -*-
"""照片轮廓与尺寸半自动提取（V3.5，直接搬运 OpenCV 5.0 / Apache-2.0）。

补足 V3.4.0 不足 3：把「人工放大照片 → 逐像素量轮廓」固化为可复用工具。
输入照片与一个定标值（照片无标尺时必须由人给定一段已知长度的实际毫米数），
自动输出最大同色连通域的包围盒、逐行轮廓、像素→毫米比例、中位色与标注图。

边界（如实声明）：不做相机内参/透视矫正，不给无标尺照片编造绝对尺寸，
不做视觉语义闭环（review.visual_llm 仍 blocked）；结果用于初估，投产前须实测复核。
"""
import os

try:
    import cv2
    import numpy as np
    _CV_OK = True
    _CV_ERR = ""
except Exception as _e:
    _CV_OK = False
    _CV_ERR = repr(_e)

MASKS = ("teal", "white", "dark")


def color_mask(img, kind="teal"):
    a = np.asarray(img.convert("RGB")).astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    if kind == "teal":
        m = (g > r + 35) & (b > r + 28) & (g > 95) & (b > 95) & (r < 145)
    elif kind == "white":
        m = (r > 150) & (g > 155) & (b > 160) & (np.abs(r - g) < 42) & (np.abs(g - b) < 48)
    elif kind == "dark":
        m = (r < 72) & (g < 72) & (b < 72)
    else:
        raise ValueError("未知颜色类别 %r，可选 %s" % (kind, MASKS))
    return (m.astype(np.uint8) * 255)


def extract_contour(mask, min_area=400, row_step=None):
    """形态学去噪 + 最大连通域 + 逐行边界轮廓。"""
    k = np.ones((3, 3), np.uint8)
    clean = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k, iterations=1)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(clean, connectivity=8)
    if n <= 1:
        return None
    cand = [(int(stats[i, cv2.CC_STAT_AREA]), i) for i in range(1, n)
            if int(stats[i, cv2.CC_STAT_AREA]) >= min_area]
    if not cand:
        return None
    area, idx = max(cand)
    comp = (labels == idx).astype(np.uint8) * 255
    ys, xs = np.nonzero(comp)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    contours, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    peri = cv2.arcLength(contours[0], True) if contours else 0.0
    approx = cv2.approxPolyDP(contours[0], 0.012 * peri, True).reshape(-1, 2) if contours else np.zeros((0, 2))
    step = row_step or max(1, (y1 - y0) // 24)
    rows = []
    for y in range(y0, y1 + 1, step):
        rr = np.nonzero(comp[y])[0]
        if len(rr):
            # 按间隙切分，记录每段（对应双开门中缝、窗洞等）
            gaps = np.nonzero(np.diff(rr) > 6)[0]
            segs, s = [], rr[0]
            for gi in gaps:
                segs.append((int(s), int(rr[gi])))
                s = rr[gi + 1]
            segs.append((int(s), int(rr[-1])))
            rows.append({"y": y, "segments": segs})
    return {"area_px": area, "bbox_px": [x0, y0, x1, y1],
            "w_px": x1 - x0 + 1, "h_px": y1 - y0 + 1,
            "rows": rows, "polygon_px": [[int(p[0]), int(p[1])] for p in approx],
            "mask": comp}


def measure_photo(image_path, reference_mm=None, reference_px=None, color="teal",
                  roi=None, out_annotated=None, row_step=None):
    if not _CV_OK:
        return {"ok": False, "status": "failed", "code": "OPENCV_MISSING",
                "text": "OpenCV 后端缺失：%s" % _CV_ERR}
    if not os.path.isfile(image_path):
        return {"ok": False, "status": "needs_input", "text": "照片不存在：%s" % image_path}
    from PIL import Image
    img = Image.open(image_path).convert("RGB")
    ox = oy = 0
    if roi:
        x0, y0, x1, y1 = [int(v) for v in roi]
        img = img.crop((x0, y0, x1, y1))
        ox, oy = x0, y0
    m = color_mask(img, color)
    c = extract_contour(m, row_step=row_step)
    if not c:
        return {"ok": False, "status": "failed", "text": "未提取到足够大的 %s 色连通域" % color}
    x0, y0, x1, y1 = c["bbox_px"]
    ref_px = float(reference_px) if reference_px else float(c["w_px"])
    if reference_mm is None:
        scale = None
    else:
        if ref_px <= 0 or float(reference_mm) <= 0:
            return {"ok": False, "status": "needs_input", "text": "reference_mm / reference_px 必须为正数"}
        scale = float(reference_mm) / ref_px
    mm = (lambda v: round(v * scale, 1)) if scale else (lambda v: None)
    mask_rgb = np.asarray(img)[c["mask"] > 0]
    med = [int(v) for v in np.median(mask_rgb, axis=0)] if len(mask_rgb) else [0, 0, 0]
    res = {
        "ok": True, "status": "ok", "image": os.path.abspath(image_path),
        "image_size": list(img.size), "color": color, "roi": roi,
        "bbox_px": [x0 + ox, y0 + oy, x1 + ox, y1 + oy],
        "bbox_mm": [mm(c["w_px"]), mm(c["h_px"])],
        "area_px": c["area_px"],
        "reference_mm": reference_mm, "reference_px": reference_px,
        "scale_mm_per_px": round(scale, 5) if scale else None,
        "polygon_px": [[p[0] + ox, p[1] + oy] for p in c["polygon_px"]],
        "rows": [{"y": r["y"] + oy,
                  "segments_mm": [[mm(s), mm(e)] for s, e in r["segments"]]} for r in c["rows"]],
        "median_rgb": med, "median_hex": "#%02X%02X%02X" % tuple(med),
        "limits": ["照片无标尺时必须人工给 reference_mm 定标",
                   "未做相机内参/透视矫正，存在广角畸变",
                   "只做颜色连通域几何量取，不含视觉语义判断（review.visual_llm 仍 blocked）"],
        "text": "提取 %s 连通域：%d×%d px%s，中位色 %s" % (
            color, c["w_px"], c["h_px"],
            (" ≈ %.1f×%.1f mm" % (mm(c["w_px"]), mm(c["h_px"]))) if scale else "",
            "#%02X%02X%02X" % tuple(med)),
    }
    if out_annotated:
        vis = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
        cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 220, 255), 3)
        if len(c["polygon_px"]):
            pts = np.array(c["polygon_px"], np.int32).reshape((-1, 1, 2))
            cv2.polylines(vis, [pts], True, (60, 60, 255), 2)
        cv2.putText(vis, "%s bbox %dx%d px" % (color, c["w_px"], c["h_px"]),
                    (max(5, x0), max(26, y0 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0, 220, 255), 2, cv2.LINE_AA)
        os.makedirs(os.path.dirname(os.path.abspath(out_annotated)), exist_ok=True)
        # cv2.imwrite 对中文路径会静默失败，改用 imencode + numpy.tofile 支持 Unicode 路径
        ext = os.path.splitext(out_annotated)[1].lower() or ".jpg"
        ok_w, buf = cv2.imencode(ext, vis)
        if not ok_w:
            raise RuntimeError("标注图编码失败")
        buf.tofile(out_annotated)
        res["annotated"] = os.path.abspath(out_annotated)
    return res


if __name__ == "__main__":
    import json, sys
    print(json.dumps(measure_photo(
        sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else None,
        sys.argv[3] if len(sys.argv) > 3 else "teal",
        sys.argv[4] if len(sys.argv) > 4 else None), ensure_ascii=False, indent=2))
