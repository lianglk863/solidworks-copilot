# -*- coding: utf-8 -*-
"""装配式镀锌波纹钢板锥底粮仓 三维建模（SolidWorks COM，多实体单零件）。

依据：GB 50322-2011《粮食钢板筒仓设计规范》、锦邦/雪莱装配式镀锌波纹钢板锥底仓、
US5836480（hopper bottom 方管支腿）。几何核心见 pipeline/grain_silo.py。

坐标：Front Plane 草图 (x,y)->世界(X,Y)，拉伸沿 +Z；
      Right Plane 草图 (u,v)->世界(Z=-u, Y=v)，绕 u=0 中心线旋转即绕世界 Z 轴回转。

SolidWorks 2023 实测建模约束（探针 _probe_*.py 二分得出）：
- 同一文档最多只能成功建 4 个回转特征（第 5 个起 FeatureRevolve2 返回 None，EditRebuild3 也救不回）
  → 只保留 2 个回转：下锥斗、伞形仓顶+顶帽（合为一条闭合轮廓）；
    环梁/环箍/出料口/护栏全是同心圆环，改用 双圆环拉伸 / 单圆薄壁拉伸，截面完全相同。
- 多实体文档里普通拉伸薄环（径向厚 ≤25mm）会失败；单圆薄壁拉伸（FeatureExtrusionThin2）稳定成功，
  薄环件（环箍 12mm、出料口 4mm）一律走薄壁拉伸；≥30mm 厚的圆环（环梁 355、护栏 40）走双圆环拉伸。
- 一回转草图多轮廓必失败（_probe_hoops.py），每次只回转 1 条闭合轮廓。
- 回转须建在爬梯竖杆等附件拉伸之前（实测 legs+plates 后回转 OK，加 rails 后回转 FAIL）。
- 384 段波纹筒身拉伸放倒数第二（放在回转之后、斜撑之前验证）。
- 3D 斜撑（平面曲面+加厚）放最后。
"""
import argparse
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "pipeline"))
import sw_conn
from sw_conn import typed
import materials as materials_mod
import grain_silo as gs

TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\gb_part.prtdot"
if not os.path.isfile(TPL):
    TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\Part.prtdot"


def _log(m):
    print(m, flush=True)


def _sm(d):
    return typed("ISketchManager", d.SketchManager)


def _fm(d):
    return typed("IFeatureManager", d.FeatureManager)


def _ext(d):
    return typed("IModelDocExtension", d.Extension)


def _plane(d, name):
    import planes
    ok, real = planes.select_plane(_ext(d), d, name)
    if not ok:
        raise RuntimeError("选不中基准面 %s" % name)
    return real


def _poly(sm, pts_m, close=True):
    """在当前 2D 草图里画折线点列（米）。"""
    n = len(pts_m)
    end = n if close else n - 1
    for i in range(end):
        a, b = pts_m[i], pts_m[(i + 1) % n]
        sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)


def _rect(sm, x0, y0, x1, y1):
    sm.CreateLine(x0, y0, 0, x1, y0, 0)
    sm.CreateLine(x1, y0, 0, x1, y1, 0)
    sm.CreateLine(x1, y1, 0, x0, y1, 0)
    sm.CreateLine(x0, y1, 0, x0, y0, 0)


def _extrude_z(d, depth_mm, z0_mm, merge=False):
    """Front Plane 草图沿 +Z 拉伸，起始偏移 z0_mm。"""
    f = _fm(d).FeatureExtrusion2(True, False, False, 0, 0, depth_mm / 1000.0, 0.0,
        False, False, False, False, 0.0, 0.0, False, False, False, False,
        merge, True, True, 3, z0_mm / 1000.0, False)
    if f is None:
        raise RuntimeError("Front Plane 拉伸失败 depth=%.1f z0=%.1f" % (depth_mm, z0_mm))
    return f


def _extrude_x(d, depth_mm, x0_mm, merge=False):
    """Right Plane 草图沿 +X 拉伸，起始偏移 x0_mm。"""
    f = _fm(d).FeatureExtrusion2(True, False, False, 0, 0, depth_mm / 1000.0, 0.0,
        False, False, False, False, 0.0, 0.0, False, False, False, False,
        merge, True, True, 3, x0_mm / 1000.0, False)
    if f is None:
        raise RuntimeError("Right Plane 拉伸失败 depth=%.1f x0=%.1f" % (depth_mm, x0_mm))
    return f


def _annulus_extrude(d, z0_mm, z1_mm, r_in_mm, r_out_mm):
    """Front Plane 双同心圆草图 → 沿 +Z 拉伸 z0..z1 的圆环实体（等价于回转矩形环）。"""
    _plane(d, "front")
    sm = _sm(d)
    sm.InsertSketch(True)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_out_mm / 1000.0)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_in_mm / 1000.0)
    sm.InsertSketch(True)
    return _extrude_z(d, z1_mm - z0_mm, z0_mm)


def _thin_ring_extrude(d, z0_mm, z1_mm, r_in_mm, thick_mm):
    """薄壁圆环：单圆(半径 r_in)草图 + 薄壁拉伸厚 thick 向外 → 环 r_in..r_in+thick。

    实测：多实体文档里双同心圆(薄环)普通拉伸会失败（径向厚 ≤25mm 时必失败），
    改用 FeatureExtrusionThin2 单圆薄壁拉伸稳定成功，截面与回转矩形环完全一致。
    """
    _plane(d, "front")
    sm = _sm(d)
    sm.InsertSketch(True)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_in_mm / 1000.0)
    sm.InsertSketch(True)
    sk = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sk.Select2(False, 0)
    args = (True, False, False, 0, 0, float(z1_mm - z0_mm) / 1000.0, 0.0,
            False, False, False, False, 0.0, 0.0, False, False, False, False,
            False, float(thick_mm) / 1000.0, 0.0, 0, 0, False, False, 0.0,
            True, True, 3, float(z0_mm) / 1000.0, False)
    f = _fm(d).FeatureExtrusionThin2(*args)
    if f is None:
        raise RuntimeError("薄壁圆环拉伸失败 z0=%.1f r_in=%.1f t=%.1f" % (z0_mm, r_in_mm, thick_mm))
    return f


def _revolve_z(d, profiles_mm, merge=False):
    """Right Plane 草图：单个闭合轮廓 (u=-z, v=r) 绕 u 轴(世界 Z) 回转 360°。

    注意：实测多轮廓一次回转必失败（_probe_hoops.py B/D），每次只传 1 条轮廓。
    """
    if len(profiles_mm) != 1:
        raise ValueError("回转每次只允许 1 个闭合轮廓（实测多轮廓回转失败）")
    _plane(d, "right")
    sm = _sm(d)
    sm.InsertSketch(True)
    sm.CreateCenterLine(0.0, 0.0, 0.0, 0.05, 0.0, 0.0)  # 沿 u，v=0 → 世界 Z 轴
    for poly in profiles_mm:
        _poly(sm, [(p[0] / 1000.0, p[1] / 1000.0) for p in poly], close=True)
    sm.InsertSketch(True)
    sk = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sk.Select2(False, 0)
    f = _fm(d).FeatureRevolve2(True, True, False, False, False, False, 0, 0,
                               6.283185307179586, 0.0, False, False, 0.0, 0.0, 0,
                               0.0, 0.0, merge, True, True)
    if f is None:
        raise RuntimeError("回转特征失败（1 个轮廓）")
    return f


def _strut_3d(d, A, B, width_mm, thick_mm):
    """3D 草图矩形(沿水平切向展开 width) → 平面曲面 → 加厚 thick，得斜撑扁钢。"""
    sm = _sm(d)
    ax, ay, az = [v / 1000.0 for v in A]
    bx, by, bz = [v / 1000.0 for v in B]
    dx, dy = bx - ax, by - ay
    Lh = math.hypot(dx, dy) or 1.0
    tx, ty = -dy / Lh, dx / Lh  # 水平切向
    hw = width_mm / 2000.0
    p = [
        (ax + tx * hw, ay + ty * hw, az),
        (bx + tx * hw, by + ty * hw, bz),
        (bx - tx * hw, by - ty * hw, bz),
        (ax - tx * hw, ay - ty * hw, az),
    ]
    sm.Insert3DSketch(True)
    for i in range(4):
        a, b = p[i], p[(i + 1) % 4]
        sm.CreateLine(a[0], a[1], a[2], b[0], b[1], b[2])
    sm.Insert3DSketch(True)
    sk = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sk.Select2(False, 0)
    if not d.InsertPlanarRefSurface():
        raise RuntimeError("斜撑平面曲面失败")
    d.EditRebuild3()
    sf = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sf.Select2(False, 1)
    th = _fm(d).FeatureBossThicken(thick_mm / 2000.0, 2, 0, False, False, True, True)
    if th is None:
        raise RuntimeError("斜撑加厚失败")
    d.EditRebuild3()


def build(sw, params=None, with_accessories=True):
    c = gs.derive(params)
    for x in (sw.GetDocuments() or []):
        sw.CloseDoc(x.GetTitle)
    d = typed("IModelDoc2", sw.NewDocument(TPL, 0, 0, 0))
    if d is None:
        raise RuntimeError("新建零件失败")
    time.sleep(0.3)
    sm = _sm(d)
    # 关闭草图自动推理/吸附（否则已有实体时新草图线会被自动加几何关系/吸附到旧几何，导致轮廓非法）
    for attr, val in (("AddToDB", True), ("DisplayWhenAdded", False), ("InferenceMode", False)):
        try:
            setattr(sm, attr, val)
        except Exception as e:
            _log("草图设置 %s 失败（继续）：%s" % (attr, e))
    try:
        _log("草图设置：AddToDB=%s DisplayWhenAdded=%s InferenceMode=%s" % (
            sm.AddToDB, sm.DisplayWhenAdded, sm.InferenceMode))
    except Exception as e:
        _log("草图设置回读失败：%s" % e)
    pd = typed("IPartDoc", d)
    R = c["R"]

    # 建模顺序（实测约束见文件头）：拉伸(支腿/底脚板/圆环件) → 2 个回转(锥斗、仓顶+顶帽)
    # → 附件拉伸(爬梯/踏棍/检修门) → 波纹筒身(最后拉伸) → 3D 斜撑(加厚面)。

    # 1) 方管支腿 × n_legs（Front Plane 空心方管截面，一次拉伸）
    _plane(d, "front")
    sm.InsertSketch(True)
    a = c["leg_tube"] / 1000.0
    t = c["leg_wall"] / 1000.0
    for th in c["leg_angles"]:
        cx = c["leg_circle_r"] / 1000.0 * math.cos(th)
        cy = c["leg_circle_r"] / 1000.0 * math.sin(th)
        _rect(sm, cx - a / 2, cy - a / 2, cx + a / 2, cy + a / 2)
        _rect(sm, cx - a / 2 + t, cy - a / 2 + t, cx + a / 2 - t, cy + a / 2 - t)
    leg_z0 = c["base_plate_t"] + c["gap"]
    _extrude_z(d, c["leg_height"] - leg_z0, leg_z0)
    _log("1 方管支腿 OK：%d 根 %.0f×%.0f×%.0f" % (c["n_legs"], c["leg_tube"], c["leg_tube"], c["leg_wall"]))

    # 2) 底脚板 × n_legs（z=0..base_plate_t，与支腿留 gap）
    _plane(d, "front")
    sm.InsertSketch(True)
    bp = c["base_plate"] / 1000.0
    for th in c["leg_angles"]:
        cx = c["leg_circle_r"] / 1000.0 * math.cos(th)
        cy = c["leg_circle_r"] / 1000.0 * math.sin(th)
        _rect(sm, cx - bp / 2, cy - bp / 2, cx + bp / 2, cy + bp / 2)
    sm.InsertSketch(True)
    _extrude_z(d, c["base_plate_t"], 0.0)
    _log("2 底脚板 OK：%d 块" % c["n_legs"])

    # 3) 支腿顶环梁（圆环拉伸）
    _annulus_extrude(d, c["z_ring0"], c["z_ring1"], c["r_ring_in"], c["r_ring_out"])
    _log("3 支腿顶环梁 OK：φ%.0f/φ%.0f×%.0f" % (2 * c["r_ring_out"], 2 * c["r_ring_in"], c["z_ring1"] - c["z_ring0"]))

    # 4) 环向加强箍 × hoop_count（薄壁圆环拉伸：r_hoop_in..r_hoop_out 厚 12）
    for k, z in enumerate(c["hoop_zs"]):
        _thin_ring_extrude(d, z - c["hoop_h"] / 2, z + c["hoop_h"] / 2,
                           c["r_hoop_in"], c["hoop_t"])
    _log("4 环向加强箍 OK：%d 道" % len(c["hoop_zs"]))

    # 5) 出料口短管（薄壁圆环拉伸，锥斗底口以下 outlet_len）
    _thin_ring_extrude(d, c["z_out0"], c["z_out1"],
                       c["hopper_outlet_r"] - c["hopper_t"], c["hopper_t"])
    _log("5 出料口 OK：φ%.0f z=%.0f..%.0f" % (2 * c["hopper_outlet_r"], c["z_out0"], c["z_out1"]))

    if with_accessories:
        # 6) 顶部护栏（仓顶檐口外一圈环形扶手，圆环拉伸）
        _annulus_extrude(d, c["guard_z0"], c["guard_z1"], c["guard_r_in"], c["guard_r_out"])
        _log("6 顶部护栏 OK：环中心φ%.0f z=%.0f..%.0f" % (2 * c["guard_r"], c["guard_z0"], c["guard_z1"]))

    # 7) 下锥斗（单轮廓回转薄壳）
    hop = gs.cone_shell_profile(c["z_hop0"], c["hopper_outlet_r"], c["z_hop1"],
                                c["hopper_top_r"], c["hopper_t"])
    _revolve_z(d, [hop])
    _log("7 下锥斗 OK：锥角 %.1f°" % c["hop_angle_deg"])

    # 8) 伞形仓顶 + 顶帽（合一单轮廓回转薄壳）
    roof = gs.roof_shell_profile(c)
    _revolve_z(d, [roof])
    _log("8 伞形仓顶+顶帽 OK：顶高 %.0fmm" % c["z_cap1"])

    if with_accessories:
        # 9) 外爬梯（+X 侧）：两根竖杆
        ladder_x = c["ladder_x"]
        half_w = c["ladder_half_w"]
        rail = c["ladder_rail"]
        _plane(d, "front")
        sm.InsertSketch(True)
        for s in (-1, 1):
            yc = s * half_w / 1000.0
            _rect(sm, ladder_x / 1000.0 - rail / 2000.0, yc - rail / 2000.0,
                  ladder_x / 1000.0 + rail / 2000.0, yc + rail / 2000.0)
        sm.InsertSketch(True)
        _extrude_z(d, c["ladder_len"], c["ladder_z0"])
        # 10) 踏棍（Right Plane 矩形，沿 +X 拉伸，缩到竖杆内侧避让）
        _plane(d, "right")
        sm.InsertSketch(True)
        rung_half = c["rung_half"]
        ht = c["rung_t"] / 2.0
        for z in c["rung_zs"]:
            _rect(sm, -(z + ht) / 1000.0, -rung_half / 1000.0,
                  -(z - ht) / 1000.0, rung_half / 1000.0)
        sm.InsertSketch(True)
        _extrude_x(d, c["rung_depth"], ladder_x - c["rung_depth"] / 2.0)
        _log("9 外爬梯 OK：竖杆 2 根(长%.0f) + 踏棍 %d 根" % (c["ladder_len"], len(c["rung_zs"])))

        # 11) 检修门（+X 侧下部，平板门简化为实体门板）
        door_z0, door_z1 = c["door_z0"], c["door_z1"]
        door_half = c["door_half_w"]
        _plane(d, "right")
        sm.InsertSketch(True)
        _rect(sm, -door_z1 / 1000.0, -door_half / 1000.0,
              -door_z0 / 1000.0, door_half / 1000.0)
        sm.InsertSketch(True)
        _extrude_x(d, c["door_t"], c["r_crest"] + c["gap"])
        _log("10 检修门 OK：宽%.0f×高%.0f z=%.0f..%.0f" % (2 * door_half, door_z1 - door_z0, door_z0, door_z1))

    # 12) 波纹筒身（Front Plane 闭合波纹环截面，z_cyl0 起拉伸 cyl_h）
    _plane(d, "front")
    sm.InsertSketch(True)
    pts = gs.corrugated_ring_points(c, n_seg_per_wave=2)
    _poly(sm, [(x / 1000.0, y / 1000.0) for x, y in pts], close=True)
    sm.InsertSketch(True)
    _extrude_z(d, c["cyl_h"], c["z_cyl0"])
    _log("11 波纹筒身 OK：%d 轮廓点，高 %.0fmm" % (len(pts), c["cyl_h"]))

    # 13) X 向斜撑（相邻支腿交叉；端点内缩避让方管，两撑法向错开避让交叉点）
    n = c["n_legs"]
    rl = c["leg_circle_r"]
    z_lo = c["base_plate_t"] + 200.0
    z_hi = c["leg_height"] - 100.0
    inset = c["leg_tube"] / 2.0 + c["gap"]
    off = c["brace_t"] / 2.0 + c["gap"]
    for i in range(n):
        t0, t1 = c["leg_angles"][i], c["leg_angles"][(i + 1) % n]
        P0 = (rl * math.cos(t0), rl * math.sin(t0))
        P1 = (rl * math.cos(t1), rl * math.sin(t1))
        chord = (P1[0] - P0[0], P1[1] - P0[1])
        cl = math.hypot(*chord)
        ux, uy = chord[0] / cl, chord[1] / cl
        nx, ny = -uy, ux  # 弦水平法向
        Q0 = (P0[0] + ux * inset, P0[1] + uy * inset)
        Q1 = (P1[0] - ux * inset, P1[1] - uy * inset)
        _strut_3d(d, (Q0[0] + nx * off, Q0[1] + ny * off, z_lo),
                     (Q1[0] + nx * off, Q1[1] + ny * off, z_hi), c["brace_w"], c["brace_t"])
        _strut_3d(d, (Q1[0] - nx * off, Q1[1] - ny * off, z_lo),
                     (Q0[0] - nx * off, Q0[1] - ny * off, z_hi), c["brace_w"], c["brace_t"])
    _log("12 X 向斜撑 OK：%d 根" % (2 * n))

    d.EditRebuild3()
    bodies = pd.GetBodies2(0, True) or []
    box = [round(float(x) * 1000.0, 3) for x in pd.GetPartBox(True)]
    mp = typed("IMassProperty", _ext(d).CreateMassProperty2())
    res = {
        "body_count": len(bodies),
        "box_mm": box,
        "size_mm": [round(box[3] - box[0], 2), round(box[4] - box[1], 2), round(box[5] - box[2], 2)],
        "volume_mm3": round(float(mp.Volume) * 1e9, 1),
        "face_count": sum(len(typed("IBody2", b).GetFaces()) for b in bodies),
        "params": {k: v for k, v in c.items() if not isinstance(v, list)},
    }
    r = materials_mod.resolve("Q235B")
    if r:
        pd.SetMaterialPropertyName2("", r["library"], r["material"])
        mp2 = typed("IMassProperty", _ext(d).CreateMassProperty2())
        res["material"] = "Q235B（表面热镀锌，镀锌层 275g/m²）"
        res["mass_kg"] = round(float(mp2.Mass), 3)
    else:
        res["material"] = "未赋"
    return d, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--diameter", type=float, default=5000.0)
    ap.add_argument("--height", type=float, default=30000.0)
    ap.add_argument("--leg-height", type=float, default=2000.0)
    ap.add_argument("--n-legs", type=int, default=8)
    ap.add_argument("--leg-tube", type=float, default=150.0)
    ap.add_argument("--leg-wall", type=float, default=6.0)
    ap.add_argument("--no-accessories", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    params = {"diameter": args.diameter, "height": args.height,
              "leg_height": args.leg_height, "n_legs": args.n_legs,
              "leg_tube": args.leg_tube, "leg_wall": args.leg_wall}
    sw = sw_conn.connect()
    _log("SW %s" % sw.RevisionNumber())
    d, res = build(sw, params, with_accessories=not args.no_accessories)
    _log("回读：%s" % res)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    if not d.SaveAs(args.out) or not os.path.isfile(args.out):
        raise RuntimeError("保存失败")
    _log("已保存：%s (%d B)" % (args.out, os.path.getsize(args.out)))
    sw.CloseDoc(d.GetTitle)
    return res


if __name__ == "__main__":
    main()
