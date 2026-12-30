# -*- coding: utf-8 -*-
"""SolidWorks 特征建模总线（V3.4.0）：按特征清单在 SolidWorks 里新建零件并逐特征回读校验。

定位：把「只能拉伸凸台」扩成可编排的特征清单（SolidWorks 原生特征，不是图像/网格近似）。
安全边界：只 `sw.NewPart()` 新建零件，结果只写到调用方给的 out_path；不打开、不修改用户已有文档。

支持的特征（op，坐标/尺寸单位 mm；世界坐标按 SolidWorks 默认：X 右、Y 上、Z 前）：
    extrude        拉伸凸台（rect 矩形 或 circle 圆，可带 x0/y0 偏移）
    cut            拉伸切除（圆/矩形，贯穿全部或给定深度）
    revolve        旋转凸台（草图中心线 + 闭合轮廓，360° / 给定角度）
    fillet         圆角（按世界坐标边两端点定位边）
    chamfer        倒角（同上，等距 d×45° 或给定角度）
    shell          抽壳（按面上一点选面，向内给壁厚）
    linear_pattern 线性阵列（选一个已建特征 + 方向边）
    mirror         镜像（选一个已建特征 + top/front/right 基准面）
    props          写文件自定义属性（图号/名称/材料/质量/比例/日期…）
    configuration  新增配置（配置名）
    polygon        正多边形拉伸凸台（V4.2 新增；ISketchManager.CreatePolygon 真机验证）
    slot           直槽拉伸凸台（V4.2 新增；ISketchManager.CreateSketchSlot 真机验证）
    circular_pattern 圆周阵列（V4.2 新增；FeatureCircularPattern4 真机验证，角度用度、间隔自动按等分）
    move_copy_body 平移/复制实体（V4.2 新增；InsertMoveCopyBody2 历史实测槽位，AddSelectionListObject 选实体）

纯函数 validate_plan() 不依赖 COM，可离线单测；COM 调用集中在 _Runner。
真机验证记录见 D:/deliverables/solidworks-copilot优化参考/2026-12-26/V3.4.0_融合交付报告.md。
"""
import math
import os
import time

PLANES = ("top", "front", "right")
PLANE_CN = {"top": "上视基准面", "front": "前视基准面", "right": "右视基准面"}
FEATURE_TYPES = ("extrude", "cut", "revolve", "fillet", "chamfer", "shell",
                 "linear_pattern", "mirror", "props", "configuration",
                 "polygon", "slot", "circular_pattern", "move_copy_body")
MAX_FEATURES = 40
MAX_DIM_MM = 10000.0
SKIP_FEATURE_TYPES = {
    "RefPlane", "OriginProfileFeature", "MaterialFolder", "EqnFolder", "ConfigTableFolder", "SensorFolder",
    "DocsFolder", "DetailCabinet", "InkMarkupFolder", "EnvFolder", "HistoryFolder", "SelectionSetFolder",
    "FavoriteFolder", "SolidBodyFolder", "SurfaceBodyFolder", "CommentsFolder", "FeatureFolder",
}


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _chk_num(v, lo, hi, label, errs, allow_zero=False):
    if not _is_num(v):
        errs.append("%s 必须是数字" % label)
        return None
    f = float(v)
    low_ok = (f >= lo) if (lo < 0 or allow_zero) else (f > lo)
    if not low_ok or f > hi:
        errs.append("%s 超出范围（%s..%g mm）" % (label, ("≥%g" % lo) if lo < 0 else ("0" if allow_zero else ">0"), hi))
        return None
    return f


def _chk_point(p, label, errs, n=3, lim=MAX_DIM_MM):
    if not isinstance(p, (list, tuple)) or len(p) != n:
        errs.append("%s 必须是 %d 个数字的坐标" % (label, n))
        return None
    out = []
    for k, x in enumerate(p):
        if not _is_num(x) or abs(float(x)) > lim:
            errs.append("%s[%d] 不是有效坐标（|mm|≤%g）" % (label, k, lim))
            return None
        out.append(float(x))
    return out


def _chk_rect(d, prefix, errs):
    if not isinstance(d, dict):
        errs.append("%s 必须是 {L,W[,x0,y0]} 对象" % prefix)
        return None
    L = _chk_num(d.get("L"), 0, MAX_DIM_MM, prefix + ".L", errs)
    W = _chk_num(d.get("W"), 0, MAX_DIM_MM, prefix + ".W", errs)
    x0 = _chk_num(d.get("x0", 0.0), -MAX_DIM_MM, MAX_DIM_MM, prefix + ".x0", errs, allow_zero=True)
    y0 = _chk_num(d.get("y0", 0.0), -MAX_DIM_MM, MAX_DIM_MM, prefix + ".y0", errs, allow_zero=True)
    if None in (L, W, x0, y0):
        return None
    return {"L": L, "W": W, "x0": x0, "y0": y0}


def _chk_circle(d, prefix, errs):
    if not isinstance(d, dict):
        errs.append("%s 必须是 {cx,cy,r} 对象" % prefix)
        return None
    cx = _chk_num(d.get("cx", 0.0), -MAX_DIM_MM, MAX_DIM_MM, prefix + ".cx", errs, allow_zero=True)
    cy = _chk_num(d.get("cy", 0.0), -MAX_DIM_MM, MAX_DIM_MM, prefix + ".cy", errs, allow_zero=True)
    r = _chk_num(d.get("r"), 0, MAX_DIM_MM, prefix + ".r", errs)
    if None in (cx, cy, r):
        return None
    return {"cx": cx, "cy": cy, "r": r}


def _chk_edges(d, errs):
    edges = d.get("edges")
    if not isinstance(edges, list) or not (1 <= len(edges) <= 64):
        errs.append("edges 必须是 1..64 条边的列表，每条边=[[x,y,z],[x,y,z]]（世界坐标 mm）")
        return None
    out = []
    for k, e in enumerate(edges):
        if not isinstance(e, (list, tuple)) or len(e) != 2:
            errs.append("edges[%d] 必须是 [起点, 终点]" % k)
            return None
        a = _chk_point(e[0], "edges[%d][0]" % k, errs)
        b = _chk_point(e[1], "edges[%d][1]" % k, errs)
        if a is None or b is None:
            return None
        if a == b:
            errs.append("edges[%d] 起点终点相同" % k)
            return None
        out.append([a, b])
    return out


def validate_plan(plan):
    """校验特征清单（纯函数）。返回 (normalized_features, errors)；有 errors 时不得执行。"""
    errs = []
    if isinstance(plan, list):
        plan = {"features": plan}
    if not isinstance(plan, dict):
        return [], ["plan 必须是对象 {features:[...]}"]
    feats = plan.get("features")
    if not isinstance(feats, list) or not feats:
        return [], ["plan.features 必须是非空列表"]
    if len(feats) > MAX_FEATURES:
        return [], ["plan.features 最多 %d 项（当前 %d）" % (MAX_FEATURES, len(feats))]
    out = []
    for i, f in enumerate(feats):
        p = "特征[%d]" % i
        if not isinstance(f, dict):
            errs.append(p + " 必须是对象")
            continue
        t = str(f.get("type") or "").lower()
        if t not in FEATURE_TYPES:
            errs.append("%s 类型 %r 不支持（可用：%s）" % (p, f.get("type"), "、".join(FEATURE_TYPES)))
            continue
        r = {"type": t}
        if t == "extrude":
            r["plane"] = str(f.get("plane") or "top").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
            r["depth"] = _chk_num(f.get("depth"), 0, MAX_DIM_MM, p + ".depth", errs)
            if f.get("rect") is not None:
                r["rect"] = _chk_rect(f.get("rect"), p + ".rect", errs)
            elif f.get("circle") is not None:
                r["circle"] = _chk_circle(f.get("circle"), p + ".circle", errs)
            else:
                errs.append(p + " 需要 rect 或 circle 之一")
        elif t == "cut":
            r["plane"] = str(f.get("plane") or "top").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
            if f.get("circle") is not None:
                r["circle"] = _chk_circle(f.get("circle"), p + ".circle", errs)
            elif f.get("rect") is not None:
                r["rect"] = _chk_rect(f.get("rect"), p + ".rect", errs)
            else:
                errs.append(p + " 需要 circle 或 rect 之一")
            through = f.get("through", True)
            if not isinstance(through, bool):
                errs.append(p + ".through 必须是布尔值")
            r["through"] = bool(through)
            if not r["through"]:
                r["depth"] = _chk_num(f.get("depth"), 0, MAX_DIM_MM, p + ".depth", errs)
        elif t == "revolve":
            r["plane"] = str(f.get("plane") or "right").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
            prof = f.get("profile")
            if not isinstance(prof, list) or not (3 <= len(prof) <= 64):
                errs.append(p + ".profile 必须是 3..64 个 [u,v] 点的闭合轮廓")
            else:
                pts = []
                for k, pt in enumerate(prof):
                    if not isinstance(pt, (list, tuple)) or len(pt) != 2 or not all(_is_num(x) for x in pt):
                        errs.append("%s.profile[%d] 必须是 [u,v] 数字" % (p, k))
                        break
                    pts.append([float(pt[0]), float(pt[1])])
                if len(pts) == len(prof):
                    r["profile"] = pts
            axis = f.get("axis")
            if axis is not None:
                if not isinstance(axis, (list, tuple)) or len(axis) != 4 or not all(_is_num(x) for x in axis):
                    errs.append(p + ".axis 必须是 [x1,y1,x2,y2] 数字（草图坐标 mm）")
                else:
                    r["axis"] = [float(x) for x in axis]
            ang = f.get("angle", 360.0)
            if not _is_num(ang) or not (0 < float(ang) <= 360):
                errs.append(p + ".angle 必须在 (0,360] 度")
            else:
                r["angle"] = float(ang)
        elif t in ("fillet", "chamfer"):
            r["edges"] = _chk_edges(f, errs)
            if t == "fillet":
                r["r"] = _chk_num(f.get("r"), 0, MAX_DIM_MM, p + ".r", errs)
            else:
                r["d"] = _chk_num(f.get("d"), 0, MAX_DIM_MM, p + ".d", errs)
                ang = f.get("angle", 45.0)
                if not _is_num(ang) or not (0 < float(ang) < 90):
                    errs.append(p + ".angle 必须在 (0,90) 度")
                else:
                    r["angle"] = float(ang)
        elif t == "shell":
            r["t"] = _chk_num(f.get("t"), 0, MAX_DIM_MM, p + ".t", errs)
            r["face"] = _chk_point(f.get("face"), p + ".face", errs)
            outward = f.get("outward", False)
            if not isinstance(outward, bool):
                errs.append(p + ".outward 必须是布尔值")
            r["outward"] = bool(outward)
        elif t == "linear_pattern":
            name = f.get("feature")
            if not isinstance(name, str) or not name.strip():
                errs.append(p + ".feature 必须是已建特征名（如 切除-拉伸1）")
            r["feature"] = str(name or "").strip()
            n = f.get("n")
            if isinstance(n, bool) or not isinstance(n, int) or not (2 <= n <= 200):
                errs.append(p + ".n 必须是 2..200 的整数")
            r["n"] = n
            r["spacing"] = _chk_num(f.get("spacing"), 0, MAX_DIM_MM, p + ".spacing", errs)
            de = f.get("direction_edge")
            if isinstance(de, (list, tuple)) and len(de) == 2:
                a = _chk_point(de[0], p + ".direction_edge[0]", errs)
                b = _chk_point(de[1], p + ".direction_edge[1]", errs)
                r["direction_edge"] = [a, b] if a and b else None
            else:
                errs.append(p + ".direction_edge 必须是 [[x,y,z],[x,y,z]]（世界坐标 mm，取一条沿阵列方向的边）")
        elif t == "mirror":
            name = f.get("feature")
            if not isinstance(name, str) or not name.strip():
                errs.append(p + ".feature 必须是已建特征名")
            r["feature"] = str(name or "").strip()
            r["plane"] = str(f.get("plane") or "right").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
        elif t == "props":
            vals = f.get("values")
            if not isinstance(vals, dict) or not (1 <= len(vals) <= 50):
                errs.append(p + ".values 必须是 1..50 个键值的对象")
            else:
                clean = {}
                for k, v in vals.items():
                    k = str(k).strip()
                    if not k or len(k) > 60:
                        errs.append("%s.values 键名非法：%r" % (p, k))
                        continue
                    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
                        errs.append("%s.values[%s] 只能是字符串/数字" % (p, k))
                        continue
                    clean[k] = str(v)
                r["values"] = clean
        elif t == "configuration":
            nm = f.get("name")
            if not isinstance(nm, str) or not nm.strip() or len(nm) > 60:
                errs.append(p + ".name 必须是非空配置名（≤60 字符）")
            r["name"] = str(nm or "").strip()
            r["comment"] = str(f.get("comment") or "")[:200]
        elif t == "polygon":
            r["plane"] = str(f.get("plane") or "top").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
            sides = f.get("sides")
            if isinstance(sides, bool) or not isinstance(sides, int) or not (3 <= sides <= 64):
                errs.append(p + ".sides 必须是 3..64 的整数")
            r["sides"] = sides
            r["cx"] = _chk_num(f.get("cx", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".cx", errs, allow_zero=True)
            r["cy"] = _chk_num(f.get("cy", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".cy", errs, allow_zero=True)
            r["circumradius"] = _chk_num(f.get("circumradius"), 0, MAX_DIM_MM, p + ".circumradius", errs)
            r["depth"] = _chk_num(f.get("depth"), 0, MAX_DIM_MM, p + ".depth", errs)
            r["inscribed"] = bool(f.get("inscribed", True))
        elif t == "slot":
            r["plane"] = str(f.get("plane") or "top").lower()
            if r["plane"] not in PLANES:
                errs.append(p + ".plane 只能是 top/front/right")
            r["width"] = _chk_num(f.get("width"), 0, MAX_DIM_MM, p + ".width", errs)
            r["x1"] = _chk_num(f.get("x1", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".x1", errs, allow_zero=True)
            r["y1"] = _chk_num(f.get("y1", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".y1", errs, allow_zero=True)
            r["x2"] = _chk_num(f.get("x2"), -MAX_DIM_MM, MAX_DIM_MM, p + ".x2", errs, allow_zero=True)
            r["y2"] = _chk_num(f.get("y2", 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + ".y2", errs, allow_zero=True)
            r["depth"] = _chk_num(f.get("depth"), 0, MAX_DIM_MM, p + ".depth", errs)
            if None not in (r["x1"], r["y1"], r["x2"], r["y2"]) and abs(r["x2"] - r["x1"]) + abs(r["y2"] - r["y1"]) < 1e-9:
                errs.append(p + " 直槽两端圆心重合（需要 x1,y1 != x2,y2）")
        elif t == "circular_pattern":
            name = f.get("feature")
            if not isinstance(name, str) or not name.strip():
                errs.append(p + ".feature 必须是已建特征名")
            r["feature"] = str(name or "").strip()
            n = f.get("n")
            if isinstance(n, bool) or not isinstance(n, int) or not (2 <= n <= 200):
                errs.append(p + ".n 必须是 2..200 的整数")
            r["n"] = n
            ang = f.get("angle_deg", 360.0)
            if not _is_num(ang) or not (0 < float(ang) <= 360):
                errs.append(p + ".angle_deg 必须在 (0,360] 度")
            else:
                r["angle_deg"] = float(ang)
            ae = f.get("axis_edge")
            if isinstance(ae, (list, tuple)) and len(ae) == 2:
                a = _chk_point(ae[0], p + ".axis_edge[0]", errs)
                b = _chk_point(ae[1], p + ".axis_edge[1]", errs)
                r["axis_edge"] = [a, b] if a and b else None
            else:
                errs.append(p + ".axis_edge 必须是 [[x,y,z],[x,y,z]]（世界坐标 mm，取一条沿旋转轴/圆边的边）")
        elif t == "move_copy_body":
            for k in ("tx", "ty", "tz"):
                r[k] = _chk_num(f.get(k, 0.0), -MAX_DIM_MM, MAX_DIM_MM, p + "." + k, errs, allow_zero=True)
            cp = f.get("copy", False)
            if not isinstance(cp, bool):
                errs.append(p + ".copy 必须是布尔值")
            r["copy"] = bool(cp)
            nc = f.get("n_copies", 1)
            if isinstance(nc, bool) or not isinstance(nc, int) or not (1 <= nc <= 20):
                errs.append(p + ".n_copies 必须是 1..20 的整数")
            r["n_copies"] = nc
        out.append(r)
    return out, errs


# ----------------------------------------------------------------------
# COM 执行层（只在真机 SolidWorks 下走；单测用 validate_plan / mock）
# ----------------------------------------------------------------------
def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


class _Runner(object):
    def __init__(self, sw):
        self.sw = sw
        self.d = None

    def ext(self):
        from sw_conn import typed
        return typed("IModelDocExtension", self.d.Extension)

    def fm(self):
        from sw_conn import typed
        return typed("IFeatureManager", self.d.FeatureManager)

    def sm(self):
        from sw_conn import typed
        return typed("ISketchManager", self.d.SketchManager)

    def selmgr(self):
        from sw_conn import typed
        return typed("ISelectionMgr", self.d.SelectionManager)

    # ---------- 基础 ----------
    def new_part(self):
        from sw_conn import typed
        for _ in range(8):
            raw = self.sw.NewPart()
            if raw is not None:
                self.d = typed("IModelDoc2", raw)
                return self.d
            time.sleep(0.8)
        raise RuntimeError("新建零件失败（NewPart 连续返回 None）")

    def close(self):
        if self.d is None:
            return
        try:
            self.sw.CloseDoc(_call(self.d, "GetTitle"))
        except Exception:
            pass
        self.d = None

    def _plane_ok(self, key):
        import planes
        ok, _n = planes.select_plane(self.ext(), self.d, key)
        if not ok:
            raise RuntimeError("选不中基准面：%s" % key)
        return ok

    def _new_sketch(self, key):
        self.d.ClearSelection2(True)
        self._plane_ok(key)
        sm = self.sm()
        sm.InsertSketch(True)
        return sm

    def _exit_sketch(self):
        self.sm().InsertSketch(True)

    def _bbox_mm(self):
        from sw_conn import typed
        b = typed("IPartDoc", self.d).GetPartBox(True)
        return [round(float(x) * 1000.0, 3) for x in b]

    def _vol_mm3(self):
        from sw_conn import typed
        ext = self.ext()
        try:
            mp = ext.CreateMassProperty2()
            if mp is None:
                mp = ext.CreateMassProperty()
            return round(float(typed("IMassProperty", mp).Volume) * 1e9, 2)
        except Exception:
            return None

    def _model_feats(self):
        from sw_conn import typed
        out = []
        f = typed("IFeature", self.d.FirstFeature())
        while f is not None:
            try:
                nm, tp = str(_call(f, "Name")), str(_call(f, "GetTypeName2"))
                if tp not in SKIP_FEATURE_TYPES and tp not in ("ProfileFeature", "ProfileFeatureBlend"):
                    out.append({"name": nm, "type": tp})
            except Exception:
                pass
            f = typed("IFeature", _call(f, "GetNextFeature"))
        return out

    def _edges(self):
        from sw_conn import typed
        b = typed("IPartDoc", self.d).GetBodies2(0, True)
        if not b:
            return []
        body = typed("IBody2", b[0])
        return [typed("IEdge", e) for e in (body.GetEdges() or [])]

    @staticmethod
    def _edge_pts(e):
        from sw_conn import typed
        a = typed("IVertex", e.GetStartVertex()).GetPoint()
        b = typed("IVertex", e.GetEndVertex()).GetPoint()
        return tuple(round(float(x) * 1000.0, 3) for x in a), tuple(round(float(x) * 1000.0, 3) for x in b)

    def _find_edge(self, p1, p2, tol=0.3):
        for e in self._edges():
            a, b = self._edge_pts(e)
            if (all(abs(x - y) <= tol for x, y in zip(a, p1)) and all(abs(x - y) <= tol for x, y in zip(b, p2))) or \
               (all(abs(x - y) <= tol for x, y in zip(b, p1)) and all(abs(x - y) <= tol for x, y in zip(a, p2))):
                return e
        return None

    def _select_edges(self, edges):
        from sw_conn import typed
        self.d.ClearSelection2(True)
        picked = 0
        for k, (p1, p2) in enumerate(edges):
            e = self._find_edge(p1, p2)
            if e is None:
                raise RuntimeError("找不到边：%s -> %s" % (p1, p2))
            if not typed("IEntity", e).Select4(k > 0, None):
                raise RuntimeError("选不中边：%s -> %s" % (p1, p2))
            picked += 1
        if typed("ISelectionMgr", self.d.SelectionManager).GetSelectedObjectCount2(-1) < picked:
            raise RuntimeError("边选择数量不符：期望 %d" % picked)

    # ---------- 草图：矩形 / 圆 / 轮廓 ----------
    def _sketch_rect(self, sm, r):
        x0, y0, L, W = r["x0"] / 1000.0, r["y0"] / 1000.0, r["L"] / 1000.0, r["W"] / 1000.0
        x1, y1 = x0 + L, y0 + W
        sm.CreateLine(x0, y0, 0.0, x1, y0, 0.0)
        sm.CreateLine(x1, y0, 0.0, x1, y1, 0.0)
        sm.CreateLine(x1, y1, 0.0, x0, y1, 0.0)
        sm.CreateLine(x0, y1, 0.0, x0, y0, 0.0)
        import modeler
        modeler._dim_rect(self.d, sm, sm.ActiveSketch, r["L"], r["W"])
        return 4

    def _sketch_circle(self, sm, c, dim=False):
        cx, cy, r = c["cx"] / 1000.0, c["cy"] / 1000.0, c["r"] / 1000.0
        sm.CreateCircleByRadius(cx, cy, 0.0, r)
        if dim:
            # 直径尺寸（与拉伸凸台一致：草图要有驱动尺寸才稳定生成特征）
            try:
                from sw_conn import typed
                segs = typed("ISketch", sm.ActiveSketch).GetSketchSegments() or []
                circ = [s for s in segs if s.GetType() != 0]
                if circ:
                    self.d.ClearSelection2(True)
                    if circ[0].Select4(False, None):
                        sm.AddDiameterDimension2(cx + r * 1.8, cy + r * 1.8, 0.0)
            except Exception:
                pass
        return 1

    def _sketch_profile(self, sm, prof_mm, axis_mm=None):
        from sw_conn import typed
        if axis_mm is not None:
            # 真机实测：过短的轴中心线（如 1mm）CreateCenterLine 返回 None 且不建线，旋凸台随之失败；
            # 这里把中心线向两端各延长 pad（至少 12mm），返回 None 时加倍重试，仍失败则显式报错。
            ax0, ay0, ax1, ay1 = [x / 1000.0 for x in axis_mm]
            dx, dy = ax1 - ax0, ay1 - ay0
            ln = math.hypot(dx, dy)
            if ln < 1e-9:
                raise RuntimeError("旋转轴两点重合，无法创建中心线")
            ux, uy = dx / ln, dy / ln
            pad = max(0.012, 0.25 * ln)
            cl = None
            for _ in range(3):
                cl = sm.CreateCenterLine(ax0 - ux * pad, ay0 - uy * pad, 0.0,
                                         ax1 + ux * pad, ay1 + uy * pad, 0.0)
                if cl is not None:
                    break
                pad *= 2.0
            if cl is None:
                raise RuntimeError("旋转轴中心线创建失败（CreateCenterLine 返回 None）")
        pts = [(p[0] / 1000.0, p[1] / 1000.0) for p in prof_mm]
        n = len(pts)
        for k in range(n):
            a, b = pts[k], pts[(k + 1) % n]
            sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
        # 驱动尺寸：取两竖向线标 X、两横向线标 Y（真机实测：草图无驱动尺寸时 FeatureRevolve2 返回 None）
        try:
            sk = typed("ISketch", sm.ActiveSketch)
            segs = []
            for s in (sk.GetSketchSegments() or []):
                seg = typed("ISketchSegment", s)
                if bool(seg.ConstructionGeometry):
                    continue   # 跳过中心线等构造线，只对轮廓实线标驱动尺寸
                ln = typed("ISketchLine", seg)
                a, b = ln.GetStartPoint2(), ln.GetEndPoint2()
                segs.append((seg, (float(a.X), float(a.Y)), (float(b.X), float(b.Y))))
            vert = sorted([x for x in segs if abs(x[1][0] - x[2][0]) < 1e-6], key=lambda x: x[1][0])
            horz = sorted([x for x in segs if abs(x[1][1] - x[2][1]) < 1e-6], key=lambda x: x[1][1])
            xs = sorted(set(round(p[0], 6) for p in pts))
            ys = sorted(set(round(p[1], 6) for p in pts))
            if len(xs) >= 2:
                v0 = [x for x in vert if abs(x[1][0] - xs[0]) < 1e-6]
                v1 = [x for x in vert if abs(x[1][0] - xs[-1]) < 1e-6]
                if v0 and v1 and v0[0][0] is not v1[0][0]:
                    self.d.ClearSelection2(True)
                    v0[0][0].Select4(False, None)
                    v1[0][0].Select4(True, None)
                    sm.AddAlongXDimension((xs[0] + xs[-1]) / 2.0, max(ys) + 0.02, 0.0)
            if len(ys) >= 2:
                h0 = [x for x in horz if abs(x[1][1] - ys[0]) < 1e-6]
                h1 = [x for x in horz if abs(x[1][1] - ys[-1]) < 1e-6]
                if h0 and h1 and h0[0][0] is not h1[0][0]:
                    self.d.ClearSelection2(True)
                    h0[0][0].Select4(False, None)
                    h1[0][0].Select4(True, None)
                    sm.AddAlongYDimension(max(xs) + 0.02, (ys[0] + ys[-1]) / 2.0, 0.0)
        except Exception:
            pass
        return n

    # ---------- 特征 ----------
    def do_extrude(self, f):
        sm = self._new_sketch(f["plane"])
        if f.get("rect"):
            self._sketch_rect(sm, f["rect"])
        else:
            self._sketch_circle(sm, f["circle"], dim=True)
        self._exit_sketch()
        ft = self.fm().FeatureExtrusion2(True, False, False, 0, 0, f["depth"] / 1000.0, 0.0,
                                         False, False, False, False, 0.0, 0.0, False, False, False, False,
                                         True, True, True, 0, 0.0, False)
        if ft is None:
            raise RuntimeError("拉伸凸台创建失败（FeatureExtrusion2 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_cut(self, f):
        sm = self._new_sketch(f["plane"])
        if f.get("rect"):
            r = f["rect"]
            x0, y0, L, W = r["x0"] / 1000.0, r["y0"] / 1000.0, r["L"] / 1000.0, r["W"] / 1000.0
            sm.CreateLine(x0, y0, 0.0, x0 + L, y0, 0.0)
            sm.CreateLine(x0 + L, y0, 0.0, x0 + L, y0 + W, 0.0)
            sm.CreateLine(x0 + L, y0 + W, 0.0, x0, y0 + W, 0.0)
            sm.CreateLine(x0, y0 + W, 0.0, x0, y0, 0.0)
        else:
            c = f["circle"]
            sm.CreateCircleByRadius(c["cx"] / 1000.0, c["cy"] / 1000.0, 0.0, c["r"] / 1000.0)
        self._exit_sketch()
        if f.get("through", True):
            t1, t2, d1, d2, sd = 1, 1, 0.0, 0.0, False   # 两侧完全贯穿
        else:
            t1, t2, d1, d2, sd = 0, 0, f["depth"] / 1000.0, 0.0, True
        ft = self.fm().FeatureCut4(sd, False, False, t1, t2, d1, d2, False, False, False, False, 0.0, 0.0,
                                   False, False, False, False, False, True, True, False, False, False,
                                   0, 0.0, False, False)
        if ft is None:
            raise RuntimeError("拉伸切除创建失败（FeatureCut4 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_revolve(self, f):
        sm = self._new_sketch(f["plane"])
        axis = f.get("axis")
        if axis is None:
            xs = [p[0] for p in f["profile"]]
            axis = [min(xs), 0.0, min(xs), 1.0]   # 默认绕轮廓最左侧竖线
        self._sketch_profile(sm, f["profile"], axis)
        self._exit_sketch()
        skf = self.d.FeatureByPositionReverse(0)
        self.d.ClearSelection2(True)
        skf.Select2(False, 0)
        ang = math.radians(f.get("angle", 360.0))
        ft = self.fm().FeatureRevolve2(True, True, False, False, False, False, 0, 0, ang, 0.0,
                                       False, False, 0.0, 0.0, 0, 0.0, 0.0, False, True, True)
        if ft is None:
            raise RuntimeError("旋转凸台创建失败（FeatureRevolve2 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_fillet(self, f):
        self._select_edges(f["edges"])
        ft = self.fm().FeatureFillet3(195, f["r"] / 1000.0, 0.0, 0.0, 0, 0, 0,
                                      None, None, None, None, None, None, None)
        if ft is None:
            raise RuntimeError("圆角创建失败（FeatureFillet3 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_chamfer(self, f):
        self._select_edges(f["edges"])
        ft = self.fm().InsertFeatureChamfer(4, 1, f["d"] / 1000.0, math.radians(f.get("angle", 45.0)),
                                            0.0, 0.0, 0.0, 0.0)
        if ft is None:
            raise RuntimeError("倒角创建失败（InsertFeatureChamfer 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_shell(self, f):
        from sw_conn import typed
        self.d.ClearSelection2(True)
        x, y, z = [v / 1000.0 for v in f["face"]]
        ok = self.ext().SelectByID2("", "FACE", x, y, z, False, 0, None, 0)
        if not ok:
            raise RuntimeError("选不中抽壳开口面（坐标 %s）" % (f["face"],))
        before = {x["name"] for x in self._model_feats()}
        self.d.InsertFeatureShell(f["t"] / 1000.0, bool(f.get("outward", False)))
        added = [x for x in self._model_feats() if x["name"] not in before]
        if not added:
            raise RuntimeError("抽壳创建失败（特征树未新增壳体特征）")
        return added[-1]["name"]

    def do_linear_pattern(self, f):
        self.d.ClearSelection2(True)
        ext = self.ext()
        if not ext.SelectByID2(f["feature"], "BODYFEATURE", 0, 0, 0, False, 4, None, 0):
            raise RuntimeError("选不中要阵列的特征：%s" % f["feature"])
        a, b = f["direction_edge"]
        mid = [(a[k] + b[k]) / 2000.0 for k in range(3)]
        if not ext.SelectByID2("", "EDGE", mid[0], mid[1], mid[2], True, 1, None, 0):
            raise RuntimeError("选不中阵列方向边（中点 %s）" % (mid,))
        ft = self.fm().FeatureLinearPattern4(int(f["n"]), f["spacing"] / 1000.0, 1, 0.0,
                                             False, False, "", "", False, False, False, False,
                                             False, False, False, False, False, False, 0.0, 0.0)
        if ft is None:
            raise RuntimeError("线性阵列创建失败（FeatureLinearPattern4 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_mirror(self, f):
        self.d.ClearSelection2(True)
        ext = self.ext()
        if not ext.SelectByID2(f["feature"], "BODYFEATURE", 0, 0, 0, False, 1, None, 0):
            raise RuntimeError("选不中要镜像的特征：%s" % f["feature"])
        okp = False
        for cand in (PLANE_CN[f["plane"]],):
            try:
                if ext.SelectByID2(cand, "PLANE", 0, 0, 0, True, 2, None, 0):
                    okp = True
                    break
            except Exception:
                pass
        if not okp:
            raise RuntimeError("选不中镜像基准面：%s" % f["plane"])
        ft = self.fm().InsertMirrorFeature(False, False, False, False)
        if ft is None:
            raise RuntimeError("镜像特征创建失败（InsertMirrorFeature 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_polygon(self, f):
        """正多边形拉伸凸台（V4.2）：CreatePolygon 的参数序为 (XC, YC, Zc, Xp, Yp, Zp, Sides, Inscribed)。"""
        sm = self._new_sketch(f["plane"])
        cx, cy = f["cx"] / 1000.0, f["cy"] / 1000.0
        rad = f["circumradius"] / 1000.0
        got = sm.CreatePolygon(cx, cy, 0.0, cx + rad, cy, 0.0, int(f["sides"]), bool(f.get("inscribed", True)))
        if not got:
            raise RuntimeError("正多边形草图创建失败（CreatePolygon 返回空）")
        self._exit_sketch()
        ft = self.fm().FeatureExtrusion2(True, False, False, 0, 0, f["depth"] / 1000.0, 0.0,
                                         False, False, False, False, 0.0, 0.0, False, False, False, False,
                                         True, True, True, 0, 0.0, False)
        if ft is None:
            raise RuntimeError("正多边形拉伸失败（FeatureExtrusion2 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_slot(self, f):
        """直槽拉伸凸台（V4.2）：CreateSketchSlot(0, 1, Width, X1,Y1,Z1, X2,Y2,Z2, 0,0,0, 0, True)。"""
        sm = self._new_sketch(f["plane"])
        sc = sm.CreateSketchSlot(0, 1, f["width"] / 1000.0,
                                 f["x1"] / 1000.0, f["y1"] / 1000.0, 0.0,
                                 f["x2"] / 1000.0, f["y2"] / 1000.0, 0.0,
                                 0.0, 0.0, 0.0, 0, True)
        if sc is None:
            raise RuntimeError("直槽草图创建失败（CreateSketchSlot 返回 None）")
        self._exit_sketch()
        ft = self.fm().FeatureExtrusion2(True, False, False, 0, 0, f["depth"] / 1000.0, 0.0,
                                         False, False, False, False, 0.0, 0.0, False, False, False, False,
                                         True, True, True, 0, 0.0, False)
        if ft is None:
            raise RuntimeError("直槽拉伸失败（FeatureExtrusion2 返回 None）")
        return self._model_feats()[-1]["name"]

    def do_circular_pattern(self, f):
        """圆周阵列（V4.2，真机实测）：种子特征 mark=4，轴边 mark=1，FeatureCircularPattern4 角度单位弧度。"""
        self.d.ClearSelection2(True)
        ext = self.ext()
        if not ext.SelectByID2(f["feature"], "BODYFEATURE", 0, 0, 0, False, 4, None, 0):
            raise RuntimeError("选不中要阵列的特征：%s" % f["feature"])
        a, b = f["axis_edge"]
        mid = [(a[k] + b[k]) / 2000.0 for k in range(3)]
        ok_axis = False
        try:
            ok_axis = bool(ext.SelectByID2("", "EDGE", mid[0], mid[1], mid[2], True, 1, None, 0))
        except Exception:
            ok_axis = False
        if not ok_axis:
            # 回退：遍历实体边（圆边无顶点，按 ICurve 圆心/半径匹配；直边按端点中点匹配），
            # 用 IEntity.Select2(True, 1) 追加选择（探针验证路径）。
            from sw_conn import typed
            tx, ty, tz = [(a[k] + b[k]) / 2000.0 for k in range(3)]
            best = None
            best_d = 1e9
            for e in self._edges():
                d = 1e9
                try:
                    cp = typed("ICurve", e.GetCurve())
                    if cp.IsCircle():
                        pr = cp.CircleParams
                        d = math.sqrt((math.hypot(tx - pr[0], ty - pr[1]) - pr[6]) ** 2 + (tz - pr[2]) ** 2)
                    else:
                        p1, p2 = self._edge_pts(e)
                        emid = [(p1[k] + p2[k]) / 2000.0 for k in range(3)]
                        d = math.sqrt((emid[0] - tx) ** 2 + (emid[1] - ty) ** 2 + (emid[2] - tz) ** 2)
                except Exception:
                    continue
                if d < best_d:
                    best_d, best = d, e
            if best is not None and best_d <= 0.0005:
                # IEntity.Select2 无返回值（探针实测 2023 COM），以选择管理器计数判定是否选上
                typed("IEntity", best).Select2(True, 1)
                try:
                    ok_axis = typed("ISelectionMgr", self.d.SelectionManager).GetSelectedObjectCount2(-1) >= 2
                except Exception:
                    ok_axis = False
        if not ok_axis:
            raise RuntimeError("选不中圆周阵列转轴边（中点 %s）" % (mid,))
        # 真机实测（V4.2）：FeatureCircularPattern4 + EqualSpacing=True 时 Spacing 是「总张角」（弧度），
        # 实例在 [0, angle] 内均布；传 60° 给 6 实例得到相隔 12° 的实测证据（体积反算 272.3 mm² 孔面积）。
        spacing_rad = math.radians(f.get("angle_deg", 360.0))
        ft = self.fm().FeatureCircularPattern4(int(f["n"]), spacing_rad, False, "NULL",
                                               False, True, False)
        if ft is None:
            raise RuntimeError("圆周阵列创建失败（FeatureCircularPattern4 返回 False）")
        return self._model_feats()[-1]["name"]

    def do_move_copy_body(self, f):
        """平移/复制实体（V4.2）：先 AddSelectionListObject 选实体，再 InsertMoveCopyBody2。"""
        from sw_conn import typed
        self.d.ClearSelection2(True)
        sm = typed("ISelectionMgr", self.d.SelectionManager)
        bodies = typed("IPartDoc", self.d).GetBodies2(0, True) or []
        if not bodies:
            raise RuntimeError("没有可移动的实体")
        before = len(bodies)
        for b in bodies:
            sm.AddSelectionListObject(b, None)
        ft = self.fm().InsertMoveCopyBody2(f["tx"] / 1000.0, f["ty"] / 1000.0, f["tz"] / 1000.0, 1.0,
                                           0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                           bool(f.get("copy", False)), int(f.get("n_copies", 1)))
        if ft is None:
            raise RuntimeError("移动/复制实体失败（InsertMoveCopyBody2 返回 None）")
        after = len(typed("IPartDoc", self.d).GetBodies2(0, True) or [])
        if f.get("copy") and after <= before:
            raise RuntimeError("复制实体后实体数未增加（%d → %d）" % (before, after))
        return self._model_feats()[-1]["name"]

    def do_props(self, f):
        from sw_conn import typed
        cpm = typed("ICustomPropertyManager", self.ext().CustomPropertyManager(""))
        for k, v in f["values"].items():
            cpm.Add3(k, 30, str(v), True)
        got = {}
        for k in f["values"]:
            try:
                r = cpm.Get6(k, False)
                got[k] = str(r[1]) if isinstance(r, (tuple, list)) and len(r) > 1 else str(r)
            except Exception:
                got[k] = None
        return got

    def do_configuration(self, f):
        from sw_conn import typed
        cm = typed("IConfigurationManager", self.d.ConfigurationManager)
        cm.AddConfiguration2(f["name"], f["comment"], f["name"], 1, "", f["comment"], True)
        raw = self.d.GetConfigurationNames
        names = [str(x) for x in (raw() if callable(raw) else raw) or []]
        if f["name"] not in names:
            raise RuntimeError("新增配置后配置列表里没有 %s（现有 %s）" % (f["name"], names))
        return names

    def get_props(self, keys):
        from sw_conn import typed
        out = {}
        try:
            cpm = typed("ICustomPropertyManager", self.ext().CustomPropertyManager(""))
            for k in keys:
                r = cpm.Get6(k, False)
                out[k] = str(r[1]) if isinstance(r, (tuple, list)) and len(r) > 1 else str(r)
        except Exception:
            pass
        return out


def build_part(plan, out_path, mock=False, keep_open=False, sw=None):
    """按特征清单新建零件并逐特征执行 + 回读。

    - 只新建零件，不打开/修改已有文档；out_path 必须不存在或由本次覆盖（只写此路径）。
    - mock=True：不碰 SolidWorks，只走校验并返回演练步骤（status=deck_only，不当成真做）。
    - 返回 {ok, status, out_path, steps, final, mock, text}
    """
    feats, errs = validate_plan(plan)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "PLAN_INVALID", "errors": errs,
                "text": "特征清单不合法，未执行任何建模：" + "；".join(errs)}
    if not out_path:
        return {"ok": False, "status": "needs_input", "code": "OUT_PATH_REQUIRED", "text": "缺少 out_path（新零件保存路径 .SLDPRT）"}
    out_path = os.path.abspath(out_path)
    if not out_path.lower().endswith(".sldprt"):
        return {"ok": False, "status": "needs_input", "code": "BAD_EXTENSION", "text": "out_path 必须是 .SLDPRT：%s" % out_path}
    if os.path.isdir(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUT_PATH_IS_DIR", "text": "out_path 是目录：%s" % out_path}
    if os.path.exists(out_path):
        return {"ok": False, "status": "needs_input", "code": "BAD_OUT_PATH", "text": "out_path 已存在，拒绝覆盖已有文件：%s" % out_path}

    if mock:
        steps = [{"i": i, "type": f["type"], "ok": True, "feature": "(mock)", "mock": True} for i, f in enumerate(feats)]
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path, "steps": steps,
                "final": {"out_path": out_path, "saved": False, "bbox_mm": None, "vol_mm3": None,
                          "features": [], "note": "mock 演练未连接 SolidWorks，没有生成任何模型文件"},
                "text": "演练模式（mock）：清单合法共 %d 个特征，未连接 SolidWorks，未生成文件。" % len(feats)}

    r = None
    try:
        if sw is None:
            import sw_conn
            sw = sw_conn.connect()
        r = _Runner(sw)
        r.new_part()
        steps = []
        for i, f in enumerate(feats):
            t0 = time.time()
            st = {"i": i, "type": f["type"], "ok": False}
            try:
                if f["type"] == "extrude":
                    st["feature"] = r.do_extrude(f)
                elif f["type"] == "cut":
                    st["feature"] = r.do_cut(f)
                elif f["type"] == "revolve":
                    st["feature"] = r.do_revolve(f)
                elif f["type"] == "fillet":
                    st["feature"] = r.do_fillet(f)
                elif f["type"] == "chamfer":
                    st["feature"] = r.do_chamfer(f)
                elif f["type"] == "shell":
                    st["feature"] = r.do_shell(f)
                elif f["type"] == "linear_pattern":
                    st["feature"] = r.do_linear_pattern(f)
                elif f["type"] == "mirror":
                    st["feature"] = r.do_mirror(f)
                elif f["type"] == "polygon":
                    st["feature"] = r.do_polygon(f)
                elif f["type"] == "slot":
                    st["feature"] = r.do_slot(f)
                elif f["type"] == "circular_pattern":
                    st["feature"] = r.do_circular_pattern(f)
                elif f["type"] == "move_copy_body":
                    st["feature"] = r.do_move_copy_body(f)
                elif f["type"] == "props":
                    st["feature"] = "(properties)"
                    st["props"] = r.do_props(f)
                elif f["type"] == "configuration":
                    st["feature"] = "(configuration)"
                    st["configurations"] = r.do_configuration(f)
                st["ok"] = True
            except Exception as e:
                st["error"] = "%s" % (e,)
            st["vol_mm3"] = r._vol_mm3()
            st["bbox_mm"] = r._bbox_mm()
            st["elapsed_s"] = round(time.time() - t0, 2)
            steps.append(st)
            if not st["ok"]:
                break
        ok_all = all(s["ok"] for s in steps) and len(steps) == len(feats)
        saved = False
        size = 0
        if ok_all:
            try:
                parent = os.path.dirname(out_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                saved = bool(r.d.SaveAs(out_path)) and os.path.isfile(out_path)
                size = os.path.getsize(out_path) if saved else 0
            except Exception as e:
                steps.append({"i": len(steps), "type": "save", "ok": False, "error": "%s" % (e,)})
                ok_all = False
        props = r.get_props([k for f in feats if f["type"] == "props" for k in f["values"]])
        try:
            raw = r.d.GetConfigurationNames
            cfgs = [str(x) for x in (raw() if callable(raw) else raw) or []]
        except Exception:
            cfgs = []
        final = {"out_path": out_path, "saved": saved, "bytes": size, "bbox_mm": r._bbox_mm(),
                 "vol_mm3": r._vol_mm3(), "features": r._model_feats(), "properties": props,
                 "configurations": cfgs}
        status = "ok" if ok_all and saved else "failed"
        done = sum(1 for s in steps if s.get("ok"))
        txt = "特征建模%s：%d/%d 个特征成功%s；体积 %s mm³，包围盒 %s；特征树 %d 项。" % (
            "完成" if status == "ok" else "失败", done, len(feats),
            ("，已保存 " + out_path) if saved else "，未保存",
            final["vol_mm3"], final["bbox_mm"], len(final["features"]))
        if status != "ok":
            bad = [s for s in steps if not s.get("ok")]
            if bad:
                txt += " 失败项：特征[%d] %s：%s" % (bad[-1].get("i", -1), bad[-1].get("type"), bad[-1].get("error"))
        return {"ok": status == "ok", "status": status, "out_path": out_path, "steps": steps,
                "final": final, "mock": False, "text": txt}
    except Exception as e:
        import trust
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "out_path": out_path, "steps": [], "mock": False,
                "text": ("SolidWorks 不可用，未建模：%s" % e) if st == "deck_only" else ("特征建模异常：%r" % (e,))}
    finally:
        if r is not None and not keep_open:
            r.close()
