# -*- coding: utf-8 -*-
"""国标钣金展开：天圆地方（方变圆）1/2 展开成 2 大片连续料。

依据《新编钣金展开计算手册》《汽车车身识图·复杂钣金件的展开》图4-9、
中望/中望CAD机械版「天圆地方」展开：
- 表面 = 4 个等腰三角形平面 + 4 个斜圆锥面（不可展，近似三角线法），交替组成；
- 下口方、上口圆，同心平行，圆周 12 等分（每 1/4 圆 3 等分）；
- 素线实长用三角形法（直角三角形法）求，逐三角刚性摊平；
- 沿两条对称素线切开 → 2 片全等连续展开料（每片 8 个三角形），对焊成整体。
  不做成 4 片独立扇形，也不拆成碎三角。
中性层口径：方 S-t、圆 D-t、高 H；板厚 t。
"""
import math
import os


def _dist3(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _circle_intersections(c1, r1, c2, r2):
    x1, y1 = c1
    x2, y2 = c2
    dx, dy = x2 - x1, y2 - y1
    d = math.hypot(dx, dy)
    if d < 1e-9 or d > r1 + r2 + 1e-6 or d < abs(r1 - r2) - 1e-6:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h = math.sqrt(max(0.0, r1 * r1 - a * a))
    xm = x1 + a * dx / d
    ym = y1 + a * dy / d
    return [(xm + s * h * (-dy / d), ym + s * h * (dx / d)) for s in (1.0, -1.0)]


def _pick(p1, p2, r1, r2, ref):
    """求新顶点：距 p1=r1、距 p2=r2，且与上一三角形第三点 ref 分居共享边两侧。"""
    cands = _circle_intersections(p1, r1, p2, r2)
    if not cands:
        return None
    cr = _cross(p1, p2, ref)
    return max(cands, key=lambda c: -_cross(p1, p2, c) * (1.0 if cr >= 0 else -1.0))


def _mesh3(S_mm, D_mm, H_mm, t_mm, div_q=3):
    """构造天圆地方 3D 中性层三角网。返回顶点字典与 16 个 cyclic 三角形。"""
    a = (S_mm - t_mm) / 2.0   # 方口中性层半边长
    r = (D_mm - t_mm) / 2.0   # 圆口中性层半径
    H = H_mm
    V = {
        "A": (a, a, 0.0), "B": (-a, a, 0.0),
        "C": (-a, -a, 0.0), "D": (a, -a, 0.0),
    }
    N = 4 * div_q
    for k in range(N):
        ang = math.radians(360.0 * k / N)
        V["P%d" % k] = (r * math.cos(ang), r * math.sin(ang), H)
    P = lambda k: "P%d" % (k % N)
    tris = []
    # 依次：平面三角(方边DA,尖P0) + 角A斜锥 + 平面三角(AB,尖Pdiv_q) + ...
    for q in range(4):
        corner = ["A", "B", "C", "D"][q]
        nxt = ["B", "C", "D", "A"][q]
        k0 = q * div_q
        kmid = k0 + div_q
        # 本角点的斜圆锥面：div_q 个三角形
        for j in range(div_q):
            tris.append([corner, P(k0 + j), P(k0 + j + 1)])
        # 连接下一角点的等腰三角形平面（方边 corner->nxt，尖 P(kmid)）
        tris.append([corner, nxt, P(kmid)])
    return V, tris, {"a": a, "r": r, "H": H, "N": N, "div_q": div_q}


def _unfold_strip(tris, V):
    """把线性三角带逐三角刚性摊平到 2D，返回每顶点 2D 坐标与逐三角边长误差。"""
    def d3(u, v):
        return _dist3(V[u], V[v])

    P2 = {}
    t0 = tris[0]
    n0, n1, n2 = t0
    P2[n0] = (0.0, 0.0)
    P2[n1] = (d3(n0, n1), 0.0)
    c = _circle_intersections(P2[n0], d3(n0, n2), P2[n1], d3(n1, n2))
    if not c:
        raise RuntimeError("首三角展开无解")
    P2[n2] = max(c, key=lambda p: p[1])  # 取上方

    prev = t0
    max_err = 0.0
    for tri in tris[1:]:
        shared = list(set(prev) & set(tri))
        if len(shared) != 2:
            raise RuntimeError("三角带不连续: %s vs %s" % (prev, tri))
        new = (set(tri) - set(shared)).pop()
        if new in P2:
            raise RuntimeError("三角带重复顶点 %s（可能自交折叠）" % new)
        s1, s2 = shared[0], shared[1]
        ref = (set(prev) - set(shared)).pop()
        q = _pick(P2[s1], P2[s2], d3(new, s1), d3(new, s2), P2[ref])
        if q is None:
            raise RuntimeError("三角 %s 展开无解" % tri)
        P2[new] = q
        # 校验三边实长
        for u, v in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            max_err = max(max_err, abs(math.dist(P2[u], P2[v]) - d3(u, v)))
        prev = tri
    return P2, max_err


def _boundary(P2, tris):
    """取三角带外轮廓闭合多段线（只出现一次的边）与内部折线（出现两次）。"""
    from collections import Counter
    cnt = Counter()
    for u, v, w in tris:
        for x, y in ((u, v), (v, w), (w, u)):
            cnt[tuple(sorted((x, y)))] += 1
    bedges = [e for e, c in cnt.items() if c == 1]
    fedges = [e for e, c in cnt.items() if c == 2]
    # 链成闭合环
    adj = {}
    for u, v in bedges:
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, []).append(u)
    for k, vs in adj.items():
        if len(vs) != 2:
            raise RuntimeError("外轮廓顶点 %s 度数=%d，非简单闭合环" % (k, len(vs)))
    start = bedges[0][0]
    loop = [start]
    prev = None
    cur = start
    while True:
        nxts = [v for v in adj[cur] if v != prev]
        nxt = nxts[0]
        if nxt == start:
            break
        loop.append(nxt)
        prev, cur = cur, nxt
        if len(loop) > len(bedges) + 2:
            raise RuntimeError("外轮廓成环失败")
    poly = [P2[k] for k in loop]
    form = [[P2[u], P2[v]] for u, v in fedges]
    return poly, form


def _seg_intersect(a, b, c, d):
    def s(p, q, r):
        return _cross(p, q, r)
    d1, d2 = s(a, b, c), s(a, b, d)
    d3, d4 = s(c, d, a), s(c, d, b)
    return ((d1 > 1e-7 and d2 < -1e-7) or (d1 < -1e-7 and d2 > 1e-7)) and \
           ((d3 > 1e-7 and d4 < -1e-7) or (d3 < -1e-7 and d4 > 1e-7))


def _self_intersections(poly):
    n = len(poly)
    hits = 0
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _seg_intersect(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n]):
                hits += 1
    return hits


def build(S_mm=200, D_mm=160, H_mm=300, t_mm=2.0, div_q=3):
    """返回 2 片全等连续展开料 + 校验指标。"""
    V, tris, meta = _mesh3(S_mm, D_mm, H_mm, t_mm, div_q)
    N = meta["N"]
    # 沿 180° 对称的两条素线 A-P0(0°) 与 C-P(2*div_q)(180°) 切成 2 个连续带
    # 每半 2*(div_q+1)=8 个三角形：4 个锥三角 + 4 个平面/半平面三角交替
    cut = 2 * (div_q + 1)
    half1 = tris[:cut]
    half2 = tris[cut:]
    if len(half1) != cut or len(half2) != cut:
        raise RuntimeError("分片数量异常: %d / %d" % (len(half1), len(half2)))
    halves = []
    for idx, strip in enumerate((half1, half2), 1):
        P2, err = _unfold_strip(strip, V)
        poly, form = _boundary(P2, strip)
        hits = _self_intersections(poly)
        xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
        halves.append({
            "index": idx,
            "poly": poly,
            "form": form,
            "P2": P2,
            "tris": strip,
            "max_edge_err_mm": round(err, 9),
            "self_intersections": hits,
            "size_mm": (round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)),
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        })
    return {
        "spec": {"square_mm": S_mm, "diameter_mm": D_mm, "height_mm": H_mm, "thick_mm": t_mm,
                 "neutral_square_mm": S_mm - t_mm, "neutral_dia_mm": D_mm - t_mm,
                 "div_per_quarter": div_q, "circle_divisions": N},
        "halves": halves,
        "all_ok": all(h["self_intersections"] == 0 and h["max_edge_err_mm"] < 1e-5 for h in halves),
        "max_edge_err_mm": max(h["max_edge_err_mm"] for h in halves),
    }


def write_dxf(res, path, gap=60.0):
    """2 大片排样 DXF：CUT 外轮廓 + FORM 折弯素线 + TEXT 说明，单位 mm。"""
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    doc.layers.new("CUT", dxfattribs={"color": 7})
    doc.layers.new("FORM", dxfattribs={"color": 1})
    doc.layers.new("TEXT", dxfattribs={"color": 3})
    m = doc.modelspace()
    cur_x = 0.0
    for h in res["halves"]:
        minx, miny, maxx, maxy = h["bbox"]
        dx, dy = -minx + cur_x, -miny
        poly = [(x + dx, y + dy) for x, y in h["poly"]]
        m.add_lwpolyline(poly, close=True, dxfattribs={"layer": "CUT"})
        for seg in h["form"]:
            m.add_line((seg[0][0] + dx, seg[0][1] + dy),
                       (seg[1][0] + dx, seg[1][1] + dy),
                       dxfattribs={"layer": "FORM"})
        m.add_text("HALF-%d (1/2, x2 mirror)" % h["index"],
                   dxfattribs={"layer": "TEXT", "height": 8,
                               "insert": (cur_x + 4, maxy - miny + 14)})
        cur_x += (maxx - minx) + gap
    sp = res["spec"]
    notes = [
        "TIAN YUAN DI FANG (Square-to-Round) - GB sheet-metal development",
        "Outer: square %dx%d, circle D%d, H%d, t%d, Q235B" %
        (sp["square_mm"], sp["square_mm"], sp["diameter_mm"], sp["height_mm"], sp["thick_mm"]),
        "Neutral layer: square %d, circle D%d | circle %d divisions" %
        (sp["neutral_square_mm"], sp["neutral_dia_mm"], sp["circle_divisions"]),
        "2 IDENTICAL HALVES (1/2 development), CUT=outline FORM=bend/weld line",
        "Add cutting kerf & weld shrinkage per shop practice before batch cutting",
    ]
    maxy = max(h["bbox"][3] - h["bbox"][1] for h in res["halves"])
    for i, line in enumerate(notes):
        m.add_text(line, dxfattribs={"layer": "TEXT", "height": 7,
                                     "insert": (0, -25 - 11 * i)})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.saveas(path)
    return os.path.getsize(path)


if __name__ == "__main__":
    r = build(200, 160, 300, 2, 3)
    print("all_ok", r["all_ok"], "max_edge_err_mm", r["max_edge_err_mm"])
    for h in r["halves"]:
        print("half", h["index"], "size_mm", h["size_mm"],
              "self_intersections", h["self_intersections"],
              "err", h["max_edge_err_mm"], "poly_pts", len(h["poly"]))
