# -*- coding: utf-8 -*-
"""独立视觉判官（V3.7 / P1-1，OpenCV 5.0 + OCP/OCCT）。

把「人眼看像不像」变成可断言的数值门：
  1) 照片 ↔ 彩色渲染图：大面积主色（门板 teal）掩膜 IoU + 观察窗（暗色）掩膜 IoU
     + 轮廓 IoU + 主色中位色差；
  2) 三维投影 ↔ 彩色渲染图：OCP 直接从 STEP 三角化出正视/侧视/俯视/轴测投影，
     与渲染图前景做轮廓 IoU，保证「照片↔渲染↔三维实体」证据链闭合；
  3) 差异热图（绿=重合、蓝=照片有而模型缺、红=模型多出）与 delivery_gate 阻断。

对齐方式为整门联合包围盒归一化（双扇门共用同一仿射、固定对应，不做置换；
不做相机标定与透视矫正）；无标尺时不推绝对毫米。
镜像三层修复（V4.1 同版修复）：
  - 层1：整门联合归一化 + 固定对应 + 显式手性字段 chirality（对称模糊不宣称方向正确，
    镜像更优则 MIRROR_MISMATCH 阻断）；
  - 层2：不对称锚点门 asymmetric_anchor_gate（需配置 anchor_specs；缺锚点不得默认通过）。
依赖：OpenCV 5.0（Apache-2.0）、numpy、OCP/OCCT（LGPL-2.1+）。
"""
import json
import math
import os

import numpy as np  # 与 cv2 解耦：缺 OpenCV 时其余纯 numpy/PIL 逻辑仍可导入

try:
    import cv2
    from PIL import Image
    _CV_OK = True
    _CV_ERR = ""
except Exception as _e:  # pragma: no cover
    _CV_OK = False
    _CV_ERR = repr(_e)

DEFAULT_THRESHOLDS = {
    "teal_iou": 0.70,
    "window_iou": 0.50,
    "contour_iou": 0.60,
    "projection_iou": 0.70,
}
CANVAS = (800, 1000)   # 归一化比对画布 (w, h)
TARGET_BOX = (40, 60, 760, 940)
CHIRALITY_EPS = 0.02   # |identity-mirror| <= eps 时视为近似对称，不宣称方向正确


def _imread(path):
    return np.asarray(Image.open(path).convert("RGB"))


def _save_bgr(bgr, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ext = os.path.splitext(path)[1].lower() or ".png"
    ok, buf = cv2.imencode(ext, bgr)
    if not ok:
        raise RuntimeError("差异图编码失败：%s" % path)
    buf.tofile(path)


def masks_of(path):
    """提取主色门板（teal）与门内暗色观察窗掩膜。"""
    a = _imread(path)
    R, G, B = [a[:, :, i].astype(np.int16) for i in range(3)]
    teal = ((G > R + 30) & (B > R + 22) & (G > 90) & (B > 90) & (R < 150)).astype(np.uint8)
    lum = 0.299 * R + 0.587 * G + 0.114 * B
    chroma = np.maximum.reduce([R, G, B]) - np.minimum.reduce([R, G, B])
    win = ((lum < 130) & (chroma < 60) & (teal == 0)).astype(np.uint8)
    return a, teal, win


def largest_component(m):
    k = np.ones((3, 3), np.uint8)
    clean = cv2.morphologyEx(m, cv2.MORPH_OPEN, k, iterations=1)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(clean, 8)
    if n <= 1:
        return clean
    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return (labels == idx).astype(np.uint8)


def panel_components(m, k=2, min_ratio=0.35):
    """提取主色门板连通域（面积降序前 k 个，面积不小于最大块的 min_ratio）。

    双开对称门会分成左右两扇且面积近似相等；只取 argmax 单扇会因并列
    选择不稳定造成假阴性，因此判官需要按连通域配对比较。
    返回 [(area, (x0, y0, x1, y1), mask), ...]。
    """
    kk = np.ones((3, 3), np.uint8)
    clean = cv2.morphologyEx(m, cv2.MORPH_OPEN, kk, iterations=1)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(clean, 8)
    if n <= 1:
        return []
    idx = sorted(range(1, n), key=lambda i: -int(stats[i, cv2.CC_STAT_AREA]))
    out = []
    top = int(stats[idx[0], cv2.CC_STAT_AREA])
    for i in idx[:k]:
        area = int(stats[i, cv2.CC_STAT_AREA])
        if out and area < min_ratio * top:
            break
        x = int(stats[i, cv2.CC_STAT_LEFT])
        y = int(stats[i, cv2.CC_STAT_TOP])
        w = int(stats[i, cv2.CC_STAT_WIDTH])
        h = int(stats[i, cv2.CC_STAT_HEIGHT])
        out.append((area, (x, y, x + w - 1, y + h - 1),
                    (labels == i).astype(np.uint8)))
    return out


def bbox_of(m):
    ys, xs = np.nonzero(m)
    if not len(xs):
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def window_within(path, panel_box, pad=10):
    """只在门板包围盒附近寻找最大暗色连通域，避免把地面/背景计作观察窗。"""
    a = _imread(path)
    R, G, B = [a[:, :, i].astype(np.int16) for i in range(3)]
    lum = 0.299 * R + 0.587 * G + 0.114 * B
    chroma = np.maximum.reduce([R, G, B]) - np.minimum.reduce([R, G, B])
    w = ((lum < 130) & (chroma < 60)).astype(np.uint8)
    x0, y0, x1, y1 = panel_box
    roi = np.zeros_like(w)
    roi[max(0, y0 - pad):y1 + pad + 1, max(0, x0 - pad):x1 + pad + 1] = 1
    return largest_component(w * roi)


def _is_double_leaf(c0, c1, min_area_ratio=0.6, min_y_overlap=0.70,
                    max_x_overlap_ratio=0.10):
    """双扇判据：左右并排（x 区间基本不重叠）、纵向重叠 >=70%、面积比 >=0.6。"""
    (a0, b0, _), (a1, b1, _) = c0, c1
    w0, h0 = b0[2] - b0[0] + 1, b0[3] - b0[1] + 1
    w1, h1 = b1[2] - b1[0] + 1, b1[3] - b1[1] + 1
    if min(a0, a1) / max(1.0, float(max(a0, a1))) < min_area_ratio:
        return False
    overlap_x = min(b0[2], b1[2]) - max(b0[0], b1[0]) + 1
    if overlap_x > max_x_overlap_ratio * min(w0, w1):
        return False
    overlap_y = max(0, min(b0[3], b1[3]) - max(b0[1], b1[1]) + 1)
    if overlap_y / max(1.0, float(max(h0, h1))) < min_y_overlap:
        return False
    return True


def panel_group(path, k=2, min_ratio=0.35):
    """整门联合掩膜 + 观察窗掩膜，共用同一仿射（group bbox -> TARGET_BOX）。

    - 双扇门仅当满足并排/纵向重叠/面积比判据时作为整门组处理，否则退回单块；
    - 组内所有分量取并集，整门只做一次仿射变换（保留左右位置与相对宽度）；
    - 窗掩膜取组框内面积 >= 最大暗块 15% 的暗色连通域并集，
      保留“窗在哪侧 / 两侧都有”的相对位置信息。
    返回 (teal_norm, win_norm, info)；无面板时返回 (None, None, info)。
    """
    a, teal, win = masks_of(path)
    comps = panel_components(teal, k=k, min_ratio=min_ratio)
    info = {"path": os.path.abspath(path), "all_components": len(comps),
            "used_components": 0, "is_double_leaf": False, "areas": [],
            "group_bbox": None}
    if not comps:
        info["error"] = "no_panel"
        return None, None, info
    selected = [comps[0]]
    if len(comps) >= 2 and _is_double_leaf(comps[0], comps[1]):
        selected = [comps[0], comps[1]]
        info["is_double_leaf"] = True
    info["used_components"] = len(selected)
    info["areas"] = [int(c[0]) for c in selected]
    group = np.zeros_like(teal)
    for _, _, m in selected:
        group |= (m > 0).astype(np.uint8)
    gb = bbox_of(group)
    info["group_bbox"] = [int(v) for v in gb]
    x0, y0, x1, y1 = gb
    # 窗：组框内暗色连通域，面积 >= 最大暗块 15% 的并集（保留左右位置信息）
    pad = 8
    h, w = win.shape
    roi = np.zeros_like(win)
    roi[max(0, y0 - pad):min(h, y1 + pad + 1),
        max(0, x0 - pad):min(w, x1 + pad + 1)] = 1
    dark = (win & roi).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
    wmask = np.zeros_like(dark)
    wcount = 0
    if n > 1:
        top = int(stats[1:, cv2.CC_STAT_AREA].max())
        for i in range(1, n):
            if stats[i, cv2.CC_STAT_AREA] >= 0.15 * top and int(stats[i, cv2.CC_STAT_AREA]) > 0:
                wmask |= (labels == i).astype(np.uint8)
                wcount += 1
    info["window_components"] = wcount
    # 整门统一仿射：组框 -> TARGET_BOX（不是各自窗框，保留相对位置）
    X0, Y0, X1, Y1 = TARGET_BOX
    sx = (X1 - X0) / max(1, x1 - x0)
    sy = (Y1 - Y0) / max(1, y1 - y0)
    A = np.array([[sx, 0, X0 - sx * x0], [0, sy, Y0 - sy * y0]], np.float32)
    gn = cv2.warpAffine(group, A, CANVAS, flags=cv2.INTER_NEAREST)
    wn = cv2.warpAffine(wmask, A, CANVAS, flags=cv2.INTER_NEAREST)
    return gn, wn, info


def foreground_of(path, bright_bg=True):
    """渲染图/投影图前景：背景为高亮低饱和像素。"""
    a = _imread(path)
    R, G, B = [a[:, :, i].astype(np.int16) for i in range(3)]
    if bright_bg:
        bg = (R > 232) & (G > 235) & (B > 220)
        return largest_component((~bg).astype(np.uint8))
    lum = 0.299 * R + 0.587 * G + 0.114 * B
    return largest_component((lum < 225).astype(np.uint8))


def warp_box(m, src_box, dst_box=TARGET_BOX, size=CANVAS):
    """按包围盒做相似/仿射归一化，消除相机距离与画幅差异。"""
    x0, y0, x1, y1 = src_box
    X0, Y0, X1, Y1 = dst_box
    sx = (X1 - X0) / max(1, x1 - x0)
    sy = (Y1 - Y0) / max(1, y1 - y0)
    A = np.array([[sx, 0, X0 - sx * x0], [0, sy, Y0 - sy * y0]], np.float32)
    return cv2.warpAffine(m, A, size, flags=cv2.INTER_NEAREST)


def iou_of(a, b):
    inter = int(np.count_nonzero((a > 0) & (b > 0)))
    union = int(np.count_nonzero((a > 0) | (b > 0)))
    return round(inter / union, 4) if union else 0.0


def outer_union(m):
    """填充全部外轮廓（多连通域全部保留，不再只填面积最大一块）。"""
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = np.zeros_like(m)
    if cs:
        cv2.drawContours(out, cs, -1, 1, thickness=cv2.FILLED)
    return out


def contour_iou_of(a, b):
    """外轮廓填充 IoU（比像素 IoU 更抗反光/玻璃噪声；双扇组掩膜两块轮廓都填）。"""
    return iou_of(outer_union(a), outer_union(b))


def heatmap_bgr(ref, cand, out_png=None):
    """绿=重合、蓝=参考有而候选缺、红=候选多出；返回 BGR 数组。"""
    r, c = ref > 0, cand > 0
    h, w = ref.shape
    img = np.full((h, w, 3), 248, np.uint8)
    img[r & c] = (110, 205, 110)     # 绿（BGR）
    img[r & ~c] = (210, 110, 40)     # 蓝
    img[c & ~r] = (60, 70, 235)      # 红
    cv2.putText(img, "green=match  blue=missing  red=extra", (14, 26),
                cv2.FONT_HERSHEY_SIMPLEX, 0.62, (40, 40, 40), 2, cv2.LINE_AA)
    if out_png:
        _save_bgr(img, out_png)
    return img


def project_step(step_path, view="front", size=(900, 1200), deflection=4.0,
                 out_png=None, return_mask=False):
    """用 OCP/OCCT 直接三角化 STEP B-Rep 并做 Z-up 正交投影（无浏览器依赖）。"""
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Tool
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    r = STEPControl_Reader()
    if r.ReadFile(step_path) != IFSelect_RetDone:
        raise RuntimeError("STEP 读取失败：%s" % step_path)
    r.TransferRoots()
    shape = r.OneShape()
    BRepMesh_IncrementalMesh(shape, float(deflection), False, 0.5, True)
    tris = []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        cur = ex.Current()
        loc = cur.Location()
        tr = BRep_Tool.Triangulation_s(TopoDS.Face(cur), loc)
        if tr is not None:
            xf = loc.Transformation()
            for i in range(1, tr.NbTriangles() + 1):
                t = tr.Triangle(i)
                vs = []
                for j in (1, 2, 3):
                    n = tr.Node(t.Value(j)).Transformed(xf)
                    vs.append((n.X(), n.Y(), n.Z()))
                tris.append(vs)
        ex.Next()
    if not tris:
        raise RuntimeError("STEP 未产生可用三角面：%s" % step_path)
    arr = np.asarray(tris, np.float64)          # (T,3,3) mm
    return _rasterize(arr, view, size, out_png, return_mask=return_mask)


def project_glb(glb_path, view="front", size=(900, 1200), out_png=None,
                return_mask=False):
    """用 trimesh 读取 GLB 并做同样的正交投影，支持带顶点/材质色。"""
    import trimesh
    scene = trimesh.load(glb_path, force="scene")
    geoms = []
    for node in scene.graph.nodes_geometry:
        tf, gname = scene.graph[node]
        g = scene.geometry[gname].copy()
        g.apply_transform(tf)
        geoms.append(g)
    meshes = geoms or ([scene.geometry[k] for k in scene.geometry]
                       if hasattr(scene, "geometry") else [scene])
    tris, cols = [], []
    for g in meshes:
        if not hasattr(g, "triangles") or len(g.triangles) == 0:
            continue
        t = np.asarray(g.triangles, np.float64)
        tris.append(t)
        try:
            vc = np.asarray(g.visual.vertex_colors, np.float64)[:, :3]
            c = vc[np.asarray(g.faces)].mean(axis=1) if len(vc) == len(g.vertices) else None
        except Exception:
            c = None
        if c is None:
            try:
                base = np.asarray(g.visual.material.baseColorFactor, np.float64)[:3] * 255.0
                c = np.tile(base, (len(t), 1))
            except Exception:
                c = np.full((len(t), 3), 190.0)
        cols.append(c)
    if not tris:
        raise RuntimeError("GLB 无三角面：%s" % glb_path)
    return _rasterize(np.concatenate(tris, axis=0), view, size, out_png,
                      np.concatenate(cols, axis=0), return_mask=return_mask)


def _rasterize(arr, view="front", size=(900, 1200), out_png=None, colors=None,
               return_mask=False):
    """画家算法三角面光栅化；Z-up 坐标（X 右 / Y 后 / Z 上）。"""
    W, H = int(size[0]), int(size[1])
    v = (view or "front").lower()
    if v == "front":
        u, w, d = arr[:, :, 0], -arr[:, :, 2], arr[:, :, 1]
    elif v == "rear":
        u, w, d = -arr[:, :, 0], -arr[:, :, 2], -arr[:, :, 1]
    elif v == "right":
        u, w, d = arr[:, :, 1], -arr[:, :, 2], -arr[:, :, 0]
    elif v == "left":
        u, w, d = -arr[:, :, 1], -arr[:, :, 2], arr[:, :, 0]
    elif v == "top":
        u, w, d = arr[:, :, 0], -arr[:, :, 1], -arr[:, :, 2]
    else:  # iso
        c, s = math.cos(math.radians(35)), math.sin(math.radians(35))
        u = (arr[:, :, 0] - arr[:, :, 1]) * c
        w = -arr[:, :, 2] + (arr[:, :, 0] + arr[:, :, 1]) * s * 0.35
        d = (arr[:, :, 0] + arr[:, :, 1]) * s
    x0, x1, y0, y1 = float(u.min()), float(u.max()), float(w.min()), float(w.max())
    scale = min((W * 0.88) / max(1e-6, x1 - x0), (H * 0.88) / max(1e-6, y1 - y0))
    ox = (W - scale * (x0 + x1)) / 2.0
    oy = (H - scale * (y0 + y1)) / 2.0
    px = np.stack([u * scale + ox, w * scale + oy], axis=2).astype(np.int32)
    depths = d.mean(axis=1)
    order = np.argsort(-depths)
    img = np.full((H, W, 3), 245, np.uint8)
    cov = np.zeros((H, W), np.uint8) if return_mask else None
    base = colors if colors is not None else np.full((len(arr), 3), 205.0)
    for i in order:
        e1 = arr[i, 1] - arr[i, 0]
        e2 = arr[i, 2] - arr[i, 0]
        n = np.cross(e1, e2)
        nl = float(np.linalg.norm(n))
        shd = 0.58 + 0.42 * (abs(float(n[1])) / (nl + 1e-9)) if nl > 1e-9 else 0.85
        col = np.clip(base[i] * shd, 0, 255).astype(np.uint8)
        cv2.fillConvexPoly(img, px[i], (int(col[2]), int(col[1]), int(col[0])))
        if cov is not None:
            cv2.fillConvexPoly(cov, px[i], 1)
    if out_png:
        _save_bgr(img, out_png)
    return (img, cov) if return_mask else img


def chirality_decision(identity_score, mirror_score, eps=CHIRALITY_EPS):
    """层1 手性纯函数：镜像更优→MIRROR_MISMATCH；差距在 eps 内→symmetric_ambiguous；否则 chiral_ok。"""
    ident, mir = round(float(identity_score), 4), round(float(mirror_score), 4)
    gap = round(ident - mir, 4)
    if mir > ident + float(eps):
        return {"status": "MIRROR_MISMATCH", "code": "MIRROR_MISMATCH",
                "identity_score": ident, "mirror_score": mir, "gap": gap,
                "eps": float(eps), "mirror_verified": False, "blocked": True,
                "text": "镜像候选反而更优（identity %.4f < mirror %.4f - eps %.2f），疑似左右反装"
                        % (ident, mir, float(eps))}
    if abs(gap) <= float(eps):
        return {"status": "symmetric_ambiguous", "code": None,
                "identity_score": ident, "mirror_score": mir, "gap": gap,
                "eps": float(eps), "mirror_verified": False, "blocked": False,
                "text": "左右近似对称（|gap|=%.4f <= %.2f），该组特征无法判左右手性"
                        % (abs(gap), float(eps))}
    return {"status": "chiral_ok", "code": None,
            "identity_score": ident, "mirror_score": mir, "gap": gap,
            "eps": float(eps), "mirror_verified": True, "blocked": False,
            "text": "手性可判（gap=%.4f > %.2f），候选方向与照片一致"
                    % (gap, float(eps))}


def _anchor_mask(arr, spec, default_tol=42.0):
    """按锚点规格生成颜色掩膜：预设 dark / light_gray，或显式 color_rgb + tolerance。"""
    R, G, B = [arr[:, :, i].astype(np.int16) for i in range(3)]
    kind = str(spec.get("color") or "").lower()
    lum = 0.299 * R + 0.587 * G + 0.114 * B
    chroma = np.maximum.reduce([R, G, B]) - np.minimum.reduce([R, G, B])
    if kind == "dark":
        return ((lum < 110) & (chroma < 60)).astype(np.uint8)
    if kind == "light_gray":
        # 白底 lum>225 被排除；teal 门板 chroma>30 被排除
        return ((lum >= 140) & (lum <= 225) & (chroma < 30)).astype(np.uint8)
    rgb = spec.get("color_rgb")
    if isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
        d = np.sqrt((R - rgb[0]) ** 2 + (G - rgb[1]) ** 2 + (B - rgb[2]) ** 2)
        return (d <= float(spec.get("tolerance", default_tol))).astype(np.uint8)
    return np.zeros_like(R, dtype=np.uint8)


def _detect_anchor_side(mask, box, min_pixels=30):
    """在门板组框（略扩边）左右半区统计锚点像素，返回 (side, left_px, right_px)。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    h, w = mask.shape
    pad = max(6, int(0.04 * max(x1 - x0, y1 - y0)))
    xx0, yy0 = max(0, x0 - pad), max(0, y0 - pad)
    xx1, yy1 = min(w - 1, x1 + pad), min(h - 1, y1 + pad)
    roi = mask[yy0:yy1 + 1, xx0:xx1 + 1]
    mid = roi.shape[1] // 2
    lp, rp = int(roi[:, :mid].sum()), int(roi[:, mid:].sum())
    if lp < min_pixels and rp < min_pixels:
        side = None
    elif lp >= 1.5 * rp and lp >= min_pixels:
        side = "left"
    elif rp >= 1.5 * lp and rp >= min_pixels:
        side = "right"
    elif lp >= min_pixels and rp >= min_pixels:
        side = "both"
    else:
        side = None
    return side, lp, rp


def asymmetric_anchor_gate(photo_path, candidate_path, photo_box, cand_box,
                           anchor_specs=None, min_pixels=30):
    """层2 不对称锚点门：只在照片与候选都检出的锚点上比同侧；缺锚点不得默认通过。"""
    if not anchor_specs:
        return {"status": "not_configured", "code": None, "ok": False,
                "anchor_supported": False, "blocked": False, "mirror_verified": False,
                "checked": 0, "items": [],
                "text": "未配置不对称锚点（层2未启用），本判官不判左右反装"}
    pa, ca = _imread(photo_path), _imread(candidate_path)
    items, blocked, supported = [], False, True
    code = None
    for idx, spec in enumerate(anchor_specs):
        sid = spec.get("id") or ("anchor_%d" % idx)
        pmask, cmask = _anchor_mask(pa, spec), _anchor_mask(ca, spec)
        ps, pl, pr = _detect_anchor_side(pmask, photo_box, min_pixels)
        cs, cl, cr = _detect_anchor_side(cmask, cand_box, min_pixels)
        expected = spec.get("expected_side")
        item = {"id": sid, "photo_side": ps, "candidate_side": cs,
                "photo_px": [pl, pr], "candidate_px": [cl, cr],
                "expected_side": expected, "status": "same_side"}
        if ps is None:
            item["status"] = "not_detected_in_photo"
            supported, blocked = False, True
            code = code or "ANCHOR_UNSUPPORTED"
        elif cs is None:
            item["status"] = "missing_in_candidate"
            supported, blocked = False, True
            code = code or "ANCHOR_UNSUPPORTED"
        elif ps != cs or (expected and (ps != expected or cs != expected)):
            item["status"] = "side_mismatch"
            blocked = True
            code = "ANCHOR_SIDE_MISMATCH"
        items.append(item)
    ok = (not blocked) and all(x["status"] == "same_side" for x in items)
    status = "anchor_side_ok" if ok else (
        "anchor_side_mismatch" if code == "ANCHOR_SIDE_MISMATCH" else "anchor_unsupported")
    if ok:
        text = "不对称锚点同侧校验通过（%d 项）" % len(items)
    elif code == "ANCHOR_SIDE_MISMATCH":
        text = "不对称锚点侧别不一致，疑似左右反装或锚点错位"
    else:
        text = "候选/照片未同时检出锚点，无法证明方向（不得默认通过）"
    return {"status": status, "code": code, "ok": ok,
            "anchor_supported": bool(supported and ok),
            "blocked": bool(blocked), "mirror_verified": bool(ok),
            "checked": len(items), "items": items, "text": text}


def judge(photo_path, candidate_path, step_path=None, view="front", roi=None,
          thresholds=None, out_dir=None, label="candidate", anchor_specs=None):
    """独立视觉判官主入口；低于数值门、MIRROR_MISMATCH 或锚点不符时 delivery_gate='block'，不得交付。"""
    if not _CV_OK:
        return {"ok": False, "status": "failed", "code": "OPENCV_MISSING", "text": _CV_ERR}
    for p in (photo_path, candidate_path):
        if not os.path.isfile(p):
            return {"ok": False, "status": "needs_input", "text": "图像不存在：%s" % p}
    th = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        th.update(thresholds)
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(candidate_path)), "_judge")
    os.makedirs(out_dir, exist_ok=True)

    pa, pteal, _ = masks_of(photo_path)
    ca, cteal, _ = masks_of(candidate_path)
    pcomps = panel_components(pteal)
    ccomps = panel_components(cteal)
    pg, pw, pinfo = panel_group(photo_path)
    cg, cw, cinfo = panel_group(candidate_path)
    if pg is None:
        return {"ok": False, "status": "failed", "text": "照片未提取到主色面板连通域"}
    pairing = {"photo_components": len(pcomps), "candidate_components": len(ccomps),
               "pairs": [], "role": "diagnostic_only"}
    # 诊断用逐扇配对明细：仅作记录，不再参与门禁判定
    for j, (_, pb, pm) in enumerate(pcomps):
        pwin_j = window_within(photo_path, pb)
        pn_j, pwn_j = warp_box(pm, pb), warp_box(pwin_j, pb)
        for i, (_, cb, cm) in enumerate(ccomps):
            cwin_i = window_within(candidate_path, cb)
            cn_i, cwn_i = warp_box(cm, cb), warp_box(cwin_i, cb)
            ti, wi = iou_of(pn_j, cn_i), iou_of(pwn_j, cwn_i)
            ci = contour_iou_of(pn_j, cn_i)
            pairing["pairs"].append({
                "photo_index": j, "candidate_index": i,
                "teal_iou": ti, "window_iou": wi, "contour_iou": ci,
                "score": round(0.45 * ti + 0.35 * wi + 0.20 * ci, 4)})

    if cg is None:
        # 候选图无主色面板（例如单色三维投影/异拓扑件）视为 0 分拒绝，而非工具异常
        no_panel = True
        pn, pwn = pg, pw
        blank = np.zeros(CANVAS[::-1], np.uint8)
        cn, cwn = blank, blank
        bc = None
        teal_iou = window_iou = contour_iou = 0.0
        color_delta = 999.0
        cwin_bbox = (0, 0, 0, 0)
        decision = {"status": "no_candidate_panel", "code": "NO_CANDIDATE_PANEL",
                    "identity_score": 0.0, "mirror_score": 0.0, "gap": 0.0,
                    "eps": CHIRALITY_EPS, "mirror_verified": False, "blocked": False,
                    "text": "候选无主色面板，手性不可判",
                    "identity_metrics": {"teal_iou": 0.0, "window_iou": 0.0,
                                         "contour_iou": 0.0},
                    "mirror_metrics": {"teal_iou": 0.0, "window_iou": 0.0,
                                       "contour_iou": 0.0}}
    else:
        # 层1：整门联合归一化 + 固定对应（不再逐扇置换取 max）
        no_panel = False
        bc = cinfo["group_bbox"]
        pn, pwn, cn, cwn = pg, pw, cg, cw
        teal_iou = iou_of(pg, cg)
        window_iou = iou_of(pw, cw)
        contour_iou = contour_iou_of(pg, cg)
        pm_med, cm_med = pa[pteal > 0], ca[cteal > 0]
        color_delta = round(float(np.linalg.norm(
            (np.median(pm_med, axis=0) if len(pm_med) else np.zeros(3)) -
            (np.median(cm_med, axis=0) if len(cm_med) else np.zeros(3)))), 2)
        cwin_bbox = bbox_of(cw) or (0, 0, 0, 0)
        id_score = round(0.45 * teal_iou + 0.35 * window_iou + 0.20 * contour_iou, 4)
        cg_m, cw_m = np.fliplr(cg), np.fliplr(cw)
        m_teal, m_win = iou_of(pg, cg_m), iou_of(pw, cw_m)
        m_contour = contour_iou_of(pg, cg_m)
        mirror_score = round(0.45 * m_teal + 0.35 * m_win + 0.20 * m_contour, 4)
        decision = chirality_decision(id_score, mirror_score)
        decision["identity_metrics"] = {"teal_iou": teal_iou, "window_iou": window_iou,
                                        "contour_iou": contour_iou}
        decision["mirror_metrics"] = {"teal_iou": m_teal, "window_iou": m_win,
                                      "contour_iou": m_contour}

    # 层2：不对称锚点门（默认未配置→如实标 anchor_supported=False，不宣称方向已验证）
    if no_panel:
        anchors = {"status": "no_candidate_panel", "code": None, "ok": False,
                   "anchor_supported": False, "blocked": False, "mirror_verified": False,
                   "checked": 0, "items": [], "text": "候选无面板，跳过层2锚点"}
    else:
        anchors = asymmetric_anchor_gate(
            photo_path, candidate_path, pinfo["group_bbox"], cinfo["group_bbox"],
            anchor_specs=anchor_specs)

    hm_main = os.path.join(out_dir, "%s_heatmap_panel.png" % label)
    hm_win = os.path.join(out_dir, "%s_heatmap_window.png" % label)
    heatmap_bgr(pn, cn, hm_main)
    heatmap_bgr(pwn, cwn, hm_win)

    metrics = {
        "teal_iou": teal_iou, "window_iou": window_iou,
        "contour_iou": contour_iou, "teal_color_delta_rgb": color_delta,
        "candidate_has_panel": not no_panel,
        "photo_panel_bbox": list(pinfo["group_bbox"]),
        "candidate_panel_bbox": list(bc or (0, 0, 0, 0)),
        "photo_window_bbox": list(bbox_of(pw) or (0, 0, 0, 0)),
        "candidate_window_bbox": list(cwin_bbox),
        "panel_group": {"photo": pinfo, "candidate": cinfo},
        "chirality": decision,
        "asymmetric_anchors": anchors,
        "panel_pairing": pairing,
    }
    checks = {k: metrics[k] >= th[k] for k in ("teal_iou", "window_iou", "contour_iou")}
    checks["chirality"] = not bool(decision.get("blocked"))
    checks["asymmetric_anchors"] = not bool(anchors.get("blocked"))

    projection_iou = None
    if step_path:
        if not os.path.isfile(step_path):
            return {"ok": False, "status": "needs_input", "text": "STEP 不存在：%s" % step_path}
        proj_png = os.path.join(out_dir, "%s_step_%s.png" % (label, view))
        hm_proj = os.path.join(out_dir, "%s_heatmap_projection.png" % label)
        _, sil_s = project_step(step_path, view=view, out_png=proj_png,
                                return_mask=True)
        fg_c = foreground_of(candidate_path)
        bs, fc = bbox_of(sil_s), bbox_of(fg_c)
        if bs and fc:
            sn, fn = warp_box(sil_s, bs), warp_box(fg_c, fc)
            projection_iou = iou_of(sn, fn)
            heatmap_bgr(fn, sn, hm_proj)
            metrics["projection_iou"] = projection_iou
            checks["projection_iou"] = projection_iou >= th["projection_iou"]
            metrics["step_projection_png"] = proj_png
            metrics["projection_heatmap"] = hm_proj

    score = round(0.45 * teal_iou + 0.35 * window_iou + 0.20 * contour_iou, 4)
    passed = all(checks.values())
    res = {
        "ok": True, "status": "ok" if passed else "rejected",
        "label": label, "photo": os.path.abspath(photo_path),
        "candidate": os.path.abspath(candidate_path),
        "step_path": os.path.abspath(step_path) if step_path else None,
        "metrics": metrics, "thresholds": th, "checks": checks,
        "score": score, "passed": passed,
        "mirror_verified": bool(decision.get("mirror_verified")
                                or anchors.get("mirror_verified")),
        "chirality_status": decision.get("status"),
        "anchor_status": anchors.get("status"),
        "delivery_gate": "allow" if passed else "block",
        "heatmaps": {"panel": hm_main, "window": hm_win},
        "limits": ["整门联合包围盒归一化（双扇同一仿射、固定对应），未做相机内参/透视矫正",
                   "左右近似对称件（|identity-mirror|<=%.2f）手性记为 symmetric_ambiguous，"
                   "不宣称方向正确；要判左右反装须配置层2不对称锚点" % CHIRALITY_EPS,
                   "以门板主色与观察窗作为结构代理特征，不替代全部细节语义判读",
                   "无标尺照片不输出绝对毫米尺寸（见 photo_scale 门禁）"],
        "text": ("视觉判官 %s：%s（得分 %.4f，门板 IoU %.4f / 观察窗 IoU %.4f / 轮廓 IoU %.4f%s；"
                 "手性 %s / 锚点 %s）"
                 % (label, "放行" if passed else "阻断交付", score, teal_iou, window_iou,
                    contour_iou, (" / 三维投影 IoU %.4f" % projection_iou)
                    if projection_iou is not None else "",
                    decision.get("status"), anchors.get("status"))),
    }
    rp = os.path.join(out_dir, "%s_judge.json" % label)
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    res["report"] = rp
    return res


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if len(a) >= 2:
        print(json.dumps(judge(a[0], a[1], a[2] if len(a) > 2 else None,
                               label=a[3] if len(a) > 3 else "candidate"),
                         ensure_ascii=False, indent=2))
