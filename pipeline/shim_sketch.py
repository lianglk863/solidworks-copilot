# -*- coding: utf-8 -*-
"""沙箱垫片用的动态 CadQuery 2.6 Sketch API 子集（仅依赖 OCP + sketch_kernel）。

与 cadquery_sketch_translator 使用同一个 sketch_kernel 编译草图轮廓，
使「翻译支线」与「沙箱支线」在同一份模型源码上几何口径一致（收敛 B/C 矛盾 6）。
未覆盖的构造继续抛 ShimError("CQ_SHIM_UNSUPPORTED:<name>")，不假装成功。
"""
import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

try:
    from . import sketch_kernel
except ImportError:
    import sketch_kernel


class ShimSketch(object):
    """动态 Sketch 链（不执行模型 Python 以外任何动态导入）。"""

    def __init__(self, wp, push=None, face_mode=None, face_sign=1.0, face_ops=None):
        self.wp = wp                       # 宿主 _cq_shim.Workplane
        self.push = tuple(push if push is not None else (0.0, 0.0))
        self.chains = []
        self.cur = []
        self.cur_pt = None
        self.loops = []
        self.face_mode = face_mode
        self.face_sign = float(face_sign)
        self.hole_mode = False
        self.face_ops = list(face_ops or [])  # CadQuery 2.6 Sketch._faces 组合序列

    def add_face_op(self, mode, loops):
        if mode not in ("a", "s", "i", "r"):
            raise RuntimeError("CQ_SHIM_SKETCH_BAD_MODE:" + str(mode))
        self.face_ops.append((mode, loops))

    def _shift(self, uv):
        return [float(uv[0]) + self.push[0], float(uv[1]) + self.push[1]]

    def _add_edge(self, edge):
        if not self.cur and edge.get("type") == "circle":
            self.loops.append({"edges": [edge]})
            return
        a, b = sketch_kernel.edge_endpoints(edge)
        if self.cur and self.cur_pt is not None:
            prev = sketch_kernel.edge_endpoints(self.cur[-1])[1]
            if math.hypot(a[0] - prev[0], a[1] - prev[1]) > 1e-3:
                self.chains.append(self.cur)
                self.cur = []
        self.cur.append(edge)
        self.cur_pt = b

    def segment(self, *args):
        if len(args) == 2:
            a, b = list(args[0]), list(args[1])
        elif len(args) == 1:
            if self.cur_pt is None:
                raise RuntimeError("CQ_SHIM_SKETCH_NO_START")
            a, b = list(self.cur_pt), list(args[0])
        else:
            raise RuntimeError("CQ_SHIM_BAD_ARGS:segment")
        a, b = [float(x) for x in a], [float(x) for x in b]
        self._add_edge({"type": "line", "a": a, "b": b})
        return self

    def arc(self, *args):
        if len(args) == 3:
            a, m, b = [list(args[0]), list(args[1]), list(args[2])]
        elif len(args) == 2:
            if self.cur_pt is None:
                raise RuntimeError("CQ_SHIM_SKETCH_NO_START")
            a, m, b = [list(self.cur_pt), list(args[0]), list(args[1])]
        else:
            raise RuntimeError("CQ_SHIM_BAD_ARGS:arc")
        a, m, b = [[float(x) for x in p] for p in (a, m, b)]
        self._add_edge({"type": "arc3", "a": a, "m": m, "b": b})
        return self

    threePointArc = arc

    def lineTo(self, b):
        if self.cur_pt is None:
            raise RuntimeError("CQ_SHIM_SKETCH_NO_START")
        self._add_edge({"type": "line", "a": list(self.cur_pt), "b": [float(x) for x in b]})
        return self

    def moveTo(self, a):
        if self.cur:
            self.chains.append(self.cur)
            self.cur = []
        self.cur_pt = [float(x) for x in a]
        return self

    def close(self):
        if self.cur:
            first = sketch_kernel.edge_endpoints(self.cur[0])[0]
            last = sketch_kernel.edge_endpoints(self.cur[-1])[1]
            if math.hypot(first[0] - last[0], first[1] - last[1]) > 1e-3:
                self.cur.append({"type": "line", "a": list(last), "b": list(first)})
            self.chains.append(self.cur)
            self.cur = []
            self.cur_pt = None
        return self

    def push(self, pts):
        p = pts[0] if isinstance(pts, (list, tuple)) and pts and isinstance(pts[0], (list, tuple)) else pts
        self.push = (self.push[0] + float(p[0]), self.push[1] + float(p[1]))
        return self

    def reset(self):
        return self

    def face(self, sel, mode=None):
        """CadQuery 2.6 Sketch.face(b, mode)：把另一 Sketch 的 2D 面域并入/减出。"""
        m = "s" if mode == "s" else "a"
        if isinstance(sel, ShimSketch):
            ops, wp = sel.face_ops, sel.wp
        elif hasattr(sel, "_pending_face_ops") and sel._pending_face_ops:
            ops, wp = sel._pending_face_ops, sel
        else:
            raise RuntimeError("CQ_SHIM_SKETCH_FACE_UNSUPPORTED")
        try:
            regions = sketch_kernel.regions_from_ops(ops, wp.plane, wp.origin)
        except sketch_kernel.SketchKernelError as e:
            raise RuntimeError("CQ_SHIM_SKETCH_INVALID:" + e.code + ":" + e.message)
        for rg in regions:
            self.add_face_op(m, rg)
        return self

    def circle(self, radius, mode=None):
        loop = [{"edges": [{"type": "circle", "center": self._shift([0.0, 0.0]),
                            "radius": float(radius)}]}]
        self.loops.extend(loop)
        self.add_face_op("s" if mode == "s" else "a", loop)
        if mode == "s":
            self.hole_mode = True
        return self

    def rect(self, w, h, mode=None):
        c = self._shift([0.0, 0.0])
        w, h = float(w), float(h)
        corners = [[c[0] - w / 2, c[1] - h / 2], [c[0] + w / 2, c[1] - h / 2],
                   [c[0] + w / 2, c[1] + h / 2], [c[0] - w / 2, c[1] + h / 2]]
        loop = [{"edges": [{"type": "line", "a": corners[i], "b": corners[(i + 1) % 4]}
                           for i in range(4)]}]
        self.loops.extend(loop)
        self.add_face_op("s" if mode == "s" else "a", loop)
        if mode == "s":
            self.hole_mode = True
        return self

    def assembled_loops(self):
        chains = list(self.chains)
        if self.cur:
            chains.append(self.cur)
        out = []
        for ch in chains:
            if not ch:
                continue
            first = sketch_kernel.edge_endpoints(ch[0])[0]
            last = sketch_kernel.edge_endpoints(ch[-1])[1]
            if math.hypot(first[0] - last[0], first[1] - last[1]) > 1e-3:
                raise RuntimeError("CQ_SHIM_SKETCH_OPEN:轮廓未闭合")
            out.append({"edges": ch})
        out.extend(self.loops)
        if not out:
            raise RuntimeError("CQ_SHIM_NO_PROFILE")
        return out

    def assemble(self, mode=None):
        loops = self.assembled_loops()
        self.add_face_op("s" if mode == "s" else "a", loops)
        self._assembled = loops
        self.chains, self.cur, self.cur_pt = [], [], None
        return self

    def finalize(self, mode=None):
        if self.face_ops:
            try:
                regions = sketch_kernel.regions_from_ops(self.face_ops,
                                                         self.wp.plane, self.wp.origin)
            except sketch_kernel.SketchKernelError as e:
                raise RuntimeError("CQ_SHIM_SKETCH_INVALID:" + e.code + ":" + e.message)
            loops = regions[0]
        else:
            regions = None
            loops = getattr(self, "_assembled", None) or self.assembled_loops()
        m = mode or self.face_mode or ("s" if self.hole_mode else None)
        # 兼容旧垫片 cutBlind/cutThruAll 的 _pending 通道
        legacy = []
        for lp in loops:
            if len(lp["edges"]) == 1 and lp["edges"][0]["type"] == "circle":
                e = lp["edges"][0]
                legacy.append(("circle", e["radius"], e["center"][0], e["center"][1]))
            elif len(lp["edges"]) == 4 and all(e["type"] == "line" for e in lp["edges"]):
                pts = [e["a"] for e in lp["edges"]]
                w = abs(pts[1][0] - pts[0][0])
                h = abs(pts[2][1] - pts[1][1])
                legacy.append(("rect", w, h, pts[0][0] + w / 2.0, pts[0][1] + h / 2.0))
        wp = self.wp._clone(pending_loops=loops, pending_mode=m,
                            pending_sign=self.face_sign,
                            pending=legacy, sk_off=self.push,
                            pending_regions=regions,
                            pending_face_ops=self.face_ops)
        return wp


def resolve_face_on_shape(shape, sel_loops, plane, origin):
    """用 OCP 在真实实体上唯一定位 .face(sketch) 的平面；返回 (origin3, normal_sign)。"""
    fr = sketch_kernel.frame(plane, origin)
    pts = []
    for lp in sel_loops:
        for ed in lp["edges"]:
            if ed["type"] == "circle":
                c, r = ed["center"], float(ed["radius"])
                pts.extend([[c[0] - r, c[1] - r], [c[0] + r, c[1] + r]])
            else:
                for k in (("a", "b") if ed["type"] == "line" else ("a", "m", "b")):
                    pts.append(ed[k])
    su0, sv0 = min(p[0] for p in pts), min(p[1] for p in pts)
    su1, sv1 = max(p[0] for p in pts), max(p[1] for p in pts)
    tol = max(1.0, 0.01 * max(su1 - su0, sv1 - sv0))
    n = fr[2]
    cands = []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face(ex.Current())
        try:
            surf = BRepAdaptor_Surface(face)
            if surf.GetType() != GeomAbs_Plane:
                ex.Next()
                continue
            pl = surf.Plane()
            fn = pl.Axis().Direction()
            orient = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
            dot = orient * (fn.X() * n[0] + fn.Y() * n[1] + fn.Z() * n[2])
            if abs(abs(dot) - 1.0) > 1e-4:
                ex.Next()
                continue
            us, vs = [], []
            vx = TopExp_Explorer(face, TopAbs_VERTEX)
            while vx.More():
                p = BRep_Tool.Pnt_s(TopoDS.Vertex(vx.Current()))
                dx, dy, dz = p.X() - origin[0], p.Y() - origin[1], p.Z() - origin[2]
                us.append(dx * fr[0][0] + dy * fr[0][1] + dz * fr[0][2])
                vs.append(dx * fr[1][0] + dy * fr[1][1] + dz * fr[1][2])
                vx.Next()
            if us and (abs(min(us) - su0) <= tol and abs(max(us) - su1) <= tol
                       and abs(min(vs) - sv0) <= tol and abs(max(vs) - sv1) <= tol):
                p0 = pl.Location()
                dd = ((origin[0] - p0.X()) * n[0] + (origin[1] - p0.Y()) * n[1]
                      + (origin[2] - p0.Z()) * n[2])
                cands.append(((origin[0] - dd * n[0], origin[1] - dd * n[1],
                               origin[2] - dd * n[2]), 1.0 if dot > 0 else -1.0, abs(dd)))
        except Exception:
            pass
        ex.Next()
    exact = [c for c in cands if c[2] <= tol]
    if exact:
        cands = exact
    if len(cands) != 1:
        raise RuntimeError("CQ_SHIM_FACE_UNRESOLVED:候选 %d" % len(cands))
    return cands[0][0], cands[0][1]
