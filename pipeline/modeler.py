# -*- coding: utf-8 -*-
"""参数化建模：按设计单在 SolidWorks 里建 3 个板件 + 1 个装配体。

全部走 SolidWorks COM API（typed 接口）。单位：设计单 mm，调 API 时换成 m。
每建完一件立刻量包围盒 + 体积回读，与解析值对比，不一致就如实报错。
"""
import math
import os
import re
import time

import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from sw_conn import typed
import materials as materials_mod
import planes

TPL_DIR = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\templates"
PART_TPL = os.path.join(TPL_DIR, "gb_part.prtdot")
ASM_TPL = os.path.join(TPL_DIR, "gb_assembly.asmdot")

# 默认逻辑键/中文名；实际选择经 planes 模块做中英文候选 + RefPlane 索引兜底
PLANE_TOP = "top"      # 上视基准面 / Top Plane：草图 (x,y) -> 世界 (X, Z=-y)；拉伸沿 +Y
PLANE_FRONT = "front"  # 前视基准面 / Front Plane：草图 (x,y) -> 世界 (X, Y)；拉伸沿 +Z
PLANE_RIGHT = "right"  # 右视基准面 / Right Plane：草图 (x,y) -> 世界 (Z=-x, Y)；拉伸沿 +X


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


def _apply_material(d, material):
    """写入材质并回读。返回 dict：ok/requested/library/material/name/density/mass_kg/error。"""
    out = {"ok": False, "requested": material}
    r = materials_mod.resolve(material)
    if not r and materials_mod.bundled_exists():
        # 随附库未装进 SW 自定义材料目录：自动补装（只新增这一个文件，覆盖前先备份）
        ins = materials_mod.install_library()
        out["library_installed"] = ins
        r = materials_mod.resolve(material) if ins.get("ok") else None
    if not r:
        out["error"] = "材质库未安装或没有牌号 %s（%s）" % (material, materials_mod.install_hint())
        return out
    try:
        pd = typed("IPartDoc", d)
        pd.SetMaterialPropertyName2("", r["library"], r["material"])
        got = pd.GetMaterialPropertyName2("", None)
        name = got[0] if isinstance(got, (tuple, list)) else str(got)
        out["library"] = os.path.basename(r["library"])
        out["material"] = r["material"]
        out["name"] = name
        out["expected_density"] = r["expected_density"]
        if name != r["material"]:
            out["error"] = "材质写入后回读不符：期望 %s，实际 %r" % (r["material"], name)
            return out
        mp = typed("IMassProperty", _ext(d).CreateMassProperty2())
        out["density"] = float(mp.Density)
        out["mass_kg"] = float(mp.Mass)
        out["ok"] = abs(out["density"] - r["expected_density"]) < 1.0
        if not out["ok"]:
            out["error"] = "密度回读 %.1f 与库值 %.1f 不符" % (out["density"], r["expected_density"])
    except Exception as e:
        out["error"] = "写材质失败：%r" % (e,)
    return out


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


# ---------- 草图驱动尺寸（出图用） ----------
def _mark_for_drawing(ret):
    """把 AddAlongX/YDimension / AddDiameterDimension2 返回的尺寸设为「为工程图标注」。
    返回尺寸全名（如 D3@草图1）；失败返回 None（不抛异常）。"""
    if ret is None:
        return None
    try:
        dd = typed("IDisplayDimension", ret)
        dd.MarkedForDrawing = True
        try:
            return str(dd.GetNameForSelection())
        except Exception:
            return "dim"
    except Exception:
        return None


def _segs(sk):
    return [typed("ISketchSegment", s) for s in (typed("ISketch", sk).GetSketchSegments() or [])]


def _pts(sk):
    return [typed("ISketchPoint", p) for p in (typed("ISketch", sk).GetSketchPoints2() or [])]


def _dim_rect(d, sm, sk, L_mm, W_mm):
    """矩形草图（用 4 条 CreateLine 画：底 L / 右 W / 顶 L / 左 W）：
    两条竖边 -> 沿 X 的 L 尺寸（放下方）；两条横边 -> 沿 Y 的 W 尺寸（放右侧）。
    注意：不能用 CreateCornerRectangle——它会自带 2 个尺寸，再标会重复出图。"""
    out = []
    try:
        lines = [s for s in _segs(sk) if s.GetType() == 0]
        if len(lines) >= 4:
            d.ClearSelection2(True)
            lines[1].Select4(False, None)
            lines[3].Select4(True, None)
            out.append(_mark_for_drawing(sm.AddAlongXDimension(L_mm / 2000.0, -W_mm / 2000.0 - 0.012, 0.0)))
            d.ClearSelection2(True)
            lines[0].Select4(False, None)
            lines[2].Select4(True, None)
            out.append(_mark_for_drawing(sm.AddAlongYDimension(L_mm / 1000.0 + 0.012, W_mm / 2000.0, 0.0)))
    except Exception:
        pass
    return [x for x in out if x]


def _dim_gusset(d, sm, sk, GB_mm, GH_mm):
    """三角筋板草图：竖边(0,0)-(0,H) + 斜边 + 横边(-B,0)-(0,0)。
    X 向 B 选横边两端点（y≈0）沿 X 标；Y 向 H 选竖边两端点（x≈0）沿 Y 标。
    注意：不能拿竖线+横线去 AddAlongXDimension——SW 会按两线夹角出成角度尺寸。"""
    out = []
    try:
        pts = _pts(sk)
        on_x = sorted([p for p in pts if abs(float(p.Y)) < 1e-6], key=lambda p: float(p.X))
        on_y = sorted([p for p in pts if abs(float(p.X)) < 1e-6], key=lambda p: float(p.Y))
        if len(on_x) >= 2:
            d.ClearSelection2(True)
            on_x[0].Select4(False, None)
            on_x[-1].Select4(True, None)
            out.append(_mark_for_drawing(sm.AddAlongXDimension(-GB_mm / 2000.0, -0.012, 0.0)))
        if len(on_y) >= 2:
            d.ClearSelection2(True)
            on_y[0].Select4(False, None)
            on_y[-1].Select4(True, None)
            out.append(_mark_for_drawing(sm.AddAlongYDimension(0.012, GH_mm / 2000.0, 0.0)))
    except Exception:
        pass
    return [x for x in out if x]


class Modeler:
    def __init__(self, sw):
        self.sw = sw

    # ---------- 基础 ----------
    def _new_part(self):
        # 关闭最后一个文档后紧接着 NewDocument 偶发返回 None，重试几次
        for _ in range(6):
            raw = self.sw.NewDocument(PART_TPL, 0, 0, 0)
            if raw is not None:
                return typed("IModelDoc2", raw)
            time.sleep(0.8)
        raise RuntimeError("新建零件文档失败（NewDocument 连续返回 None）：%s" % PART_TPL)

    def _select_plane(self, d, name):
        ok, real = planes.select_plane(_ext(d), d, name)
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
        # 4 条线画矩形（不用 CreateCornerRectangle：它会自带尺寸导致出图重复）
        sm.CreateLine(0.0, 0.0, 0.0, L / 1000.0, 0.0, 0.0)                    # 底
        sm.CreateLine(L / 1000.0, 0.0, 0.0, L / 1000.0, W / 1000.0, 0.0)      # 右
        sm.CreateLine(L / 1000.0, W / 1000.0, 0.0, 0.0, W / 1000.0, 0.0)      # 顶
        sm.CreateLine(0.0, W / 1000.0, 0.0, 0.0, 0.0, 0.0)                    # 左
        pts = []
        if h["n"]:
            e, r = h["edge"] / 1000.0, h["d"] / 2000.0
            if h["n"] == 4:
                pts = [(e, e), (L / 1000.0 - e, e), (L / 1000.0 - e, W / 1000.0 - e), (e, W / 1000.0 - e)]
            else:
                pts = [(e, W / 2000.0), (L / 1000.0 - e, W / 2000.0)]
            for px, py in pts:
                sm.CreateCircleByRadius(px, py, 0.0, r)
        # 驱动尺寸：L、W + 每个孔 φd（标为出图，工程图自动带出）
        dims = _dim_rect(d, sm, sm.ActiveSketch, L, W)
        if h["n"]:
            # 圆段快照：加尺寸会改变 GetSketchSegments 的顺序，先取出来再逐孔标注
            circs = [s for s in _segs(sm.ActiveSketch) if s.GetType() != 0]
            for i, (px, py) in enumerate(pts):
                try:
                    if i >= len(circs):
                        break
                    d.ClearSelection2(True)
                    if circs[i].Select4(False, None):
                        # 直径尺寸放在孔外侧 45° 方向，避免压轮廓
                        nm = _mark_for_drawing(d.AddDiameterDimension2(px + r * 1.8, py + r * 1.8, 0.0))
                        if nm:
                            dims.append(nm)
                except Exception:
                    pass
            # 孔位定位：孔心距（X 向两孔 / 4 孔时再加 Y 向两孔）。
            # 用圆心处的草图点来标：选两个圆去标会出成斜向对齐尺寸（实测 94.4 斜边错值）
            try:
                # 注意：加完直径尺寸后 d.SketchManager 的旧包装会失效（AddAlong 返回 None），必须重新取
                sm2 = _sm(d)
                cp = [p for p in _pts(sm2.ActiveSketch)
                      if 1e-6 < float(p.X) < L / 1000.0 - 1e-6 and 1e-6 < float(p.Y) < W / 1000.0 - 1e-6]

                def nearest(px_m, py_m):
                    # pts 为米制草图坐标（与草图点同单位）
                    return min(cp, key=lambda p: (float(p.X) - px_m) ** 2 + (float(p.Y) - py_m) ** 2)

                if cp and h["n"] >= 2:
                    p1 = nearest(*pts[0])
                    p2 = nearest(*pts[1])
                    d.ClearSelection2(True)
                    p1.Select4(False, None)
                    p2.Select4(True, None)
                    nm = _mark_for_drawing(sm2.AddAlongXDimension(L / 2000.0, W / 2000.0, 0.0))
                    if nm:
                        dims.append(nm)
                if cp and h["n"] == 4:
                    p1 = nearest(*pts[0])
                    p4 = nearest(*pts[3])
                    d.ClearSelection2(True)
                    p1.Select4(False, None)
                    p4.Select4(True, None)
                    nm = _mark_for_drawing(sm2.AddAlongYDimension(L / 2000.0, W / 2000.0, 0.0))
                    if nm:
                        dims.append(nm)
            except Exception:
                pass
        sm.InsertSketch(True)
        self._extrude(d, T / 1000.0)
        mat = _apply_material(d, spec["material"])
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
            "features": _feat_names(d), "material_applied": mat, "dims": dims,
        }

    # ---------- 零件 2：立板 ----------
    def build_upright(self, spec, out_dir):
        u = spec["upright"]
        UW, UH, UT = u["W"], u["H"], u["T"]
        d = self._new_part()
        self._select_plane(d, PLANE_FRONT)
        sm = _sm(d)
        sm.InsertSketch(True)
        # 4 条线画矩形（同底板，不用 CreateCornerRectangle）
        sm.CreateLine(0.0, 0.0, 0.0, UW / 1000.0, 0.0, 0.0)
        sm.CreateLine(UW / 1000.0, 0.0, 0.0, UW / 1000.0, UH / 1000.0, 0.0)
        sm.CreateLine(UW / 1000.0, UH / 1000.0, 0.0, 0.0, UH / 1000.0, 0.0)
        sm.CreateLine(0.0, UH / 1000.0, 0.0, 0.0, 0.0, 0.0)
        dims = _dim_rect(d, sm, sm.ActiveSketch, UW, UH)
        sm.InsertSketch(True)
        self._extrude(d, UT / 1000.0)
        mat = _apply_material(d, spec["material"])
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
            "features": _feat_names(d), "material_applied": mat, "dims": dims,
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
        dims = _dim_gusset(d, sm, sm.ActiveSketch, GB, GH)
        sm.InsertSketch(True)
        self._extrude(d, GT / 1000.0)
        mat = _apply_material(d, spec["material"])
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
            "features": _feat_names(d), "material_applied": mat, "dims": dims,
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
        """装配：按期望原点放置（补偿 AddComponent5 的包围盒中心落点）→ 加配合 → 干涉检查 → 保存。"""
        import win32com.client
        b, u, g = spec["base"], spec["upright"], spec["gusset"]
        T, W, UT = b["T"], b["W"], u["T"]
        xs = self.gusset_xs(spec)
        exp = expected_origins(spec, xs)

        # 本机实测：零件未在 SW 里打开时 AddComponent5 直接失败返回 None，先确保都打开；
        # 路径统一成反斜杠绝对路径（正斜杠混合路径偶发失败）
        def _norm(p):
            return os.path.normpath(os.path.abspath(p))

        for p in (parts["base"]["path"], parts["upright"]["path"], parts["gusset"]["path"]):
            try:
                np = _norm(p)
                if self.sw.GetOpenDocumentByName(np) is None:
                    self.sw.OpenDoc(np, 1)
            except Exception:
                pass

        raw = None
        for _ in range(8):
            raw = self.sw.NewDocument(ASM_TPL, 0, 0, 0)
            if raw is not None:
                break
            time.sleep(0.8)
        if raw is None:
            raise RuntimeError("新建装配体失败：%s" % ASM_TPL)
        d = win32com.client.Dispatch(raw)
        asm = typed("IAssemblyDoc", raw)
        ext = typed("IModelDocExtension", raw.Extension)
        md = typed("IModelDoc2", raw)
        title = d.GetTitle

        def center_of(p):
            bb = p["bbox_mm"]  # [xmin,ymin,zmin,xmax,ymax,zmax] mm
            return ((bb[0] + bb[3]) / 2000.0, (bb[1] + bb[4]) / 2000.0, (bb[2] + bb[5]) / 2000.0)

        centers = {"base": center_of(parts["base"]), "upright": center_of(parts["upright"]),
                   "gusset": center_of(parts["gusset"])}
        jobs = [("base", parts["base"]["path"], exp["base"]),
                ("upright", parts["upright"]["path"], exp["upright"])]
        for i, gx in enumerate(xs):
            jobs.append(("gusset_%d" % (i + 1), parts["gusset"]["path"], exp["gusset_%d" % (i + 1)]))
        added = []
        for tag, path, O in jobs:
            c0 = centers["gusset" if tag.startswith("gusset") else tag]
            P = tuple(O[i] + c0[i] for i in range(3))
            np = _norm(path)
            c = None
            tries = 0
            for tries in range(1, 6):
                try:
                    if self.sw.GetOpenDocumentByName(np) is None:
                        self.sw.OpenDoc(np, 1)
                except Exception:
                    pass
                c = asm.AddComponent5(np, 0, "", False, "", float(P[0]), float(P[1]), float(P[2]))
                if c is not None:
                    break
                # 偶发返回 None（SW 刚建完文档/前一次保存未落稳）：激活装配体文档后重试
                try:
                    self.sw.ActivateDoc3(title, False, 0, 0)
                except Exception:
                    pass
                time.sleep(0.7)
            added.append({"tag": tag, "file": os.path.basename(path), "added": c is not None, "tries": tries})

        def match_tag(nm):
            low = str(nm).lower()
            if low.startswith("base-"):
                return "base"
            if low.startswith("upright-"):
                return "upright"
            m = re.match(r"gusset-(\d+)$", low)
            return "gusset_%s" % m.group(1) if m else None

        comps = {}
        for c in (asm.GetComponents(True) or []):
            cc = typed("IComponent2", c)
            tg = match_tag(cc.Name2)
            if tg:
                comps[tg] = cc
        missing = [t for t in exp if t not in comps]
        if missing:
            raise RuntimeError("装配体缺少实例：%s（已加：%s）" % (missing, [a["tag"] for a in added if a["added"]]))

        try:
            base_fixed = bool(comps["base"].IsFixed())
        except Exception:
            base_fixed = None

        # ---------- 配合 ----------
        def select_plane(plane, comp, append):
            ok, _real = planes.select_component_plane(ext, plane, comp, title, append)
            return ok

        def origin_mm(tag):
            return [round(v * 1000.0, 2) for v in _origin(comps[tag])]

        def all_ok(tol=5e-4):
            for t, cc in comps.items():
                if not _close3(_origin(cc), exp[t], tol):
                    return False, t
            return True, None

        def add_mate(m, flip):
            md.ClearSelection2(True)
            a1 = select_plane(m["p1"], inst_names[m["c1"]], False)
            a2 = select_plane(m["p2"], inst_names[m["c2"]], True)
            if not (a1 and a2):
                return False, "基准面选中失败(%s/%s)" % (a1, a2)
            if m["kind"] == "dist":
                r = asm.AddMate5(5, 2, bool(flip), float(m["d"]) / 1000.0,
                                 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False, False, 0)
            else:
                r = asm.AddMate5(0, 2, False, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False, False, 0)
            if isinstance(r, (tuple, list)):
                mate, err = (r + (None, None))[:2]
            else:
                mate, err = r, None
            return (mate is not None and err == 1), err

        inst_names = {}
        for t in exp:
            nm = comps[t].Name2
            inst_names[t] = nm  # 例：base-1 / gusset-2
        # 兼容 exp 的 tag（gusset_1）与实例名前缀（gusset-1）
        inv = {t: comps[t].Name2 for t in comps}

        mates_log = []
        for m in mate_plan(spec, xs):
            c1 = m["c1"]
            target = c1 if c1 in exp else c1
            if target.endswith("_1"):
                pass
            rec = {"part": c1, "kind": m["kind"], "plane1": m["p1"], "comp1": inv.get(c1, c1),
                   "plane2": m["p2"], "comp2": inv.get(m["c2"], m["c2"]),
                   "dist_mm": m["d"], "ok": False}
            ok, info = add_mate(m, m["flip"])
            good, bad_tag = all_ok()
            if ok and good:
                rec.update({"ok": True, "flip": bool(m["flip"])})
            else:
                # 方向不对（距离配合落在基准面另一侧）：撤销这次配合，翻转换边再试一次
                try:
                    md.EditUndo2(1)
                except Exception:
                    pass
                ok2, info2 = add_mate(m, not m["flip"])
                good2, bad2 = all_ok()
                rec.update({"ok": bool(ok2 and good2), "flip": bool(not m["flip"]), "retried": True,
                            "first_err": info, "err": info2, "bad_tag": bad2})
            mates_log.append(rec)

        try:
            md.EditRebuild3()
        except Exception:
            pass
        origins = {t: origin_mm(t) for t in exp}
        exp_mm = {t: [round(v * 1000.0, 2) for v in exp[t]] for t in exp}
        origins_ok, bad = all_ok()

        # ---------- 装配干涉检查（真实几何，替代解析预判） ----------
        interf = _interference_check(asm)

        # ---------- 保存 ----------
        path = os.path.join(out_dir, "bracket.SLDASM")
        os.makedirs(out_dir, exist_ok=True)
        ok = d.SaveAs(path)
        if not ok or not os.path.isfile(path):
            raise RuntimeError("装配体保存失败：%s" % path)
        size = os.path.getsize(path)

        # 回读体积（装配体质量属性）与三件之和对比
        vol, err = None, None
        try:
            mp = typed("IMassProperty", ext.CreateMassProperty2())
            vol = float(mp.Volume)
        except Exception as e:
            err = str(e)
        expect_vol = (parts["base"]["volume_m3"] + parts["upright"]["volume_m3"]
                      + g["n"] * parts["gusset"]["volume_m3"])
        return {
            "path": path, "bytes": size,
            "added": added, "base_fixed": base_fixed,
            "origins_mm": origins, "expected_origins_mm": exp_mm, "origins_ok": bool(origins_ok),
            "mates": mates_log,
            "mates_ok": all(m["ok"] for m in mates_log) and len(mates_log) == len(mate_plan(spec, xs)),
            "interference": interf,
            "volume_m3": vol, "expected_volume_m3": expect_vol,
            "volume_ok": (vol is not None and abs(vol - expect_vol) / expect_vol < 5e-3),
            "volume_err": err,
            "note": "底板固定；立板/筋板用基准面距离+重合配合定位（配合值取自设计单），改参数重跑流水线即重算。",
        }


def _origin(comp):
    a = typed("IMathTransform", comp.Transform2).ArrayData
    return [float(a[9]), float(a[10]), float(a[11])]


def _close3(a, b, tol=3e-4):
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def expected_origins(spec, xs):
    """各实例零件原点在装配体里的期望世界坐标（m）。"""
    b, u = spec["base"], spec["upright"]
    out = {"base": (0.0, 0.0, b["W"] / 1000.0), "upright": (0.0, b["T"] / 1000.0, 0.0)}
    for i, gx in enumerate(xs):
        out["gusset_%d" % (i + 1)] = (gx / 1000.0, b["T"] / 1000.0, u["T"] / 1000.0)
    return out


def mate_plan(spec, xs):
    """配合方案（全部用基准面，选面名 = 面名@实例名@装配体标题）。
    flip 为默认方向；不匹配时期望原点校验会触发撤销翻转换边重试。"""
    b, u = spec["base"], spec["upright"]
    T, W, UT = b["T"], b["W"], u["T"]
    plan = [
        {"c1": "upright", "kind": "dist", "p1": "上视基准面", "p2": "上视基准面", "c2": "base", "d": T, "flip": True,
         "why": "立板底面(上视基准面)距底板底面(上视基准面) = 底板厚 T"},
        {"c1": "upright", "kind": "coinc", "p1": "右视基准面", "p2": "右视基准面", "c2": "base", "d": 0.0, "flip": False,
         "why": "立板与底板 X 方向对齐（右视基准面重合）"},
        {"c1": "upright", "kind": "dist", "p1": "前视基准面", "p2": "前视基准面", "c2": "base", "d": W, "flip": False,
         "why": "立板前视面距底板前视面(位于 z=W) = 底板宽 W，即立板落在 z=0 后沿"},
    ]
    for i, gx in enumerate(xs):
        c = "gusset_%d" % (i + 1)
        plan += [
            {"c1": c, "kind": "dist", "p1": "前视基准面", "p2": "前视基准面", "c2": "upright", "d": UT, "flip": True,
             "why": "筋板前视面距立板前视面(z=0) = 立板厚 T"},
            {"c1": c, "kind": "dist", "p1": "上视基准面", "p2": "上视基准面", "c2": "base", "d": T, "flip": True,
             "why": "筋板上视面距底板上视面 = 底板厚 T（坐落在底板上表面）"},
            {"c1": c, "kind": "dist", "p1": "右视基准面", "p2": "右视基准面", "c2": "base", "d": gx, "flip": True,
             "why": "筋板右视面距底板右视面 = 筋板 X 起点"},
        ]
    return plan


def _interference_check(asm):
    """真实装配干涉检查（InterferenceDetectionMgr，重合面不算干涉）。"""
    out = {"checked": False, "count": None, "items": []}
    try:
        mgr = typed("IInterferenceDetectionMgr", asm.InterferenceDetectionManager)
        for k, v in (("TreatCoincidenceAsInterference", False), ("IncludeMultibodyPartInterferences", False),
                     ("TreatSubAssembliesAsComponents", True), ("ShowIgnoredInterferences", False),
                     ("CreateFastenersFolder", False), ("IgnoreHiddenBodies", False)):
            try:
                setattr(mgr, k, v)
            except Exception:
                pass
        arr = mgr.GetInterferences()
        if arr is None:
            arr = ()
        elif not isinstance(arr, (tuple, list)):
            arr = (arr,)
        items = []
        for it in arr:
            ii = typed("IInterference", it)
            try:
                comps = [typed("IComponent2", c).Name2 for c in (ii.Components or [])]
            except Exception:
                comps = []
            try:
                v = float(ii.Volume)
            except Exception:
                v = None
            items.append({"components": comps, "volume_m3": v})
        try:
            mgr.Done()
        except Exception:
            pass
        out = {"checked": True, "count": len(items), "items": items}
    except Exception as e:
        out = {"checked": False, "count": None, "items": [], "error": str(e)}
    return out
