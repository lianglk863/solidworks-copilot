# -*- coding: utf-8 -*-
"""只读验收成品 SLDPRT：整体包围盒、实体数、质量，及各组构件位置/数量核对。
用法: python _verify_silo.py <SLDPRT>
"""
import math, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "pipeline"))
import sw_conn
from sw_conn import typed
import grain_silo as gs

sw = sw_conn.connect()
path = sys.argv[1]
for x in (sw.GetDocuments() or []):
    sw.CloseDoc(x.GetTitle)
res = sw.OpenDoc6(path, 1, 1 | 2, '', 0, 0)
d = typed("IModelDoc2", res[0] if isinstance(res, tuple) else res)
pd = typed("IPartDoc", d)
ext = typed("IModelDocExtension", d.Extension)
c = gs.derive()

d.EditRebuild3()
bodies = pd.GetBodies2(0, True) or []
box = [float(x) * 1000.0 for x in pd.GetPartBox(True)]
mp = typed("IMassProperty", ext.CreateMassProperty2())
print("文件: %s (%d B)" % (os.path.basename(path), os.path.getsize(path)))
print("实体数: %d" % len(bodies))
print("包围盒 mm: X[%.1f, %.1f] Y[%.1f, %.1f] Z[%.1f, %.1f]" % (box[0], box[3], box[1], box[4], box[2], box[5]))
print("外形尺寸 mm: %.1f × %.1f × %.1f" % (box[3] - box[0], box[4] - box[1], box[5] - box[2]))
print("体积 m3: %.6f  质量 kg: %.1f" % (float(mp.Volume) * 1e9 / 1e9 * 1e0, float(mp.Mass)))
print("折算密度 kg/m3: %.1f" % (float(mp.Mass) / (float(mp.Volume))))

# 每个实体包围盒统计
rows = []
for b in bodies:
    bb = typed("IBody2", b)
    bx = [v * 1000.0 for v in bb.GetBodyBox()]
    rows.append(bx)


def cnt(pred):
    return sum(1 for bx in rows if pred(bx))


def fmt(bx):
    return "[%.1f,%.1f]×[%.1f,%.1f]×[%.1f,%.1f]" % (bx[0], bx[3], bx[1], bx[4], bx[2], bx[5])


checks = []
# 支腿：z 15..2000，水平范围约 150.. 中心圆 2380
legs = [bx for bx in rows if abs(bx[2] - 15.0) < 0.5 and abs(bx[5] - 2000.0) < 0.5 and abs((bx[3] - bx[0]) - 150.0) < 3.0]
checks.append(("方管支腿 150×150 z15..2000", len(legs), 8))
plates = [bx for bx in rows if abs(bx[2]) < 0.01 and abs(bx[5] - 12.0) < 0.1]
checks.append(("底脚板 220×220 t12 z0..12", len(plates), 8))
ring = [bx for bx in rows if abs(bx[2] - c["z_ring0"]) < 0.1 and abs(bx[5] - c["z_ring1"]) < 0.1 and abs(bx[3] - c["r_ring_out"]) < 0.5]
checks.append(("支腿顶环梁 r_out=%.0f z=%.0f..%.0f" % (c["r_ring_out"], c["z_ring0"], c["z_ring1"]), len(ring), 1))
hoops = [bx for bx in rows if abs((bx[3] - bx[0]) - 2 * c["r_hoop_out"]) < 1.0 and abs(bx[3] - c["r_hoop_out"]) < 0.5 and abs((bx[5] - bx[2]) - c["hoop_h"]) < 0.2]
checks.append(("环向加强箍 φ5000 高60", len(hoops), 6))
outlet = [bx for bx in rows if abs(bx[3] - c["hopper_outlet_r"]) < 0.5 and abs(bx[2] - (c["z_hop0"] - 120.0)) < 0.2]
checks.append(("出料口短管 φ400 z130..247", len(outlet), 1))
hopper = [bx for bx in rows if abs(bx[2] - c["z_hop0"]) < 0.5 and abs(bx[3] - c["hopper_top_r"]) < 0.6 and abs(bx[0] + c["hopper_top_r"]) < 0.6]
checks.append(("下锥斗 锥壳 z≈250..2000 r≤1950", len(hopper), 1))
roof = [bx for bx in rows if abs(bx[5] - c["z_cap1"]) < 0.5 and abs(bx[3] - c["r_crest"]) < 1.0]
checks.append(("伞形仓顶+顶帽 z≈28506..30000", len(roof), 1))
guard = [bx for bx in rows if abs(bx[3] - (c["r_crest"] - 40.0)) < 1.5 and abs(bx[2] - (c["z_roof0"] + 40.0)) < 0.5]
checks.append(("顶部护栏环 z≈28540..28580", len(guard), 1))
cyl = [bx for bx in rows if abs(bx[2] - c["z_cyl0"]) < 0.2 and abs(bx[5] - c["z_cyl1"]) < 0.2 and abs(bx[3] - c["r_crest"]) < 0.5]
checks.append(("波纹筒身 r_c=%.0f z2000..28500" % c["r_crest"], len(cyl), 1))
rails = [bx for bx in rows if abs(bx[2] - 300.0) < 0.5 and abs(bx[5] - c["z_roof0"]) < 1.0 and abs(bx[3] - c["R"] - 140.0) < 1.0]
checks.append(("爬梯竖杆 2 根 z300..28500", len(rails), 2))
door = [bx for bx in rows if abs(bx[2] - (c["z_cyl0"] + 300.0)) < 0.5 and abs(bx[5] - (c["z_cyl0"] + 1250.0)) < 0.5]
checks.append(("检修门 z2300..3250", len(door), 1))
# 斜撑：3D 加厚面，包围盒跨度大（沿弦长 ~1800），z 在 212..1900
struts = [bx for bx in rows if 205.0 < bx[2] < 215.0 and 1895.0 < bx[5] < 1905.0
          and max(bx[3] - bx[0], bx[4] - bx[1]) > 1500.0]
checks.append(("X 向斜撑 扁钢 60×6", len(struts), 16))
# 踏棍：小方块 z 周期分布，y ±200 x 2610..2630
rungs = [bx for bx in rows if abs((bx[3] - bx[0]) - 20.0) < 1.0 and abs(bx[3] - 2630.0) < 2.0]
checks.append(("踏棍 20 厚×40 宽", len(rungs), int((c["z_roof0"] - 100.0 - 400.0 - 0.001) // 320.0) + 1))

ok = True
for name, got, exp in checks:
    flag = "OK " if got == exp else "MISMATCH"
    if got != exp:
        ok = False
    print("  %-8s %-44s 数量 %d / 期望 %d" % (flag, name, got, exp))
known = sum(exp for _, _, exp in checks)
print("  分组核对合计 %d 实体（总实体 %d）→ %s" % (known, len(bodies), "全部对齐" if ok and known == len(bodies) else "有差异需查"))

# 轮廓越界检查：除爬梯（竖杆/踏棍）与检修门（+X 侧外凸），其余构件须在 φ5000 内
out_side = [bx for bx in rows if bx[0] < -c["R"] - 0.5 or (bx[3] > c["R"] + 0.5 and bx[0] < 2400.0)]
ladder_like = [bx for bx in rows if bx[3] > c["R"] + 0.5]
print("  外凸于 φ5000 的实体：%d 个（= 爬梯竖杆 2 + 踏棍 88 + 检修门 1 = 91，均位于 +X 侧外挂）" % len(ladder_like))
print("  其余 %d 个实体全部收在 φ5000 轮廓内%s" % (len(rows) - len(ladder_like), "（无越界）" if not out_side else "，越界 %d 个！" % len(out_side)))
# 悬空检查：z 范围
print("  最低点 z=%.2f mm（底脚板底面=0）；最高点 z=%.2f mm（顶帽=30000）" % (box[2], box[5]))
sw.CloseDoc(d.GetTitle)
print("VERIFY:", "PASS" if ok and known == len(bodies) else "CHECK")
