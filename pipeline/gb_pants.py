# -*- coding: utf-8 -*-
"""国标裤形三通（方口进、两个斜张圆口出，Y字分叉）展开。

依据《新编钣金展开计算手册》图7-28/7-29「方口裤形三通管」、图4-10「裤形三通管展开图」
及《汽车车身识图·复杂钣金件的展开》三角形法：
- 沿 x=0 对称面分左右两半，共享分叉脊（相贯结合线），拼缝严格为 0；
- 每半 = 连接「半方口 U 形 + 分叉脊」闭合环 与「一个斜张圆口」的过渡曲面；
- 用三角形法（素线实长）逐三角刚性摊平 → 每半 1 大块连续闭合展开料，
  左右镜像全等，共 2 大块（不做成碎三角拼焊）。
中性层口径：方 S-t、圆 D-t、板厚 t；板厚处理按里皮/中性层在说明中标注。
"""
import math
import os
from gb_flat import _unfold_strip, _boundary, _self_intersections, _dist3


def _sample_polyline(pts, count):
    """按弧长在折线 pts 上均匀取 count 个点（含首尾）。"""
    cum = [0.0]
    for p, q in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.dist(p, q))
    total = cum[-1]
    out = []
    k = 0
    for i in range(count):
        target = total * i / float(count - 1)
        while k < len(cum) - 2 and cum[k + 1] < target:
            k += 1
        seg = cum[k + 1] - cum[k]
        u = 0.0 if seg < 1e-12 else (target - cum[k]) / seg
        p, q = pts[k], pts[k + 1]
        out.append(tuple(p[j] + (q[j] - p[j]) * u for j in range(3)))
    return out


def _outer_ring(a, zs, n_ridge, n_u):
    """右半壳外环（闭合，逆时针）：分叉脊(前->后经鞍点) + 半方口U形(后->前)。
    返回 N=n_ridge+n_u-1 个不重复点（首尾不重复）。"""
    # 分叉脊：x=0 平面，y 从 -a 到 +a，z=zs*(1-(y/a)^2)
    ridge = []
    for i in range(n_ridge):
        y = -a + 2 * a * i / float(n_ridge - 1)
        z = zs * max(0.0, 1.0 - (y / a) ** 2)
        ridge.append((0.0, y, z))
    # 半方口 U 形：从 (0,a,0) 经 (a,a,0),(a,-a,0) 到 (0,-a,0)
    u_poly = [(0.0, a, 0.0), (a, a, 0.0), (a, -a, 0.0), (0.0, -a, 0.0)]
    us = _sample_polyline(u_poly, n_u)
    # 拼接：ridge 末点=(0,a,0) 与 us 首点重合，去掉重复；us 末点=(0,-a,0) 与 ridge 首点重合，去掉
    ring = ridge + us[1:-1]
    return ring


def _inner_ring(cx, cz, beta_deg, r, n):
    """右圆口整圆（闭合，n 个不重复点），圆平面向 +x 外张 beta 度。"""
    beta = math.radians(beta_deg)
    u = (math.cos(beta), 0.0, -math.sin(beta))  # 圆平面内 xz 方向
    v = (0.0, 1.0, 0.0)
    c = (cx, 0.0, cz)
    return [tuple(c[j] + r * (math.cos(2 * math.pi * k / n) * u[j] +
                              math.sin(2 * math.pi * k / n) * v[j]) for j in range(3))
            for k in range(n)]


def _strip_tris(outer, inner, offset):
    """把两闭合环按相位 offset 对应，沿素线0剪开，连成 2N 三角的标准带。
    位置名 O0..ON / I0..IN 全唯一（O0=ON、I0=IN 为剪开缝两侧），每步仅引入 1 新顶点。
    """
    N = len(outer)
    V = {}
    for i in range(N + 1):
        V["O%d" % i] = outer[i % N]
        V["I%d" % i] = inner[(i + offset) % N]
    tris = []
    for i in range(N):
        tris.append(["O%d" % i, "O%d" % (i + 1), "I%d" % i])
        tris.append(["O%d" % (i + 1), "I%d" % (i + 1), "I%d" % i])
    return tris, V


def build(S_mm=200, D_mm=160, H_mm=300, t_mm=2.0,
          zs=180.0, cx=110.0, cz=265.0, beta=25.0,
          n_ridge=9, n_u=13, n_circle=20):
    """构造并展开右半壳；左半镜像全等。自动搜索圆口相位对齐，使展开无自交且素线最短。"""
    a = (S_mm - t_mm) / 2.0
    r = (D_mm - t_mm) / 2.0
    outer = _outer_ring(a, zs, n_ridge, n_u)   # 长度 N_o = n_ridge + n_u - 2
    N = len(outer)
    inner = _inner_ring(cx, cz, beta, r, N)

    best = None
    for rev in (False, True):
        inn = list(reversed(inner)) if rev else inner
        for offset in range(N):
            tris, V = _strip_tris(outer, inn, offset)
            # 名字唯一性检查：连续带要求除闭合首尾外不重复引入同名新点
            # _strip_tris 中两环点名不同前缀，故无同名冲突
            try:
                P2, err = _unfold_strip(tris, V)
                poly, form = _boundary(P2, tris)
                hits = _self_intersections(poly)
            except Exception:
                continue
            if hits != 0 or err > 1e-5:
                continue
            # 素线总长（外环点->对应内环点）
            tl = sum(_dist3(outer[i], inn[(i + offset) % N]) for i in range(N))
            xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            score = tl + 0.05 * (w + h)
            if best is None or score < best["score"]:
                best = {"score": score, "P2": P2, "poly": poly, "form": form,
                        "tris": tris, "V": V, "err": err, "offset": offset,
                        "rev": rev, "seam_total_mm": round(tl, 2),
                        "size_mm": (round(w, 2), round(h, 2)),
                        "bbox": (min(xs), min(ys), max(xs), max(ys))}
    if best is None:
        raise RuntimeError("未找到无自交的展开相位，需调整裤衩几何参数")
    return {
        "spec": {"square_mm": S_mm, "diameter_mm": D_mm, "height_mm": H_mm,
                 "thick_mm": t_mm, "neutral_square_mm": S_mm - t_mm,
                 "neutral_dia_mm": D_mm - t_mm, "ridge_top_z_mm": zs,
                 "circle_center_x_mm": cx, "circle_center_z_mm": cz,
                 "flare_deg": beta, "outer_ring_pts": N},
        "half": best,
        "all_ok": best["err"] < 1e-5,
    }


def write_dxf(res, path, gap=60.0):
    """2 大块连续展开料排样 DXF：CUT 闭合轮廓 + FORM 素线折弯线 + TEXT 说明。"""
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    doc.layers.new("CUT", dxfattribs={"color": 7})
    doc.layers.new("FORM", dxfattribs={"color": 1})
    doc.layers.new("TEXT", dxfattribs={"color": 3})
    m = doc.modelspace()
    h = res["half"]
    minx, miny, maxx, maxy = h["bbox"]
    w, ht = maxx - minx, maxy - miny
    for idx in (1, 2):
        dx = (idx - 1) * (w + gap) - minx
        dy = -miny
        poly = [(x + dx, y + dy) for x, y in h["poly"]]
        m.add_lwpolyline(poly, close=True, dxfattribs={"layer": "CUT"})
        for seg in h["form"]:
            m.add_line((seg[0][0] + dx, seg[0][1] + dy),
                       (seg[1][0] + dx, seg[1][1] + dy),
                       dxfattribs={"layer": "FORM"})
        m.add_text("HALF-%d (1/2, mirror)" % idx,
                   dxfattribs={"layer": "TEXT", "height": 8,
                               "insert": ((idx - 1) * (w + gap) + 4, ht + 14)})
    sp = res["spec"]
    notes = [
        "PANTING TEE (Square->Twin Round, Y-branch) - GB triangulation development",
        "Outer: square %dx%d -> 2x circle D%d, H%d, t%d, Q235B" %
        (sp["square_mm"], sp["square_mm"], sp["diameter_mm"], sp["height_mm"], sp["thick_mm"]),
        "Neutral: square %d / circle D%d | ridge top z=%d | flare=%d deg" %
        (sp["neutral_square_mm"], sp["neutral_dia_mm"], sp["ridge_top_z_mm"], sp["flare_deg"]),
        "2 IDENTICAL HALVES (mirror), share the ridge seam; CUT=outline FORM=bend/weld line",
        "Add cutting kerf & weld shrinkage per shop practice before batch cutting",
    ]
    for i, line in enumerate(notes):
        m.add_text(line, dxfattribs={"layer": "TEXT", "height": 7,
                                     "insert": (0, -25 - 11 * i)})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.saveas(path)
    return os.path.getsize(path)


if __name__ == "__main__":
    r = build()
    print("all_ok", r["all_ok"], "half_size_mm", r["half"]["size_mm"],
          "offset", r["half"]["offset"], "rev", r["half"]["rev"],
          "err", r["half"]["err"], "seam_total_mm", r["half"]["seam_total_mm"])
