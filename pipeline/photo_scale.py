# -*- coding: utf-8 -*-
"""标尺与相机标定（V3.7 / P1-2，OpenCV 5.0）。

1) 参考物绝对尺度标定：给定一段已知实际毫米长度（如门宽 559 mm / 550 px），
   用 oss_photo 的色掩膜轮廓量取并给出 mm/px 比例、量化不确定度与交付门；
   无标尺时强制标注「仅比例模型，待标定」并阻断绝对毫米交付，绝不编造尺寸。
2) 相机内参/位姿标定：棋盘格 cv2.calibrateCamera + cv2.solvePnP +
   cv2.findEssentialMat/recoverPose（无标定的多视图几何先验，COLMAP/VGGT 类思路的
   轻量 OpenCV 实现）。
3) 多视图尺度一致性复核：多个视角共享 3D 标定点时交叉验证 mm 尺度漂移。

边界：不做密集 MVS/SfM 重建，不把弱纹理车间照片当成已标定相机；无标尺照片仍为比例模型。
"""
import json
import math
import os

try:
    import cv2
    import numpy as np
    _CV_OK = True
    _CV_ERR = ""
except Exception as _e:  # pragma: no cover
    _CV_OK = False
    _CV_ERR = repr(_e)

try:
    from . import oss_photo
except ImportError:
    import oss_photo

RATIO_ONLY_LABEL = "仅比例模型，待标定"
MIN_REF_PX = 80          # 定标基准低于 80 px 时量化误差过大，拒绝绝对毫米交付
MAX_SCALE_ERR_PCT = 3.0  # 多视图尺度一致性阈值


def scale_from_reference(image_path, reference_mm=None, reference_px=None,
                         color="teal", roi=None, out_annotated=None,
                         min_ref_px=MIN_REF_PX, expected_mm=None):
    """参考物定标；无 reference_mm 时强制返回比例模型标注并阻断交付。"""
    if not _CV_OK:
        return {"ok": False, "status": "failed", "code": "OPENCV_MISSING", "text": _CV_ERR}
    if not os.path.isfile(image_path):
        return {"ok": False, "status": "needs_input", "text": "照片不存在：%s" % image_path}
    if reference_mm is None or float(reference_mm) <= 0:
        return {
            "ok": False, "status": "needs_input", "scale_status": "ratio_only",
            "model_label": RATIO_ONLY_LABEL, "delivery_gate": "block",
            "absolute_mm_allowed": False, "scale_mm_per_px": None,
            "reasons": ["缺少已知实际长度的标尺参考物，无法由像素反推绝对毫米"],
            "text": "未定标：%s；绝对毫米交付已阻断" % RATIO_ONLY_LABEL,
        }
    r = oss_photo.measure_photo(image_path, reference_mm=reference_mm,
                                reference_px=reference_px, color=color,
                                roi=roi, out_annotated=out_annotated)
    if not r.get("ok"):
        return dict(r, scale_status="ratio_only", model_label=RATIO_ONLY_LABEL,
                    delivery_gate="block", absolute_mm_allowed=False)
    ref_px = float(reference_px) if reference_px else float(r["bbox_px"][2] - r["bbox_px"][0] + 1)
    scale = float(reference_mm) / ref_px
    quant_err_px_pct = 100.0 / max(1.0, ref_px)
    sufficient = ref_px >= min_ref_px
    err_pct = None
    if expected_mm is not None:
        got = r["bbox_mm"][0]
        err_pct = round(abs(got - float(expected_mm)) / float(expected_mm) * 100.0, 3)
    return {
        "ok": bool(sufficient), "status": "ok" if sufficient else "rejected",
        "scale_status": "calibrated" if sufficient else "ratio_only",
        "model_label": "绝对毫米已定标" if sufficient else RATIO_ONLY_LABEL,
        "delivery_gate": "allow" if sufficient else "block",
        "absolute_mm_allowed": bool(sufficient),
        "image": os.path.abspath(image_path), "color": color,
        "reference_mm": float(reference_mm), "reference_px": round(ref_px, 2),
        "scale_mm_per_px": round(scale, 6),
        "bbox_px": r["bbox_px"], "bbox_mm": r["bbox_mm"],
        "pixel_quantization_error_pct": round(quant_err_px_pct, 3),
        "expected_width_mm": expected_mm, "width_error_pct": err_pct,
        "median_hex": r["median_hex"], "annotated": r.get("annotated"),
        "reasons": [] if sufficient else ["定标基准仅 %.1f px（<%d px），绝对尺寸不可信" % (ref_px, min_ref_px)],
        "limits": ["单参考物线性比例，未做相机内参/透视矫正",
                   "参考物需与被量部位近似共面；广角畸变会带来系统误差"],
        "text": ("定标 %.4f mm/px（%.1f mm / %.1f px）：%s%s"
                 % (scale, float(reference_mm), ref_px,
                    ("宽高 %.1f×%.1f mm" % tuple(r["bbox_mm"])) if r["bbox_mm"][0]
                    else "仅像素轮廓",
                    ("，对照 %.1f mm 误差 %.2f%%" % (expected_mm, err_pct))
                    if err_pct is not None else "")),
    }


def synth_checkerboard(path, square_mm=25.0, cols=9, rows=6,
                       K=None, rvec=None, tvec=None, size=(900, 700), seed=0):
    """确定性合成带真值内参/外参的棋盘格视图，用于标定算法自测。"""
    K = np.asarray(K if K is not None else
                   [[1200, 0, size[0] / 2], [0, 1200, size[1] / 2], [0, 0, 1]], np.float64)
    rvec = np.asarray(rvec if rvec is not None else [0.12, -0.18, 0.22], np.float64)
    tvec = np.asarray(tvec if tvec is not None else [0, 0, 420], np.float64)
    obj = np.zeros(((cols - 1) * (rows - 1), 3), np.float32)
    for i in range(rows - 1):
        for j in range(cols - 1):
            obj[i * (cols - 1) + j] = ((j - (cols - 2) / 2.0) * square_mm,
                                       (i - (rows - 2) / 2.0) * square_mm, 0)
    img_pts, _ = cv2.projectPoints(obj, rvec, tvec, K, None)
    img_pts = img_pts.reshape(-1, 2)
    cell = 60
    board = np.full(((rows + 2) * cell, (cols + 2) * cell), 255, np.uint8)
    # 内棋盘黑白相间，四周留一圈白边，角点为 4 格交汇处
    for i in range(rows):
        for j in range(cols):
            if (i + j) % 2 == 0:
                board[(i + 1) * cell:(i + 2) * cell,
                      (j + 1) * cell:(j + 2) * cell] = 0
    src = np.asarray([[(j + 1) * cell, (i + 1) * cell]
                      for i in range(rows - 1) for j in range(cols - 1)], np.float32)
    H, _ = cv2.findHomography(src, img_pts.astype(np.float32))
    warped = cv2.warpPerspective(board, H, size, flags=cv2.INTER_NEAREST, borderValue=255)
    vis = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ok, buf = cv2.imencode(".png", vis)
    buf.tofile(path)
    return {"path": path, "K": K.tolist(), "rvec": rvec.tolist(), "tvec": tvec.tolist(),
            "object_points_mm": obj.tolist(), "image_points_px": img_pts.tolist(),
            "square_mm": square_mm}


def calibrate_camera_from_views(view_infos, pattern=(9, 6), square_mm=25.0,
                                size=None, out_intrinsics=None):
    """多视角棋盘格标定：返回内参 K、畸变、每视角位姿与重投影 RMS。"""
    if not _CV_OK:
        return {"ok": False, "status": "failed", "code": "OPENCV_MISSING", "text": _CV_ERR}
    cols, rows = int(pattern[0]), int(pattern[1])
    objp = np.zeros(((cols - 1) * (rows - 1), 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols - 1, 0:rows - 1].T.reshape(-1, 2) * float(square_mm)
    objpts, imgpts, shapes = [], [], []
    for v in view_infos:
        p = v["path"] if isinstance(v, dict) else v
        # cv2.imread 在中文路径下会静默失败，使用 imdecode + fromfile
        im = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            return {"ok": False, "status": "failed", "text": "无法读取标定图：%s" % p}
        shapes.append(im.shape[:2][::-1])
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        found, corners = cv2.findChessboardCornersSB(gray, (cols - 1, rows - 1), None)
        if not found:
            return {"ok": False, "status": "failed", "text": "棋盘格角点检测失败：%s" % p}
        ref = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1),
                               (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1e-4))
        objpts.append(objp)
        imgpts.append(ref)
    if len(objpts) < 3:
        return {"ok": False, "status": "needs_input", "text": "至少需要 3 个不同位姿视角"}
    wh = size or shapes[0]
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(
        objpts, imgpts, wh, None, None,
        criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6))
    poses = []
    for o, i, rv, tv in zip(objpts, imgpts, rvecs, tvecs):
        proj, _ = cv2.projectPoints(o, rv, tv, K, dist)
        e = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - i.reshape(-1, 2)) ** 2, axis=1))))
        poses.append({"rvec": rv.reshape(-1).tolist(), "tvec_mm": tv.reshape(-1).tolist(),
                      "reprojection_rmse_px": round(e, 4)})
    res = {
        "ok": bool(rms < 1.5), "status": "ok" if rms < 1.5 else "rejected",
        "view_count": len(objpts), "pattern": [cols, rows], "square_mm": square_mm,
        "K": K.tolist(), "distortion": dist.reshape(-1).tolist(),
        "fx_px": round(float(K[0, 0]), 3), "fy_px": round(float(K[1, 1]), 3),
        "cx_px": round(float(K[0, 2]), 3), "cy_px": round(float(K[1, 2]), 3),
        "rms_reprojection_px": round(float(rms), 4), "poses": poses,
        "text": "%d 视角标定：fx=%.1f fy=%.1f，重投影 RMS %.4f px" % (len(objpts), K[0, 0], K[1, 1], rms),
    }
    if out_intrinsics:
        os.makedirs(os.path.dirname(os.path.abspath(out_intrinsics)), exist_ok=True)
        with open(out_intrinsics, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        res["intrinsics_file"] = os.path.abspath(out_intrinsics)
    return res


def pose_from_known_points(object_pts_mm, image_pts_px, K, dist=None, method="SOLVEPNP_ITERATIVE"):
    """已知 3D 标定点 + 2D 像点 → PnP 位姿与绝对尺度重投影误差。"""
    o = np.asarray(object_pts_mm, np.float64)
    i = np.asarray(image_pts_px, np.float64)
    k = np.asarray(K, np.float64)
    if not _CV_OK or len(o) < 4 or len(o) != len(i):
        return {"ok": False, "status": "needs_input", "text": "PnP 至少需要 4 组一一对应的 3D/2D 点"}
    ok, rvec, tvec = cv2.solvePnP(o, i, k, dist, flags=getattr(cv2, method))
    if not ok:
        return {"ok": False, "status": "failed", "text": "solvePnP 求解失败"}
    proj, _ = cv2.projectPoints(o, rvec, tvec, k, dist)
    rmse = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - i) ** 2, axis=1))))
    return {"ok": bool(rmse < 3.0), "status": "ok" if rmse < 3.0 else "rejected",
            "method": method, "rvec": rvec.reshape(-1).tolist(),
            "tvec_mm": tvec.reshape(-1).tolist(),
            "camera_distance_mm": round(float(np.linalg.norm(tvec)), 2),
            "reprojection_rmse_px": round(rmse, 4),
            "text": "PnP 位姿求解：重投影 RMSE %.4f px，相机距 %.1f mm" % (rmse, float(np.linalg.norm(tvec)))}


def essential_pose_from_correspondences(pts1, pts2, K=None, threshold=1.0):
    """无标定多视图几何先验：5 点本质矩阵 + 本质分解（COLMAP/VGGT 类位姿先验）。"""
    p1 = np.asarray(pts1, np.float64).reshape(-1, 2)
    p2 = np.asarray(pts2, np.float64).reshape(-1, 2)
    if len(p1) < 5 or len(p1) != len(p2):
        return {"ok": False, "status": "needs_input", "text": "本质矩阵至少需要 5 组对应点"}
    k = np.asarray(K, np.float64) if K is not None else None
    E, mask = cv2.findEssentialMat(p1, p2, cameraMatrix=k, method=cv2.RANSAC,
                                   prob=0.999, threshold=threshold)
    if E is None:
        return {"ok": False, "status": "failed", "text": "本质矩阵求解失败"}
    n, R, t, inl = cv2.recoverPose(E, p1, p2, cameraMatrix=k, mask=mask)
    ratio = float(np.count_nonzero(inl)) / len(inl)
    return {"ok": bool(n >= 5 and ratio >= 0.6),
            "status": "ok" if n >= 5 and ratio >= 0.6 else "rejected",
            "inlier_count": int(n), "inlier_ratio": round(ratio, 4),
            "R": R.tolist(), "t_direction": t.reshape(-1).tolist(),
            "calibrated": k is not None,
            "limits": ["本质分解仅给旋转与平移方向，尺度未知（需标尺锚定）"],
            "text": "本质矩阵位姿：内点 %d/%d（%.1f%%），尺度待标尺锚定"
                    % (n, len(inl), ratio * 100)}


def multiview_scale_check(view_scales, max_err_pct=MAX_SCALE_ERR_PCT):
    """多视角尺度一致性门禁：已定标视角的 mm/px 离散度不得超过阈值。"""
    vals = [float(v) for v in view_scales if v and float(v) > 0]
    if len(vals) < 2:
        return {"ok": False, "status": "needs_input", "model_label": RATIO_ONLY_LABEL,
                "delivery_gate": "block", "text": "至少需 2 个已定标视角才能做尺度一致性复核"}
    med = float(np.median(vals))
    errs = [abs(v - med) / med * 100.0 for v in vals]
    worst = max(errs)
    ok = worst <= max_err_pct
    return {"ok": ok, "status": "ok" if ok else "rejected",
            "scale_mm_per_px": round(med, 6), "view_scales": vals,
            "max_deviation_pct": round(worst, 3), "threshold_pct": max_err_pct,
            "delivery_gate": "allow" if ok else "block",
            "model_label": "绝对毫米已定标" if ok else RATIO_ONLY_LABEL,
            "text": "多视角尺度一致性：中位 %.5f mm/px，最大偏差 %.2f%%（门限 %.1f%%）"
                    % (med, worst, max_err_pct)}


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if a:
        print(json.dumps(scale_from_reference(
            a[0], float(a[1]) if len(a) > 1 else None,
            float(a[2]) if len(a) > 2 else None), ensure_ascii=False, indent=2))
