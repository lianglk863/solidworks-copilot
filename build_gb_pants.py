# -*- coding: utf-8 -*-
"""国标裤形三通（方口进、两斜张圆口出，Y字分叉）三维建模。

与 pipeline/gb_pants.py 的国标展开严格同源：用同一套 3D 三角网。
每半壳逐三角建平面曲面 -> 缝合为 1 张连续曲面 -> 中面加厚 t/2，
得到 2 个连续薄壳实体（左右镜像、共享分叉脊拼缝=0），而非碎三角拼焊。
赋 Q235B，真机回读后保存 SLDPRT。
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
import gb_pants

TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\gb_part.prtdot"
if not os.path.isfile(TPL):
    TPL = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates\Part.prtdot"


def _log(m):
    print(m, flush=True)


def _mirror_x(p):
    return (-p[0], p[1], p[2])


def _build_half(sw, d, V, tris, T_mm, mirror=False):
    """造一个连续半壳：逐三角平面曲面 -> 缝合 -> 中面加厚。"""
    sm = typed("ISketchManager", d.SketchManager)
    fm = typed("IFeatureManager", d.FeatureManager)
    surf_feats = []
    for tri in tris:
        # gb_pants 坐标为 mm，SolidWorks COM 用 m
        pts = [tuple(c / 1000.0 for c in (_mirror_x(V[k]) if mirror else V[k])) for k in tri]
        sm.Insert3DSketch(True)
        for i in range(3):
            sm.CreateLine(*pts[i], *pts[(i + 1) % 3])
        sm.Insert3DSketch(True)
        sk = d.FeatureByPositionReverse(0)
        d.ClearSelection2(True)
        sk.Select2(False, 0)
        surf = d.InsertPlanarRefSurface()
        if not surf:
            raise RuntimeError("平面曲面失败")
        d.EditRebuild3()
        surf_feats.append(d.FeatureByPositionReverse(0))

    # 缝合所有平面曲面为 1 张连续曲面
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
        raise RuntimeError("缝合曲面加厚失败")
    d.EditRebuild3()
    return len(surf_feats)


def build_model(sw, S_mm, D_mm, H_mm, T_mm, material, **geo_kw):
    for x in (sw.GetDocuments() or []):
        sw.CloseDoc(x.GetTitle)
    d = typed("IModelDoc2", sw.NewDocument(TPL, 0, 0, 0))
    ext = typed("IModelDocExtension", d.Extension)
    pd = typed("IPartDoc", d)

    geo = gb_pants.build(S_mm, D_mm, H_mm, T_mm, **geo_kw)
    half = geo["half"]
    V, tris = half["V"], half["tris"]
    _log("国标展开相位 offset=%d rev=%s，每半 %d 个三角，误差 %.3g mm" %
         (half["offset"], half["rev"], len(tris), half["err"]))

    n1 = _build_half(sw, d, V, tris, T_mm, mirror=False)
    _log("右半壳：%d 平面曲面缝合+加厚 OK" % n1)
    n2 = _build_half(sw, d, V, tris, T_mm, mirror=True)
    _log("左半壳：%d 平面曲面缝合+加厚 OK" % n2)

    bodies = pd.GetBodies2(0, True) or []
    box = [round(float(x) * 1000.0, 3) for x in pd.GetPartBox(True)]
    mp = typed("IMassProperty", ext.CreateMassProperty2())
    res = {
        "body_count": len(bodies),
        "box_mm": box,
        "size_mm": [round(box[3] - box[0], 3), round(box[4] - box[1], 3), round(box[5] - box[2], 3)],
        "volume_mm3": round(float(mp.Volume) * 1e9, 2),
        "face_count": sum(len(typed("IBody2", b).GetFaces()) for b in bodies),
        "half_tris": len(tris),
        "flat_err_mm": half["err"],
        "flat_size_mm": half["size_mm"],
        "spec": geo["spec"],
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
    _log("SW %s 早绑定=%s" % (sw.RevisionNumber(), sw_conn.binding_info()))
    d, res = build_model(sw, args.square, args.diameter, args.height, args.thick, args.material)
    _log("回读：%s" % res)
    if res["body_count"] != 2:
        raise RuntimeError("实体数不是 2（应为左右 2 个连续半壳）")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    ok = d.SaveAs(args.out)
    if not ok or not os.path.isfile(args.out):
        raise RuntimeError("保存失败：%s" % args.out)
    _log("已保存：%s (%d B)" % (args.out, os.path.getsize(args.out)))
    sw.CloseDoc(d.GetTitle)
    return res


if __name__ == "__main__":
    main()
