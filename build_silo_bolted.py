# -*- coding: utf-8 -*-
"""V2.6 螺栓装配可拆装版粮仓建模（SolidWorks COM，多实体单零件）。

在 V2.5 几何基础上增加：
- 顶盖爬梯（沿伞顶坡面 2 根斜梁 + 7 根踏棍，接外爬梯上口）
- 顶盖整圈护栏（上/中/踢脚 3 道环 + 16 根立柱）
- X 斜撑改 80×80×4 空心方管（4 片 3D 加厚板拼成方管截面），两端水平连接板 + 2×M16
- 底脚板 4×M16 地脚螺栓孔 + 螺栓；支腿顶连接板 4×M16 与环梁连接
- 檐口法兰环 48×M16；环箍 ±X 搭接板 2×M16（6 道）
- V2.7：锥斗上口法兰环（φ4480，48×M16 接环梁底）；锥斗下口法兰 + 出料短管上口法兰对夹（φ680，8×M16 贯穿）；
  短管下口法兰（φ680，8×M16）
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

HEX_R = 14.0        # M16 六角头外接圆半径 mm（对边约 24.2）
HEX_ROT = 30.0


def _hex(sm, cx_mm, cy_mm, r_mm, rot=HEX_ROT):
    cx, cy, r = cx_mm / 1000.0, cy_mm / 1000.0, r_mm / 1000.0
    pts = [(cx + r * math.cos(math.radians(rot + 60 * i)),
            cy + r * math.sin(math.radians(rot + 60 * i))) for i in range(6)]
    for i in range(6):
        a, c = pts[i], pts[(i + 1) % 6]
        sm.CreateLine(a[0], a[1], 0, c[0], c[1], 0)


def _plate_with_holes_z(d, rects_mm, holes_mm, z0_mm, depth_mm):
    """Front 平面：多块带孔矩形板（rects: (x0,y0,x1,y1) mm；holes: (cx,cy,r) mm）一次拉伸。"""
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (x0, y0, x1, y1) in rects_mm:
        b._rect(sm, x0 / 1000.0, y0 / 1000.0, x1 / 1000.0, y1 / 1000.0)
    for (cx, cy, r) in holes_mm:
        sm.CreateCircleByRadius(cx / 1000.0, cy / 1000.0, 0.0, r / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_z(d, depth_mm, z0_mm)


def _hexes_z(d, centers_mm, z0_mm, depth_mm, r_mm=HEX_R):
    """Front 平面：一组六角螺栓头/螺母，沿 Z 拉伸。centers: (x,y) mm。"""
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (x, y) in centers_mm:
        _hex(sm, x, y, r_mm)
    sm.InsertSketch(True)
    return b._extrude_z(d, depth_mm, z0_mm)


def _hexes_x(d, yz_centers_mm, x0_mm, depth_mm, r_mm=HEX_R):
    """Right 平面：六角螺栓头沿 X 拉伸。yz_centers: (z_world, y) mm。"""
    b._plane(d, "right")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (z, y) in yz_centers_mm:
        _hex(sm, -z, y, r_mm)
    sm.InsertSketch(True)
    return b._extrude_x(d, depth_mm, x0_mm)


def _plate_holes_right(d, rects_zy_mm, holes_zy_mm, x0_mm, depth_mm):
    """Right 平面：矩形板（u=-z, v=y）带圆孔，沿 X 拉伸。rects: (z0,y0,z1,y1) mm。"""
    b._plane(d, "right")
    sm = b._sm(d)
    sm.InsertSketch(True)
    for (z0, y0, z1, y1) in rects_zy_mm:
        b._rect(sm, -z1 / 1000.0, y0 / 1000.0, -z0 / 1000.0, y1 / 1000.0)
    for (z, y, r) in holes_zy_mm:
        sm.CreateCircleByRadius(-z / 1000.0, y / 1000.0, 0.0, r / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_x(d, depth_mm, x0_mm)


def _annulus_holes_z(d, z0_mm, z1_mm, r_in_mm, r_out_mm, holes_polar):
    """Front 平面：带一圈螺栓孔的圆环法兰板，沿 Z 拉伸。holes_polar: [(r, angle_rad)]。"""
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_out_mm / 1000.0)
    sm.CreateCircleByRadius(0.0, 0.0, 0.0, r_in_mm / 1000.0)
    for (r, th) in holes_polar:
        sm.CreateCircleByRadius(r / 1000.0 * math.cos(th), r / 1000.0 * math.sin(th), 0.0, 9.0 / 1000.0)
    sm.InsertSketch(True)
    return b._extrude_z(d, z1_mm - z0_mm, z0_mm)


def _roof_ladder(d, c):
    """顶盖爬梯：两根沿伞顶坡面的斜梁（3D 加厚）＋若干水平踏棍（Front 拉伸）。"""
    hw, w, t = c["roof_ladder_half_w"], c["roof_ladder_w"], c["roof_ladder_t"]
    r0, r1 = c["roof_ladder_r_start"], c["roof_ladder_r_end"]
    z0, z1 = c["roof_ladder_z_start"], c["roof_ladder_z_end"]
    for s in (-1, 1):
        b._strut_3d(d, (r0, s * hw, z0 + 16.0), (r1, s * hw, z1 + 16.0), w, t)
    # 踏棍：在坡面位置按半径 r 取 x=r, z=surface_z（略抬 16），矩形沿 Y 长 roof_rung_len
    L = c["roof_rung_len"] / 2.0
    sq = c["roof_rung_section"]
    slope = c["roof_height"] / (c["r_crest"] - c["cap_radius"])
    for r in c["roof_rung_rs"]:
        z = c["z_roof0"] + (c["r_crest"] - r) * slope + 16.0 + 10.0
        b._plane(d, "front")
        sm = b._sm(d)
        sm.InsertSketch(True)
        b._rect(sm, (r - sq / 2.0) / 1000.0, -L / 1000.0, (r + sq / 2.0) / 1000.0, L / 1000.0)
        sm.InsertSketch(True)
        b._extrude_z(d, sq, z - sq / 2.0)


def _guardrail(d, c):
    """顶盖整圈护栏：上/中/踢脚三道圆环 + 16 根 40×40 立柱。"""
    gr, sec = c["guard_r"], c["guard_post_section"]
    r_in, r_out = gr - sec / 2.0, gr + sec / 2.0
    for zc in (c["guard_top_z"], c["guard_mid_z"], c["guard_toe_z"]):
        b._annulus_extrude(d, zc - sec / 2.0, zc + sec / 2.0, r_in, r_out)
    # 立柱：Front 草图 16 个 40×40 方块，从 z_roof0+10 到上横杆顶
    b._plane(d, "front")
    sm = b._sm(d)
    sm.InsertSketch(True)
    hs = sec / 2000.0
    for th in c["guard_post_angles"]:
        cx, cy = gr / 1000.0 * math.cos(th), gr / 1000.0 * math.sin(th)
        b._rect(sm, cx - hs, cy - hs, cx + hs, cy + hs)
    sm.InsertSketch(True)
    z0 = c["z_roof0"] + 15.0
    b._extrude_z(d, c["guard_top_z"] + sec / 2.0 - z0, z0)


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
    R = c["R"]

    # 1) 方管支腿
    b._plane(d, "front"); sm.InsertSketch(True)
    a = c["leg_tube"] / 1000.0; t = c["leg_wall"] / 1000.0
    for th in c["leg_angles"]:
        cx = c["leg_circle_r"] / 1000.0 * math.cos(th); cy = c["leg_circle_r"] / 1000.0 * math.sin(th)
        b._rect(sm, cx - a / 2, cy - a / 2, cx + a / 2, cy + a / 2)
        b._rect(sm, cx - a / 2 + t, cy - a / 2 + t, cx + a / 2 - t, cy + a / 2 - t)
    leg_z0 = c["base_plate_t"] + c["gap"]
    b._extrude_z(d, c["leg_height"] - leg_z0, leg_z0)
    b._log("1 方管支腿 OK")

    # 2) 底脚板（带 4×φ18 地脚螺栓孔）
    bp = c["base_plate"] / 2.0; bi = c["base_bolt_inset"]; hr = c["base_bolt_hole_d"] / 2.0
    rects, holes, hole_xy = [], [], []
    for th in c["leg_angles"]:
        cx, cy = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        rects.append((cx - bp, cy - bp, cx + bp, cy + bp))
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = cx + sx * bi, cy + sy * bi
                holes.append((hx, hy, hr)); hole_xy.append((hx, hy))
    _plate_with_holes_z(d, rects, holes, 0.0, c["base_plate_t"])
    b._log("2 底脚板带孔 OK：%d 块 / %d 孔" % (c["n_legs"], len(holes)))

    # 3) 支腿顶环梁
    b._annulus_extrude(d, c["z_ring0"], c["z_ring1"], c["r_ring_in"], c["r_ring_out"])
    b._log("3 环梁 OK")

    # 4) 环箍
    for z in c["hoop_zs"]:
        b._thin_ring_extrude(d, z - c["hoop_h"] / 2.0, z + c["hoop_h"] / 2.0, c["r_hoop_in"], c["hoop_t"])
    b._log("4 环箍 OK")

    # 5) 出料口
    b._thin_ring_extrude(d, c["z_out0"], c["z_out1"], c["hopper_outlet_r"] - c["hopper_t"], c["hopper_t"])
    b._log("5 出料口 OK")

    # 7) 下锥斗 / 8) 伞顶+顶帽 回转（必须最先两个回转）
    hop = gs.cone_shell_profile(c["z_hop0"], c["hopper_outlet_r"], c["z_hop1"], c["hopper_top_r"], c["hopper_t"])
    b._revolve_z(d, [hop])
    roof = gs.roof_shell_profile(c)
    b._revolve_z(d, [roof])
    b._log("7/8 锥斗 + 伞顶 OK")

    # 9) 外爬梯竖杆 / 10) 踏棍 / 11) 检修门
    ladder_x, half_w, rail = c["ladder_x"], c["ladder_half_w"], c["ladder_rail"]
    b._plane(d, "front"); sm.InsertSketch(True)
    for s in (-1, 1):
        yc = s * half_w / 1000.0
        b._rect(sm, ladder_x / 1000.0 - rail / 2000.0, yc - rail / 2000.0,
                ladder_x / 1000.0 + rail / 2000.0, yc + rail / 2000.0)
    sm.InsertSketch(True)
    b._extrude_z(d, c["ladder_len"], c["ladder_z0"])
    b._plane(d, "right"); sm.InsertSketch(True)
    rung_half = c["rung_half"]; ht = c["rung_t"] / 2.0
    for z in c["rung_zs"]:
        b._rect(sm, -(z + ht) / 1000.0, -rung_half / 1000.0, -(z - ht) / 1000.0, rung_half / 1000.0)
    sm.InsertSketch(True)
    b._extrude_x(d, c["rung_depth"], ladder_x - c["rung_depth"] / 2.0)
    b._plane(d, "right"); sm.InsertSketch(True)
    b._rect(sm, -c["door_z1"] / 1000.0, -c["door_half_w"] / 1000.0, -c["door_z0"] / 1000.0, c["door_half_w"] / 1000.0)
    sm.InsertSketch(True)
    b._extrude_x(d, c["door_t"], c["r_crest"] + c["gap"])
    b._log("9/10/11 外爬梯 + 检修门 OK")

    # 12) 波纹筒身
    b._plane(d, "front"); sm.InsertSketch(True)
    pts = gs.corrugated_ring_points(c, n_seg_per_wave=2)
    b._poly(sm, [(x / 1000.0, y / 1000.0) for x, y in pts], close=True)
    sm.InsertSketch(True)
    b._extrude_z(d, c["cyl_h"], c["z_cyl0"])
    b._log("12 波纹筒身 OK")

    # ===== V2.6 新增 =====
    # 13 支腿顶连接板（8 块带 4 孔，z=z_leg_top_plate0）
    tp = c["leg_top_plate"] / 2.0; ti = c["leg_top_bolt_inset"]
    rects, holes, tops = [], [], []
    for th in c["leg_angles"]:
        cx, cy = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        rects.append((cx - tp, cy - tp, cx + tp, cy + tp))
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = cx + sx * ti, cy + sy * ti
                holes.append((hx, hy, hr)); tops.append((hx, hy))
    _plate_with_holes_z(d, rects, holes, c["z_leg_top_plate0"], c["leg_top_t"])
    b._log("13 支腿顶连接板 OK：8 块 32 孔")

    # 14 底脚板地脚螺栓（六角头在底板上面）+ 螺母（底板下）
    _hexes_z(d, hole_xy, c["base_plate_t"], 16.0)
    _hexes_z(d, hole_xy, -14.0, 14.0)
    # 15 支腿顶板螺栓（头在顶板下 + 螺母在顶板上）
    _hexes_z(d, tops, c["z_leg_top_plate0"] - 14.0, 14.0)
    _hexes_z(d, tops, c["z_leg_top_plate0"] + c["leg_top_t"], 14.0)
    b._log("14/15 地脚 + 支腿顶螺栓 OK")

    # 16 檐口法兰环（带 48 孔）+ 48 套螺栓
    nb = int(c["eave_bolts"])
    polar = [(c["r_eave_bolt"], 2 * math.pi * k / nb) for k in range(nb)]
    _annulus_holes_z(d, c["z_flange0"], c["z_flange1"], c["r_flange_in"], c["r_flange_out"], polar)
    fx = [(r * math.cos(th), r * math.sin(th)) for r, th in polar]
    _hexes_z(d, fx, c["z_flange0"] - 14.0, 14.0)
    _hexes_z(d, fx, c["z_flange1"], 14.0)
    b._log("16 檐口法兰 + %d 螺栓 OK" % nb)

    # 17 顶部护栏（3 环 + 16 立柱）
    _guardrail(d, c)
    b._log("17 顶部护栏 OK")

    # 18 顶盖爬梯
    _roof_ladder(d, c)
    b._log("18 顶盖爬梯 OK：%d 踏棍" % len(c["roof_rung_rs"]))

    # 19 X 斜撑：80×80×4 方管（4 片 3D 板围成）＋两端水平连接板 + 螺栓
    n = c["n_legs"]; rl = c["leg_circle_r"]
    z_lo = c["base_plate_t"] + 200.0
    z_hi = c["leg_height"] - 100.0
    inset = c["leg_tube"] / 2.0 + c["gap"]
    B = c["brace_tube"]; W = c["brace_wall"]; C = B / 2.0
    center_off = C + c["gap"]
    sp = c["shelf_plate"] / 2.0
    G = {}
    for sgn in (1, -1):
        G[(sgn, "lo")] = [[], [], []]   # rects, holes, bolt centers
        G[(sgn, "hi")] = [[], [], []]
    low_z0 = z_lo - c["gap"] - c["shelf_t"]
    high_z0 = z_hi - c["gap"] - c["shelf_t"]
    for i in range(n):
        t0, t1 = c["leg_angles"][i], c["leg_angles"][(i + 1) % n]
        P0 = (rl * math.cos(t0), rl * math.sin(t0))
        P1 = (rl * math.cos(t1), rl * math.sin(t1))
        ch = (P1[0] - P0[0], P1[1] - P0[1]); cl = math.hypot(*ch)
        ux, uy = ch[0] / cl, ch[1] / cl
        nx, ny = -uy, ux
        Q0 = (P0[0] + ux * inset, P0[1] + uy * inset)
        Q1 = (P1[0] - ux * inset, P1[1] - uy * inset)
        for sgn in (1, -1):
            ox, oy = nx * sgn * center_off, ny * sgn * center_off
            A = (Q0[0] + ox, Q0[1] + oy, z_lo)
            Z = (Q1[0] + ox, Q1[1] + oy, z_hi)
            for sof in (-1, 1):
                dn = sof * (C - W / 2.0)
                b._strut_3d(d, (A[0] + nx * dn, A[1] + ny * dn, z_lo), (Z[0] + nx * dn, Z[1] + ny * dn, z_hi), W, B)
                du = sof * (C - W / 2.0)
                b._strut_3d(d, (A[0] + ux * du, A[1] + uy * du, z_lo), (Z[0] + ux * du, Z[1] + uy * du, z_hi), B, W)
            for (cx, cy), grp in (((Q0[0] + ox, Q0[1] + oy), G[(sgn, "lo")]),
                                  ((Q1[0] + ox, Q1[1] + oy), G[(sgn, "hi")])):
                grp[0].append((cx - sp, cy - sp, cx + sp, cy + sp))
                for q in (-1, 1):
                    hx, hy = cx + ux * c["shelf_bolt_off"] * q, cy + uy * c["shelf_bolt_off"] * q
                    grp[1].append((hx, hy, hr)); grp[2].append((hx, hy))
    b._log("19a 斜撑方管 OK：%d 根 80×80×4" % (2 * n))
    nplate = 0; nbolt = 0
    for (sgn, lvl), (rects, holes, bolts) in G.items():
        z0 = low_z0 if lvl == "lo" else high_z0
        _plate_with_holes_z(d, rects, holes, z0, c["shelf_t"])
        _hexes_z(d, bolts, z0 - 14.0, 14.0)
        _hexes_z(d, bolts, z0 + c["shelf_t"], 14.0)
        nplate += len(rects); nbolt += len(bolts)
    b._log("19b 斜撑连接板 OK：%d 块 / 螺栓 %d 套" % (nplate, nbolt))

    # 20 环箍搭接板（±X 各 1 道/环箍，2×M16）
    hp_t = c["hoop_splice_t"]; hw2 = c["hoop_splice_w"] / 2.0; hh = c["hoop_splice_h"] / 2.0
    hp = c["hoop_splice_pitch"] / 2.0
    xo = R + c["gap"]            # 板内表面 x
    pl_rects, pl_holes, pl_bolts_z = [], [], []
    mi_rects, mi_holes, mi_bolts_z = [], [], []
    for z in c["hoop_zs"]:
        for zz in (z - hp, z + hp):
            pl_holes.append((zz, 0.0, hr)); pl_bolts_z.append(zz)
            mi_holes.append((zz, 0.0, hr)); mi_bolts_z.append(zz)
        pl_rects.append((z - hh, -hw2, z + hh, hw2))
        mi_rects.append((z - hh, -hw2, z + hh, hw2))
    _plate_holes_right(d, pl_rects, pl_holes, xo, hp_t)
    _plate_holes_right(d, mi_rects, mi_holes, -(xo + hp_t), hp_t)
    _hexes_x(d, [(z, 0.0) for z in pl_bolts_z], xo + hp_t, 16.0)
    _hexes_x(d, [(z, 0.0) for z in pl_bolts_z], xo - 16.0, 16.0)
    _hexes_x(d, [(z, 0.0) for z in mi_bolts_z], -(xo + hp_t + 16.0), 16.0)
    _hexes_x(d, [(z, 0.0) for z in mi_bolts_z], -(xo) , 16.0)
    b._log("20 环箍搭接板 OK：%d 道 ×2 侧，螺栓 %d 根" % (len(c["hoop_zs"]), 4 * len(c["hoop_zs"])))

    # 21 锥斗上口法兰环（48 孔）+ 48 套 M16（头在法兰下、螺母在法兰上顶住环梁底）
    hh = c["flange_bolt_head_h"]
    _annulus_holes_z(d, c["z_htf0"], c["z_htf1"], c["hop_top_flange_in_r"], c["hop_top_flange_out_r"],
                     c["htf_bolts_polar"])
    hx = [(r * math.cos(th), r * math.sin(th)) for r, th in c["htf_bolts_polar"]]
    _hexes_z(d, hx, c["z_htf0"] - hh, hh)
    _hexes_z(d, hx, c["z_htf1"], hh)
    b._log("21 锥斗上口法兰 OK：%d 孔 / %d 套 M16" % (len(hx), len(hx)))

    # 22 锥斗下口法兰 + 短管上口法兰（对夹，8 套 M16 由上向下贯穿：螺母在锥斗法兰上、头在短管法兰下）
    ox = [(r * math.cos(th), r * math.sin(th)) for r, th in c["out_bolts_polar"]]
    _annulus_holes_z(d, c["z_hbf0"], c["z_hbf1"], c["r_out_flange_in"], c["out_flange_out_r"], c["out_bolts_polar"])
    _annulus_holes_z(d, c["z_pf0"], c["z_pf1"], c["r_out_flange_in"], c["out_flange_out_r"], c["out_bolts_polar"])
    _hexes_z(d, ox, c["z_pf0"] - hh, hh)
    _hexes_z(d, ox, c["z_hbf1"], hh)
    b._log("22 锥斗下口 + 短管上口法兰 OK：各 %d 孔 / %d 套 M16" % (len(ox), len(ox)))

    # 23 短管下口法兰（出料端）+ 8 套 M16（头在下、螺母在上）
    _annulus_holes_z(d, c["z_obf0"], c["z_obf1"], c["r_out_flange_in"], c["out_flange_out_r"], c["out_bolts_polar"])
    _hexes_z(d, ox, c["z_obf0"] - hh, hh)
    _hexes_z(d, ox, c["z_obf1"], hh)
    b._log("23 短管下口法兰 OK：%d 孔 / %d 套 M16" % (len(ox), len(ox)))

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
        if not d.SaveAs(args.out) or not os.path.isfile(args.out):
            raise RuntimeError("保存失败")
        b._log("已保存：%s (%d B)" % (args.out, os.path.getsize(args.out)))
        sw.CloseDoc(d.GetTitle)
    except Exception as e:
        # 失败时保留现场，便于查看已建到哪一步
        b._log("BUILD FAIL: %s" % e)
        raise


if __name__ == "__main__":
    main()
