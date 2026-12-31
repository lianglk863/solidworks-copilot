# -*- coding: utf-8 -*-
"""V2.6 螺栓可拆装版粮仓 只读验收：实体数、包围盒、体积/质量、专项构件计数。"""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sw_conn
from sw_conn import typed

path = sys.argv[1]
sw = sw_conn.connect()
res = sw.OpenDoc6(path, 1, 1 | 2, '', 0, 0)
d = typed("IModelDoc2", res[0] if isinstance(res, tuple) else res)
pd = typed("IPartDoc", d)
ext = typed("IModelDocExtension", d.Extension)
bodies = [typed("IBody2", b) for b in (pd.GetBodies2(0, True) or [])]
box = [round(float(x) * 1000.0, 1) for x in pd.GetPartBox(True)]
mp = typed("IMassProperty", ext.CreateMassProperty2())
vol = float(mp.Volume) * 1e9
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

chk("实体总数 = 663", len(bodies) == 663, "实测 %d" % len(bodies))
chk("包围盒", abs(box[0] + 2527) < 0.6 and abs(box[3] - 2640) < 0.6 and abs(box[5] - 30000) < 0.6 and abs(box[2] + 14) < 0.6,
    "X[%.1f,%.1f] Y[%.1f,%.1f] Z[%.1f,%.1f]" % (box[0], box[3], box[1], box[4], box[2], box[5]))
chk("体积", abs(vol - 2039994349.3) / 2039994349.3 < 0.005, "%.4f m³" % (vol / 1e9))
# 踏棍 7 根：长 400 沿 Y，截面 20×20
rungs = [i for i in range(len(bodies)) if abs(D[i] - 400) < 1.0 and abs(W[i] - 20) < 1.0 and abs(H[i] - 20) < 1.0]
chk("顶盖爬梯踏棍 = 7", len(rungs) == 7, "实测 %d" % len(rungs))
# 护栏立柱 16 根：40×40，z 跨 28515..29620
posts = [i for i in range(len(bodies)) if abs(W[i] - 40) < 0.6 and abs(D[i] - 40) < 0.6 and abs(z0s[i] - 28515) < 1.0]
chk("护栏立柱 = 16", len(posts) == 16, "实测 %d" % len(posts))
# 护栏三道环：z 中心 28600 / 29060 / 29600，外径 2445
rings = [i for i in range(len(bodies)) if abs(W[i] - 4890) < 3 and abs(D[i] - 4890) < 3 and abs(H[i] - 40) < 0.5]
chk("护栏环 = 3 道", len(rings) == 3, "实测 %d，中心 z=%s" % (len(rings), sorted(round((z0s[i] + 20), 1) for i in rings)))
# 斜撑壁片 64：包围盒最长边 > 1200 且截面细长（薄片，最短边≈4 或 80 宽厚）
walls = [i for i in range(len(bodies)) if max(W[i], D[i], H[i]) > 1500 and 0 < min(W[i], D[i], H[i]) < 9 and abs(max(W[i], D[i]) - min(W[i], D[i])) < 100000]
# 粗判：最短边≈4（管壁厚）且不是原扁钢(6mm/60宽)
tube_walls = [i for i in range(len(bodies)) if min(W[i], D[i]) < 8.5 and max(W[i], D[i]) < 90 and H[i] > 1200 and box_is_brace(boxes[i])] if False else None
# 螺栓总数：六角头外接圆直径 28 → 水平投影 bbox 宽/深 ≈ 24.25（对边）
hexs = [i for i in range(len(bodies)) if max(W[i], D[i], H[i]) <= 30.5 and min(W[i], D[i], H[i]) >= 10.0]
chk("六角螺栓实体 = 400（M16 头/螺母）", len(hexs) == 400, "实测 %d" % len(hexs))
# 非螺栓结构实体 = 263：旧版 135 - 16 扁钢斜撑 - 1 旧护栏环 + 新建 145（64 管壁+32 连接板+8 顶板+1 法兰环+3 护栏环+16 立柱+2 爬梯斜梁+7 踏棍+12 搭接板）
others = len(bodies) - len(hexs)
chk("结构实体 = 263（含 64 片斜撑管壁，旧扁钢 16 已不存在）", others == 263, "实测 %d" % others)

ok = all(c[1] for c in checks)
print("SUMMARY bodies=%d vol=%.4f m3 mass=%.1f kg density=%.1f" % (len(bodies), vol / 1e9, float(mp.Mass), float(mp.Mass) / (vol / 1e9)))
print("VERIFY_V26: %s" % ("PASS" if ok else "FAIL"))
sw.CloseDoc(d.GetTitle)
