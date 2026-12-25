# -*- coding: utf-8 -*-
"""装配式镀锌波纹钢板锥底粮仓 参数化几何核心（纯计算，不依赖 COM）。

依据：
- GB 50322-2011《粮食钢板筒仓设计规范》
- 锦邦/雪莱 装配式镀锌波纹钢板锥底仓（波纹板 + Z型立柱 + 环向加强箍 + 伞形仓顶 + 钢锥斗 + 支腿环梁）
- US5836480（hopper bottom 方管支腿 + 底部出料口）

坐标：Z=0 地面，向上为正；总高 H_total（含支腿）到顶帽最高点；筒身外径 D。
所有尺寸 mm。
"""
import math

DEFAULTS = {
    "diameter": 5000.0,       # 筒身外径（含环箍最外缘）
    "height": 30000.0,        # 整仓总高（地面到顶帽最高点）
    "leg_height": 2000.0,     # 支撑腿高（地面到筒身下缘环梁）
    "n_legs": 8,              # 方管支腿数
    "leg_tube": 150.0,        # 方管边长 mm
    "leg_wall": 6.0,          # 方管壁厚 mm
    "leg_circle_r": 2380.0,   # 支腿中心圆半径 mm
    "base_plate": 220.0,      # 底脚板边长 mm
    "base_plate_t": 12.0,     # 底脚板厚 mm
    "roof_height": 1300.0,    # 伞形仓顶锥高
    "cap_height": 200.0,      # 顶帽高
    "cap_radius": 300.0,      # 顶帽半径
    "hopper_outlet_r": 200.0, # 下锥斗出料口半径
    "hopper_bottom_z": 250.0, # 出料口下沿离地高
    "sheet_t": 2.0,           # 波纹板/顶板厚 mm
    "hopper_t": 4.0,          # 锥斗板厚 mm
    "corr_waves": 96,         # 筒身竖向波纹数
    "corr_amp": 12.0,         # 波纹半幅 mm（峰谷差 2*amp）
    "hoop_count": 6,          # 环向加强箍道数
    "hoop_h": 60.0,           # 环箍高 mm
    "hoop_t": 12.0,           # 环箍径向厚 mm
    "hopper_top_r": 1950.0,   # 锥斗上口半径（<斜撑弦中点，避免相交）
    "brace_w": 60.0,          # X 斜撑扁钢宽 mm
    "brace_t": 6.0,           # X 斜撑扁钢厚 mm
    # 附件（外爬梯 / 检修门 / 顶部护栏 / 出料口短管）
    "outlet_len": 120.0,      # 出料口短管长 mm（锥斗底口以下）
    "ladder_x_off": 120.0,    # 爬梯中心距筒外径外偏 mm（梯在 +X 侧）
    "ladder_half_w": 220.0,   # 两竖杆中心半距 mm
    "ladder_rail": 40.0,      # 竖杆截面边长 mm（−40×40）
    "ladder_z0": 300.0,       # 竖杆下端离地
    "ladder_top_off": 300.0,  # 竖杆上端距仓顶檐口（深度扣减，顶到 z_roof0）
    "rung_start_off": 100.0,  # 第一根踏棍高于竖杆下端
    "rung_pitch": 320.0,      # 踏棍间距 mm
    "rung_t": 20.0,           # 踏棍竖向厚 mm（−20×20）
    "rung_depth": 20.0,       # 踏棍沿 X 深 mm
    "door_z_off0": 300.0,     # 检修门下沿高于筒身下缘 mm
    "door_z_off1": 1250.0,    # 检修门上沿高于筒身下缘 mm
    "door_half_w": 320.0,     # 检修门半宽 mm（宽 640）
    "door_t": 40.0,           # 检修门板厚 mm（简化为平板门）
    "guard_r_off": 60.0,      # 护栏中心环半径 = r_crest - 该值
    "guard_z_off": 60.0,      # 护栏中心高 = z_roof0 + 该值
    "guard_section": 40.0,    # 护栏方截面边长 mm（−40×40 环）
    "gap": 3.0,               # 构件接缝名义间隙 mm（螺栓装配，避免实体干涉与SW容差冲突）
    "density": 7.85e-6,       # Q235B 密度 kg/mm3
    # ---- V2.6 螺栓装配 / 可拆装细节 ----
    "brace_tube": 80.0,       # X 斜撑方管边长 mm（V2.6 起由 −60×6 扁钢改 80×80 方管）
    "brace_wall": 4.0,        # X 斜撑方管壁厚 mm
    "base_bolt_hole_d": 18.0, # 底脚板地脚螺栓孔 φ
    "base_bolt_inset": 80.0,  # 地脚螺栓孔距底板中心 ±
    "base_bolts": 4,          # 每块底脚板地脚螺栓数
    "leg_top_plate": 220.0,   # 支腿顶连接板边长 mm
    "leg_top_t": 10.0,        # 支腿顶连接板厚 mm
    "leg_top_bolt_inset": 70.0,  # 顶板螺栓孔距中心 ±
    "leg_top_bolts": 4,
    "shelf_plate": 150.0,     # 斜撑端部水平连接板边长 mm
    "shelf_t": 10.0,          # 连接板厚 mm
    "shelf_bolt_off": 40.0,   # 连接板上两螺栓孔距板中心 ± (mm)
    "brace_bolt_d": 18.0,     # 连接板螺栓孔 φ
    "guard_top_h": 1100.0,    # 顶部护栏上横杆中心高（距 z_roof0）
    "guard_mid_h": 560.0,     # 中横杆中心高
    "guard_toe_h": 100.0,     # 踢脚板中心高
    "guard_post_count": 16,   # 护栏立柱数
    "guard_post_section": 40.0,  # 立柱方管截面
    "roof_ladder_half_w": 220.0, # 顶盖爬梯两竖杆中心半距
    "roof_ladder_w": 40.0,    # 顶盖爬梯竖杆宽
    "roof_ladder_t": 12.0,    # 顶盖爬梯竖杆厚
    "roof_ladder_r_start": 2380.0, # 顶盖爬梯起点半径（檐口内侧）
    "roof_ladder_r_end": 420.0,    # 顶盖爬梯终点半径（顶帽外侧）
    "roof_rung_len": 400.0,   # 顶盖爬梯踏棍长
    "roof_rung_section": 20.0, # 踏棍截面
    "roof_rung_pitch": 300.0, # 沿坡面踏棍间距
    "eave_flange_w": 110.0,   # 檐口法兰环径向宽
    "eave_flange_t": 12.0,    # 檐口法兰环厚
    "eave_bolts": 48,         # 檐口法兰螺栓数
    "eave_bolt_inset": 55.0,  # 螺栓圆距法兰外缘
    "hoop_splice_t": 8.0,     # 环箍搭接板厚
    "hoop_splice_w": 160.0,   # 搭接板宽（沿弧向）
    "hoop_splice_h": 140.0,   # 搭接板高
    "hoop_splice_pitch": 80.0, # 搭接板两螺栓间距
    "bolt_size": "M16×45 4.8级热镀锌",
    # ---- V2.7 锥斗上下口法兰、出料短管法兰与螺栓 ----
    "hop_top_flange_t": 14.0,        # 锥斗上口法兰环厚 mm
    "hop_top_flange_in_r": 1925.0,   # 上口法兰内半径 mm（嵌入锥斗上口壁 25mm 形成搭接）
    "hop_top_flange_out_r": 2240.0,  # 上口法兰外半径 mm（环梁外径 2302 内侧）
    "hop_top_bolts": 48,             # 上口法兰螺栓数（M16）
    "hop_top_bolt_circle_r": 2090.0, # 上口法兰螺栓圆半径 mm
    "out_flange_t": 14.0,            # 锥斗下口 / 短管上口 / 短管下口法兰厚 mm
    "out_flange_out_r": 340.0,       # 出料口系法兰外半径 mm
    "out_flange_bolts": 8,           # 出料口系每道法兰螺栓数（M16）
    "out_bolt_circle_r": 286.0,      # 出料口系法兰螺栓圆半径 mm
    "flange_bolt_head_h": 14.0,      # 法兰螺栓六角头 / 螺母高 mm
}


def _roof_rung_positions(c, r_crest):
    """顶盖爬梯踏棍所在半径列表（从檐口向顶帽按坡面间距 roof_rung_pitch 均布）。"""
    r0, r1 = c["roof_ladder_r_start"], c["roof_ladder_r_end"]
    sl = math.hypot(r0 - r1, c["roof_height"] / (r_crest - c["cap_radius"]) * (r0 - r1))
    n = max(1, int(sl // c["roof_rung_pitch"]))
    return [r0 - (r0 - r1) * (k + 0.5) / n for k in range(n)]


def derive(p=None):
    """由主参数派生全部构件尺寸与关键 Z 坐标。"""
    c = dict(DEFAULTS)
    if p:
        c.update(p)
    R = c["diameter"] / 2.0
    H = c["height"]
    z_leg = c["leg_height"]
    z_roof0 = H - c["roof_height"] - c["cap_height"]
    z_cap0 = z_roof0 + c["roof_height"]
    z_cap1 = H
    z_cyl0 = z_leg
    z_cyl1 = z_roof0
    cyl_h = z_cyl1 - z_cyl0
    if cyl_h <= 0:
        raise ValueError("筒身高度 <= 0，参数不合理")
    # 波纹筒身峰半径 = R - hoop_t - gap（给环箍让位 3mm），环箍最外缘 = R（直径严格 D，箍厚 hoop_t）
    r_crest = R - c["hoop_t"] - c["gap"]
    r_base = r_crest - 2 * c["corr_amp"]
    # 环箍抱在筒身外侧（内径 = 峰 + gap，径向厚 hoop_t），外径 = D/2
    r_hoop_out = R
    r_hoop_in = R - c["hoop_t"]
    # 环梁在支腿内侧承托锥斗上口，径向与支腿错开（避开回转与拉伸的投影冲突）
    z_ring0 = z_leg + c["gap"]
    z_ring1 = z_ring0 + 140.0
    r_ring_out = c["leg_circle_r"] - c["leg_tube"] / 2.0 - c["gap"]
    r_ring_in = c["hopper_top_r"] - c["gap"]
    # 环箍 Z 位置（筒身均布，避开环梁段）
    hoop_zs = []
    if c["hoop_count"] > 0:
        for k in range(1, c["hoop_count"] + 1):
            hoop_zs.append(z_cyl0 + cyl_h * k / (c["hoop_count"] + 1))
    # 锥斗：上口 z=z_leg（留 gap），半径 hopper_top_r；下口 z=hopper_bottom_z，outlet_r
    z_hop0 = c["hopper_bottom_z"]
    z_hop1 = z_leg - c["gap"]
    hop_h = z_hop1 - z_hop0
    hop_angle = math.degrees(math.atan2(hop_h, c["hopper_top_r"] - c["hopper_outlet_r"]))
    # 支腿角度
    leg_angles = [2 * math.pi * i / c["n_legs"] for i in range(c["n_legs"])]
    # 附件派生量
    ladder_x = R + c["ladder_x_off"]
    ladder_z0 = c["ladder_z0"]
    ladder_z1 = z_roof0                                   # 竖杆顶到仓顶檐口标高
    ladder_len = ladder_z1 - ladder_z0
    rung_half = c["ladder_half_w"] - c["ladder_rail"] / 2.0 - c["gap"]
    rung_zs = []
    z = ladder_z0 + c["rung_start_off"]
    while z < z_roof0 - 100.0:
        rung_zs.append(z)
        z += c["rung_pitch"]
    door_z0 = z_cyl0 + c["door_z_off0"]
    door_z1 = z_cyl0 + c["door_z_off1"]
    guard_r = r_crest - c["guard_r_off"]
    guard_z = z_roof0 + c["guard_z_off"]
    guard_half = c["guard_section"] / 2.0
    z_out0 = z_hop0 - c["outlet_len"]
    z_out1 = z_hop0 - c["gap"]
    c.update({
        "R": R, "z_leg": z_leg, "z_cyl0": z_cyl0, "z_cyl1": z_cyl1,
        "cyl_h": cyl_h, "z_roof0": z_roof0, "z_cap0": z_cap0, "z_cap1": z_cap1,
        "r_crest": r_crest, "r_base": r_base,
        "r_hoop_out": r_hoop_out, "r_hoop_in": r_hoop_in,
        "z_ring0": z_ring0, "z_ring1": z_ring1,
        "r_ring_out": r_ring_out, "r_ring_in": r_ring_in,
        "hoop_zs": hoop_zs, "z_hop0": z_hop0, "z_hop1": z_hop1,
        "hop_h": hop_h, "hop_angle_deg": hop_angle,
        "leg_angles": leg_angles,
        "ladder_x": ladder_x, "ladder_z0": ladder_z0, "ladder_z1": ladder_z1,
        "ladder_len": ladder_len, "rung_half": rung_half, "rung_zs": rung_zs,
        "door_z0": door_z0, "door_z1": door_z1,
        "guard_r": guard_r, "guard_z": guard_z,
        "guard_r_in": guard_r - guard_half, "guard_r_out": guard_r + guard_half,
        "guard_z0": guard_z - guard_half, "guard_z1": guard_z + guard_half,
        "z_out0": z_out0, "z_out1": z_out1,
        # ---- V2.6 派生量 ----
        "z_leg_top_plate0": z_leg - c["gap"] - c["leg_top_t"],
        "z_leg_top_plate1": z_leg - c["gap"],
        "z_flange0": z_roof0 - c["gap"] - c["eave_flange_t"],
        "z_flange1": z_roof0 - c["gap"],
        "r_flange_out": R,
        "r_flange_in": r_crest + c["hoop_t"] - c["eave_flange_w"],
        "r_eave_bolt": r_crest + c["hoop_t"] - c["eave_bolt_inset"],
        "guard_top_z": z_roof0 + c["guard_top_h"],
        "guard_mid_z": z_roof0 + c["guard_mid_h"],
        "guard_toe_z": z_roof0 + c["guard_toe_h"],
        "guard_post_angles": [2 * math.pi * k / c["guard_post_count"] for k in range(c["guard_post_count"])],
        "roof_ladder_z_start": z_roof0 + (r_crest - c["roof_ladder_r_start"]) * (c["roof_height"] / (r_crest - c["cap_radius"])),
        "roof_ladder_z_end": z_roof0 + (r_crest - c["roof_ladder_r_end"]) * (c["roof_height"] / (r_crest - c["cap_radius"])),
        "roof_rung_rs": _roof_rung_positions(c, r_crest),
        "brace_len": math.hypot((2 * c["leg_circle_r"] * math.sin(math.pi / c["n_legs"]) - c["leg_tube"] - c["gap"]), (z_leg - 100.0) - (c["base_plate_t"] + 200.0)),
        # ---- V2.7 锥斗 / 短管法兰派生量 ----
        # 上口法兰：顶面与环梁底之间留 1 个螺母高（14），螺母顶面与环梁底面贴合
        "z_htf1": z_ring0 - c["flange_bolt_head_h"],
        "z_htf0": z_ring0 - c["flange_bolt_head_h"] - c["hop_top_flange_t"],
        "htf_bolts_polar": [(c["hop_top_bolt_circle_r"], 2 * math.pi * k / c["hop_top_bolts"])
                            for k in range(c["hop_top_bolts"])],
        # 下口：锥斗下口法兰居中夹在锥斗下口（上）与短管上口法兰（下）之间，两片各厚 out_flange_t
        "z_hbf0": z_hop0,                          # 锥斗下口法兰底
        "z_hbf1": z_hop0 + c["out_flange_t"],      # 锥斗下口法兰顶
        "z_pf0": z_out1 - c["out_flange_t"],       # 短管上口法兰底
        "z_pf1": z_out1,                           # 短管上口法兰顶
        "z_obf0": z_out0,                          # 短管下口法兰底
        "z_obf1": z_out0 + c["out_flange_t"],      # 短管下口法兰顶
        "r_out_flange_in": c["hopper_outlet_r"] - c["hopper_t"] / 2.0,   # 198：压进管壁一半
        "out_bolts_polar": [(c["out_bolt_circle_r"], 2 * math.pi * k / c["out_flange_bolts"])
                            for k in range(c["out_flange_bolts"])],
        "capacity_m3": math.pi * (R / 1000.0) ** 2 * (cyl_h / 1000.0)
                       + math.pi * (c["hopper_top_r"] / 1000.0) ** 2 * (hop_h / 1000.0) / 3.0,
    })
    return c


def _inward_normal(z_bot, r_bot, z_top, r_top, t):
    """(z,r) 平面斜壁指向筒内（r 减小）的单位法向 × t。

    壁方向 d=(dz,dr)，其垂直向量取 (dr,-dz)/L：nr=-dz/L<0（始终朝轴心），
    nz=dr/L（锥斗 dr>0 向上、仓顶 dr<0 向下），对扩张/收缩斜壁均成立。
    """
    dz, dr = z_top - z_bot, r_top - r_bot
    L = math.hypot(dz, dr)
    return dr / L * t, -dz / L * t


def cone_shell_profile(z_bot, r_bot, z_top, r_top, t):
    """单段锥壳截面（单一闭合 4 点轮廓，Right Plane 坐标 (u=-z, v=r)）。

    外壁线 (z_bot,r_bot)->(z_top,r_top)，内壁为向筒内偏移 t 的平行线。
    """
    nz, nr = _inward_normal(z_bot, r_bot, z_top, r_top, t)
    return [(-z_bot, r_bot), (-z_top, r_top),
            (-(z_top + nz), r_top + nr), (-(z_bot + nz), r_bot + nr)]


def roof_shell_profile(c, t=None):
    """伞形仓顶 + 顶帽一体薄壳（单一闭合 6 点轮廓，(u=-z, v=r)）。

    外折线：檐口 (z_roof0, r_crest) -> 顶帽根 (z_cap0, cap_radius) -> 帽顶 (z_cap1, 25)。
    内壁：两段锥面各向内偏移 t，折点取两偏移线交点（保证等壁厚）。
    """
    t = c["sheet_t"] if t is None else t
    P = [(c["z_roof0"] + 2 * c["gap"], c["r_crest"]), (c["z_cap0"], c["cap_radius"]), (c["z_cap1"], 25.0)]
    segs = []
    for i in range(2):
        (za, ra), (zb, rb) = P[i], P[i + 1]
        nz, nr = _inward_normal(za, ra, zb, rb, t)
        segs.append(((za + nz, ra + nr), (zb + nz, rb + nr)))
    (a1, b1), (a2, b2) = segs
    d1 = (b1[0] - a1[0], b1[1] - a1[1])
    d2 = (b2[0] - a2[0], b2[1] - a2[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    u = ((a2[0] - a1[0]) * d2[1] - (a2[1] - a1[1]) * d2[0]) / den
    mid = (a1[0] + d1[0] * u, a1[1] + d1[1] * u)
    inner = [b2, mid, a1]
    return [(-z, r) for z, r in P] + [(-z, r) for z, r in inner]


def corrugated_ring_points(c, n_seg_per_wave=2):
    """筒身波纹薄壁闭合截面：外圈锯齿波 + 内圈等距回退，返回 (x,y) mm 点列（闭合）。"""
    A = 2 * c["corr_amp"]
    R0 = c["r_base"]
    t = c["sheet_t"]
    N = c["corr_waves"]
    total = N * n_seg_per_wave
    outer = []
    for i in range(total):
        th = 2 * math.pi * i / total
        r = R0 + A * (1.0 + math.cos(N * th)) / 2.0   # 峰 R0+A=r_crest, 谷 R0
        outer.append((r * math.cos(th), r * math.sin(th)))
    inner = []
    for i in range(total - 1, -1, -1):
        th = 2 * math.pi * i / total
        r = R0 + A * (1.0 + math.cos(N * th)) / 2.0 - t
        inner.append((r * math.cos(th), r * math.sin(th)))
    return outer + inner


def _sector_blank(slant, r_big, r_small):
    """正圆锥台展开扇形环：返回 (R_out, R_in, 展开角°)；R_in=0 时退化为整扇。"""
    if r_big <= r_small:
        return 0.0, 0.0, 0.0
    R_out = slant * r_big / (r_big - r_small)
    R_in = slant * r_small / (r_big - r_small)
    ang = 360.0 * (r_big - r_small) / slant
    return R_out, R_in, ang


def cut_list(c):
    """构件下料清单（按件型汇总，尺寸 mm，数量，附注）。"""
    rows = []
    # 1 波纹筒身板：按中性层展平（每半波直线近似弧长）
    r_neutral = c["r_base"] + c["corr_amp"] - c["sheet_t"] / 2.0
    seg = (2 * math.pi * r_neutral) / (c["corr_waves"] * 2)
    wave_len = 2 * math.sqrt(seg ** 2 + (2 * c["corr_amp"]) ** 2) * c["corr_waves"]
    rows.append(("波纹筒身板", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "展开长%.0f×高%.0f" % (wave_len, c["cyl_h"]), 1, "mm",
                 "竖向%d波 波距%.1f 峰谷差%.0f；内径%.0f；分%d个视角环拼（螺栓搭接）" % (
                     c["corr_waves"], 2 * math.pi * r_neutral / c["corr_waves"], 2 * c["corr_amp"],
                     2 * c["r_base"], 24 if c["corr_waves"] % 24 == 0 else 12)))
    # 2 环向加强箍
    hoop_len = 2 * math.pi * (c["r_hoop_in"] + c["hoop_t"] / 2.0)
    rows.append(("环向加强箍", "热镀锌扁钢 −%.0f×%.0f" % (c["hoop_h"], c["hoop_t"]),
                 "展开长%.0f" % hoop_len, c["hoop_count"], "mm",
                 "抱在波纹峰外，外径φ%.0f；高度位置 %s" % (
                     2 * c["r_hoop_out"], "/".join("%.0f" % z for z in c["hoop_zs"]))))
    # 3 下锥斗板（整圈一张扇形料）
    r_top, r_bot = c["hopper_top_r"], c["hopper_outlet_r"]
    slant = math.hypot(c["hop_h"], r_top - r_bot)
    R_out, R_in, ang = _sector_blank(slant, r_top, r_bot)
    rows.append(("下锥斗板", "Q235B钢板 t=%.0f" % c["hopper_t"],
                 "扇形环 R%.1f / r%.1f / 展开角%.1f°（素线长%.1f）" % (R_out, R_in, ang, slant),
                 1, "mm", "上口φ%.0f 下口φ%.0f 锥角%.1f°（约45°）" % (2 * r_top, 2 * r_bot, c["hop_angle_deg"])))
    # 4 出料口短管
    rows.append(("出料口短管", "Q235B钢板 t=%.0f" % c["hopper_t"],
                 "φ%.0f×高%.0f 卷圆" % (2 * c["hopper_outlet_r"], c["z_out1"] - c["z_out0"]),
                 1, "mm", "内径φ%.0f，上端接锥斗下口" % (2 * (c["hopper_outlet_r"] - c["hopper_t"]))))
    # 5 伞形仓顶板（主锥台，整圈一张扇形料）
    rs1, rs2 = c["r_crest"], c["cap_radius"]
    slant1 = math.hypot(c["roof_height"], rs1 - rs2)
    R_out1, R_in1, ang1 = _sector_blank(slant1, rs1, rs2)
    rows.append(("伞形仓顶板", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "扇形环 R%.0f / r%.0f / 展开角%.1f°（素线长%.0f）" % (R_out1, R_in1, ang1, slant1),
                 1, "mm", "底口φ%.0f 顶口φ%.0f 锥高%.0f" % (2 * rs1, 2 * rs2, c["roof_height"])))
    # 6 顶帽（小锥台）
    r_cap_top = 25.0
    slant2 = math.hypot(c["cap_height"], rs2 - r_cap_top)
    R_out2, R_in2, ang2 = _sector_blank(slant2, rs2, r_cap_top)
    rows.append(("顶帽", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "扇形环 R%.1f / r%.1f / 展开角%.1f°（素线长%.1f）" % (R_out2, R_in2, ang2, slant2),
                 1, "mm", "底口φ%.0f 顶口φ%.0f 高%.0f" % (2 * rs2, 2 * r_cap_top, c["cap_height"])))
    # 7 方管支腿
    rows.append(("方管支腿", "Q235B方管 %.0f×%.0f×%.0f" % (c["leg_tube"], c["leg_tube"], c["leg_wall"]),
                 "长%.0f" % (c["leg_height"] - c["base_plate_t"] - c["gap"]), c["n_legs"], "mm",
                 "中心圆φ%.0f 均布，高%.0f（底脚板面至环梁底）" % (2 * c["leg_circle_r"], c["leg_height"])))
    # 8 底脚板
    rows.append(("底脚板", "Q235B钢板 t=%.0f" % c["base_plate_t"],
                 "%.0f×%.0f" % (c["base_plate"], c["base_plate"]), c["n_legs"], "mm",
                 "每腿1块，地脚螺栓孔现场配钻"))
    # 9 X 向斜撑
    chord = 2 * c["leg_circle_r"] * math.sin(math.pi / c["n_legs"])
    z_lo = c["base_plate_t"] + 200.0
    z_hi = c["leg_height"] - 100.0
    inset = c["leg_tube"] / 2.0 + c["gap"]
    brace_len = math.hypot(chord - 2 * inset, z_hi - z_lo)
    rows.append(("X向斜撑", "Q235B扁钢 −%.0f×%.0f" % (c["brace_w"], c["brace_t"]),
                 "长%.0f" % brace_len, c["n_legs"] * 2, "mm",
                 "相邻支腿间交叉 1 组2根，共%d组；两端切角避让方管" % c["n_legs"]))
    # 10 支腿顶环梁
    rows.append(("支腿顶环梁", "Q235B环板/环形型钢（模型按实体圆环简化）",
                 "外径φ%.0f 内径φ%.0f 高%.0f" % (2 * c["r_ring_out"], 2 * c["r_ring_in"], c["z_ring1"] - c["z_ring0"]),
                 1, "mm", "座于支腿顶 z=%.0f，承托锥斗上口与筒身下缘" % c["z_ring0"]))
    # 11 检修门
    rows.append(("检修门", "Q235B钢板 t=%.0f（门板简化）" % c["door_t"],
                 "宽%.0f×高%.0f" % (2 * c["door_half_w"], c["door_z1"] - c["door_z0"]),
                 1, "mm", "位于 +X 侧筒壁外挂 z=%.0f..%.0f（爬梯后方），实配应带门框/密封" % (c["door_z0"], c["door_z1"])))
    # 12 爬梯竖杆
    rows.append(("爬梯竖杆", "Q235B −%.0f×%.0f" % (c["ladder_rail"], c["ladder_rail"]),
                 "长%.0f" % c["ladder_len"], 2, "mm",
                 "两杆中心距%.0f，位于 +X 侧 x=%.0f，z=%.0f..%.0f" % (
                     2 * c["ladder_half_w"], c["ladder_x"], c["ladder_z0"], c["ladder_z1"])))
    # 13 踏棍
    rows.append(("踏棍", "Q235B −%.0f×%.0f" % (c["rung_t"], c["rung_depth"]),
                 "长%.0f" % (2 * c["rung_half"]), len(c["rung_zs"]), "mm",
                 "间距%.0f，自 z=%.0f 起至 z=%.0f" % (c["rung_pitch"], c["rung_zs"][0], c["rung_zs"][-1])))
    # 14 顶部护栏
    rows.append(("顶部护栏环", "Q235B −%.0f×%.0f 弯环" % (c["guard_section"], c["guard_section"]),
                 "环中心φ%.0f（展开长%.0f）" % (2 * c["guard_r"], 2 * math.pi * c["guard_r"]),
                 1, "mm", "位于仓顶檐口上方 z=%.0f..%.0f（模型按单道方管环简化，实配宜加立柱）" % (
                     c["guard_z0"], c["guard_z1"])))
    return rows


def cut_list_markdown(c):
    rows = cut_list(c)
    s = ["| 构件 | 材质规格 | 下料尺寸(mm) | 数量 | 备注 |",
         "|---|---|---|---:|---|"]
    for name, mat, size, qty, unit, note in rows:
        s.append("| %s | %s | %s | %d | %s |" % (name, mat, size, qty, note))
    return "\n".join(s)
