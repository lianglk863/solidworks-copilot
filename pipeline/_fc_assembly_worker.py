# -*- coding: utf-8 -*-
"""FreeCAD 无头侧：多零件装配层级（V3.10）。

输入 payload：
  parts: [{name, step, qty?, material?}]           已由宿主编译/准备好的零件 STEP
  mates: [{type:"fix"|"mate"|"coaxial"|"angle"|"concentric", ...}]  配合约束（确定性求解）
  tree : {"name":..., "children":[{"name":...}|{"part":..., "qty":...}]}   BOM 结构树
  explode: {"mode":"direction"|"radial", "direction":[..], "spacing_mm":..}
输出：装配 FCStd（App::Part 层级 + 零件引用）、爆炸 FCStd/STEP/SVG、BOM 树与汇总、
      干涉检查、配合求解记录、重开一致性。
"""
import json
import math
import os
import shutil
import sys
import time
import traceback

import FreeCAD as App
import Part

EPS = 1e-6
TOL_MM3 = 1e-3


# ---------------------------------------------------------------- 形状工具
def _read_step(path):
    s = Part.Shape()
    s.read(path)
    if s.isNull():
        raise RuntimeError("STEP 为空：%s" % path)
    return s


def _bbox(shape):
    b = shape.BoundBox
    return {"xmin": b.XMin, "xmax": b.XMax, "ymin": b.YMin, "ymax": b.YMax,
            "zmin": b.ZMin, "zmax": b.ZMax}


def _oriented(shape, rot):
    """按 {axis:[x,y,z], deg:float} 绕原点旋转（仅显式角度配合才转）。"""
    s = shape.copy()
    if rot and abs(float(rot.get("deg", 0.0))) > EPS:
        ax = rot.get("axis") or [0.0, 0.0, 1.0]
        s.rotate(App.Vector(0, 0, 0), App.Vector(*ax), float(rot["deg"]))
    return s


def _center(bb):
    return [(bb["xmin"] + bb["xmax"]) / 2.0,
            (bb["ymin"] + bb["ymax"]) / 2.0,
            (bb["zmin"] + bb["zmax"]) / 2.0]


# ---------------------------------------------------------------- 圆柱面/轴线（V3.16 同轴心配合）
def _cylinders(shape):
    """提取零件圆柱面，按「同轴同半径」归并为组（按侧面积降序）。

    每组：{"dir":[ux,uy,uz]（方向规范化为首个非零分量>0）, "origin":[x,y,z]（该组轴向中点，位于轴线上）,
           "radius", "length", "area", "faces"}。仅用于同轴心配合的轴线识别，不替代 B-Rep。
    """
    raw = []
    for f in shape.Faces:
        try:
            s = f.Surface
        except Exception:
            continue
        if s.__class__.__name__ not in ("Cylinder", "GeomCylinder"):
            continue
        try:
            ax = App.Vector(s.Axis)
            if ax.Length < 1e-9:
                continue
            ax.normalize()
            c = App.Vector(s.Center)
            r = float(s.Radius)
            area = float(f.Area)
        except Exception:
            continue
        for comp in (ax.x, ax.y, ax.z):
            if abs(comp) > 1e-9:
                if comp < 0:
                    ax = ax * -1.0
                break
        off = c - ax * c.dot(ax)          # 轴线上距原点最近点（与轴垂直的偏移）
        ts = []
        for e in f.Edges:
            for v in e.Vertexes:
                ts.append(v.Point.dot(ax))
        if not ts:
            continue
        raw.append({"dir": ax, "off": off, "r": r, "area": area,
                    "tmin": min(ts), "tmax": max(ts)})
    groups = []
    for it in raw:
        for g in groups:
            if (abs(g["dir"].dot(it["dir"])) > 1.0 - 1e-9 and abs(g["r"] - it["r"]) < 1e-3
                    and (g["off"] - it["off"]).Length < 1e-2):
                g["area"] += it["area"]
                g["faces"] += 1
                g["tmin"] = min(g["tmin"], it["tmin"])
                g["tmax"] = max(g["tmax"], it["tmax"])
                break
        else:
            groups.append({"dir": it["dir"], "off": it["off"], "r": it["r"], "area": it["area"],
                           "faces": 1, "tmin": it["tmin"], "tmax": it["tmax"]})
    out = []
    for g in groups:
        mid_t = (g["tmin"] + g["tmax"]) / 2.0
        out.append({"dir": [g["dir"].x, g["dir"].y, g["dir"].z],
                    "origin": [g["off"].x + g["dir"].x * mid_t,
                               g["off"].y + g["dir"].y * mid_t,
                               g["off"].z + g["dir"].z * mid_t],
                    "radius": g["r"], "length": g["tmax"] - g["tmin"],
                    "area": g["area"], "faces": g["faces"]})
    out.sort(key=lambda x: (-x["area"], x["origin"][0], x["origin"][1], x["origin"][2]))   # 面积降序；同面积按原点坐标定序，保证可复现
    return out


def _pick_axis(spec, cylinders, label):
    """解析同轴心配合某侧的轴线：显式 {dir,origin} / "X"|"Y"|"Z" 轴向筛选 / 省略=最大圆柱面组。"""
    def norm(v):
        if isinstance(v, str):
            return {"X": [1.0, 0.0, 0.0], "Y": [0.0, 1.0, 0.0], "Z": [0.0, 0.0, 1.0]}.get(v.strip().upper())
        if isinstance(v, (list, tuple)) and len(v) == 3:
            try:
                x = [float(t) for t in v]
            except (TypeError, ValueError):
                return None
            n = math.sqrt(sum(t * t for t in x))
            return [t / n for t in x] if n > EPS else None
        return None

    key = "axis_" + label
    if isinstance(spec, dict):
        d = norm(spec.get("dir"))
        if d is None:
            return None, {"code": "MATE_BAD_AXIS", "part": label,
                          "message": "%s.dir 须为 X/Y/Z 或三元非零向量" % key}
        o = spec.get("origin") or [0.0, 0.0, 0.0]
        if not isinstance(o, (list, tuple)) or len(o) != 3:
            return None, {"code": "MATE_BAD_AXIS", "part": label, "message": "%s.origin 须为三元数组" % key}
        try:
            o = [float(t) for t in o]
        except (TypeError, ValueError):
            return None, {"code": "MATE_BAD_AXIS", "part": label, "message": "%s.origin 须为数值" % key}
        return {"dir": d, "origin": o, "source": "explicit"}, None
    if spec is not None and not isinstance(spec, str):
        return None, {"code": "MATE_BAD_AXIS", "part": label, "message": "%s 只接受 X/Y/Z 或 {dir,origin}" % key}
    cyls = cylinders or []
    if isinstance(spec, str):
        d0 = norm(spec)
        if d0 is None:
            return None, {"code": "MATE_BAD_AXIS", "part": label, "message": "%s 只接受 X/Y/Z" % key}
        cands = [c for c in cyls if abs(abs(sum(c["dir"][i] * d0[i] for i in range(3))) - 1.0) < 1e-6]
        if not cands:
            return None, {"code": "MATE_AXIS_NOT_FOUND", "part": label,
                          "message": "零件 %s 没有与 %s 轴平行的圆柱面（共 %d 个圆柱面）" % (label, spec, len(cyls))}
    else:
        cands = cyls
    if not cands:
        return None, {"code": "MATE_NO_CYLINDER", "part": label,
                      "message": "零件 %s 没有圆柱面，无法自动识别同轴心轴线；请改用显式 %s={dir,origin}" % (label, key)}
    best = max(cands, key=lambda c: c["area"])
    return {"dir": list(best["dir"]), "origin": list(best["origin"]), "source": "auto",
            "radius": round(best["radius"], 4), "length": round(best["length"], 4)}, None


def _rot_obj(r):
    """{axis,deg} 旋转字典 → FreeCAD Rotation。"""
    if not r:
        return App.Rotation()
    deg = float(r.get("deg", 0.0) or 0.0)
    if abs(deg) <= 1e-12:
        return App.Rotation()
    return App.Rotation(App.Vector(*(r.get("axis") or [0.0, 0.0, 1.0])), deg)


def _rot_dict(R):
    ang = float(R.Angle)
    if abs(ang) <= 1e-12:
        return {"axis": [0.0, 0.0, 1.0], "deg": 0.0}
    ax = R.Axis
    return {"axis": [ax.x, ax.y, ax.z], "deg": round(math.degrees(ang), 9)}


def _placed(shape, t, rot=None, pivot=None):
    s = _oriented(shape, rot)
    dt = list(t)
    if pivot is not None and rot and abs(float(rot.get("deg", 0.0))) > EPS:
        # 旋转绕局部原点会改变包围盒中心；平移补偿使配合中心语义不变
        c = _center(_bbox(s))
        dt = [dt[i] + pivot[i] - c[i] for i in range(3)]
    s.translate(App.Vector(dt[0], dt[1], dt[2]))
    return s


def _safe_out(path, writer):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if path.isascii():
        writer(path)
        return
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="fc_asm_", suffix=os.path.splitext(path)[1])
    os.close(fd)
    try:
        writer(tmp)
        shutil.move(tmp, path)
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)


# ---------------------------------------------------------------- 配合求解
def _norm_axis(axis):
    """规范化旋转轴（仅 x/y/z 与任意三元向量），返回单位向量或 None。"""
    if isinstance(axis, str):
        u = axis.strip().upper()
        table = {"X": [1.0, 0.0, 0.0], "Y": [0.0, 1.0, 0.0], "Z": [0.0, 0.0, 1.0]}
        if u not in table:
            return None
        return table[u]
    if not isinstance(axis, (list, tuple)) or len(axis) != 3:
        return None
    try:
        v = [float(x) for x in axis]
    except (TypeError, ValueError):
        return None
    n = math.sqrt(sum(x * x for x in v))
    if n < EPS:
        return None
    return [x / n for x in v]


# ---------------------------------------------------------------- 高级配合辅助（V3.17）
def _axis_index(v, tol=1e-6):
    """若单位向量 v 与 ±X/±Y/±Z 平行，返回 (轴序号 0/1/2, 符号 ±1)，否则 None。"""
    for i in range(3):
        if abs(abs(v[i]) - 1.0) < tol and max(abs(v[j]) for j in range(3) if j != i) < tol:
            return i, (1 if v[i] > 0 else -1)
    return None


def _world_planes(shape, R, off):
    """零件在世界坐标下的平面面片：[{n(单位法向), p(面心), area}]（仅平面面，圆柱/圆锥面忽略）。"""
    out = []
    if shape is None:
        return out
    for f in shape.Faces:
        try:
            su = f.Surface
        except Exception:
            continue
        if su.__class__.__name__ not in ("Plane", "GeomPlane"):
            continue
        try:
            n = App.Vector(su.Axis)
            n.normalize()
            c = App.Vector(f.CenterOfMass)
            nw = R.multVec(n)
            nw.normalize()
            pw = R.multVec(c) + App.Vector(*off)
            out.append({"n": [nw.x, nw.y, nw.z], "p": [pw.x, pw.y, pw.z], "area": float(f.Area)})
        except Exception:
            continue
    return out


def _width_faces(planes, axis_spec=None, center=None):
    """宽度配合选面：在 a 的平面面里选一对「夹住 a 包围盒中心、面积最大、间距最小」的平行面。

    规则（确定性、与法向朝向无关）：两平面法向平行（|dot|≈1）、间距 > 1e-6、零件包围盒中心投影严格落在
    两面之间；score = min(area_i, area_j) 最大者优先，同分取间距最小者（槽/内腔优先于外轮廓）。
    返回 {"n"(单位法向 u), "pa"(投影较小的面上一点), "sep"(>0), "area_a","area_b"} 或 None。
    """
    if axis_spec is not None:
        d = _norm_axis(axis_spec)
        if d is None:
            return None
        cand = [pl for pl in planes if abs(sum(pl["n"][i] * d[i] for i in range(3))) > 1.0 - 1e-6]
    else:
        cand = list(planes)
    best = None
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            a, b = cand[i], cand[j]
            dot = sum(a["n"][k] * b["n"][k] for k in range(3))
            if abs(dot) < 1.0 - 1e-6:
                continue
            u = a["n"]
            ai = sum(a["p"][k] * u[k] for k in range(3))
            aj = sum(b["p"][k] * u[k] for k in range(3))
            sep = aj - ai
            if abs(sep) < 1e-6:
                continue
            if center is not None:
                cu = sum(center[k] * u[k] for k in range(3))
                if not (min(ai, aj) + 1e-6 < cu < max(ai, aj) - 1e-6):
                    continue
                n = [(-x if sep < 0 else x) for x in u]      # 令 n 指向 +sep 方向，pa 为投影较小的面
                pa = list(a["p"]) if sep > 0 else list(b["p"])
                sep = abs(sep)
            else:
                n = list(u)
                pa = list(a["p"]) if sep > 0 else list(b["p"])
                sep = abs(sep)
            score = min(a["area"], b["area"])
            cand_row = {"n": n, "pa": pa, "sep": sep, "score": score, "area_a": a["area"], "area_b": b["area"]}
            if (best is None or score > best["score"] + 1e-9
                    or (abs(score - best["score"]) <= 1e-9 and sep < best["sep"])):
                best = cand_row
    return best


def _cam_lift(m, theta_deg):
    """凸轮升程函数（mm）：显式升程表 profile=[[angle_deg, lift_mm],...]（周期分段线性，角度递增 0..360）
    或简谐 lift_mm·(1−cosθ)/2。返回 (lift, err)。"""
    prof = m.get("profile")
    th = float(theta_deg) % 360.0
    if prof is not None:
        pts = []
        if not isinstance(prof, (list, tuple)) or len(prof) < 2:
            return None, "profile 须为 ≥2 个 [angle_deg, lift_mm] 点的数组"
        for it in prof:
            if (not isinstance(it, (list, tuple)) or len(it) != 2
                    or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in it)):
                return None, "profile 点须为 [angle_deg, lift_mm] 数值对"
            pts.append((float(it[0]), float(it[1])))
        pts.sort(key=lambda x: x[0])
        if pts[-1][0] - pts[0][0] > 360.0 + 1e-9:
            return None, "profile 角度跨度不能超过 360°"
        for k in range(1, len(pts)):
            if abs(pts[k][0] - pts[k - 1][0]) < 1e-12:
                return None, "profile 角度不能重复"
        if th < pts[0][0]:
            lo = (pts[-1][0] - 360.0, pts[-1][1])
            hi = pts[0]
        elif th > pts[-1][0]:
            lo = pts[-1]
            hi = (pts[0][0] + 360.0, pts[0][1])
        else:
            lo = hi = None
            for k in range(len(pts) - 1):
                if pts[k][0] <= th <= pts[k + 1][0]:
                    lo, hi = pts[k], pts[k + 1]
                    break
        if lo is None:
            return pts[-1][1], None
        if abs(hi[0] - lo[0]) < 1e-12:
            return hi[1], None
        r = (th - lo[0]) / (hi[0] - lo[0])
        return lo[1] + r * (hi[1] - lo[1]), None
    lift = m.get("lift_mm")
    if isinstance(lift, bool) or not isinstance(lift, (int, float)):
        return None, "cam 须给 profile 升程表或 lift_mm（简谐升程）"
    return float(lift) * (1.0 - math.cos(math.radians(theta_deg))) / 2.0, None


def _signed_twist(R_final, R_base, axis_vec):
    """公差角：R_final·R_base⁻¹ 绕单位轴 axis_vec 的有符号转角（度）。"""
    rel = R_final.multiply(R_base.inverted())
    ang = float(rel.Angle)
    if ang <= 1e-12:
        return 0.0
    ax = rel.Axis
    sgn = 1.0 if (ax.x * axis_vec[0] + ax.y * axis_vec[1] + ax.z * axis_vec[2]) >= 0 else -1.0
    deg = sgn * math.degrees(ang)
    if deg > 180.0:
        deg -= 360.0
    elif deg <= -180.0:
        deg += 360.0
    return deg


def solve_mates(parts, mates, shapes=None):
    """确定性求解轴对齐平移配合 + 显式角度配合 + 同轴心配合 + 高级/机械配合（V3.17）。

    V3.16 新增 concentric：取两侧圆柱面轴线（自动选最大圆柱面组或 axis_a/axis_b 指定），
    先绕原点旋转 b 使两轴同向（最小旋转；flip=true 取反向），再平移使两轴线重合且
    「b 选定圆柱中点 = a 选定圆柱中点 + 沿 a 轴方向 offset_mm」。轴向位置是确定性约定，
    不是额外约束；绕轴旋转自由度保持自由。返回 {placed, rotation, rot_constrained,
    dof_analysis, trace, errors, floating, concentric_verify}。
    """
    t = {p["name"]: [None, None, None] for p in parts}
    info = {p["name"]: p for p in parts}
    local = {p["name"]: p["bbox"] for p in parts}
    rot = {p["name"]: {"axis": [0.0, 0.0, 1.0], "deg": 0.0} for p in parts}
    rot_set = set()
    conc_parts = {}
    conc_owned = set()      # 朝向由 concentric 设定的零件（其基底朝向另存，避免自转 spin 反复叠加）
    conc_base = {}
    # V3.17 旋转叠加机制：零件朝向 = 基底朝向(base_locked) ∘ 若干「绕世界轴自转」(spins，按登记顺序)
    # 同一 key 重复登记只覆盖（轮次迭代不累积）；concentric 的 spin_deg 与 gear/rack/cam 的转角共用该机制，
    # 因此「同轴心 + 齿轮驱动」在同一零件上可以叠加而不会互相判冲突。
    spins = {}
    base_locked = {}
    kin_t_base = {}         # rack/cam 从动件的基准平移（首次施加时的 t）
    hinge_parts = {}        # 铰链：{part: {...}}
    slid_parts = {}         # rack/cam 从动件滑移：{part: {"axis_index", "with", "kind", ...}}
    slot_parts = {}         # 槽配合销轴：{part: {...}}
    width_parts = {}        # 宽度配合被居中件：{part: {...}}
    gear_parts = {}         # 齿轮：{part: {...}}
    abs_rot = set()         # 由绝对角度配合（angle / fix(rot)）钉死的朝向：与其它来源不一致即 MATE_CONFLICT
    errors, trace = [], []

    def set_comp(name, axis, value, why):
        cur = t[name][axis]
        if cur is not None and abs(cur - value) > 1e-5:
            errors.append({"code": "MATE_CONFLICT", "part": name,
                           "axis": "xyz"[axis], "existing": cur, "new": value, "mate": why,
                           "message": "零件 %s 的 %s 被两个配合给出不同位置" % (name, "xyz"[axis])})
            return
        t[name][axis] = value
        trace.append({"part": name, "axis": "xyz"[axis], "value": round(value, 4), "by": why})

    def set_rot_obj(name, R, why, extra=None):
        cur = rot[name] if name in rot_set else None
        # 仅当已有朝向是被绝对角度配合钉死（abs_rot）时才判冲突；同轴心/运动学自转属「相对基底」可叠加
        if cur is not None and name in abs_rot:
            diff = R.multiply(_rot_obj(cur).inverted())
            if abs(float(diff.Angle)) > 1e-6:
                errors.append({"code": "MATE_CONFLICT", "part": name, "axis": "rotation",
                               "existing": cur, "new": _rot_dict(R), "mate": why,
                               "message": "零件 %s 的朝向被两个配合给出不同结果" % name})
                return False
        rot[name] = _rot_dict(R)
        rot_set.add(name)
        row = {"part": name, "axis": "rotation", "deg": round(rot[name]["deg"], 4),
               "vector": rot[name]["axis"], "by": why}
        if extra:
            row.update(extra)
        trace.append(row)
        return True

    def set_rot(name, axis, deg, why):
        ax = _norm_axis(axis)
        if ax is None:
            errors.append({"code": "MATE_BAD_AXIS", "part": name, "mate": why,
                           "message": "旋转轴须为 X/Y/Z 或三元非零向量"})
            return
        R = App.Rotation(App.Vector(*ax), float(deg))
        if name in rot_set:
            diff = R.multiply(_rot_obj(rot[name]).inverted())
            if abs(float(diff.Angle)) > 1e-6:
                errors.append({"code": "MATE_CONFLICT", "part": name, "axis": "rotation",
                               "existing": rot[name], "new": _rot_dict(R), "mate": why,
                               "message": "零件 %s 的朝向被两个配合给出不同结果" % name})
                return
        abs_rot.add(name)
        set_rot_obj(name, R, why)

    def done(name):
        return all(v is not None for v in t[name])

    def _c_rot(name, R):
        """R 作用于零件后的包围盒中心（与 _placed/_feature_placement 的 pivot 补偿一致）。"""
        if shapes is None or name not in shapes:
            return _center(local[name])
        s = shapes[name].copy()
        if abs(float(R.Angle)) > 1e-12:
            s.rotate(App.Vector(0, 0, 0), App.Vector(R.Axis), math.degrees(float(R.Angle)))
        return _center(_bbox(s))

    def _off(name, tv, R):
        """世界平移向量：世界点 = R·局部点 + off（off = t + pivot − 旋转后包围盒中心）。"""
        pv = _center(local[name])
        cr = _c_rot(name, R)
        return [tv[i] + pv[i] - cr[i] for i in range(3)]

    def _compose_rot(name):
        """基底朝向（无则 identity）依次叠加各登记自转（先登记的在内层）。"""
        R = _rot_obj(base_locked[name]) if name in base_locked else App.Rotation()
        for sp in spins.get(name, []):
            R = App.Rotation(App.Vector(*sp["axis"]), float(sp["deg"])).multiply(R)
        return R

    def set_named_spin(name, key, axv, deg, why, extra=None, base_dict=None):
        """登记/覆盖一条绕世界轴的自转并重算该零件朝向。返回朝向是否变化；set_rot_obj 冲突时返回 False。"""
        if name not in base_locked:
            base_locked[name] = (base_dict if base_dict is not None else
                                 (rot[name] if name in rot_set else {"axis": [0.0, 0.0, 1.0], "deg": 0.0}))
        lst = spins.setdefault(name, [])
        row = {"key": key, "axis": [float(x) for x in axv], "deg": float(deg), "by": why}
        for k, sp in enumerate(lst):
            if sp["key"] == key:
                lst[k] = row
                break
        else:
            lst.append(row)
        R = _compose_rot(name)
        prev = rot[name] if name in rot_set else None
        if not set_rot_obj(name, R, why, extra):
            return False
        return prev != (rot[name] if name in rot_set else None)

    def shift_part(name, dv, why):
        """给零件整体加平移向量 dv（三个分量逐一分量冲突检查）。返回是否发生改变。"""
        before = list(t[name])
        for k in range(3):
            cur = t[name][k]
            set_comp(name, k, (0.0 if cur is None else cur) + dv[k], why)
        return before != list(t[name])

    for round_i in range(len(parts) + 2):
        changed = False
        for mi, m in enumerate(mates or []):
            kind = m.get("type")
            a, b = m.get("a"), m.get("b")
            if kind == "fix":
                p = m.get("part") or a
                if p not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "part": p})
                    continue
                at = m.get("at") or [0.0, 0.0, 0.0]
                for ax in range(3):
                    before = t[p][ax]
                    set_comp(p, ax, float(at[ax]), "fix")
                    changed = changed or before != t[p][ax]
                if m.get("axis") is not None or m.get("deg") is not None or m.get("rot") is not None:
                    r = m.get("rot") or {}
                    set_rot(p, r.get("axis", m.get("axis", "Z")),
                            float(r.get("deg", m.get("deg", 0.0))), "fix(rotation)")
                continue
            if kind == "angle":
                # 绝对角度：{"type":"angle","part":p,"axis":"Z","deg":90}
                # 相对角度：{"type":"angle","a":base,"b":p,"axis":"Z","deg":90}（a 的角度 + deg）
                p = m.get("part") or b
                if p not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "part": p})
                    continue
                deg = float(m.get("deg", 0.0))
                if a and a != p:
                    if a not in rot_set:
                        continue
                    deg += rot[a]["deg"]
                set_rot(p, m.get("axis", "Z"), deg, "angle(a=%s)" % a if a else "angle")
                continue
            is_hinge = False
            if kind == "hinge":
                # V3.17 铰链 = 同轴心对齐 + 绕轴相对转角（必给 angle_deg，可选 limits_deg 限位）
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_HINGE", "mate": mi, "message": "hinge 的 a 与 b 不能是同一零件"})
                    continue
                try:
                    h_ang = float(m.get("angle_deg", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_HINGE", "mate": mi, "message": "angle_deg 须为数值（度）"})
                    continue
                lim = m.get("limits_deg")
                if lim is not None:
                    ok_lim = (isinstance(lim, (list, tuple)) and len(lim) == 2
                              and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in lim)
                              and float(lim[0]) <= float(lim[1]))
                    if not ok_lim:
                        errors.append({"code": "MATE_BAD_HINGE", "mate": mi, "message": "limits_deg 须为 [min, max] 数值对"})
                        continue
                    if not (float(lim[0]) - 1e-9 <= h_ang <= float(lim[1]) + 1e-9):
                        errors.append({"code": "MATE_HINGE_LIMIT", "mate": mi, "a": a, "b": b,
                                       "angle_deg": h_ang, "limits_deg": [float(lim[0]), float(lim[1])],
                                       "message": "铰链转角 %.3f° 超出限位 [%g, %g]" % (h_ang, float(lim[0]), float(lim[1]))})
                        continue
                m = dict(m, type="concentric", spin_deg=h_ang)
                kind = "concentric"
                is_hinge = True
            if kind == "concentric":
                # V3.16 同轴心：a、b 的圆柱轴线重合
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_CONCENTRIC", "mate": mi, "message": "concentric 的 a 与 b 不能是同一零件"})
                    continue
                if not done(a):
                    continue
                try:
                    off_mm = float(m.get("offset_mm", m.get("offset", 0.0)) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_CONCENTRIC", "mate": mi, "message": "offset_mm 须为数值"})
                    continue
                A, errA = _pick_axis(m.get("axis_a"), info[a].get("cylinders"), a)
                if errA:
                    errors.append(dict(errA, mate=mi))
                    continue
                B, errB = _pick_axis(m.get("axis_b"), info[b].get("cylinders"), b)
                if errB:
                    errors.append(dict(errB, mate=mi))
                    continue
                Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                base_dict = conc_base.get(b) if b in conc_owned else (rot[b] if b in rot_set else None)
                Rb = _rot_obj(base_dict)
                Da = Ra.multVec(App.Vector(*A["dir"]))
                Da.normalize()
                Db = Rb.multVec(App.Vector(*B["dir"]))
                Db.normalize()
                target = Da * (-1.0 if m.get("flip") else 1.0)
                cang = max(-1.0, min(1.0, Db.dot(target)))
                ang = math.acos(cang)
                if ang < 1e-9:
                    Q = App.Rotation()
                else:
                    if math.pi - ang < 1e-6:
                        ref = App.Vector(1, 0, 0) if abs(Db.x) < 0.9 else App.Vector(0, 1, 0)
                        u = Db.cross(ref)
                    else:
                        u = Db.cross(target)
                    u.normalize()
                    Q = App.Rotation(u, math.degrees(ang))
                try:
                    spin = float(m.get("spin_deg", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_CONCENTRIC", "mate": mi, "message": "spin_deg 须为数值"})
                    continue
                # 对齐后的朝向 = Q·基底；之后绕世界轴 Da 的自转（本配合 spin_deg，及后续 gear/rack/cam 转角）
                # 统一登记进 spins[name]，由 _compose_rot 组合，轮次迭代不累积、可与运动学叠加
                Rb_aligned = Q.multiply(Rb)
                if b not in conc_owned:
                    conc_owned.add(b)
                    base_locked[b] = _rot_dict(Rb_aligned)
                    conc_base[b] = _rot_dict(Rb_aligned)
                prev_rot = rot[b] if b in rot_set else None
                if not set_named_spin(b, "concentric:%d" % mi, [Da.x, Da.y, Da.z], spin, "concentric(a=%s)" % a,
                                      {"mate_type": "concentric", "axis_a": A, "axis_b": B, "offset_mm": off_mm}):
                    continue
                Rb_new = _compose_rot(b)
                if prev_rot != rot[b]:
                    changed = True
                # b 的局部轴中点 → 世界：先 R 再 off；令其落在 a 轴线上且满足轴向 offset
                offa = _off(a, t[a], Ra)
                Ma = Ra.multVec(App.Vector(*A["origin"])) + App.Vector(*offa)
                Tm = Ma + Da * off_mm
                rpb = Rb_new.multVec(App.Vector(*B["origin"]))
                offb = [Tm.x - rpb.x, Tm.y - rpb.y, Tm.z - rpb.z]
                crb = _c_rot(b, Rb_new)
                pvb = _center(local[b])
                tb = [offb[i] - pvb[i] + crb[i] for i in range(3)]
                for ax in range(3):
                    before = t[b][ax]
                    set_comp(b, ax, tb[ax], "concentric(a=%s)" % a)
                    changed = changed or before != t[b][ax]
                conc_parts.setdefault(b, [])
                row = {"with": a, "axis_world": [Da.x, Da.y, Da.z], "offset_mm": off_mm,
                       "a_axis": A, "b_axis": B}
                if not any(c["with"] == a for c in conc_parts[b]):
                    conc_parts[b].append(row)
                if is_hinge:
                    hinge_parts[b] = {"with": a, "axis_world": [Da.x, Da.y, Da.z],
                                      "angle_deg": float(m.get("spin_deg") or 0.0),
                                      "offset_mm": off_mm, "limits_deg": m.get("limits_deg")}
                continue
            if kind == "width":
                # V3.17 宽度配合：b 沿 a 选定的两平行相对平面法向居中（+offset_mm）
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_WIDTH", "mate": mi, "message": "width 的 a 与 b 不能是同一零件"})
                    continue
                if not done(a):
                    continue
                try:
                    off_mm = float(m.get("offset_mm", m.get("offset", 0.0)) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_WIDTH", "mate": mi, "message": "offset_mm 须为数值"})
                    continue
                Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
                planes = _world_planes(shapes.get(a) if shapes else None, Ra, _off(a, t[a], Ra))
                ca_rot = _c_rot(a, Ra)
                Ca = [t[a][k] + ca_rot[k] for k in range(3)]
                wf = _width_faces(planes, m.get("axis"), center=Ca)
                if wf is None:
                    if m.get("axis") is not None and _norm_axis(m.get("axis")) is None:
                        errors.append({"code": "MATE_BAD_AXIS", "part": a, "mate": mi,
                                       "message": "width.axis 须为 X/Y/Z 或三元非零向量"})
                    else:
                        errors.append({"code": "MATE_WIDTH_NO_FACES", "part": a, "mate": mi,
                                       "message": "零件 %s 找不到一对平行相对的平面面（%s）" % (
                                           a, "指定轴向上" if m.get("axis") is not None else "任意方向")})
                    continue
                n = wf["n"]
                cb = _c_rot(b, Rb)
                C = [(0.0 if t[b][k] is None else t[b][k]) + cb[k] for k in range(3)]
                cur = sum((C[k] - wf["pa"][k]) * n[k] for k in range(3))
                delta = wf["sep"] / 2.0 + off_mm - cur
                if abs(delta) > 1e-12:
                    if shift_part(b, [n[k] * delta for k in range(3)], "width(a=%s)" % a):
                        changed = True
                width_parts[b] = {"with": a, "normal_world": [round(x, 8) for x in n],
                                  "separation_mm": round(abs(wf["sep"]), 4), "offset_mm": off_mm,
                                  "face_area_mm2": [round(wf["area_a"], 2), round(wf["area_b"], 2)]}
                continue
            if kind == "gear":
                # V3.17 齿轮配合：a 转 angle_a，b 按传动比同步反向/同向转 theta_b = ratio·angle_a + phase_deg
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_GEAR", "mate": mi, "message": "gear 的 a 与 b 不能是同一零件"})
                    continue
                if not (done(a) and done(b)):
                    continue
                ta, tb = m.get("teeth_a"), m.get("teeth_b")
                ratio = m.get("ratio")
                if ratio is None:
                    if (isinstance(ta, (int, float)) and not isinstance(ta, bool) and ta > 0
                            and isinstance(tb, (int, float)) and not isinstance(tb, bool) and tb > 0):
                        ratio = -float(ta) / float(tb)          # 外啮合反向
                    else:
                        errors.append({"code": "MATE_BAD_GEAR", "mate": mi,
                                       "message": "gear 须给 teeth_a/teeth_b（正数）或显式 ratio"})
                        continue
                if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or abs(float(ratio)) < 1e-12:
                    errors.append({"code": "MATE_BAD_GEAR", "mate": mi, "message": "ratio 须为非零数值"})
                    continue
                try:
                    ang_a = float(m.get("angle_a", m.get("angle", 0.0)) or 0.0)
                    phase = float(m.get("phase_deg", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_GEAR", "mate": mi, "message": "angle_a / phase_deg 须为数值"})
                    continue
                A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
                if errA:
                    errors.append(dict(errA, mate=mi))
                    continue
                Ra0 = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                Da = Ra0.multVec(App.Vector(*A["dir"]))
                Da.normalize()
                Da_v = [Da.x, Da.y, Da.z]
                theta_b = float(ratio) * ang_a + phase
                if set_named_spin(a, "gear:%d:a" % mi, Da_v, ang_a, "gear(driver a=%s)" % b,
                                  {"mate_type": "gear", "ratio": float(ratio)}):
                    changed = True
                if set_named_spin(b, "gear:%d:b" % mi, Da_v, theta_b, "gear(a=%s)" % a,
                                  {"mate_type": "gear", "ratio": float(ratio)}):
                    changed = True
                gear_parts[b] = {"with": a, "ratio": float(ratio), "angle_a_deg": ang_a, "phase_deg": phase,
                                 "theta_b_deg": theta_b, "axis_world": [round(x, 8) for x in Da_v]}
                continue
            if kind == "rack":
                # V3.17 齿条配合：小齿轮 a 转 angle_deg → 齿条 b 沿 T 平移 pitch_radius·θ（sign 定方向）
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_RACK", "mate": mi, "message": "rack 的 a 与 b 不能是同一零件"})
                    continue
                if not done(a):
                    continue
                try:
                    ang = float(m.get("angle_deg", m.get("angle", 0.0)) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_RACK", "mate": mi, "message": "angle_deg 须为数值（度）"})
                    continue
                pr = m.get("pitch_radius_mm")
                if pr is None:
                    mod, tz = m.get("module_mm"), m.get("teeth_pinion", m.get("teeth"))
                    if (isinstance(mod, (int, float)) and not isinstance(mod, bool) and mod > 0
                            and isinstance(tz, (int, float)) and not isinstance(tz, bool) and tz > 0):
                        pr = float(mod) * float(tz) / 2.0
                if isinstance(pr, bool) or not isinstance(pr, (int, float)) or float(pr) <= 0:
                    errors.append({"code": "MATE_BAD_RACK", "mate": mi,
                                   "message": "rack 须给 pitch_radius_mm>0，或 module_mm×teeth_pinion/2"})
                    continue
                Tv = _norm_axis(m.get("travel_axis", m.get("direction", "X")))
                if Tv is None or _axis_index(Tv) is None:
                    errors.append({"code": "MATE_BAD_AXIS", "part": b, "mate": mi,
                                   "message": "rack.travel_axis 须为 X/Y/Z（轴对齐平移）"})
                    continue
                try:
                    sgn = float(m.get("sign", 1.0) or 1.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_RACK", "mate": mi, "message": "sign 须为数值"})
                    continue
                A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
                if errA:
                    errors.append(dict(errA, mate=mi))
                    continue
                Ra0 = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                Da = Ra0.multVec(App.Vector(*A["dir"]))
                Da.normalize()
                if set_named_spin(a, "rack:%d:a" % mi, [Da.x, Da.y, Da.z], ang, "rack(pinion a=%s)" % b,
                                  {"mate_type": "rack"}):
                    changed = True
                travel = sgn * float(pr) * math.radians(ang)
                ba = m.get("base_at")
                if isinstance(ba, (list, tuple)) and len(ba) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in ba):
                    kin_t_base.setdefault(b, [float(x) for x in ba])
                base_t = kin_t_base.setdefault(b, [0.0 if t[b][k] is None else t[b][k] for k in range(3)])
                before = list(t[b])
                for k in range(3):
                    set_comp(b, k, base_t[k] + travel * Tv[k], "rack(a=%s)" % a)
                if before != list(t[b]):
                    changed = True
                k_ax, _ = _axis_index(Tv)
                slid_parts[b] = {"kind": "rack", "with": a, "axis": "xyz"[k_ax], "axis_index": k_ax,
                                 "travel_mm": travel, "pitch_radius_mm": float(pr), "angle_deg": ang}
                continue
            if kind == "cam":
                # V3.17 凸轮配合：凸轮 a 转 angle_deg → 从动件 b 沿 T 位移 lift(θ)（升程表或简谐）
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_CAM", "mate": mi, "message": "cam 的 a 与 b 不能是同一零件"})
                    continue
                if not done(a):
                    continue
                try:
                    ang = float(m.get("angle_deg", m.get("angle", 0.0)) or 0.0)
                    base_lift = float(m.get("offset_mm", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_CAM", "mate": mi, "message": "angle_deg / offset_mm 须为数值"})
                    continue
                l1, e1 = _cam_lift(m, ang)
                l0, e0 = _cam_lift(m, 0.0)
                if e1 or e0:
                    errors.append({"code": "MATE_BAD_CAM", "mate": mi, "message": e1 or e0})
                    continue
                Tv = _norm_axis(m.get("travel_axis", m.get("direction", "Z")))
                if Tv is None or _axis_index(Tv) is None:
                    errors.append({"code": "MATE_BAD_AXIS", "part": b, "mate": mi,
                                   "message": "cam.travel_axis 须为 X/Y/Z（轴对齐平移）"})
                    continue
                A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
                if errA:
                    errors.append(dict(errA, mate=mi))
                    continue
                Ra0 = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                Da = Ra0.multVec(App.Vector(*A["dir"]))
                Da.normalize()
                if set_named_spin(a, "cam:%d:a" % mi, [Da.x, Da.y, Da.z], ang, "cam(a=%s)" % b,
                                  {"mate_type": "cam"}):
                    changed = True
                disp = base_lift + (l1 - l0)
                ba = m.get("base_at")
                if isinstance(ba, (list, tuple)) and len(ba) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in ba):
                    kin_t_base.setdefault(b, [float(x) for x in ba])
                base_t = kin_t_base.setdefault(b, [0.0 if t[b][k] is None else t[b][k] for k in range(3)])
                before = list(t[b])
                for k in range(3):
                    set_comp(b, k, base_t[k] + disp * Tv[k], "cam(a=%s)" % a)
                if before != list(t[b]):
                    changed = True
                k_ax, _ = _axis_index(Tv)
                slid_parts[b] = {"kind": "cam", "with": a, "axis": "xyz"[k_ax], "axis_index": k_ax,
                                 "lift_mm": l1, "lift0_mm": l0, "displacement_mm": disp, "angle_deg": ang}
                continue
            if kind == "slot":
                # V3.17 槽配合：b 的销轴落入 a 的直槽（槽两端点 local 给出），销轴对准槽法向，位置=起点+距离·槽向
                if a not in t or b not in t:
                    errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                    continue
                if a == b:
                    errors.append({"code": "MATE_BAD_SLOT", "mate": mi, "message": "slot 的 a 与 b 不能是同一零件"})
                    continue
                if not done(a):
                    continue
                sl = m.get("slot")
                if not (isinstance(sl, dict) and isinstance(sl.get("start"), (list, tuple))
                        and isinstance(sl.get("end"), (list, tuple))
                        and len(sl["start"]) == 3 and len(sl["end"]) == 3
                        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in list(sl["start"]) + list(sl["end"]))):
                    errors.append({"code": "MATE_BAD_SLOT", "mate": mi, "message": "slot 须给 {start:[x,y,z], end:[x,y,z]}（a 的局部坐标）"})
                    continue
                Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
                offa = _off(a, t[a], Ra)
                Sa = Ra.multVec(App.Vector(*[float(x) for x in sl["start"]])) + App.Vector(*offa)
                Ea = Ra.multVec(App.Vector(*[float(x) for x in sl["end"]])) + App.Vector(*offa)
                seg = Ea - Sa
                L = seg.Length
                if L < 1e-6:
                    errors.append({"code": "MATE_BAD_SLOT", "mate": mi, "message": "槽长近似 0"})
                    continue
                sdir = seg * (1.0 / L)
                B, errB = _pick_axis(m.get("axis_b"), info[b].get("cylinders"), b)
                if errB:
                    errors.append(dict(errB, mate=mi))
                    continue
                # 槽法向：显式 normal（a 局部向量）或取 a 上最大且与槽向垂直的平面面法向
                nrm = None
                if m.get("normal") is not None:
                    nv = _norm_axis(m.get("normal"))
                    if nv is None:
                        errors.append({"code": "MATE_BAD_AXIS", "part": a, "mate": mi,
                                       "message": "slot.normal 须为三元非零向量（a 局部坐标）"})
                        continue
                    nrm = Ra.multVec(App.Vector(*nv))
                    nrm.normalize()
                else:
                    best_area = -1.0
                    for pl in _world_planes(shapes.get(a) if shapes else None, Ra, offa):
                        if abs(sum(pl["n"][k] * sdir[k] for k in range(3))) < 1e-6 and pl["area"] > best_area:
                            best_area = pl["area"]
                            nrm = App.Vector(*pl["n"])
                if nrm is None or nrm.Length < 1e-9:
                    errors.append({"code": "MATE_SLOT_NO_NORMAL", "part": a, "mate": mi,
                                   "message": "零件 %s 找不到与槽向垂直的平面面作槽法向，请显式给 slot.normal" % a})
                    continue
                nrm.normalize()
                if m.get("flip"):
                    nrm = nrm * -1.0
                # 1) 旋转 b：把 b 选定轴线转到槽法向（最小旋转）
                Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
                Db = Rb.multVec(App.Vector(*B["dir"]))
                Db.normalize()
                cdot = max(-1.0, min(1.0, Db.dot(nrm)))
                ang = math.acos(cdot)
                if ang < 1e-9:
                    Q = App.Rotation()
                elif math.pi - ang < 1e-6:
                    ref = App.Vector(1, 0, 0) if abs(Db.x) < 0.9 else App.Vector(0, 1, 0)
                    u = Db.cross(ref)
                    u.normalize()
                    Q = App.Rotation(u, 180.0)
                else:
                    u = Db.cross(nrm)
                    u.normalize()
                    Q = App.Rotation(u, math.degrees(ang))
                Rb_new = Q.multiply(Rb)
                try:
                    spin = float(m.get("spin_deg", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_SLOT", "mate": mi, "message": "spin_deg 须为数值"})
                    continue
                if abs(spin) > 1e-12:
                    Rb_new = App.Rotation(nrm, spin).multiply(Rb_new)
                if not set_rot_obj(b, Rb_new, "slot(a=%s)" % a,
                                   {"mate_type": "slot", "slot_dir_world": [round(sdir.x, 8), round(sdir.y, 8), round(sdir.z, 8)],
                                    "slot_normal_world": [round(nrm.x, 8), round(nrm.y, 8), round(nrm.z, 8)]}):
                    continue
                # 2) 平移 b：销轴中点落在槽线上（距离 clamp 到 [0, L]）
                try:
                    dist = m.get("distance_mm")
                    dist = L / 2.0 if dist is None else float(dist)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_SLOT", "mate": mi, "message": "distance_mm 须为数值"})
                    continue
                clamped = max(0.0, min(L, dist))
                T = Sa + sdir * clamped
                rpb = Rb_new.multVec(App.Vector(*B["origin"]))
                offb = [T.x - rpb.x, T.y - rpb.y, T.z - rpb.z]
                crb = _c_rot(b, Rb_new)
                pvb = _center(local[b])
                before = list(t[b])
                for k in range(3):
                    set_comp(b, k, offb[k] - pvb[k] + crb[k], "slot(a=%s)" % a)
                if before != list(t[b]):
                    changed = True
                slot_parts[b] = {"with": a, "slot_start_world": [round(Sa.x, 6), round(Sa.y, 6), round(Sa.z, 6)],
                                 "slot_end_world": [round(Ea.x, 6), round(Ea.y, 6), round(Ea.z, 6)],
                                 "slot_dir_world": [round(sdir.x, 8), round(sdir.y, 8), round(sdir.z, 8)],
                                 "slot_normal_world": [round(nrm.x, 8), round(nrm.y, 8), round(nrm.z, 8)],
                                 "distance_mm": clamped, "clamped": bool(abs(clamped - dist) > 1e-9)}
                continue
            if a not in t or b not in t:
                errors.append({"code": "MATE_UNKNOWN_PART", "mate": mi, "a": a, "b": b})
                continue
            if kind == "mate":
                # b 贴到 a 的 +Z 顶面：b 的世界 zmin = a 的世界 zmax + gap
                if done(a):
                    gap = float(m.get("gap", 0.0))
                    dz = float(m.get("dz", 0.0))
                    # a 的世界中心 xy 与顶面 z
                    a_cx = t[a][0] + (local[a]["xmin"] + local[a]["xmax"]) / 2.0
                    a_cy = t[a][1] + (local[a]["ymin"] + local[a]["ymax"]) / 2.0
                    a_ztop = t[a][2] + local[a]["zmax"]
                    b_cx = (local[b]["xmin"] + local[b]["xmax"]) / 2.0
                    b_cy = (local[b]["ymin"] + local[b]["ymax"]) / 2.0
                    vals = [
                        (0, a_cx + float(m.get("dx", 0.0)) - b_cx),
                        (1, a_cy + float(m.get("dy", 0.0)) - b_cy),
                        (2, a_ztop + gap + dz - local[b]["zmin"]),
                    ]
                    for ax, v in vals:
                        before = t[b][ax]
                        set_comp(b, ax, v, "mate(a=%s)" % a)
                        changed = changed or before != t[b][ax]
            elif kind == "coaxial":
                if done(a):
                    a_cx = t[a][0] + (local[a]["xmin"] + local[a]["xmax"]) / 2.0
                    a_cy = t[a][1] + (local[a]["ymin"] + local[a]["ymax"]) / 2.0
                    b_cx = (local[b]["xmin"] + local[b]["xmax"]) / 2.0
                    b_cy = (local[b]["ymin"] + local[b]["ymax"]) / 2.0
                    for ax, v in ((0, a_cx + float(m.get("dx", 0.0)) - b_cx),
                                  (1, a_cy + float(m.get("dy", 0.0)) - b_cy)):
                        before = t[b][ax]
                        set_comp(b, ax, v, "coaxial(a=%s)" % a)
                        changed = changed or before != t[b][ax]
            else:
                errors.append({"code": "MATE_UNKNOWN_TYPE", "mate": mi, "type": kind})
        if not changed:
            break

    floating = []
    for name, v in t.items():
        missing = ["xyz"[i] for i in range(3) if v[i] is None]
        if missing:
            floating.append({"part": name, "missing": missing})
    dof_parts = {}
    for name, v in t.items():
        free_t = ["xyz"[i] for i in range(3) if v[i] is None]
        entry = {"free_translation_axes": free_t}
        if name in conc_parts:
            # 同轴心：绕轴旋转自由（轴对齐坐标轴时只剩 1 个转动自由度），轴向位置由中点对齐约定确定
            Dv = conc_parts[name][0]["axis_world"]
            lab = None
            for i, axc in enumerate("xyz"):
                others = [abs(Dv[(i + 1) % 3]), abs(Dv[(i + 2) % 3])]
                if abs(Dv[i]) > 0.999 and max(others) < 1e-3:
                    lab = "r" + axc
            free_r = [lab] if lab else ["rx", "ry", "rz"]
            entry.update({
                "free_rotation_axes": free_r, "dof": len(free_t) + len(free_r),
                "rotation_constrained": True, "rotation": rot[name],
                "constraints": [{"type": "concentric", "with": c["with"], "offset_mm": c["offset_mm"],
                                 "continuous_rotation_axis_world": [round(x, 6) for x in c["axis_world"]]}
                                for c in conc_parts[name]],
                "dof_note": "同轴心：绕轴旋转自由（连续转动）；轴向位置由求解器中点对齐约定确定（不是额外约束，机械上沿轴滑移仍可能）"})
        else:
            # 现有求解器只解平移；角度配合只约束绕指定轴的 1 个旋转自由度
            if name in rot_set:
                ax = rot[name]["axis"]
                axis_label = ("rx" if abs(ax[0]) > 0.999 else "ry" if abs(ax[1]) > 0.999
                              else "rz" if abs(ax[2]) > 0.999 else "r_axis")
                free_r = ["rx", "ry", "rz"]
                if axis_label in free_r:
                    free_r.remove(axis_label)
            else:
                free_r = ["rx", "ry", "rz"]
            entry.update({"free_rotation_axes": free_r, "dof": len(free_t) + len(free_r),
                          "rotation_constrained": name in rot_set,
                          "rotation": rot[name] if name in rot_set else None})
        # V3.17 铰链/齿轮/齿条/凸轮/槽：在既有自由度结果上叠加约束记录
        if name in hinge_parts:
            h = hinge_parts[name]
            entry["free_rotation_axes"] = []
            entry["free_translation_axes"] = ["xyz"[i] for i in range(3) if v[i] is None]
            entry["dof"] = len(entry["free_translation_axes"])
            entry["rotation_constrained"] = True
            entry["rotation"] = rot[name]
            cs = [c for c in entry.get("constraints", []) if c.get("type") != "concentric"]
            cs.append({"type": "hinge", "with": h["with"], "angle_deg": h["angle_deg"],
                       "axis_world": [round(x, 8) for x in h["axis_world"]], "offset_mm": h["offset_mm"],
                       "limits_deg": h["limits_deg"]})
            entry["constraints"] = cs
            entry["dof_note"] = (entry.get("dof_note") or "") + " | 铰链：同轴心对齐 + 绕轴相对转角 angle_deg 已定" \
                                 "（limits_deg 可选限位）；绕轴转动已约束"
        if name in gear_parts:
            gp = gear_parts[name]
            entry.setdefault("constraints", []).append(
                {"type": "gear", "with": gp["with"], "ratio": gp["ratio"], "phase_deg": gp["phase_deg"]})
            entry["dof_note"] = ((entry.get("dof_note") or "") +
                                 " | 齿轮：绕轴转角按 ratio=%.6g 由主动轮驱动（theta_b = ratio·angle_a + phase）" % gp["ratio"]).strip(" |")
            if name not in rot_set:
                entry["rotation_constrained"] = True
                entry["rotation"] = rot[name]
                k_i = _axis_index(gp["axis_world"])
                if k_i is not None:
                    lab = "r" + "xyz"[k_i[0]]
                    if lab in entry["free_rotation_axes"]:
                        entry["free_rotation_axes"] = [x for x in entry["free_rotation_axes"] if x != lab]
                        entry["dof"] = len(entry["free_translation_axes"]) + len(entry["free_rotation_axes"])
        if name in slid_parts:
            sp = slid_parts[name]
            lab = sp["axis"]
            ft = list(entry["free_translation_axes"])
            if lab not in ft:
                ft.append(lab)
            entry["free_translation_axes"] = ft
            entry["dof"] = len(ft) + len(entry["free_rotation_axes"])
            entry.setdefault("constraints", []).append(
                {"type": sp["kind"], "with": sp["with"], "slide_axis": lab,
                 "travel_mm": sp.get("travel_mm", sp.get("displacement_mm"))})
            note = ("齿条：沿 %s 的滑移自由度保留（求解器按基准位 + 节圆位移 r·θ 确定性落位）；从动件自身转动未约束则如实计入" % lab
                    if sp["kind"] == "rack" else
                    "凸轮：沿 %s 的从动位移由升程函数 deterministic 给定（滑移自由度保留，未建模弹簧/接触力）" % lab)
            entry["dof_note"] = ((entry.get("dof_note") or "") + " | " + note).strip(" |")
        if name in slot_parts:
            sl = slot_parts[name]
            kd = _axis_index(sl["slot_dir_world"])
            kn = _axis_index(sl["slot_normal_world"])
            ft = ["xyz"[kd[0]]] if kd is not None else ["x", "y", "z"]
            fr = ["r" + "xyz"[kn[0]]] if kn is not None else ["r_slot_axis"]
            entry["free_translation_axes"] = ft
            entry["free_rotation_axes"] = fr
            entry["dof"] = len(ft) + len(fr)
            entry["rotation_constrained"] = True
            entry["rotation"] = rot[name]
            entry["constraints"] = [c for c in entry.get("constraints", []) if c.get("type") != "concentric"] + [
                {"type": "slot", "with": sl["with"], "slide_dir_world": sl["slot_dir_world"],
                 "pin_axis_world": sl["slot_normal_world"], "distance_mm": sl["distance_mm"]}]
            entry["dof_note"] = "槽配合：销轴沿槽向滑移 + 绕销轴自转 2 个自由度保留；位置 = 槽起点 + distance_mm（clamp 到槽长）"
        if name in width_parts:
            w = width_parts[name]
            entry.setdefault("constraints", []).append(
                {"type": "width", "with": w["with"], "normal_world": w["normal_world"],
                 "separation_mm": w["separation_mm"], "offset_mm": w["offset_mm"]})
            entry["dof_note"] = ((entry.get("dof_note") or "") +
                                 " | 宽度配合：沿面法向 %s 居中（其余平移分量按 0 基准初值计入，未由该配合约束）" %
                                 w["normal_world"]).strip(" |")
        dof_parts[name] = entry
    if conc_parts and rot_set != set(conc_parts):
        rs = "explicit_angle_plus_concentric"
    elif conc_parts:
        rs = "concentric_only" if not (rot_set - set(conc_parts)) else "explicit_angle_plus_concentric"
    elif rot_set:
        rs = "explicit_angle_only"
    elif gear_parts or hinge_parts:
        rs = "kinematic_only"
    else:
        rs = "unconstrained"
    if hinge_parts and rs in ("concentric_only",):
        rs = "concentric_plus_hinge"
    if gear_parts or slid_parts or slot_parts:
        rs = rs + "+kinematic" if rs != "unconstrained" else "kinematic"
    dof = {"ok": True,
           "method": "轴对齐平移求解 + 显式 angle/fix(rot) 角度配合 + concentric 同轴心（圆柱轴线对齐）+ "
                     "width 宽度 / gear 齿轮 / rack 齿条 / cam 凸轮 / slot 槽 / hinge 铰链（V3.17 运动学配合）；"
                     "无角度/同轴/运动学约束时旋转视为自由（不假定为 0）",
           "rotation_solver": rs,
           "parts": dof_parts,
           "total_free_dof": sum(x["dof"] for x in dof_parts.values()),
           "warning": (None if (rot_set or gear_parts) else "未提供 angle/fix(rot)/concentric/gear 配合：所有零件绕 X/Y/Z 的旋转自由度未约束，"
                                                              "当前 identity 朝向仅是默认初值，不代表装配约束已闭合")}

    # ------------------------------------------------------------ 求解后独立复核（用最终 placement 重算几何量）
    verify = []
    adv_verify = []

    def _T(v):
        return App.Vector(v[0], v[1], v[2])

    def _dot(a, b):
        return sum(a[i] * b[i] for i in range(3))

    for mi, m in enumerate(mates or []):
        if not isinstance(m, dict):
            continue
        mt = m.get("type")
        a, b = m.get("a"), m.get("b")
        # 1) 同轴心 / 铰链：重算两轴线距离与夹角
        if mt in ("concentric", "hinge"):
            if a not in t or b not in t or a not in rot or b not in rot or not done(a) or not done(b):
                continue
            A, errA = _pick_axis(m.get("axis_a"), info[a].get("cylinders"), a)
            B, errB = _pick_axis(m.get("axis_b"), info[b].get("cylinders"), b)
            if errA or errB:
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
            Da = Ra.multVec(App.Vector(*A["dir"]))
            Da.normalize()
            Db = Rb.multVec(App.Vector(*B["dir"]))
            Db.normalize()
            Pa = Ra.multVec(App.Vector(*A["origin"])) + App.Vector(*_off(a, t[a], Ra))
            Pb = Rb.multVec(App.Vector(*B["origin"])) + App.Vector(*_off(b, t[b], Rb))
            dv = Pb - Pa
            perp = dv - Da * dv.dot(Da)
            tgt = Da * (-1.0 if m.get("flip") else 1.0)
            ang = math.degrees(math.acos(max(-1.0, min(1.0, Db.dot(tgt)))))
            row = {"mate": mi, "type": mt, "a": a, "b": b,
                   "line_distance_mm": round(perp.Length, 8),
                   "angle_deg": round(ang, 8),
                   "axial_offset_mm": round(dv.dot(Da), 6),
                   "ok": bool(perp.Length < 1e-4 and ang < 1e-4)}
            if mt == "hinge":
                try:
                    h_ang = float(m.get("angle_deg", 0.0) or 0.0)
                    lim = m.get("limits_deg")
                    lim_ok = True
                    if isinstance(lim, (list, tuple)) and len(lim) == 2:
                        lim_ok = float(lim[0]) - 1e-9 <= h_ang <= float(lim[1]) + 1e-9
                    # 相对转角：以「零位对齐朝向」为基准，重算绕 Da 的有符号转角
                    base_d = conc_base.get(b) if b in conc_owned else None
                    if base_d is None:
                        twist = None
                        row["twist_note"] = "无对齐基底可用，跳过相对转角复核"
                    else:
                        # conc_base 存的是对齐后（零位）朝向：相对转角 = 最终朝向相对零位绕 Da 的有符号转角
                        twist = _signed_twist(Rb, _rot_obj(base_d), [Da.x, Da.y, Da.z])
                        row["twist_deg"] = round(twist, 6)
                    row["angle_expected_deg"] = round(h_ang, 6)
                    row["limits_ok"] = bool(lim_ok)
                    if twist is not None:
                        row["ok"] = bool(row["ok"] and lim_ok and abs(twist - h_ang) < 1e-4)
                    else:
                        row["ok"] = bool(row["ok"] and lim_ok)
                except Exception as e:     # 复核自身异常 → 保守判失败
                    row["ok"] = False
                    row["verify_error"] = repr(e)
            verify.append(row)
            continue
        # 2) 宽度：b 的世界中心到 a 两平行面中面距离
        if mt == "width":
            if a not in t or b not in t or not done(a) or not done(b):
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
            ca_rot = _c_rot(a, Ra)
            Ca = [t[a][k] + ca_rot[k] for k in range(3)]
            wf = _width_faces(_world_planes(shapes.get(a) if shapes else None, Ra, _off(a, t[a], Ra)),
                              m.get("axis"), center=Ca)
            if wf is None:
                continue
            n = wf["n"]
            cb = _c_rot(b, Rb)
            C = [t[b][k] + cb[k] for k in range(3)]
            off_mm = float(m.get("offset_mm", m.get("offset", 0.0)) or 0.0)
            err = abs(_dot([C[k] - wf["pa"][k] for k in range(3)], n) - (wf["sep"] / 2.0 + off_mm))
            adv_verify.append({"mate": mi, "type": "width", "a": a, "b": b,
                               "center_error_mm": round(err, 8), "ok": bool(err < 1e-4)})
            continue
        # 3) 齿轮：由最终朝向反算两轮绕轴转角，核对 theta_b = ratio·theta_a + phase
        if mt == "gear":
            if b not in rot or a not in rot:
                continue
            A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
            if errA:
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
            Da = Ra.multVec(App.Vector(*A["dir"]))
            Da.normalize()
            av = [Da.x, Da.y, Da.z]
            base_a = _rot_obj(base_locked[a]) if a in base_locked else App.Rotation()
            base_b = _rot_obj(base_locked[b]) if b in base_locked else App.Rotation()
            sa = _signed_twist(Ra, base_a, av)
            sb = _signed_twist(Rb, base_b, av)
            ratio = float(m.get("ratio")) if m.get("ratio") is not None else (-float(m.get("teeth_a")) / float(m.get("teeth_b")))
            phase = float(m.get("phase_deg", 0.0) or 0.0)
            res = abs(sb - phase - ratio * sa)
            adv_verify.append({"mate": mi, "type": "gear", "a": a, "b": b,
                               "spin_a_deg": round(sa, 6), "spin_b_deg": round(sb, 6),
                               "ratio": ratio, "phase_deg": phase,
                               "relation_error_deg": round(res, 8), "ok": bool(res < 1e-4)})
            continue
        # 4) 齿条：由最终朝向/位置反算小齿轮转角与齿条位移
        if mt == "rack":
            if b not in t or a not in rot or not done(a):
                continue
            A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
            if errA:
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Da = Ra.multVec(App.Vector(*A["dir"]))
            Da.normalize()
            base_a = _rot_obj(base_locked[a]) if a in base_locked else App.Rotation()
            th = _signed_twist(Ra, base_a, [Da.x, Da.y, Da.z])
            Tv = _norm_axis(m.get("travel_axis", m.get("direction", "X")))
            pr = m.get("pitch_radius_mm")
            if pr is None:
                pr = float(m.get("module_mm")) * float(m.get("teeth_pinion", m.get("teeth"))) / 2.0
            sgn = float(m.get("sign", 1.0) or 1.0)
            expected = sgn * float(pr) * math.radians(float(m.get("angle_deg", m.get("angle", 0.0)) or 0.0))
            bt = kin_t_base.get(b)
            actual = _dot([t[b][k] - bt[k] for k in range(3)], Tv) if bt else None
            okv = bool(abs(th - float(m.get("angle_deg", m.get("angle", 0.0)) or 0.0)) < 1e-4
                       and actual is not None and abs(actual - expected) < 1e-4)
            adv_verify.append({"mate": mi, "type": "rack", "a": a, "b": b,
                               "pinion_angle_deg": round(th, 6), "expected_travel_mm": round(expected, 6),
                               "actual_travel_mm": None if actual is None else round(actual, 6),
                               "relation_ok": okv, "ok": okv})
            continue
        # 5) 凸轮：由最终朝向反算凸轮转角 → 升程 → 与从动件位移核对
        if mt == "cam":
            if b not in t or a not in rot or not done(a):
                continue
            A, errA = _pick_axis(m.get("axis_a") or m.get("axis"), info[a].get("cylinders"), a)
            if errA:
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Da = Ra.multVec(App.Vector(*A["dir"]))
            Da.normalize()
            base_a = _rot_obj(base_locked[a]) if a in base_locked else App.Rotation()
            th = _signed_twist(Ra, base_a, [Da.x, Da.y, Da.z])
            l1, e1 = _cam_lift(m, th)
            l0, e0 = _cam_lift(m, 0.0)
            Tv = _norm_axis(m.get("travel_axis", m.get("direction", "Z")))
            bt = kin_t_base.get(b)
            actual = _dot([t[b][k] - bt[k] for k in range(3)], Tv) if bt else None
            off_mm = float(m.get("offset_mm", 0.0) or 0.0)
            expected = None if (e1 or e0) else off_mm + (l1 - l0)
            okv = bool(expected is not None and actual is not None and abs(actual - expected) < 1e-4)
            adv_verify.append({"mate": mi, "type": "cam", "a": a, "b": b,
                               "cam_angle_deg": round(th, 6), "expected_displacement_mm": None if expected is None else round(expected, 6),
                               "actual_displacement_mm": None if actual is None else round(actual, 6),
                               "ok": okv})
            continue
        # 6) 槽：销轴中点是否落在槽线段上（垂直距离/参数）且销轴垂直度合格
        if mt == "slot":
            if a not in t or b not in t or not done(a) or not done(b):
                continue
            Ra = _rot_obj(rot[a]) if a in rot_set else App.Rotation()
            Rb = _rot_obj(rot[b]) if b in rot_set else App.Rotation()
            sl = m.get("slot") or {}
            offa = _off(a, t[a], Ra)
            Sa = Ra.multVec(App.Vector(*[float(x) for x in sl.get("start", [0, 0, 0])])) + App.Vector(*offa)
            Ea = Ra.multVec(App.Vector(*[float(x) for x in sl.get("end", [0, 0, 0])])) + App.Vector(*offa)
            seg = Ea - Sa
            L = seg.Length
            if L < 1e-6:
                continue
            sdir = seg * (1.0 / L)
            B, errB = _pick_axis(m.get("axis_b"), info[b].get("cylinders"), b)
            if errB:
                continue
            Pb = Rb.multVec(App.Vector(*B["origin"])) + App.Vector(*_off(b, t[b], Rb))
            rel = Pb - Sa
            par = rel.dot(sdir)
            perp_len = (rel - sdir * par).Length
            # 销轴与槽法向的夹角（槽法向取：a 的平面中与 sdir 垂直且面积最大者）
            nrm = None
            if m.get("normal") is not None:
                nv = _norm_axis(m.get("normal"))
                if nv is not None:
                    nrm = Ra.multVec(App.Vector(*nv))
                    nrm.normalize()
            else:
                best = -1.0
                for pl in _world_planes(shapes.get(a) if shapes else None, Ra, offa):
                    if abs(_dot(pl["n"], [sdir.x, sdir.y, sdir.z])) < 1e-6 and pl["area"] > best:
                        best = pl["area"]
                        nrm = App.Vector(*pl["n"])
            Db = Rb.multVec(App.Vector(*B["dir"]))
            Db.normalize()
            ang = None
            if nrm is not None:
                if m.get("flip"):
                    nrm = nrm * -1.0
                ang = math.degrees(math.acos(max(-1.0, min(1.0, Db.dot(nrm)))))
            in_range = (-1e-4 <= par <= L + 1e-4)
            okv = bool(perp_len < 1e-4 and in_range and (ang is None or ang < 1e-4))
            adv_verify.append({"mate": mi, "type": "slot", "a": a, "b": b,
                               "point_to_line_mm": round(perp_len, 8), "param_mm": round(par, 6),
                               "slot_length_mm": round(L, 4), "in_range": bool(in_range),
                               "pin_axis_angle_deg": None if ang is None else round(ang, 8), "ok": okv})
            continue
    return {"placed": t, "rotation": rot, "rot_constrained": sorted(rot_set),
            "dof_analysis": dof, "trace": trace, "errors": errors, "floating": floating,
            "concentric_verify": verify, "advanced_verify": adv_verify,
            "verify": verify + adv_verify}


# ---------------------------------------------------------------- 文档构建
def _name_safe(s):
    out = "".join(ch if ch.isalnum() else "_" for ch in s)
    return out[:24] or "node"


def build_tree_objects(doc, tree, part_objs, instance_map=None):
    """按 BOM 树建 App::Part 层级；返回 (root_part, leaf_rows)。"""
    leaves = []

    def rebuild(node, parent, path):
        label = node.get("name") or "Assembly"
        grp = doc.addObject("App::Part", "Grp_" + _name_safe(label))
        grp.Label = label
        if parent is not None:
            parent.addObject(grp)
        for ch in node.get("children") or []:
            if "part" in ch:
                pname = ch["part"]
                pairs = instance_map.get(pname) if instance_map else None
                if pairs is None:
                    pairs = [(pname, part_objs[pname])]
                for key, obj in pairs:
                    if obj not in grp.Group:
                        grp.addObject(obj)
                leaves.append({"part": pname, "qty": int(ch.get("qty", 1)),
                               "path": path + "/" + label,
                               "instance_keys": [k for k, _ in pairs]})
            else:
                rebuild(ch, grp, path + "/" + label)
        return grp

    root = rebuild(tree, None, "")
    return root, leaves


def _bom_rows(leaves, parts_by_name):
    rows = []
    for lf in leaves:
        p = parts_by_name[lf["part"]]
        rows.append({"part": lf["part"], "qty": lf["qty"], "path": lf["path"],
                     "volume_mm3": p["volume_mm3"], "bbox_mm": p["bbox_size_mm"],
                     "material": p.get("material") or "Q235B(占位)",
                     "mass_kg_each": round(p["volume_mm3"] * 7.85e-6, 4),
                     "mass_kg_subtotal": round(p["volume_mm3"] * 7.85e-6 * lf["qty"], 4)})
    return rows


def _iso(p):
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    return ((p.x - p.y) * c, (p.x + p.y) * s - p.z)


def _exploded_svg(items, out_path, title):
    """等轴测线框/面片投影 SVG（面按深度排序，带零件标注）。items=[(label, shape)]。"""
    polys = []
    for label, shp in items:
        try:
            pts, facets = shp.tessellate(1.2)
        except Exception:
            continue
        for f in facets:
            try:
                if len(f) == 3:
                    vs = [pts[f[0]], pts[f[1]], pts[f[2]]]
                elif len(f) == 4:
                    vs = [pts[f[0]], pts[f[1]], pts[f[2]], pts[f[3]]]
                else:
                    continue
            except Exception:
                continue
            depth = sum((v.x + v.y + v.z) for v in vs) / len(vs)
            polys.append((depth, label, [_iso(v) for v in vs]))
    if not polys:
        return False, "无三角面可投影"
    polys.sort(key=lambda t: t[0])
    xs = [p[0] for _, _, poly in polys for p in poly]
    ys = [p[1] for _, _, poly in polys for p in poly]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    pad, W, H = 30.0, 1100.0, 780.0
    sc = min((W - 2 * pad) / max(maxx - minx, 1e-3), (H - 2 * pad - 30) / max(maxy - miny, 1e-3))
    def tx(p):
        return (pad + (p[0] - minx) * sc, pad + 30 + (maxy - p[1]) * sc)
    palette = ["#dfe6ee", "#e8dccb", "#d9ead3", "#f2dfe0", "#e2d9f0", "#f5edc9"]
    labels = {}
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H),
           '<rect width="100%" height="100%" fill="#ffffff"/>',
           '<text x="20" y="26" font-family="Microsoft YaHei,Arial" font-size="17" fill="#222">%s</text>' % title]
    names = sorted(set(l for _, l, _ in polys))
    for depth, label, poly in polys:
        fill = palette[names.index(label) % len(palette)]
        pts_s = " ".join("%.1f,%.1f" % tx(p) for p in poly)
        out.append('<polygon points="%s" fill="%s" stroke="#3b4450" stroke-width="0.9" fill-opacity="0.92"/>' % (pts_s, fill))
        if label not in labels:
            labels[label] = [p for p in poly]
    for label, poly in labels.items():
        ax = sum(p[0] for p in poly) / len(poly)
        ay = min(p[1] for p in poly) - 8.0
        x, y = tx((ax, ay))
        out.append('<text x="%.1f" y="%.1f" font-family="Microsoft YaHei,Arial" font-size="13" fill="#1b3a57" text-anchor="middle">%s</text>' % (x, y, label))
    out.append("</svg>")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return True, None


def build(payload):
    t0 = time.time()
    out_dir = payload.get("out_dir") or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    name = payload.get("name") or "assembly"
    parts = payload.get("parts") or []
    tree = payload.get("tree") or {"name": name, "children": [{"part": p["name"], "qty": 1} for p in parts]}
    explode = payload.get("explode") or {}

    # 1) 读零件 STEP，记录本地包围盒/体积；有轴线类配合时提取圆柱面轴线候选
    mates_in = payload.get("mates") or []
    subs_in = payload.get("subassemblies") or []
    _AXIS_MATES = ("concentric", "hinge", "gear", "rack", "cam", "slot")
    need_cyl = (any(isinstance(m, dict) and m.get("type") in _AXIS_MATES for m in mates_in)
                or any(isinstance(m, dict) and m.get("type") in _AXIS_MATES
                       for s in subs_in if isinstance(s, dict) for m in (s.get("mates") or [])))
    shapes, pinfo = {}, {}
    for p in parts:
        s = _read_step(p["step"])
        bb = _bbox(s)
        shapes[p["name"]] = s
        pinfo[p["name"]] = dict(p)
        pinfo[p["name"]].update({
            "bbox": bb, "volume_mm3": round(float(s.Volume), 3),
            "cylinders": _cylinders(s) if need_cyl else [],
            "bbox_size_mm": [round(bb["xmax"] - bb["xmin"], 2), round(bb["ymax"] - bb["ymin"], 2),
                             round(bb["zmax"] - bb["zmin"], 2)]})

    res = {"ok": False, "status": "failed", "out_dir": os.path.abspath(out_dir),
           "name": name, "parts": len(parts), "mates": len(payload.get("mates") or [])}

    # 1.5) 子装配（V3.17）：组内独立求解（局部坐标）→ 合成刚体复合形状 → 作为伪零件进入父级求解
    sub_defs, sub_member = {}, {}
    for s in subs_in:
        if not isinstance(s, dict) or not s.get("name"):
            res.update(code="SUBASSEMBLY_BAD_ENTRY", text="subassemblies 每项须为 {name, parts:[...], mates:[...]}")
            return res
        sname = s["name"]
        if sname in sub_defs or sname in pinfo:
            res.update(code="SUBASSEMBLY_DUPLICATE_NAME", text="子装配名 %s 与已有名字冲突" % sname)
            return res
        sub_defs[sname] = s
        for n in (s.get("parts") or []):
            if n in sub_member:
                res.update(code="SUBASSEMBLY_PART_SHARED", part=n,
                           text="零件 %s 同时属于子装配 %s 与 %s" % (n, sub_member[n], sname))
                return res
            sub_member[n] = sname
    parent_parts = [p["name"] for p in parts if p["name"] not in sub_member]
    sub_local = {}
    for sname, s in sub_defs.items():
        members = list(s.get("parts") or [])
        miss = [n for n in members if n not in pinfo]
        if len(members) < 2 or miss:
            res.update(code="SUBASSEMBLY_BAD_PARTS", subassembly=sname, parts=miss,
                       text="子装配 %s 须至少 2 个已给零件（未知：%s）" % (sname, ", ".join(miss) or "无"))
            return res
        ssol = solve_mates([pinfo[n] for n in members], s.get("mates") or [], shapes=shapes)
        if ssol["errors"]:
            res.update(code=ssol["errors"][0].get("code") or "SUBASSEMBLY_MATE_ERROR", subassembly=sname,
                       errors=ssol["errors"], solve=ssol,
                       text="子装配 %s 内部配合错误：%s" % (sname, ssol["errors"][0].get("message", ssol["errors"][0].get("code"))))
            return res
        if ssol["floating"]:
            res.update(code="SUBASSEMBLY_UNDERCONSTRAINED", subassembly=sname, floating=ssol["floating"],
                       text="子装配 %s 内部零件未被完全约束：%s" % (sname, ", ".join(f["part"] for f in ssol["floating"])))
            return res
        sbad = [v for v in (ssol.get("verify") or []) if not v.get("ok")]
        if sbad:
            res.update(code="SUBASSEMBLY_MATE_VERIFY_FAILED", subassembly=sname, errors=sbad, solve=ssol,
                       text="子装配 %s 配合求解后复核未过：%s" % (sname, sbad[0].get("type")))
            return res
        sub_local[sname] = {"members": members, "solve": ssol}
        comp_shape_list = []
        for n in members:
            tt = ssol["placed"][n]
            rr = ssol["rotation"][n] if n in set(ssol["rot_constrained"]) else None
            comp_shape_list.append(_placed(shapes[n], tt, rr, _center(pinfo[n]["bbox"])))
        comp = Part.makeCompound(comp_shape_list)
        bb = _bbox(comp)
        pinfo[sname] = {"name": sname, "subassembly": True, "members": members, "bbox": bb,
                        "volume_mm3": round(sum(pinfo[n]["volume_mm3"] for n in members), 3),
                        "cylinders": _cylinders(comp) if need_cyl else [],
                        "bbox_size_mm": [round(bb["xmax"] - bb["xmin"], 2), round(bb["ymax"] - bb["ymin"], 2),
                                         round(bb["zmax"] - bb["zmin"], 2)]}
        shapes[sname] = comp

    # 2) 配合求解（父级：普通零件 + 子装配伪零件）
    parent_list = [pinfo[n] for n in parent_parts] + [pinfo[s] for s in sub_defs]
    sol = solve_mates(parent_list, mates_in, shapes=shapes)
    if sol["errors"]:
        res.update(code=sol["errors"][0]["code"], errors=sol["errors"], solve=sol,
                   text="配合求解冲突/引用错误：%s" % sol["errors"][0].get("message", sol["errors"][0]))
        return res
    if sol["floating"]:
        res.update(code="ASSEMBLY_UNDER_CONSTRAINED", floating=sol["floating"], solve=sol,
                   text="以下零件未被完全约束（需 fix/mate/coaxial/concentric/高级配合 给全 xyz）：%s" %
                        ", ".join("%s(%s)" % (f["part"], ",".join(f["missing"])) for f in sol["floating"]))
        return res
    bad_ver = [v for v in (sol.get("concentric_verify") or []) if not v.get("ok")]
    if bad_ver:
        hcode = "MATE_HINGE_VERIFY_FAILED" if bad_ver[0].get("type") == "hinge" else "MATE_CONCENTRIC_VERIFY_FAILED"
        res.update(code=hcode, errors=bad_ver, solve=sol,
                   text="%s配合求解后复核未过：轴线距离 %s mm / 夹角 %s°，拒绝交付" % (
                       "铰链" if hcode.startswith("MATE_HINGE") else "同轴心",
                       bad_ver[0].get("line_distance_mm"), bad_ver[0].get("angle_deg")))
        return res
    bad_adv = [v for v in (sol.get("advanced_verify") or []) if not v.get("ok")]
    if bad_adv:
        res.update(code="MATE_ADVANCED_VERIFY_FAILED", errors=bad_adv, solve=sol,
                   text="高级配合求解后复核未过（%s，a=%s b=%s）：%s" % (
                       bad_adv[0].get("type"), bad_adv[0].get("a"), bad_adv[0].get("b"),
                       {k: v for k, v in bad_adv[0].items() if k not in ("mate", "type", "a", "b", "ok")}))
        return res

    names = [p["name"] for p in parts]

    def _c_rot_b(nm, R):
        s = shapes[nm].copy()
        if abs(float(R.Angle)) > 1e-12:
            s.rotate(App.Vector(0, 0, 0), App.Vector(R.Axis), math.degrees(float(R.Angle)))
        return _center(_bbox(s))

    def _off_b(nm, tv, R):
        pv = _center(pinfo[nm]["bbox"])
        cr = _c_rot_b(nm, R)
        return [tv[i] + pv[i] - cr[i] for i in range(3)]

    rot_set_final = set(sol["rot_constrained"])
    if not sub_defs:
        placed = {k: [round(float(x), 4) for x in v] for k, v in sol["placed"].items()}
        rotation = sol["rotation"]
    else:
        # 父级变换 ∘ 子装配内部变换（刚体复合），展开成各叶零件最终 placement（保持 _placed 语义）
        placed = {}
        rotation = {}
        for n in parent_parts:
            placed[n] = [round(float(x), 4) for x in sol["placed"][n]]
            rotation[n] = sol["rotation"][n]
        for sname in sub_defs:
            sp = sol["placed"][sname]
            Rg = _rot_obj(sol["rotation"][sname]) if sname in rot_set_final else App.Rotation()
            offg = _off_b(sname, sp, Rg)
            ssol = sub_local[sname]["solve"]
            srot_set = set(ssol["rot_constrained"])
            for n in sub_local[sname]["members"]:
                Ri = _rot_obj(ssol["rotation"][n]) if n in srot_set else App.Rotation()
                offi = _off_b(n, ssol["placed"][n], Ri)
                Rf = Rg.multiply(Ri)
                offv = Rg.multVec(App.Vector(*offi)) + App.Vector(*offg)
                pv = _center(pinfo[n]["bbox"])
                cf = _c_rot_b(n, Rf)
                tf = [offv.x - pv[0] + cf[0], offv.y - pv[1] + cf[1], offv.z - pv[2] + cf[2]]
                rotation[n] = _rot_dict(Rf)
                placed[n] = [round(float(x), 4) for x in tf]
                if abs(float(Rf.Angle)) > 1e-9:
                    rot_set_final.add(n)
    rotation = {n: rotation[n] for n in names}
    rot_constrained = set(n for n in rot_set_final if n in set(names))

    def _feature_placement(t, r, pivot):
        pl = App.Placement(App.Vector(*t), App.Rotation(App.Vector(*(r.get("axis") or [0, 0, 1])),
                                                        float(r.get("deg", 0.0))))
        if pivot is not None and abs(float(r.get("deg", 0.0))) > EPS:
            s = _oriented(shapes[pivot[0]], r)
            c = _center(_bbox(s))
            pl.Base = App.Vector(t[0] + pivot[1][0] - c[0],
                                 t[1] + pivot[1][1] - c[1],
                                 t[2] + pivot[1][2] - c[2])
        return pl

    def _pivot_of(nm):
        return (nm, _center(pinfo[nm]["bbox"]))

    # qty>1 实体化：显式 instance_placements={part:[[dx,dy,dz],...]} 才生成实体实例；
    # 未提供时保持旧行为（qty 仅 BOM 计数），并在 manifest 如实标注 bom_only。
    ip_map = payload.get("instance_placements") or None
    instances = None
    qty_realization = "bom_only"
    if ip_map:
        qty_by_part = {}

        def _collect_qty(node):
            for ch in node.get("children") or []:
                if "part" in ch:
                    qty_by_part[ch["part"]] = qty_by_part.get(ch["part"], 0) + int(ch.get("qty", 1))
                else:
                    _collect_qty(ch)

        _collect_qty(tree)
        bad = []
        for nm, qty in qty_by_part.items():
            offs = ip_map.get(nm)
            if qty > 1 and not isinstance(offs, list):
                bad.append({"code": "INSTANCE_PLACEMENTS_INCOMPLETE", "part": nm,
                            "message": "零件 %s 的 qty=%d 但未给 instance_placements 偏移" % (nm, qty)})
            elif offs is not None and len(offs) != qty:
                bad.append({"code": "INSTANCE_PLACEMENTS_COUNT_MISMATCH", "part": nm,
                            "qty": qty, "given": len(offs)})
        for nm in ip_map:
            if nm not in qty_by_part:
                bad.append({"code": "INSTANCE_PLACEMENTS_UNKNOWN_PART", "part": nm})
        if bad:
            res.update(code=bad[0]["code"], errors=bad,
                       text="实例偏移校验失败：%s" % bad[0].get("message", bad[0]["code"]))
            return res
        instances = []
        for nm in names:
            offs = ip_map.get(nm) or [[0.0, 0.0, 0.0]]
            for k, dv in enumerate(offs):
                if not isinstance(dv, (list, tuple)) or len(dv) != 3:
                    res.update(code="INSTANCE_PLACEMENTS_BAD_OFFSET", part=nm, index=k,
                               text="实例偏移必须为三元数组")
                    return res
                instances.append({"key": "%s#%d" % (nm, k + 1), "part": nm,
                                  "placement": [round(placed[nm][i] + float(dv[i]), 4) for i in range(3)],
                                  "offset": [float(x) for x in dv],
                                  "rotation": rotation[nm] if nm in rot_constrained else None})
        qty_realization = "explicit_instances"

    # 3) 装配文档：App::Part 层级 + 零件 Part::Feature（绝对 Placement）
    doc = App.newDocument("asm_" + _name_safe(name))
    part_objs, instance_map = {}, {}
    if instances is None:
        for nm in names:
            obj = doc.addObject("Part::Feature", "P_" + _name_safe(nm))
            obj.Label = nm
            obj.Shape = shapes[nm]
            obj.Placement = _feature_placement(placed[nm], rotation[nm], _pivot_of(nm)) if nm in rot_constrained \
                else App.Placement(App.Vector(*placed[nm]), App.Rotation())
            part_objs[nm] = obj
        root, leaves = build_tree_objects(doc, tree, part_objs)
    else:
        by_part = {}
        for it in instances:
            obj = doc.addObject("Part::Feature", "P_" + _name_safe(it["key"]))
            obj.Label = it["key"]
            obj.Shape = shapes[it["part"]]
            if it["rotation"]:
                obj.Placement = _feature_placement(it["placement"], it["rotation"], _pivot_of(it["part"]))
            else:
                obj.Placement = App.Placement(App.Vector(*it["placement"]), App.Rotation())
            by_part.setdefault(it["part"], []).append((it["key"], obj))
        root, leaves = build_tree_objects(doc, tree, {}, by_part)
    root.Label = tree.get("name") or name
    doc.recompute()
    fcstd = os.path.join(out_dir, name + ".FCStd")
    _safe_out(fcstd, doc.saveAs)
    objects = [{"name": o.Name, "type": o.TypeId, "label": o.Label,
                "parent": (o.getParentGroup().Name if hasattr(o, "getParentGroup") and o.getParentGroup() else None)}
               for o in doc.Objects]
    App.closeDocument(doc.Name)
    expect_feats = len(instances) if instances is not None else len(parts)

    # 4) 重开核对
    reopen = {"ok": False}
    try:
        d2 = App.openDocument(fcstd)
        d2.recompute()
        groups = [o for o in d2.Objects if o.TypeId == "App::Part"]
        feats = [o for o in d2.Objects if o.TypeId == "Part::Feature"]
        reopen = {"ok": len(groups) == (1 + sum(1 for n in _walk_groups(tree))) and len(feats) == expect_feats,
                  "groups": len(groups), "features": len(feats), "objects": len(d2.Objects),
                  "root": groups[0].Label if groups else None}
        App.closeDocument(d2.Name)
    except Exception as e:
        reopen = {"ok": False, "error": repr(e)}

    # 5) 干涉检查（世界坐标；qty>1 实体化时覆盖全部实例对，含同零件不同实例）
    if instances is None:
        items = [{"key": nm, "part": nm, "placement": placed[nm],
                  "rotation": rotation[nm] if nm in rot_constrained else None} for nm in names]
    else:
        items = instances
    placed_shapes = {}
    for it in items:
        placed_shapes[it["key"]] = _placed(shapes[it["part"]], it["placement"],
                                          it["rotation"], _center(pinfo[it["part"]]["bbox"]))
    keys = [it["key"] for it in items]
    pairs, clean = [], True
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = placed_shapes[keys[i]], placed_shapes[keys[j]]
            try:
                inter = a.common(b)
                vol = float(inter.Volume) if not inter.isNull() else 0.0
            except Exception:
                vol = 0.0
            if vol > TOL_MM3:
                pairs.append({"a": keys[i], "b": keys[j], "volume_mm3": round(vol, 3)})
                clean = False
    all_shapes = [placed_shapes[k] for k in keys]
    assembly_bbox = None
    total_vol = 0.0
    if all_shapes:
        comp = Part.makeCompound(all_shapes)
        bb = _bbox(comp)
        assembly_bbox = [round(bb["xmax"] - bb["xmin"], 2), round(bb["ymax"] - bb["ymin"], 2),
                         round(bb["zmax"] - bb["zmin"], 2)]
        cx = (bb["xmin"] + bb["xmax"]) / 2.0
        cy = (bb["ymin"] + bb["ymax"]) / 2.0
        cz = (bb["zmin"] + bb["zmax"]) / 2.0
    else:
        cx = cy = cz = 0.0
    for nm in names:
        total_vol += pinfo[nm]["volume_mm3"]
    realized_vol = sum(float(shapes[it["part"]].Volume) for it in items)

    # 6) 爆炸视图
    ex = {"ok": False}
    spacing = float(explode.get("spacing_mm", 40.0))
    mode = explode.get("mode", "direction")
    direction = explode.get("direction") or [0.0, 0.0, 1.0]
    try:
        doc_e = App.newDocument("asmx_" + _name_safe(name))
        objs_e, svg_items, offsets = [], [], {}
        for idx, it in enumerate(items):
            nm = it["part"]
            t = it["placement"]
            wc = App.Vector(t[0] + (pinfo[nm]["bbox"]["xmin"] + pinfo[nm]["bbox"]["xmax"]) / 2.0,
                            t[1] + (pinfo[nm]["bbox"]["ymin"] + pinfo[nm]["bbox"]["ymax"]) / 2.0,
                            t[2] + (pinfo[nm]["bbox"]["zmin"] + pinfo[nm]["bbox"]["zmax"]) / 2.0)
            if mode == "radial":
                d = App.Vector(wc.x - cx, wc.y - cy, wc.z - cz)
                if d.Length < 1e-6:
                    d = App.Vector(*direction)
                d = d.normalize()
            else:
                d = App.Vector(*direction)
                if d.Length < 1e-6:
                    d = App.Vector(0, 0, 1)
                d = d.normalize()
            k = (idx + 1) if mode == "radial" else idx
            off = App.Vector(d.x * spacing * k, d.y * spacing * k, d.z * spacing * k)
            toff = [t[0] + off.x, t[1] + off.y, t[2] + off.z]
            offsets[it["key"]] = [round(off.x, 3), round(off.y, 3), round(off.z, 3)]
            svg_items.append((it["key"], _placed(shapes[nm], toff, it["rotation"],
                                                _center(pinfo[nm]["bbox"]))))
            o = doc_e.addObject("Part::Feature", "E_" + _name_safe(it["key"]))
            o.Label = it["key"]
            o.Shape = shapes[nm]
            o.Placement = _feature_placement(toff, it["rotation"], _pivot_of(nm)) \
                if it["rotation"] else App.Placement(App.Vector(*toff), App.Rotation())
            objs_e.append(o)
        doc_e.recompute()
        ex_fcstd = os.path.join(out_dir, name + "_exploded.FCStd")
        _safe_out(ex_fcstd, doc_e.saveAs)
        App.closeDocument(doc_e.Name)
        ex_step = os.path.join(out_dir, name + "_exploded.step")
        doc_x = App.openDocument(ex_fcstd)
        Part.export(doc_x.Objects, ex_step)
        App.closeDocument(doc_x.Name)
        ex_svg = os.path.join(out_dir, name + "_exploded_iso.svg")
        svg_ok, svg_err = _exploded_svg(svg_items, ex_svg, "爆炸视图（%s，间距 %.0f mm，%s）" % (name, spacing, mode))
        ex = {"ok": True, "mode": mode, "spacing_mm": spacing, "direction": direction,
              "offsets": offsets, "fcstd": ex_fcstd, "step": ex_step,
              "svg": ex_svg if svg_ok else None, "svg_error": svg_err,
              "step_bytes": os.path.getsize(ex_step) if os.path.isfile(ex_step) else 0}
    except Exception as e:
        ex = {"ok": False, "code": "EXPLODE_FAILED", "error": repr(e),
              "trace": traceback.format_exc()[-800:]}

    rows = _bom_rows(leaves, pinfo)
    bom_tree = {"name": tree.get("name") or name,
                "children": _tree_summary(tree, rows)}
    res.update({
        "ok": True, "status": "ok",
        "fcstd": fcstd, "objects": objects, "reopen": reopen,
        "placement": placed, "rotation": rotation, "rot_constrained": sorted(rot_constrained),
        "dof_analysis": sol["dof_analysis"], "qty_realization": qty_realization,
        "instances": items if instances is not None else None,
        "solve": {"trace": sol["trace"], "concentric_verify": sol.get("concentric_verify") or [],
                  "advanced_verify": sol.get("advanced_verify") or [],
                  "kinematic_solver": (sol.get("dof_analysis") or {}).get("rotation_solver"),
                  "subassemblies": sorted(sub_defs)},
        "concentric_verify": sol.get("concentric_verify") or [],
        "advanced_verify": sol.get("advanced_verify") or [],
        "subassemblies": [{"name": s, "members": sub_local[s]["members"],
                           "mates": len((sub_defs[s].get("mates") or [])),
                           "placed": {n: [round(float(x), 4) for x in sub_local[s]["solve"]["placed"][n]]
                                      for n in sub_local[s]["members"]},
                           "rotation": {n: sub_local[s]["solve"]["rotation"][n]
                                        for n in sub_local[s]["members"]
                                        if n in set(sub_local[s]["solve"]["rot_constrained"])}}
                          for s in sub_defs],
        "placed_shapes": {nm: pinfo[nm]["bbox_size_mm"] for nm in names},
        "interference": {"checked": True, "tolerance_mm3": TOL_MM3, "intersecting_pairs": len(pairs),
                         "pairs": pairs, "clean": clean},
        "bom_rows": rows, "bom_tree": bom_tree,
        "totals": {"unique_parts": len(names), "instances": sum(r["qty"] for r in rows),
                   "realized_physical_instances": len(items), "qty_realization": qty_realization,
                   "volume_mm3": round(total_vol, 3), "realized_volume_mm3": round(realized_vol, 3),
                   "mass_kg": round(sum(r["mass_kg_subtotal"] for r in rows), 4),
                   "mass_note": "按 Q235B 密度 7.85e-6 kg/mm³ 占位估算，投产前须按实际材料确认"},
        "assembly_bbox_mm": assembly_bbox, "exploded": ex,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "freeCAD_version": ".".join(App.Version()[:3]),
    })
    return res


def _walk_groups(node):
    for ch in node.get("children") or []:
        if "part" not in ch:
            yield ch.get("name") or "Assembly"
            for g in _walk_groups(ch):
                yield g


def _tree_summary(node, rows):
    out = []
    for ch in node.get("children") or []:
        if "part" in ch:
            out.append({"part": ch["part"], "qty": int(ch.get("qty", 1)),
                        "kind": "leaf"})
        else:
            out.append({"name": ch.get("name") or "Group", "kind": "subassembly",
                        "children": _tree_summary(ch, rows)})
    return out


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        payload = json.load(f)
    try:
        r = build(payload)
    except Exception as e:
        r = {"ok": False, "code": "ASSEMBLY_FC_FAILED", "text": repr(e),
             "trace": traceback.format_exc()[-2500:]}
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
