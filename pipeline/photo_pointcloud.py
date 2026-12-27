# -*- coding: utf-8 -*-
"""照片 → 带尺度归一化点云（256×3）桥接 + 训练域偏差量化（V3.15，B/C 矛盾 4）。

诚实边界（写进每个返回值的 limitations）：
  - 这不是 VGGT / SfM / 神经多视图重建；只做「已标定正交视图的轮廓交叉体素近似」：
    单视图用轮廓挤出 + 已知厚度先验，双视图用两正交轮廓交集做粗略视觉壳；
  - 必须给定定标（reference_mm + reference_px 或 scale_mm_per_px），否则不编造绝对尺寸，
    返回 CALIBRATION_REQUIRED；
  - 输出点云用于检验 CAD-Recode 的输入域（256×3，[-1,1]^3 居中归一化）与量化 domain_shift，
    不是可直接投产的精确反求几何；仍须内核/视觉判官与人工确认。
"""
import math
import os

try:
    import numpy as np
    from PIL import Image
    _OK = True
    _ERR = ""
except Exception as _e:  # pragma: no cover
    _OK = False
    _ERR = repr(_e)

N_POINTS = 256
DEFAULT_THRESHOLD = 36


def _border_color(arr):
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]], axis=0)
    return np.median(border.astype(np.float32), axis=0)


def silhouette_mask(image_path, threshold=DEFAULT_THRESHOLD, max_dim=256):
    """从照片提取最大前景连通域（PIL+numpy，无 cv2 依赖）。"""
    if not _OK:
        return {"ok": False, "code": "PIL_NUMPY_MISSING", "error": _ERR}
    if not image_path or not os.path.isfile(image_path):
        return {"ok": False, "code": "PHOTO_MISSING", "error": str(image_path)}
    im = Image.open(image_path).convert("RGB")
    w0, h0 = im.size
    scale = min(1.0, float(max_dim) / max(w0, h0))
    if scale < 1.0:
        im = im.resize((max(1, int(w0 * scale)), max(1, int(h0 * scale))))
    a = np.asarray(im).astype(np.float32)
    bg = _border_color(a)
    dist = np.linalg.norm(a - bg, axis=2)
    raw = dist > float(threshold)
    # 最大连通域（4 邻接 BFS，尺寸 ≤256×256，开销可忽略）
    hh, ww = raw.shape
    seen = np.zeros_like(raw, dtype=bool)
    best = []
    for y in range(hh):
        for x in range(ww):
            if not raw[y, x] or seen[y, x]:
                continue
            stack = [(y, x)]
            seen[y, x] = True
            comp = []
            while stack:
                cy, cx = stack.pop()
                comp.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < hh and 0 <= nx < ww and raw[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(comp) > len(best):
                best = comp
    if len(best) < 20:
        return {"ok": False, "code": "SILHOUETTE_EMPTY", "error": "未提取到有效前景轮廓"}
    ys = np.array([p[0] for p in best])
    xs = np.array([p[1] for p in best])
    return {"ok": True, "mask": raw, "points_xy": np.column_stack([xs, ys]),
            "bbox_px": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "orig_size_px": [w0, h0], "resize_scale": scale,
            "area_px": len(best)}


def _deterministic_subsample(arr, n):
    """确定性均匀索引抽样（不随机）：保证同输入同输出。"""
    if len(arr) == n:
        return arr
    idx = np.linspace(0, len(arr) - 1, n).round().astype(int)
    return arr[idx]


def _normalize(pts):
    """缩放到边长 2、中心原点（CAD-Recode demo 约定），clip [-1,1]^3。"""
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    center = (lo + hi) / 2.0
    span = max(float(hi.max() - lo.min()), 1e-6)
    return np.clip((pts - center) * (2.0 / span), -1.0, 1.0)


def point_cloud_from_photos(photo_paths, reference_mm=None, reference_px=None,
                            scale_mm_per_px=None, thickness_mm=None, threshold=DEFAULT_THRESHOLD,
                            n=N_POINTS):
    """标定照片 → 256×3 归一化点云。

    photo_paths: 1 个（正面，轮廓挤出）或 2 个（正面 + 侧面，视觉壳交集）图片路径。
    """
    if not _OK:
        return {"ok": False, "code": "PIL_NUMPY_MISSING", "error": _ERR}
    if not isinstance(photo_paths, (list, tuple)) or len(photo_paths) not in (1, 2):
        return {"ok": False, "code": "BAD_VIEW_COUNT",
                "text": "需 1 或 2 张已标定正交视图照片"}
    if scale_mm_per_px is None:
        if not reference_mm or not reference_px:
            return {"ok": False, "code": "CALIBRATION_REQUIRED",
                    "text": "未提供定标（reference_mm + reference_px 或 scale_mm_per_px）；"
                            "不编造绝对尺寸"}
        scale_mm_per_px = float(reference_mm) / float(reference_px)
    if scale_mm_per_px <= 0 or not math.isfinite(scale_mm_per_px):
        return {"ok": False, "code": "BAD_SCALE", "text": "比例必须为正有限值"}
    masks = []
    for p in photo_paths:
        m = silhouette_mask(p, threshold=threshold)
        if not m["ok"]:
            return m
        masks.append(m)
    # 统一投影到同一像素网格（第二张可能尺寸不同）
    h = max(int(m["bbox_px"][3] - m["bbox_px"][1]) + 1 for m in masks)
    w = max(int(m["bbox_px"][2] - m["bbox_px"][0]) + 1 for m in masks)
    crop = []
    for m in masks:
        x0, y0, x1, y1 = m["bbox_px"]
        ch, cw = y1 - y0 + 1, x1 - x0 + 1
        sub = np.zeros((h, w), dtype=bool)
        sy = (h - ch) // 2
        sx = (w - cw) // 2
        sub[sy:sy + ch, sx:sx + cw] = m["mask"][y0:y1 + 1, x0:x1 + 1]
        crop.append(sub)
    w_mm, h_mm = w * scale_mm_per_px, h * scale_mm_per_px
    d_mm = float(thickness_mm) if thickness_mm else max(w_mm, h_mm) * 0.25
    if d_mm <= 0 or not math.isfinite(d_mm):
        return {"ok": False, "code": "BAD_THICKNESS", "text": "厚度先验必须为正有限值"}

    if len(crop) == 1:
        # 轮廓前后表面 + 侧壁近似采样
        ys, xs = np.nonzero(crop[0])
        sel = _deterministic_subsample(np.column_stack([xs, ys]), max(8, n // 2))
        front = np.column_stack([sel[:, 0] * scale_mm_per_px,
                                 sel[:, 1] * scale_mm_per_px,
                                 np.full(len(sel), d_mm)])
        back = front.copy()
        back[:, 2] = 0.0
        pts = np.vstack([front, back])
    else:
        # 双正交视图视觉壳：在三轴对称包围盒内保留两轮廓都覆盖的体素中心
        m0, m1 = crop[0], crop[1]
        dz = max(2, min(16, int(round(d_mm / scale_mm_per_px))))
        coords = []
        for z in range(dz):
            for y in range(h):
                for x in range(w):
                    if m0[y, x] and m1[y, min(z * h // dz, h - 1)]:
                        coords.append((x, y, z))
        if len(coords) < 8:
            return {"ok": False, "code": "VISUAL_HULL_EMPTY",
                    "text": "双视图轮廓交集为空：视图不正交或标定不一致"}
        coords = np.array(coords)
        sel = _deterministic_subsample(coords, n)
        pts = np.column_stack([sel[:, 0] * scale_mm_per_px,
                               sel[:, 1] * scale_mm_per_px,
                               sel[:, 2] * d_mm / dz])

    pts = _deterministic_subsample(pts, n)
    norm = _normalize(pts)
    return {"ok": True, "n_points": int(n), "points": norm.tolist(),
            "scale_mm_per_px": round(scale_mm_per_px, 6),
            "estimated_bbox_mm": [round(w_mm, 3), round(h_mm, 3), round(d_mm, 3)],
            "source": "calibrated_silhouette_extrusion" if len(crop) == 1 else "calibrated_orthogonal_visual_hull",
            "domain_shift": "unverified",
            "limitations": [
                "非 VGGT/SfM 神经多视图重建；仅轮廓挤出/视觉壳近似，不还原凹陷与内腔",
                "需要已标定正交视图与已知厚度先验，否则 fail-closed",
                "仅用于 CAD-Recode 输入域迁移性测试，不得作为精确反求几何投产",
            ]}


def domain_shift_report(points, expected_n=N_POINTS):
    """对 256×3 归一化点云做可复现的统计描述与域偏差量化（不伪造训练分布）。"""
    if not _OK:
        return {"ok": False, "code": "PIL_NUMPY_MISSING", "error": _ERR}
    try:
        a = np.asarray(points, dtype=np.float64)
    except Exception as e:
        return {"ok": False, "code": "BAD_POINTS", "error": repr(e)}
    if a.ndim != 2 or a.shape[1] != 3 or len(a) == 0:
        return {"ok": False, "code": "BAD_POINTS", "error": "点云须为 N×3"}
    lo, hi = a.min(axis=0), a.max(axis=0)
    center = (lo + hi) / 2.0
    span = hi - lo
    in_range = bool(np.all(a >= -1.0 - 1e-6) and np.all(a <= 1.0 + 1e-6))
    # 轴向平面占比：程序化 CAD 点云常有大面积平面，照片近似轮廓点云缺少此结构
    near_axis = np.column_stack([np.abs(a[:, k] - a[:, k].round()) < 1e-3 for k in range(3)])
    axis_plane_ratio = float(np.mean(np.any(near_axis, axis=1)))
    return {"ok": True, "n_points": int(len(a)), "expected_n": expected_n,
            "count_match": int(len(a)) == expected_n,
            "normalized_range_ok": in_range,
            "bbox_center": [round(float(x), 4) for x in center],
            "bbox_extent": [round(float(x), 4) for x in span],
            "axis_plane_ratio": round(axis_plane_ratio, 4),
            "domain_shift": "unverified",
            "note": "训练域为干净程序化 CAD 点云（DeepCAD/Fusion360/CC3D）；"
                    "缺少官方训练样本分布，故只给统计描述与形态差异，不编造分布距离数值"}
