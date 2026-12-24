# -*- coding: utf-8 -*-
"""参数化建模：按设计单在 SolidWorks 里建 3 个板件 + 1 个装配体。

全部走 SolidWorks COM API（typed 接口）。单位：设计单 mm，调 API 时换成 m。
每建完一件立刻量包围盒 + 体积回读，与解析值对比，不一致就如实报错。
"""
import math
import os

import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from sw_conn import typed

TPL_DIR = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates"
PART_TPL = os.path.join(TPL_DIR, "gb_part.prtdot")
ASM_TPL = os.path.join(TPL_DIR, "gb_assembly.asmdot")

# 平面名取自本机中文版 SW2023 的基准面名
PLANE_TOP = "上视基准面"    # 草图 (x,y) -> 世界 (X, Z=-y)；拉伸沿 +Y
PLANE_FRONT = "前视基准面"  # 草图 (x,y) -> 世界 (X, Y)；拉伸沿 +Z
PLANE_RIGHT = "右视基准面"  # 草图 (x,y) -> 世界 (Z=-x, Y)；拉伸沿 +X


def _ext(d):
    return typed("IModelDocExtension", d.Extension)


def _sm(d):
    return typed("ISketchManager", d.SketchManager)


def _fm(d):
    return typed("IFeatureManager", d.FeatureManager)


def _bbox_mm(d):
    b = typed("IPartDoc", d).GetPartBox(True)
    return [round(float(x) * 1000.0, 2) for x in b]


def _vol_m3(d):
    mp = typed("IMassProperty", _ext(d).CreateMassProperty2())
    return float(mp.Volume)


def _feat_names(d):
    out = []
    f = typed("IFeature", d.FirstFeature())
    while f is not None:
        nm = getattr(f, "Name")
        nm = nm() if callable(nm) else nm
        out.append(str(nm))
        nx = getattr(f, "GetNextFeature")
        f = typed("IFeature", nx() if callable(nx) else nx)
    return out


def _close(a, b, tol=0.05):
    return abs(a - b) <= tol


def _bbox_ok(actual, expect, tol=0.05):
    return len(actual) == 6 and all(_close(a, e, tol) for a, e in zip(actual, expect))


class Modeler:
    def __init__(self, sw):
        self.sw = sw

    # ---------- 基础 ----------
    def _new_part(self):
        return typed("IModelDoc2", self.sw.NewDocument(PART_TPL, 0, 0, 0))

    def _select_plane(self, d, name):
        ok = _ext(d).SelectByID2(name, "PLANE", 0, 0, 0, False, 0, None, 0)
        if not ok:
            raise RuntimeError("选不中基准面：%s" % name)
        return ok

    def _extrude(self, d, thick_m):
        f = _fm(d).FeatureExtrusion2(True, False, False, 0, 0, float(thick_m), 0.0,
            False, False, False, False, 0.0, 0.0, False, False, False, False,
            True, True, True, 0, 0.0, False)
        if not f:
            raise RuntimeError("拉伸特征创建失败")
        return f

    def _save(self, d, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ok = d.SaveAs(path)
        if not ok or not os.path.isfile(path):
            raise RuntimeError("保存失败：%s" % path)
        return os.path.getsize(path)

    # ---------- 零件 1：底板（带孔） ----------
    def build_base(self, spec, out_dir):
        b = spec["base"]
        L, W, T = b["L"], b["W"], b["T"]
        h = b["holes"]
        d = self._new_part()
        self._select_plane(d, PLANE_TOP)
        sm = _sm(d)
        sm.InsertSketch(True)
        sm.CreateCornerRectangle(0.0, 0.0, 0.0, L / 1000.0, W / 1000.0, 0.0)
        if h["n"]:
            e, r = h["edge"] / 1000.0, h["d"] / 2000.0
            if h["n"] == 4:
                pts = [(e, e), (L / 1000.0 - e, e), (L / 1000.0 - e, W / 1000.0 - e), (e, W / 1000.0 - e)]
            else:
                pts = [(e, W / 2000.0), (L / 1000.0 - e, W / 2000.0)]
            for px, py in pts:
                sm.CreateCircleByRadius(px, py, 0.0, r)
        sm.InsertSketch(True)
        self._extrude(d, T / 1000.0)
        path = os.path.join(out_dir, "base.SLDPRT")
        size = self._save(d, path)
        bbox = _bbox_mm(d)
        vol = _vol_m3(d)
        expect_bbox = [0.0, 0.0, -W, L, T, 0.0]
        expect_vol = (L * W - h["n"] * math.pi * (h["d"] / 2.0) ** 2) * T / 1e9
        return {
            "path": path, "bytes": size, "bbox_mm": bbox, "volume_m3": vol,
            "expected_bbox_mm": expect_bbox, "expected_volume_m3": expect_vol,
            "bbox_ok": _bbox_ok(bbox, expect_bbox),
            "volume_ok": abs(vol - expect_vol) / expect_vol < 2e-3,
            "features": _feat_names(d),
        }

    # ---------- 零件 2：立板 ----------
    def build_upright(self, spec, out_dir):
        u = spec["upright"]
        UW, UH, UT = u["W"], u["H"], u["T"]
        d = self._new_part()
        self._select_plane(d, PLANE_FRONT)
        sm = _sm(d)
        sm.InsertSketch(True)
        sm.CreateCornerRectangle(0.0, 0.0, 0.0, UW / 1000.0, UH / 1000.0, 0.0)
        sm.InsertSketch(True)
        self._extrude(d, UT / 1000.0)
        path = os.path.join(out_dir, "upright.SLDPRT")
        size = self._save(d, path)
        bbox = _bbox_mm(d)
        vol = _vol_m3(d)
        expect = [0.0, 0.0, 0.0, UW, UH, UT]
        expect_vol = UW * UH * UT / 1e9
        return {
            "path": path, "bytes": size, "bbox_mm": bbox, "volume_m3": vol,
            "expected_bbox_mm": expect, "expected_volume_m3": expect_vol,
            "bbox_ok": _bbox_ok(bbox, expect),
            "volume_ok": abs(vol - expect_vol) / expect_vol < 2e-3,
            "features": _feat_names(d),
        }

    # ---------- 零件 3：三角筋板 ----------
    def build_gusset(self, spec, out_dir):
        g = spec["gusset"]
        GB, GH, GT = g["B"], g["H"], g["T"]
        d = self._new_part()
        self._select_plane(d, PLANE_RIGHT)
        sm = _sm(d)
        sm.InsertSketch(True)
        # 右视草图 x 正方向对应世界 -Z；画负 x 使三角水平边朝 +Z（贴立板背面伸向底板内侧）
        sm.CreateLine(0.0, 0.0, 0.0, 0.0, GH / 1000.0, 0.0)
        sm.CreateLine(0.0, GH / 1000.0, 0.0, -GB / 1000.0, 0.0, 0.0)
        sm.CreateLine(-GB / 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        sm.InsertSketch(True)
        self._extrude(d, GT / 1000.0)
        path = os.path.join(out_dir, "gusset.SLDPRT")
        size = self._save(d, path)
        bbox = _bbox_mm(d)
        vol = _vol_m3(d)
        expect = [0.0, 0.0, 0.0, GT, GH, GB]
        expect_vol = 0.5 * GB * GH * GT / 1e9
        return {
            "path": path, "bytes": size, "bbox_mm": bbox, "volume_m3": vol,
            "expected_bbox_mm": expect, "expected_volume_m3": expect_vol,
            "bbox_ok": _bbox_ok(bbox, expect),
            "volume_ok": abs(vol - expect_vol) / expect_vol < 2e-3,
            "features": _feat_names(d),
        }

    # ---------- 装配体 ----------
    def gusset_xs(self, spec):
        """两片筋板在 X 方向的起点（mm）。1 片居中，2 片放 0.28L 与 0.66L，避让底板孔。"""
        b = spec["base"]
        g = spec["gusset"]
        L, GT = b["L"], g["T"]
        if g["n"] == 1:
            return [round((L - GT) / 2.0, 1)]
        if g["n"] == 2:
            return [round(0.28 * L, 1), round(0.66 * L, 1)]
        return []

    def build_assembly(self, spec, out_dir, parts):
        import win32com.client
        b, u, g = spec["base"], spec["upright"], spec["gusset"]
        raw = self.sw.NewDocument(ASM_TPL, 0, 0, 0)
        d = win32com.client.Dispatch(raw)
        placed = []

        def add(path, x, y, z, tag):
            c = d.AddComponent5(path, 0, "", False, "", float(x), float(y), float(z))
            placed.append({"tag": tag, "x_mm": round(x * 1000, 2), "y_mm": round(y * 1000, 2), "z_mm": round(z * 1000, 2)})
            return c

        add(parts["base"]["path"], 0.0, 0.0, b["W"] / 1000.0, "base")
        add(parts["upright"]["path"], 0.0, b["T"] / 1000.0, 0.0, "upright")
        for i, gx in enumerate(self.gusset_xs(spec)):
            add(parts["gusset"]["path"], gx / 1000.0, b["T"] / 1000.0, u["T"] / 1000.0, "gusset_%d" % (i + 1))

        path = os.path.join(out_dir, "bracket.SLDASM")
        os.makedirs(out_dir, exist_ok=True)
        ok = d.SaveAs(path)
        if not ok or not os.path.isfile(path):
            raise RuntimeError("装配体保存失败：%s" % path)
        size = os.path.getsize(path)

        # 回读体积（装配体质量属性）与预期对比
        vol = None
        err = None
        try:
            dr = typed("IModelDoc2", raw)
            mp = typed("IMassProperty", _ext(dr).CreateMassProperty2())
            vol = float(mp.Volume)
        except Exception as e:
            err = str(e)
        expect_vol = (parts["base"]["volume_m3"] + parts["upright"]["volume_m3"]
                      + g["n"] * parts["gusset"]["volume_m3"])
        return {
            "path": path, "bytes": size, "placed": placed,
            "volume_m3": vol, "expected_volume_m3": expect_vol,
            "volume_ok": (vol is not None and abs(vol - expect_vol) / expect_vol < 5e-3),
            "volume_err": err,
            "note": "装配体按坐标定位（未加配合约束）；修改参数后位置由公式重新计算。",
        }
