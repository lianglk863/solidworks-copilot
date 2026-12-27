# -*- coding: utf-8 -*-
"""2D 草图轮廓（线段/三点圆弧/圆）→ OCP 实体拉伸内核（V3.15，自有实现，MIT）。

用途：
  1) cadquery_translator 把 CAD-Recode 真实输出的 Sketch 链纯 AST 翻译为
     cadcmd/1 的 ADD_SKETCH / CUT_SKETCH 命令，由本模块编译为 B-Rep 实体；
  2) _cq_shim 在隔离沙箱内执行同一套草图链，保证翻译支线与沙箱支线的几何口径一致
     （收敛 B/C 清单矛盾 6「同一源码、两套几何引擎」）。

坐标约定与 build123d/CadQuery 的 Workplane 一致：
  XY: u=+X, v=+Y, n=+Z
  ZX: u=+Z, v=+X, n=+Y
  YZ: u=+Y, v=+Z, n=+X
  XZ / YX / ZY 为对应反向法向平面。
所有输入必须是普通 JSON 数值字面量；本模块不执行任何模型给出的 Python 代码。
"""
import math

from OCP.BRep import BRep_Builder
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle, GC_MakeCircle
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.gp import gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

try:
    from . import sketch_repair
except ImportError:
    import sketch_repair

# plane -> (u_dir, v_dir, normal)
PLANES = {
    "XY": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "YX": ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
    "ZX": ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "XZ": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
    "YZ": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
    "ZY": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0)),
}

MAX_EDGES = 512
MAX_LOOPS = 64
MAX_COORD = 50000.0
TOL = 1e-4


class SketchKernelError(Exception):
    def __init__(self, code, message=""):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def _f(v, what="坐标"):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SketchKernelError("SKETCH_BAD_NUMBER", "%s 不能转为数值：%r" % (what, v))
    if not math.isfinite(x) or abs(x) > MAX_COORD:
        raise SketchKernelError("SKETCH_BAD_NUMBER", "%s 越界或非有限值：%r" % (what, v))
    return x


def _p2(v):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise SketchKernelError("SKETCH_BAD_POINT", "二维点必须是 [u,v]：%r" % (v,))
    return (_f(v[0], "u"), _f(v[1], "v"))


def frame(plane, origin):
    if plane not in PLANES:
        raise SketchKernelError("UNSUPPORTED_PLANE", "不支持的草图平面 %r" % (plane,))
    if not isinstance(origin, (list, tuple)) or len(origin) != 3:
        raise SketchKernelError("SKETCH_BAD_ORIGIN", "origin 必须是三元数组")
    o = tuple(_f(v, "origin") for v in origin)
    return PLANES[plane] + (o,)


def to_3d(uv, fr):
    ux, uy, uz = fr[0]
    vx, vy, vz = fr[1]
    ox, oy, oz = fr[3]
    u, v = uv
    return gp_Pnt(ox + u * ux + v * vx, oy + u * uy + v * vy, oz + u * uz + v * vz)


def edge_endpoints(edge):
    """返回给定二维 edge 的 (start, end)；圆返回 (None, None)。"""
    t = edge.get("type")
    if t == "line":
        return _p2(edge["a"]), _p2(edge["b"])
    if t == "arc3":
        return _p2(edge["a"]), _p2(edge["b"])
    if t == "circle":
        return None, None
    raise SketchKernelError("SKETCH_BAD_EDGE", "未知边类型 %r" % (t,))


def make_wire(edges, fr):
    """把首尾相连的二维边列表组成 OCP Wire；不闭合则抛 SKETCH_WIRE_OPEN。"""
    if not isinstance(edges, list) or not (1 <= len(edges) <= MAX_EDGES):
        raise SketchKernelError("SKETCH_BAD_EDGE_COUNT", "边数须在 1..%d" % MAX_EDGES)
    mk = BRepBuilderAPI_MakeWire()
    prev_end = None
    first_start = None
    for e in edges:
        if not isinstance(e, dict):
            raise SketchKernelError("SKETCH_BAD_EDGE", "边必须是对象")
        t = e.get("type")
        if t == "line":
            a, b = _p2(e["a"]), _p2(e["b"])
            if math.hypot(a[0] - b[0], a[1] - b[1]) < TOL:
                raise SketchKernelError("SKETCH_ZERO_EDGE", "零长度线段")
            if prev_end is not None and math.hypot(a[0] - prev_end[0], a[1] - prev_end[1]) > TOL:
                raise SketchKernelError("SKETCH_WIRE_GAP", "线段起点与上一终点不相连")
            shape = BRepBuilderAPI_MakeEdge(to_3d(a, fr), to_3d(b, fr)).Edge()
            if first_start is None:
                first_start = a
            prev_end = b
        elif t == "arc3":
            a, m, b = _p2(e["a"]), _p2(e["m"]), _p2(e["b"])
            if prev_end is not None and math.hypot(a[0] - prev_end[0], a[1] - prev_end[1]) > TOL:
                raise SketchKernelError("SKETCH_WIRE_GAP", "圆弧起点与上一终点不相连")
            arc = GC_MakeArcOfCircle(to_3d(a, fr), to_3d(m, fr), to_3d(b, fr))
            if not arc.IsDone():
                raise SketchKernelError("SKETCH_ARC_INVALID", "三点圆弧无法构造（可能共线）")
            shape = BRepBuilderAPI_MakeEdge(arc.Value()).Edge()
            if first_start is None:
                first_start = a
            prev_end = b
        elif t == "circle":
            if len(edges) != 1:
                raise SketchKernelError("SKETCH_BAD_LOOP", "圆轮廓必须独立成一条闭环")
            c = _p2(e["center"])
            r = _f(e.get("radius"), "radius")
            if r < TOL:
                raise SketchKernelError("SKETCH_ZERO_EDGE", "圆半径过小")
            n = gp_Dir(*fr[2])
            circ = GC_MakeCircle(to_3d(c, fr), n, r)
            if not circ.IsDone():
                raise SketchKernelError("SKETCH_CIRCLE_INVALID", "圆无法构造")
            shape = BRepBuilderAPI_MakeEdge(circ.Value()).Edge()
            first_start = prev_end = None
        else:
            raise SketchKernelError("SKETCH_BAD_EDGE", "未知边类型 %r" % (t,))
        mk.Add(shape)
        if not mk.IsDone():
            raise SketchKernelError("SKETCH_WIRE_FAILED", "Wire 构造失败")
    w = mk.Wire()
    if first_start is not None:
        if math.hypot(prev_end[0] - first_start[0], prev_end[1] - first_start[1]) > TOL:
            raise SketchKernelError("SKETCH_WIRE_OPEN", "草图轮廓未闭合（缺 close() 或端点不重合）")
    if not BRepCheck_Analyzer(w).IsValid():
        raise SketchKernelError("SKETCH_WIRE_INVALID", "Wire 几何无效")
    return w


_REPAIR_EVENTS = []
_REPAIR_ENABLED = True


def set_repair_enabled(flag):
    """对照口径用：False 时 make_face 完全不做修复（测「原始命中率」）。返回当前开关。"""
    global _REPAIR_ENABLED
    _REPAIR_ENABLED = bool(flag)
    return _REPAIR_ENABLED


def reset_repair_log():
    """清空本次翻译的轮廓修复记录（每次 translate 前调用）。"""
    del _REPAIR_EVENTS[:]


def repair_log():
    return list(_REPAIR_EVENTS)


def _loop_signed_area(edges):
    """带符号面积（绕向判定用）：直线取端点，圆弧按真实弧采样；整圆恒为 +πr²
    （make_wire 构造的整圆为逆时针）。"""
    pts = []
    for e in edges:
        t = e.get("type")
        if t == "circle":
            r = float(e.get("radius", 0.0))
            return math.pi * r * r
        if t == "line":
            pts.append(e["a"])
        elif t == "arc3":
            pts.append(e["a"])
            try:
                pts.extend(sketch_repair._arc_points(e["a"], e["m"], e["b"]))
            except Exception:
                pts.append(e["m"])
                pts.append(e["b"])
        else:
            return 0.0
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        s += a[0] * b[1] - b[0] * a[1]
    return s / 2.0


def _make_face_raw(loops, fr):
    """loops: [{"edges":[...]}, ...]；第 0 条为外轮廓，其余为内孔。原样构造，不做修复。"""
    if not isinstance(loops, list) or not (1 <= len(loops) <= MAX_LOOPS):
        raise SketchKernelError("SKETCH_BAD_LOOP_COUNT", "轮廓数须在 1..%d" % MAX_LOOPS)
    wires = []
    for lp in loops:
        if not isinstance(lp, dict) or not isinstance(lp.get("edges"), list):
            raise SketchKernelError("SKETCH_BAD_LOOP", "轮廓须为 {edges:[...]}")
        wires.append(make_wire(lp["edges"], fr))
    mk = BRepBuilderAPI_MakeFace(wires[0], True)
    if not mk.IsDone():
        raise SketchKernelError("SKETCH_FACE_FAILED", "外轮廓 Face 构造失败")
    outer_sa = _loop_signed_area(loops[0]["edges"])
    for lp, inner in zip(loops[1:], wires[1:]):
        # OCP 要求内孔 Wire 与外轮廓绕向相反。布尔还原出的环 Orientation 标志恒为
        # FORWARD（不可靠），必须按真实绕向（带符号面积）判定。
        inner_sa = _loop_signed_area(lp["edges"])
        if abs(inner_sa) > 1e-9 and abs(outer_sa) > 1e-9:
            if inner_sa * outer_sa > 0:
                inner.Reverse()
        elif inner.Orientation() == wires[0].Orientation():
            inner.Reverse()
        mk.Add(inner)
    if not mk.IsDone():
        raise SketchKernelError("SKETCH_FACE_FAILED", "内孔轮廓 Face 构造失败")
    face = mk.Face()
    if not BRepCheck_Analyzer(face).IsValid():
        raise SketchKernelError("SKETCH_FACE_INVALID", "Face 几何无效（检查轮廓自交/孔方向）")
    return face


def make_face(loops, fr):
    """构造 Face；首次失败时尝试 V3.18 确定性轮廓修复（共线弧→直线/自交平面化），
    修成功后把修复动作记入 _REPAIR_EVENTS（供翻译结果透传），仍失败抛原始错误。"""
    try:
        return _make_face_raw(loops, fr)
    except SketchKernelError as first:
        if not _REPAIR_ENABLED:
            raise
        try:
            rep = sketch_repair.repair_loops(loops)
        except Exception:  # noqa: BLE001 修复层异常不影响原始错误上报
            raise first
        if not rep.get("changed"):
            raise
        try:
            face = _make_face_raw(rep["loops"], fr)
        except SketchKernelError:
            raise first
        _REPAIR_EVENTS.append({"original_code": first.code,
                               "original_message": first.message,
                               "actions": rep["actions"],
                               "loops_in": len(loops), "loops_out": len(rep["loops"])})
        return face


def _compound_of(faces):
    comp = TopoDS_Compound()
    bb = BRep_Builder()
    bb.MakeCompound(comp)
    for f in faces:
        bb.Add(comp, f)
    return comp


def _faces_of(shape):
    out = []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        out.append(TopoDS.Face(ex.Current()))
        ex.Next()
    return out


def _from_3d(p, fr):
    ox, oy, oz = fr[3]
    ux, uy, uz = fr[0]
    vx, vy, vz = fr[1]
    dx, dy, dz = p.X() - ox, p.Y() - oy, p.Z() - oz
    return [dx * ux + dy * uy + dz * uz, dx * vx + dy * vy + dz * vz]


def _loop_area(edges):
    """多边形近似有向面积（仅用于内外轮廓排序）。"""
    pts = []
    for e in edges:
        t = e.get("type")
        if t == "circle":
            r = float(e["radius"])
            return math.pi * r * r
        if t == "line":
            pts.append(e["a"])
        elif t == "arc3":
            pts.append(e["a"])
            pts.append(e["m"])
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        s += a[0] * b[1] - b[0] * a[1]
    return s / 2.0


def _loop_from_wire(wire, fr, _depth=0):
    """把 OCP Wire 还原为 2D edge 字典（line/arc3/circle），不执行任何外部代码。"""
    if _depth > 8:
        raise SketchKernelError("SKETCH_WIRE_TOO_DEEP", "Wire 嵌套过深")
    raw = []
    ex = TopExp_Explorer(wire, TopAbs_EDGE)
    while ex.More():
        ed = TopoDS.Edge(ex.Current())
        rev = ed.Orientation() == TopAbs_REVERSED
        cv = BRepAdaptor_Curve(ed)
        t = cv.GetType()
        if t == GeomAbs_Line:
            a = _from_3d(cv.Value(cv.FirstParameter()), fr)
            b = _from_3d(cv.Value(cv.LastParameter()), fr)
            raw.append({"type": "line", "a": b if rev else a, "b": a if rev else b})
        elif t == GeomAbs_Circle:
            circ = cv.Circle()
            c = _from_3d(circ.Location(), fr)
            r = float(circ.Radius())
            f, l = cv.FirstParameter(), cv.LastParameter()
            if abs(abs(l - f) - 2.0 * math.pi) < 1e-3:
                raw.append({"type": "circle", "center": c, "radius": r})
            else:
                pa, pm, pb = (cv.Value(f), cv.Value((f + l) / 2.0), cv.Value(l))
                a, m, b = _from_3d(pa, fr), _from_3d(pm, fr), _from_3d(pb, fr)
                raw.append({"type": "arc3", "a": b if rev else a, "m": m, "b": a if rev else b})
        else:
            raise SketchKernelError("SKETCH_EDGE_UNSUPPORTED",
                                    "布尔结果含非直线/圆弧边（曲线类型 %s）" % t)
        ex.Next()
    if not raw:
        raise SketchKernelError("SKETCH_WIRE_EMPTY", "Wire 没有可用边")
    # 圆轮廓单条即可；其余按端点相接重排，保证 make_wire 的连接顺序
    if len(raw) == 1 and raw[0]["type"] == "circle":
        return raw
    def _end(e):
        return e["b"] if e["type"] != "circle" else None
    def _start(e):
        return e["a"] if e["type"] != "circle" else None
    ordered, rest = [raw.pop(0)], raw
    while rest:
        tail = _end(ordered[-1])
        idx = None
        for i, e in enumerate(rest):
            s = _start(e)
            if s is not None and tail is not None and math.hypot(s[0] - tail[0], s[1] - tail[1]) < 1e-2:
                idx = i
                break
        if idx is None:
            raise SketchKernelError("SKETCH_WIRE_REORDER", "布尔结果边无法首尾相接")
        ordered.append(rest.pop(idx))
    first, last = _start(ordered[0]), _end(ordered[-1])
    if first is not None and last is not None and math.hypot(first[0] - last[0], first[1] - last[1]) > 1e-2:
        raise SketchKernelError("SKETCH_WIRE_OPEN", "布尔结果轮廓未闭合")
    return ordered


def regions_from_ops(face_ops, plane, origin):
    """按 CadQuery Sketch.face(mode='a'/'s'/'i'/'r') 语义做 2D 面域布尔，
    返回 regions: [[{\"edges\":[...]}, ...], ...]，每个 region = [外环, 内孔...]。"""
    fr = frame(plane, origin)
    cur = None
    for mode, loops in face_ops:
        if mode not in ("a", "s", "i", "r"):
            raise SketchKernelError("SKETCH_BAD_MODE", "不支持的草图面模式 %r" % (mode,))
        part = _compound_of([make_face(loops, fr)])
        if cur is None or mode == "r":
            cur = part
        elif mode == "a":
            cur = BRepAlgoAPI_Fuse(cur, part).Shape()
        elif mode == "s":
            cur = BRepAlgoAPI_Cut(cur, part).Shape()
        else:
            cur = BRepAlgoAPI_Common(cur, part).Shape()
        if not BRepCheck_Analyzer(cur).IsValid():
            raise SketchKernelError("SKETCH_FACE_BOOLEAN_INVALID", "草图 2D 面布尔结果无效")
    faces = _faces_of(cur) if cur is not None else []
    if not faces:
        raise SketchKernelError("SKETCH_EMPTY_FACE", "草图布尔后没有有效面域")
    regions = []
    for face in faces:
        loops = []
        wex = TopExp_Explorer(face, TopAbs_WIRE)
        while wex.More():
            loops.append({"edges": _loop_from_wire(TopoDS.Wire(wex.Current()), fr)})
            wex.Next()
        if not loops:
            raise SketchKernelError("SKETCH_FACE_NO_WIRE", "草图面缺少边界 Wire")
        # 面积绝对值最大的即为外轮廓；其余为内孔
        loops.sort(key=lambda lp: abs(_loop_area(lp["edges"])), reverse=True)
        regions.append(loops)
    if sum(len(r) for r in regions) > MAX_LOOPS:
        raise SketchKernelError("SKETCH_TOO_MANY_LOOPS", "布尔结果轮廓数超过上限")
    return regions


def extrude_regions(regions, plane, origin, distance):
    """拉伸一个或多个 2D 面域（region=[外环, 内孔...]），返回 OCP TopoDS_Shape。"""
    if not isinstance(regions, list) or not (1 <= len(regions) <= MAX_LOOPS):
        raise SketchKernelError("SKETCH_BAD_REGION_COUNT", "面域数须在 1..%d" % MAX_LOOPS)
    fr = frame(plane, origin)
    d = _f(distance, "distance")
    if abs(d) < TOL:
        raise SketchKernelError("SKETCH_ZERO_EXTRUDE", "拉伸距离为 0")
    nx, ny, nz = fr[2]
    vec = gp_Vec(nx * abs(d), ny * abs(d), nz * abs(d))
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(nx * d, ny * d, nz * d))
    solids = []
    for loops in regions:
        face = make_face(loops, fr)
        mk = BRepPrimAPI_MakePrism(face, vec, True, True)
        if not mk.IsDone():
            raise SketchKernelError("SKETCH_PRISM_FAILED", "草图拉伸失败")
        sh = mk.Shape()
        if d < 0:
            sh = BRepBuilderAPI_Transform(sh, trsf, True).Shape()
        solids.append(sh)
    shape = solids[0] if len(solids) == 1 else BRepAlgoAPI_Fuse(solids[0], solids[1]).Shape()
    for sh in solids[2:]:
        shape = BRepAlgoAPI_Fuse(shape, sh).Shape()
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    if not math.isfinite(props.Mass()) or abs(props.Mass()) < 1e-6:
        raise SketchKernelError("SKETCH_EMPTY_SOLID", "拉伸结果体积为空")
    if not BRepCheck_Analyzer(shape).IsValid():
        raise SketchKernelError("SKETCH_SOLID_INVALID", "拉伸实体 B-Rep 无效")
    return shape


def extrude_sketch(loops, plane, origin, distance):
    """按指定平面/原点拉伸草图，返回 OCP TopoDS_Shape（单一有效 Solid）。"""
    fr = frame(plane, origin)
    d = _f(distance, "distance")
    if abs(d) < TOL:
        raise SketchKernelError("SKETCH_ZERO_EXTRUDE", "拉伸距离为 0")
    face = make_face(loops, fr)
    nx, ny, nz = fr[2]
    # 始终沿 +法向做正向拉伸；distance<0 时整体平移到法向负侧，
    # 避免 MakePrism(负向量) 生成 TopAbs_REVERSED 实体导致后续布尔失效。
    vec = gp_Vec(nx * abs(d), ny * abs(d), nz * abs(d))
    mk = BRepPrimAPI_MakePrism(face, vec, True, True)
    if not mk.IsDone():
        raise SketchKernelError("SKETCH_PRISM_FAILED", "草图拉伸失败")
    shape = mk.Shape()
    if d < 0:
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(nx * d, ny * d, nz * d))
        shape = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    if not math.isfinite(props.Mass()) or abs(props.Mass()) < 1e-6:
        raise SketchKernelError("SKETCH_EMPTY_SOLID", "拉伸结果体积为空")
    if not BRepCheck_Analyzer(shape).IsValid():
        raise SketchKernelError("SKETCH_SOLID_INVALID", "拉伸实体 B-Rep 无效")
    return shape


def volume_mm3(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return abs(float(props.Mass()))
