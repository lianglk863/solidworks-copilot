# -*- coding: utf-8 -*-
"""V3.0 螺栓装配可拆装版粮仓建模（SolidWorks COM，多实体单零件）。

V3.0（2026-12-25）：节点板 φ18 通孔实建 —— 32 块 t12 节点板在 _poly3d 同一 3D 草图内加 36 边形孔环
（2×φ18 ×16 块 + 4×φ18 ×16 块 = 96 孔），平面曲面带内环、加厚后为真实贯穿孔；实体总数仍 864，
总重减少 96 孔材料 ≈ 2.31 kg。其余几何沿用 V2.9（柱间支撑：上下 2 道横撑 + 单斜撑 + 竖节点板插板 + M16×110 穿螺栓）。

以下为 V2.8 起沿用的结构/装配整改要点：

V2.8 相对 V2.7 的结构/装配整改（对应 2026-12-25 审计 P0/P1/P3）：
P0 结构
- 环梁改空心环箱（下翼缘 + 腹板 + 上翼缘 3 件），上翼缘 r2040..2500 完整托住筒身底缘与锥斗上口法兰；
  下翼缘不再悬空：支腿顶板 → 下翼缘 → 腹板 → 上翼缘 → 波纹筒身传力连续。
- 筒身底 z=1990（落环梁上翼缘顶面），伞顶檐口底 z=28500（落檐口上法兰顶面），取消 4.3/6mm 悬缝；
  檐口法兰改为上下两片对夹（下片焊筒身顶、上片焊伞顶底），48×M16 位于壳外 r2430，不再埋入筒壁。
- 护栏 3 道环杆改弧形 −40×4 扁钢（+X 留 17° 登顶门洞），立柱 □40×40×3 站屋面；
  顶盖爬梯起点 r2480 移至檐口并穿过护栏门洞，爬梯可上下。
- 检修门移到 −X 侧（与 +X 外爬梯错开），筒身中段真实切出 4 波门洞，门框/门板/2 铰链/门锁齐全。
P1 装配
- 8 根支腿、底脚板、顶板全部按径向旋转放置（不再轴对齐导致外角侵筒壁）；
- 支腿顶板 4×M16 落在方管外侧 ±90（避开管腔），头在板下、螺母在环梁空腔内；
- 底脚板 4×M16 地脚锚栓落在方管外侧 ±92（孔/螺母不和方管打架）；
- 斜撑改 2 壁板 + 2 顶底板 4 片无重叠围成 □80×80×4 真空心方管；两端坐 160×150×10 水平连接板，
  连接板焊于支腿切向面并外伸，板 2×M16（头在板下）完全避开支腿轮廓；上下端均不碰环梁；
- 环箍内缘贴波峰（零缝），±X 搭接板贴环箍外圆、M16 头外露。
P3 重量
- 环梁 5.21t 实心环 → 3 件空心环箱约 1.5t；护栏/立柱/爬梯竖杆改真实空心截面；重量口径可用于报价估算。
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
import build_grain_silo as b

HEX_R = 14.0
HEX_ROT = 30.0


def _hex(sm, cx_mm, cy_mm, r_mm, rot=HEX_ROT):
    cx, cy, r = cx_mm / 1000.0, cy_mm / 1000.0, r_mm / 1000.0
    pts = [(cx + r * math.cos(math.radians(rot + 60 * i)),
            cy + r * math.sin(math.radians(rot + 60 * i))) for i in range(6)]
    for i in range(6):
        a, c = pts[i], pts[(i + 1) % 6]
        sm.CreateLine(a[0], a[1], 0, c[0], c[1], 0)


# ---------------- 草图/特征通用封装 ----------------
def _polys_holes_z(d, polys_mm, holes_mm, z0_mm, depth_mm):
    """Front 平面：若干闭合多边形（mm 点列）+ 圆孔，沿 +Z 拉伸。"""
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for poly in polys_mm:
        b._poly(sm, [(x / 1000.0, y / 1000.0) for x, y in poly], close=True)
    for (cx, cy, r) in holes_mm:
        sm.CreateCircleByRadius(cx / 1000.0, cy / 1000.0, 0.0, r / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_z(d, depth_mm, z0_mm)


def _polys_holes_right_x(d, polys_zy_mm, holes_zy_mm, x0_mm, depth_mm):
    """Right 平面：多边形（z,y 世界 mm）+ 圆孔，沿 +X 拉伸。"""
    b._plane(d, "right")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for poly in polys_zy_mm:
        b._poly(sm, [(-z / 1000.0, y / 1000.0) for z, y in poly], close=True)
    for (z, y, r) in holes_zy_mm:
        sm.CreateCircleByRadius(-z / 1000.0, y / 1000.0, 0.0, r / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_x(d, depth_mm, x0_mm)


def _rect_zy(z0, y0, z1, y1):
    return [(z0, y0), (z1, y0), (z1, y1), (z0, y1)]


def _arc_ring_z(d, z0_mm, z1_mm, r_in_mm, r_out_mm, a0, a1, n=72):
    """Front 平面同心圆弧环段（a0..a1 弧度），沿 Z 拉伸。"""
    pts = []
    for i in range(n + 1):
        th = a0 + (a1 - a0) * i / n
        pts.append((r_out_mm * math.cos(th), r_out_mm * math.sin(th)))
    for i in range(n + 1 - 1, -1, -1):
        th = a0 + (a1 - a0) * i / n
        pts.append((r_in_mm * math.cos(th), r_in_mm * math.sin(th)))
    return _polys_holes_z(d, [pts], [], z0_mm, z1_mm - z0_mm)


def _annulus_holes_z(d, z0_mm, z1_mm, r_in_mm, r_out_mm, holes_polar, hole_r_mm=9.0):
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_out_mm / 1000.0)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_in_mm / 1000.0)
    for (r, th) in holes_polar:
        sm.CreateCircleByRadius(r / 1000.0 * math.cos(th), r / 1000.0 * math.sin(th), 0.0, hole_r_mm / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_z(d, z1_mm - z0_mm, z0_mm)


def _hexes_z(d, centers_mm, z0_mm, depth_mm, r_mm=HEX_R):
    if not centers_mm:
        return None
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (x, y) in centers_mm:
        _hex(sm, x, y, r_mm)
    sm.InsertSketch(True)
    return b._extrude_z(d, depth_mm, z0_mm)


def _hexes_x(d, yz_centers_mm, x0_mm, depth_mm, r_mm=HEX_R):
    if not yz_centers_mm:
        return None
    b._plane(d, "right")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (z, y) in yz_centers_mm:
        _hex(sm, -z, y, r_mm)
    sm.InsertSketch(True)
    return b._extrude_x(d, depth_mm, x0_mm)


def _pole(r, th):
    return (r * math.cos(th), r * math.sin(th))


def _strut_rib(d, A, B, width_t, thick_ns, off_ns=0.0, off_t=0.0):
    """3D 斜板条：沿 A→B，宽 width_t 沿水平切向，厚 thick_ns 沿面法向，可沿法向/切向偏置。"""
    sm = b._sm(d)
    ax, ay, az = [v / 1000.0 for v in A]
    bx, by, bz = [v / 1000.0 for v in B]
    dx, dy, dz = bx - ax, by - ay, bz - az
    Lh = math.hypot(dx, dy) or 1.0
    tx, ty, tz = -dy / Lh, dx / Lh, 0.0
    L3 = math.hypot(Lh, dz)
    ux, uy, uz = dx / L3, dy / L3, dz / L3
    # n_s = t × u（取 z 分量向上）
    nx, ny, nz = ty * uz - tz * uy, tz * ux - tx * uz, tx * uy - ty * ux
    if nz < 0:
        nx, ny, nz = -nx, -ny, -nz
    on = off_ns / 1000.0
    ot = off_t / 1000.0
    aw = (ax + nx * on + tx * ot, ay + ny * on + ty * ot, az + nz * on + tz * ot)
    bw = (bx + nx * on + tx * ot, by + ny * on + ty * ot, bz + nz * on + tz * ot)
    hw = width_t / 2000.0
    p = [
        (aw[0] + tx * hw, aw[1] + ty * hw, aw[2] + tz * hw),
        (bw[0] + tx * hw, bw[1] + ty * hw, bw[2] + tz * hw),
        (bw[0] - tx * hw, bw[1] - ty * hw, bw[2] - tz * hw),
        (aw[0] - tx * hw, aw[1] - ty * hw, aw[2] - tz * hw),
    ]
    sm.Insert3DSketch(True)
    for i in range(4):
        a, c = p[i], p[(i + 1) % 4]
        sm.CreateLine(a[0], a[1], a[2], c[0], c[1], c[2])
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
    th = b._fm(d).FeatureBossThicken(thick_ns / 2000.0, 2, 0, False, False, True, True)
    if th is None:
        raise RuntimeError("斜撑加厚失败")
    d.EditRebuild3()


def _poly3d(d, pts_mm, thick_mm, label="3D板", holes_mm=None):
    """任意方位平面多边形（世界 mm 顶点）→ 3D 草图 → 平面曲面 → 两面对称加厚 thick_mm。
    holes_mm（V3.0）：内孔闭合回路列表（每环为世界 mm 顶点），与外形同一草图；平面曲面按内外环成孔，加厚后即真实通孔。"""
    sm = b._sm(d)
    pm = [(p[0] / 1000.0, p[1] / 1000.0, p[2] / 1000.0) for p in pts_mm]
    n = len(pm)
    sm.Insert3DSketch(True)
    for i in range(n):
        a, c = pm[i], pm[(i + 1) % n]
        sm.CreateLine(a[0], a[1], a[2], c[0], c[1], c[2])
    for hp in (holes_mm or []):
        hm = [(p[0] / 1000.0, p[1] / 1000.0, p[2] / 1000.0) for p in hp]
        m = len(hm)
        for i in range(m):
            a, c2 = hm[i], hm[(i + 1) % m]
            sm.CreateLine(a[0], a[1], a[2], c2[0], c2[1], c2[2])
    sm.Insert3DSketch(True)
    sk = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sk.Select2(False, 0)
    if not d.InsertPlanarRefSurface():
        raise RuntimeError("平面曲面失败：" + label)
    d.EditRebuild3()
    sf = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    sf.Select2(False, 1)
    th = b._fm(d).FeatureBossThicken(thick_mm / 2000.0, 2, 0, False, False, True, True)
    if th is None:
        raise RuntimeError("3D 加厚失败：" + label)
    return th


def _nbody(d):
    return len(typed("IPartDoc", d).GetBodies2(0, True) or [])


def _poly3d_safe(d, pts_mm, thick_mm, label="3D板", tries=6, holes_mm=None):
    """_poly3d 的稳健版：以实体数是否增加判定成败；失败清选区、重建、复位草图设置后重试（最多 tries 次）。"""
    last = ""
    for att in range(tries):
        n0 = _nbody(d)
        try:
            th = _poly3d(d, pts_mm, thick_mm, label, holes_mm)
            if _nbody(d) > n0:
                if att:
                    b._log("  重试成功 %s（第 %d 次）" % (label, att + 1))
                return th
            last = "加厚返回但实体数未增加"
        except Exception as e:
            last = str(e)
            if _nbody(d) > n0:
                return None
        d.ClearSelection2(True)
        try:
            d.EditRebuild3()
            sm = b._sm(d)
            for attr, val in (("AddToDB", True), ("DisplayWhenAdded", False), ("InferenceMode", False)):
                try:
                    setattr(sm, attr, val)
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("3D 加厚重试 %d 次仍失败：%s（%s）" % (tries, label, last))


def _hex_safe(d, center, normal, hh, label, tries=6):
    """六角件专用稳健版：正常路径直接建（不加额外实体枚举）；仅失败时查实体数/扰动六角姿态重试。"""
    last = ""
    for att in range(tries):
        rot = HEX_ROT if att < 2 else HEX_ROT + float(att)
        pts = _hex3d_pts(center, normal, HEX_R, rot)
        try:
            th = _poly3d(d, pts, hh, label)
            if th is not None:
                if att:
                    b._log("  六角重试成功 %s（第 %d 次，rot=%.0f°）" % (label, att + 1, rot))
                return
            last = "FeatureBossThicken 返回 None"
        except Exception as e:
            last = str(e)
        n0 = _nbody(d)
        d.ClearSelection2(True)
        try:
            d.EditRebuild3()
            sm = b._sm(d)
            for attr, val in (("AddToDB", True), ("DisplayWhenAdded", False), ("InferenceMode", False)):
                try:
                    setattr(sm, attr, val)
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(0.4)
        n1 = _nbody(d)
        if n1 > n0:
            b._log("  六角 %s 第 %d 次虽报错但实体数 %d→%d，按成功计（%s）" % (label, att + 1, n0, n1, last))
            return
        b._log("  六角重试 %s 第 %d 次失败（实体数 %d 未增）：%s" % (label, att + 1, n0, last))
    raise RuntimeError("六角件重试 %d 次仍失败：%s（%s）" % (tries, label, last))


def _hex3d_pts(center, normal, r_mm=HEX_R, rot=HEX_ROT):
    """以 center 为心、法向 normal 的平面内正六边形 6 顶点（世界 mm）。"""
    nx, ny, nz = normal
    L = math.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / L, ny / L, nz / L
    if abs(nz) < 0.9:
        rx, ry, rz = 0.0, 0.0, 1.0
    else:
        rx, ry, rz = 1.0, 0.0, 0.0
    e1 = (ny * rz - nz * ry, nz * rx - nx * rz, nx * ry - ny * rx)
    L1 = math.sqrt(sum(v * v for v in e1))
    e1 = tuple(v / L1 for v in e1)
    e2 = (ny * e1[2] - nz * e1[1], nz * e1[0] - nx * e1[2], nx * e1[1] - ny * e1[0])
    out = []
    for i in range(6):
        a = math.radians(rot + 60 * i)
        out.append(tuple(center[k] + r_mm * (math.cos(a) * e1[k] + math.sin(a) * e2[k]) for k in range(3)))
    return out


# ---------------- 构件 ----------------
def _legs_and_plates(d, c):
    # 1) 方管支腿：径向旋转放置的空心方管
    polys = []
    cx, cy = c["leg_circle_r"], 0.0
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        polys.append(gs.rotated_poly(px, py, c["leg_tube"] / 2.0, c["leg_tube"] / 2.0, th))
        wi = c["leg_tube"] / 2.0 - c["leg_wall"]
        polys.append(gs.rotated_poly(px, py, wi, wi, th))
    _polys_holes_z(d, polys, [], c["leg_z0"], c["leg_len"])
    b._log("1 方管支腿 OK：%d 根 □%.0f×%.0f×%.0f 径向放置，z%.0f..%.0f" % (
        c["n_legs"], c["leg_tube"], c["leg_tube"], c["leg_wall"], c["leg_z0"], c["leg_z1"]))

    # 2) 底脚板（旋转 220×220×12 + 4×φ18 孔 ±92）
    bp = c["base_plate"] / 2.0
    bi = c["base_bolt_inset"]
    hr = c["base_bolt_hole_d"] / 2.0
    polys, holes, anchors = [], [], []
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        polys.append(gs.rotated_poly(px, py, bp, bp, th))
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = gs.rotated_point(px, py, sx * bi, sy * bi, th)
                holes.append((hx, hy, hr)); anchors.append((hx, hy))
    _polys_holes_z(d, polys, holes, 0.0, c["base_plate_t"])
    b._log("2 底脚板 OK：%d 块 / %d 孔 ±%.0f" % (c["n_legs"], len(holes), bi))

    # 13) 支腿顶连接板（旋转 220×220×10 + 4×φ18 孔 ±90）
    tp = c["leg_top_plate"] / 2.0
    ti = c["leg_top_bolt_inset"]
    polys, holes, tops = [], [], []
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        polys.append(gs.rotated_poly(px, py, tp, tp, th))
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = gs.rotated_point(px, py, sx * ti, sy * ti, th)
                holes.append((hx, hy, hr)); tops.append((hx, hy))
    _polys_holes_z(d, polys, holes, c["z_plate0"], c["leg_top_t"])
    b._log("13 支腿顶连接板 OK：%d 块 / %d 孔 ±%.0f" % (c["n_legs"], len(holes), ti))
    return anchors, tops


def _ring_beam(d, c, tops):
    # 3) 环梁下翼缘（r 2260..2500 t14，32 孔按顶板螺栓位）
    polar = [(math.hypot(x, y), math.atan2(y, x)) for x, y in tops]
    _annulus_holes_z(d, c["z_ring0"], c["z_rbf1"], c["ring_bot_in_r"], c["ring_out_r"], polar)
    # 4) 腹板环（薄壁圆环拉伸）
    b._thin_ring_extrude(d, c["z_rbf1"], c["z_rtf0"], c["ring_web_r"], c["ring_web_t"])
    # 5) 上翼缘（r 2040..2500 t14，48 孔 @r2090 承接锥斗上口法兰）
    _annulus_holes_z(d, c["z_rtf0"], c["z_ring1"], c["ring_top_in_r"], c["ring_out_r"], c["htf_bolts_polar"])
    b._log("3/4/5 空心环梁 OK：下翼缘 φ%.0f/φ%.0f + 腹板 t%.0f + 上翼缘 φ%.0f/φ%.0f，z%.0f..%.0f" % (
        2 * c["ring_out_r"], 2 * c["ring_bot_in_r"], c["ring_web_t"], 2 * c["ring_out_r"], 2 * c["ring_top_in_r"],
        c["z_ring0"], c["z_ring1"]))


def _shell_and_revolves(d, c):
    # 6) 环箍 ×6（内缘贴波峰）
    for z in c["hoop_zs"]:
        b._thin_ring_extrude(d, z - c["hoop_h"] / 2.0, z + c["hoop_h"] / 2.0, c["r_hoop_in"], c["hoop_t"])
    b._log("6 环箍 OK：%d 道 −%.0f×%.0f 内缘 r%.0f 贴波峰" % (len(c["hoop_zs"]), c["hoop_h"], c["hoop_t"], c["r_hoop_in"]))
    # 7) 出料短管
    b._thin_ring_extrude(d, c["z_out0"], c["z_out1"], c["hopper_outlet_r"] - c["hopper_t"], c["hopper_t"])
    b._log("7 出料短管 OK：z%.0f..%.0f" % (c["z_out0"], c["z_out1"]))
    # 8) 下锥斗回转
    hop = gs.cone_shell_profile(c["z_hop0"], c["hopper_outlet_r"], c["z_hop1"], c["hopper_top_r"], c["hopper_t"])
    b._revolve_z(d, [hop])
    # 9) 伞形仓顶 + 顶帽回转
    roof = gs.roof_shell_profile(c)
    b._revolve_z(d, [roof])
    b._log("8/9 锥斗 + 伞顶回转 OK：锥角 %.1f°，伞顶 z%.0f→%.0f" % (c["hop_angle_deg"], c["z_roof0"], c["z_cap1"]))


def _flanges(d, c):
    # 檐口上下两片对夹法兰
    for k, (z0, z1) in enumerate(((c["z_eave0"], c["z_eave1"]), (c["z_eave1"], c["z_eave2"]))):
        _annulus_holes_z(d, z0, z1, c["eave_flange_in_r"], c["eave_flange_out_r"], c["eave_bolts_polar"])
    b._log("檐口法兰 OK：上下两片 φ%.0f/φ%.0f t%.0f，48 孔 @φ%.0f" % (
        2 * c["eave_flange_out_r"], 2 * c["eave_flange_in_r"], c["eave_flange_t"], 2 * c["eave_bolt_circle_r"]))
    # 锥斗上口法兰（t14，内径 = 锥斗上口外径 1950）
    _annulus_holes_z(d, c["z_htf0"], c["z_htf1"], c["hopper_top_r"], c["hop_top_flange_out_r"], c["htf_bolts_polar"])
    # 出料口三片法兰（下口 / 短管上口 / 短管下口）
    for z0, z1 in ((c["z_obf0"], c["z_obf1"]), (c["z_pf0"], c["z_pf1"]), (c["z_hbf0"], c["z_hbf1"])):
        _annulus_holes_z(d, z0, z1, c["out_flange_in_r"], c["out_flange_out_r"], c["out_bolts_polar"])
    b._log("锥斗上口法兰 + 出料口三片法兰 OK：48 孔 / 各 8 孔")


def _ladder(d, c):
    lx, hw, rail, wall = c["ladder_x"], c["ladder_half_w"], c["ladder_rail"], c["ladder_rail_wall"]
    # 1) 竖杆 □40×40×3 空心
    polys = []
    for s in (-1, 1):
        yc = s * hw
        polys.append([(lx - rail / 2, yc - rail / 2), (lx + rail / 2, yc - rail / 2),
                      (lx + rail / 2, yc + rail / 2), (lx - rail / 2, yc + rail / 2)])
        polys.append([(lx - rail / 2 + wall, yc - rail / 2 + wall), (lx + rail / 2 - wall, yc - rail / 2 + wall),
                      (lx + rail / 2 - wall, yc + rail / 2 - wall), (lx - rail / 2 + wall, yc + rail / 2 - wall)])
    _polys_holes_z(d, polys, [], c["ladder_z0"], c["ladder_len"])
    # 2) 踏棍 □20×20（两端顶到竖杆内壁）
    rh, ht = c["rung_half"], c["rung_t"] / 2.0
    polys = [_rect_zy(z - ht, -rh, z + ht, rh) for z in c["rung_zs"]]
    _polys_holes_right_x(d, polys, [], lx - c["rung_depth"] / 2.0, c["rung_depth"])
    # 3) 支架：与 6 道环箍同高，焊于环箍外缘与竖杆内侧
    nbr = 0
    for z in c["ladder_bracket_zs"]:
        polys = []
        for s in (-1, 1):
            yc = s * hw
            polys.append([(2492.0, yc - 20), (lx - rail / 2 + wall, yc - 20),
                          (lx - rail / 2 + wall, yc + 20), (2492.0, yc + 20)])
        _polys_holes_z(d, polys, [], z - 5.0, 10.0)
        nbr += 2
    b._log("外爬梯 OK：竖杆 2 根 □%.0f×%.0f×%.0f 长%.0f + 踏棍 %d 根 + 支架 %d 块" % (
        rail, rail, wall, c["ladder_len"], len(c["rung_zs"]), nbr))


def _door(d, c):
    R = c["R"]
    z0, z1, hwd, frw, frt = c["door_z0"], c["door_z1"], c["door_half_w"], c["door_frame_w"], c["door_frame_t"]
    # 门框：外矩形 760×? 带 640×950 矩形洞口，贴波峰 x=-R..-R+t
    outer = _rect_zy(z0 - frw, -(hwd + frw), z1 + frw, hwd + frw)
    inner = _rect_zy(z0, -hwd, z1, hwd)
    _polys_holes_right_x(d, [outer, inner], [], -R, frt)
    # 门板：外挂于门框外表面
    panel = _rect_zy(z0 - 10, -(hwd + 15), z1 + 10, hwd + 15)
    _polys_holes_right_x(d, [panel], [], -R - c["door_t"], c["door_t"])
    # 2 组铰链：门侧页板 + 框侧页板 + 竖向销轴（圆柱）
    hw, hh = c["hinge_w"], c["hinge_h"]
    door_leaves, frame_leaves = [], []
    for zc in (z0 + 110.0, z1 - 110.0):
        door_leaves.append(_rect_zy(zc - hh / 2, hwd - 35, zc + hh / 2, hwd + 20))
        frame_leaves.append(_rect_zy(zc - hh / 2, hwd + 15, zc + hh / 2, hwd + 60))
        # 销轴：Front 圆 r11 @ (x=-R-19, y=hwd+22)，沿 Z 高 2*hh
        _polys_holes_z(d, [], [(-R - 19.0, hwd + 22.0, 11.0)], zc - hh / 2, hh)
    _polys_holes_right_x(d, door_leaves, [], -R - c["door_t"] - 8.0, 8.0)
    _polys_holes_right_x(d, frame_leaves, [], -R - 8.0, 8.0)
    # 门锁：门外侧面锁盒
    lw, lh = c["lock_w"], c["lock_h"]
    zm = (z0 + z1) / 2.0
    lock = _rect_zy(zm - lh / 2, -hwd - 50, zm + lh / 2, -hwd + 30)
    _polys_holes_right_x(d, [lock], [], -R - c["door_t"] - c["lock_t"], c["lock_t"])
    b._log("检修门 OK：−X 侧洞口 %.0f×%.0f z%.0f..%.0f，门框/门板/2 铰链/门锁" % (2 * hwd, z1 - z0, z0, z1))


def _guardrail(d, c):
    r_in = c["guard_ring_r"] - c["guard_bar_thick"] / 2.0
    r_out = c["guard_ring_r"] + c["guard_bar_thick"] / 2.0
    g = c["gate_rad"]
    for zc in (c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"]):
        _arc_ring_z(d, zc - c["guard_bar_h"] / 2.0, zc + c["guard_bar_h"] / 2.0, r_in, r_out, g, 2 * math.pi - g, n=96)
    # 立柱：□40×40×3 空心，径向放置，站于屋面
    sec, wall, gr = c["guard_section"], c["guard_wall"], c["guard_r"]
    polys = []
    for th in c["guard_post_angles"]:
        px, py = gr * math.cos(th), gr * math.sin(th)
        polys.append(gs.rotated_poly(px, py, sec / 2.0, sec / 2.0, th))
        wi = sec / 2.0 - wall
        polys.append(gs.rotated_poly(px, py, wi, wi, th))
    top_z = c["guard_top_z"] + c["guard_bar_h"] / 2.0
    _polys_holes_z(d, polys, [], c["guard_post_z0"], top_z - c["guard_post_z0"])
    b._log("顶部护栏 OK：3 道弧形 −%.0f×%.0f 环杆 r%.0f（门洞 ±%.1f°）+ %d 根立柱 □%.0f×%.0f×%.0f" % (
        c["guard_bar_h"], c["guard_bar_thick"], c["guard_ring_r"], c["guard_gate_half_deg"],
        len(c["guard_post_angles"]), sec, sec, wall))


def _roof_ladder(d, c):
    r0, r1 = c["roof_ladder_r_start"], c["roof_ladder_r_end"]
    z0, z1 = c["roof_ladder_z_start"], c["roof_ladder_z_end"]
    hw = c["roof_ladder_half_w"]
    slope = c["roof_slope"]
    # 斜梁 40×12 扁钢平贴坡面：中心线沿坡面法向抬高 6mm（= t/2），z 向抬高 6/cos(坡角)
    lift_rail = (c["roof_ladder_t"] / 2.0) / math.cos(math.atan(slope))
    for s in (-1, 1):
        b._strut_3d(d, (r0, s * hw, z0 + lift_rail), (r1, s * hw, z1 + lift_rail), c["roof_ladder_w"], c["roof_ladder_t"])
    L = c["roof_rung_len"] / 2.0
    sq = c["roof_rung_section"]
    # 踏棍逐根按各自 z 拉伸（高度不同）
    for r in c["roof_rung_rs"]:
        zs = c["z_roof0"] + (c["r_crest"] - r) * slope + lift_rail * 2.0 + sq / 2.0
        b._plane(d, "front")
        sm = b._sm(d)
        sm.InsertSketch(True)
        b._rect(sm, (r - sq / 2) / 1000.0, -L / 1000.0, (r + sq / 2) / 1000.0, L / 1000.0)
        sm.InsertSketch(True)
        b._extrude_z(d, sq, zs - sq / 2.0)
    b._log("顶盖爬梯 OK：斜梁 2 根 r%.0f→r%.0f + 踏棍 %d 根（穿护栏门洞）" % (r0, r1, len(c["roof_rung_rs"])))


def _shell(d, c):
    R0, t = c["r_base"], c["sheet_t"]
    # 下段（筒身底 → 门洞下沿）
    pts = gs.corrugated_ring_points(c, n_seg_per_wave=2)
    _polys_holes_z(d, [pts], [], c["z_cyl0"], c["door_z0"] - c["z_cyl0"])
    # 中段：−X 侧切 4 波门洞（192 点网格 k=96 为 180°，洞 k 92..100 去掉）
    g = int(c["door_gap_waves"]) * 2   # 每波 2 点
    total = c["corr_waves"] * 2
    k_mid = total // 2
    k0 = k_mid + g
    k1 = k_mid - g + total
    pts = gs.corrugated_arc_points(c, k0, k1, n_seg_per_wave=2)
    _polys_holes_z(d, [pts], [], c["door_z0"], c["door_z1"] - c["door_z0"])
    # 上段
    pts = gs.corrugated_ring_points(c, n_seg_per_wave=2)
    _polys_holes_z(d, [pts], [], c["door_z1"], c["z_cyl1"] - c["door_z1"])
    b._log("波纹筒身 OK：96 波，z%.0f..%.0f（中段 z%.0f..%.0f 开门洞 −X 4 波）" % (
        c["z_cyl0"], c["z_cyl1"], c["door_z0"], c["door_z1"]))


def _hoop_splices(d, c):
    R = c["R"]
    hp_t, hw2, hh, hp = c["hoop_splice_t"], c["hoop_splice_w"] / 2.0, c["hoop_splice_h"] / 2.0, c["hoop_splice_pitch"] / 2.0
    rects, holes, bolts = [], [], []
    for z in c["hoop_zs"]:
        rects.append(_rect_zy(z - hh, -hw2, z + hh, hw2))
        holes.append((z - hp, 0.0, 9.0)); holes.append((z + hp, 0.0, 9.0))
        bolts.append(z - hp); bolts.append(z + hp)
    _polys_holes_right_x(d, rects, holes, R, hp_t)             # +X 侧贴环箍外圆
    _polys_holes_right_x(d, rects, holes, -(R + hp_t), hp_t)   # −X 侧
    _hexes_x(d, [(z, 0.0) for z in bolts], R + hp_t, 14.0)     # 头外露
    _hexes_x(d, [(z, 0.0) for z in bolts], -(R + hp_t + 14.0), 14.0)
    b._log("环箍搭接板 OK：%d 道×2 侧，M16 头外露 %d 套" % (len(c["hoop_zs"]), len(bolts) * 2))


def _braces(d, c, layout):
    """V2.9 柱间支撑（全螺栓）：节点板 32 块（竖板、跨竖向平面）+ 横撑 16 根 + 斜撑 8 根（□80×80×4 四壁板）
    + 每杆端 2×M16 穿螺栓（六角头/螺母 192 个）。"""
    gt = c["brace_gusset_t"]
    n_plain = n_diag = n_holes = 0
    t_g0 = time.time()
    for g in layout["gussets"]:
        Q, us, zN = g["Q"], g["us"], g["z"]
        pts3 = [(Q[0] + us[0] * s, Q[1] + us[1] * s, zN + y) for (s, y) in g["poly"]]
        holes3 = []
        for (s0, y0) in g["holes"]:
            loop2 = gs.hole_loop(s0, y0, c)
            holes3.append([(Q[0] + us[0] * hs, Q[1] + us[1] * hs, zN + hy) for (hs, hy) in loop2])
            n_holes += 1
        _poly3d(d, pts3, gt, "节点板 b%d s%d %s" % (g["bay"], g["side"], g["level"]), holes_mm=holes3)
        if g["diag"]:
            n_diag += 1
        else:
            n_plain += 1
        if (n_plain + n_diag) % 8 == 0:
            b._log("  节点板进度 %d/32（%.0fs）" % (n_plain + n_diag, time.time() - t_g0))
    d.EditRebuild3()
    b._log("支撑节点板 OK：%d 块 t=%.0f（纯横撑矩形 160×160：%d；横撑+斜撑共用五边形：%d；带真实 φ%.0f 通孔 %d 个，%d 边形近似，%.0fs）" % (
        len(layout["gussets"]), gt, n_plain, n_diag, c["brace_bolt_d"], n_holes, int(c["brace_hole_sides"]), time.time() - t_g0))
    C = c["brace_tube"] / 2.0
    W = c["brace_wall"]
    nt = nd = 0
    for m in layout["members"]:
        A, B = m["A"], m["B"]
        for sg in (-1, 1):
            _strut_rib(d, A, B, W, c["brace_tube"], 0.0, sg * (C - W / 2.0))
            _strut_rib(d, A, B, c["brace_tube"] - 2 * W, W, sg * (C - W / 2.0), 0.0)
        if m["kind"] == "tie":
            nt += 1
        else:
            nd += 1
    d.EditRebuild3()
    b._log("横撑/斜撑 OK：横撑 %d 根（z%.0f / z%.0f 两道）+ 斜撑 %d 根（z%.0f→%.0f，坡度 %.2f°，长 %.0f）□%.0f×%.0f×%.0f 平切端面" % (
        nt, c["brace_z_lo"], c["brace_z_hi"], nd, c["brace_z_lo"] + c["brace_diag_off"],
        c["brace_z_hi"] - c["brace_diag_off"], c["brace_diag_deg"], c["brace_diag_len"],
        c["brace_tube"], c["brace_tube"], W))
    hh = c["brace_hex_h"]
    off = C + hh / 2.0
    nhex = 0
    t_h0 = time.time()
    for bl in layout["bolts"]:
        pt, nn = bl["pt"], bl["n"]
        ch = (pt[0] + nn[0] * off, pt[1] + nn[1] * off, pt[2])
        cn = (pt[0] - nn[0] * off, pt[1] - nn[1] * off, pt[2])
        _hex_safe(d, ch, (nn[0], nn[1], 0.0), hh, "螺栓头 b%d" % bl["bay"])
        _hex_safe(d, cn, (nn[0], nn[1], 0.0), hh, "螺母 b%d" % bl["bay"])
        nhex += 2
        if nhex % 24 == 0:
            b._log("  支撑六角件进度 %d/192（%.0fs）" % (nhex, time.time() - t_h0))
    d.EditRebuild3()
    b._log("支撑螺栓 OK：%d 套 M16×110（每端 2 颗沿杆轴 %.0f/%.0f，穿节点板+方管两侧壁），六角头+螺母实体 %d 个" % (
        len(layout["bolts"]), c["brace_bolt_d1"], c["brace_bolt_d2"], nhex))


def build(sw, params=None):
    c = gs.derive(params)
    for x in (sw.GetDocuments() or []):
        sw.CloseDoc(x.GetTitle)
    d = typed("IModelDoc2", sw.NewDocument(b.TPL, 0, 0, 0))
    if d is None:
        raise RuntimeError("新建零件失败")
    time.sleep(0.3)
    sm = b._sm(d)
    for attr, val in (("AddToDB", True), ("DisplayWhenAdded", False), ("InferenceMode", False)):
        try:
            setattr(sm, attr, val)
        except Exception as e:
            b._log("草图设置 %s 失败（继续）：%s" % (attr, e))
    pd = typed("IPartDoc", d)

    anchors, tops = _legs_and_plates(d, c)
    _ring_beam(d, c, tops)
    _shell_and_revolves(d, c)
    _flanges(d, c)
    _ladder(d, c)
    _door(d, c)
    _guardrail(d, c)
    _roof_ladder(d, c)
    _shell(d, c)
    _hoop_splices(d, c)
    layout = gs.brace_layout(c)
    _braces(d, c, layout)

    # ===== 螺栓六角头/螺母 =====
    hh = c["flange_bolt_head_h"]
    hr = c["base_bolt_hole_d"] / 2.0
    # 地脚锚栓：底脚板上 1 个六角螺母（杆埋入基础）
    _hexes_z(d, anchors, c["base_plate_t"], hh)
    # 支腿顶板螺栓：头在板下，螺母在环梁下翼缘顶（空腔内）
    _hexes_z(d, tops, c["z_plate0"] - hh, hh)
    _hexes_z(d, tops, c["z_rbf1"], hh)
    # 檐口法兰：头在上片法兰顶（伞顶下空腔），螺母在下片法兰底
    ex = [_pole(*p) for p in c["eave_bolts_polar"]]
    _hexes_z(d, ex, c["z_eave2"], hh)
    _hexes_z(d, ex, c["z_eave0"] - hh, hh)
    # 锥斗上口法兰：头在法兰下，螺母在环梁上翼缘顶面
    hx = [_pole(*p) for p in c["htf_bolts_polar"]]
    _hexes_z(d, hx, c["z_htf0"] - hh, hh)
    _hexes_z(d, hx, c["z_ring1"], hh)
    # 出料口系
    ox = [_pole(*p) for p in c["out_bolts_polar"]]
    _hexes_z(d, ox, c["z_obf0"] - hh, hh)     # 短管下口法兰：头在下
    _hexes_z(d, ox, c["z_obf1"], hh)          # 螺母在上（Φ680 环顶、管外）
    _hexes_z(d, ox, c["z_pf0"] - hh, hh)      # 短管上口法兰：头在下
    _hexes_z(d, ox, c["z_hbf1"], hh)          # 螺母在锥斗下口法兰顶
    b._log("螺栓 OK：地脚 32 + 顶板 32套 + 柱间支撑 96套(头+螺母 192) + 檐口 48套 + 锥斗上口 48套 + 出料 16套 + 环箍搭接 24")

    d.EditRebuild3()
    bodies = pd.GetBodies2(0, True) or []
    box = [round(float(x) * 1000.0, 3) for x in pd.GetPartBox(True)]
    mp = typed("IMassProperty", b._ext(d).CreateMassProperty2())
    res = {
        "body_count": len(bodies),
        "box_mm": box,
        "size_mm": [round(box[3] - box[0], 2), round(box[4] - box[1], 2), round(box[5] - box[2], 2)],
        "volume_mm3": round(float(mp.Volume) * 1e9, 1),
        "params": {k: v for k, v in c.items() if not isinstance(v, list)},
    }
    r = materials_mod.resolve("Q235B")
    if r:
        pd.SetMaterialPropertyName2("", r["library"], r["material"])
        mp2 = typed("IMassProperty", b._ext(d).CreateMassProperty2())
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
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    params = {"diameter": args.diameter, "height": args.height, "leg_height": args.leg_height,
              "n_legs": args.n_legs, "leg_tube": args.leg_tube, "leg_wall": args.leg_wall}
    sw = sw_conn.connect()
    b._log("SW %s" % sw.RevisionNumber())
    try:
        d, res = build(sw, params)
        b._log("回读：%s" % res)
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        if not d.SaveAs(os.path.abspath(args.out)) or not os.path.isfile(os.path.abspath(args.out)):
            raise RuntimeError("保存失败")
        b._log("已保存：%s (%d B)" % (args.out, os.path.getsize(args.out)))
        sw.CloseDoc(d.GetTitle)
    except Exception as e:
        b._log("BUILD FAIL: %s" % e)
        raise


if __name__ == "__main__":
    main()
