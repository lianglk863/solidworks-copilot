# -*- coding: utf-8 -*-
"""V3.0 文档生成：下料/螺栓/重量清单 Markdown + 工程图 DXF（图框/标题栏/件号/尺寸/中文样式）+ 下料展开图 DXF + 柱间支撑复核计算书。
V3.0 相对 V2.9：节点板 96 个 φ18 通孔已在模型中实建（36 边形近似，对边 18.0）→ 节点板重量扣孔、清单新增孔位表与计算书。"""
import os, sys, math, argparse, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "pipeline"))
import grain_silo as gs
import ezdxf

DENS = 7.85e-6  # kg/mm3


def weight_table(c):
    """按模型真实截面计算各构件组理论重量（kg），与 SolidWorks 实体称重互校。"""
    rows = []

    def add(name, spec, qty, unit_kg, note=""):
        rows.append((name, spec, qty, round(unit_kg, 2), round(qty * unit_kg, 1), note))

    hex_v = (3 * math.sqrt(3) / 2.0) * 14.0 ** 2 * 14.0
    hole_v = math.pi * 9.0 ** 2 * 14.0

    # 1 筒身波纹板（展开中性层按锯齿长）
    r_n = c["r_base"] + c["corr_amp"] - c["sheet_t"] / 2.0
    seg = 2 * math.pi * r_n / (c["corr_waves"] * 2)
    wave_len = 2 * math.sqrt(seg ** 2 + (2 * c["corr_amp"]) ** 2) * c["corr_waves"]
    # 扣除中段 4 波门洞 950 高
    hole_w = wave_len * 4.0 / c["corr_waves"]
    a_shell = wave_len * c["cyl_h"] - hole_w * (c["door_z1"] - c["door_z0"])
    add("波纹筒身板", "热镀锌板 t2", 1, a_shell * c["sheet_t"] * DENS, "96 波，中段开门洞 4 波")

    # 2 环箍
    a_hoop = 2 * math.pi * (c["r_hoop_in"] + c["hoop_t"] / 2.0) * c["hoop_h"] * c["hoop_t"]
    add("环向加强箍", "−60×12", c["hoop_count"], a_hoop * DENS)

    # 3 锥斗
    slant = math.hypot(c["hop_h"], c["hopper_top_r"] - c["hopper_outlet_r"])
    a_cone = math.pi * (c["hopper_top_r"] + c["hopper_outlet_r"]) * slant * c["hopper_t"]
    add("下锥斗", "Q235B t4", 1, a_cone * DENS)

    # 4 出料短管
    r_pm = c["hopper_outlet_r"] - c["hopper_t"] / 2.0
    add("出料短管", "Q235B t4 φ400", 1, 2 * math.pi * r_pm * (c["z_out1"] - c["z_out0"]) * c["hopper_t"] * DENS)

    # 5 伞顶 + 顶帽
    s1 = math.hypot(c["roof_height"], c["r_crest"] - c["cap_radius"])
    s2 = math.hypot(c["cap_height"], c["cap_radius"] - 25.0)
    a_roof = math.pi * (c["r_crest"] + c["cap_radius"]) * s1 * c["sheet_t"]
    a_cap = math.pi * (c["cap_radius"] + 25.0) * s2 * c["sheet_t"]
    add("伞形仓顶+顶帽", "热镀锌板 t2", 1, (a_roof + a_cap) * DENS)

    # 6 支腿
    a_leg = c["leg_tube"] ** 2 - (c["leg_tube"] - 2 * c["leg_wall"]) ** 2
    add("方管支腿", "□150×150×6", c["n_legs"], a_leg * c["leg_len"] * DENS)

    # 7/8 底脚板、顶板
    hole_p = math.pi * (c["base_bolt_hole_d"] / 2.0) ** 2
    add("底脚板", "220×220×12", c["n_legs"], (c["base_plate"] ** 2 - 4 * hole_p) * c["base_plate_t"] * DENS)
    add("支腿顶连接板", "220×220×10", c["n_legs"], (c["leg_top_plate"] ** 2 - 4 * hole_p) * c["leg_top_t"] * DENS)

    # 9 环梁三件
    bolt32 = 32 * hole_p * c["ring_bot_flange_t"]
    bolt48t = 48 * hole_p * c["ring_top_flange_t"]
    a_rbf = math.pi * (c["ring_out_r"] ** 2 - c["ring_bot_in_r"] ** 2) * c["ring_bot_flange_t"] - bolt32
    a_rtf = math.pi * (c["ring_out_r"] ** 2 - c["ring_top_in_r"] ** 2) * c["ring_top_flange_t"] - bolt48t
    a_rw = math.pi * ((c["ring_web_r"] + c["ring_web_t"]) ** 2 - c["ring_web_r"] ** 2) * (c["z_rtf0"] - c["z_rbf1"])
    add("环梁（下翼缘+腹板+上翼缘）", "φ5000 空心环箱 h206", 1, (a_rbf + a_rtf + a_rw) * DENS,
        "较 V2.7 实心环 5.21t 减 3.6t")

    # 10 柱间支撑 V3.0（横撑 16 + 斜撑 8 = □80×80×4 共 24 根；节点板 32 块带 96 个 φ18 通孔；M16×110 穿螺栓 96 套）
    lay = gs.brace_layout(c)
    a_br = c["brace_tube"] ** 2 - (c["brace_tube"] - 2 * c["brace_wall"]) ** 2
    add("横撑（水平系杆）", "□80×80×4", c["n_legs"] * 2, a_br * c["brace_tie_len"] * DENS,
        "每跨上/下两道 z%.0f、z%.0f" % (c["brace_z_lo"], c["brace_z_hi"]))
    add("斜撑", "□80×80×4 坡度 %.2f°" % c["brace_diag_deg"], c["n_legs"], a_br * c["brace_diag_len"] * DENS,
        "每跨 1 根，z%.0f→%.0f" % (c["brace_z_lo"] + c["brace_diag_off"], c["brace_z_hi"] - c["brace_diag_off"]))

    def _pa(poly):
        return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                       for i in range(len(poly)))) / 2.0
    gp_list = [_pa(g["poly"]) for g in lay["gussets"] if not g["diag"]]
    gd_list = [_pa(g["poly"]) for g in lay["gussets"] if g["diag"]]
    n_h, R_h, a_hole = gs.hole_poly(c)          # V3.0：φ18 孔 36 边形近似（对边 18.0）
    a_gp = sum(gp_list) / len(gp_list) - 2.0 * a_hole   # 单块净面积 mm²（矩形 160×160 − 2×φ18 孔）
    a_gd = sum(gd_list) / len(gd_list) - 4.0 * a_hole   # 单块净面积 mm²（五边形 − 4×φ18 孔）
    add("支撑节点板（横撑节点）", "160×160×12（−2×φ18 孔）", 16, a_gp * c["brace_gusset_t"] * DENS, "V3.0 孔已建实体")
    add("支撑节点板（横撑+斜撑共用）", "五边形 176.5×323.7×12（−4×φ18 孔）", 16, a_gd * c["brace_gusset_t"] * DENS, "V3.0 孔已建实体")

    # 11 檐口法兰
    he = math.pi * (c["eave_flange_out_r"] ** 2 - c["eave_flange_in_r"] ** 2) * c["eave_flange_t"] - c["eave_bolts"] * hole_p * c["eave_flange_t"]
    add("檐口法兰（上下两片）", "φ5000/φ4760×14", 2, he * DENS)

    # 12 锥斗上口法兰
    hh = math.pi * (c["hop_top_flange_out_r"] ** 2 - c["hopper_top_r"] ** 2) * c["hop_top_flange_t"] - c["hop_top_bolts"] * hole_p * c["hop_top_flange_t"]
    add("锥斗上口法兰", "φ4480/φ3900×14", 1, hh * DENS)

    # 13 出料口三片法兰
    ho = math.pi * (c["out_flange_out_r"] ** 2 - c["out_flange_in_r"] ** 2) * c["out_flange_t"] - c["out_flange_bolts"] * hole_p * c["out_flange_t"]
    add("出料口法兰（3 片）", "φ680/φ392×14", 3, ho * DENS)

    # 14 环箍搭接板
    add("环箍搭接板", "160×140×8", c["hoop_count"] * 2,
        (c["hoop_splice_w"] * c["hoop_splice_h"] - 2 * hole_p) * c["hoop_splice_t"] * DENS)

    # 15 护栏
    gdeg = c["guard_gate_half_deg"]
    arc = 2 * math.pi * c["guard_ring_r"] * (1 - gdeg / 180.0)
    add("护栏环杆", "−40×4 弧形 3 道", 3, arc * c["guard_bar_thick"] * c["guard_bar_h"] * DENS)
    a_post = c["guard_section"] ** 2 - (c["guard_section"] - 2 * c["guard_wall"]) ** 2
    add("护栏立柱", "□40×40×3", c["guard_post_count"],
        a_post * (c["guard_top_z"] + c["guard_bar_h"] / 2.0 - c["guard_post_z0"]) * DENS)

    # 16 顶盖爬梯
    s_rl = math.hypot(c["roof_ladder_r_start"] - c["roof_ladder_r_end"],
                      c["roof_ladder_z_end"] - c["roof_ladder_z_start"])
    add("顶盖爬梯斜梁", "−40×12", 2, s_rl * c["roof_ladder_w"] * c["roof_ladder_t"] * DENS)
    add("顶盖爬梯踏棍", "□20×20 L400", len(c["roof_rung_rs"]),
        c["roof_rung_len"] * c["roof_rung_section"] ** 2 * DENS)

    # 17 外爬梯
    a_rail = c["ladder_rail"] ** 2 - (c["ladder_rail"] - 2 * c["ladder_rail_wall"]) ** 2
    add("外爬梯竖杆", "□40×40×3", 2, a_rail * c["ladder_len"] * DENS)
    add("外爬梯踏棍", "□20×20 L400（穿入竖杆内腔）", len(c["rung_zs"]),
        c["rung_depth"] * c["rung_t"] * (2 * c["rung_half"]) * DENS)
    add("爬梯支架", "120×40×10", len(c["ladder_bracket_zs"]) * 2, 120 * 40 * 10 * DENS)

    # 18 检修门
    fr = ((2 * c["door_half_w"] + 2 * c["door_frame_w"]) * (c["door_z1"] - c["door_z0"] + 2 * c["door_frame_w"])
          - (2 * c["door_half_w"]) * (c["door_z1"] - c["door_z0"])) * c["door_frame_t"]
    add("检修门框", "760×1070×12 带洞", 1, fr * DENS)
    add("检修门板", "670×970×30", 1, (2 * c["door_half_w"] + 30) * (c["door_z1"] - c["door_z0"] + 20) * c["door_t"] * DENS)
    add("门铰链（页板+销轴）", "2 组", 2,
        ((c["hinge_w"] + 20) * c["hinge_h"] * 8 + (c["hinge_w"] + 5) * c["hinge_h"] * 8
         + math.pi * 11.0 ** 2 * c["hinge_h"]) * DENS)
    add("门锁盒", "80×80×32", 1, c["lock_w"] * c["lock_h"] * c["lock_t"] * DENS)

    # 19 螺栓六角头/螺母（模型内全部六角实体：旧 408 − 旧斜撑 64 + 支撑 96 套×2 = 536）
    n_hex = 344 + 2 * len(gs.brace_layout(c)["bolts"])
    add("M16 六角头/螺母（实体）", "M16 4.8级", n_hex, hex_v * DENS, "296 套（柱间支撑 96 套按头+螺母全画）")
    total = sum(r[4] for r in rows)
    return rows, round(total, 1)


def bolt_table(c):
    return [
        ("底脚板–基础（地脚锚栓）", "M16×45", 4, 8, 32, "板面 1 螺母外露，杆埋基础"),
        ("支腿顶板–环梁下翼缘", "M16×45", 4, 8, 32, "头在板下，螺母在环梁空腔内"),
        ("柱间支撑端–节点板（插板穿螺栓）", "M16×110", 2, 48, 96, "横撑/斜撑每端 2 颗，穿节点板+方管两侧壁，头/螺母外露"),
        ("檐口法兰（上下片对夹）", "M16×55", 48, 1, 48, "头在上片顶、螺母在下片底"),
        ("环箍搭接板–环箍", "M16×30", 2, 12, 24, "六角头外露，拧入 12 厚环箍"),
        ("锥斗上口法兰–环梁上翼缘", "M16×55", 48, 1, 48, "头在法兰下、螺母在环梁顶"),
        ("锥斗下口–短管上口（对夹）", "M16×65", 8, 1, 8, "头在短管法兰下、螺母在锥斗法兰上"),
        ("短管下口法兰（出料端）", "M16×45", 8, 1, 8, "头在下、螺母在上"),
    ]


def _dist_poly(px, py, poly):
    """点到多边形边界最小距离（mm），用于孔边距核算。"""
    def dseg(ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
        return math.hypot(px - (ax + t * dx), py - (ay + t * dy))
    return min(dseg(poly[i][0], poly[i][1], poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]) for i in range(len(poly)))


def gen_md(c, sw_mass):
    rows, wsum = weight_table(c)
    L = []
    L.append("# 装配式镀锌波纹钢板锥底粮仓（螺栓可拆装版 V3.0）下料 / 螺栓 / 重量清单\n")
    L.append("主参数：φ5000 × H30000，支腿支承高 2000（环梁底 1784），8 根 □150×150×6 支腿径向布置；材质 Q235B 热镀锌（锌层 275 g/m²）。\n")
    L.append("- 容积：%.1f m³（筒身 %.0f + 锥斗）" % (c["capacity_m3"], c["cyl_h"]))
    L.append("- SolidWorks 实体称重（Q235B，7.85 g/cm³，含连接板/法兰/六角头实体）：**%.3f kg**" % sw_mass)
    L.append("- 理论下料汇总（同口径，含 536 个六角实体）：**%.1f kg**，与实体称重差 %.2f%%" % (wsum, (wsum - sw_mass) / sw_mass * 100))
    L.append("- 参考价重量（不含镀锌层 ~2.5%%、焊缝、垫圈）：净重 %.2f t，镀锌后约 %.2f t" % (sw_mass / 1000.0, sw_mass * 1.025 / 1000.0))
    L.append("- V3.0：32 块节点板按定位实建 **96 个 φ18 通孔**（36 边形近似，对边 18.0，孔壁随板一次加厚）；实体总数仍 864，扣孔材料 ≈ 2.31 kg\n")
    L.append("## 一、重量核算（按真实截面，V3.0 口径）\n")
    L.append("| 构件 | 规格 | 数量 | 单重 kg | 合计 kg | 备注 |")
    L.append("|---|---|---:|---:|---:|---|")
    for name, spec, qty, unit, tot, note in rows:
        L.append("| %s | %s | %s | %.2f | %.1f | %s |" % (name, spec, qty, unit, tot, note))
    L.append("| **合计** | | | | **%.1f** | 与 SW 实体 %.3f kg 互校 |\n" % (wsum, sw_mass))
    L.append("> 口径说明：V2.9 起全部构件按真实截面计（环梁空心环箱、护栏 −40×4 扁钢、空心方管）；柱间支撑为市场通用"
             "「上/下横撑 + 单斜撑 + 插板式节点板 + 穿螺栓」（横撑 16 根 + 斜撑 8 根 + 节点板 32 块 + 96 套 M16×110）；"
             "V3.0 节点板 96 个 φ18 通孔按实体建出并扣重（2.31 kg）。净重 **%.2f t**，可用于报价与吊装估算。\n" % (sw_mass / 1000.0))
    # 下料
    L.append("## 二、构件下料表（%d 项）\n" % len(gs.cut_list(c)))
    L.append(gs.cut_list_markdown(c))
    L.append("")
    # 螺栓
    bt = bolt_table(c)
    L.append("## 三、螺栓清单（全部 M16 4.8 级热镀锌，孔 φ18，共 296 套）\n")
    L.append("| 部位 | 规格 | 每处 | 处数 | 套数 | 说明 |")
    L.append("|---|---|---:|---:|---:|---|")
    tot = 0
    for name, spec, per, n, cnt, note in bt:
        tot += cnt
        L.append("| %s | %s | %d | %d | %d | %s |" % (name, spec, per, n, cnt, note))
    L.append("| **合计** | | | | **%d** | 模型内共 536 个六角头/螺母实体（支撑 96 套每套头+螺母 2 个全画） |\n" % tot)
    L.append("## 四、拆装顺序（全部螺栓连接，可整体拆装转移）\n")
    L.append("1. 拆顶盖爬梯（2 铰支/焊接（工厂预制））与护栏立柱根部件 → 2. 松开檐口法兰 48 套 M16（上片随伞顶、下片留筒身），吊下伞顶+顶帽 → "
             "3. 拆 6 道环箍搭接板 24 套 M16，逐圈卸环箍 → 4. 拆检修门铰链销轴、外爬梯支架 → "
             "5. 拆柱间支撑端部穿螺栓 96 套 M16×110，取下横撑 16 根 + 斜撑 8 根（节点板随支腿，车间焊接） → 6. 拆支腿顶板 32 套 M16 与底脚 32 套地脚螺母，分片吊走 8 根支腿 → "
             "7. 拆锥斗下口/短管上口对夹 8 套 M16，取下短管；拆短管下口法兰 8 套；拆锥斗上口法兰 48 套 M16，分片吊下锥斗 → "
             "8. 筒身波纹板按 24 片竖向搭接缝松开自攻钉分片拆下（工厂冲孔）。\n")
    L.append("安装逆序；M16 4.8 级拧紧扭矩 100–120 N·m（无润滑），法兰对夹面加 3 mm 氯丁橡胶密封垫。\n")
    # V2.9 支撑整改对照（市场对标）
    L.append("## 五、V2.9 柱间支撑整改对照（市场对标）\n")
    L.append("| 市场同类产品做法（检索来源） | V2.9 落地 |")
    L.append("|---|---|")
    lay_ = gs.brace_layout(c)
    for a, b_ in [
        ("江苏国粮 36 英尺钢板仓（φ10.97m）：钢结构基础柱间「横撑采用【14a 槽钢，斜撑采用 L63×6 角钢」，每跨横撑+斜撑各一道；「立柱连接板采用钢板折边后与立柱螺栓连接；横撑及斜撑与连接板采用螺栓连接」",
         "每跨改「上/下 2 道横撑 + 1 根斜撑」（横撑 16 根 + 斜撑 8 根），取消旧版每跨 2 根并排同向斜撑"),
        ("新世机械 2SZ-1414 全钢锥斗装配式钢板仓：「柱腿横拉采用 6.3# 角钢，斜拉采用 5# 角钢」",
         "柱间横撑（横拉）z285 / z1675 两道 + 斜撑（斜拉）绕环同向 8 根，坡度 35.94°（市场推荐 35°~55°）"),
        ("方钢管插板节点（专利 CN210713251U）：斜撑方钢管端部开口插在连接板上，端部封板，高强螺栓连接；交叉支撑节点板+螺栓通用做法（XTD Steel）：节点板车间焊接于柱，支撑与节点板现场螺栓连接",
         "节点板 t12 竖向置于跨平面（32 块），方管端部平切留 15mm 缝套在节点板上（开槽插板）；每端 2×M16×110 沿杆轴 55/115 水平穿节点板与方管两侧壁，六角头/螺母外露；节点板与支腿车间围焊"),
        ("GB 50322 / GB 50191 柱承式钢筒仓：「钢支柱应设柱间支撑，每个筒仓下不宜少于两道」，斜杆与柱中心线交点宜在基础顶面附近",
         "8 跨全设柱间支撑（横撑 2 道/跨 + 斜撑 1 根/跨），斜撑低端距地 370、高端 1590，与柱轴线延长交点落在地面附近；绕环旋转对称"),
    ]:
        L.append("| %s | %s |" % (a, b_))
    L.append("")
    # V3.0 节点板孔位表
    lay_h = gs.brace_layout(c)
    n_h, R_h, a_hole = gs.hole_poly(c)
    plain_h = [g["holes"] for g in lay_h["gussets"] if not g["diag"]][0]
    up_h = [g["holes"] for g in lay_h["gussets"] if g["diag"] and g["holes"][2][1] > 0][0]
    dn_h = [g["holes"] for g in lay_h["gussets"] if g["diag"] and g["holes"][2][1] < 0][0]
    def _hs(hs):
        return "、".join("(%.2f, %.2f)" % (s_, y_) for s_, y_ in hs)
    L.append("## 六、V3.0 节点板 φ18 通孔（模型实建）与孔位表\n")
    L.append("V2.9 模型节点板为 t12 整板（孔仅在图纸/清单示意）；**V3.0 起 32 块节点板按定位真实开孔**，孔壁由板厚加厚一次成形：\n")
    L.append("| 项 | 数值 |")
    L.append("|---|---|")
    L.append("| 孔数 | **%d 个**（纯横撑板 16 块 ×2 孔 + 共用板 16 块 ×4 孔） |" % sum(len(g["holes"]) for g in lay_h["gussets"]))
    L.append("| 孔径 | φ%.0f（对边距 %.1f；正 %d 边形近似圆孔，外接圆 φ%.2f，单孔面积 %.2f mm² ≈ π×9² 的 %.1f%%） |" % (
        c["brace_bolt_d"], c["brace_bolt_d"], n_h, 2 * R_h, a_hole, a_hole / (math.pi * 81.0) * 100.0))
    L.append("| 去重 | 96 孔共扣材料 %.3f kg（节点板 2.41→2.36 kg/块（纯横撑）、4.42→4.33 kg/块（共用）） |" % (
        sum(len(g["holes"]) for g in lay_h["gussets"]) * a_hole * c["brace_gusset_t"] * DENS))
    L.append("| 加工 | 激光/钻孔 φ18 通孔，孔口去毛刺；M16×110 穿螺栓（4.8 级热镀锌）经孔贯穿节点板+方管两侧壁 |")
    worst_e = min(min(_dist_poly(s_, y_, g["poly"]) for g in lay_h["gussets"] for s_, y_ in g["holes"]) for _ in [0])
    L.append("| 孔边距 | 孔心到板边最小 %.2f mm，扣孔半径 %.2f → 孔边净距 %.2f mm（> 1.5d = %.0f mm） |\n" % (
        worst_e, c["brace_bolt_d"] / 2.0, worst_e - c["brace_bolt_d"] / 2.0, 1.5 * c["brace_bolt_d"]))
    L.append("孔位坐标（局部：s = 离支腿贴合面距离，y = 相对本层横撑轴线的竖向偏移，mm）：\n")
    L.append("| 板型 | 数量 | 孔位 (s, y) |")
    L.append("|---|---:|---|")
    L.append("| 纯横撑节点板 160×160 | 16 | %s |" % _hs(plain_h))
    L.append("| 共用节点板（斜撑臂向上，下节点） | 8 | %s |" % _hs(up_h))
    L.append("| 共用节点板（斜撑臂向下，上节点） | 8 | %s |\n" % _hs(dn_h))
    L.append("> 孔位由 `grain_silo.brace_layout()` 的 `holes`（与 `anchors` 同源）派生；第 3 张节点 C 图圆圈即孔位/穿螺栓示意。")
    L.append("> 柱间支撑受力复核见同目录《柱间支撑复核计算书_V3.0.md》（输入参数须由结构工程师按项目所在地确认后替换复算）。\n")
    L.append("## 七、既有整改对照（V2.9 起：结构/装配/图纸/重量，仍有效）\n")
    L.append("| 审计问题 | V2.9 处理 |")
    L.append("|---|---|")
    for a, b_ in [
        ("① 筒身悬空：环梁外缘 r2302 托不到筒壁 r2461", "环梁改 3 件空心环箱 r2260..2500，上翼缘 r2040..2500 顶面 z1990 整圈托住筒壁底缘，下翼缘托住 8 根支腿顶板，传力连续"),
        ("② 檐口法兰埋入筒壁 12mm、螺母悬空 18mm、伞顶离筒顶 4.3mm", "檐口改上下两片 φ5000/φ4760×14 对夹于 z28472..28500；伞顶底 z28500 直接坐上片；48×M16 移出筒壁改在螺栓圆 φ4860（檐口空腔、伞顶板之下），头在上片顶 z28500..28514、螺母在下片底 z28458..28472"),
        ("③ 护栏封死爬梯出口；爬梯起点在护栏内", "护栏环杆改 −40×4 弧形扁钢 r2490，+X 留 17° 门洞；顶盖爬梯起点 r2480 移至檐口并穿过门洞（y±220 < 门洞 ±368）"),
        ("③ 检修门离地 2.3m、被踏棍挡住、筒壁无洞", "检修门移至 −X 侧（与 +X 外爬梯错开），筒身中段真实切 4 波洞口，门框 760×1070 带 640×950 洞贴波峰，门板/2 铰链/门锁齐全"),
        ("④ 斜撑连接板/螺栓落腿轮廓内、3mm 缝", "连接板改 180×70×10 焊于支腿切向面外伸，2×M16 落点距腿面 78..162mm 全部在腿外；板顶 = 斜杆端面最低棱，零缝贴合"),
        ("④ 支腿顶板被腿穿、与环梁 6mm 缝", "腿顶 z1774=顶板底，顶板 1774..1784，顶板顶=环梁下翼缘底 1784，全部接触无穿插；顶板 4 孔外移至 ±92 避开管壁"),
        ("④ 环箍离波峰 3mm、搭接板悬空、螺母埋入", "环箍内缘 r2488 直接贴波峰；搭接板贴环箍外圆 r2500..2508；M16 头外露 r2508..2522"),
        ("④ 8 腿轴对齐不旋转，45° 腿外角侵壁", "8 腿/底脚板/顶板按径向旋转放置，最大外角 r2456 < 筒壁内谷 r2462，留 6mm"),
        ("④ 斜撑方管 4 片壁板角部重叠", "改 2 侧壁(4×80) + 2 顶底壁(72×4) 围合，壁厚 4 处仅对接不重叠；无 3mm 装配缝"),
        ("④ 护栏立柱底穿入伞顶 24mm", "立柱底取屋面内缘标高 z28523.8（屋面最高点），柱底落在屋面不穿入；外缘按坡度切角满焊"),
        ("⑤ 图纸问题 8 条", "重出 5 张 A1 图幅工程图（图框/标题栏/件号/明细栏/黑体中文样式/尺寸链/比例标注/平面图 1:50/基础锚栓图/10 个节点详图 1:2~1:20/技术要求）+ 下料展开图 DXF；逐张渲染目视审图并修订标注遮挡"),
        ("⑥ 重量虚高 4.9t", "全部改为真实截面（见第一节），净重 11.649 t"),
    ]:
        L.append("| %s | %s |" % (a, b_))
    L.append("")
    return "\n".join(L)


# =====================================================================
#  DXF 工程图
# =====================================================================
SHEET_W, SHEET_H = 841.0, 594.0
GAP = 80.0
_FW = set("×÷°±φΦØ∅−–—□■△▲≥≤≈∈·“”‘’（）【】，。；：、？！～")


def _tw(s, h):
    """按字高 h 估算文字宽度（mm）：CJK/全角 ≈ h，ASCII ≈ 0.56h。"""
    w = 0.0
    for ch in s:
        w += h if (ord(ch) >= 0x2E80 or ch in _FW) else 0.56 * h
    return w


def _wrap(s, width, h):
    """按估算宽度折行（尽量在标点/空格处断开），支持手动 \\n。"""
    out = []
    for seg in s.split("\n"):
        cur = ""
        for ch in seg:
            if cur and _tw(cur + ch, h) > width:
                cut = -1
                for j in range(len(cur) - 1, max(-1, len(cur) - 14), -1):
                    if cur[j] in "，。；、：） ,;":
                        cut = j + 1
                        break
                if 0 < cut < len(cur):
                    out.append(cur[:cut].rstrip())
                    cur = cur[cut:].lstrip()
                else:
                    out.append(cur)
                    cur = ""
                cur += ch
            else:
                cur += ch
        if cur:
            out.append(cur)
    return out


class Dwg:
    def __init__(self):
        self.doc = ezdxf.new("R2010", setup=True)
        self.doc.units = ezdxf.units.MM
        self.doc.header["$LTSCALE"] = 1.0
        for nm, col, lt in (("OUTLINE", 7, "CONTINUOUS"), ("THIN", 8, "CONTINUOUS"),
                            ("DIM", 3, "CONTINUOUS"), ("TEXT", 2, "CONTINUOUS"),
                            ("CENT", 1, "CENTER"), ("HIDDEN", 4, "DASHED"), ("FRAME", 7, "CONTINUOUS")):
            self.doc.layers.add(nm, color=col, linetype=lt)
        st = self.doc.styles.add("HZ", font="simhei.ttf")
        st.dxf.width = 1.0
        self.msp = self.doc.modelspace()
        self.ox = 0.0
        self.oy = 0.0
        self.sheet_no = 0

    # ---- 基础绘图 ----
    def line(self, x1, y1, x2, y2, layer="OUTLINE"):
        self.msp.add_line((self.ox + x1, self.oy + y1), (self.ox + x2, self.oy + y2), dxfattribs={"layer": layer})

    def poly(self, pts, layer="OUTLINE", close=True):
        self.msp.add_lwpolyline([(self.ox + x, self.oy + y) for x, y in pts], close=close, dxfattribs={"layer": layer})

    def rect(self, x0, y0, x1, y1, layer="OUTLINE"):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer)

    def circle(self, x, y, r, layer="OUTLINE"):
        self.msp.add_circle((self.ox + x, self.oy + y), r, dxfattribs={"layer": layer})

    def arc(self, x, y, r, a0, a1, layer="OUTLINE"):
        self.msp.add_arc((self.ox + x, self.oy + y), r, a0, a1, dxfattribs={"layer": layer})

    def text(self, x, y, s, h=5.0, layer="TEXT", align="left", rot=0.0):
        # simhei.ttf 缺 U+2212（−）与 U+00B2（²），统一替换为可用字形
        s = s.replace("−", "－").replace("²", "2")
        t = self.msp.add_text(s, dxfattribs={"layer": layer, "height": h, "style": "HZ", "rotation": rot})
        if align == "center":
            t.set_placement((self.ox + x, self.oy + y), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
        elif align == "right":
            t.set_placement((self.ox + x, self.oy + y), align=ezdxf.enums.TextEntityAlignment.MIDDLE_RIGHT)
        else:
            t.set_placement((self.ox + x, self.oy + y))
        return t

    def para(self, x, y, s, h=3.3, w=214.0, dy=None):
        """自 y 起向下逐行写（自动折行），返回末行 y。"""
        dy = dy if dy is not None else round(h * 1.72, 2)
        lines = _wrap(s, w, h)
        for i, ln in enumerate(lines):
            self.text(x, y - i * dy, ln, h)
        return y - (len(lines) - 1) * dy

    def note(self, x, y0, s, h=3.3, w=214.0, dy=None):
        """格内底注：末行基线 = y0+7，向上排，返回首行 y。"""
        dy = dy if dy is not None else round(h * 1.72, 2)
        lines = _wrap(s, w, h)
        ytop = y0 + 7.0 + (len(lines) - 1) * dy
        for i, ln in enumerate(lines):
            self.text(x, ytop - i * dy, ln, h)
        return ytop

    def arrow(self, x, y, dx, dy, L=3.5, W=1.2, layer="DIM"):
        bx, by = x - dx * L, y - dy * L
        px, py = -dy, dx
        self.poly([(x, y), (bx + px * W, by + py * W), (bx - px * W, by - py * W)], layer, True)

    def dim_h(self, x1, y1, x2, y2, y, val, h=4.5, ext=4.0, layer="DIM"):
        s1 = 1 if y > y1 else -1
        s2 = 1 if y > y2 else -1
        self.line(x1, y1 + s1 * 1.5, x1, y + s1 * ext, layer)
        self.line(x2, y2 + s2 * 1.5, x2, y + s2 * ext, layer)
        self.line(x1, y, x2, y, layer)
        d = 1 if x2 > x1 else -1
        self.arrow(x1, y, -d, 0, layer=layer)
        self.arrow(x2, y, d, 0, layer=layer)
        self.text((x1 + x2) / 2.0, y + h / 2.0 + 1.0, str(val), h, layer, "center")

    def dim_v(self, x, y1, x2, y2, xd, val, h=4.5, ext=4.0, layer="DIM", side="center"):
        s1 = 1 if xd > x else -1
        s2 = 1 if xd > x2 else -1
        self.line(x + s1 * 1.5, y1, xd + s1 * ext, y1, layer)
        self.line(x2 + s2 * 1.5, y2, xd + s2 * ext, y2, layer)
        self.line(xd, y1, xd, y2, layer)
        d = 1 if y2 > y1 else -1
        self.arrow(xd, y1, 0, -d, layer=layer)
        self.arrow(xd, y2, 0, d, layer=layer)
        if side == "center":
            self.text(xd - h / 2.0 - 1.0, (y1 + y2) / 2.0, str(val), h, layer, "center", 90.0)
        else:
            self.text(xd + h / 2.0 + 1.0, (y1 + y2) / 2.0, str(val), h, layer, "left", 90.0)

    def leader(self, x, y, tx, ty, s, h=3.4, layer="TEXT"):
        self.line(x, y, tx, ty, "DIM")
        self.line(tx, ty, tx + (10 if tx > x else -10), ty, "DIM")
        self.arrow(x, y, (tx - x) / (abs(tx - x) + 1e-9), (ty - y) / (abs(ty - y) + 1e-9) if abs(ty - y) > 1.0 else 0.0,
                   L=3.0, W=1.0, layer="DIM")
        self.text(tx + (12 if tx > x else -12), ty - 1.5, s, h, layer, "left" if tx > x else "right")

    # ---- 图幅 ----
    def new_sheet(self, title, dwg_no, scale, note=""):
        if self.sheet_no > 0:
            self.ox += SHEET_W + GAP
        self.sheet_no += 1
        self.rect(0, 0, SHEET_W, SHEET_H, "FRAME")
        self.rect(25, 10, SHEET_W - 10, SHEET_H - 10, "FRAME")
        x0, y0, w, h = SHEET_W - 10 - 180, 10, 180, 56
        self.rect(x0, y0, x0 + w, y0 + h, "FRAME")
        for yy in (y0 + 14, y0 + 28, y0 + 42):
            self.line(x0, yy, x0 + w, yy, "FRAME")
        self.line(x0 + 60, y0 + 28, x0 + 60, y0 + 42, "FRAME")
        self.line(x0 + 120, y0 + 28, x0 + 120, y0 + 42, "FRAME")
        self.line(x0 + 90, y0, x0 + 90, y0 + 14, "FRAME")
        self.line(x0 + 90, y0 + 14, x0 + 90, y0 + 28, "FRAME")
        self.text(x0 + 3, y0 + 45, title[:14], 7.0, "TEXT")
        self.text(x0 + 3, y0 + 31, "图号 %s" % dwg_no, 4.2)
        self.text(x0 + 63, y0 + 31, "比例 %s" % scale, 4.2)
        self.text(x0 + 123, y0 + 31, "数量 1", 4.2)
        self.text(x0 + 3, y0 + 17, "材质 Q235B 热镀锌", 4.2)
        self.text(x0 + 93, y0 + 17, "重量 11.649 t", 4.2)
        self.text(x0 + 3, y0 + 3, "设计 粮仓项目组", 4.0)
        self.text(x0 + 93, y0 + 3, "日期 2026-12-25", 4.0)
        self.text(30, SHEET_H - 20, "%s  第 %d 张" % (title, self.sheet_no), 6.5, "TEXT")
        if note:
            self.text(30, SHEET_H - 28, note, 4.0, "TEXT")
        return x0, y0

    def save(self, path):
        self.doc.saveas(path)


def _plan_view(d, c, cx, cy, s, layer="OUTLINE", with_dims=True, short=False):
    """平面图（顶视 XY），比例 s（图纸 mm / 实际 mm），中心 (cx,cy)。with_dims 时引线/标注用固定图纸偏移（适配 1:50）。"""
    def P(x, y):
        return cx + x * s, cy + y * s
    R = c["R"]
    for r, lay in ((R, "OUTLINE"), (c["r_crest"], "THIN"), (c["ring_bot_in_r"], "HIDDEN"),
                   (c["ring_top_in_r"], "HIDDEN"), (c["hopper_top_r"], "THIN"),
                   (c["hopper_outlet_r"], "THIN"), (c["out_flange_out_r"], "THIN")):
        d.circle(cx, cy, r * s, lay)
    ext = (R + 330) * s
    d.line(cx - ext, cy, cx + ext, cy, "CENT")
    d.line(cx, cy - ext, cx, cy + ext, "CENT")
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        d.poly([P(*q) for q in gs.rotated_poly(px, py, c["leg_tube"] / 2.0, c["leg_tube"] / 2.0, th)], "OUTLINE")
        d.poly([P(*q) for q in gs.rotated_poly(px, py, c["base_plate"] / 2.0, c["base_plate"] / 2.0, th)], "THIN")
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = gs.rotated_point(px, py, sx * c["base_bolt_inset"], sy * c["base_bolt_inset"], th)
                q = P(hx, hy)
                d.circle(q[0], q[1], max(0.9, 14 * s), "THIN")
    for m in gs.brace_layout(c)["members"]:
        d.line(*P(m["A"][0], m["A"][1]), *P(m["B"][0], m["B"][1]), "OUTLINE")
    for g in gs.brace_layout(c)["gussets"]:
        Q, us = g["Q"], g["us"]
        pts = [P(Q[0] + us[0] * s_, Q[1] + us[1] * s_) for s_, y_ in g["poly"]]
        d.poly(pts, "THIN")
    g = math.degrees(c["gate_rad"])
    d.arc(cx, cy, c["guard_ring_r"] * s, g, 360 - g, "OUTLINE")
    for th in c["guard_post_angles"]:
        px, py = c["guard_r"] * math.cos(th), c["guard_r"] * math.sin(th)
        d.poly([P(*q) for q in gs.rotated_poly(px, py, 20, 20, th)], "THIN")
    lx = c["ladder_x"]
    hw = c["ladder_half_w"]
    rail = c["ladder_rail"]
    for sy in (-1, 1):
        q0 = P(lx - rail / 2, sy * hw - rail / 2)
        q1 = P(lx + rail / 2, sy * hw + rail / 2)
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    for frac in (0.06, 0.28, 0.5, 0.72, 0.94):
        yy = -hw + frac * 2 * hw
        d.line(*P(lx - 20, yy), *P(lx + 20, yy), "THIN")
    for sy in (-1, 1):
        d.line(*P(c["roof_ladder_r_start"], sy * c["roof_ladder_half_w"]),
               *P(c["roof_ladder_r_end"], sy * c["roof_ladder_half_w"]), "OUTLINE")
    for r in c["roof_rung_rs"]:
        d.line(*P(r, -c["roof_rung_len"] / 2), *P(r, c["roof_rung_len"] / 2), "THIN")
    d.rect(cx - (R + c["door_t"]) * s, cy - 380 * s, cx - R * s, cy + 380 * s, "OUTLINE")
    if with_dims and not short:
        rr = R * s
        d.dim_h(cx - rr, cy, cx + rr, cy, cy - rr - 16.0, "φ5000（环箍外缘）", 4.2)
        th45 = math.radians(45)
        q = P(c["leg_circle_r"] * math.cos(th45), c["leg_circle_r"] * math.sin(th45))
        d.leader(q[0], q[1], cx + rr + 12.0, cy + rr + 14.0, "8 根 □150×150×6 方管支腿（径向 8×45°）", 3.5)
        th40 = math.radians(40)
        q = P(c["guard_r"] * math.cos(th40), c["guard_r"] * math.sin(th40))
        d.leader(q[0], q[1], cx + rr + 12.0, cy + rr - 2.0, "护栏环杆 −40×4 r2490（+X 留 17° 门洞）", 3.5)
        q = P(lx + 20, hw)
        d.leader(q[0], q[1], cx + rr + 12.0, cy + 18.0, "外爬梯（+X 侧，宽 440）", 3.5)
        q = P(-R - c["door_t"], 0)
        d.leader(q[0], q[1], cx - rr - 10.0, cy - 44.0, "检修门（−X 侧，洞口 640×950）", 3.5)
        d.text(cx + 13.0, cy + 13.0, "8×45°=360°", 3.5, "DIM", "center", 45.0)


def build_dxf(path, c):
    d = Dwg()
    S = 1.0 / 100.0  # 1:100

    # ================= Sheet 1  总装立面图 1:100 =================
    d.new_sheet("总装立面图 1:100", "LC-V3.0-01", "1:100", "装配式镀锌波纹钢板锥底粮仓 φ5000×H30000（螺栓可拆装版 V3.0）")
    ox, oy = 420.0, 75.0

    def E(x, z):
        return ox + x * S, oy + z * S

    # 中心线
    d.line(*E(0, -300), *E(0, 30300), "CENT")
    # 支腿（5 个投影位）+ 底脚板 + 支腿顶板（同 X 投影位去重）
    seen = []
    for th in c["leg_angles"]:
        px = round(c["leg_circle_r"] * math.cos(th), 1)
        if any(abs(px - q) < 1.0 for q in seen):
            continue
        seen.append(px)
        w_leg = c["leg_tube"] * (abs(math.cos(th)) + abs(math.sin(th)))
        w_pl = c["base_plate"] * (abs(math.cos(th)) + abs(math.sin(th)))
        q0 = E(px - w_pl / 2, 0); q1 = E(px + w_pl / 2, c["base_plate_t"])
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
        q0 = E(px - w_leg / 2, c["leg_z0"]); q1 = E(px + w_leg / 2, c["leg_z1"])
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
        q0 = E(px - w_pl / 2, c["z_plate0"]); q1 = E(px + w_pl / 2, c["z_ring0"])
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    # 柱间支撑（V2.9）：横撑 16 根（上下两道）+ 斜撑 8 根（按实际端点投影）
    for m in gs.brace_layout(c)["members"]:
        a, b_ = m["A"], m["B"]
        d.line(*E(a[0], a[2]), *E(b_[0], b_[2]), "OUTLINE")
    # 环梁外轮廓与翼缘线
    q0 = E(-c["ring_out_r"], c["z_ring0"]); q1 = E(c["ring_out_r"], c["z_ring1"])
    d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    for z in (c["z_rbf1"], c["z_rtf0"]):
        d.line(*E(-c["ring_out_r"], z), *E(c["ring_out_r"], z), "THIN")
    # 锥斗 + 出料短管 + 法兰
    for sx in (-1, 1):
        d.line(*E(sx * c["hopper_top_r"], c["z_hop1"]), *E(sx * c["hopper_outlet_r"], c["z_hop0"]), "OUTLINE")
        d.line(*E(sx * c["hopper_outlet_r"], c["z_out1"]), *E(sx * c["hopper_outlet_r"], c["z_out0"]), "OUTLINE")
    for z0, z1, ro in ((c["z_obf0"], c["z_obf1"], c["out_flange_out_r"]),
                       (c["z_pf0"], c["z_pf1"], c["out_flange_out_r"]),
                       (c["z_hbf0"], c["z_hbf1"], c["out_flange_out_r"]),
                       (c["z_htf0"], c["z_htf1"], c["hop_top_flange_out_r"])):
        q0 = E(-ro, z0); q1 = E(ro, z1)
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    # 筒身（波峰线）与环箍、搭接板
    for sx in (-1, 1):
        d.line(*E(sx * c["r_crest"], c["z_cyl0"]), *E(sx * c["r_crest"], c["z_cyl1"]), "OUTLINE")
    for z in c["hoop_zs"]:
        q0 = E(-c["r_hoop_out"], z - c["hoop_h"] / 2); q1 = E(c["r_hoop_out"], z + c["hoop_h"] / 2)
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
        for sx in (-1, 1):
            q0 = E(sx * c["R"], z - c["hoop_splice_h"] / 2); q1 = E(sx * (c["R"] + c["hoop_splice_t"]), z + c["hoop_splice_h"] / 2)
            d.rect(q0[0], q0[1], q1[0], q1[1], "THIN")
    # 檐口法兰（上下两片对夹）
    q0 = E(-c["eave_flange_out_r"], c["z_eave0"]); q1 = E(c["eave_flange_out_r"], c["z_eave2"])
    d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    d.line(*E(-c["eave_flange_out_r"], c["z_eave1"]), *E(c["eave_flange_out_r"], c["z_eave1"]), "THIN")
    # 伞顶 + 顶帽
    d.line(*E(-c["r_crest"], c["z_roof0"]), *E(-c["cap_radius"], c["z_cap0"]), "OUTLINE")
    d.line(*E(c["r_crest"], c["z_roof0"]), *E(c["cap_radius"], c["z_cap0"]), "OUTLINE")
    d.line(*E(-c["cap_radius"], c["z_cap0"]), *E(-25, c["z_cap1"]), "OUTLINE")
    d.line(*E(c["cap_radius"], c["z_cap0"]), *E(25, c["z_cap1"]), "OUTLINE")
    d.line(*E(-25, c["z_cap1"]), *E(25, c["z_cap1"]), "OUTLINE")
    # 护栏（环杆 3 道，+X 门洞断开）+ 立柱
    xg = c["guard_ring_r"] * math.cos(c["gate_rad"])
    for zc in (c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"]):
        d.line(*E(-c["guard_ring_r"], zc), *E(xg, zc), "OUTLINE")
    seen = []
    for th in c["guard_post_angles"]:
        px = round(c["guard_r"] * math.cos(th), 1)
        if any(abs(px - q) < 1.0 for q in seen):
            continue
        seen.append(px)
        w = c["guard_section"] * (abs(math.cos(th)) + abs(math.sin(th)))
        q0 = E(px - w / 2, c["guard_post_z0"]); q1 = E(px + w / 2, c["guard_top_z"] + c["guard_bar_h"] / 2)
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    # 顶盖爬梯（+X 径向，立面投影为斜线 + 踏棍小方块）
    d.line(*E(c["roof_ladder_r_start"], c["roof_ladder_z_start"] + 12),
           *E(c["roof_ladder_r_end"], c["roof_ladder_z_end"] + 12), "OUTLINE")
    d.line(*E(c["roof_ladder_r_start"], c["roof_ladder_z_start"] + 12 + c["roof_ladder_w"]),
           *E(c["roof_ladder_r_end"], c["roof_ladder_z_end"] + 12 + c["roof_ladder_w"]), "OUTLINE")
    slope = c["roof_slope"]
    for r in c["roof_rung_rs"]:
        z = c["z_roof0"] + (c["r_crest"] - r) * slope + 24
        q0 = E(r - 10, z - 10); q1 = E(r + 10, z + 10)
        d.rect(q0[0], q0[1], q1[0], q1[1], "THIN")
    # 外爬梯（+X 侧）+ 支架
    lx = c["ladder_x"]; rail = c["ladder_rail"]
    q0 = E(lx - rail / 2, c["ladder_z0"]); q1 = E(lx + rail / 2, c["ladder_z1"])
    d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    for z in c["rung_zs"]:
        d.line(*E(lx - 17, z), *E(lx + 17, z), "THIN")
    for z in c["ladder_bracket_zs"]:
        q0 = E(2492, z - 5); q1 = E(2600, z + 5)
        d.rect(q0[0], q0[1], q1[0], q1[1], "OUTLINE")
    # 检修门（−X 远侧，虚线表示）
    q0 = E(-c["R"] - c["door_t"], c["door_z0"]); q1 = E(-c["R"], c["door_z1"])
    d.rect(q0[0], q0[1], q1[0], q1[1], "HIDDEN")

    # ---- 尺寸标注 ----
    d.dim_v(*E(-c["R"], 0), *E(-c["R"], 30000), 350.0, "30000（总高）", 4.5)
    d.dim_v(*E(-c["R"], 0), *E(-c["R"], c["z_ring0"]), 366.0, "1784（支腿高）", 3.6)
    d.dim_h(*E(-c["r_hoop_out"], 0), *E(c["r_hoop_out"], 0), 58.0, "φ5000（环箍外缘）", 4.0)
    d.dim_v(*E(c["r_crest"], c["z_cyl0"]), *E(c["r_crest"], c["z_cyl1"]), 470.0, "26482（筒身）", 4.0)
    d.dim_v(*E(c["r_crest"], c["z_roof0"]), *E(c["r_crest"], c["z_cap0"]), 484.0, "1300", 3.4)
    d.dim_v(*E(c["r_crest"], c["z_cap0"]), *E(c["r_crest"], c["z_cap1"]), 484.0, "200", 3.4)

    # ---- 标高 ----
    d.text(304, oy + 30000 * S + 2.0, "+30.000", 4.2, "DIM")
    d.text(304, oy + 2.0, "±0.000", 4.2, "DIM")

    # ---- 件号引出（左列：下→上；右列：底部两件 + 顶盖爬梯） ----
    def balloon(x, z, tx, ty, no, name, h=3.6):
        px, py = E(x, z)
        d.circle(tx, ty, 5.5, "DIM")
        d.text(tx, ty, str(no), 4.4, "DIM", "center")
        sx = tx + (4.2 if tx > px else -4.2)
        d.line(px, py, sx, ty, "DIM")
        if name:
            d.text(tx + (10 if tx > px else -10), ty - 1.5, name, h, "TEXT", "left" if tx > px else "right")

    # 左列（气球 x=300，标签右对齐向左侧展开；气球 y 按引出点标高递增排列，引线互不交叉）
    balloon(-120.0, c["z_out0"] + 60, 300, 124, 4, "出料短管 t4 + 法兰 ×3")
    balloon(c["leg_circle_r"] - c["leg_tube"] * 0.35, 1000, 300, 138, 8, "方管支腿 □150×150×6（8 根）")
    balloon(-2400.0, 1100, 300, 152, 13, "横撑/斜撑 □80×80×4 + 节点板")
    balloon(-2500.0, 1860, 300, 166, 12, "空心环梁 h206（3 件）")
    balloon(-c["hopper_top_r"], c["z_hop1"], 300, 180, 3, "下锥斗板 t4（上口 φ3900）")
    balloon(-c["R"] - 4, c["door_z0"] + 480, 300, 194, 19, "检修门（−X 侧）")
    balloon(-c["R"], c["hoop_zs"][0], 300, 208, 2, "环向加强箍 −60×12（6 道）")
    # 顶部（左列上段）
    balloon(-c["eave_flange_out_r"], c["z_eave1"], 300, 306, 17, "檐口法兰（上下对夹 48×M16）")
    balloon(-1900.0, c["z_roof0"] + (c["r_crest"] - 1900.0) * slope, 300, 326, 6, "伞形仓顶 + 顶帽 t2")
    balloon(-c["guard_ring_r"], c["guard_top_z"], 300, 346, 15, "护栏 −40×4 环杆 + □40×40×3 立柱")
    # 右列
    balloon(c["roof_ladder_r_start"] - 680.0, c["z_roof0"] + 680.0 * slope + 12, 560, 468, 16, "顶盖爬梯（穿护栏门洞）")
    balloon(lx, 500, 560, 114, 18, "外爬梯 □40×40×3（91 踏棍）")
    balloon(260.0, 200.0, 560, 96, 21, "出料短管 + 3 片法兰（8×M16）")
    balloon(c["r_crest"], 18000, 560, 290, 1, "波纹筒身 φ4976/φ4928 t2（96 波）")
    # 底部说明
    d.text(40, 22, "注：1. 图中尺寸以 mm 计；2. 支腿、底脚板、支腿顶板按径向 8×45° 布置，柱间支撑每跨上/下横撑 2 道 + 斜撑 1 根（图示 5 个投影位）；3. 件号见第 5 张明细栏。", 4.0, "TEXT")

    # ================= Sheet 2  平面图 + 基础锚栓布置图 1:50 =================
    d.new_sheet("平面图及基础锚栓布置图 1:50", "LC-V3.0-02", "1:50", "顶视平面（含护栏门洞 / 爬梯 / 检修门）+ 底脚板地脚锚栓布置")
    S2 = 1.0 / 50.0
    _plan_view(d, c, 230.0, 318.0, S2)
    d.text(230, 452, "平面图 1:50（顶视，自上向下）", 5.4, "TEXT", "center")
    d.para(40, 232, "注：1. 护栏环杆 r2490 为 −40×4 弧形扁钢，+X 留 17° 门洞（单侧 8.5°，洞口宽 736）供顶盖爬梯上下；"
                    "2. 顶盖爬梯沿 +X 坡面 r2480→r320（踏棍 8 根）；3. 检修门在 −X 侧，与 +X 外爬梯错开 180°；"
                    "4. 8 根支腿 / 底脚板 / 顶板径向放置；柱间支撑每跨横撑 2 道（z285、z1675）+ 斜撑 1 根（z370→1590），节点板 4 块/跨。", 3.9, 356.0)
    # 基础锚栓布置图
    cx, cy = 618.0, 318.0
    _plan_view(d, c, cx, cy, S2, with_dims=False, short=True)
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        for sx in (-1, 1):
            for sy in (-1, 1):
                hx, hy = gs.rotated_point(px, py, sx * c["base_bolt_inset"], sy * c["base_bolt_inset"], th)
                d.circle(cx + hx * S2, cy + hy * S2, 2.0, "OUTLINE")
    d.circle(cx, cy, c["leg_circle_r"] * S2, "CENT")
    d.dim_h(cx - c["leg_circle_r"] * S2, cy, cx + c["leg_circle_r"] * S2, cy, cy - c["leg_circle_r"] * S2 - 18.0, "φ4760（8 根支腿中心圆 / 地脚锚栓组中心）", 3.8)
    th0 = math.radians(45)
    q = (cx + c["leg_circle_r"] * S2 * math.cos(th0), cy + c["leg_circle_r"] * S2 * math.sin(th0))
    d.leader(q[0], q[1], cx + c["leg_circle_r"] * S2 + 12.0, cy + c["leg_circle_r"] * S2 + 12.0, "每组底脚板 4×M16 地脚锚栓（孔距 184×184，详图见第 3 张节点 A）", 3.5)
    d.text(cx + 15.0, cy + 15.0, "8×45°=360°", 3.5, "DIM", "center", 45.0)
    d.text(cx, 452, "基础锚栓布置图 1:50（8 组 × 4-M16，预埋件顶标高 ±0.000）", 5.4, "TEXT", "center")
    d.para(470, 232, "注：1. 基础为 8 个 C30 混凝土独立基础（或 1 个环形基础），顶面标高 ±0.000；每个基础预埋 4×M16 地脚锚栓（Q235B 热镀锌），"
                     "外露 60、双螺母 + 垫板 60×60×4，锚固深度≥300；2. 锚栓组中心圆 φ4760 均布 8×45°，单组孔距 184×184（±92）；"
                     "3. 基础平面尺寸、配筋及地基承载力由土建专业按地勘报告另定；4. 安装后支腿垂直度 ≤ H/1000 且 ≤30mm。", 3.9, 330.0)

    # ================= Sheet 3  节点详图一 A–F =================
    d.new_sheet("节点详图（一）A–F", "LC-V3.0-03", "见图注", "全部螺栓连接：M16 4.8 级热镀锌，孔径 φ18；焊缝 hf=6 连续角焊（注明者除外）")

    def cell(x0, y0, title, w=230.0, h=170.0):
        d.rect(x0, y0, x0 + w, y0 + h, "THIN")
        d.text(x0 + 5, y0 + h - 11, title, 5.2)

    # --- A 底脚板与地脚锚栓 1:5 ---
    x0, y0 = 45.0, 330.0
    cell(x0, y0, "A 底脚板与地脚锚栓 1:5")
    k = 0.2
    ax, ay = 153.0, 404.0
    d.rect(ax - 110 * k, ay - 110 * k, ax + 110 * k, ay + 110 * k, "OUTLINE")
    d.rect(ax - 75 * k, ay - 75 * k, ax + 75 * k, ay + 75 * k, "OUTLINE")
    for sx in (-1, 1):
        for sy in (-1, 1):
            bx, by = ax + sx * 92 * k, ay + sy * 92 * k
            d.circle(bx, by, 9 * k, "OUTLINE")
            d.circle(bx, by, 16 * k, "THIN")
            d.line(bx - 4.2, by, bx + 4.2, by, "CENT")
            d.line(bx, by - 4.2, bx, by + 4.2, "CENT")
    d.dim_h(ax - 110 * k, ay - 110 * k, ax + 110 * k, ay - 110 * k, ay - 31.0, "220", 3.4)
    d.dim_h(ax - 92 * k, ay - 92 * k, ax + 92 * k, ay - 92 * k, ay - 41.0, "184（=2×92）", 3.3)
    d.dim_v(ax - 110 * k, ay - 110 * k, ax - 110 * k, ay + 110 * k, ax - 33.0, "220", 3.4)
    d.leader(ax + 92 * k + 1.6, ay + 92 * k + 1.6, ax + 44.0, ay + 58.0, "4×φ18 孔 + M16 螺母", 3.4)
    d.note(x0 + 8, y0, "底脚板 220×220×12（Q235B），方管支腿 □150×150×6 四周满焊于板面；4×φ18 孔距 184×184，"
                        "配 M16 地脚锚栓（外露 60，双螺母 + 垫板 60×60×4），锚固深度≥300 由土建基础预埋。", 3.3, 214)

    # --- B 支腿顶板与环梁下翼缘 1:5 ---
    x0, y0 = 300.0, 330.0
    cell(x0, y0, "B 支腿顶板与环梁下翼缘 1:5")
    ax, ay = 415.0, 402.0

    def BX(r):
        return ax + (r - 2380.0) * k

    def BZ(z):
        return ay + (z - 1784.0) * k

    # 支腿（局部，剖开示壁厚）
    d.rect(BX(2305), ay - 14.0, BX(2455), BZ(1774), "OUTLINE")
    d.poly([(BX(2311), ay - 14.0), (BX(2311), ay - 3.2), (BX(2449), ay - 3.2), (BX(2449), ay - 14.0)], "THIN", False)
    # 顶板 220×220×10（z1774..1784）
    d.rect(BX(2270), BZ(1774), BX(2490), BZ(1784), "OUTLINE")
    # 环梁下翼缘（r2260..2500，z1784..1798）
    d.rect(BX(2260), BZ(1784), BX(2500), BZ(1798), "OUTLINE")
    # 腹板 δ12（r2360..2372）
    d.rect(BX(2360), BZ(1798), BX(2372), BZ(1976), "OUTLINE")
    # 环梁上翼缘（r2040..2500，z1976..1990）
    d.rect(BX(2040), BZ(1976), BX(2500), BZ(1990), "OUTLINE")
    # 2 列螺栓（r2288 / r2472）：头在顶板下，螺母在环梁腔内
    for r in (2380.0 - 92.0, 2380.0 + 92.0):
        bx = BX(r)
        d.rect(bx - 1.8, BZ(1760), bx + 1.8, BZ(1774), "OUTLINE")
        d.line(bx, BZ(1760), bx, BZ(1798), "OUTLINE")
        d.rect(bx - 1.8, BZ(1798), bx + 1.8, BZ(1812), "OUTLINE")
    d.dim_h(BX(2270), BZ(1774), BX(2490), BZ(1774), 384.0, "220", 3.3)
    d.dim_h(BX(2288), BZ(1760), BX(2472), BZ(1760), 372.0, "184", 3.3)
    d.leader(BX(2472), BZ(1760), 462.0, 366.0, "4×M16×45（头在板下）", 3.2)
    d.leader(BX(2472), BZ(1784), 470.0, 416.0, "下翼缘 δ14", 3.2)
    d.leader(BX(2306), 390.0, 388.0, 381.0, "支腿 □150×150×6", 3.2)
    d.leader(BX(2120), BZ(1983), 372.0, 468.0, "环梁上翼缘 δ14", 3.2)
    d.note(x0 + 8, y0, "顶板 4×φ18 孔距 184（=2×92，对称 ±92，避开管壁）；支腿顶 z1774 = 顶板底；顶板 z1774..1784；环梁下翼缘底 z1784 坐于顶板顶，接触无缝。"
                        "4×M16×45：头在顶板下（z1760..1774），螺母在环梁腔内（z1798..1812）；"
                        "环梁 = 下翼缘 φ5000/φ4520×14 + 腹板 δ12 + 上翼缘 φ5000/φ4080×14（空心环箱 h206）。", 3.3, 214)

    # --- C 柱间支撑节点（插板式）1:5 ---
    x0, y0 = 555.0, 330.0
    cell(x0, y0, "C 柱间支撑节点（插板式）1:5")
    kc = 0.2
    ax, ay = 600.0, 402.0          # ax=支腿面，ay=横撑轴线（z285）
    # 支腿（局部）：面右侧为跨内，支腿板壁画到面左侧
    d.rect(ax - 15.0, ay - 30.0, ax, ay + 56.0, "OUTLINE")
    d.line(ax - 12.0, ay - 30.0, ax - 12.0, ay + 56.0, "THIN")
    # 节点板（横撑臂+斜撑臂共用五边形，按 1:5 投影）
    gp = [(ax + s_ * kc, ay + y_ * kc) for s_, y_ in
          [(0.0, -80.0), (160.0, -80.0), (176.5, 114.1), (82.6, 243.7), (0.0, 183.8)]]
    d.poly(gp, "OUTLINE")
    # 横撑 □80（自腿面 15 起 → s=15..200 局部）水平
    d.rect(ax + 15 * kc, ay - 40 * kc, ax + 200 * kc, ay + 40 * kc, "OUTLINE")
    d.line(ax + 15 * kc, ay - 36 * kc, ax + 200 * kc, ay - 36 * kc, "THIN")
    d.line(ax + 15 * kc, ay + 36 * kc, ax + 200 * kc, ay + 36 * kc, "THIN")
    # 斜撑 □80：自 D0=(0, +85) 起，坡度 35.94°
    ang = math.radians(c["brace_diag_deg"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    D0 = (ax, ay + 85.0 * kc)

    def DP(t, w):
        return D0[0] + (t * ux + w * nx) * kc, D0[1] + (t * uy + w * ny) * kc

    Lc = 190.0
    d.poly([DP(15, -40), DP(Lc, -40), DP(Lc, 40), DP(15, 40)], "OUTLINE")
    d.poly([DP(15, -36), DP(Lc, -36), DP(Lc, 36), DP(15, 36)], "THIN", False)
    # 穿螺栓（2 颗/端）：横撑臂 s=55/115 于轴线上；斜撑臂沿斜轴 d=55/115
    for dmm in (c["brace_bolt_d1"], c["brace_bolt_d2"]):
        bx, by = ax + dmm * kc, ay
        d.circle(bx, by, 1.9, "OUTLINE")
        d.line(bx - 2.5, by, bx + 2.5, by, "CENT")
        d.line(bx, by - 2.5, bx, by + 2.5, "CENT")
        bx, by = DP(dmm, 0.0)
        d.circle(bx, by, 1.9, "OUTLINE")
        d.line(bx - 2.5, by, bx + 2.5, by, "CENT")
        d.line(bx, by - 2.5, bx, by + 2.5, "CENT")
    # 尺寸
    d.dim_h(ax, ay - 80 * kc, ax + 160 * kc, ay - 80 * kc, ay - 26.0, "160", 3.3)
    d.dim_v(ax, ay, ax, ay + 85 * kc, ax - 22.0, "85", 3.1)
    d.dim_v(ax, ay - 80 * kc, ax, ay + 80 * kc, ax - 34.0, "160", 3.1)
    # 引线标注（右侧 4 行等高排列，引线按目标点自上而下顺序布置互不交叉；文字均在分格框内）
    TLX = 682.0
    d.leader(ax + 130 * kc, ay - 40 * kc, TLX, 438.0, "横撑 □80×80×4（z285/z1675 两道）", 3.0)
    d.leader(ax + 55 * kc, ay, TLX, 452.0, "M16×110 穿螺栓（每端 2 颗 @55/115）", 3.0)
    d.leader(ax + 40 * kc, ay + 60 * kc, TLX, 466.0, "节点板 t12（横撑臂+斜撑臂整体）", 3.0)
    g4 = DP(125.0, 38.0)
    d.leader(g4[0], g4[1], TLX, 480.0, "斜撑 □80×80×4（坡度 35.94°）", 3.0)
    d.text(560.0, 472.0, "支腿 □150×150×6", 3.0)
    d.line(ax - 7.5, ay + 46.0, ax - 12.0, 466.0, "DIM")
    d.note(x0 + 8, y0 + 6, "节点板 t12 竖放于跨竖向平面，贴支腿面（s=0）向跨内伸 160、半高 80；与斜撑共用节点为横撑臂+斜撑臂"
                           "整体五边形（斜撑臂在 s=0 处竖向偏移 85 起坡，与横撑方管外皮净距≈14）。V3.0：节点板 φ18 通孔已按实体建出（36 边形近似，对边 18.0），"
                           "图中圆即孔位/螺栓。横撑/斜撑方管端面垂直杆轴平切、距腿面 15，套在节点板上（开槽插板）；每端 2×M16×110 水平穿节点板+方管两侧壁，"
                           "六角头/螺母外露。节点板与支腿车间围焊 hf6。", 3.2, 214)

    # --- D 环箍搭接 1:2 ---
    x0, y0 = 45.0, 110.0
    cell(x0, y0, "D 环箍搭接 1:2")
    ax, ay = 109.0, 202.0
    d.rect(ax, ay - 15.0, ax + 6.0, ay + 15.0, "OUTLINE")       # 环箍 −60×12
    d.rect(ax + 6.0, ay - 35.0, ax + 10.0, ay + 35.0, "OUTLINE")  # 搭接板 160×140×8
    for sy in (1, -1):
        d.circle(ax + 8.0, ay + sy * 20.0, 4.5, "OUTLINE")
        d.rect(ax + 10.0, ay + sy * 20.0 - 7.0, ax + 24.0, ay + sy * 20.0 + 7.0, "OUTLINE")
        d.line(ax + 2.0, ay + sy * 20.0, ax + 29.0, ay + sy * 20.0, "CENT")
    d.dim_v(ax, ay - 15.0, ax, ay + 15.0, ax - 14.0, "60", 3.3)
    d.dim_v(ax + 10.0, ay - 35.0, ax + 10.0, ay + 35.0, ax - 32.0, "140", 3.3)
    d.dim_v(ax + 8.0, ay - 20.0, ax + 8.0, ay + 20.0, ax - 50.0, "80", 3.3)
    d.leader(ax + 10.0, ay + 30.0, 164.0, 260.0, "搭接板 160×140×8", 3.3)
    d.leader(ax + 24.0, ay + 22.0, 164.0, 238.0, "2×M16×30（头外露）", 3.3)
    d.leader(ax, ay - 14.0, 116.0, 160.0, "环箍 −60×12 贴波峰 r2488", 3.3)
    d.note(x0 + 8, y0, "环箍 −60×12 内缘贴波峰 r2488 满焊；搭接板 160×140×8 贴环箍外圆 r2500..2508；"
                        "2×M16×30 拧入环箍，六角头外露 r2508..2522。每道环箍在 ±X 各 1 块搭接板（6 道共 12 块 / 24 套）。", 3.3, 214)

    # --- E 檐口法兰对夹 1:5 ---
    x0, y0 = 300.0, 110.0
    cell(x0, y0, "E 檐口法兰对夹 1:5（径向剖面）")
    k = 0.35
    ax, ay = 335.0, 168.0

    def EX(r):
        return ax + (r - 2300.0) * k

    def EZ(z):
        return ay + (z - 28450.0) * k

    d.rect(EX(2476), EZ(28400), EX(2488), EZ(28472), "OUTLINE")              # 筒壁波峰处 t2
    d.rect(EX(2380), EZ(28472), EX(2500), EZ(28486), "OUTLINE")             # 下片法兰 δ14
    d.rect(EX(2380), EZ(28486), EX(2500), EZ(28500), "OUTLINE")             # 上片法兰 δ14
    d.line(EX(2488), EZ(28500), EX(2300), EZ(28616), "OUTLINE")             # 伞顶板 t2（坡面）
    d.line(EX(2488), EZ(28498.5), EX(2312), EZ(28609), "THIN")              # 伞顶内表面
    bx = EX(2430)
    d.line(bx, EZ(28430), bx, EZ(28520), "OUTLINE")
    d.rect(bx - 4.2, EZ(28500), bx + 4.2, EZ(28514), "OUTLINE")             # 六角头（对边 24）
    d.rect(bx - 4.2, EZ(28458), bx + 4.2, EZ(28472), "OUTLINE")             # 螺母
    d.leader(EX(2338), EZ(28588), 420.0, 232.0, "伞顶板 t2 落上片顶 z28500", 3.2)
    d.leader(bx + 4.2, EZ(28508), 420.0, 208.0, "48×M16×55（头在伞顶下）", 3.2)
    d.leader(EX(2494), EZ(28493), 420.0, 186.0, "上片法兰 δ14", 3.2)
    d.leader(EX(2494), EZ(28480), 420.0, 164.0, "下片法兰 δ14", 3.2)
    d.leader(EX(2476), EZ(28424), 420.0, 143.0, "筒壁 t2（波峰 r2488）", 3.2)
    d.note(x0 + 8, y0, "檐口法兰：上下两片 φ5000/φ4760×14 对夹（z28472..28486..28500），螺栓圆 φ4860（r2430，位于檐口空腔、伞顶板之下，不再穿筒壁）；"
                        "伞顶板底 z28500 直接坐上片顶；48×M16×55 头在上片顶 z28500..28514、螺母在下片底 z28458..28472。", 3.3, 214)

    # --- F 顶部护栏 1:20（竖向） ---
    x0, y0 = 555.0, 110.0
    cell(x0, y0, "F 顶部护栏 1:20（径向剖面）")
    kz, kr = 0.05, 0.8
    ax, ay = 570.0, 202.0

    def FX(r):
        return ax + (r - 2400.0) * kr

    def FZ(z):
        return ay + (z - 28400.0) * kz

    d.line(FX(2420), FZ(28540.4), FX(2488), FZ(28500), "OUTLINE")           # 屋面坡面
    d.rect(FX(2476), FZ(28420), FX(2488), FZ(28472), "OUTLINE")             # 筒壁
    d.rect(FX(2488), FZ(28472), FX(2510), FZ(28500), "OUTLINE")             # 檐口法兰边
    d.rect(FX(2448), FZ(c["guard_post_z0"]), FX(2488), FZ(c["guard_top_z"] + c["guard_bar_h"] / 2.0), "OUTLINE")  # 立柱
    for zc in (c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"]):
        d.rect(FX(2488), FZ(zc - c["guard_bar_h"] / 2.0), FX(2492), FZ(zc + c["guard_bar_h"] / 2.0), "OUTLINE")
    z1, z2, z3, z4 = 28500.0, c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"]
    for za, zb, val in ((z2, z3, "450"), (z3, z4, "550")):
        d.dim_v(FX(2492), FZ(za), FX(2492), FZ(zb), 672.0, val, 3.4, ext=3.0)
    d.dim_v(676.0, FZ(z1), 676.0, FZ(z4), 688.0, "1130", 3.4, ext=3.0)
    d.text(FX(2492) + 2.0, FZ(z2) + 2.0, "z28630", 3.0, "DIM")
    d.text(FX(2492) + 2.0, FZ(z3) + 2.0, "z29080", 3.0, "DIM")
    d.text(FX(2492) + 2.0, FZ(z4) + 2.0, "z29630", 3.0, "DIM")
    d.leader(FX(2468), FZ(29450), 694.0, 250.0, "立柱 □40×40×3", 3.3)
    d.leader(FX(2492), FZ(c["guard_top_z"]), 694.0, 272.0, "环杆 −40×4 ×3 道", 3.3)
    d.leader(FX(2432), FZ(28523.8), 694.0, 186.0, "屋面（伞形仓顶坡面 i=0.594）", 3.3)
    d.note(x0 + 8, y0, "护栏（竖向 1:20，径向放大示意）：立柱 □40×40×3 共 16 根站于屋面 r2468（内缘底 z28523.8 落屋面，外缘按坡度切角满焊）；"
                        "环杆 −40×4 弧形扁钢三道 r2490（z28630 / 29080 / 29630）；+X 留 17° 门洞（两侧各 8.5°）。", 3.3, 214)

    # ================= Sheet 4  节点详图二 G–J =================
    d.new_sheet("节点详图（二）G–J", "LC-V3.0-04", "见图注", "顶盖爬梯 / 锥斗上口法兰 / 出料口法兰 / 检修门（全部螺栓连接）")

    # --- G 顶盖爬梯 1:20（沿坡展开） ---
    x0, y0 = 45.0, 330.0
    cell(x0, y0, "G 顶盖爬梯 1:20（沿坡展开）")
    kg = 0.05
    ax, ay = 70.0, 392.0
    Ls = math.hypot(c["roof_ladder_r_start"] - c["roof_ladder_r_end"],
                    c["roof_ladder_z_end"] - c["roof_ladder_z_start"])

    def GS(r):
        return ax + (c["roof_ladder_r_start"] - r) / (c["roof_ladder_r_start"] - c["roof_ladder_r_end"]) * Ls * kg

    d.line(ax - 6.0, ay, ax + Ls * kg + 6.0, ay, "OUTLINE")                 # 屋面展开线
    d.poly([(ax + 2.0, ay + 8.0), (ax + Ls * kg - 2.0, ay + 8.0),
            (ax + Ls * kg - 2.0, ay + 10.6), (ax + 2.0, ay + 10.6)], "OUTLINE")  # 斜梁 −40×12（加粗示意）
    for r in c["roof_rung_rs"]:
        xr = GS(r)
        d.rect(xr - 0.6, ay + 5.0, xr + 0.6, ay + 13.6, "OUTLINE")
    d.dim_h(ax, ay, ax + Ls * kg, ay, ay - 16.0, "斜长 %.0f（r2480→r320，水平投影 2160）" % Ls, 3.4)
    d.leader(ax + Ls * kg * 0.42, ay + 10.6, ax + 78.0, ay + 44.0, "斜梁 −40×12 ×2（平贴坡面，中线抬高 7）", 3.4)
    d.leader(GS(c["roof_rung_rs"][3]), ay + 13.6, ax + 86.0, ay + 28.0, "踏棍 □20×20 L400 ×8（坡面间距≈300）", 3.4)
    d.note(x0 + 8, y0, "顶盖爬梯：斜梁 −40×12 ×2 沿 +X 坡面平贴（起点 r2480 穿护栏 17° 门洞，终点 r320 抵顶帽根部）；"
                        "踏棍 □20×20、长 400（y=±200）共 8 根，按屋面坡度逐根抬高坐于斜梁顶，沿坡面间距≈300（水平投影 270）。", 3.3, 214)

    # --- H 锥斗上口法兰 1:5 ---
    x0, y0 = 300.0, 330.0
    cell(x0, y0, "H 锥斗上口法兰 1:50（螺栓孔放大示意）")
    kh = 1.0 / 50.0
    cx, cy = 372.0, 418.0
    d.circle(cx, cy, 2240 * kh, "OUTLINE")
    d.circle(cx, cy, 1950 * kh, "OUTLINE")
    d.circle(cx, cy, 2090 * kh, "CENT")
    for i in range(48):
        th = 2 * math.pi * i / 48
        d.circle(cx + 2090 * kh * math.cos(th), cy + 2090 * kh * math.sin(th), 1.35, "OUTLINE")
    d.line(cx - 52.0, cy, cx + 52.0, cy, "CENT")
    d.line(cx, cy - 52.0, cx, cy + 52.0, "CENT")
    d.dim_h(cx - 2240 * kh, cy - 2240 * kh, cx + 2240 * kh, cy - 2240 * kh, cy - 54.0, "φ4480（外径）", 3.3)
    d.dim_h(cx - 2090 * kh, cy, cx + 2090 * kh, cy, cy - 63.0, "48×φ18 均布 @φ4180", 3.1)
    thb = 0.6
    d.leader(cx + 2090 * kh * math.cos(thb), cy + 2090 * kh * math.sin(thb), 432.0, 452.0, "48×M16×55", 3.3)
    d.leader(cx + 12.0, cy + 2240 * kh, 430.0, 474.0, "上贴环梁上翼缘底 z1976", 3.3)
    d.note(x0 + 8, y0, "锥斗上口法兰环 φ4480/φ3900×14（z1962..1976）：上贴环梁上翼缘底 z1976；48×M16×55 由下向上，"
                        "头在法兰下 z1948..1962、螺母在环梁上翼缘顶 z1990..2004；孔 48×φ18 均布 @φ4180（7.5°）。", 3.3, 214)

    # --- I 出料口法兰 1:7 ---
    x0, y0 = 555.0, 330.0
    cell(x0, y0, "I 出料口法兰 1:7")
    ki = 1.0 / 7.0
    cx, cy = 625.0, 432.0
    d.circle(cx, cy, 340 * ki, "OUTLINE")
    d.circle(cx, cy, 196 * ki, "OUTLINE")
    d.circle(cx, cy, 200 * ki, "THIN")
    d.circle(cx, cy, 286 * ki, "CENT")
    for i in range(8):
        th = 2 * math.pi * (i + 0.5) / 8
        hx, hy = cx + 286 * ki * math.cos(th), cy + 286 * ki * math.sin(th)
        d.circle(hx, hy, 1.7, "OUTLINE")
        d.circle(hx, hy, 2.7, "THIN")
    d.line(cx - 54.0, cy, cx + 54.0, cy, "CENT")
    d.line(cx, cy - 54.0, cx, cy + 54.0, "CENT")
    d.dim_h(cx - 340 * ki, cy, cx + 340 * ki, cy, 374.0, "φ680 / φ392（外 / 内）", 3.2)
    d.dim_h(cx - 286 * ki, cy, cx + 286 * ki, cy, 363.0, "8×φ18 均布 @φ572", 3.1)
    thh = 2 * math.pi * 0.5 / 8
    d.leader(cx + 286 * ki * math.cos(thh), cy + 286 * ki * math.sin(thh), 690.0, 462.0, "8×M16×65（头下母上）", 3.3)
    d.note(x0 + 8, y0, "三片法兰 φ680/φ392×14：短管下口法兰 z116..130（出料端，8×M16×45）；短管上口法兰 z250..264 与锥斗下口法兰 z264..278 对夹"
                        "（8×M16×65，头在短管法兰下、螺母在锥斗法兰上）；孔 8×φ18 均布 @φ572，起始 22.5°。", 3.3, 214)

    # --- J 检修门 1:10 ---
    x0, y0 = 45.0, 110.0
    cell(x0, y0, "J 检修门 1:10（−X 侧外视）")
    kj = 0.1
    ax, ay = 77.0, 140.0
    d.rect(ax, ay, ax + 76.0, ay + 107.0, "OUTLINE")                # 门框 760×1070
    d.rect(ax + 6.0, ay + 6.0, ax + 70.0, ay + 101.0, "OUTLINE")    # 洞口 640×950
    d.rect(ax + 4.5, ay + 4.5, ax + 71.5, ay + 102.5, "THIN")       # 门板 670×970
    for zc in (110.0, 840.0):
        yc = ay + zc * kj
        d.rect(ax + 68.0, yc - 5.0, ax + 79.0, yc + 5.0, "OUTLINE")
        d.rect(ax + 73.0, yc - 3.0, ax + 77.0, yc + 3.0, "THIN")
    d.rect(ax + 9.0, ay + 51.0, ax + 17.0, ay + 59.0, "OUTLINE")    # 锁盒 80×80×32
    d.circle(ax + 13.0, ay + 55.0, 1.4, "OUTLINE")
    d.dim_h(ax, ay, ax + 76.0, ay, ay - 10.0, "760（框宽；洞口 640）", 3.2)
    d.dim_v(ax, ay, ax, ay + 107.0, ax - 15.0, "1070（框高；洞口 950）", 3.2)
    d.leader(ax + 76.0, ay + 101.0, 184.0, 254.0, "门框 760×1070×12", 3.3)
    d.leader(ax + 79.0, ay + 86.0, 184.0, 231.0, "2 组铰链 + φ22 销轴", 3.3)
    d.leader(ax + 70.5, ay + 58.0, 184.0, 208.0, "门板 670×970×30", 3.3)
    d.leader(ax + 17.0, ay + 55.0, 184.0, 181.0, "锁盒 80×80×32 + 锁扣", 3.3)
    d.note(x0 + 8, y0, "检修门（−X 侧）：门框 760×1070×12 贴波峰 r2488、带 640×950 洞口（z2350..3300，切 4 个整波）；"
                        "门板 670×970×30 外挂于框；2 组铰链 + 门锁盒；门框与波纹板间加 3mm 氯丁橡胶密封垫。", 3.3, 214)

    # ================= Sheet 5  技术要求 / 明细栏 / 螺栓表 =================
    d.new_sheet("技术要求、明细栏与螺栓表", "LC-V3.0-05", "—", "全部连接采用 M16 4.8 级热镀锌螺栓（孔 φ18），共 296 套")
    xx, yy = 40, 540
    d.text(xx, yy, "技术要求", 6.5)
    yy -= 12
    reqs = [
        "1. 本设备为装配式镀锌波纹钢板锥底粮仓：φ5000×H30000，8 根 □150×150×6 方管支腿（中心圆 φ4760，8×45° 径向布置），",
        "   环梁为空心环箱（下翼缘 14 + 腹板 12 + 上翼缘 14，r2040..2500），材质 Q235B，表面热镀锌 275 g/m²（GB/T 13912）。",
        "2. 焊接：E4303 焊条，未注焊缝 hf=6mm 连续角焊；法兰与筒壁、环梁三件之间全熔透或双面角焊；焊后清除飞溅、打磨。",
        "3. 螺栓连接：全部 M16 4.8 级热镀锌，孔径 φ18；拧紧扭矩 100–120 N·m（无润滑），螺栓外露不少于 2 扣；",
        "   法兰对夹面、检修门框与波纹板接触面加 3mm 氯丁橡胶密封垫；地脚锚栓 M16 埋深≥300，双螺母。",
        "4. 筒身：96 波竖向波纹板 t2，波峰 φ4976 / 波谷 φ4928，分 24 片弧板环拼，竖向搭接自攻钉（工厂冲孔，间距 200）；",
        "   中段 −X 侧 z2350..3300 切 4 个整波作检修门洞，切口打磨并涂富锌底漆两道。",
        "5. 环向加强箍 6 道 −60×12 内缘贴波峰满焊；±X 各 1 块 160×140×8 搭接板，2×M16×30 拧入环箍。",
        "6. 伞形仓顶+顶帽 t2 一体成型（扇形环拼接，搭接铆/栓），檐口与筒身通过上下两片 φ5000/φ4760×14 法兰对夹，48×M16×55。",
        "7. 顶部护栏：立柱 □40×40×3 共 16 根站于屋面 r2468（底按坡度切角满焊），环杆 −40×4 三道 r2490（z28630/29080/29630），",
        "   +X 留 17°（两侧各 8.5°）门洞；顶盖爬梯 −40×12×2 + □20×20 踏棍 ×8，起点 r2480 穿门洞抵顶帽根部。",
        "8. 外爬梯：□40×40×3 竖杆 2 根（x=2600..2640，y=±220，z300..29500），□20×20 踏棍 91 根间距 320，",
        "   通过 6 道 t10 支架（120×40）焊于环箍外缘及竖杆内侧；爬梯高出檐口 1000 作扶手。",
        "9. 锥斗 t4：上口 φ3900（z1976）法兰 φ4480/φ3900×14 与环梁上翼缘 48×M16×55 连接；",
        "   下口 φ400（z278）法兰 φ680/φ392×14 与短管上口法兰对夹 8×M16×65；短管下口法兰 8×M16×45 出料端。",
        "10. 检修门：−X 侧，门框 760×1070×12、洞口 640×950（z2350..3300）；门板 670×970×30 外挂，2 组铰链 + 门锁；",
        "    现场配移动登高平台（门坎距地 2.35m），严禁在筒壁上随意切割。",
        "11. 除锈 St2/Sa2.5 后热镀锌；现场切口、焊缝补涂富锌漆两道（干膜≥80μm）。",
        "12. 出厂前预拼装：环梁+支腿+斜撑、檐口法兰、锥斗上下口法兰应进行试拼装并编号，螺栓孔现场不得气割扩孔。",
        "13. 安装垂直度 ≤ H/1000 且 ≤30mm；筒身中心线对基础中心线偏差 ≤10mm；螺栓全部终拧后做标记。",
        "14. 柱间支撑节点板 t12（32 块）：纯横撑板 160×160 带 2×φ18 孔（距腿面 55/115），共用板五边形带 4×φ18 孔（孔位见清单第六节）；",
        "    V3.0 孔已按实体建出（正 36 边形近似，对边 18.0，共 96 孔）；孔口去毛刺，与穿螺栓同轴；柱间支撑复核见《柱间支撑复核计算书_V3.0.md》。",
    ]
    for i, s in enumerate(reqs):
        d.text(xx, yy - i * 9.0, s, 4.0)
    # 右：零件明细栏（22 行）
    tx, ty = 438, 540
    d.text(tx, ty, "零件明细栏（件号对应第 1 张）", 6.0)
    cols = [("件号", 12), ("名称", 46), ("规格 / 主要尺寸 (mm)", 170), ("数量", 18), ("材料", 32), ("备注", 84)]
    xw = [c[1] for c in cols]
    heads = [c[0] for c in cols]
    rows = [
        ("1", "波纹筒身板", "t2 热镀锌板，96 波，φ4976/φ4928，高 26482，展开宽 16201", "24 片", "Q235B 镀锌", "竖向搭接自攻钉"),
        ("2", "环向加强箍", "−60×12 展开 15670，内缘 r2488", "6 道", "Q235B 镀锌", "±X 搭接板 + 2×M16"),
        ("3", "下锥斗", "t4，上口 φ3900 下口 φ400 高 1698 锥角 44.1°", "1", "Q235B", "素线 2438"),
        ("4", "出料短管", "t4 φ400×120（z130..250）", "1", "Q235B", "上下口法兰 8×M16"),
        ("5", "短管下口法兰", "φ680/φ392×14，8×φ18 @φ572", "1", "Q235B", "出料端"),
        ("6", "伞形仓顶+顶帽", "t2，底 φ4976 顶 φ50 锥高 1300+200", "1", "Q235B 镀锌", "檐口 48×M16"),
        ("7", "檐口上/下法兰环", "φ5000/φ4760×14，48×φ18 @φ4860", "2", "Q235B", "上下对夹"),
        ("8", "方管支腿", "□150×150×6 长 1762（z12..1774）", "8", "Q235B 镀锌", "径向 8×45°"),
        ("9", "底脚板", "220×220×12，4×φ18 @±92", "8", "Q235B", "M16 地脚锚栓"),
        ("10", "锥斗上口法兰环", "φ4480/φ3900×14，48×φ18 @φ4180", "1", "Q235B", "与环梁 48×M16"),
        ("11", "短管上口法兰环", "φ680/φ392×14，8×φ18 @φ572", "1", "Q235B", "与下口法兰对夹"),
        ("12", "支腿顶环梁", "下翼缘 φ5000/φ4520×14 + 腹板 t12 + 上翼缘 φ5000/φ4080×14（h206）", "1", "Q235B", "空心环箱 ~1.6t"),
        ("13", "柱间支撑（横撑+斜撑）", "横撑 □80×80×4 L1653 ×16（z285/1675）；斜撑 □80×80×4 L2049 ×8（z370→1590，35.94°）", "24 根", "Q235B 镀锌", "每跨上/下横撑+1 斜撑"),
        ("14", "支撑节点板 + 穿螺栓", "节点板 t12 160×160 ×16 + 五边形×16；M16×110 穿螺栓（2 颗/端）", "32 块", "Q235B", "插板式；φ18 孔 96 个已建；96 套 M16×110"),
        ("15", "顶部护栏", "环杆 −40×4 弧 r2490 ×3；立柱 □40×40×3 ×16", "1 套", "Q235B 镀锌", "+X 留 17° 门洞"),
        ("16", "顶盖爬梯", "斜梁 −40×12×2 + 踏棍 □20×20 L400 ×8", "1 副", "Q235B 镀锌", "坡面间距 300"),
        ("17", "外爬梯", "竖杆 □40×40×3 ×2 长 29200 + 踏棍 □20×20 L400 ×91 + 支架 12", "1 副", "Q235B 镀锌", "间距 320"),
        ("18", "检修门", "门框 760×1070×12（洞 640×950）+ 门板 670×970×30 + 2 铰链 + 锁", "1 扇", "Q235B", "−X 侧"),
        ("19", "环箍搭接板", "160×140×8，2×φ18 @80", "12", "Q235B 镀锌", "2×M16×30"),
        ("20", "支腿顶连接板", "220×220×10，4×φ18 @±92", "8", "Q235B", "4×M16×45"),
        ("21", "锥斗下口法兰环", "φ680/φ392×14，8×φ18 @φ572", "1", "Q235B", "与短管上口对夹"),
        ("22", "螺栓（M16 4.8 级）", "×30/×45/×55/×65/×110 热镀锌", "296 套", "4.8 级", "见螺栓表"),
    ]
    ytop = 522.0
    rh = 12.0
    xs = [tx]
    for w in xw:
        xs.append(xs[-1] + w)
    d.rect(xs[0], ytop - rh, xs[-1], ytop, "FRAME")
    for i, h in enumerate(heads):
        d.text((xs[i] + xs[i + 1]) / 2.0, ytop - rh + 3.8, h, 4.0, "TEXT", "center")
        if i:
            d.line(xs[i], ytop - rh, xs[i], ytop - rh - rh * len(rows), "THIN")
    for r_i, row in enumerate(rows):
        y = ytop - rh * (r_i + 2)
        d.line(xs[0], y, xs[-1], y, "THIN")
        for c_i, v in enumerate(row):
            d.text(xs[c_i] + 1.6, y + 3.3, str(v), 3.4)
    d.text(tx, ytop - rh * (len(rows) + 2) - 8, "注：数量为 1 台份；重量按真实截面核算，详见《下料与螺栓清单_V3.0.md》（净重 %.3f t）。" % (weight_table(c)[1] / 1000.0), 3.8)

    # 左下：螺栓表
    bx, by = 40, 60
    d.text(bx, by + 130, "螺栓统计表（M16 4.8 级热镀锌，孔 φ18）", 5.8)
    bcols = [("部位", 120), ("规格", 40), ("每处", 22), ("处数", 22), ("套数", 26), ("备注", 110)]
    bxs = [bx]
    for _, w in bcols:
        bxs.append(bxs[-1] + w)
    bt = bolt_table(c)
    y = by + 118
    d.rect(bxs[0], y - 10, bxs[-1], y, "FRAME")
    for i, (nm, _) in enumerate(bcols):
        d.text((bxs[i] + bxs[i + 1]) / 2.0, y - 7.5, nm, 4.0, "TEXT", "center")
    for k_, row in enumerate(bt):
        y2 = y - 10 - 9 * (k_ + 1)
        for i, v in enumerate(row):
            d.text(bxs[i] + 1.5, y2 + 2.2, str(v), 3.7)
        d.line(bxs[0], y2, bxs[-1], y2, "THIN")
    for v in bxs:
        d.line(v, y, v, y - 10 - 9 * len(bt), "THIN")
    d.text(bx, y - 10 - 9 * len(bt) - 8, "合计 %d 套（模型内共 536 个六角头/螺母实体：地脚 32 单螺母、顶板 32 头+32 螺母、柱间支撑 96 套×2、檐口 48 头+48 螺母、环箍 24 头、锥斗上口 48 头+48 螺母、出料 16 套、斜撑/横撑旧 64 已取消）" % sum(r[4] for r in bt), 3.5)
    d.save(path)


def build_flat_dxf(path, c):
    """下料展开图 DXF：锥斗/伞顶/顶帽扇形展开 + 短管/环箍条料 + 说明。"""
    d = Dwg()
    d.new_sheet("下料展开图", "LC-V3.0-06", "见图注", "锥斗 / 伞顶 / 顶帽扇形环展开 + 短管 / 环箍条料展开（比例见各项，尺寸以标注为准）")

    def sector(cx, cy, Ro, Ri, ang, scale):
        a0 = 90.0 - ang / 2.0
        a1 = 90.0 + ang / 2.0
        n = max(24, int(ang / 2))
        pts = []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.append((cx + Ro * scale * math.cos(a), cy + Ro * scale * math.sin(a)))
        for i in range(n, -1, -1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.append((cx + Ri * scale * math.cos(a), cy + Ri * scale * math.sin(a)))
        d.poly(pts, "OUTLINE")
        # 拼接母线（两条径向线，THIN 示意）
        for aa in (a0, a1):
            d.line(cx + Ri * scale * math.cos(math.radians(aa)), cy + Ri * scale * math.sin(math.radians(aa)),
                   cx + Ro * scale * math.cos(math.radians(aa)), cy + Ro * scale * math.sin(math.radians(aa)), "THIN")
        return pts

    # ① 下锥斗 1:25
    r_top, r_bot = c["hopper_top_r"], c["hopper_outlet_r"]
    slant = math.hypot(c["hop_h"], r_top - r_bot)
    Ro, Ri, ang = gs._sector_blank(slant, r_top, r_bot)
    sector(170, 330, Ro, Ri, ang, 1 / 25.0)
    d.text(170, 272, "① 下锥斗板 t4 展开（1:25）", 5.0, "TEXT", "center")
    d.text(170, 264, "外弧 R%.0f / 内弧 r%.0f / 展开角 %.1f° / 素线 %.0f / 板宽 %.0f" % (Ro, Ri, ang, slant, r_top - r_bot), 3.6, "TEXT", "center")

    # ② 伞形仓顶板 1:30
    s1 = math.hypot(c["roof_height"], c["r_crest"] - c["cap_radius"])
    Ro1, Ri1, ang1 = gs._sector_blank(s1, c["r_crest"], c["cap_radius"])
    sector(440, 340, Ro1, Ri1, ang1, 1 / 30.0)
    d.text(440, 266, "② 伞形仓顶板 t2 展开（1:30）", 5.0, "TEXT", "center")
    d.text(440, 258, "外弧 R%.0f / 内弧 r%.0f / 展开角 %.1f° / 素线 %.0f / 板宽 %.0f" % (Ro1, Ri1, ang1, s1, c["r_crest"] - c["cap_radius"]), 3.6, "TEXT", "center")

    # ③ 顶帽 1:10
    s2 = math.hypot(c["cap_height"], c["cap_radius"] - 25.0)
    Ro2, Ri2, ang2 = gs._sector_blank(s2, c["cap_radius"], 25.0)
    sector(700, 430, Ro2, Ri2, ang2, 1 / 10.0)
    d.text(700, 380, "③ 顶帽 t2 展开（1:10）", 5.0, "TEXT", "center")
    d.text(700, 372, "R%.0f / r%.0f / %.1f° / 素线 %.0f" % (Ro2, Ri2, ang2, s2), 3.6, "TEXT", "center")

    # ④ 出料短管 1:20（矩形展开）
    rm = c["hopper_outlet_r"] - c["hopper_t"] / 2.0
    L = 2 * math.pi * rm
    H = c["z_out1"] - c["z_out0"]
    k4 = 1 / 20.0
    x4, y4 = 560.0, 118.0
    d.rect(x4, y4, x4 + L * k4, y4 + H * k4, "OUTLINE")
    d.dim_h(x4, y4, x4 + L * k4, y4, y4 - 9.0, "π×396 = %.0f" % L, 3.3)
    d.dim_v(x4 + L * k4, y4, x4 + L * k4, y4 + H * k4, x4 + L * k4 + 12.0, "120", 3.3)
    d.text(x4 + L * k4 / 2, y4 + 16, "④ 出料短管 t4 展开（1:20）", 4.4, "TEXT", "center")

    # ⑤ 环箍条料 1:25
    rn = c["r_hoop_in"] + c["hoop_t"] / 2.0
    Lh = 2 * math.pi * rn
    k5 = 1 / 25.0
    x5, y5 = 60.0, 182.0
    d.rect(x5, y5, x5 + Lh * k5, y5 + c["hoop_h"] * k5, "OUTLINE")
    d.dim_h(x5, y5 + c["hoop_h"] * k5, x5 + Lh * k5, y5 + c["hoop_h"] * k5, 200.0, "展开长 π×2494 = %.0f" % Lh, 3.3)
    d.text(x5 + Lh * k5 / 2, y5 - 8, "⑤ 环向加强箍 −60×12 展开条料（1:25，宽 60，共 6 道；展开长 %.0f）" % Lh, 4.4, "TEXT", "center")

    # 说明
    d.text(40, 90, "注：1. 展开尺寸按中性层计算，未计咬口/搭接余量；下料前按工艺加放 5~10mm 修边余量。", 3.8)
    d.text(40, 82, "2. 锥斗、伞顶、顶帽按整圈 1 张料下料，可沿母线分 2 片拼接（拼缝相互错开 90° 后满焊打磨）。", 3.8)
    d.text(40, 74, "3. 筒身波纹板：96 波、展开净宽 16201 × 高 26482（t2），分 24 片弧板（每片 4 波）环向搭接；中段 −X 侧 4 波×950 高开检修门洞。", 3.8)
    d.text(40, 66, "4. 环箍搭接板、斜撑连接板、法兰、底脚板、顶板、护栏、爬梯等按第 3、4 张节点详图与第 5 张明细栏下料。", 3.8)
    d.text(40, 58, "5. 全部 Q235B，热镀锌锌层 ≥275 g/m²；现场切口、焊缝补涂富锌漆两道（干膜≥80μm）。", 3.8)
    d.save(path)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", required=True); ap.add_argument("--sw-mass", type=float, default=11818.269)
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    c = gs.derive()
    p1 = os.path.join(args.outdir, "下料与螺栓清单_V3.0.md")
    with open(p1, "w", encoding="utf-8", newline="\n") as f:
        f.write(gen_md(c, args.sw_mass))
    p2 = os.path.join(args.outdir, "装配图与连接节点详图_V3.0.dxf")
    build_dxf(p2, c)
    p3 = os.path.join(args.outdir, "下料展开图_V3.0.dxf")
    build_flat_dxf(p3, c)
    # V3.0 柱间支撑复核计算书（初版，示例输入） + 输入参数 JSON
    p4 = os.path.join(args.outdir, "柱间支撑复核计算书_V3.0.md")
    p5 = os.path.join(args.outdir, "柱间支撑复核输入参数_V3.0.json")
    import brace_check
    res = brace_check.write_report(p4, c, mass_kg=args.sw_mass, params_json_path=p5)
    print("calc: checks=%d all_ok=%s F=%.2f kN N=%.3f kN governing=%.1f%% reserve=%.2fx" % (
        len(res["checks"]), all(x[4] for x in res["checks"]), res["loads"]["F"], res["loads"]["N_d"],
        res["governing_ratio"] * 100.0, res["reserve_ratio"]))
    rows, wsum = weight_table(c)
    print("weight sum", wsum, "sw", args.sw_mass, "diff%", round((wsum - args.sw_mass) / args.sw_mass * 100, 2))
    for p in (p1, p2, p3, p4, p5):
        print("written:", p, os.path.getsize(p))


if __name__ == "__main__":
    main()
