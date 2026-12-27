# -*- coding: utf-8 -*-
"""FreeCAD 无头侧：多零件装配层级（V3.10）。

输入 payload：
  parts: [{name, step, qty?, material?}]           已由宿主编译/准备好的零件 STEP
  mates: [{type:"fix"|"mate"|"coaxial", ...}]      配合约束（轴对齐，确定性求解）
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


def solve_mates(parts, mates):
    """确定性求解轴对齐平移配合 + 显式角度配合。返回 {placed, rotation, rot_constrained, dof_analysis, trace, errors}。"""
    t = {p["name"]: [None, None, None] for p in parts}
    local = {p["name"]: p["bbox"] for p in parts}
    rot = {p["name"]: {"axis": [0.0, 0.0, 1.0], "deg": 0.0} for p in parts}
    rot_set = set()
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

    def set_rot(name, axis, deg, why):
        ax = _norm_axis(axis)
        if ax is None:
            errors.append({"code": "MATE_BAD_AXIS", "part": name, "mate": why,
                           "message": "旋转轴须为 X/Y/Z 或三元非零向量"})
            return
        cur = rot[name] if name in rot_set else None
        if cur is not None and (max(abs(cur["axis"][i] - ax[i]) for i in range(3)) > 1e-5
                                or abs(cur["deg"] - deg) > 1e-5):
            errors.append({"code": "MATE_CONFLICT", "part": name, "axis": "rotation",
                           "existing": cur, "new": {"axis": ax, "deg": deg}, "mate": why,
                           "message": "零件 %s 的旋转被两个配合给出不同值" % name})
            return
        rot[name] = {"axis": ax, "deg": deg}
        rot_set.add(name)
        trace.append({"part": name, "axis": "rotation", "deg": round(deg, 4),
                      "vector": ax, "by": why})

    def done(name):
        return all(v is not None for v in t[name])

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
        dof_parts[name] = {"free_translation_axes": free_t, "free_rotation_axes": free_r,
                           "dof": len(free_t) + len(free_r),
                           "rotation_constrained": name in rot_set,
                           "rotation": rot[name] if name in rot_set else None}
    dof = {"ok": True,
           "method": "轴对齐平移求解 + 显式 angle/fix(rot) 角度配合；无角度配合时旋转视为自由（不假定为 0）",
           "rotation_solver": "explicit_angle_only" if rot_set else "unconstrained",
           "parts": dof_parts,
           "total_free_dof": sum(x["dof"] for x in dof_parts.values()),
           "warning": (None if rot_set else "未提供 angle/fix(rot) 配合：所有零件绕 X/Y/Z 的旋转自由度未约束，"
                                           "当前 identity 朝向仅是默认初值，不代表装配约束已闭合")}
    return {"placed": t, "rotation": rot, "rot_constrained": sorted(rot_set),
            "dof_analysis": dof, "trace": trace, "errors": errors, "floating": floating}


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

    # 1) 读零件 STEP，记录本地包围盒/体积
    shapes, pinfo = {}, {}
    for p in parts:
        s = _read_step(p["step"])
        bb = _bbox(s)
        shapes[p["name"]] = s
        pinfo[p["name"]] = dict(p)
        pinfo[p["name"]].update({
            "bbox": bb, "volume_mm3": round(float(s.Volume), 3),
            "bbox_size_mm": [round(bb["xmax"] - bb["xmin"], 2), round(bb["ymax"] - bb["ymin"], 2),
                             round(bb["zmax"] - bb["zmin"], 2)]})

    # 2) 配合求解
    sol = solve_mates(list(pinfo.values()), payload.get("mates") or [])
    res = {"ok": False, "status": "failed", "out_dir": os.path.abspath(out_dir),
           "name": name, "parts": len(parts), "mates": len(payload.get("mates") or [])}
    if sol["errors"]:
        res.update(code=sol["errors"][0]["code"], errors=sol["errors"], solve=sol,
                   text="配合求解冲突/引用错误：%s" % sol["errors"][0].get("message", sol["errors"][0]))
        return res
    if sol["floating"]:
        res.update(code="ASSEMBLY_UNDER_CONSTRAINED", floating=sol["floating"], solve=sol,
                   text="以下零件未被完全约束（需 fix/mate/coaxial 给全 xyz）：%s" %
                        ", ".join("%s(%s)" % (f["part"], ",".join(f["missing"])) for f in sol["floating"]))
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
        "solve": {"trace": sol["trace"]},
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
