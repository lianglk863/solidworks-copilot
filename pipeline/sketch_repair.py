# -*- coding: utf-8 -*-
"""V3.18 草图轮廓修复（仅当内核构造失败时启用；确定性、可审计）。

背景：CAD-Recode v1.5 真实输出里存在两类「几何退化」：
  1) 共线三点圆弧（模型用 arc 画直线）→ GC_MakeArcOfCircle 构造失败；
  2) 轮廓自交/折返（模型输出抖动折线，长边回扫切过缺口）→ Face 无效。
本模块只在 `sketch_kernel.make_face` 第一次构造失败后被调用，做保底修复：
  - 零长边丢弃、重复点/退化弧退化、共线弧退化为直线；
  - 连续共线同向线段合并、尖刺折返（A→B→A）删除；
  - 自交：弧按弓高 ≤ 0.05 mm 离散为折线，用 shapely 做平面化（make_valid），
    取面积最大的有效多边形（丢掉的碎片面积记录在案），外环+内孔还原为轮廓。
所有动作写入 actions 列表，调用方负责把它透传到翻译结果（repaired/sketch_repairs）。
不做任何猜测性填充；修不了就返回 changed=False，让原始错误照常抛出。
"""
import math

EPS = 1e-6          # 点重合/零长判定（mm）
COL_TOL = 1e-3      # 共线判定：中点到弦的垂距（mm）
ARC_CHORD_TOL = 0.05  # 弧离散为折线的最大弓高（mm）
MAX_PASSES = 16


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _arc_circle(a, m, b):
    """三点定圆 → (center, r)；近乎共线返回 None。"""
    ax, ay = a
    bx, by = m
    cx, cy = b
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay)
          + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx)
          + (cx * cx + cy * cy) * (bx - ax)) / d
    return (ux, uy), math.hypot(ax - ux, ay - uy)


def _arc_points(a, m, b):
    """沿 a→m→b 方向离散弧：返回不含起点的中间点与终点列表。"""
    circ = _arc_circle(a, m, b)
    if circ is None:
        return [list(b)]
    (ux, uy), r = circ
    if r < EPS:
        return [list(b)]
    a0 = math.atan2(a[1] - uy, a[0] - ux)
    am = math.atan2(m[1] - uy, m[0] - ux)
    a1 = math.atan2(b[1] - uy, b[0] - ux)

    def norm(t):
        while t <= -math.pi:
            t += 2 * math.pi
        while t > math.pi:
            t -= 2 * math.pi
        return t
    dm = norm(am - a0)
    d1 = norm(a1 - a0)
    # 方向：中间点与终点同侧 → 正扫；否则按穿过中间点的那段扫
    if dm > 0 and 0 < d1 < dm:
        sweep = d1
    elif dm < 0 and dm < d1 < 0:
        sweep = d1
    elif dm > 0:
        sweep = d1 + 2 * math.pi if d1 < dm else d1
    else:
        sweep = d1 - 2 * math.pi if d1 > dm else d1
    # 弓高约束：r(1-cos(θ/2)) ≤ tol
    ratio = 1.0 - ARC_CHORD_TOL / r
    theta = 2.0 * math.acos(ratio) if ratio > -1.0 else math.pi
    theta = max(1e-3, min(theta, math.pi / 4.0))
    n = max(2, int(math.ceil(abs(sweep) / theta)))
    n = min(n, 200)
    out = []
    for i in range(1, n + 1):
        t = a0 + sweep * i / n
        out.append([ux + r * math.cos(t), uy + r * math.sin(t)])
    out[-1] = list(b)
    return out


def _discretize(edges):
    """闭合轮廓边链 → 折线点列（首尾不重复）。"""
    pts = []
    for i, e in enumerate(edges):
        if i == 0:
            pts.append(list(e["a"]))
        if e["type"] == "line":
            pts.append(list(e["b"]))
        elif e["type"] == "arc3":
            pts.extend(_arc_points(e["a"], e["m"], e["b"]))
        else:
            return None
    if len(pts) > 1 and _d(pts[0], pts[-1]) < EPS:
        pts.pop()
    # 去掉离散产生的相邻重复点
    out = [pts[0]]
    for p in pts[1:]:
        if _d(p, out[-1]) > EPS:
            out.append(p)
    return out


def _preclean_one(edges):
    """单条轮廓的纯几何清理：退化弧/共线弧 → 直线、零长边、共线合并、折返尖刺。"""
    acts = []
    es = list(edges)
    # --- 第 1 遍：弧退化 ---
    fixed = []
    for e in es:
        if e["type"] == "line":
            if _d(e["a"], e["b"]) < EPS:
                acts.append("zero_line_dropped")
                continue
            fixed.append(e)
        elif e["type"] == "arc3":
            a, m, b = e["a"], e["m"], e["b"]
            if _d(a, b) < EPS and _d(a, m) < EPS:
                acts.append("degenerate_arc_dropped")
                continue
            if _d(a, m) < EPS or _d(m, b) < EPS or _d(a, b) < EPS:
                if _d(a, b) < EPS:
                    acts.append("degenerate_arc_dropped")
                    continue
                fixed.append({"type": "line", "a": list(a), "b": list(b)})
                acts.append("degenerate_arc_to_line")
                continue
            ab = _d(a, b)
            h = abs(_cross(a, b, m)) / (ab or 1.0)
            if h < COL_TOL:
                t = _dot(_sub(m, a), _sub(b, a)) / (ab * ab)
                if -1e-6 <= t <= 1.0 + 1e-6:
                    fixed.append({"type": "line", "a": list(a), "b": list(b)})
                    acts.append("collinear_arc_to_line")
                else:
                    fixed.append({"type": "line", "a": list(a), "b": list(m)})
                    fixed.append({"type": "line", "a": list(m), "b": list(b)})
                    acts.append("collinear_arc_split_to_lines")
            else:
                fixed.append(e)
        else:
            fixed.append(e)
    es = fixed
    # --- 第 2 遍：相邻线段合并/去尖刺（含环尾-环头相接），迭代至稳定 ---
    def merge_pair(e1, e2):
        """返回 None=不合并；[rel...] 或 [] = 合并结果（列表可能为空/一条/两条）。"""
        if e1.get("type") != "line" or e2.get("type") != "line":
            return None
        a, b, c, d = e1["a"], e1["b"], e2["a"], e2["b"]
        if _d(b, c) > 1e-3:
            return None
        # 尖刺/原路折返：c(=b)→a
        if _d(d, a) < EPS:
            return []
        u = _sub(b, a)
        v = _sub(d, b)
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < EPS or lv < EPS:
            return None
        cr = abs(u[0] * v[1] - u[1] * v[0]) / (lu * lv)
        if cr >= 1e-6:
            return None
        if _dot(u, v) > 0:
            return ([{"type": "line", "a": list(a), "b": list(d)}], "collinear_merge")
        # 反向：部分折返，净线段 a→d
        return ([{"type": "line", "a": list(a), "b": list(d)}], "backtrack_merged")

    for _ in range(MAX_PASSES):
        if len(es) < 2:
            break
        changed = False
        # 环尾 + 环头 优先合并（保持闭合顺序）
        m = merge_pair(es[-1], es[0])
        if m is not None:
            rep, act = m
            es = rep + es[1:-1]
            acts.append(act)
            changed = True
            continue
        out = []
        i = 0
        n = len(es)
        while i < n:
            if i + 1 < n:
                m = merge_pair(es[i], es[i + 1])
                if m is not None:
                    rep, act = m
                    out.extend(rep)
                    acts.append(act)
                    changed = True
                    i += 2
                    continue
            out.append(es[i])
            i += 1
        es = out
        if not changed:
            break
    # 兜底：去掉残余零长边
    es = [e for e in es if not (e["type"] == "line" and _d(e["a"], e["b"]) < EPS)]
    return es, acts


def _line_loop(pts):
    n = len(pts)
    return [{"type": "line", "a": list(pts[i]), "b": list(pts[(i + 1) % n])} for i in range(n)]


def _resolve_self_intersection(edges):
    """自交轮廓 → shapely 平面化 → 最大有效多边形（含孔）。无需修复返回 None。"""
    try:
        from shapely.geometry import Polygon
        from shapely.validation import make_valid
    except ImportError:
        return None
    pts = _discretize(edges)
    if not pts or len(pts) < 4:
        return None
    poly = Polygon(pts)
    if poly.is_valid and poly.area > 1e-6:
        return None
    if poly.area < 1e-6:
        return None
    mv = make_valid(poly)
    polys = []

    def collect(g):
        if g.geom_type == "Polygon":
            if not g.is_empty and g.area > 0:
                polys.append(g)
        elif hasattr(g, "geoms"):
            for h in g.geoms:
                collect(h)
    collect(mv)
    if not polys:
        return None
    polys.sort(key=lambda g: g.area, reverse=True)
    best = polys[0]
    if best.area < 1e-6:
        return None
    dropped = sum(g.area for g in polys[1:])
    out = []
    ext = list(best.exterior.coords)[:-1]
    if len(ext) >= 3:
        out.append({"edges": _line_loop(ext)})
    holes = []
    for ring in best.interiors:
        rp = list(ring.coords)[:-1]
        if len(rp) >= 3:
            holes.append({"edges": _line_loop(rp)})
    out.extend(holes)
    act = ("self_intersection_resolved(parts=%d,kept_area=%.2f,dropped_area=%.2f,holes=%d)"
           % (len(polys), best.area, dropped, len(holes)))
    return out, [act]


def _polygon_of_loop(edges):
    """单条轮廓 → shapely Polygon（弧离散/圆 buffer）。不可转换返回 None。"""
    try:
        from shapely.geometry import Point, Polygon
    except ImportError:
        return None
    if len(edges) == 1 and edges[0].get("type") == "circle":
        c, r = edges[0]["center"], float(edges[0]["radius"])
        if r < EPS:
            return None
        return Point(c[0], c[1]).buffer(r, quad_segs=32)
    pts = _discretize(edges)
    if not pts or len(pts) < 3:
        return None
    try:
        return Polygon(pts)
    except Exception:  # noqa: BLE001
        return None


def _resolve_region(loops):
    """外环+孔组合（带洞面域）无效时的平面化修复：整体 make_valid → 最大多边形。"""
    try:
        from shapely.geometry import Polygon
        from shapely.validation import make_valid
    except ImportError:
        return None
    if len(loops) < 2:
        return None
    polys = []
    for lp in loops:
        p = _polygon_of_loop(lp["edges"])
        if p is None or p.geom_type != "Polygon":
            return None
        polys.append(p)
    outer = polys[0]
    holes = [list(h.exterior.coords) for h in polys[1:]]
    try:
        reg = Polygon(list(outer.exterior.coords), holes)
    except Exception:  # noqa: BLE001
        return None
    if reg.is_valid and reg.area > 1e-6:
        return None
    if reg.area < 1e-6:
        return None
    mv = make_valid(reg)
    parts = []

    def collect(g):
        if g.geom_type == "Polygon":
            if not g.is_empty and g.area > 0:
                parts.append(g)
        elif hasattr(g, "geoms"):
            for h in g.geoms:
                collect(h)
    collect(mv)
    if not parts:
        return None
    parts.sort(key=lambda g: g.area, reverse=True)
    best = parts[0]
    if best.area < 1e-6:
        return None
    dropped = sum(g.area for g in parts[1:])
    out = [{"edges": _line_loop(list(best.exterior.coords)[:-1])}]
    for ring in best.interiors:
        rp = list(ring.coords)[:-1]
        if len(rp) >= 3:
            out.append({"edges": _line_loop(rp)})
    return out, ["hole_region_resolved(parts=%d,kept_area=%.2f,dropped_area=%.2f,holes=%d)"
                 % (len(parts), best.area, dropped, len(best.interiors))]


def repair_loops(loops):
    """loops: [{"edges":[...]}] → {"changed", "loops", "actions"}。纯函数，无全局状态。"""
    actions = []
    changed = False
    out_loops = []
    if not isinstance(loops, list) or not loops:
        return {"changed": False, "loops": loops, "actions": []}
    for lp in loops:
        edges = lp.get("edges") if isinstance(lp, dict) else None
        if not isinstance(edges, list) or not edges:
            out_loops.append(lp)
            continue
        if len(edges) == 1 and edges[0].get("type") == "circle":
            out_loops.append(lp)
            continue
        es, acts1 = _preclean_one(edges)
        if acts1:
            changed = True
            actions.extend(acts1)
        if len(es) == 1 and es[0].get("type") == "circle":
            out_loops.append({"edges": es})
            continue
        if len(es) < 2:
            # 清完不成轮廓：保持清理结果交回，让上层按原逻辑判失败
            out_loops.append({"edges": es})
            continue
        res = _resolve_self_intersection(es)
        if res is not None:
            new_loops, acts2 = res
            changed = True
            actions.extend(acts2)
            out_loops.extend(new_loops)
        else:
            if acts1 or len(es) != len(edges):
                changed = True
            out_loops.append({"edges": es})
    # 带洞面域整体无效（孔触外环/孔自交等）时的平面化兜底
    if len(out_loops) >= 2:
        res = _resolve_region(out_loops)
        if res is not None:
            new_loops, acts3 = res
            changed = True
            actions.extend(acts3)
            out_loops = new_loops
    return {"changed": changed, "loops": out_loops, "actions": actions}
