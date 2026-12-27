# -*- coding: utf-8 -*-
"""无头开源参数化建模后端（V3.5，直接搬运 build123d + OCP/OpenCascade）。

补足 V3.4.0 的四项不足：
1. 不依赖 SolidWorks / 桌面 GUI / Windows COM，可在 Linux 无头与 CI 中跑（build123d + OCP）。
2. 提供 4 种参数化拓扑模板，突破 L2 流水线「只有板式支架一种拓扑」的限制。
4. 参数 JSON 驱动 + 变体派生，改参数即重生成，非一次性固定脚本。
6. 真实 B-Rep 错排冲孔筛筒（不是贴图近似），STEP 中为真实圆柱孔面。

开源许可：build123d Apache-2.0、OCP/OpenCascade LGPL-2.1+、trimesh MIT。
注意：build123d 0.13 的 export_step 在 OCP 8.0.1 上有 TCollection_ExtendedString
兼容缺陷，故 STEP 直接用 OCP 的 STEPControl_Writer 导出；GLB 用 tessellate + trimesh。
"""
import contextlib
import io
import math
import os
import sys

from build123d import Axis, Box, Compound, Cylinder, Polygon, Vector, extrude

try:
    import numpy as np
    import trimesh
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    _OSS_OK = True
    _OSS_ERR = ""
except Exception as _e:
    _OSS_OK = False
    _OSS_ERR = repr(_e)


TEMPLATES = ("bracket_plate", "drum_screen", "box_flange", "frame_weld")

DEFAULTS = {
    "bracket_plate": {
        "base_w": 200.0, "base_d": 150.0, "base_t": 12.0,
        "upright_w": 200.0, "upright_h": 180.0, "upright_t": 12.0,
        "gusset_t": 10.0, "gusset_n": 2,
    },
    "drum_screen": {
        "body_w": 1150.0, "body_d": 1250.0, "body_z0": 430.0, "body_z1": 1600.0,
        "top_cut": 290.0, "flat_top": 285.0, "shell_t": 8.0, "front_open_r": 400.0,
        "drum_od": 904.0, "drum_wall": 6.0, "drum_len": 860.0, "drum_z": 930.0,
        "hole_r": 5.0, "hole_cols": 48, "hole_rows": 8, "hoop_n": 3,
        "leg_w": 90.0, "inlet_w": 200.0, "inlet_d": 175.0, "inlet_h": 114.0,
    },
    "box_flange": {
        "w": 400.0, "d": 300.0, "h": 350.0, "wall": 6.0,
        "flange_w": 35.0, "flange_t": 10.0,
        "hole_r": 4.0, "hole_cols": 0, "hole_rows": 0,
    },
    "frame_weld": {
        "w": 600.0, "d": 400.0, "h": 500.0,
        "tube_w": 40.0, "tube_t": 3.0, "brace": True,
    },
}


def _p(params, key, default):
    v = (params or {}).get(key, default)
    return float(v) if isinstance(v, (int, float)) else v


def _xz_prism(pts_xz, depth_y, y_center=0.0):
    """在 XZ 平面给定多边形，沿 Y 拉伸为实体（Z 向上）。"""
    poly = Polygon([(x, z) for x, z in pts_xz])
    solid = extrude(poly, amount=depth_y)
    solid = solid.rotate(Axis((0, 0, 0), (1, 0, 0)), 90.0)
    return solid.translate(Vector(0.0, y_center + depth_y / 2.0, 0.0))


def _tri_prism_yz(pts_yz, thick_x, x_center):
    """在 YZ 平面给定三角形，沿 X 拉伸为实体。"""
    poly = Polygon([(y, z) for y, z in pts_yz])
    solid = extrude(poly, amount=thick_x)
    solid = solid.rotate(Axis((0, 0, 0), (0, 1, 0)), 90.0)
    return solid.translate(Vector(x_center - thick_x / 2.0, 0.0, 0.0))


def _rect_tube_xz(pts_xz, depth_y, y_center, wall):
    """XZ 截面空心板框（薄壁机壳），沿 Y 拉伸。"""
    xs = [p[0] for p in pts_xz]
    zs = [p[1] for p in pts_xz]
    cx, cz = (min(xs) + max(xs)) / 2.0, (min(zs) + max(zs)) / 2.0
    inner = [(cx + (x - cx) * (1.0 - wall / max(1.0, max(xs) - min(xs))),
              cz + (z - cz) * (1.0 - wall / max(1.0, max(zs) - min(zs)))) for x, z in pts_xz]
    return _xz_prism(pts_xz, depth_y, y_center) - _xz_prism(inner, depth_y + 4.0, y_center)


def _tube_along_y(r_out, r_in, length, y_center, z_center, x_center=0.0):
    outer = Cylinder(r_out, length).rotate(Axis((0, 0, 0), (1, 0, 0)), 90.0)
    inner = Cylinder(r_in, length + 4.0).rotate(Axis((0, 0, 0), (1, 0, 0)), 90.0)
    return (outer - inner).translate(Vector(x_center, y_center, z_center))


def _perforate_tube_y(tube, r_out, r_in, hole_r, hole_cols, hole_rows, y0, y1,
                      z_center, x_center=0.0, margin=40.0):
    """在沿 Y 的圆筒上直接切出错排径向圆孔（真实 B-Rep 圆柱面）。"""
    if hole_cols <= 0 or hole_rows <= 0 or hole_r <= 0:
        return tube, 0
    length = y1 - y0
    tools = []
    for j in range(int(hole_rows)):
        y = y0 + margin + (j * (length - 2 * margin) / max(1, int(hole_rows) - 1))
        off = (j % 2) * math.pi / int(hole_cols)
        for i in range(int(hole_cols)):
            a = 2.0 * math.pi * i / int(hole_cols) + off
            dx, dz = math.cos(a), math.sin(a)
            c = Cylinder(hole_r, (r_out - r_in) + 18.0)
            c = c.rotate(Axis((0, 0, 0), (0, 1, 0)), 90.0 - math.degrees(a))
            rad = (r_in + r_out) / 2.0
            c = c.translate(Vector(x_center + rad * dx, y, z_center + rad * dz))
            tools.append(c)
    res = tube.cut(*tools)
    return res, len(tools)


def _t_bracket_plate(p):
    W, D, t = _p(p, "base_w", 200), _p(p, "base_d", 150), _p(p, "base_t", 12)
    uW, uH, uT = _p(p, "upright_w", 200), _p(p, "upright_h", 180), _p(p, "upright_t", 12)
    gt, gn = _p(p, "gusset_t", 10), int(_p(p, "gusset_n", 2))
    parts = [
        Box(W, D, t).translate(Vector(0, 0, t / 2)),
        Box(uW, uT, uH).translate(Vector(0, -D / 2 + uT / 2, t + uH / 2)),
    ]
    for k in range(max(0, min(4, gn))):
        x = -uW / 2 + (k + 1) * uW / (gn + 1)
        tri = [(-D / 2 + uT, t), (-D / 2 + uT + 60.0, t), (-D / 2 + uT, t + 80.0)]
        parts.append(_tri_prism_yz(tri, gt, x))
    return Compound(parts), {"holes": 0}


def _t_drum_screen(p):
    W, D = _p(p, "body_w", 1150), _p(p, "body_d", 1250)
    z0, z1 = _p(p, "body_z0", 430), _p(p, "body_z1", 1600)
    cut, top = _p(p, "top_cut", 290), _p(p, "flat_top", 285)
    t = _p(p, "shell_t", 8)
    poly = [(-W / 2, z0), (W / 2, z0), (W / 2, z1 - cut),
            (top / 2, z1), (-top / 2, z1), (-W / 2, z1 - cut)]
    shell = _rect_tube_xz(poly, D, 0.0, t)
    # 前脸圆开口（仅切前壁）
    r_open = _p(p, "front_open_r", 400)
    zc = _p(p, "drum_z", 930)
    front_hole = Cylinder(r_open, t + 12.0).rotate(Axis((0, 0, 0), (1, 0, 0)), 90.0)
    front_hole = front_hole.translate(Vector(0, -D / 2 + t / 2, zc))
    shell = shell - front_hole
    parts = [shell]

    # 真实冲孔筛筒
    r_out, wall = _p(p, "drum_od", 904) / 2.0, _p(p, "drum_wall", 6)
    r_in = r_out - wall
    L = _p(p, "drum_len", 860)
    y0, y1 = -D / 2 + 40.0, -D / 2 + 40.0 + L
    yc = (y0 + y1) / 2.0
    drum = _tube_along_y(r_out, r_in, L, yc, zc)
    drum, nholes = _perforate_tube_y(
        drum, r_out, r_in, _p(p, "hole_r", 5),
        int(_p(p, "hole_cols", 48)), int(_p(p, "hole_rows", 8)),
        y0, y1, zc)
    parts.append(drum)
    # 前端法兰环 + 加强箍
    parts.append(_tube_along_y(r_out + 26, r_out - 48, 14.0, y0 + 7.0, zc))
    for k in range(int(_p(p, "hoop_n", 3))):
        yh = y0 + (k + 1) * L / (int(_p(p, "hoop_n", 3)) + 1)
        parts.append(_tube_along_y(r_out + 8, r_out - 1, 18.0, yh, zc))

    # 4 条方管支腿
    lw, lh = _p(p, "leg_w", 90), z0 - 14.0
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(Box(lw, lw, lh).translate(
                Vector(sx * (W / 2 - 80), sy * (D / 2 - 80), 14.0 + lh / 2)))
    # 顶部进料口（空心短颈）
    iw, idp, ih = _p(p, "inlet_w", 200), _p(p, "inlet_d", 175), _p(p, "inlet_h", 114)
    parts.append(Box(iw + 20, idp + 20, ih) - Box(iw, idp, ih + 4))
    parts[-1] = parts[-1].translate(Vector(0, -D / 2 + 220.0, z1 + ih / 2))
    # 底部主溜斗（方变窄出口的空心台体，用两块斜板等效表达）
    parts.append(Box(470, 470, 12).translate(Vector(0, -160.0, z0 - 140.0)))
    parts.append(Box(200, 126, 120).translate(Vector(0, -160.0, z0 - 250.0)))
    return Compound(parts), {"holes": nholes, "drum": "perforated_true_brep"}


def _t_box_flange(p):
    W, D, H, wall = _p(p, "w", 400), _p(p, "d", 300), _p(p, "h", 350), _p(p, "wall", 6)
    fw, ft = _p(p, "flange_w", 35), _p(p, "flange_t", 10)
    box = Box(W, D, H) - Box(W - 2 * wall, D - 2 * wall, H + 4)
    box = box.translate(Vector(0, 0, H / 2))
    flange = (Box(W + 2 * fw, D + 2 * fw, ft) -
              Box(W - 2 * wall, D - 2 * wall, ft + 4))
    parts = [box, flange.translate(Vector(0, 0, H + ft / 2))]
    nh = 0
    cols, rows, hr = int(_p(p, "hole_cols", 0)), int(_p(p, "hole_rows", 0)), _p(p, "hole_r", 4)
    if cols > 0 and rows > 0:
        tools = []
        for j in range(rows):
            z = 40.0 + j * (H - 80.0) / max(1, rows - 1)
            for i in range(cols):
                x = -W / 2 + 30.0 + i * (W - 60.0) / max(1, cols - 1)
                tools.append(Cylinder(hr, D + 20).rotate(
                    Axis((0, 0, 0), (1, 0, 0)), 90.0).translate(Vector(x, 0, z)))
        parts[0] = parts[0].cut(*tools)
        nh = len(tools)
    return Compound(parts), {"holes": nh}


def _t_frame_weld(p):
    W, D, H = _p(p, "w", 600), _p(p, "d", 400), _p(p, "h", 500)
    tw, tt = _p(p, "tube_w", 40), _p(p, "tube_t", 3)
    def sq_tube(dx, dy, dz, center):
        outer = Box(dx, dy, dz)
        inn = Box(max(1, dx - 2 * tt), max(1, dy - 2 * tt), dz + 4)
        if dx < dy:
            inn = Box(dx + 4, max(1, dy - 2 * tt), max(1, dz - 2 * tt))
        return (outer - inn).translate(Vector(*center))
    parts = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(sq_tube(tw, tw, H, (sx * (W / 2 - tw / 2), sy * (D / 2 - tw / 2), H / 2)))
    for sy in (-1, 1):
        for z in (tw / 2, H - tw / 2):
            parts.append(sq_tube(W, tw, tw, (0, sy * (D / 2 - tw / 2), z)))
    for sx in (-1, 1):
        for z in (tw / 2, H - tw / 2):
            parts.append(sq_tube(tw, D - 2 * tw, tw, (sx * (W / 2 - tw / 2), 0, z)))
    if _p(p, "brace", True):
        diag = math.hypot(W - 2 * tw, H - 2 * tw)
        br = sq_tube(24, 24, diag, (0, 0, 0))
        ang = -math.degrees(math.atan2(W - 2 * tw, H - 2 * tw))
        parts.append(br.rotate(Axis((0, 0, 0), (0, 1, 0)), ang).translate(
            Vector(0, D / 2 - tw / 2, H / 2)))
    return Compound(parts), {"holes": 0}


_BUILDERS = {
    "bracket_plate": _t_bracket_plate,
    "drum_screen": _t_drum_screen,
    "box_flange": _t_box_flange,
    "frame_weld": _t_frame_weld,
}


def export_step_ocp(shape, path):
    """用 OCP 原生 STEPControl_Writer 导出 AP214（单位 mm），绕过 build123d 0.13 兼容缺陷。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        w = STEPControl_Writer()
        Interface_Static.SetCVal_s("write.step.unit", "MM")
        st = w.Transfer(shape.wrapped, STEPControl_AsIs)
        ok = w.Write(path)
    return str(st).endswith("IFSelect_RetDone") and str(ok).endswith("IFSelect_RetDone")


def export_glb_trimesh(shape, path, palette=None):
    """逐实体三角化 → 带配色 trimesh.Scene → GLB（浏览器 Web 预览直接加载，Z-up）。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    palette = palette or [
        (0.91, 0.93, 0.92, 1.0), (0.18, 0.60, 0.59, 1.0),
        (0.56, 0.61, 0.64, 1.0), (0.17, 0.36, 0.69, 1.0),
        (0.78, 0.82, 0.83, 1.0), (0.14, 0.17, 0.19, 1.0),
    ]
    scene = trimesh.Scene()
    solids = shape.solids() if hasattr(shape, "solids") else [shape]
    for i, s in enumerate(solids):
        try:
            verts, tris = s.tessellate(1.0)
        except Exception:
            continue
        if not verts or not tris:
            continue
        v = np.array([[p.X, p.Y, p.Z] for p in verts], dtype=np.float64)
        f = np.array(tris, dtype=np.int64)
        rgba = np.array([int(c * 255) for c in palette[i % len(palette)]], dtype=np.uint8)
        mesh = trimesh.Trimesh(vertices=v, faces=f, process=False)
        mesh.visual.face_colors = np.tile(rgba, (len(f), 1))
        scene.add_geometry(mesh, node_name="body_%03d" % i)
    scene.export(path)
    return len(scene.geometry)


def measure(shape):
    bb = shape.bounding_box()
    return {
        "solids": len(shape.solids()),
        "faces": len(shape.faces()),
        "volume_mm3": round(float(shape.volume), 2),
        "bbox_mm": [round(float(v), 2) for v in bb.size],
        "bbox_min": [round(float(v), 2) for v in (bb.min.X, bb.min.Y, bb.min.Z)],
        "bbox_max": [round(float(v), 2) for v in (bb.max.X, bb.max.Y, bb.max.Z)],
    }


def build(spec, out_dir=None, verify=True):
    """spec = {template, params, name, out_step, out_glb, verify}。无 SolidWorks 依赖。"""
    if not _OSS_OK:
        return {"ok": False, "status": "failed", "code": "OSS_BACKEND_MISSING",
                "text": "开源无头后端不可用：%s" % _OSS_ERR}
    template = spec.get("template", "")
    if template not in _BUILDERS:
        return {"ok": False, "status": "needs_input", "code": "UNKNOWN_TEMPLATE",
                "text": "未知模板 %r，可选：%s" % (template, ", ".join(TEMPLATES))}
    params = dict(DEFAULTS[template])
    params.update(spec.get("params") or {})
    try:
        shape, extra = _BUILDERS[template](params)
    except Exception as e:
        return {"ok": False, "status": "failed", "text": "建模失败：%r" % e}
    name = spec.get("name") or template
    out_dir = out_dir or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    step = spec.get("out_step") or os.path.join(out_dir, name + ".step")
    glb = spec.get("out_glb") or os.path.join(out_dir, name + ".glb")
    metrics = measure(shape)
    if metrics["solids"] < 1 or metrics["volume_mm3"] <= 0:
        return {"ok": False, "status": "failed", "text": "数值门未通过：%s" % metrics}
    try:
        ok_step = export_step_ocp(shape, step)
        palette = spec.get("palette")
        if palette is None and template == "drum_screen":
            white = (0.91, 0.93, 0.92, 1.0)
            steel = (0.58, 0.63, 0.66, 1.0)
            dark = (0.40, 0.45, 0.48, 1.0)
            palette = [white, steel, dark, dark, dark, dark,
                       white, white, white, white, (0.76, 0.80, 0.81, 1.0), white, white]
        n_glb = export_glb_trimesh(shape, glb, palette=palette)
    except Exception as e:
        return {"ok": False, "status": "failed", "text": "导出失败：%r" % e}
    if not ok_step or not os.path.exists(step):
        return {"ok": False, "status": "failed", "text": "STEP 导出失败"}
    res = {
        "ok": True, "status": "ok", "template": template, "params": params,
        "metrics": metrics, "extra": extra,
        "step": os.path.abspath(step), "step_bytes": os.path.getsize(step),
        "glb": os.path.abspath(glb), "glb_bytes": os.path.getsize(glb) if os.path.exists(glb) else 0,
        "glb_nodes": n_glb,
        "backend": "build123d 0.13 + OCP/OpenCascade (headless, no SolidWorks)",
        "text": "%s 无头建模完成：%d 实体、%d 面、体积 %.1f mm³、包围盒 %s mm%s" % (
            template, metrics["solids"], metrics["faces"], metrics["volume_mm3"],
            "×".join("%.0f" % v for v in metrics["bbox_mm"]),
            ("、%d 个真实冲孔" % extra["holes"]) if extra.get("holes") else ""),
    }
    if verify and spec.get("verify", True):
        try:
            try:
                from . import step_verify
            except ImportError:
                import step_verify
            v = step_verify.verify(step)
            ins = v.get("inspection") or {}
            n_sol = (ins.get("counts") or {}).get("solid")
            bb_v = ins.get("bbox_size_mm") or []
            match = (n_sol == metrics["solids"] and
                     len(bb_v) == 3 and
                     all(abs(a - b) < 0.5 for a, b in zip(bb_v, metrics["bbox_mm"])))
            res["step_verify"] = {"ok": bool(v.get("ok")) and match, "status": v.get("status"),
                                  "solids": n_sol, "valid": ins.get("valid"),
                                  "bbox_mm": bb_v, "matches_local": match,
                                  "backend": v.get("backend")}
            if not v.get("ok") or not match:
                res["ok"] = False
                res["status"] = "failed"
                res["text"] += "；但 STEP 独立复测未通过或数值不一致：%s" % v.get("text", "")
        except Exception as e:
            res["step_verify"] = {"ok": False, "error": repr(e)}
    return res


if __name__ == "__main__":
    import json
    tpl = sys.argv[1] if len(sys.argv) > 1 else "bracket_plate"
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "_oss_out")
    p = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    print(json.dumps(build({"template": tpl, "params": p}, out), ensure_ascii=False, indent=2))
