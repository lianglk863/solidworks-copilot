# -*- coding: utf-8 -*-
"""装配式镀锌波纹钢板锥底粮仓 参数化几何核心（纯计算，不依赖 COM）— V2.8。

依据：
- GB 50322-2011《粮食钢板筒仓设计规范》
- 锦邦/雪莱 装配式镀锌波纹钢板锥底仓（波纹板 + 环向加强箍 + 伞形仓顶 + 钢锥斗 + 支腿环梁）
- US5836480（hopper bottom 方管支腿 + 底部出料口）

坐标：Z=0 地面，向上为正；总高 H（地面到顶帽最高点）；筒身外缘（环箍外缘）直径 D = 5000。
所有尺寸 mm。

V2.8 竖向尺寸链（自下而上，全部由参数派生，无 3mm 装配缝漂移）：
  0
  底脚板 0 .. base_plate_t(12)                    220×220×12，4×φ18 孔 @±92
  方管支腿 12 .. z_ring0-leg_top_t(1774)           □150×150×6，径向放置（面朝圆心）
  支腿顶板 1774..1784                              220×220×10，4×φ18 孔 @±90
  环梁（空心环箱）1784..1990 = 206：
      下翼缘 1784..1798  环 r 2260..2500 t14（32 孔，支腿顶板螺栓）
      腹板   1798..1976  环 r 2360..2372 t12
      上翼缘 1976..1990  环 r 2040..2500 t14（48 孔 @φ4180，锥斗上口螺栓；托筒身底缘）
  筒身 1990 .. 28472（高 26482，波纹 96 波，波峰 φ4976 / 波谷 φ4928，壁厚 2）
      中段 2350..3300 为 −X 侧检修门洞（切 4 个整波，门框/门板填封）
  檐口法兰 28472..28500：下环（筒身顶法兰）14 + 上环（伞顶檐口法兰）14，48×M16 @φ4860
  伞形仓顶+顶帽 28500 .. 30000（锥高 1300 + 顶帽高 200，单回转薄壳）
  锥斗 278 .. 1976（上口 r1950，下口 r200），上口法兰 1962..1976 与环梁上翼缘贴合 48×M16
  出料短管 130..250（φ400×4），上口法兰 250..264 与锥斗下口法兰 264..278 对夹 8×M16
  短管下口法兰 116..130 出料端 8×M16
"""
import math

# ---------- 通用构造（建模脚本与下料清单共用） ----------
def _roof_rung_positions(c, r_crest):
    """顶盖爬梯踏棍所在半径列表（从檐口向顶帽按坡面间距 roof_rung_pitch 均布）。"""
    r0, r1 = c["roof_ladder_r_start"], c["roof_ladder_r_end"]
    sl = math.hypot(r0 - r1, c["roof_height"] / (r_crest - c["cap_radius"]) * (r0 - r1))
    n = max(1, int(sl // c["roof_rung_pitch"]))
    return [r0 - (r0 - r1) * (k + 0.5) / n for k in range(n)]


DEFAULTS = {
    # ---- 主参数 ----
    "diameter": 5000.0,          # 筒身外缘（环箍外缘）直径（含环箍最外缘）
    "height": 30000.0,           # 整仓总高（地面到顶帽最高点）
    "leg_height": 2000.0,        # 支撑高度（地面到支腿顶板上表面 = 环梁底）
    "n_legs": 8,                 # 方管支腿数（均布）
    "leg_tube": 150.0,           # 方管支腿边长 mm
    "leg_wall": 6.0,             # 方管支腿壁厚 mm
    "leg_circle_r": 2380.0,      # 支腿中心圆半径 mm
    "base_plate": 220.0,         # 底脚板边长 mm
    "base_plate_t": 12.0,        # 底脚板厚 mm
    "roof_height": 1300.0,       # 伞形仓顶锥高 mm
    "cap_height": 200.0,         # 顶帽高 mm
    "cap_radius": 300.0,         # 顶帽底半径 mm
    "hopper_outlet_r": 200.0,    # 锥斗下口 / 短管外半径 mm
    "sheet_t": 2.0,              # 波纹板 / 伞顶板厚 mm
    "hopper_t": 4.0,             # 锥斗 / 短管壁厚 mm
    "corr_waves": 96,            # 筒身竖向波纹数
    "corr_amp": 12.0,            # 波纹半幅 mm（峰谷差 2*amp）
    "hoop_count": 6,             # 环向加强箍道数
    "hoop_h": 60.0,              # 环箍高 mm
    "hoop_t": 12.0,              # 环箍径向厚 mm（内缘贴波峰）
    "hopper_top_r": 1950.0,      # 锥斗上口外半径 mm
    # ---- 底脚 / 支腿顶连接板 ----
    "base_bolt_hole_d": 18.0,    # 地脚螺栓孔 / 连接螺栓孔 φ
    "base_bolt_inset": 92.0,     # 地脚孔距底板中心 ±（在方管外侧）
    "base_bolts": 4,             # 每块底脚板地脚锚栓数
    "leg_top_plate": 220.0,      # 支腿顶连接板边长 mm
    "leg_top_t": 10.0,           # 支腿顶连接板厚 mm
    "leg_top_bolt_inset": 92.0,  # 顶板 4 孔距中心 ±（方管外侧，避让管壁）
    "leg_top_bolts": 4,
    # ---- 支腿顶空心环梁（下翼缘 + 腹板 + 上翼缘）----
    "ring_depth": 206.0,         # 环梁总高（= 下翼缘 + 腹板 + 上翼缘）
    "ring_bot_flange_t": 14.0,   # 下翼缘厚
    "ring_top_flange_t": 14.0,   # 上翼缘厚
    "ring_web_t": 12.0,          # 腹板径向厚
    "ring_bot_in_r": 2260.0,     # 下翼缘内半径
    "ring_top_in_r": 2040.0,     # 上翼缘内半径（托筒身底缘 + 锥斗上口法兰螺栓）
    "ring_out_r": 2500.0,        # 环梁外半径（= D/2）
    "ring_web_r": 2360.0,        # 腹板内半径（腹板占 r..r+t）
    # ---- 附件 ----
    "gap": 3.0,                  # 名义装配间隙（仅用于局部避让，不用于承压面）
    "density": 7.85e-6,          # Q235B 密度 kg/mm3
    # 环向加强箍搭接（±X 外侧贴环箍外圆）
    "hoop_splice_t": 8.0,        # 搭接板厚
    "hoop_splice_w": 160.0,      # 搭接板宽（沿弧向）
    "hoop_splice_h": 140.0,      # 搭接板高
    "hoop_splice_pitch": 80.0,   # 两螺栓孔距
    # 外爬梯（+X 侧）
    "ladder_x_off": 120.0,       # 爬梯中心距筒外缘（R）外偏
    "ladder_half_w": 220.0,      # 两竖杆中心半距
    "ladder_rail": 40.0,         # 竖杆方管边长 mm（□40×40×3）
    "ladder_rail_wall": 3.0,     # 竖杆方管壁厚
    "ladder_z0": 300.0,          # 竖杆下端离地
    "ladder_top_above_eave": 1000.0,  # 竖杆顶高出檐口标高
    "ladder_bracket_zs": [3000.0, 7500.0, 12000.0, 16500.0, 21000.0, 25500.0],
    "rung_start_off": 100.0,     # 第一根踏棍高于竖杆下端
    "rung_pitch": 320.0,         # 踏棍间距
    "rung_t": 20.0,              # 踏棍竖向高（□20×20）
    "rung_depth": 34.0,          # 踏棍沿 X 长（= 竖杆内腔 40-2*3）
    # 检修门（−X 侧，筒身中段 4 波洞 + 门框/门板/铰链/门锁）
    "door_z0": 2350.0,           # 门洞下沿标高
    "door_z1": 3300.0,           # 门洞上沿标高
    "door_half_w": 320.0,        # 门洞半宽（洞口 640）
    "door_frame_w": 60.0,        # 门框边宽
    "door_frame_t": 12.0,        # 门框板厚
    "door_t": 30.0,              # 门板厚
    "door_gap_waves": 4,         # 筒身洞口切掉的整波数（96 波网格 2 点/波）
    "hinge_w": 50.0, "hinge_h": 100.0, "hinge_t": 44.0,
    "lock_w": 80.0, "lock_h": 80.0, "lock_t": 32.0,
    # 檐口法兰（上下两片对夹）
    "eave_flange_t": 14.0,       # 单片厚
    "eave_flange_in_r": 2380.0,  # 环内半径
    "eave_flange_out_r": 2500.0, # 环外半径
    "eave_bolts": 48,
    "eave_bolt_circle_r": 2430.0,
    # 顶部护栏（立柱站屋顶，环杆在立柱外侧，+X 留登顶门洞）
    "guard_post_count": 16,
    "guard_section": 40.0,       # 立柱 □40×40×3
    "guard_wall": 3.0,
    "guard_r_off": 20.0,         # 立柱中心环半径 = r_crest - 该值
    "guard_bar_thick": 4.0,      # 环杆 −40×4 扁钢（径向厚 4，高 40）
    "guard_bar_h": 40.0,
    "guard_gate_half_deg": 8.5,  # 门洞半角（+X 方向）
    "guard_toe_h": 130.0,        # 下环中心高（距 z_roof0）
    "guard_mid_h": 580.0,
    "guard_top_h": 1130.0,
    # 顶盖爬梯（+X 沿坡面，穿护栏门洞下屋顶）
    "roof_ladder_half_w": 220.0,
    "roof_ladder_w": 40.0,
    "roof_ladder_t": 12.0,
    "roof_ladder_r_start": 2480.0,
    "roof_ladder_r_end": 320.0,
    "roof_rung_len": 400.0,
    "roof_rung_section": 20.0,
    "roof_rung_pitch": 300.0,
    # 柱间支撑（V2.9 按市场同类产品做法：每跨上/下两道横撑 + 单道斜撑；方管端部插节点板 + 2×M16 穿螺栓）
    "brace_tube": 80.0,          # 横撑/斜撑方管边长 □80×80×4（与旧版同规格，沿用参数名）
    "brace_wall": 4.0,
    "brace_z_lo": 285.0,         # 下横撑轴线高
    "brace_z_hi": 1675.0,        # 上横撑轴线高（节点板上缘 1755 < 环梁底 1784）
    "brace_gap": 15.0,           # 方管端面距支腿安装面轴向间隙
    "brace_bolt_d1": 55.0,       # 第 1 排 M16 距支腿面（沿杆轴）
    "brace_bolt_d2": 115.0,      # 第 2 排 M16 距支腿面（沿杆轴）
    "brace_gusset_t": 12.0,      # 节点板厚
    "brace_gusset_end": 160.0,   # 节点板沿杆轴从支腿面外伸至端头
    "brace_gusset_hh": 80.0,     # 节点板半高（相对杆轴）
    "brace_diag_off": 85.0,      # 斜撑端在节点板上相对同层横撑轴线的竖向避让偏移
    "brace_bolt_d": 18.0,        # 螺栓孔径 φ18（M16）
    "brace_hole_sides": 36,      # V3.0：节点板 φ18 孔以正 n 边形实建（对边距 = 孔径）
    "brace_hex_h": 14.0,         # 六角头/螺母厚
    # 锥斗上口法兰
    "hop_top_flange_out_r": 2240.0,
    "hop_top_flange_t": 14.0,
    "hop_top_bolts": 48,
    "hop_top_bolt_circle_r": 2090.0,
    # 出料口法兰（下口法兰 / 短管上口法兰 / 短管下口法兰）
    "outlet_bottom_z": 130.0,    # 短管下口法兰底面标高
    "outlet_len": 120.0,         # 短管长
    "out_flange_t": 14.0,
    "out_flange_out_r": 340.0,
    "out_flange_in_r": 196.0,    # = 短管内半径
    "out_flange_bolts": 8,
    "out_bolt_circle_r": 286.0,
    "flange_bolt_head_h": 14.0,  # 六角头 / 螺母高
    "bolt_size": "M16×45 4.8级热镀锌",
}


def derive(p=None):
    """由主参数派生全部构件尺寸与关键 Z 坐标。"""
    c = dict(DEFAULTS)
    if p:
        c.update(p)
    R = c["diameter"] / 2.0
    H = c["height"]
    z_leg = c["leg_height"]
    z_roof0 = H - c["roof_height"] - c["cap_height"]     # 伞顶檐口标高 = 28500
    z_cap0 = z_roof0 + c["roof_height"]                   # 29800
    z_cap1 = H                                            # 30000
    # 波纹筒身：环箍内缘贴波峰，环箍外缘 = D/2
    r_crest = R - c["hoop_t"]                             # 2488
    r_base = r_crest - 2 * c["corr_amp"]                  # 2464
    r_hoop_in, r_hoop_out = r_crest, R
    # 檐口法兰：两片对夹（筒身顶法兰 + 伞顶檐口法兰），其上为伞顶锥底
    eave_t = c["eave_flange_t"]
    z_eave0 = z_roof0 - 2 * eave_t                        # 28472 筒身顶
    z_eave1 = z_roof0 - eave_t                            # 28486
    z_cyl1 = z_eave0
    # 环梁竖向
    z_ring0 = z_leg - c["leg_top_t"] - c["ring_depth"]    # 1784
    z_ring1 = z_ring0 + c["ring_depth"]                   # 1990
    z_rbf1 = z_ring0 + c["ring_bot_flange_t"]             # 1798 下翼缘顶
    z_rtf0 = z_ring1 - c["ring_top_flange_t"]             # 1976 上翼缘底
    z_cyl0 = z_ring1                                      # 1990 筒身底
    cyl_h = z_cyl1 - z_cyl0
    if cyl_h <= 0:
        raise ValueError("筒身高度 <= 0，参数不合理")
    # 支腿 / 顶板
    z_plate0 = z_ring0 - c["leg_top_t"]                   # 1774 顶板底
    leg_z0 = c["base_plate_t"]                            # 12
    leg_z1 = z_plate0                                     # 1774
    # 锥斗上口法兰：与环梁上翼缘底面贴合，螺栓由下向上，螺母在环梁上翼缘顶面
    z_htf1 = z_rtf0                                       # 1976 = 锥斗上口
    z_htf0 = z_htf1 - c["hop_top_flange_t"]               # 1962
    hh = c["flange_bolt_head_h"]
    # 锥斗：上口 z_htf1，下口 z_hop0
    z_hop1 = z_htf1
    z_out0 = c["outlet_bottom_z"]                         # 130 短管下口
    z_out1 = z_out0 + c["outlet_len"]                     # 250 短管上口
    z_obf1 = z_out0                                       # 116..130 短管下口法兰
    z_obf0 = z_out0 - c["out_flange_t"]
    z_pf1 = z_out1 + c["out_flange_t"]                    # 250..264 短管上口法兰
    z_pf0 = z_out1
    z_hbf1 = z_pf1 + c["out_flange_t"]                    # 264..278 锥斗下口法兰
    z_hbf0 = z_pf1
    z_hop0 = z_hbf1                                       # 278 锥斗下口
    hop_h = z_hop1 - z_hop0
    hop_angle = math.degrees(math.atan2(hop_h, c["hopper_top_r"] - c["hopper_outlet_r"]))
    if c["n_legs"] < 3:
        raise ValueError("支腿数过少")
    leg_angles = [2 * math.pi * i / c["n_legs"] for i in range(c["n_legs"])]
    # 环箍（避开环梁段，自筒身底以上均布）
    hoop_zs = []
    for k in range(1, c["hoop_count"] + 1):
        hoop_zs.append(z_cyl0 + cyl_h * k / (c["hoop_count"] + 1))
    # 外爬梯
    ladder_x = R + c["ladder_x_off"]
    ladder_z0 = c["ladder_z0"]
    ladder_z1 = z_roof0 + c["ladder_top_above_eave"]
    ladder_len = ladder_z1 - ladder_z0
    rung_half = c["ladder_half_w"] - c["ladder_rail"] / 2.0
    rung_zs = []
    z = ladder_z0 + c["rung_start_off"]
    while z < ladder_z1 - 120.0:
        rung_zs.append(z)
        z += c["rung_pitch"]
    # 检修门（−X）
    door_z0, door_z1 = c["door_z0"], c["door_z1"]
    # 护栏
    guard_r = r_crest - c["guard_r_off"]                  # 立柱中心 2468
    guard_half = c["guard_section"] / 2.0
    guard_ring_r = guard_r + guard_half + c["guard_bar_thick"] / 2.0   # 2490 环杆中心
    roof_slope = c["roof_height"] / (r_crest - c["cap_radius"])
    guard_post_z0 = z_roof0 + (r_crest - (guard_r - guard_half)) * roof_slope  # 立柱内缘处屋面
    gate_rad = math.radians(c["guard_gate_half_deg"])
    guard_post_angles = [2 * math.pi * (k + 0.5) / c["guard_post_count"]
                         for k in range(c["guard_post_count"])]
    # 顶盖爬梯
    rls = c["roof_ladder_r_start"]
    rle = c["roof_ladder_r_end"]
    roof_rung_rs = _roof_rung_positions(c, r_crest)
    # 斜撑 / 横撑（柱间支撑 V2.9）：跨内两腿安装面之间的水平净距与斜撑升高
    n = c["n_legs"]
    rl = c["leg_circle_r"]
    _blh = 2.0 * rl * math.sin(math.pi / n) - c["leg_tube"] * math.cos(math.pi / n)
    _bdz = c["brace_z_hi"] - c["brace_z_lo"] - 2.0 * c["brace_diag_off"]
    # 下口法兰螺栓极坐标
    out_polar = [(c["out_bolt_circle_r"], 2 * math.pi * k / c["out_flange_bolts"] + math.pi / c["out_flange_bolts"])
                 for k in range(c["out_flange_bolts"])]
    htf_polar = [(c["hop_top_bolt_circle_r"], 2 * math.pi * k / c["hop_top_bolts"])
                 for k in range(c["hop_top_bolts"])]
    eave_polar = [(c["eave_bolt_circle_r"], 2 * math.pi * k / c["eave_bolts"])
                  for k in range(c["eave_bolts"])]
    c.update({
        "R": R, "z_leg": z_leg, "z_cyl0": z_cyl0, "z_cyl1": z_cyl1, "cyl_h": cyl_h,
        "z_roof0": z_roof0, "z_cap0": z_cap0, "z_cap1": z_cap1,
        "r_crest": r_crest, "r_base": r_base,
        "r_hoop_in": r_hoop_in, "r_hoop_out": r_hoop_out,
        "z_eave0": z_eave0, "z_eave1": z_eave1, "z_eave2": z_roof0,
        "z_ring0": z_ring0, "z_ring1": z_ring1, "z_rbf1": z_rbf1, "z_rtf0": z_rtf0,
        "z_plate0": z_plate0, "leg_z0": leg_z0, "leg_z1": leg_z1,
        "leg_len": leg_z1 - leg_z0,
        "z_htf0": z_htf0, "z_htf1": z_htf1, "z_hop1": z_hop1, "z_hop0": z_hop0,
        "hop_h": hop_h, "hop_angle_deg": hop_angle,
        "hoop_zs": hoop_zs, "z_out0": z_out0, "z_out1": z_out1,
        "z_obf0": z_obf0, "z_obf1": z_obf1, "z_pf0": z_pf0, "z_pf1": z_pf1,
        "z_hbf0": z_hbf0, "z_hbf1": z_hbf1,
        "leg_angles": leg_angles,
        "ladder_x": ladder_x, "ladder_z0": ladder_z0, "ladder_z1": ladder_z1,
        "ladder_len": ladder_len, "rung_half": rung_half, "rung_zs": rung_zs,
        "door_z0": door_z0, "door_z1": door_z1,
        "guard_r": guard_r, "guard_ring_r": guard_ring_r,
        "guard_post_z0": guard_post_z0, "gate_rad": gate_rad,
        "guard_post_angles": guard_post_angles,
        "guard_toe_z": z_roof0 + c["guard_toe_h"],
        "guard_mid_z": z_roof0 + c["guard_mid_h"],
        "guard_top_z": z_roof0 + c["guard_top_h"],
        "roof_ladder_z_start": z_roof0 + (r_crest - rls) * roof_slope,
        "roof_ladder_z_end": z_roof0 + (r_crest - rle) * roof_slope,
        "roof_rung_rs": roof_rung_rs,
        "roof_slope": roof_slope,
        "out_bolts_polar": out_polar,
        "htf_bolts_polar": htf_polar,
        "eave_bolts_polar": eave_polar,
        "brace_bay_clear": _blh,
        "brace_tie_len": _blh - 2 * c["brace_gap"],
        "brace_diag_dz": _bdz,
        "brace_diag_len": math.hypot(_blh, _bdz) - 2 * c["brace_gap"],
        "brace_diag_deg": math.degrees(math.atan2(_bdz, _blh)),
        "capacity_m3": math.pi * (R / 1000.0) ** 2 * (cyl_h / 1000.0)
                       + math.pi * (c["hopper_top_r"] / 1000.0) ** 2 * (hop_h / 1000.0) / 3.0,
    })
    return c


def _inward_normal(z_bot, r_bot, z_top, r_top, t):
    """(z,r) 平面斜壁指向筒内（r 减小）的单位法向 × t。"""
    dz, dr = z_top - z_bot, r_top - r_bot
    L = math.hypot(dz, dr)
    return dr / L * t, -dz / L * t


def cone_shell_profile(z_bot, r_bot, z_top, r_top, t):
    """单段锥壳截面（单一闭合 4 点轮廓，Right Plane 坐标 (u=-z, v=r)）。"""
    nz, nr = _inward_normal(z_bot, r_bot, z_top, r_top, t)
    return [(-z_bot, r_bot), (-z_top, r_top),
            (-(z_top + nz), r_top + nr), (-(z_bot + nz), r_bot + nr)]


def roof_shell_profile(c, t=None):
    """伞形仓顶 + 顶帽一体薄壳（单一闭合 6 点轮廓）：外折线自檐口 (z_roof0, r_crest) 起。"""
    t = c["sheet_t"] if t is None else t
    P = [(c["z_roof0"], c["r_crest"]), (c["z_cap0"], c["cap_radius"]), (c["z_cap1"], 25.0)]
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
    """筒身波纹薄壁整圈闭合截面（外圈锯齿波 + 内圈等距回退）。"""
    A = 2 * c["corr_amp"]
    R0 = c["r_base"]
    t = c["sheet_t"]
    N = c["corr_waves"]
    total = N * n_seg_per_wave
    outer, inner = [], []
    for i in range(total):
        th = 2 * math.pi * i / total
        r = R0 + A * (1.0 + math.cos(N * th)) / 2.0
        outer.append((r * math.cos(th), r * math.sin(th)))
    for i in range(total - 1, -1, -1):
        th = 2 * math.pi * i / total
        r = R0 + A * (1.0 + math.cos(N * th)) / 2.0 - t
        inner.append((r * math.cos(th), r * math.sin(th)))
    return outer + inner


def corrugated_arc_points(c, k0, k1, n_seg_per_wave=2):
    """筒身波纹弧段薄壁截面：在 N*n_seg_per_wave 网格上从 k0 到 k1（含端点），角度绝对。"""
    A = 2 * c["corr_amp"]
    R0 = c["r_base"]
    t = c["sheet_t"]
    N = c["corr_waves"]
    total = N * n_seg_per_wave

    def r_at(k):
        th = 2 * math.pi * k / total
        return R0 + A * (1.0 + math.cos(N * th)) / 2.0, th

    outer, inner = [], []
    for k in range(k0, k1 + 1):
        r, th = r_at(k)
        outer.append((r * math.cos(th), r * math.sin(th)))
    for k in range(k1, k0 - 1, -1):
        r, th = r_at(k)
        inner.append(((r - t) * math.cos(th), (r - t) * math.sin(th)))
    return outer + inner


def _sector_blank(slant, r_big, r_small):
    """正圆锥台展开扇形环：返回 (R_out, R_in, 展开角°)。"""
    if r_big <= r_small:
        return 0.0, 0.0, 0.0
    R_out = slant * r_big / (r_big - r_small)
    R_in = slant * r_small / (r_big - r_small)
    ang = 360.0 * (r_big - r_small) / slant
    return R_out, R_in, ang


def cut_list(c):
    """构件下料清单（按件型汇总，尺寸 mm，数量，附注）。"""
    rows = []
    r_neutral = c["r_base"] + c["corr_amp"] - c["sheet_t"] / 2.0
    seg = (2 * math.pi * r_neutral) / (c["corr_waves"] * 2)
    wave_len = 2 * math.sqrt(seg ** 2 + (2 * c["corr_amp"]) ** 2) * c["corr_waves"]
    rows.append(("波纹筒身板", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "展开长%.0f×高%.0f" % (wave_len, c["cyl_h"]), 1, "mm",
                 "96 波 峰φ%.0f/谷φ%.0f 壁%.0f；分 24 片弧板环拼（竖向搭接自攻钉）；中段 %s 切 4 波门洞" % (
                     2 * c["r_crest"], 2 * c["r_base"], c["sheet_t"], "z%.0f..%.0f" % (c["door_z0"], c["door_z1"]))))
    hoop_len = 2 * math.pi * (c["r_hoop_in"] + c["hoop_t"] / 2.0)
    rows.append(("环向加强箍", "热镀锌扁钢 −%.0f×%.0f" % (c["hoop_h"], c["hoop_t"]),
                 "展开长%.0f" % hoop_len, c["hoop_count"], "mm",
                 "内缘贴波峰 r%.0f，外缘 r%.0f（外径 φ%.0f）；标高 %s" % (
                     c["r_hoop_in"], c["r_hoop_out"], 2 * c["r_hoop_out"],
                     "/".join("%.0f" % z for z in c["hoop_zs"]))))
    r_top, r_bot = c["hopper_top_r"], c["hopper_outlet_r"]
    slant = math.hypot(c["hop_h"], r_top - r_bot)
    R_out, R_in, ang = _sector_blank(slant, r_top, r_bot)
    rows.append(("下锥斗板", "Q235B钢板 t=%.0f" % c["hopper_t"],
                 "扇形环 R%.1f / r%.1f / 展开角%.1f°（素线长%.1f）" % (R_out, R_in, ang, slant),
                 1, "mm", "上口φ%.0f z%.0f 下口φ%.0f z%.0f 锥角%.1f°" % (
                     2 * r_top, c["z_hop1"], 2 * r_bot, c["z_hop0"], c["hop_angle_deg"])))
    rows.append(("出料口短管", "Q235B钢板 t=%.0f" % c["hopper_t"],
                 "φ%.0f×高%.0f 卷圆" % (2 * c["hopper_outlet_r"], c["z_out1"] - c["z_out0"]),
                 1, "mm", "内径φ%.0f，z%.0f..%.0f，上下口各法兰 8×M16" % (
                     2 * (c["hopper_outlet_r"] - c["hopper_t"]), c["z_out0"], c["z_out1"])))
    rs1, rs2 = c["r_crest"], c["cap_radius"]
    slant1 = math.hypot(c["roof_height"], rs1 - rs2)
    R_out1, R_in1, ang1 = _sector_blank(slant1, rs1, rs2)
    rows.append(("伞形仓顶板", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "扇形环 R%.0f / r%.0f / 展开角%.1f°（素线长%.0f）" % (R_out1, R_in1, ang1, slant1),
                 1, "mm", "底口φ%.0f z%.0f 顶口φ%.0f 锥高%.0f" % (2 * rs1, c["z_roof0"], 2 * rs2, c["roof_height"])))
    slant2 = math.hypot(c["cap_height"], rs2 - 25.0)
    R_out2, R_in2, ang2 = _sector_blank(slant2, rs2, 25.0)
    rows.append(("顶帽", "热镀锌钢板 t=%.0f" % c["sheet_t"],
                 "扇形环 R%.1f / r%.1f / 展开角%.1f°（素线长%.1f）" % (R_out2, R_in2, ang2, slant2),
                 1, "mm", "底口φ%.0f 顶口φ50 高%.0f" % (2 * rs2, c["cap_height"])))
    rows.append(("方管支腿", "Q235B方管 □%.0f×%.0f×%.0f" % (c["leg_tube"], c["leg_tube"], c["leg_wall"]),
                 "长%.0f" % c["leg_len"], c["n_legs"], "mm",
                 "中心圆φ%.0f 均布 8×45°，径向放置；z%.0f..%.0f" % (2 * c["leg_circle_r"], c["leg_z0"], c["leg_z1"])))
    rows.append(("底脚板", "Q235B钢板 t=%.0f" % c["base_plate_t"],
                 "%.0f×%.0f，4×φ%.0f 孔 ±%.0f" % (c["base_plate"], c["base_plate"], c["base_bolt_hole_d"], c["base_bolt_inset"]),
                 c["n_legs"], "mm", "z0..%.0f，随支腿径向旋转，M16 地脚锚栓" % c["base_plate_t"]))
    rows.append(("支腿顶连接板", "Q235B钢板 t=%.0f" % c["leg_top_t"],
                 "%.0f×%.0f，4×φ%.0f 孔 ±%.0f" % (c["leg_top_plate"], c["leg_top_plate"], c["base_bolt_hole_d"], c["leg_top_bolt_inset"]),
                 c["n_legs"], "mm", "z%.0f..%.0f，上接环梁下翼缘 4×M16" % (c["z_plate0"], c["z_ring0"])))
    rows.append(("环梁下翼缘环", "Q235B钢板 t=%.0f" % c["ring_bot_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，32×φ%.0f 孔" % (2 * c["ring_out_r"], 2 * c["ring_bot_in_r"], c["ring_bot_flange_t"], c["base_bolt_hole_d"]),
                 1, "mm", "z%.0f..%.0f，支腿顶板螺栓孔按 8 腿位置配钻" % (c["z_ring0"], c["z_rbf1"])))
    rows.append(("环梁腹板环", "Q235B钢板 t=%.0f" % c["ring_web_t"],
                 "φ%.0f/φ%.0f×%.0f" % (2 * (c["ring_web_r"] + c["ring_web_t"]), 2 * c["ring_web_r"], c["z_rtf0"] - c["z_rbf1"]),
                 1, "mm", "z%.0f..%.0f" % (c["z_rbf1"], c["z_rtf0"])))
    rows.append(("环梁上翼缘环", "Q235B钢板 t=%.0f" % c["ring_top_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，48×φ%.0f 孔 @φ%.0f" % (2 * c["ring_out_r"], 2 * c["ring_top_in_r"], c["ring_top_flange_t"], c["base_bolt_hole_d"], 2 * c["hop_top_bolt_circle_r"]),
                 1, "mm", "z%.0f..%.0f，托筒身底缘并承接锥斗上口法兰" % (c["z_rtf0"], c["z_ring1"])))
    rows.append(("横撑（水平系杆）", "Q235B方管 □%.0f×%.0f×%.0f" % (c["brace_tube"], c["brace_tube"], c["brace_wall"]),
                 "长%.0f" % c["brace_tie_len"], c["n_legs"] * 2, "mm",
                 "每跨上/下两道 z%.0f / z%.0f，端面平切距腿面 %.0f，套节点板 2×M16×110" % (
                     c["brace_z_lo"], c["brace_z_hi"], c["brace_gap"])))
    rows.append(("斜撑", "Q235B方管 □%.0f×%.0f×%.0f" % (c["brace_tube"], c["brace_tube"], c["brace_wall"]),
                 "长%.0f" % c["brace_diag_len"], c["n_legs"], "mm",
                 "每跨 1 根，z%.0f→%.0f，坡度 %.2f°，端面垂直杆轴平切，套节点板 2×M16×110" % (
                     c["brace_z_lo"] + c["brace_diag_off"], c["brace_z_hi"] - c["brace_diag_off"], c["brace_diag_deg"])))
    rows.append(("支撑节点板（横撑节点）", "Q235B钢板 t=%.0f" % c["brace_gusset_t"],
                 "%.0f×%.0f，2×φ%.0f 孔（距腿面 %.0f/%.0f）" % (
                     2 * c["brace_gusset_hh"], c["brace_gusset_end"], c["brace_bolt_d"], c["brace_bolt_d1"], c["brace_bolt_d2"]),
                 c["n_legs"] * 2, "mm", "竖板置于跨竖向平面，贴腿面起向跨内伸，焊于支腿（hf6）；2×φ18 通孔已建实体"))
    rows.append(("支撑节点板（横撑+斜撑共用）", "Q235B钢板 t=%.0f" % c["brace_gusset_t"],
                 "五边形 外包 %.0f×%.0f，4×φ%.0f 孔" % (
                     c["brace_gusset_end"] + c["brace_gusset_hh"] * math.sin(math.atan2(c["brace_diag_dz"], c["brace_bay_clear"])),
                     c["brace_diag_off"] + c["brace_gusset_hh"] * (1 + math.cos(math.atan2(c["brace_diag_dz"], c["brace_bay_clear"]))),
                     c["brace_bolt_d"]),
                 c["n_legs"] * 2, "mm", "横撑臂（沿跨水平）+ 斜撑臂（坡度 %.2f°）整体下料，焊于支腿（hf6）；4×φ18 通孔已建实体" % c["brace_diag_deg"]))
    rows.append(("顶部护栏环杆", "Q235B扁钢 −%.0f×%.0f" % (c["guard_bar_h"], c["guard_bar_thick"]),
                 "弧形 r%.0f~%.0f，展开长/道 ≈%.0f" % (c["guard_ring_r"] - c["guard_bar_thick"] / 2.0, c["guard_ring_r"] + c["guard_bar_thick"] / 2.0,
                                               2 * math.pi * c["guard_ring_r"] * (1 - c["guard_gate_half_deg"] / 180.0)),
                 3, "mm", "下/中/上 z%.0f / %.0f / %.0f，+X 留 %.0f° 门洞" % (
                     c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"], 2 * c["guard_gate_half_deg"])))
    rows.append(("护栏立柱", "Q235B方管 □%.0f×%.0f×%.0f" % (c["guard_section"], c["guard_section"], c["guard_wall"]),
                 "长%.0f" % (c["guard_top_z"] + c["guard_bar_h"] / 2.0 - c["guard_post_z0"]),
                 c["guard_post_count"], "mm", "站于屋面 r%.0f，底与伞顶板焊接，立柱与环杆外侧相焊" % c["guard_r"]))
    rows.append(("顶盖爬梯", "热镀锌扁钢 −40×12 ×2 + □20×20 踏棍 ×%d" % len(c["roof_rung_rs"]),
                 "斜梁长%.0f，踏棍长400" % math.hypot(c["roof_ladder_r_start"] - c["roof_ladder_r_end"],
                                              c["roof_ladder_z_end"] - c["roof_ladder_z_start"]),
                 1, "副", "沿 +X 坡面 r%.0f→r%.0f（穿护栏门洞），踏棍间距300" % (c["roof_ladder_r_start"], c["roof_ladder_r_end"])))
    rows.append(("外爬梯", "□40×40×3 竖杆 ×2 + □20×20 踏棍 ×%d" % len(c["rung_zs"]),
                 "竖杆长%.0f，踏棍长%.0f" % (c["ladder_len"], 2 * c["rung_half"]),
                 1, "副", "+X 侧 x=%.0f，z%.0f..%.0f（高出檐口 1000），踏棍间距320" % (c["ladder_x"], c["ladder_z0"], c["ladder_z1"])))
    rows.append(("爬梯支架", "Q235B钢板 t=10", "120×40×10", len(c["ladder_bracket_zs"]) * 2, "块",
                 "焊于筒身波峰与竖杆内侧，标高 %s" % "/".join("%.0f" % z for z in c["ladder_bracket_zs"])))
    rows.append(("检修门框", "Q235B钢板 t=%.0f" % c["door_frame_t"],
                 "%.0f×%.0f 洞口 %.0f×%.0f" % (2 * c["door_half_w"] + 2 * c["door_frame_w"], c["door_z1"] - c["door_z0"] + 2 * c["door_frame_w"],
                                        2 * c["door_half_w"], c["door_z1"] - c["door_z0"]),
                 1, "件", "−X 侧，封筒身 4 波洞口，外贴波峰 r%.0f" % c["R"]))
    rows.append(("检修门板", "Q235B钢板 t=%.0f" % c["door_t"],
                 "%.0f×%.0f" % (2 * c["door_half_w"] + 30, c["door_z1"] - c["door_z0"] + 20),
                 1, "扇", "外挂门框，2 铰链 + 门锁"))
    rows.append(("檐口下法兰环", "Q235B钢板 t=%.0f" % c["eave_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，48×φ18 孔 @φ%.0f" % (2 * c["eave_flange_out_r"], 2 * c["eave_flange_in_r"], c["eave_flange_t"], 2 * c["eave_bolt_circle_r"]),
                 1, "圈", "焊于筒身顶缘 z%.0f..%.0f" % (c["z_eave0"], c["z_eave1"])))
    rows.append(("檐口上法兰环", "Q235B钢板 t=%.0f" % c["eave_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，48×φ18 孔 @φ%.0f" % (2 * c["eave_flange_out_r"], 2 * c["eave_flange_in_r"], c["eave_flange_t"], 2 * c["eave_bolt_circle_r"]),
                 1, "圈", "焊于伞顶檐口底 z%.0f..%.0f，与其下法兰 48×M16 对夹" % (c["z_eave1"], c["z_eave2"])))
    rows.append(("锥斗上口法兰环", "Q235B钢板 t=%.0f" % c["hop_top_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，48×φ18 孔 @φ%.0f" % (2 * c["hop_top_flange_out_r"], 2 * c["hopper_top_r"], c["hop_top_flange_t"], 2 * c["hop_top_bolt_circle_r"]),
                 1, "圈", "z%.0f..%.0f，上贴环梁上翼缘底，48×M16 由下向上" % (c["z_htf0"], c["z_htf1"])))
    rows.append(("锥斗下口法兰环", "Q235B钢板 t=%.0f" % c["out_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，8×φ18 孔 @φ%.0f" % (2 * c["out_flange_out_r"], 2 * c["out_flange_in_r"], c["out_flange_t"], 2 * c["out_bolt_circle_r"]),
                 1, "圈", "z%.0f..%.0f，与短管上口法兰对夹 8×M16" % (c["z_hbf0"], c["z_hbf1"])))
    rows.append(("短管上口法兰环", "Q235B钢板 t=%.0f" % c["out_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，8×φ18 孔 @φ%.0f" % (2 * c["out_flange_out_r"], 2 * c["out_flange_in_r"], c["out_flange_t"], 2 * c["out_bolt_circle_r"]),
                 1, "圈", "z%.0f..%.0f，焊于短管上口" % (c["z_pf0"], c["z_pf1"])))
    rows.append(("短管下口法兰环", "Q235B钢板 t=%.0f" % c["out_flange_t"],
                 "φ%.0f/φ%.0f×%.0f，8×φ18 孔 @φ%.0f" % (2 * c["out_flange_out_r"], 2 * c["out_flange_in_r"], c["out_flange_t"], 2 * c["out_bolt_circle_r"]),
                 1, "圈", "z%.0f..%.0f，出料端 8×M16" % (c["z_obf0"], c["z_obf1"])))
    rows.append(("环箍搭接板", "热镀锌钢板 t=%.0f" % c["hoop_splice_t"],
                 "%.0f×%.0f，2×φ18 孔 间距%.0f" % (c["hoop_splice_w"], c["hoop_splice_h"], c["hoop_splice_pitch"]),
                 c["hoop_count"] * 2, "块", "±X 侧贴环箍外缘 r%.0f，2×M16 拧入环箍" % c["R"]))
    return rows


def cut_list_markdown(c):
    rows = cut_list(c)
    s = ["| 构件 | 材质规格 | 下料尺寸(mm) | 数量 | 备注 |",
         "|---|---|---|---:|---|"]
    for name, mat, size, qty, unit, note in rows:
        s.append("| %s | %s | %s | %s%s | %s |" % (name, mat, size, qty, unit if unit != "mm" else "", note))
    return "\n".join(s)


def _hull2d(pts):
    """二维点集凸包（Andrew monotone chain），逆时针，无重复末点。"""
    P = sorted(set((round(x, 6), round(y, 6)) for x, y in pts))
    if len(P) <= 2:
        return P

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo = []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 1e-9:
            lo.pop()
        lo.append(p)
    up = []
    for p in reversed(P):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 1e-9:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def _clip_s_ge0(poly):
    """Sutherland-Hodgman：保留局部坐标 s>=0 半平面（节点板贴腿面）。"""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ia, ib = a[0] >= -1e-9, b[0] >= -1e-9
        if ia:
            out.append(a)
        if ia != ib:
            t = a[0] / (a[0] - b[0])
            out.append((0.0, a[1] + t * (b[1] - a[1])))
    return out


def _poly_area(poly):
    s = 0.0
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        s += a[0] * b[1] - a[1] * b[0]
    return 0.5 * s


def hole_poly(c):
    """V3.0 节点板 φ18 孔的多边形近似参数：(边数 n, 外接圆半径 R, 单孔面积 mm²)。
    正 n 边形内切圆半径 = 孔径/2，即对边距 = brace_bolt_d（对边 18.0），面积略大于 πr²（n=36 时 +0.27%）。"""
    n = int(c["brace_hole_sides"])
    r = c["brace_bolt_d"] / 2.0
    R = r / math.cos(math.pi / n)
    area = 0.5 * n * R * R * math.sin(2.0 * math.pi / n)
    return n, R, area


def hole_loop(s0, y0, c):
    """节点板孔回路顶点（局部 (s,y) mm，逆时针，n 点）：以锚点 (s0,y0) 为圆心。"""
    n, R, _ = hole_poly(c)
    return [(s0 + R * math.cos(2.0 * math.pi * i / n), y0 + R * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def brace_layout(c):
    """柱间支撑布置（纯几何，V2.9 按市场同类产品做法；V3.0 节点板带真实 φ18 通孔）。

    每跨（相邻两腿之间）：
    - 横撑（水平系杆）2 道：下 z=brace_z_lo、上 z=brace_z_hi，轴线沿跨弦水平；
    - 斜撑 1 根：由第 i 腿下节点升至第 i+1 腿上节点（绕环同向，坡度≈35.9°）；
    - 节点板 4 块/跨（共 8x4=32 块）：竖板置于跨竖向平面，自腿面 s=0 向跨内伸出；
      纯横撑节点为 160x160 矩形；与斜撑共用节点为「横撑臂 + 斜撑臂」凸包（斜撑臂
      在 s=0 处竖向偏移 ±brace_diag_off 起坡，与横撑方管避让不打架）；
    - 杆件方管垂直杆轴平切，端面距腿面留 brace_gap 安装间隙，端部套在节点板上（开槽插板）；
      每端 2 颗 M16 水平穿螺栓（沿跨平面法向），位于沿杆轴 d1/d2 处。
    返回 dict：bays / gussets / members / bolts（坐标全为世界 mm）。
    """
    n = c["n_legs"]
    rl = c["leg_circle_r"]
    half = c["leg_tube"] / 2.0
    gap = c["brace_gap"]
    d1, d2 = c["brace_bolt_d1"], c["brace_bolt_d2"]
    Le = c["brace_gusset_end"]
    hg = c["brace_gusset_hh"]
    off = c["brace_diag_off"]
    zL, zH = c["brace_z_lo"], c["brace_z_hi"]
    bays, gussets, members, bolts = [], [], [], []
    n_hole, R_hole, A_hole = hole_poly(c)
    for i in range(n):
        th0, th1 = c["leg_angles"][i], c["leg_angles"][(i + 1) % n]
        P0 = (rl * math.cos(th0), rl * math.sin(th0))
        P1 = (rl * math.cos(th1), rl * math.sin(th1))
        T0 = (-math.sin(th0), math.cos(th0))
        T1 = (-math.sin(th1), math.cos(th1))
        Q0 = (P0[0] + T0[0] * half, P0[1] + T0[1] * half)
        Q1 = (P1[0] - T1[0] * half, P1[1] - T1[1] * half)
        dx, dy = Q1[0] - Q0[0], Q1[1] - Q0[1]
        Lh = math.hypot(dx, dy)
        uh = (dx / Lh, dy / Lh)
        nb = (-uh[1], uh[0])
        bays.append({"i": i, "Q0": Q0, "Q1": Q1, "uh": uh, "nb": nb, "Lh": Lh})
        r3 = math.hypot(Lh, zH - zL - 2.0 * off)
        cb, sb = Lh / r3, (zH - zL - 2.0 * off) / r3
        for side in (0, 1):
            Q = Q0 if side == 0 else Q1
            us = uh if side == 0 else (-uh[0], -uh[1])
            for lvl, zN in (("lo", zL), ("hi", zH)):
                has_diag = (side == 0 and lvl == "lo") or (side == 1 and lvl == "hi")
                pts = [(0.0, -hg), (Le, -hg), (Le, hg), (0.0, hg)]
                anchors = [(d1, 0.0), (d2, 0.0)]
                if has_diag:
                    sgn = 1.0 if side == 0 else -1.0      # side0 斜撑上升，side1 斜撑下降
                    yc = off if lvl == "lo" else -off     # 斜撑端相对横撑轴线竖向避让
                    sb_l = sb * sgn
                    nb2 = (-sb_l, cb)
                    D0 = (0.0, yc)
                    Fd = (D0[0] + Le * cb, D0[1] + Le * sb_l)
                    pts += [(D0[0] + hg * nb2[0], D0[1] + hg * nb2[1]),
                            (D0[0] - hg * nb2[0], D0[1] - hg * nb2[1]),
                            (Fd[0] + hg * nb2[0], Fd[1] + hg * nb2[1]),
                            (Fd[0] - hg * nb2[0], Fd[1] - hg * nb2[1])]
                    anchors += [(D0[0] + cb * d1, D0[1] + sb_l * d1),
                                (D0[0] + cb * d2, D0[1] + sb_l * d2)]
                    poly = _clip_s_ge0(_hull2d(pts))
                else:
                    poly = pts
                cut = []
                for pt_ in poly:
                    if not cut or abs(pt_[0] - cut[-1][0]) > 1e-6 or abs(pt_[1] - cut[-1][1]) > 1e-6:
                        cut.append(pt_)
                if len(cut) > 1 and abs(cut[0][0] - cut[-1][0]) < 1e-6 and abs(cut[0][1] - cut[-1][1]) < 1e-6:
                    cut.pop()
                poly = cut
                if _poly_area(poly) < 0:
                    poly = list(reversed(poly))
                gussets.append({"bay": i, "side": side, "level": lvl, "diag": has_diag,
                                "Q": Q, "z": zN, "us": us, "nb": nb, "poly": poly,
                                "anchors": anchors, "holes": list(anchors)})
        for lvl, zN in (("lo", zL), ("hi", zH)):
            A = (Q0[0] + uh[0] * gap, Q0[1] + uh[1] * gap, zN)
            B = (Q1[0] - uh[0] * gap, Q1[1] - uh[1] * gap, zN)
            members.append({"bay": i, "kind": "tie", "level": lvl, "A": A, "B": B,
                            "axis": (uh[0], uh[1], 0.0), "nb": nb})
            for endp, sgn in ((Q0, 1.0), (Q1, -1.0)):
                for d in (d1, d2):
                    pt = (endp[0] + uh[0] * d * sgn, endp[1] + uh[1] * d * sgn, zN)
                    bolts.append({"bay": i, "kind": "tie", "level": lvl,
                                  "end": 0 if sgn > 0 else 1, "pt": pt, "n": nb})
        S = (Q0[0], Q0[1], zL + off)
        E = (Q1[0], Q1[1], zH - off)
        dv = (E[0] - S[0], E[1] - S[1], E[2] - S[2])
        L3 = math.sqrt(dv[0] ** 2 + dv[1] ** 2 + dv[2] ** 2)
        u3 = (dv[0] / L3, dv[1] / L3, dv[2] / L3)
        A3 = tuple(S[k] + u3[k] * gap for k in range(3))
        B3 = tuple(E[k] - u3[k] * gap for k in range(3))
        members.append({"bay": i, "kind": "diag", "level": "lo-hi", "A": A3, "B": B3,
                        "axis": u3, "nb": nb})
        for endp, sgn in ((S, 1.0), (E, -1.0)):
            for d in (d1, d2):
                pt = tuple(endp[k] + u3[k] * d * sgn for k in range(3))
                bolts.append({"bay": i, "kind": "diag", "level": "lo-hi",
                              "end": 0 if sgn > 0 else 1, "pt": pt, "n": nb})
    return {"bays": bays, "gussets": gussets, "members": members, "bolts": bolts,
            "hole": {"sides": n_hole, "R": R_hole, "area": A_hole}}


def rotated_poly(cx, cy, half_w, half_h, th):
    """以 (cx,cy) 为中心、局部 X 轴沿 th 方向、半宽/半高 half_w/half_h 的旋转矩形 4 角点。"""
    ex = (math.cos(th), math.sin(th))
    ey = (-math.sin(th), math.cos(th))
    return [(cx + ex[0] * sx * half_w + ey[0] * sy * half_h,
             cy + ex[1] * sx * half_w + ey[1] * sy * half_h)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def rotated_point(cx, cy, lx, ly, th):
    """局部 (lx 径向, ly 切向) 旋转 th 后的世界坐标。"""
    ex = (math.cos(th), math.sin(th))
    ey = (-math.sin(th), math.cos(th))
    return (cx + ex[0] * lx + ey[0] * ly, cy + ex[1] * lx + ey[1] * ly)
