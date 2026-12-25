# -*- coding: utf-8 -*-
import os, sys, time
import sw_conn
sw = sw_conn.connect()
path, outdir = sys.argv[1], sys.argv[2]
os.makedirs(outdir, exist_ok=True)
res = sw.OpenDoc6(path, 1, 1 | 2, '', 0, 0)
doc = sw_conn.typed('IModelDoc2', res[0] if isinstance(res, tuple) else res)
ext = sw_conn.typed('IModelDocExtension', doc.Extension)
SHOTS = [("legs", 3.2, -0.36), ("legs_low", 5.0, -0.40), ("roof", 4.2, 0.37), ("roof_hi", 6.0, 0.40), ("mid", 3.4, -0.10)]
for name, zoom, tx in SHOTS:
    doc.ShowNamedView2("*Right", 4)
    doc.ViewZoomtofit2(); time.sleep(0.2)
    mv = sw_conn.typed("IModelView", doc.ActiveView)
    mv.ZoomByFactor(zoom); time.sleep(0.2)
    mv.TranslateBy(tx, 0.0); time.sleep(0.3)
    out = os.path.join(outdir, name + ".png")
    ext.SaveAs(out, 0, 1, None, 0, 0)
    print(name, os.path.getsize(out))
# 轴测立式
doc.ShowNamedView2("*Isometric", 7)
doc.ViewZoomtofit2(); time.sleep(0.2)
mv = sw_conn.typed("IModelView", doc.ActiveView)
mv.ZoomByFactor(1.0); time.sleep(0.3)
out = os.path.join(outdir, "iso.png")
ext.SaveAs(out, 0, 1, None, 0, 0)
print("iso", os.path.getsize(out))
sw.CloseDoc(doc.GetTitle)
