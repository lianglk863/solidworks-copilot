# -*- coding: utf-8 -*-
"""V2.7 螺栓可拆装版粮仓 只读验收：实体数、包围盒、体积/质量、V2.7 新增法兰与螺栓专项计数。

用法：python _verify_silo_v27.py <SLDPRT 路径>
期望值全部由 pipeline/grain_silo.py 的 derive() 现算，不写死（除总体实体数/体积量级外）。
"""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "pipeline"))
import sw_conn
from sw_conn import typed
import grain_silo as gs

path = sys.argv[1]
c = gs.derive()
sw = sw_conn.connect()
res = sw.OpenDoc6(path, 1, 3, '', 0, 0)
d = typed("IModelDoc2", res[0] if isinstance(res, tuple) else res)
pd = typed("IPartDoc", d)
ext = typed("IModelDocExtension", d.Extension)
bodies = [typed("IBody2", b) for b in (pd.GetBodies2(0, True) or [])]
box = [round(float(x) * 1000.0, 1) for x in pd.GetPartBox(True)]
mp = typed("IMassProperty", ext.CreateMassProperty2())
vol = float(mp.Volume) * 1e9
mass = float(mp.Mass)
boxes = []
for b in bodies:
    bb = [v * 1000.0 for v in b.GetBodyBox()]
    boxes.append(bb)
W = [round(bb[3] - bb[0], 1) for bb in boxes]
D = [round(bb[4] - bb[1], 1) for bb in boxes]
H = [round(bb[5] - bb[2], 1) for bb in boxes]
z0s = [round(bb[2], 1) for bb in boxes]

checks = []
def chk(name, cond, detail):
    checks.append((name, bool(cond), detail)); print(("PASS " if cond else "FAIL ") + name + " | " + detail)

def near(a, b, tol): return abs(a - b) <= tol
def cnt(pred): return sum(1 for i in range(len(bodies)) if pred(i))

# 1 总体
chk("实体总数 = 795（V2.6 的 663 + 4 片法兰环 + 128 个新六角）", len(bodies) == 795, "实测 %d" % len(bodies))
chk("包围盒", near(box[0], -2527, 0.6) and near(box[3], 2640, 0.6) and near(box[1], -2500, 0.6)
    and near(box[4], 2500, 0.6) and near(box[2], -14, 0.6) and near(box[5], 30000, 0.6),
    "X[%.1f,%.1f] Y[%.1f,%.1f] Z[%.1f,%.1f]" % (box[0], box[3], box[1], box[4], box[2], box[5]))
chk("体积 2.1084 m³（±0.3%）", abs(vol - 2108434261.1) / 2108434261.1 < 0.003, "%.4f m³" % (vol / 1e9))
chk("质量 16551.2 kg（±0.3%）", abs(mass - 16551.209) / 16551.209 < 0.003, "%.1f kg" % mass)
chk("折算密度 = 7850（Q235B）", abs(mass / (vol / 1e9) - 7850.0) < 5.0, "%.1f" % (mass / (vol / 1e9)))

# 2 六角螺栓实体分类（M16：对边 24.25 / 对角 28，高 14）
hexs = [i for i in range(len(bodies)) if max(W[i], D[i], H[i]) <= 30.5 and min(W[i], D[i], H[i]) >= 10.0]
chk("六角螺栓实体 = 528（264 套）", len(hexs) == 528, "实测 %d" % len(hexs))
def hex_z(zexp, n, name):
    got = [i for i in hexs if near(z0s[i], zexp, 0.6)]
    chk(name, len(got) == n, "z0=%.0f 处实测 %d 个（期望 %d）" % (zexp, len(got), n))
hex_z(c["z_htf0"] - c["flange_bolt_head_h"], 48, "锥斗上口法兰六角头 = 48（法兰下 z=1961）")
hex_z(c["z_htf1"], 48, "锥斗上口法兰螺母 = 48（法兰上顶环梁 z=1989）")
hex_z(c["z_hbf1"], 8, "锥斗下口法兰螺母 = 8（z=264）")
hex_z(c["z_pf0"] - c["flange_bolt_head_h"], 8, "短管上口法兰六角头 = 8（z=219）")
hex_z(c["z_obf1"], 8, "短管下口法兰螺母 = 8（z=144）")
hex_z(c["z_obf0"] - c["flange_bolt_head_h"], 8, "短管下口法兰六角头 = 8（z=116）")

# 3 新增法兰环 4 片（按外径/厚度/z 定位）
def ring(i, dia, t):
    return near(W[i], dia, 0.5) and near(D[i], dia, 0.5) and near(H[i], t, 0.3)
htf_d = 2 * c["hop_top_flange_out_r"]; of_d = 2 * c["out_flange_out_r"]
htf = [i for i in range(len(bodies)) if ring(i, htf_d, c["hop_top_flange_t"]) and near(z0s[i], c["z_htf0"], 0.4)]
chk("锥斗上口法兰环 φ4480×14 = 1 片（z=1975）", len(htf) == 1, "实测 %d，z=%s" % (len(htf), [z0s[i] for i in htf]))
def small(zexp, name):
    got = [i for i in range(len(bodies)) if ring(i, of_d, c["out_flange_t"]) and near(z0s[i], zexp, 0.4)]
    chk(name, len(got) == 1, "φ680×14 z=%.0f 实测 %d" % (zexp, len(got)))
small(c["z_hbf0"], "锥斗下口法兰环 φ680×14 = 1 片（z=250）")
small(c["z_pf0"], "短管上口法兰环 φ680×14 = 1 片（z=233）")
small(c["z_obf0"], "短管下口法兰环 φ680×14 = 1 片（z=130）")

# 4 结构守恒与老构件仍在
others = len(bodies) - len(hexs)
chk("结构实体 = 267（V2.6 的 263 + 4 片新法兰环）", others == 267, "实测 %d" % others)
rungs = cnt(lambda i: near(D[i], 400, 1.0) and near(W[i], 20, 1.0) and near(H[i], 20, 1.0))
chk("V2.6 顶盖爬梯踏棍 = 7 仍在", rungs == 7, "实测 %d" % rungs)
posts = cnt(lambda i: near(W[i], 40, 0.6) and near(D[i], 40, 0.6) and near(z0s[i], 28515, 1.0))
chk("V2.6 护栏立柱 = 16 仍在", posts == 16, "实测 %d" % posts)
hoops = cnt(lambda i: near(W[i], 4890, 3) and near(D[i], 4890, 3) and near(H[i], 40, 0.5))
chk("V2.6 护栏环 = 3 道仍在", hoops == 3, "实测 %d" % hoops)

ok = all(c_[1] for c_ in checks)
print("SUMMARY bodies=%d structures=%d hex=%d vol=%.4f m3 mass=%.1f kg density=%.1f" %
      (len(bodies), others, len(hexs), vol / 1e9, mass, mass / (vol / 1e9)))
print("VERIFY_V27: %s" % ("PASS" if ok else "FAIL"))
sw.CloseDoc(d.GetTitle)
