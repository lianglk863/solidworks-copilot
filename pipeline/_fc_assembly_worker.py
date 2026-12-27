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
    out.sort(key=lambda x: -x["area"])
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


def solve_mates(parts, mates, shapes=None):
    """确定性求解轴对齐平移配合 + 显式角度配合 + 同轴心配合。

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
        if cur is not None:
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
        set_rot_obj(name, App.Rotation(App.Vector(*ax), float(deg)), why)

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
                Rb_new = Q.multiply(Rb)
                try:
                    spin = float(m.get("spin_deg", 0.0) or 0.0)
                except (TypeError, ValueError):
                    errors.append({"code": "MATE_BAD_CONCENTRIC", "mate": mi, "message": "spin_deg 须为数值"})
                    continue
                if abs(spin) > 1e-12:
                    # 绕对齐后的世界轴 Da 自转（键槽/孔位相位）
                    Rb_new = App.Rotation(Da, spin).multiply(Rb_new)
                prev_rot = rot[b] if b in rot_set else None
                if not set_rot_obj(b, Rb_new, "concentric(a=%s)" % a,
                                   {"mate_type": "concentric", "axis_a": A, "axis_b": B,
                                    "offset_mm": off_mm}):
                    continue
                if prev_rot != rot[b]:
                    changed = True
                if b not in conc_owned:
                    conc_owned.add(b)
                    conc_base[b] = base_dict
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
        dof_parts[name] = entry
    if conc_parts and rot_set != set(conc_parts):
        rs = "explicit_angle_plus_concentric"
    elif conc_parts:
        rs = "concentric_only" if not (rot_set - set(conc_parts)) else "explicit_angle_plus_concentric"
    else:
        rs = "explicit_angle_only" if rot_set else "unconstrained"
    dof = {"ok": True,
           "method": "轴对齐平移求解 + 显式 angle/fix(rot) 角度配合 + concentric 同轴心（圆柱轴线对齐）；"
                     "无角度/同轴约束时旋转视为自由（不假定为 0）",
           "rotation_solver": rs,
           "parts": dof_parts,
           "total_free_dof": sum(x["dof"] for x in dof_parts.values()),
           "warning": (None if rot_set else "未提供 angle/fix(rot)/concentric 配合：所有零件绕 X/Y/Z 的旋转自由度未约束，"
                                           "当前 identity 朝向仅是默认初值，不代表装配约束已闭合")}

    # 同轴心结果独立复核：用最终 placement 重算两轴线距离与夹角（按实际几何，不信任求解中间量）
    verify = []
    for mi, m in enumerate(mates or []):
        if not isinstance(m, dict) or m.get("type") != "concentric":
            continue
        a, b = m.get("a"), m.get("b")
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
        verify.append({"mate": mi, "a": a, "b": b,
                       "line_distance_mm": round(perp.Length, 8),
                       "angle_deg": round(ang, 8),
                       "axial_offset_mm": round(dv.dot(Da), 6),
                       "ok": bool(perp.Length < 1e-4 and ang < 1e-4)})
    return {"placed": t, "rotation": rot, "rot_constrained": sorted(rot_set),
            "dof_analysis": dof, "trace": trace, "errors": errors, "floating": floating,
            "concentric_verify": verify}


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

    # 1) 读零件 STEP，记录本地包围盒/体积；有同轴心配合时提取圆柱面轴线候选
    mates_in = payload.get("mates") or []
    need_cyl = any(isinstance(m, dict) and m.get("type") == "concentric" for m in mates_in)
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

    # 2) 配合求解
    sol = solve_mates(list(pinfo.values()), mates_in, shapes=shapes)
    res = {"ok": False, "status": "failed", "out_dir": os.path.abspath(out_dir),
           "name": name, "parts": len(parts), "mates": len(payload.get("mates") or [])}
    if sol["errors"]:
        res.update(code=sol["errors"][0]["code"], errors=sol["errors"], solve=sol,
                   text="配合求解冲突/引用错误：%s" % sol["errors"][0].get("message", sol["errors"][0]))
        return res
    if sol["floating"]:
        res.update(code="ASSEMBLY_UNDER_CONSTRAINED", floating=sol["floating"], solve=sol,
                   text="以下零件未被完全约束（需 fix/mate/coaxial/concentric 给全 xyz）：%s" %
                        ", ".join("%s(%s)" % (f["part"], ",".join(f["missing"])) for f in sol["floating"]))
        return res
    bad_ver = [v for v in (sol.get("concentric_verify") or []) if not v.get("ok")]
    if bad_ver:
        res.update(code="MATE_CONCENTRIC_VERIFY_FAILED", errors=bad_ver, solve=sol,
                   text="同轴心配合求解后复核未过：轴线距离 %s mm / 夹角 %s°，拒绝交付" % (
                       bad_ver[0].get("line_distance_mm"), bad_ver[0].get("angle_deg")))
        return res
    placed = {k: [round(float(x), 4) for x in v] for k, v in sol["placed"].items()}
    rotation = sol["rotation"]
    rot_constrained = set(sol["rot_constrained"])
    names = [p["name"] for p in parts]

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
        "solve": {"trace": sol["trace"], "concentric_verify": sol.get("concentric_verify") or []},
        "concentric_verify": sol.get("concentric_verify") or [],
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
