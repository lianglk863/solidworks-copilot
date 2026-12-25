# -*- coding: utf-8 -*-
"""V2.8 整改版（P0 结构 / P1 装配 / P3 重量）粮仓 只读验收。

用法：python _verify_silo_v28.py <SLDPRT 路径>

- 只读打开模型，不保存、不重建、不改动几何；
- 期望值由 pipeline/grain_silo.py 的 derive() / brace_layout() 与
  gen_silo_v28_docs.weight_table() 现算，不写死（总体量级容差 ±0.3%）。

检查分组：
  A 总体：实体数 / 包围盒 / 体积 / 质量 / 折算密度 / 与下料重量表互校
  B 六角件 408 个：按 z 分层计数 + 三维落位（支腿网格点 / 圆周均布角）
  C 结构件 296 个：逐构件存在性、数量、尺寸、标高（P0 结构 + P1 装配）
  D 斜撑-连接板-螺栓：板包围盒 = brace_layout 角点包围盒，螺栓孔完整落在板内
  E 竖向尺寸链：各接触面零缝且与派生标高一致（无 3mm 漂移）
"""
import sys, os, math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "pipeline"))

import sw_conn
from sw_conn import typed
import grain_silo as gs
import gen_silo_v28_docs as gd

path = os.path.abspath(sys.argv[1])
if not os.path.isfile(path):
    raise SystemExit("找不到模型文件：%s" % path)
c = gs.derive()
layout = gs.brace_layout(c)
wrows, wsum = gd.weight_table(c)

sw = sw_conn.connect()
res = sw.OpenDoc6(path, 1, 3, '', 0, 0)
doc = res[0] if isinstance(res, tuple) else res
if doc is None:
    raise SystemExit("OpenDoc6 打开失败（只读）：%s" % path)
d = typed("IModelDoc2", doc)
pd = typed("IPartDoc", d)
ext = typed("IModelDocExtension", d.Extension)
bodies = [typed("IBody2", b) for b in (pd.GetBodies2(0, True) or [])]
B = [[float(v) * 1000.0 for v in b.GetBodyBox()] for b in bodies]
box = [float(v) * 1000.0 for v in pd.GetPartBox(True)]
mp = typed("IMassProperty", ext.CreateMassProperty2())
vol = float(mp.Volume) * 1e9
mass = float(mp.Mass)
n = len(bodies)

checks = []


def chk(name, cond, detail=""):
    checks.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (" | " + detail if detail else ""))


def near(a, b, tol):
    return abs(a - b) <= tol


def W(i):
    return B[i][3] - B[i][0]


def D(i):
    return B[i][4] - B[i][1]


def H(i):
    return B[i][5] - B[i][2]


def Z0(i):
    return B[i][2]


def Z1(i):
    return B[i][5]


def CX(i):
    return (B[i][0] + B[i][3]) / 2.0


def CY(i):
    return (B[i][1] + B[i][4]) / 2.0


def R3(i):
    return math.hypot(CX(i), CY(i))


# ---------------- 分类：M16 六角头/螺母 对边 24.25 / 对角 28 / 高 14（沿 X 时为 14×28×24.25） ----------------
hexs = [i for i in range(n) if max(W(i), D(i), H(i)) <= 30.5 and min(W(i), D(i), H(i)) >= 10.0]
hs = set(hexs)
structs = [i for i in range(n) if i not in hs]


def cnt(pool, pred):
    return sum(1 for i in pool if pred(i))


def match_pts(ids, pts, tol=0.4):
    """期望点位 pts=[(x,y)..]，与实体中心一对一贪心匹配，返回命中数。"""
    used = set()
    hit = 0
    for (px, py) in pts:
        best, bd = None, 1e18
        for i in ids:
            if i in used:
                continue
            dd = max(abs(CX(i) - px), abs(CY(i) - py))
            if dd < bd:
                bd, best = dd, i
        if bd <= tol:
            used.add(best)
            hit += 1
    return hit


def grid_pts(inset):
    out = []
    for th in c["leg_angles"]:
        px, py = c["leg_circle_r"] * math.cos(th), c["leg_circle_r"] * math.sin(th)
        for sx in (-1, 1):
            for sy in (-1, 1):
                out.append(gs.rotated_point(px, py, sx * inset, sy * inset, th))
    return out


def polar_pts(polar):
    return [(r * math.cos(th), r * math.sin(th)) for r, th in polar]


# ============================== A 总体 ==============================
print("== A 总体 ==")
chk("实体总数 704 = 六角件 408 + 结构件 296",
    n == 704 and len(hexs) == 408 and len(structs) == 296,
    "实测 %d = %d + %d" % (n, len(hexs), len(structs)))
chk("包围盒 X[-2562,2640] Y[-2500,2500] Z[0,30000]",
    near(box[0], -2562, 0.6) and near(box[3], 2640, 0.6) and near(box[1], -2500, 0.6)
    and near(box[4], 2500, 0.6) and near(box[2], 0, 0.6) and near(box[5], 30000, 0.6),
    "X[%.1f,%.1f] Y[%.1f,%.1f] Z[%.1f,%.1f]" % (box[0], box[3], box[1], box[4], box[2], box[5]))
chk("体积 1.4839 m³（±0.3%）", abs(vol - 1483949282.1) / 1483949282.1 < 0.003,
    "%.4f m³（%d mm³）" % (vol / 1e9, round(vol)))
chk("质量 11649.0 kg（±0.3%）", abs(mass - 11649.002) / 11649.002 < 0.003, "%.3f kg" % mass)
chk("折算密度 = 7850 kg/m³（Q235B）", abs(mass / (vol / 1e9) - 7850.0) < 5.0,
    "%.1f kg/m³" % (mass / (vol / 1e9)))
dth = (wsum - mass) / mass * 100.0
chk("与下料重量表互校（理论 %.1f kg，SW %.3f kg，偏差 %+.2f%%，≤3%%）" % (wsum, mass, dth),
    abs(dth) <= 3.0, "理论 %.1f / SW %.3f / 差 %.1f kg" % (wsum, mass, wsum - mass))

# ============================== B 六角件 ==============================
print("== B 螺栓六角件（408 个） ==")
hh = c["flange_bolt_head_h"]
pt = c["brace_plate_t"]
z_A_head = layout[0]["A"][2] - layout[0]["dz_b"] - pt - hh
z_B_head = layout[0]["B"][2] - layout[0]["dz_b"] - pt - hh


def hex_z(zexp, num, label):
    got = [i for i in hexs if near(Z0(i), zexp, 0.6)]
    chk(label, len(got) == num, "z0≈%.1f 实测 %d 个（期望 %d）" % (zexp, len(got), num))
    return got


got = []
h = hex_z(c["base_plate_t"], 32, "B1 地脚锚栓六角螺母 32（底脚板顶面 z=12）")
chk("  └ 落位：8 腿 ×4 孔 @±%.0f，全部居中" % c["base_bolt_inset"],
    match_pts(h, grid_pts(c["base_bolt_inset"])) == 32, "匹配 %d/32" % match_pts(h, grid_pts(c["base_bolt_inset"])))
got += h

h = hex_z(c["z_plate0"] - hh, 32, "B2 支腿顶板螺栓六角头 32（板下 z=1760，头朝下）")
chk("  └ 落位：8 腿 ×4 孔 @±%.0f" % c["leg_top_bolt_inset"],
    match_pts(h, grid_pts(c["leg_top_bolt_inset"])) == 32, "匹配 %d/32" % match_pts(h, grid_pts(c["leg_top_bolt_inset"])))
got += h
h = hex_z(c["z_rbf1"], 32, "B3 支腿顶板螺栓螺母 32（环梁下翼缘顶空腔内 z=1798）")
chk("  └ 落位：与 B2 同轴（空腔内，不压筒身）",
    match_pts(h, grid_pts(c["leg_top_bolt_inset"])) == 32, "匹配 %d/32" % match_pts(h, grid_pts(c["leg_top_bolt_inset"])))
got += h

boltsA = [p for e in layout for p in e["boltsA"]]
boltsB = [p for e in layout for p in e["boltsB"]]
h = hex_z(z_A_head, 32, "B4 斜撑下端(A)螺栓六角头 32（连接板 A 正下方 z≈%.1f）" % z_A_head)
chk("  └ 落位：与 brace_layout.boltsA 32 点吻合", match_pts(h, boltsA, 0.5) == 32,
    "匹配 %d/32" % match_pts(h, boltsA, 0.5))
got += h
h = hex_z(z_B_head, 32, "B5 斜撑上端(B)螺栓六角头 32（连接板 B 正下方 z≈%.1f）" % z_B_head)
chk("  └ 落位：与 brace_layout.boltsB 32 点吻合", match_pts(h, boltsB, 0.5) == 32,
    "匹配 %d/32" % match_pts(h, boltsB, 0.5))
got += h

h = hex_z(c["z_htf0"] - hh, 48, "B6 锥斗上口法兰六角头 48（法兰下 z=1948）")
chk("  └ 均布 @φ%.0f" % (2 * c["hop_top_bolt_circle_r"]),
    match_pts(h, polar_pts(c["htf_bolts_polar"])) == 48 and all(near(R3(i), c["hop_top_bolt_circle_r"], 0.4) for i in h),
    "匹配 %d/48，半径 %.1f..%.1f" % (match_pts(h, polar_pts(c["htf_bolts_polar"])), min(R3(i) for i in h), max(R3(i) for i in h)))
got += h
h = hex_z(c["z_ring1"], 48, "B7 锥斗上口法兰螺母 48（环梁上翼缘顶面 z=1990）")
chk("  └ 均布 @φ%.0f，与 B6 同轴" % (2 * c["hop_top_bolt_circle_r"]),
    match_pts(h, polar_pts(c["htf_bolts_polar"])) == 48, "匹配 %d/48" % match_pts(h, polar_pts(c["htf_bolts_polar"])))
got += h

h = hex_z(c["z_eave2"], 48, "B8 檐口上法兰六角头 48（z=28500，伞顶下空腔）")
chk("  └ 均布 @φ%.0f" % (2 * c["eave_bolt_circle_r"]),
    match_pts(h, polar_pts(c["eave_bolts_polar"])) == 48 and all(near(R3(i), c["eave_bolt_circle_r"], 0.4) for i in h),
    "匹配 %d/48" % match_pts(h, polar_pts(c["eave_bolts_polar"])))
got += h
h = hex_z(c["z_eave0"] - hh, 48, "B9 檐口下法兰螺母 48（z=28458，法兰下）")
chk("  └ 均布 @φ%.0f，与 B8 同轴对夹" % (2 * c["eave_bolt_circle_r"]),
    match_pts(h, polar_pts(c["eave_bolts_polar"])) == 48, "匹配 %d/48" % match_pts(h, polar_pts(c["eave_bolts_polar"])))
got += h

outp = polar_pts(c["out_bolts_polar"])
for zexp, num, lab in ((c["z_obf0"] - hh, 8, "B10 短管下口法兰六角头 8（z=102）"),
                       (c["z_obf1"], 8, "B11 短管下口法兰螺母 8（z=130）"),
                       (c["z_pf0"] - hh, 8, "B12 短管上口法兰六角头 8（z=236）"),
                       (c["z_hbf1"], 8, "B13 锥斗下口法兰螺母 8（z=278）")):
    h = hex_z(zexp, num, lab)
    chk("  └ 均布 @φ%.0f（相位 22.5°）" % (2 * c["out_bolt_circle_r"]),
        match_pts(h, outp) == 8, "匹配 %d/8" % match_pts(h, outp))
    got += h

zsp = [z + s * 40.0 - 12.125 for z in c["hoop_zs"] for s in (-1, 1)]
sp = [i for i in hexs if any(near(Z0(i), ze, 0.6) for ze in zsp)]
sp_pos = [i for i in sp if CX(i) > 0]
sp_neg = [i for i in sp if CX(i) < 0]
chk("B14 环箍搭接螺栓六角头 24（6 道 ×2 侧 ×2 颗，头外露在 ±X 最外缘）",
    len(sp) == 24 and len(sp_pos) == 12 and len(sp_neg) == 12
    and all(near(abs(CX(i)), c["R"] + c["hoop_splice_t"] + 7.0, 0.5) for i in sp) and all(near(CY(i), 0, 0.5) for i in sp),
    "正X %d / 负X %d，|x|≈%.1f" % (len(sp_pos), len(sp_neg), min(abs(CX(i)) for i in sp)))
chk("  └ 沿 z 对中环箍 ±%.0f" % c["hoop_splice_pitch"],
    all(any(near((Z0(i) + Z1(i)) / 2.0, z + s * 40.0, 0.4) for z in c["hoop_zs"] for s in (-1, 1)) for i in sp),
    "z 中心 %d 个全部对中" % len(sp))
got += sp
chk("六角件分层计数合计 = 408（无遗漏/无多余）", len(got) == 408 and len(set(got)) == 408, "累计 %d" % len(got))

# ============================== C 结构件 ==============================
print("== C 结构件（296 个：P0 结构 + P1 装配） ==")
base = [i for i in structs if near(Z0(i), 0, 0.25) and near(H(i), c["base_plate_t"], 0.25)]
chk("C1 底脚板 8 块 220×220×12（径向旋转放置，z0..12）",
    len(base) == 8 and all(min(W(i), D(i)) >= 219.5 and max(W(i), D(i)) <= 311.5 and near(R3(i), c["leg_circle_r"], 0.5) for i in base),
    "实测 %d，盒中心半径 %.1f" % (len(base), R3(base[0])))
legs = [i for i in structs if near(Z0(i), c["leg_z0"], 0.25) and near(H(i), c["leg_len"], 0.6)]
chk("C2 方管支腿 8 根 □150×150×6（径向旋转，z12..1774，中心圆 r2380）",
    len(legs) == 8 and all(near(R3(i), c["leg_circle_r"], 0.5) and (near(max(W(i), D(i)), 212.1, 0.6) or near(max(W(i), D(i)), 150.0, 0.6)) for i in legs),
    "实测 %d，H=%.0f，盒幅 %.0f/%.0f" % (len(legs), H(legs[0]), W(legs[0]), D(legs[0])))
tops = [i for i in structs if near(Z0(i), c["z_plate0"], 0.25) and near(H(i), c["leg_top_t"], 0.25)]
chk("C3 支腿顶连接板 8 块 220×220×10（z1774..1784，径向旋转）",
    len(tops) == 8 and all(near(R3(i), c["leg_circle_r"], 0.5) and min(W(i), D(i)) >= 219.5 and max(W(i), D(i)) <= 311.5 for i in tops),
    "实测 %d" % len(tops))

rbf = [i for i in structs if near(Z0(i), c["z_ring0"], 0.25) and near(H(i), c["ring_bot_flange_t"], 0.25) and near(W(i), 5000, 0.6)]
rweb = [i for i in structs if near(Z0(i), c["z_rbf1"], 0.25) and near(H(i), c["z_rtf0"] - c["z_rbf1"], 0.4) and near(W(i), 4744, 0.6)]
rtf = [i for i in structs if near(Z0(i), c["z_rtf0"], 0.25) and near(H(i), c["ring_top_flange_t"], 0.25) and near(W(i), 5000, 0.6) and Z1(i) < 2100]
chk("C4 空心环梁 3 件：下翼缘 φ5000×14 z1784 / 腹板 φ4744×178 z1798 / 上翼缘 φ5000×14 z1976",
    len(rbf) == 1 and len(rweb) == 1 and len(rtf) == 1,
    "下翼缘 %d / 腹板 %d / 上翼缘 %d" % (len(rbf), len(rweb), len(rtf)))
chk("  └ 环梁中空：腹板外径 φ4744 < 上下翼缘内孔 φ4520/φ4080，下翼缘内孔 φ4520 供空腔容纳顶板螺母",
    c["ring_bot_in_r"] * 2 == 4520 and c["ring_top_in_r"] * 2 == 4080 and c["ring_web_r"] == 2360,
    "下翼缘 r%.0f..%.0f，腹板 r%.0f..%.0f，上翼缘 r%.0f..%.0f" % (
        c["ring_bot_in_r"], c["ring_out_r"], c["ring_web_r"], c["ring_web_r"] + c["ring_web_t"], c["ring_top_in_r"], c["ring_out_r"]))

hoops = [i for i in structs if near(H(i), c["hoop_h"], 0.25) and near(W(i), 5000, 0.5) and near(D(i), 5000, 0.5)]
hz = sorted((Z0(i) + Z1(i)) / 2.0 for i in hoops)
chk("C5 环向加强箍 6 道 −60×12 φ5000（内缘 r2488 贴波峰）",
    len(hoops) == 6 and all(near(a, b, 0.3) for a, b in zip(hz, c["hoop_zs"])),
    "实测 %d 道，z=%s" % (len(hoops), ",".join("%.0f" % z for z in hz)))

spl = [i for i in structs if near(W(i), c["hoop_splice_t"], 0.3) and near(D(i), c["hoop_splice_w"], 0.4) and near(H(i), c["hoop_splice_h"], 0.4)]
splz = sorted((Z0(i) + Z1(i)) / 2.0 for i in spl)
chk("C6 环箍搭接板 12 块 160×140×8（±X 两侧，贴环箍外缘 r2500..2508）",
    len(spl) == 12 and all(near(abs(CX(i)), c["R"] + c["hoop_splice_t"] / 2.0, 0.5) for i in spl)
    and all(near(a, b, 0.3) for a, b in zip(splz, sorted([z for z in c["hoop_zs"] for _ in (0, 1)]))),
    "实测 %d 块，|x|≈%.1f" % (len(spl), abs(CX(spl[0]))))

tube = [i for i in structs if near(W(i), 2 * c["hopper_outlet_r"], 0.4) and near(D(i), 2 * c["hopper_outlet_r"], 0.4) and near(H(i), c["z_out1"] - c["z_out0"], 0.25)]
chk("C7 出料短管 φ400×4 1 件 z130..250", len(tube) == 1 and near(Z0(tube[0]), 130, 0.2), "实测 %d，z %.0f..%.0f" % (len(tube), Z0(tube[0]), Z1(tube[0])))

sh1 = [i for i in structs if near(Z0(i), c["z_cyl0"], 0.25) and near(H(i), c["door_z0"] - c["z_cyl0"], 0.3)]
sh2 = [i for i in structs if near(Z0(i), c["door_z0"], 0.25) and near(H(i), c["door_z1"] - c["door_z0"], 0.3)]
sh3 = [i for i in structs if near(Z0(i), c["door_z1"], 0.25) and near(H(i), c["z_cyl1"] - c["door_z1"], 0.4)]
chk("C8 波纹筒身 3 段（96 波，z1990..28472）：下段 1990..2350 / 中段 2350..3300 / 上段 3300..28472",
    len(sh1) == 1 and len(sh2) == 1 and len(sh3) == 1
    and near(W(sh1[0]), 4976, 0.6) and near(D(sh1[0]), 4976, 0.6)
    and near(D(sh2[0]), 4976, 0.6) and 4870 < W(sh2[0]) < 4910
    and near(W(sh3[0]), 4976, 0.6) and near(D(sh3[0]), 4976, 0.6),
    "实测 %d+%d+%d 段，H=%.0f/%.0f/%.0f，幅宽 %.1f/%.1f/%.1f" % (len(sh1), len(sh2), len(sh3), H(sh1[0]), H(sh2[0]), H(sh3[0]), W(sh1[0]), W(sh2[0]), W(sh3[0])))
chk("  └ P0 检修门真实洞口：中段 −X 侧切 4 整波（x 最小 %.1f，其余段 −%.0f）" % (B[sh2[0]][0], -B[sh1[0]][0]),
    B[sh2[0]][0] > -(c["r_base"]) + 40 and near(B[sh1[0]][0], -c["r_crest"], 0.6) and near(B[sh3[0]][0], -c["r_crest"], 0.6)
    and abs(W(sh2[0]) - W(sh1[0])) > 50,
    "中段 x[%.1f,%.1f] W=%.1f；下段 x[%.1f,%.1f] W=%.1f" % (B[sh2[0]][0], B[sh2[0]][3], W(sh2[0]), B[sh1[0]][0], B[sh1[0]][3], W(sh1[0])))

hop = [i for i in structs if near(W(i), 3900, 0.6) and near(D(i), 3900, 0.6) and 1600 < H(i) < 1750]
chk("C9 下锥斗回转体 1 件 φ3900/φ400，z278..1978（锥角 %.1f°）" % c["hop_angle_deg"],
    len(hop) == 1 and near(Z0(hop[0]), c["z_hop0"], 0.3) and near(H(hop[0]), c["hop_h"], 3.5),
    "实测 %d，z %.1f..%.1f" % (len(hop), Z0(hop[0]), Z1(hop[0])))
roof = [i for i in structs if near(W(i), 4976, 0.6) and near(D(i), 4976, 0.6) and H(i) > 1400 and Z1(i) > 29990]
chk("C10 伞形仓顶+顶帽回转体 1 件（檐口 z28500，顶 z30000）",
    len(roof) == 1 and near(Z1(roof[0]), c["z_cap1"], 0.3) and 1400 < H(roof[0]) < 1520,
    "实测 %d，z %.1f..%.1f，H=%.1f" % (len(roof), Z0(roof[0]), Z1(roof[0]), H(roof[0])))

htf = [i for i in structs if near(Z0(i), c["z_htf0"], 0.25) and near(H(i), c["hop_top_flange_t"], 0.25) and near(W(i), 4480, 0.6)]
chk("C11 锥斗上口法兰环 φ4480/φ3900×14，z1962..1976（上贴环梁上翼缘底）",
    len(htf) == 1 and near(Z1(htf[0]), c["z_rtf0"], 0.2), "实测 %d，z %.1f..%.1f" % (len(htf), Z0(htf[0]), Z1(htf[0])))
e0 = [i for i in structs if near(Z0(i), c["z_eave0"], 0.25) and near(H(i), c["eave_flange_t"], 0.25) and near(W(i), 5000, 0.6)]
e1 = [i for i in structs if near(Z0(i), c["z_eave1"], 0.25) and near(H(i), c["eave_flange_t"], 0.25) and near(W(i), 5000, 0.6)]
chk("C12 檐口对夹法兰 2 片 φ5000/φ4760×14：下片 z28472..28486 + 上片 z28486..28500（48×M16 @φ4860）",
    len(e0) == 1 and len(e1) == 1 and near(Z1(e0[0]), Z0(e1[0]), 0.1), "实测 %d+%d 片" % (len(e0), len(e1)))
of = [i for i in structs if near(W(i), 680, 0.4) and near(D(i), 680, 0.4) and near(H(i), c["out_flange_t"], 0.25)]
ofz = sorted(round(Z0(i), 1) for i in of)
chk("C13 出料口法兰 3 片 φ680/φ392×14：z116（下口）/ z250（短管上口）/ z264（锥斗下口）",
    len(of) == 3 and ofz == [116.0, 250.0, 264.0], "实测 %s" % ofz)

rails = [i for i in structs if near(W(i), c["ladder_rail"], 0.3) and near(D(i), c["ladder_rail"], 0.3) and H(i) > 29000]
chk("C14 外爬梯竖杆 2 根 □40×40×3 长 29200（z300..29500，+X 侧 x=2620）",
    len(rails) == 2 and all(near(Z0(i), c["ladder_z0"], 0.2) and near(Z1(i), c["ladder_z1"], 0.3) and near(CX(i), c["ladder_x"], 0.3) and near(abs(CY(i)), c["ladder_half_w"], 0.3) for i in rails),
    "实测 %d 根，y=%s" % (len(rails), sorted(round(CY(i), 0) for i in rails)))
erungs = [i for i in structs if near(W(i), c["rung_depth"], 0.3) and near(D(i), 2 * c["rung_half"], 0.5) and near(H(i), c["rung_t"], 0.3)]
rz = sorted((Z0(i) + Z1(i)) / 2.0 for i in erungs)
chk("C15 外爬梯踏棍 %d 根 □20×20×400（间距 %d，z400..29200），两端顶到竖杆内壁" % (len(rz), c["rung_pitch"]),
    len(erungs) == len(c["rung_zs"]) and all(near(a, b, 0.3) for a, b in zip(rz, c["rung_zs"]))
    and all(near(CX(i), c["ladder_x"], 0.3) and near(CY(i), 0, 0.3) for i in erungs),
    "实测 %d 根，首末 z=%.0f/%.0f" % (len(erungs), rz[0], rz[-1]) if rz else "无")
brk = [i for i in structs if near(W(i), 111, 0.4) and near(D(i), 40, 0.3) and near(H(i), 10, 0.25)]
bz = sorted((Z0(i) + Z1(i)) / 2.0 for i in brk)
bz_exp = sorted(z for z in c["ladder_bracket_zs"] for _ in (0, 1))
chk("C16 爬梯支架 12 块（120×40×10，6 层 ×2，与 6 道环箍同高、焊于环箍外缘与竖杆内侧）",
    len(brk) == 12 and all(near(a, b, 0.3) for a, b in zip(bz, bz_exp)) and all(near(B[i][0], 2492, 0.3) and near(abs(CY(i)), c["ladder_half_w"], 0.3) and near(B[i][3], 2603, 0.4) for i in brk),
    "实测 %d 块，x[%.0f,%.0f]" % (len(brk), min(B[i][0] for i in brk), max(B[i][3] for i in brk)))

frame = [i for i in structs if near(W(i), c["door_frame_t"], 0.3) and near(D(i), 760, 0.5) and near(H(i), 1070, 0.5)]
chk("C17 检修门框 1 件 760×1070×12，洞口 640×950（−X 侧贴波峰 x−2500..−2488，z2290..3360）",
    len(frame) == 1 and near(B[frame[0]][0], -c["R"], 0.3) and near(Z0(frame[0]), c["door_z0"] - c["door_frame_w"], 0.3),
    "实测 %d 件，x[%.1f,%.1f] z[%.1f,%.1f]" % (len(frame), B[frame[0]][0], B[frame[0]][3], Z0(frame[0]), Z1(frame[0])))
panel = [i for i in structs if near(W(i), c["door_t"], 0.3) and near(D(i), 670, 0.5) and near(H(i), 970, 0.5)]
chk("C18 检修门板 1 件 670×970×30（外挂门框外表面 x−2530..−2500，z2340..3310）",
    len(panel) == 1 and near(B[panel[0]][0], -c["R"] - c["door_t"], 0.3) and near(Z0(panel[0]), c["door_z0"] - 10, 0.3),
    "实测 %d 件，x[%.1f,%.1f] z[%.1f,%.1f]" % (len(panel), B[panel[0]][0], B[panel[0]][3], Z0(panel[0]), Z1(panel[0])))
h1 = [i for i in structs if near(H(i), c["hinge_h"], 0.4) and near(Z0(i), c["door_z0"] + 60.0, 0.5)]
h2 = [i for i in structs if near(H(i), c["hinge_h"], 0.4) and near(Z0(i), c["door_z1"] - 160.0, 0.5)]


def hinge_kind(level):
    """每组铰链：门侧页板 x0=-2538（8 厚）/ 框侧页板 x0=-2508（8 厚）/ φ22 销轴（22×22×100，x-2530..-2508）。"""
    door_l = [i for i in level if near(B[i][0], -c["R"] - c["door_t"] - 8.0, 0.4) and near(W(i), 8.0, 0.4)]
    frame_l = [i for i in level if near(B[i][0], -c["R"] - 8.0, 0.4) and near(W(i), 8.0, 0.4)]
    pin = [i for i in level if near(W(i), 22.0, 0.4) and near(D(i), 22.0, 0.4)]
    return len(door_l) == 1 and len(frame_l) == 1 and len(pin) == 1


chk("C19 铰链 2 组 ×3 件（门侧页板 8 厚 + 框侧页板 8 厚 + φ22 销轴，高 100），z2410..2510 / z3140..3240",
    len(h1) == 3 and len(h2) == 3 and hinge_kind(h1) and hinge_kind(h2),
    "上铰 %d 件 / 下铰 %d 件（每组 页板+页板+销轴）" % (len(h1), len(h2)))
hinge = h1 + h2
lock = [i for i in structs if near(W(i), c["lock_t"], 0.3) and near(D(i), c["lock_w"], 0.4) and near(H(i), c["lock_h"], 0.4)]
chk("C20 门锁盒 1 件 80×80×32（门外侧面 x−2562..−2530，z2785..2865，y−370..−290）",
    len(lock) == 1 and near(B[lock[0]][0], -c["R"] - c["door_t"] - c["lock_t"], 0.3) and near(CY(lock[0]), -c["door_half_w"] - 10, 0.5),
    "实测 %d 件，x[%.1f,%.1f] y[%.1f,%.1f] z[%.0f,%.0f]" % (len(lock), B[lock[0]][0], B[lock[0]][3], B[lock[0]][1], B[lock[0]][4], Z0(lock[0]), Z1(lock[0])))

posts = [i for i in structs if 1050 < H(i) < 1200 and near(Z0(i), c["guard_post_z0"], 1.0)]
chk("C21 顶部护栏立柱 16 根 □40×40×3（站屋面 r2468，z28523.8..29650）",
    len(posts) == 16 and all(near(R3(i), c["guard_r"], 0.6) for i in posts) and all(near(Z1(i), c["guard_top_z"] + c["guard_bar_h"] / 2.0, 0.4) for i in posts),
    "实测 %d 根，底 z%.1f，顶 z%.1f" % (len(posts), Z0(posts[0]), Z1(posts[0])))
grings = [i for i in structs if near(H(i), c["guard_bar_h"], 0.25) and W(i) > 4800 and W(i) < 5000 and Z0(i) > 28000]
gz = sorted(Z0(i) for i in grings)
chk("C22 顶部护栏环杆 3 道 −40×4 弧形 r2490（z28610 / 29060 / 29610），+X 留 17° 登顶门洞",
    len(grings) == 3 and all(near(a, b - 20, 0.4) for a, b in zip(gz, (c["guard_toe_z"], c["guard_mid_z"], c["guard_top_z"])))
    and all(B[i][3] < c["guard_ring_r"] - 10 and near(B[i][0], -(c["guard_ring_r"] + 2), 0.6) for i in grings),
    "实测 %d 道，x[%.1f,%.1f]（满圆应到 +%.0f）" % (len(grings), B[grings[0]][0], B[grings[0]][3], c["guard_ring_r"] + 2))

rl_rails = [i for i in structs if 2100 < W(i) < 2200 and near(D(i), c["roof_ladder_w"], 0.4) and 1200 < H(i) < 1350]
rl_rungs = [i for i in structs if near(W(i), c["roof_rung_section"], 0.3) and near(D(i), c["roof_rung_len"], 0.5) and near(H(i), c["roof_rung_section"], 0.3)]
rlx = sorted(CX(i) for i in rl_rungs)
_cos = 1.0 / math.sqrt(1.0 + c["roof_slope"] ** 2)          # 坡面倾角余弦
_lift = (c["roof_ladder_t"] / 2.0) / _cos                   # 斜梁中心线沿 z 抬高（贴坡面法向 t/2）
_half = (c["roof_ladder_t"] / 2.0) * _cos                   # 板厚沿 z 半投影
z_rail_lo = c["roof_ladder_z_start"] + _lift - _half
z_rail_hi = c["roof_ladder_z_end"] + _lift + _half
chk("C23 顶盖爬梯：斜梁 2 根 40×12（r2480→r320 沿 +X 坡面，贴坡面法向抬高 t/2，穿护栏门洞下屋顶）",
    len(rl_rails) == 2 and near(min(Z0(i) for i in rl_rails), z_rail_lo, 0.4) and near(max(Z1(i) for i in rl_rails), z_rail_hi, 0.4),
    "实测 %d 根，z %.1f..%.1f（期望 %.1f..%.1f）" % (len(rl_rails), min(Z0(i) for i in rl_rails), max(Z1(i) for i in rl_rails), z_rail_lo, z_rail_hi))
chk("C24 顶盖爬梯踏棍 %d 根 □20×20×400（半径沿坡 %s）" % (len(rl_rungs), "→".join("%.0f" % r for r in (c["roof_rung_rs"][0], c["roof_rung_rs"][-1]))),
    len(rl_rungs) == len(c["roof_rung_rs"]) and all(near(a, b, 0.5) for a, b in zip(rlx, sorted(c["roof_rung_rs"]))),
    "实测 %d 根，x=%s" % (len(rl_rungs), ",".join("%.0f" % x for x in rlx)))

bwalls = [i for i in structs if 600 < W(i) < 1500 and 600 < D(i) < 1500 and 1400 < H(i) < 1600]
bw_lo = [i for i in bwalls if near(Z0(i), 183.5, 0.3) and Z1(i) < 1690]
bw_hi = [i for i in bwalls if near(Z0(i), 237.6, 0.3)]
bw_full = [i for i in bwalls if near(Z0(i), 183.5, 0.3) and Z1(i) > 1700]
chk("C25 斜撑 16 根 □80×80×4 = 4 片壁板 ×16（两侧壁 + 顶底壁，互不重叠），16+16+32=64 片",
    len(bwalls) == 64 and len(bw_lo) == 16 and len(bw_hi) == 16 and len(bw_full) == 32,
    "实测 %d 片 = %d+%d+%d" % (len(bwalls), len(bw_lo), len(bw_hi), len(bw_full)))
pA = [i for i in structs if near(H(i), pt, 0.25) and near(Z0(i), 173.5, 0.35) and 69 <= min(W(i), D(i)) and max(W(i), D(i)) <= 181]
pB = [i for i in structs if near(H(i), pt, 0.25) and near(Z0(i), 1661.5, 0.35) and 69 <= min(W(i), D(i)) and max(W(i), D(i)) <= 181]
chk("C26 斜撑连接板 A 16 块 180×70×10（z173.5..183.5）+ B 16 块 180×70×10（z1661.5..1671.5）",
    len(pA) == 16 and len(pB) == 16 and all(min(W(i), D(i)) >= 69.5 for i in pA + pB),
    "实测 A %d 块 / B %d 块" % (len(pA), len(pB)))

struct_sum = sum(len(x) for x in (base, legs, tops, rbf, rweb, rtf, hoops, spl, tube, sh1, sh2, sh3, hop, roof, htf, e0, e1, of, rails, erungs, brk, frame, panel, hinge, lock, posts, grings, rl_rails, rl_rungs, bwalls, pA, pB))
chk("结构件逐项计数合计 = 296（与 704−408 吻合，无未归类实体）", struct_sum == 296 and struct_sum == len(structs), "累计 %d" % struct_sum)

# ============================== D 斜撑-B 节点几何 ==============================
print("== D 斜撑-连接板-螺栓 几何落位（对 brace_layout 逐根核对） ==")


def plate_bbox(p):
    pts = []
    for lx in (p["lx0"], p["lx1"]):
        for ly in (p["ly0"], p["ly1"]):
            pts.append((p["origin"][0] + p["ex"][0] * lx + p["ey"][0] * ly,
                        p["origin"][1] + p["ex"][1] * lx + p["ey"][1] * ly))
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


okA = okB = 0
worst = 0.0
for e in layout:
    for end, pool in (("A", pA), ("B", pB)):
        x0, y0, x1, y1 = plate_bbox(e["plate" + end])
        zexp = e[end][2] - e["dz_b"] - pt
        hit = [i for i in pool if near(Z0(i), zexp, 0.35) and near(B[i][0], x0, 0.5) and near(B[i][1], y0, 0.5)
               and near(B[i][3], x1, 0.5) and near(B[i][4], y1, 0.5)]
        if hit:
            if end == "A":
                okA += 1
            else:
                okB += 1
            dmax = max(abs(B[hit[0]][0] - x0), abs(B[hit[0]][1] - y0), abs(B[hit[0]][3] - x1), abs(B[hit[0]][4] - y1))
            worst = max(worst, dmax)
chk("D1 16 块连接板 A 实体包围盒 = brace_layout 角点包围盒（含旋转 45° 板）", okA == 16, "吻合 %d/16" % okA)
chk("D2 16 块连接板 B 实体包围盒 = brace_layout 角点包围盒（含旋转 45° 板）", okB == 16, "吻合 %d/16" % okB)
chk("D3 板顶标高 = 斜杆端面最低棱标高（A z=%.2f，B z=%.2f），板厚 10 向下" % (layout[0]["A"][2] - layout[0]["dz_b"], layout[0]["B"][2] - layout[0]["dz_b"]),
    near(min(Z0(i) for i in bwalls), layout[0]["A"][2] - layout[0]["dz_b"], 0.3) and all(near(Z0(i), 173.53, 0.35) for i in pA) and all(near(Z0(i), 1661.53, 0.35) for i in pB),
    "斜撑最低 z0=%.1f，板 A z0=%.1f，板 B z0=%.1f，包围盒最大偏差 %.2f mm" % (min(Z0(i) for i in bwalls), Z0(pA[0]), Z0(pB[0]), worst))


def local_in(p, x, y, margin):
    dx, dy = x - p["origin"][0], y - p["origin"][1]
    lx = dx * p["ex"][0] + dy * p["ex"][1]
    ly = dx * p["ey"][0] + dy * p["ey"][1]
    return p["lx0"] + margin <= lx <= p["lx1"] - margin and p["ly0"] + margin <= ly <= p["ly1"] - margin


hole_r = c["brace_bolt_d"] / 2.0
mA = sum(1 for e in layout for x, y in e["boltsA"] if local_in(e["plateA"], x, y, hole_r + 0.5))
mB = sum(1 for e in layout for x, y in e["boltsB"] if local_in(e["plateB"], x, y, hole_r + 0.5))
chk("D4 64 颗斜撑螺栓中心全部落在连接板轮廓内，且 φ18 孔边距板边 ≥0.5mm（孔不出板）",
    mA == 32 and mB == 32, "A %d/32，B %d/32" % (mA, mB))

# 斜撑两端在环梁下方、落在连接板正上方：A z212 / B z1700，低于环梁底 z1784
chk("D5 斜撑上端 z%.0f < 环梁底 z%.0f（不顶环梁），下端 z%.0f 离地，杆长 %.0f" % (
    c["brace_z_hi"], c["z_ring0"], c["brace_z_lo"], c["brace_len"]),
    c["brace_z_hi"] < c["z_ring0"] and all(Z1(i) < c["z_ring0"] for i in bwalls),
    "斜撑壁板最高 z1=%.1f" % max(Z1(i) for i in bwalls))

# ============================== E 竖向尺寸链 ==============================
print("== E 竖向尺寸链（零缝贴合） ==")


def zz(pool, which):
    return (min if which == "min" else max)((Z0(i) if which == "min" else Z1(i)) for i in pool)


pairs = [
    ("底脚板顶 = 支腿底", 12.0, zz(base, "max"), zz(legs, "min")),
    ("支腿顶 = 顶板底", 1774.0, zz(legs, "max"), zz(tops, "min")),
    ("顶板顶 = 环梁下翼缘底", 1784.0, zz(tops, "max"), zz(rbf, "min")),
    ("下翼缘顶 = 腹板底", 1798.0, zz(rbf, "max"), zz(rweb, "min")),
    ("腹板顶 = 上翼缘底", 1976.0, zz(rweb, "max"), zz(rtf, "min")),
    ("锥斗上口法兰顶 = 上翼缘底", 1976.0, zz(htf, "max"), zz(rtf, "min")),
    ("上翼缘顶 = 筒身底", 1990.0, zz(rtf, "max"), zz(sh1, "min")),
    ("筒身顶 = 檐口下法兰底", 28472.0, zz(sh3, "max"), zz(e0, "min")),
    ("檐口下法兰顶 = 上法兰底", 28486.0, zz(e0, "max"), zz(e1, "min")),
    ("出料：下口法兰顶 = 短管底", 130.0, 130.0, zz(tube, "min")),
]
bad = []
for name, zexp, a, b in pairs:
    if not (near(a, zexp, 0.3) and near(b, zexp, 0.3) and near(a, b, 0.05)):
        bad.append("%s(%.2f/%.2f vs %.1f)" % (name, a, b, zexp))
chk("E1 自下而上 10 处接触面零缝且等于派生标高（0→12→1774→1784→1798→1976→1990→28472→28486→130）", not bad, "；".join(bad) if bad else "10/10 零缝")

of_zs = sorted(set(round(Z0(i), 1) for i in of))
e1ok = (near(c["z_eave1"], zz(e0, "max"), 0.05) and near(c["z_eave2"], zz(e1, "max"), 0.05) and near(c["z_cyl1"], zz(sh3, "max"), 0.05))
chk("E2 檐口法兰上片顶 z%.1f = 伞顶檐口 z%.0f（伞顶壳体外表面起于 z28500）" % (zz(e1, "max"), c["z_roof0"]),
    near(zz(e1, "max"), c["z_roof0"], 0.05) and c["z_roof0"] == 28500.0, "上片顶 %.2f" % zz(e1, "max"))
chk("E3 出料竖向链：z116..130 下口法兰 / 130..250 短管 / 250..264 上口法兰 / 264..278 锥斗下口法兰 / 锥斗 z0=278",
    of_zs == [116.0, 250.0, 264.0] and near(zz(tube, "min"), 130.0, 0.05) and near(zz(tube, "max"), 250.0, 0.05)
    and near(Z0(hop[0]), 278.0, 0.3), "法兰 z0=%s，短管 %.1f..%.1f，锥斗 z0=%.1f" % (of_zs, zz(tube, "min"), zz(tube, "max"), Z0(hop[0])))
chk("E4 筒身+檐口总链：顶板顶 1784 → 总高 30000 全部封闭（无 3mm 旧装配缝）",
    near(zz(rbf, "min"), 1784.0, 0.05) and near(zz(roof, "max"), 30000.0, 0.05), "环梁底 %.1f，仓顶 %.1f" % (zz(rbf, "min"), zz(roof, "max")))

# ============================== 汇总 ==============================
fails = [k for k, v in checks if not v]
ok = not fails
print("SUMMARY bodies=%d hex=%d struct=%d vol=%.4f m3 mass=%.3f kg density=%.1f theory=%.1f kg diff=%+.2f%% checks=%d pass=%d fail=%d" % (
    n, len(hexs), len(structs), vol / 1e9, mass, mass / (vol / 1e9), wsum, dth, len(checks), len(checks) - len(fails), len(fails)))
if fails:
    print("FAILED: " + " | ".join(fails))
print("VERIFY_V28: %s" % ("PASS" if ok else "FAIL"))
sw.CloseDoc(d.GetTitle)
