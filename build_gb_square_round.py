# -*- coding: utf-8 -*-
"""国标天圆地方（方变圆）三维建模，与 pipeline/gb_flat.py 展开严格同源。

用 _mesh3 的 16 三角网（4 等腰三角平面 + 4 斜圆锥面，圆周12等分）逐三角建
平面曲面 -> 缝合为 1 张连续曲面 -> 中面加厚 t/2，得 1 个连续薄壳实体，
赋 Q235B，真机回读后保存 SLDPRT。下料展开见 gb_flat.py（1/2 展开 2 大片）。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "pipeline"))
import sw_conn
from sw_conn import typed
import materials as materials_mod
import gb_flat

TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\gb_part.prtdot"
if not os.path.isfile(TPL):
    TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\Part.prtdot"


def _log(m):
    print(m, flush=True)


def build_model(sw, S_mm, D_mm, H_mm, T_mm, material):
    for x in (sw.GetDocuments() or []):
        sw.CloseDoc(x.GetTitle)
    d = typed("IModelDoc2", sw.NewDocument(TPL, 0, 0, 0))
    sm = typed("ISketchManager", d.SketchManager)
    fm = typed("IFeatureManager", d.FeatureManager)
    ext = typed("IModelDocExtension", d.Extension)
    pd = typed("IPartDoc", d)

    V, tris, meta = gb_flat._mesh3(S_mm, D_mm, H_mm, T_mm, 3)
    _log("国标天圆地方：%d 三角（4等腰三角平面+4斜圆锥面，圆周%d等分）" % (len(tris), meta["N"]))

    surf_feats = []
    for tri in tris:
        pts = [tuple(c / 1000.0 for c in V[k]) for k in tri]
        sm.Insert3DSketch(True)
        for i in range(3):
            sm.CreateLine(*pts[i], *pts[(i + 1) % 3])
        sm.Insert3DSketch(True)
        sk = d.FeatureByPositionReverse(0)
        d.ClearSelection2(True)
        sk.Select2(False, 0)
        if not d.InsertPlanarRefSurface():
            raise RuntimeError("平面曲面失败")
        d.EditRebuild3()
        surf_feats.append(d.FeatureByPositionReverse(0))

    d.ClearSelection2(True)
    for f in surf_feats:
        f.Select2(True, 1)
    knit = fm.InsertSewRefSurface(False, False, True, 0.0001, 0.0001)
    if knit is None:
        raise RuntimeError("曲面缝合失败")
    d.EditRebuild3()
    kf = d.FeatureByPositionReverse(0)
    d.ClearSelection2(True)
    kf.Select2(False, 1)
    th = fm.FeatureBossThicken(T_mm / 2000.0, 2, 0, False, False, True, True)
    if th is None:
        raise RuntimeError("加厚失败")
    d.EditRebuild3()

    bodies = pd.GetBodies2(0, True) or []
    box = [round(float(x) * 1000.0, 3) for x in pd.GetPartBox(True)]
    mp = typed("IMassProperty", ext.CreateMassProperty2())
    res = {
        "body_count": len(bodies),
        "box_mm": box,
        "size_mm": [round(box[3] - box[0], 3), round(box[4] - box[1], 3), round(box[5] - box[2], 3)],
        "volume_mm3": round(float(mp.Volume) * 1e9, 2),
        "face_count": sum(len(typed("IBody2", b).GetFaces()) for b in bodies),
        "tris": len(tris),
        "neutral_square_mm": S_mm - T_mm,
        "neutral_dia_mm": D_mm - T_mm,
    }
    r = materials_mod.resolve(material)
    if r:
        pd.SetMaterialPropertyName2("", r["library"], r["material"])
        mp2 = typed("IMassProperty", ext.CreateMassProperty2())
        res["material"] = material
        res["mass_kg"] = round(float(mp2.Mass), 4)
    else:
        res["material"] = "未赋"
    return d, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--square", type=float, default=200.0)
    ap.add_argument("--diameter", type=float, default=160.0)
    ap.add_argument("--height", type=float, default=300.0)
    ap.add_argument("--thick", type=float, default=2.0)
    ap.add_argument("--material", default="Q235B")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    sw = sw_conn.connect()
    _log("SW %s" % sw.RevisionNumber())
    d, res = build_model(sw, args.square, args.diameter, args.height, args.thick, args.material)
    _log("回读：%s" % res)
    if res["body_count"] != 1:
        raise RuntimeError("实体数不是 1")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    if not d.SaveAs(args.out) or not os.path.isfile(args.out):
        raise RuntimeError("保存失败")
    _log("已保存：%s (%d B)" % (args.out, os.path.getsize(args.out)))
    sw.CloseDoc(d.GetTitle)
    return res


if __name__ == "__main__":
    main()
