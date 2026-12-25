# -*- coding: utf-8 -*-
"""V3.0 粮仓（节点板 φ18 通孔实建版）只读验收。

用法：python _verify_silo_v30.py <SLDPRT 路径>

- 只读打开模型，不保存、不重建、不改动几何；
- 期望值全部由 pipeline/grain_silo.py 的 derive() / brace_layout() / hole_poly() 与
  gen_silo_v30_docs.weight_table() 现算，不写死（V2.9 体积基准为实测记录值）。
- V3.0 相对 V2.9：32 块节点板实建 96 个 φ18 通孔（36 边形近似，对边 18.0）；
  验收新增：D12 节点板面数（带孔板特征 78/151 面 ×16/16 块）、D13 孔位/孔数=锚点、
  A5 总体积 = V2.9 实测 − 96 孔体积（±5000 mm³）。

检查分组：
  A 总体：实体数 864 = 六角件 536 + 结构件 328 / 包围盒 / 体积(扣孔) / 质量 / 折算密度 / 与下料重量表互校
  B 既有六角件 344 个：按 z 分层计数 + 三维落位（支腿网格点 / 圆周均布角）
  C 既有结构件 200 个（V2.8 之前全部构件）：逐项存在性、数量、尺寸、标高
  D 柱间支撑 128 个（节点板 32 带 96 孔 + 方管壁板 96）与 192 个新六角件：包围盒逐块对 brace_layout 几何
  E 竖向尺寸链：各接触面零缝且与派生标高一致
"""
import sys, os, math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "pipeline"))

import sw_conn
from sw_conn import typed
import grain_silo as gs
import gen_silo_v30_docs as gd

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
NF = [len(bd.GetFaces() or []) for bd in bodies]      # V3.0：各实体面数（节点板带孔 → 面数可判）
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


def bbox9(pts):
    return (min(p[0] for p in pts), min(p[1] for p in pts), min(p[2] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts), max(p[2] for p in pts))


def bbox_match(pool, exps, tol=0.6):
    """exps: [(x0,y0,z0,x1,y1,z1)..] 与实体包围盒一对一贪心匹配，返回 (命中数, 最大偏差, 命中集合)。"""
    used = set()
    worst = 0.0
    for e in exps:
        best, bd = None, 1e18
        for i in pool:
            if i in used:
                continue
            dd = max(abs(B[i][k] - e[k]) for k in range(6))
            if dd < bd:
                bd, best = dd, i
        if bd <= tol:
            used.add(best)
            worst = max(worst, bd)
    return len(used), worst, used


# ---------------- 分类：M16 六角头/螺母 对角 28 / 厚 14（最长边 ≤ 30.5） ----------------
hexs = [i for i in range(n) if max(W(i), D(i), H(i)) <= 30.5 and min(W(i), D(i), H(i)) >= 10.0]
hs = set(hexs)
structs = [i for i in range(n) if i not in hs]


def match_pts(ids, pts, tol=0.4):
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
chk("实体总数 864 = 六角件 536 + 结构件 328",
    n == 864 and len(hexs) == 536 and len(structs) == 328,
    "实测 %d = %d + %d" % (n, len(hexs), len(structs)))
chk("包围盒 X[-2562,2640] Y[-2500,2500] Z[0,30000]",
    near(box[0], -2562, 0.6) and near(box[3], 2640, 0.6) and near(box[1], -2500, 0.6)
    and near(box[4], 2500, 0.6) and near(box[2], 0, 0.6) and near(box[5], 30000, 0.6),
    "X[%.1f,%.1f] Y[%.1f,%.1f] Z[%.1f,%.1f]" % (box[0], box[3], box[1], box[4], box[2], box[5]))
chk("体积在 1.50~1.60 m³ 区间（V2.9 实测 1.5058 m³ − 节点板 96 孔）", 1.50 < vol / 1e9 < 1.60,
    "%.4f m³（%d mm³）" % (vol / 1e9, round(vol)))
_vol_v29 = 1505805806.6                               # V2.9 成品 SW 回读体积（无孔节点板）记录值
_holes_n = sum(len(g["holes"]) for g in layout["gussets"])
_holes_vol = _holes_n * layout["hole"]["area"] * c["brace_gusset_t"]
chk("A5 体积 = V2.9 实测 %d − %d 孔×%.2f mm²×t%.0f = %.1f mm³（实测 %.1f，差 %+.1f mm³，±5000）" % (
        _vol_v29, _holes_n, layout["hole"]["area"], c["brace_gusset_t"], _vol_v29 - _holes_vol, vol, vol - (_vol_v29 - _holes_vol)),
    abs(vol - (_vol_v29 - _holes_vol)) <= 5000.0,
    "实测 %.4f m³，期望 %.4f m³，差 %+.2f kg" % (vol / 1e9, (_vol_v29 - _holes_vol) / 1e9, (vol - (_vol_v29 - _holes_vol)) * 7.85e-6))
chk("折算密度 = 7850 kg/m³（Q235B）", abs(mass / (vol / 1e9) - 7850.0) < 5.0,
    "质量 %.3f kg，密度 %.1f kg/m³" % (mass, mass / (vol / 1e9)))
dth = (wsum - mass) / mass * 100.0
chk("与下料重量表互校（理论 %.1f kg，SW %.3f kg，偏差 %+.2f%%，≤3%%）" % (wsum, mass, dth),
    abs(dth) <= 3.0, "理论 %.1f / SW %.3f / 差 %+.1f kg" % (wsum, mass, wsum - mass))

# ============================== B 六角件（既有 344 个） ==============================
print("== B 既有六角件（344 个） ==")
hh = c["flange_bolt_head_h"]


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

h = hex_z(c["z_htf0"] - hh, 48, "B4 锥斗上口法兰六角头 48（法兰下 z=1948）")
chk("  └ 均布 @φ%.0f" % (2 * c["hop_top_bolt_circle_r"]),
    match_pts(h, polar_pts(c["htf_bolts_polar"])) == 48 and all(near(R3(i), c["hop_top_bolt_circle_r"], 0.4) for i in h),
    "匹配 %d/48，半径 %.1f..%.1f" % (match_pts(h, polar_pts(c["htf_bolts_polar"])), min(R3(i) for i in h), max(R3(i) for i in h)))
got += h
h = hex_z(c["z_ring1"], 48, "B5 锥斗上口法兰螺母 48（环梁上翼缘顶面 z=1990）")
chk("  └ 均布 @φ%.0f，与 B4 同轴" % (2 * c["hop_top_bolt_circle_r"]),
    match_pts(h, polar_pts(c["htf_bolts_polar"])) == 48, "匹配 %d/48" % match_pts(h, polar_pts(c["htf_bolts_polar"])))
got += h

h = hex_z(c["z_eave2"], 48, "B6 檐口上法兰六角头 48（z=28500，伞顶下空腔）")
chk("  └ 均布 @φ%.0f" % (2 * c["eave_bolt_circle_r"]),
    match_pts(h, polar_pts(c["eave_bolts_polar"])) == 48 and all(near(R3(i), c["eave_bolt_circle_r"], 0.4) for i in h),
    "匹配 %d/48" % match_pts(h, polar_pts(c["eave_bolts_polar"])))
got += h
h = hex_z(c["z_eave0"] - hh, 48, "B7 檐口下法兰螺母 48（z=28458，法兰下）")
chk("  └ 均布 @φ%.0f，与 B6 同轴对夹" % (2 * c["eave_bolt_circle_r"]),
    match_pts(h, polar_pts(c["eave_bolts_polar"])) == 48, "匹配 %d/48" % match_pts(h, polar_pts(c["eave_bolts_polar"])))
got += h

outp = polar_pts(c["out_bolts_polar"])
for zexp, num, lab in ((c["z_obf0"] - hh, 8, "B8 短管下口法兰六角头 8（z=102）"),
                       (c["z_obf1"], 8, "B9 短管下口法兰螺母 8（z=130）"),
                       (c["z_pf0"] - hh, 8, "B10 短管上口法兰六角头 8（z=236）"),
                       (c["z_hbf1"], 8, "B11 锥斗下口法兰螺母 8（z=278）")):
    h = hex_z(zexp, num, lab)
    chk("  └ 均布 @φ%.0f（相位 22.5°）" % (2 * c["out_bolt_circle_r"]),
        match_pts(h, outp) == 8, "匹配 %d/8" % match_pts(h, outp))
    got += h

zsp = [z + s * 40.0 - 12.125 for z in c["hoop_zs"] for s in (-1, 1)]
sp = [i for i in hexs if any(near(Z0(i), ze, 0.6) for ze in zsp)]
sp_pos = [i for i in sp if CX(i) > 0]
sp_neg = [i for i in sp if CX(i) < 0]
chk("B12 环箍搭接螺栓六角头 24（6 道 ×2 侧 ×2 颗，头外露在 ±X 最外缘）",
    len(sp) == 24 and len(sp_pos) == 12 and len(sp_neg) == 12
    and all(near(abs(CX(i)), c["R"] + c["hoop_splice_t"] + 7.0, 0.5) for i in sp) and all(near(CY(i), 0, 0.5) for i in sp),
    "正X %d / 负X %d，|x|≈%.1f" % (len(sp_pos), len(sp_neg), min(abs(CX(i)) for i in sp)))
chk("  └ 沿 z 对中环箍 ±%.0f" % c["hoop_splice_pitch"],
    all(any(near((Z0(i) + Z1(i)) / 2.0, z + s * 40.0, 0.4) for z in c["hoop_zs"] for s in (-1, 1)) for i in sp),
    "z 中心 %d 个全部对中" % len(sp))
got += sp
chk("既有六角件分层计数合计 = 344（= V2.8 的 408 − 旧斜撑头 64）", len(got) == 344 and len(set(got)) == 344, "累计 %d" % len(got))
old_hex = set(got)

# ============================== C 既有结构件 200 个 ==============================
print("== C 既有结构件（200 个 = V2.8 的 296 − 旧斜撑壁板 64 − 旧连接板 32） ==")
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
_cos = 1.0 / math.sqrt(1.0 + c["roof_slope"] ** 2)
_lift = (c["roof_ladder_t"] / 2.0) / _cos
_half = (c["roof_ladder_t"] / 2.0) * _cos
z_rail_lo = c["roof_ladder_z_start"] + _lift - _half
z_rail_hi = c["roof_ladder_z_end"] + _lift + _half
chk("C23 顶盖爬梯：斜梁 2 根 40×12（r2480→r320 沿 +X 坡面，贴坡面法向抬高 t/2，穿护栏门洞下屋顶）",
    len(rl_rails) == 2 and near(min(Z0(i) for i in rl_rails), z_rail_lo, 0.4) and near(max(Z1(i) for i in rl_rails), z_rail_hi, 0.4),
    "实测 %d 根，z %.1f..%.1f（期望 %.1f..%.1f）" % (len(rl_rails), min(Z0(i) for i in rl_rails), max(Z1(i) for i in rl_rails), z_rail_lo, z_rail_hi))
chk("C24 顶盖爬梯踏棍 %d 根 □20×20×400（半径沿坡 %s）" % (len(rl_rungs), "→".join("%.0f" % r for r in (c["roof_rung_rs"][0], c["roof_rung_rs"][-1]))),
    len(rl_rungs) == len(c["roof_rung_rs"]) and all(near(a, b, 0.5) for a, b in zip(rlx, sorted(c["roof_rung_rs"]))),
    "实测 %d 根，x=%s" % (len(rl_rungs), ",".join("%.0f" % x for x in rlx)))

old_lists = (base, legs, tops, rbf, rweb, rtf, hoops, spl, tube, sh1, sh2, sh3, hop, roof, htf, e0, e1, of,
             rails, erungs, brk, frame, panel, hinge, lock, posts, grings, rl_rails, rl_rungs)
old_all = [i for L in old_lists for i in L]
chk("C25 既有结构件逐项计数合计 = 200 且互不重复（无未归类旧件）",
    len(old_all) == 200 and len(set(old_all)) == 200, "累计 %d，去重 %d" % (len(old_all), len(set(old_all))))

rest = [i for i in structs if i not in set(old_all)]
chk("D0 剩余结构件 128 = 节点板 32 + 方管壁板 96（新增柱间支撑全部实体已入列）", len(rest) == 128, "实测 %d" % len(rest))

# ============================== D 柱间支撑（V2.9） ==============================
print("== D 柱间支撑：节点板 32（带 96 孔）+ 杆件方管（24 根 ×4 壁板=96）+ 穿螺栓 96 套（六角 192 个） ==")
tg = c["brace_gusset_t"]
hb, wb = c["brace_tube"], c["brace_wall"]
C_ = hb / 2.0


def _shoelace(poly):
    s = 0.0
    nP = len(poly)
    for i in range(nP):
        a, b = poly[i], poly[(i + 1) % nP]
        s += a[0] * b[1] - a[1] * b[0]
    return abs(s) / 2.0


def _pt_in_poly(x, y, poly):
    inside = False
    nP = len(poly)
    for i in range(nP):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % nP]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _dist_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# D1 节点板包围盒逐块核对（32 块 = 16 纯横撑矩形 + 16 横撑+斜撑共用五边形）
gexp = []
for g in layout["gussets"]:
    Q, us, zN, nb = g["Q"], g["us"], g["z"], g["nb"]
    pts = []
    for (s, y) in g["poly"]:
        for sgn in (-1.0, 1.0):
            pts.append((Q[0] + us[0] * s + nb[0] * sgn * tg / 2.0,
                        Q[1] + us[1] * s + nb[1] * sgn * tg / 2.0, zN + y))
    gexp.append(bbox9(pts))
hit_g, worst_g, used_g = bbox_match(rest, gexp, 0.6)
chk("D1 32 块支撑节点板实体包围盒 = brace_layout 节点板轮廓包围盒（t12 沿跨法向居中加厚）",
    hit_g == 32, "吻合 %d/32，最大偏差 %.2f mm" % (hit_g, worst_g))

# D2 节点板轮廓面积 / 边数
ap = [_shoelace(g["poly"]) for g in layout["gussets"] if not g["diag"]]
ad = [_shoelace(g["poly"]) for g in layout["gussets"] if g["diag"]]
np_ = sorted(set(len(g["poly"]) for g in layout["gussets"] if not g["diag"]))
nd_ = sorted(set(len(g["poly"]) for g in layout["gussets"] if g["diag"]))
chk("D2 节点板轮廓：纯横撑 16 块矩形 160×160 = 25600 mm²（4 点）；共用 16 块五边形 %.0f mm²（5 点，矩形+斜撑臂）" % (sum(ad) / len(ad)),
    len(ap) == 16 and len(ad) == 16 and all(abs(a - 25600.0) < 1.0 for a in ap)
    and all(45000.0 < a < 48000.0 for a in ad) and np_ == [4] and nd_ == [5],
    "矩形面积 %.0f~%.0f，五边形面积 %.0f~%.0f，点数 %s/%s" % (min(ap), max(ap), min(ad), max(ad), np_, nd_))

# D3 节点板贴腿面 s=0
smin = min(s for g in layout["gussets"] for s, y in g["poly"])
smax_plain = [max(s for s, y in g["poly"]) for g in layout["gussets"] if not g["diag"]]
smax_diag = [max(s for s, y in g["poly"]) for g in layout["gussets"] if g["diag"]]
smax_all = smax_plain + smax_diag
chk("D3 32 块节点板起始边 s=0 贴支腿面（最小 s=%.3f），向跨内伸出 %.1f（纯横撑端 16 块）/ %.1f（共用端 16 块）" % (smin, min(smax_plain), max(smax_diag)),
    abs(smin) < 1e-6 and all(s >= -1e-6 for g in layout["gussets"] for s, y in g["poly"])
    and len(smax_plain) == 16 and len(smax_diag) == 16
    and all(near(a, c["brace_gusset_end"], 1e-6) for a in smax_plain) and min(smax_diag) > 160.0,
    "s 范围 %.3f..%.1f；纯横撑端 %.1f~%.1f；共用端 %.1f~%.1f" % (smin, max(smax_all), min(smax_plain), max(smax_plain), min(smax_diag), max(smax_diag)))

# D4 96 颗穿螺栓锚点全部落在节点板轮廓内，孔边距 >= 0.5mm
holer = c["brace_bolt_d"] / 2.0
n_anchor = 0
worst_edge = 1e9
bad_anchor = 0
for g in layout["gussets"]:
    poly = g["poly"]
    assert len(g["anchors"]) == (4 if g["diag"] else 2)
    for (s, y) in g["anchors"]:
        n_anchor += 1
        de = min(_dist_seg(s, y, poly[i][0], poly[i][1], poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]) for i in range(len(poly)))
        worst_edge = min(worst_edge, de)
        if not _pt_in_poly(s, y, poly) or de < holer + 0.5:
            bad_anchor += 1
chk("D4 96 颗支撑螺栓锚点全部落在节点板轮廓内且孔边距板边 >=0.5mm（实测最小边距 %.1f mm，扣 φ18 半孔余 %.1f mm）" % (worst_edge, worst_edge - holer),
    n_anchor == 96 and bad_anchor == 0 and len(layout["bolts"]) == 96, "锚点 %d 个，不合格 %d" % (n_anchor, bad_anchor))

# D12 V3.0 节点板真实通孔：按实体面数判别（36 边形孔每孔给板加 36 个孔壁面）
NH = int(c["brace_hole_sides"])
f_plain, f_diag = 6 + 2 * NH, 7 + 4 * NH
fp = [NF[i] for i in used_g]
n_plain_f = sum(1 for x in fp if x == f_plain)
n_diag_f = sum(1 for x in fp if x == f_diag)
odd_f = [(i, NF[i]) for i in used_g if NF[i] not in (f_plain, f_diag)]
_chk_faces = (len(used_g) == 32 and n_plain_f == 16 and n_diag_f == 16 and not odd_f)
chk("D12 32 块节点板实体面数 = 带孔板特征：纯横撑 6+2×%d=%d 面 ×16 块 / 共用 7+4×%d=%d 面 ×16 块；孔壁面合计 %d（= 96 孔 ×%d）" % (
        NH, f_plain, NH, f_diag, 16 * 2 * NH + 16 * 4 * NH, NH),
    _chk_faces, "纯横撑型 %d/16 块（%d 面）、共用型 %d/16 块（%d 面），异常 %d 块" % (n_plain_f, f_plain, n_diag_f, f_diag, len(odd_f)))
_holes = [h for g in layout["gussets"] for h in g["holes"]]
chk("D13 孔位 = brace_layout().gussets[*].holes（与 96 个穿螺栓锚点同源）：每块 2 孔（纯横撑 16 块）/ 4 孔（共用 16 块），共 %d 孔；孔多边形边长 R=%.3f mm（对边 %.2f = φ%.0f）" % (
        len(_holes), layout["hole"]["R"], 2 * layout["hole"]["R"] * math.cos(math.pi / NH), c["brace_bolt_d"]),
    len(_holes) == 96 and sum(1 for g in layout["gussets"] if len(g["holes"]) == 2) == 16
    and sum(1 for g in layout["gussets"] if len(g["holes"]) == 4) == 16
    and all(g["holes"] == g["anchors"] for g in layout["gussets"]),
    "孔数 %d，2 孔板 %d，4 孔板 %d" % (len(_holes), sum(1 for g in layout["gussets"] if len(g["holes"]) == 2),
                                 sum(1 for g in layout["gussets"] if len(g["holes"]) == 4)))

# D5 方管壁板 96 片 = 24 根 ×4 片，逐片包围盒核对
def _rib_bbox(A, Bm, width_t, thick_ns, off_ns, off_t):
    dx, dy, dz = Bm[0] - A[0], Bm[1] - A[1], Bm[2] - A[2]
    Lh = math.hypot(dx, dy)
    tx, ty = -dy / Lh, dx / Lh
    L3 = math.hypot(Lh, dz)
    ux, uy, uz = dx / L3, dy / L3, dz / L3
    nx, ny, nz = ty * uz, -tx * uz, tx * uy - ty * ux
    if nz < 0:
        nx, ny, nz = -nx, -ny, -nz
    aw = (A[0] + nx * off_ns + tx * off_t, A[1] + ny * off_ns + ty * off_t, A[2] + nz * off_ns)
    bw = (Bm[0] + nx * off_ns + tx * off_t, Bm[1] + ny * off_ns + ty * off_t, Bm[2] + nz * off_ns)
    hw = width_t / 2.0
    pts = []
    for bas in (aw, bw):
        for st in (-1.0, 1.0):
            for sn in (-1.0, 1.0):
                pts.append((bas[0] + tx * st * hw + nx * sn * thick_ns / 2.0,
                            bas[1] + ty * st * hw + ny * sn * thick_ns / 2.0,
                            bas[2] + nz * sn * thick_ns / 2.0))
    return bbox9(pts)


ties = [m for m in layout["members"] if m["kind"] == "tie"]
diags = [m for m in layout["members"] if m["kind"] == "diag"]
rexp = []
for m in layout["members"]:
    for sg in (-1.0, 1.0):
        rexp.append(_rib_bbox(m["A"], m["B"], wb, hb, 0.0, sg * (C_ - wb / 2.0)))
        rexp.append(_rib_bbox(m["A"], m["B"], hb - 2.0 * wb, wb, sg * (C_ - wb / 2.0), 0.0))
rest2 = [i for i in rest if i not in used_g]
hit_r, worst_r, used_r = bbox_match(rest2, rexp, 0.6)
chk("D5 24 根杆件方管 □80×80×4 = 96 片壁板实体包围盒逐片吻合（16 横撑 + 8 斜撑，每根 2 侧壁 + 2 顶底壁）",
    hit_r == 96 and len(rexp) == 96 and len(used_r) == len(rest2), "吻合 %d/96，最大偏差 %.2f mm，剩余未归类 %d" % (hit_r, worst_r, len(rest2) - len(used_r)))

# D6 杆长 / 坡度 / 水平
tl = [math.dist(m["A"], m["B"]) for m in ties]
dl = [math.dist(m["A"], m["B"]) for m in diags]
tlo = [m for m in ties if near(m["A"][2], c["brace_z_lo"], 1e-6) and m["level"] == "lo"]
thi = [m for m in ties if near(m["A"][2], c["brace_z_hi"], 1e-6) and m["level"] == "hi"]
ddeg = []
for m in diags:
    A, Bm = m["A"], m["B"]
    ddeg.append(math.degrees(math.atan2(Bm[2] - A[2], math.hypot(Bm[0] - A[0], Bm[1] - A[1]))))
chk("D6 横撑 16 根（下 z%.0f / 上 z%.0f 各 8 根）长 %.1f；斜撑 8 根长 %.1f 坡度 %.2f°（%.0f→%.0f 上升，绕环同向）" % (
    c["brace_z_lo"], c["brace_z_hi"], c["brace_tie_len"], c["brace_diag_len"], c["brace_diag_deg"],
    c["brace_z_lo"] + c["brace_diag_off"], c["brace_z_hi"] - c["brace_diag_off"]),
    len(ties) == 16 and len(diags) == 8 and len(tlo) == 8 and len(thi) == 8
    and all(m["A"][2] == m["B"][2] for m in ties)
    and all(near(x, c["brace_tie_len"], 0.05) for x in tl) and all(near(x, c["brace_diag_len"], 0.05) for x in dl)
    and all(near(x, c["brace_diag_deg"], 1e-6) for x in ddeg) and 30.0 < c["brace_diag_deg"] < 45.0,
    "横撑长 %.2f~%.2f，斜撑长 %.2f~%.2f，坡度 %.2f°~%.2f°" % (min(tl), max(tl), min(dl), max(dl), min(ddeg), max(ddeg)))

# D7 新增六角件 192 个（96 套 × 头+螺母），逐件包围盒核对（含六角朝向）
def _hex3d_pts(center, normal, r_mm, rot):
    nx, ny, nz = normal
    L = math.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / L, ny / L, nz / L
    rx, ry, rz = (0.0, 0.0, 1.0) if abs(nz) < 0.9 else (1.0, 0.0, 0.0)
    e1 = (ny * rz - nz * ry, nz * rx - nx * rz, nx * ry - ny * rx)
    L1 = math.sqrt(sum(v * v for v in e1))
    e1 = tuple(v / L1 for v in e1)
    e2 = (ny * e1[2] - nz * e1[1], nz * e1[0] - nx * e1[2], nx * e1[1] - ny * e1[0])
    out = []
    for i in range(6):
        a = math.radians(rot + 60 * i)
        out.append(tuple(center[k] + r_mm * (math.cos(a) * e1[k] + math.sin(a) * e2[k]) for k in range(3)))
    return out


off_h = C_ + hh / 2.0
hexexp = []
for bl in layout["bolts"]:
    pt, nn = bl["pt"], bl["n"]
    for sgn in (1.0, -1.0):
        cen = (pt[0] + nn[0] * sgn * off_h, pt[1] + nn[1] * sgn * off_h, pt[2])
        v6 = _hex3d_pts(cen, (nn[0], nn[1], 0.0), 14.0, 30.0)   # 六角顶点在中心平面（已含 +sgn*(C+hh/2)）
        pts12 = [(q[0] + nn[0] * s2 * hh / 2.0, q[1] + nn[1] * s2 * hh / 2.0, q[2]) for q in v6 for s2 in (-1.0, 1.0)]
        hexexp.append(bbox9(pts12))
newhex = [i for i in hexs if i not in old_hex]
hit_h, worst_h, _ = bbox_match(newhex, hexexp, 0.6)
chk("D7 柱间支撑穿螺栓六角件 192 个（96 套 M16×110 = 每杆端 2 套 × 头/螺母），外包 28×24.25×14 朝向逐件吻合",
    len(hexexp) == 192 and len(newhex) == 192 and hit_h == 192, "六角池 %d，吻合 %d/192，最大偏差 %.2f mm" % (len(newhex), hit_h, worst_h))

# D8 螺栓轴向 = 跨法向（水平、垂直杆轴）且垂直节点板面（nb / n 为 2 元单位向量；axis 为 3 元单位向量）
bay_nb = {b["i"]: b["nb"] for b in layout["bays"]}
bad_n = 0
n_mem_chk = 0
for m in layout["members"]:
    nb = m["nb"]
    ax = m["axis"]
    n_mem_chk += 1
    if abs(math.hypot(nb[0], nb[1]) - 1.0) > 1e-9:
        bad_n += 1
    if abs(nb[0] * ax[0] + nb[1] * ax[1]) > 1e-9:      # 法向垂直杆轴
        bad_n += 1
    if abs(nb[0] * ax[1] - nb[1] * ax[0]) < 1e-9:      # 法向不应与杆轴水平投影平行
        bad_n += 1
for bl in layout["bolts"]:
    nn = bl["n"]
    bn = bay_nb.get(bl["bay"])
    if abs(math.hypot(nn[0], nn[1]) - 1.0) > 1e-9:
        bad_n += 1
    if bn is None or abs(nn[0] * bn[1] - nn[1] * bn[0]) > 1e-9:   # 与该跨法向共线（±同向）
        bad_n += 1
chk("D8 96 根螺栓轴向 = 跨水平法向（垂直杆轴、垂直节点板竖面、水平穿节点板+方管两侧壁），24 根杆法向一致",
    n_mem_chk == 24 and len(layout["bolts"]) == 96 and bad_n == 0, "杆 %d 根、螺栓 %d 套，异常 %d" % (n_mem_chk, len(layout["bolts"]), bad_n))

# D9 支撑整体竖向边界：落在底脚板顶 z12 与环梁底 z1784 之间
zmin_s = min(Z0(i) for i in rest)
zmax_s = max(Z1(i) for i in rest)
chk("D9 支撑全部 128 件竖向范围 z%.1f..%.1f，在底脚板顶 z%.0f 与环梁底 z%.0f 之间（不顶环梁、不落地）" % (zmin_s, zmax_s, c["base_plate_t"], c["z_ring0"]),
    zmin_s >= c["base_plate_t"] - 0.05 and zmax_s <= c["z_ring0"] + 0.05, "z %.1f..%.1f" % (zmin_s, zmax_s))

# D10 斜撑与横撑净距（同跨交叉处避让）
def _seg_dist3(p, A, Bm):
    ax, ay, az = A
    dx, dy, dz = Bm[0] - ax, Bm[1] - ay, Bm[2] - az
    L2 = dx * dx + dy * dy + dz * dz
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy + (p[2] - az) * dz) / L2))
    return math.sqrt((p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2 + (p[2] - az - t * dz) ** 2)


clr = 1e9
for m in diags:
    ds = [tuple(m["A"][k] + (m["B"][k] - m["A"][k]) * i / 240.0 for k in range(3)) for i in range(241)]
    for mt in ties:
        if mt["bay"] != m["bay"]:
            continue
        for p in ds:
            dd = _seg_dist3(p, mt["A"], mt["B"])
            if dd < clr:
                clr = dd
chk("D10 斜撑与同跨横撑最小净距 = 轴线距 %.1f − 2×40 = %.1f mm（>=5 mm，上下错开 %.0f 避让不打架）" % (clr, clr - 80.0, c["brace_diag_off"]),
    clr - 80.0 >= 5.0, "轴线最小距 %.2f mm，方管外皮净距 %.2f mm" % (clr, clr - 80.0))

# D11 8 跨绕环 45° 旋转对称
bad_sym = 0
th_bay = 2.0 * math.pi / c["n_legs"]
b0 = layout["bays"][0]
for i, b in enumerate(layout["bays"]):
    ct, st = math.cos(i * th_bay), math.sin(i * th_bay)
    ex = (b0["Q0"][0] * ct - b0["Q0"][1] * st, b0["Q0"][0] * st + b0["Q0"][1] * ct)
    en = (b0["nb"][0] * ct - b0["nb"][1] * st, b0["nb"][0] * st + b0["nb"][1] * ct)
    if math.hypot(ex[0] - b["Q0"][0], ex[1] - b["Q0"][1]) > 0.01 or math.hypot(en[0] - b["nb"][0], en[1] - b["nb"][1]) > 0.01:
        bad_sym += 1
chk("D11 8 跨柱间支撑绕环每 45° 旋转对称（同向旋转的斜撑呈螺旋上升）",
    len(layout["bays"]) == 8 and bad_sym == 0, "异常跨 %d" % bad_sym)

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

chk("E2 檐口法兰上片顶 z%.1f = 伞顶檐口 z%.0f（伞顶壳体外表面起于 z28500）" % (zz(e1, "max"), c["z_roof0"]),
    near(zz(e1, "max"), c["z_roof0"], 0.05) and c["z_roof0"] == 28500.0, "上片顶 %.2f" % zz(e1, "max"))
chk("E3 出料竖向链：z116..130 下口法兰 / 130..250 短管 / 250..264 上口法兰 / 264..278 锥斗下口法兰 / 锥斗 z0=278",
    ofz == [116.0, 250.0, 264.0] and near(zz(tube, "min"), 130.0, 0.05) and near(zz(tube, "max"), 250.0, 0.05)
    and near(Z0(hop[0]), 278.0, 0.3), "法兰 z0=%s，短管 %.1f..%.1f，锥斗 z0=%.1f" % (ofz, zz(tube, "min"), zz(tube, "max"), Z0(hop[0])))
chk("E4 筒身+檐口总链：顶板顶 1784 → 总高 30000 全部封闭（无 3mm 旧装配缝）",
    near(zz(rbf, "min"), 1784.0, 0.05) and near(zz(roof, "max"), 30000.0, 0.05), "环梁底 %.1f，仓顶 %.1f" % (zz(rbf, "min"), zz(roof, "max")))

# ============================== 汇总 ==============================
fails = [k for k, v in checks if not v]
ok = not fails
print("SUMMARY bodies=%d hex=%d struct=%d vol=%.4f m3 mass=%.3f kg density=%.1f theory=%.1f kg diff=%+.2f%% checks=%d pass=%d fail=%d" % (
    n, len(hexs), len(structs), vol / 1e9, mass, mass / (vol / 1e9), wsum, dth, len(checks), len(checks) - len(fails), len(fails)))
if fails:
    print("FAILED: " + " | ".join(fails))
print("VERIFY_V30: %s" % ("PASS" if ok else "FAIL"))
sw.CloseDoc(d.GetTitle)
