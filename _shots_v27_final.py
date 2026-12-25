# -*- coding: utf-8 -*-
"""V2.7 正式交付效果图：整机轴测 + 仰视（锥斗上口法兰 / 出料口法兰特写）。"""
import os, sys, time
import sw_conn
from sw_conn import typed
sw = sw_conn.connect()
path, outdir = sys.argv[1], sys.argv[2]
os.makedirs(outdir, exist_ok=True)
res = sw.OpenDoc6(path, 1, 3, '', 0, 0)
doc = typed('IModelDoc2', res[0] if isinstance(res, tuple) else res)
ext = typed('IModelDocExtension', doc.Extension)
def shot(name):
    out = os.path.join(outdir, name + ".png"); ext.SaveAs(out, 0, 1, None, 0, 0); print(name, os.path.getsize(out), flush=True)

# 1 整机轴测
doc.ShowNamedView2("*Isometric", 7); time.sleep(0.2); doc.ViewZoomtofit2(); time.sleep(0.35)
shot("01_整机轴测")
# 2 仰视：锥斗上口 48 螺栓法兰（外圈）+ 出料口 φ680 法兰（中心）
doc.ShowNamedView2("*Back", 2); time.sleep(0.2); doc.ViewZoomtofit2(); time.sleep(0.35)
mv = typed("IModelView", doc.ActiveView); mv.ZoomByFactor(2.0); time.sleep(0.35)
shot("02_仰视图_锥斗上口法兰与出料口法兰")
# 3 中心出料口法兰特写（8 颗 M16 六角头）
mv.ZoomByFactor(2.2); time.sleep(0.35)
shot("03_出料口法兰特写_8颗M16")
sw.CloseDoc(doc.GetTitle)
