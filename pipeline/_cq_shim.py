# -*- coding: utf-8 -*-
"""CadQuery API 子集 → OCP 8.x 直连垫片（V3.10，仅隔离沙箱 worker 内使用）。

本机 CadQuery 与 OCP 8.0.1 不兼容（TColgp_HArray1OfPnt 缺失），沙箱无法 import 真
CadQuery；此垫片用当前可用的 OCP 直接实现 CAD-Recode 输出最常见的 Workplane 子集：
  box / cylinder / sphere / circle / rect / extrude / cutBlind / cutThruAll /
  cut / union / add / faces(">Z"|"<Z") / workplane(offset) / translate / val
未实现的（fillet / chamfer / holes / 任意角度旋转 / 非 XY 工作平面 / 草图约束）
一律抛 ShimError("CQ_SHIM_UNSUPPORTED:<name>")，不假装成功。
"""
import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from types import SimpleNamespace


class ShimError(Exception):
    def __init__(self, code, message=""):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


class Vector(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        if isinstance(x, (tuple, list)):
            x, y, z = x[0], x[1], x[2]
        self.x, self.y, self.z = float(x), float(y), float(z)

    def toTuple(self):
        return (self.x, self.y, self.z)

    def __add__(self, o):
        return Vector(self.x + o.x, self.y + o.y, self.z + o.z)

    def __iter__(self):
        return iter(self.toTuple())


def _as_vec(v):
    if isinstance(v, Vector):
        return v.toTuple()
    if isinstance(v, (tuple, list)) and len(v) == 3:
        return float(v[0]), float(v[1]), float(v[2])
    raise ShimError("CQ_SHIM_BAD_VECTOR", repr(v)[:80])


def _bbox(shape):
    b = Bnd_Box()
    BRepBndLib.Add_s(shape, b)
    if b.IsVoid():
        return None
    lo, hi = b.CornerMin(), b.CornerMax()
    return (lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z())


def _fuse(a, b):
    if a is None:
        return b
    if b is None:
        return a
    op = BRepAlgoAPI_Fuse(a, b)
    op.Build()
    if not op.IsDone():
        raise ShimError("CQ_SHIM_BOOL_FAILED", "fuse 失败")
    return op.Shape()


def _cut(a, b):
    if a is None:
        raise ShimError("CQ_SHIM_NO_BASE", "cut 之前没有实体")
    if b is None:
        raise ShimError("CQ_SHIM_NO_TOOL", "cut 工具为空")
    op = BRepAlgoAPI_Cut(a, b)
    op.Build()
    if not op.IsDone():
        raise ShimError("CQ_SHIM_BOOL_FAILED", "cut 失败")
    return op.Shape()


def _translate(shape, v):
    dx, dy, dz = v
    if dx == 0.0 and dy == 0.0 and dz == 0.0:
        return shape
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(dx, dy, dz))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def _solids(shape):
    n = 0
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        n += 1
        ex.Next()
    return n


_KEEP = object()


def _combine(trace, ops):
    """trace/ops: list|None；任一方不可表达（None）则结果为 None（fail-closed）。"""
    if trace is None or ops is None:
        return None
    return list(trace) + list(ops)


class Workplane(object):
    def __init__(self, plane="XY", origin=(0.0, 0.0, 0.0), obj=None, _shape=None,
                 _pending=None, _sk_off=(0.0, 0.0), _sel=None, _trace=_KEEP):
        if plane not in ("XY", "xy", None):
            raise ShimError("CQ_SHIM_UNSUPPORTED:plane_%s" % plane, "仅支持 XY 工作平面")
        self.plane = "XY"
        self.origin = _as_vec(origin)
        self._shape = _shape
        self._pending = list(_pending or [])
        self._sk_off = tuple(_sk_off)
        self._sel = _sel
        # V3.11 结构追踪：list= 该实体的 CSG 图元序列（可重建 cadcmd/1）；None= 不可表达
        self.trace = [] if _trace is _KEEP else _trace

    # ---- 内部 ----
    def _clone(self, shape=None, pending=None, sk_off=None, sel=None, origin=None,
               trace=_KEEP):
        if trace is _KEEP:
            trace = None if self.trace is None else list(self.trace)
        return Workplane("XY", origin or self.origin,
                         _shape=self._shape if shape is None else shape,
                         _pending=self._pending if pending is None else pending,
                         _sk_off=self._sk_off if sk_off is None else sk_off,
                         _sel=self._sel if sel is None else sel,
                         _trace=trace)

    def _add_tool(self, tool):
        self._shape = _fuse(self._shape, tool)

    def _profile_items(self, dz_from, dz_to):
        """把当前草图轮廓 → [(kind, dims, center)]；几何与结构追踪共用同一套坐标。"""
        if not self._pending:
            raise ShimError("CQ_SHIM_NO_PROFILE", "extrude/cut 之前没有 circle/rect")
        ox, oy, oz = self.origin
        cx, cy = self._sk_off
        z0, z1 = min(oz + dz_from, oz + dz_to), max(oz + dz_from, oz + dz_to)
        h = z1 - z0
        if h <= 0:
            raise ShimError("CQ_SHIM_BAD_DISTANCE", "拉伸/切除距离为 0")
        items = []
        for p in self._pending:
            if p[0] == "circle":
                items.append(("cyl", (float(p[1]), h),
                              (ox + cx + p[2], oy + cy + p[3], z0 + h / 2.0)))
            else:
                w, d = p[1], p[2]
                items.append(("box", (float(w), float(d), h),
                              (ox + cx + p[3], oy + cy + p[4], z0 + h / 2.0)))
        return items, z0, h

    @staticmethod
    def _ops_from_items(mode, items):
        ops = []
        for kind, dims, c in items:
            ctr = [float(c[0]), float(c[1]), float(c[2])]
            if kind == "cyl":
                ops.append({"op": mode + "_CYL", "radius": dims[0], "height": dims[1],
                            "center": ctr})
            else:
                ops.append({"op": mode + "_BOX", "size": [dims[0], dims[1], dims[2]],
                            "center": ctr})
        return ops

    def _profile_tool(self, dz_from, dz_to):
        items, z0, h = self._profile_items(dz_from, dz_to)
        tool = None
        for kind, dims, c in items:
            if kind == "cyl":
                sh = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(c[0], c[1], z0), gp_Dir(0, 0, 1)),
                                              dims[0], h).Shape()
            else:
                w, d = dims[0], dims[1]
                sh = BRepPrimAPI_MakeBox(gp_Pnt(c[0] - w / 2.0, c[1] - d / 2.0, z0),
                                         w, d, h).Shape()
            tool = _fuse(tool, sh)
        return tool

    # ---- 实体构造 ----
    def box(self, length, width, height, centered=(True, True, True)):
        ox, oy, oz = self.origin
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        x = ox - (length / 2.0 if centered[0] else 0.0)
        y = oy - (width / 2.0 if centered[1] else 0.0)
        z = oz - (height / 2.0 if centered[2] else 0.0)
        s = BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), float(length), float(width), float(height)).Shape()
        op = {"op": "ADD_BOX", "size": [float(length), float(width), float(height)],
              "center": [x + float(length) / 2.0, y + float(width) / 2.0, z + float(height) / 2.0]}
        n = self._clone(trace=_combine(self.trace, [op]))
        n._add_tool(s)
        return n

    def cylinder(self, radius, height, centered=(True, True, True)):
        ox, oy, oz = self.origin
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        z = oz - (height / 2.0 if centered[2] else 0.0)
        s = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(ox, oy, z), gp_Dir(0, 0, 1)),
                                     float(radius), float(height)).Shape()
        op = {"op": "ADD_CYL", "radius": float(radius), "height": float(height),
              "center": [ox, oy, z + float(height) / 2.0]}
        n = self._clone(trace=_combine(self.trace, [op]))
        n._add_tool(s)
        return n

    def sphere(self, radius):
        ox, oy, oz = self.origin
        s = BRepPrimAPI_MakeSphere(gp_Pnt(ox, oy, oz), float(radius)).Shape()
        n = self._clone(trace=None)  # generic_csg 无球体图元：如实标不可重建
        n._add_tool(s)
        return n

    # ---- 2D 轮廓 ----
    def center(self, x, y):
        return self._clone(sk_off=(float(x), float(y)))

    moveTo = center

    def circle(self, radius):
        p = list(self._pending) + [("circle", float(radius), self._sk_off[0], self._sk_off[1])]
        return self._clone(pending=p)

    def rect(self, xLen, yLen):
        p = list(self._pending) + [("rect", float(xLen), float(yLen),
                                    self._sk_off[0], self._sk_off[1])]
        return self._clone(pending=p)

    def extrude(self, distance, both=False):
        d = float(distance)
        items, _, _ = self._profile_items(0.0, d)
        tool = self._profile_tool(0.0, d)
        ops = self._ops_from_items("ADD", items)
        if both:
            items2, _, _ = self._profile_items(0.0, -d)
            tool = _fuse(tool, self._profile_tool(0.0, -d))
            ops += self._ops_from_items("ADD", items2)
        n = self._clone(pending=[], trace=_combine(self.trace, ops))
        n._add_tool(tool)
        return n

    def cutBlind(self, distance):
        d = float(distance)
        dz = d if d < 0 else -d
        items, _, _ = self._profile_items(0.0, dz)
        tool = self._profile_tool(0.0, dz)
        ops = self._ops_from_items("CUT", items)
        n = self._clone(pending=[], trace=_combine(self.trace, ops))
        n._shape = _cut(self._shape, tool)
        return n

    def cutThruAll(self):
        ox, oy, oz = self.origin
        tool = None
        for p in self._pending:
            if p[0] == "circle":
                s = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(ox + p[2], oy + p[3], oz - 1e4),
                                                   gp_Dir(0, 0, 1)), p[1], 2e4).Shape()
            else:
                w, d = p[1], p[2]
                s = BRepPrimAPI_MakeBox(gp_Pnt(ox + p[3] - w / 2.0, oy + p[4] - d / 2.0, oz - 1e4),
                                        w, d, 2e4).Shape()
            tool = _fuse(tool, s)
        n = self._clone(pending=[], trace=None)  # 贯穿任意深度：无界图元不可表达
        n._shape = _cut(n._shape, tool)
        return n

    # ---- 布尔 ----
    def _other_shape(self, other):
        if isinstance(other, Workplane):
            return other.val()
        return other

    def cut(self, toCut, clean=True):
        ops = None
        if isinstance(toCut, Workplane) and toCut.trace:
            conv = []
            for t in toCut.trace:
                if not t["op"].startswith("ADD_"):
                    conv = None
                    break
                conv.append(dict(t, op="CUT_" + t["op"][4:]))
            ops = conv
        n = self._clone(pending=[], trace=_combine(self.trace, ops))
        n._shape = _cut(self._shape, self._other_shape(toCut))
        return n

    def union(self, toUnion=None, clean=True):
        if toUnion is None:
            return self._clone(pending=[])
        ops = None
        if isinstance(toUnion, Workplane) and toUnion.trace:
            if all(t["op"].startswith("ADD_") for t in toUnion.trace):
                ops = [dict(t) for t in toUnion.trace]
        n = self._clone(pending=[], trace=_combine(self.trace, ops))
        n._add_tool(self._other_shape(toUnion))
        return n

    add = union

    # ---- 选择器 / 工作平面 ----
    def faces(self, selector=None):
        if self._shape is None:
            raise ShimError("CQ_SHIM_NO_SOLID", "faces 之前没有实体")
        bb = _bbox(self._shape)
        cx, cy = (bb[0] + bb[3]) / 2.0, (bb[1] + bb[4]) / 2.0
        if selector in (">Z", "+Z", "|Z", None):
            z = bb[5]
        elif selector in ("<Z", "-Z"):
            z = bb[2]
        else:
            raise ShimError("CQ_SHIM_UNSUPPORTED:faces_%s" % selector, "仅支持 >Z/<Z")
        n = self._clone(origin=(cx, cy, z), sel=">Z" if selector in (">Z", "+Z", "|Z", None) else "<Z")
        n._sel = (selector, z)
        return n

    def workplane(self, offset=0.0):
        ox, oy, oz = self.origin
        if self._sel and self._sel[0] in ("<Z", "-Z"):
            oz = oz - float(offset)
        else:
            oz = oz + float(offset)
        n = self._clone(origin=(ox, oy, oz), pending=[])
        return n

    def translate(self, vec):
        v = _as_vec(vec)
        n = self._clone()
        n._shape = _translate(self._shape, v) if self._shape is not None else None
        n.origin = (self.origin[0] + v[0], self.origin[1] + v[1], self.origin[2] + v[2])
        if n.trace is not None:
            moved = []
            for t in n.trace:
                c = list(t.get("center") or [0.0, 0.0, 0.0])
                t2 = dict(t)
                t2["center"] = [float(c[0]) + v[0], float(c[1]) + v[1], float(c[2]) + v[2]]
                moved.append(t2)
            n.trace = moved
        return n

    # ---- 未实现：如实拒绝 ----
    def _unsupported(self, name):
        raise ShimError("CQ_SHIM_UNSUPPORTED:%s" % name, "沙箱垫片未实现 %s" % name)

    def fillet(self, *a, **k):
        return self._unsupported("fillet")

    def chamfer(self, *a, **k):
        return self._unsupported("chamfer")

    def rotate(self, *a, **k):
        return self._unsupported("rotate")

    def rotateAboutCenter(self, *a, **k):
        return self._unsupported("rotateAboutCenter")

    def hole(self, *a, **k):
        return self._unsupported("hole")

    def holes(self, *a, **k):
        return self._unsupported("holes")

    def cboreHole(self, *a, **k):
        return self._unsupported("cboreHole")

    def cskHole(self, *a, **k):
        return self._unsupported("cskHole")

    def shell(self, *a, **k):
        return self._unsupported("shell")

    def loft(self, *a, **k):
        return self._unsupported("loft")

    def sweep(self, *a, **k):
        return self._unsupported("sweep")

    def revolve(self, *a, **k):
        return self._unsupported("revolve")

    def edges(self, *a, **k):
        return self._unsupported("edges")

    def vertices(self, *a, **k):
        return self._unsupported("vertices")

    def mirror(self, *a, **k):
        return self._unsupported("mirror")

    def split(self, *a, **k):
        return self._unsupported("split")

    # ---- 取值 ----
    def val(self):
        if self._shape is None:
            raise ShimError("CQ_SHIM_NO_SOLID", "结果为空")
        return self._shape

    def findSolid(self):
        return self.val()

    def size(self):
        return self.val()

    def __repr__(self):
        return "<cq_shim.Workplane shape=%s>" % ("yes" if self._shape is not None else "no")


def make_module():
    return SimpleNamespace(Workplane=Workplane, Vector=Vector)


def shape_stats(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    bb = _bbox(shape)
    return {"volume_mm3": round(float(props.Mass()), 3), "solids": _solids(shape),
            "bbox_mm": [round(bb[3] - bb[0], 2), round(bb[4] - bb[1], 2), round(bb[5] - bb[2], 2)]
            if bb else None}
