# -*- coding: utf-8 -*-
"""CAD-Recode 真实 Sketch API 链 → cadcmd/1（generic_csg + ADD_SKETCH/CUT_SKETCH）纯 AST 翻译器。

V3.15 补强：V3.12 本机 RTX 2080 真实推理暴露 CAD-Recode v1.5 输出为 CadQuery 2.6
Sketch 链（`Workplane('ZX'|'XY', origin=...).sketch().segment().arc().close()
.assemble().finalize().extrude().union(...)`、`.reset().face(sketch, mode='s')
.push(...).circle(...)`），旧翻译器只认 XY 轴对齐 box/cylinder CSG，5/5 全拒。

本模块与旧翻译器一样**绝不 compile/exec/import 模型给出的任何代码**：
  - ast.parse 后逐个节点白名单求值，所有几何参数必须由字面量数字算术得出；
  - 草图轮廓（line / arc3 / circle）由 sketch_kernel 在宿主自有 OCP 内核中编译，
    用于 `.face(sketch)` 时匹配真实平面（不执行模型 Python）；
  - 无法表达的构造（fillet / 约束 / 多根未闭合轮廓 / 无法唯一定位的面）一律
    fail-closed 返回 UNSUPPORTED_CADQUERY 与节点原因。

本模块为自有实现（MIT 许可），仅借鉴 CAD-Recode 公开输出形态，未拷贝其代码。
"""
import ast
import math

try:
    from . import cad_candidate, sketch_kernel
except ImportError:
    import cad_candidate
    import sketch_kernel

MAX_EDGES = sketch_kernel.MAX_EDGES
TOL = 1e-3


class Unsupported(Exception):
    def __init__(self, code, message, node=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.lineno = getattr(node, "lineno", None)
        self.col = getattr(node, "col_offset", None)


def _num(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        v = float(node.value)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _num(node.operand)
        v = v if isinstance(node.op, ast.UAdd) else -v
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult,
                                                             ast.Div, ast.FloorDiv, ast.Pow)):
        a, b = _num(node.left), _num(node.right)
        try:
            if isinstance(node.op, ast.Add):
                v = a + b
            elif isinstance(node.op, ast.Sub):
                v = a - b
            elif isinstance(node.op, ast.Mult):
                v = a * b
            elif isinstance(node.op, ast.Div):
                v = a / b
            elif isinstance(node.op, ast.FloorDiv):
                v = a // b
            else:
                if abs(b) > 8:
                    raise Unsupported("BAD_NUMBER_EXPR", "幂指数过大", node)
                v = a ** b
        except Unsupported:
            raise
        except Exception as e:
            raise Unsupported("BAD_NUMBER_EXPR", "数值表达式无法求值：%r" % e, node)
    else:
        raise Unsupported("NON_LITERAL_ARGS",
                          "几何参数必须是字面量数字或数字算术表达式（第 %s 行）" % getattr(node, "lineno", "?"),
                          node)
    if not math.isfinite(v):
        raise Unsupported("NON_FINITE_NUMBER", "数值非有限值", node)
    return v


def _vec2(node):
    if not isinstance(node, (ast.Tuple, ast.List)) or len(node.elts) != 2:
        raise Unsupported("BAD_POINT", "二维点必须是 (u, v)", node)
    return [_num(e) for e in node.elts]


def _vec3(node):
    if not isinstance(node, (ast.Tuple, ast.List)) or len(node.elts) != 3:
        raise Unsupported("BAD_VECTOR", "三维点必须是 (x, y, z)", node)
    return [_num(e) for e in node.elts]


def _kw(call, name, default=None):
    for k in call.keywords:
        if k.arg is None:
            raise Unsupported("UNSUPPORTED_KWARGS", "不接受 **kwargs", call)
        if k.arg == name:
            return k.value
    return default


def _reject_kw(call, allowed):
    for k in call.keywords:
        if k.arg is None or k.arg not in allowed:
            raise Unsupported("UNSUPPORTED_KWARG", "不支持的参数 %r" % (k.arg,), call)


def _bool_const(node):
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    raise Unsupported("UNSUPPORTED_ARG", "该参数仅接受布尔字面量", node)


class _WP(object):
    kind = "wp"

    def __init__(self, plane, origin=(0.0, 0.0, 0.0), push=(0.0, 0.0),
                 face_ops=None, cut_mode=None):
        if plane not in sketch_kernel.PLANES:
            raise Unsupported("UNSUPPORTED_PLANE", "不支持的工作平面 %r（限 %s）" % (
                plane, tuple(sketch_kernel.PLANES)))
        self.plane = plane
        self.origin = tuple(float(v) for v in origin)
        self.push = tuple(float(v) for v in push)
        self.face_ops = list(face_ops or [])
        self.cut_mode = cut_mode

    def normal(self):
        return sketch_kernel.PLANES[self.plane][2]

    def uv_to_3(self, uv):
        fr = sketch_kernel.frame(self.plane, self.origin)
        p = sketch_kernel.to_3d(uv, fr)
        return (p.X(), p.Y(), p.Z())


class _Sketch(object):
    """CadQuery 2.6 Sketch：segment/arc 构建边链，assemble/face/circle/rect 以
    mode='a'|'s' 把 2D Face 并入/减出 _faces；finalize() 返回父 Workplane 再 extrude。"""
    kind = "sketch"

    def __init__(self, wp, push=None, face_mode=None, face_sign=1.0, face_ops=None):
        self.wp = wp
        self.push = tuple(float(v) for v in (push if push is not None else wp.push))
        self.chains = []          # 已完成的边链：list[list[edge]]
        self.cur = []             # 当前边链
        self.loops = []           # 兼容旧字段：独立闭环（circle/rect）
        self.cur_pt = None        # 当前点（2D）
        self.face_mode = face_mode
        self.face_sign = float(face_sign)
        self.face_ops = list(face_ops or [])  # [(mode:"a"|"s", loops:[{"edges":[...]}, ...])]

    def _shift(self, uv):
        return [uv[0] + self.push[0], uv[1] + self.push[1]]

    def add_face_op(self, mode, loops):
        if mode not in ("a", "s", "i", "r"):
            raise Unsupported("SKETCH_BAD_MODE", "草图面模式仅支持 a/s/i/r，收到 %r" % (mode,))
        self.face_ops.append((mode, loops))

    def append_edge(self, edge):
        if not self.cur and edge.get("type") == "circle":
            self.loops.append({"edges": [edge]})
            return
        a, b = sketch_kernel.edge_endpoints(edge)
        if self.cur and self.cur_pt is not None:
            prev = sketch_kernel.edge_endpoints(self.cur[-1])[1]
            if math.hypot(a[0] - prev[0], a[1] - prev[1]) > TOL:
                self.chains.append(self.cur)
                self.cur = []
        self.cur.append(edge)
        self.cur_pt = b

    def close(self):
        if not self.cur:
            return
        first = sketch_kernel.edge_endpoints(self.cur[0])[0]
        last = sketch_kernel.edge_endpoints(self.cur[-1])[1]
        if math.hypot(first[0] - last[0], first[1] - last[1]) > TOL:
            self.cur.append({"type": "line", "a": list(last), "b": list(first)})
        self.chains.append(self.cur)
        self.cur = []
        self.cur_pt = None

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
            if math.hypot(first[0] - last[0], first[1] - last[1]) > TOL:
                raise Unsupported("SKETCH_WIRE_OPEN", "草图轮廓未闭合（缺 close()）")
            out.append({"edges": ch})
        out.extend(self.loops)
        if not out:
            raise Unsupported("SKETCH_NO_PROFILE", "草图没有可用轮廓")
        if len(out) > sketch_kernel.MAX_LOOPS:
            raise Unsupported("SKETCH_TOO_MANY_LOOPS", "草图轮廓数超过上限")
        for lp in out:
            if len(lp["edges"]) > sketch_kernel.MAX_EDGES:
                raise Unsupported("SKETCH_TOO_MANY_EDGES", "单轮廓边数超过上限")
        return out


class _Faces(object):
    """Workplane.face() 3D 选面之后的草图状态（供 push/circle/extrude 使用）。"""
    kind = "faces"

    def __init__(self, wp, loops, mode="add", normal_sign=1.0):
        self.wp = wp
        self.loops = loops
        self.mode = mode  # "add" | "sub"
        self.normal_sign = float(normal_sign)


class _SolidResult(object):
    kind = "solid"

    def __init__(self, cmds, root_var, vars_snapshot=None):
        self.cmds = list(cmds)
        self.root_var = root_var
        self.vars = dict(vars_snapshot or {})


class _FaceSel(object):
    kind = "facesel"

    def __init__(self, wp, mode="add", normal_sign=1.0):
        self.wp = wp
        self.mode = mode
        self.normal_sign = float(normal_sign)


class _Builder(object):
    def __init__(self):
        self.cmds = []
        self.vars = {}
        self.root_var = None
        self._target = None

    def emit(self, cmd):
        self.cmds.append(cmd)

    def compile_shape(self):
        if not self.cmds:
            return None
        prog = {"schema": "cadcmd/1", "template": "generic_csg", "commands": self.cmds}
        shape, _ = cad_candidate._compile_shape(prog)
        return shape

    def add_extrude(self, wp, distance, face_ops=None, regions=None,
                    mode=None, normal_sign=1.0):
        """把 2D 面域布尔（或显式 regions）拉伸为 ADD_SKETCH/CUT_SKETCH。"""
        op = ("CUT_SKETCH" if mode == "sub" else "ADD_SKETCH")
        if op == "CUT_SKETCH" and not self.cmds:
            raise Unsupported("CUT_BEFORE_BASE", "cut 之前没有基础实体")
        d_eff = float(distance) * float(normal_sign)
        try:
            if regions is None:
                regions = sketch_kernel.regions_from_ops(face_ops or [], wp.plane, wp.origin)
            sketch_kernel.extrude_regions(regions, wp.plane, wp.origin, d_eff)
        except sketch_kernel.SketchKernelError as e:
            raise Unsupported("SKETCH_GEOMETRY_INVALID", e.message)
        cmd = {"op": op, "plane": wp.plane, "origin": list(wp.origin),
               "distance": d_eff, "regions": regions, "loops": regions[0]}
        self.emit(cmd)
        return _SolidResult(self.cmds, self.root_var, self.vars)


def _resolve_face(builder, sel):
    """用宿主 OCP 内核为 `.face(sketch)` 唯一定位真实平面（不执行模型代码）。"""
    if not isinstance(sel, (_Sketch, _Faces)):
        raise Unsupported("SKETCH_FACE_UNSUPPORTED", ".face() 仅支持草图选择器")
    if isinstance(sel, _Sketch):
        if not sel.face_ops:
            raise Unsupported("SKETCH_NO_PROFILE", "草图没有可用轮廓")
        try:
            regions = sketch_kernel.regions_from_ops(sel.face_ops, sel.wp.plane, sel.wp.origin)
        except sketch_kernel.SketchKernelError as e:
            raise Unsupported("SKETCH_FACE_GEOMETRY_INVALID", e.message)
        loops = regions[0]
    else:
        loops = sel.loops
    wp = sel.wp
    fr = sketch_kernel.frame(wp.plane, wp.origin)
    # 选择器草图在局部 2D 的包围盒
    pts = []
    for lp in loops:
        for ed in lp["edges"]:
            if ed["type"] == "circle":
                c, r = ed["center"], float(ed["radius"])
                pts.extend([[c[0] - r, c[1] - r], [c[0] + r, c[1] + r]])
            else:
                for k in (("a", "b") if ed["type"] == "line" else ("a", "m", "b")):
                    pts.append(ed[k])
    su0, sv0 = min(p[0] for p in pts), min(p[1] for p in pts)
    su1, sv1 = max(p[0] for p in pts), max(p[1] for p in pts)
    span = max(su1 - su0, sv1 - sv0)
    tol = max(1.0, 0.01 * span)

    shape = builder.compile_shape()
    if shape is None:
        raise Unsupported("SKETCH_FACE_NO_SOLID", ".face() 之前没有实体")
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRep import BRep_Tool
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    n = wp.normal()
    cands = []
    ex = TopExp_Explorer(shape.wrapped, TopAbs_FACE)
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
            # 用面边界顶点投影到选择器局部 2D 坐标，核对包围盒
            us, vs = [], []
            vx = TopExp_Explorer(face, TopAbs_VERTEX)
            while vx.More():
                p = BRep_Tool.Pnt_s(TopoDS.Vertex(vx.Current()))
                dx, dy, dz = p.X() - wp.origin[0], p.Y() - wp.origin[1], p.Z() - wp.origin[2]
                us.append(dx * fr[0][0] + dy * fr[0][1] + dz * fr[0][2])
                vs.append(dx * fr[1][0] + dy * fr[1][1] + dz * fr[1][2])
                vx.Next()
            if not us:
                ex.Next()
                continue
            if (abs(min(us) - su0) <= tol and abs(max(us) - su1) <= tol
                    and abs(min(vs) - sv0) <= tol and abs(max(vs) - sv1) <= tol):
                p0 = pl.Location()
                # 选择器原点沿法向投影到该面所在平面
                dd = ((wp.origin[0] - p0.X()) * n[0] + (wp.origin[1] - p0.Y()) * n[1]
                      + (wp.origin[2] - p0.Z()) * n[2])
                new_origin = (wp.origin[0] - dd * n[0],
                              wp.origin[1] - dd * n[1],
                              wp.origin[2] - dd * n[2])
                cands.append((_WP(wp.plane, new_origin, wp.push),
                              1.0 if dot > 0 else -1.0, abs(dd)))
        except Exception:
            pass
        ex.Next()
    # 同平面重合优先（plane_dist≈0），否则要求唯一投影匹配，不猜测
    exact = [c for c in cands if c[2] <= tol]
    if exact:
        cands = exact
    if len(cands) != 1:
        raise Unsupported("SKETCH_FACE_UNRESOLVED",
                          "无法唯一定位 .face() 所选平面（候选 %d 个），拒绝猜测" % len(cands))
    return cands[0]


class _SketchTranslator(object):
    def __init__(self):
        self.b = _Builder()

    def eval_expr(self, node):
        if isinstance(node, ast.Call):
            return self.eval_call(node)
        if isinstance(node, ast.Name):
            if node.id == "cq" and self.b.vars.get("cq") == "module":
                return "cq"
            if node.id in self.b.vars:
                return self.b.vars[node.id]
            raise Unsupported("UNKNOWN_NAME", "未定义变量 %r" % node.id, node)
        raise Unsupported("UNSUPPORTED_EXPR", "不支持的表达式 %s" % type(node).__name__, node)

    def eval_call(self, node):
        func = node.func
        if not isinstance(func, ast.Attribute):
            raise Unsupported("UNSUPPORTED_CALL", "只支持 cq.Workplane(...) 及链式调用", node)
        if isinstance(func.value, ast.Name) and func.value.id == "cq" and func.attr == "Workplane":
            if self.b.vars.get("cq") != "module":
                raise Unsupported("UNKNOWN_NAME", "缺少 `import cadquery as cq`", node)
            _reject_kw(node, ("origin",))
            if len(node.args) != 1 or not (isinstance(node.args[0], ast.Constant)
                                           and isinstance(node.args[0].value, str)):
                raise Unsupported("BAD_ARGS", "Workplane 需要平面字符串字面量参数", node)
            org_node = _kw(node, "origin")
            origin = _vec3(org_node) if org_node is not None else [0.0, 0.0, 0.0]
            return _WP(node.args[0].value, origin)
        recv = self.eval_expr(func.value)
        return self.apply(recv, func.attr, node)

    def apply(self, recv, method, node):
        if recv == "cq":
            raise Unsupported("UNSUPPORTED_CALL", "不支持 cq.%s()" % method, node)
        if recv.kind == "wp":
            return self._on_wp(recv, method, node)
        if recv.kind == "sketch":
            return self._on_sketch(recv, method, node)
        if recv.kind == "faces":
            return self._on_faces(recv, method, node)
        if recv.kind == "solid":
            return self._on_solid(recv, method, node)
        if recv.kind == "facesel":
            return self._on_facesel(recv, method, node)
        raise Unsupported("UNSUPPORTED_RECEIVER", "不支持的接收者", node)

    # ---- Workplane ----
    def _on_wp(self, wp, method, node):
        if method == "sketch":
            if node.args or node.keywords:
                raise Unsupported("BAD_ARGS", "sketch() 不接受参数", node)
            return _Sketch(wp)
        if method == "reset":
            _reject_kw(node, ())
            if node.args:
                raise Unsupported("BAD_ARGS", "reset() 不接受参数", node)
            return wp
        if method == "finalize":
            _reject_kw(node, ())
            if node.args:
                raise Unsupported("BAD_ARGS", "finalize() 不接受参数", node)
            return wp
        if method == "face":
            if not node.args or set(k.arg for k in node.keywords) - {"mode"}:
                raise Unsupported("BAD_ARGS", "Workplane.face(sketch, mode=...) 参数不合法", node)
            mode_node = _kw(node, "mode")
            sub = isinstance(mode_node, ast.Constant) and mode_node.value == "s"
            wp2, sign, _dist = _resolve_face(self.b, self.eval_expr(node.args[0]))
            return _FaceSel(wp2, "sub" if sub else "add", normal_sign=sign)
        if method == "extrude":
            _reject_kw(node, ("amount", "both", "taper", "twist"))
            if len(node.args) == 1:
                d = _num(node.args[0])
            elif _kw(node, "amount") is not None:
                d = _num(_kw(node, "amount"))
            else:
                raise Unsupported("BAD_ARGS", "extrude 需要 1 个距离", node)
            if not wp.face_ops:
                raise Unsupported("SKETCH_NO_PROFILE", "Workplane 尚未 finalize 草图")
            return self.b.add_extrude(wp, d, face_ops=wp.face_ops, mode=wp.cut_mode,
                                      normal_sign=float(getattr(wp, "normal_sign", 1.0)))
        if method == "workplane":
            _reject_kw(node, ("offset",))
            off = _num(_kw(node, "offset")) if _kw(node, "offset") is not None else 0.0
            fr = sketch_kernel.frame(wp.plane, wp.origin)
            n = fr[2]
            return _WP(wp.plane, tuple(wp.origin[i] + off * n[i] for i in range(3)), (0.0, 0.0))
        if method == "moveTo":
            if len(node.args) == 1:
                p = _vec2(node.args[0])
            elif len(node.args) == 2:
                p = [_num(node.args[0]), _num(node.args[1])]
            else:
                raise Unsupported("BAD_ARGS", "moveTo 需要 1 个点或 x, y 两个数", node)
            return _WP(wp.plane, wp.origin, (wp.push[0] + p[0], wp.push[1] + p[1]),
                       wp.face_ops)
        if method in ("box", "cylinder", "circle", "rect"):
            sk = _Sketch(wp)
            if method == "box":
                _reject_kw(node, ("length", "width", "height", "centered"))
                vals = [_num(a) for a in node.args]
                for k in ("length", "width", "height"):
                    if _kw(node, k) is not None:
                        vals.append(_num(_kw(node, k)))
                if len(vals) != 3:
                    raise Unsupported("BAD_ARGS", "box 需要 3 个尺寸", node)
                w, d, h = vals
                sk.append_edge({"type": "line", "a": [-w / 2, -d / 2], "b": [w / 2, -d / 2]})
                sk.append_edge({"type": "line", "a": [w / 2, -d / 2], "b": [w / 2, d / 2]})
                sk.append_edge({"type": "line", "a": [w / 2, d / 2], "b": [-w / 2, d / 2]})
                sk.append_edge({"type": "line", "a": [-w / 2, d / 2], "b": [-w / 2, -d / 2]})
                loops = sk.assembled_loops()
                return self.b.add_extrude(wp, h, regions=[loops])
            if method == "cylinder":
                _reject_kw(node, ("radius", "height", "centered"))
                vals = [_num(a) for a in node.args]
                for k in ("radius", "height"):
                    if _kw(node, k) is not None:
                        vals.append(_num(_kw(node, k)))
                if len(vals) != 2:
                    raise Unsupported("BAD_ARGS", "cylinder 需要 radius/height", node)
                sk.append_edge({"type": "circle", "center": [0.0, 0.0], "radius": vals[0]})
                loops = sk.assembled_loops()
                return self.b.add_extrude(wp, vals[1], regions=[loops])
            raise Unsupported("UNSUPPORTED_METHOD", "Workplane.%s() 请使用 sketch() 链" % method, node)
        raise Unsupported("UNSUPPORTED_METHOD", "不支持的 Workplane 方法 .%s()" % method, node)

    # ---- Sketch ----
    def _on_sketch(self, sk, method, node):
        if method == "segment":
            if len(node.args) == 2:
                a, b = _vec2(node.args[0]), _vec2(node.args[1])
            elif len(node.args) == 1:
                if sk.cur_pt is None:
                    raise Unsupported("SKETCH_NO_START", "segment(一点) 缺少起点", node)
                a, b = list(sk.cur_pt), _vec2(node.args[0])
            else:
                raise Unsupported("BAD_ARGS", "segment 需要 1 或 2 个点", node)
            if node.keywords:
                raise Unsupported("UNSUPPORTED_KWARG", "segment 不支持关键字参数", node)
            if math.hypot(a[0] - b[0], a[1] - b[1]) < TOL:
                raise Unsupported("SKETCH_ZERO_EDGE", "零长度线段", node)
            sk.append_edge({"type": "line", "a": a, "b": b})
            return sk
        if method in ("arc", "threePointArc"):
            if len(node.args) == 3:
                a, m, b = _vec2(node.args[0]), _vec2(node.args[1]), _vec2(node.args[2])
            elif len(node.args) == 2:
                if sk.cur_pt is None:
                    raise Unsupported("SKETCH_NO_START", "arc(两点) 缺少起点", node)
                a, m, b = list(sk.cur_pt), _vec2(node.args[0]), _vec2(node.args[1])
            else:
                raise Unsupported("BAD_ARGS", "arc 需要 2 或 3 个点", node)
            if node.keywords:
                raise Unsupported("UNSUPPORTED_KWARG", "arc 不支持关键字参数", node)
            sk.append_edge({"type": "arc3", "a": a, "m": m, "b": b})
            return sk
        if method == "lineTo":
            if len(node.args) != 1 or sk.cur_pt is None:
                raise Unsupported("BAD_ARGS", "lineTo 需要起点与 1 个终点", node)
            b = _vec2(node.args[0])
            sk.append_edge({"type": "line", "a": list(sk.cur_pt), "b": b})
            return sk
        if method == "moveTo":
            if len(node.args) == 1:
                p = _vec2(node.args[0])
            elif len(node.args) == 2:
                p = [_num(node.args[0]), _num(node.args[1])]
            else:
                raise Unsupported("BAD_ARGS", "moveTo 需要 1 个点或 2 个坐标", node)
            if sk.cur:
                sk.chains.append(sk.cur)
                sk.cur = []
            sk.cur_pt = p
            return sk
        if method == "close":
            sk.close()
            return sk
        if method == "push":
            if len(node.args) != 1 or not isinstance(node.args[0], (ast.List, ast.Tuple)) \
                    or not node.args[0].elts:
                raise Unsupported("BAD_ARGS", "push 需要 [(u, v)] 点列表", node)
            p = _vec2(node.args[0].elts[0])
            sk.push = (sk.push[0] + p[0], sk.push[1] + p[1])
            return sk
        if method == "reset":
            _reject_kw(node, ())
            return sk
        if method == "finalize":
            _reject_kw(node, ())
            if node.args:
                raise Unsupported("BAD_ARGS", "finalize() 不接受参数", node)
            cut_mode = "sub" if sk.face_mode == "sub" else None
            wp2 = _WP(sk.wp.plane, sk.wp.origin, (0.0, 0.0), sk.face_ops, cut_mode)
            wp2.normal_sign = sk.face_sign
            return wp2
        if method == "face":
            # CadQuery 2.6 Sketch.face(b, mode='a'|'s')：把另一 Sketch 的 2D Face
            # 并入/减出当前草图（不是 3D 实体选面）
            if not node.args or set(k.arg for k in node.keywords) - {"mode"}:
                raise Unsupported("BAD_ARGS", "Sketch.face(sketch, mode=...) 参数不合法", node)
            mode_node = _kw(node, "mode")
            mode = "s" if (isinstance(mode_node, ast.Constant) and mode_node.value == "s") else "a"
            sel = self.eval_expr(node.args[0])
            if isinstance(sel, _Sketch):
                sel_ops = sel.face_ops
                sel_wp = sel.wp
            elif isinstance(sel, _Faces):
                sel_ops = [("a", sel.loops)]
                sel_wp = sel.wp
            else:
                raise Unsupported("SKETCH_FACE_UNSUPPORTED", "Sketch.face() 仅接受 Sketch 选择器", node)
            if not sel_ops:
                raise Unsupported("SKETCH_FACE_EMPTY", "Sketch.face() 选择器无有效面域", node)
            try:
                sel_regions = sketch_kernel.regions_from_ops(sel_ops, sel_wp.plane, sel_wp.origin)
            except sketch_kernel.SketchKernelError as e:
                raise Unsupported("SKETCH_FACE_GEOMETRY_INVALID", e.message)
            for rg in sel_regions:
                sk.add_face_op(mode, rg)
            return sk
        if method in ("circle", "rect"):
            _reject_kw(node, ("mode",))
            mode_node = _kw(node, "mode")
            mode = "s" if (isinstance(mode_node, ast.Constant) and mode_node.value == "s") else "a"
            if method == "circle":
                if len(node.args) != 1:
                    raise Unsupported("BAD_ARGS", "circle 需要 1 个半径", node)
                r = _num(node.args[0])
                center = sk._shift([0.0, 0.0])
                loop = [{"edges": [{"type": "circle", "center": center, "radius": r}]}]
            else:
                if len(node.args) != 2:
                    raise Unsupported("BAD_ARGS", "rect 需要 2 个尺寸", node)
                w, d = _num(node.args[0]), _num(node.args[1])
                c = sk._shift([0.0, 0.0])
                corners = [[c[0] - w / 2, c[1] - d / 2], [c[0] + w / 2, c[1] - d / 2],
                           [c[0] + w / 2, c[1] + d / 2], [c[0] - w / 2, c[1] + d / 2]]
                loop = [{"edges": [{"type": "line", "a": corners[i],
                                    "b": corners[(i + 1) % 4]} for i in range(4)]}]
            sk.loops.extend(loop)
            sk.add_face_op(mode, loop)
            return sk
        if method == "assemble":
            _reject_kw(node, ("mode", "tag"))
            mode_node = _kw(node, "mode")
            mode = "s" if (isinstance(mode_node, ast.Constant) and mode_node.value == "s") else "a"
            loops = sk.assembled_loops()
            sk.add_face_op(mode, loops)
            sk.chains, sk.cur, sk.cur_pt = [], [], None
            return sk
        raise Unsupported("UNSUPPORTED_METHOD", "不支持的 Sketch 方法 .%s()" % method, node)

    # ---- Faces（3D 选面后的草图链）----
    def _on_faces(self, faces, method, node):
        if method == "finalize":
            return faces
        if method == "reset":
            return _SolidResult(self.b.cmds, self.b.root_var, self.b.vars)
        if method == "extrude":
            _reject_kw(node, ("amount", "both", "taper", "twist"))
            if len(node.args) == 1:
                d = _num(node.args[0])
            elif _kw(node, "amount") is not None:
                d = _num(_kw(node, "amount"))
            else:
                raise Unsupported("BAD_ARGS", "extrude 需要 1 个距离", node)
            if abs(d) < TOL:
                raise Unsupported("ZERO_EXTRUDE", "拉伸距离为 0", node)
            return self.b.add_extrude(faces.wp, d, regions=[faces.loops],
                                      mode=faces.mode, normal_sign=faces.normal_sign)
        sk = _Sketch(faces.wp, face_mode=faces.mode, face_sign=faces.normal_sign,
                     face_ops=[("a", faces.loops)])
        return self._on_sketch(sk, method, node)

    # ---- Solid ----
    def _on_solid(self, solid, method, node):
        if method == "reset":
            return solid
        if method in ("union", "add", "cut"):
            if len(node.args) != 1:
                raise Unsupported("BAD_ARGS", "%s 需要 1 个操作数" % method, node)
            before = len(self.b.cmds)
            other = self.eval_expr(node.args[0])
            emitted = self.b.cmds[before:]
            if isinstance(other, _SolidResult) and len(emitted) == 1:
                # 内联 union(w0.sketch()...extrude(d))：内层 extrude 已落盘一条命令，
                # 不重复追加；cut 只需把 ADD_ 改为 CUT_（并检查基础实体存在）
                c = emitted[0]
                if method == "cut":
                    if not c["op"].startswith("ADD_"):
                        raise Unsupported("UNSUPPORTED_COMPOUND_OPERAND", "cut 操作数非 ADD", node)
                    if len(self.b.cmds) < 2:
                        raise Unsupported("CUT_BEFORE_BASE", "cut 之前没有基础实体", node)
                    c["op"] = "CUT_" + c["op"][4:]
                return _SolidResult(self.b.cmds, self.b.root_var, self.b.vars)
            if isinstance(other, _Faces):
                mode = "sub" if method == "cut" else other.mode
                faces = _Faces(other.wp, other.loops, mode)
                return self.b.add_extrude(faces, 1.0) if False else self._union_faces(faces, method)
            if isinstance(other, _SolidResult):
                if len(other.cmds) != 1:
                    raise Unsupported("UNSUPPORTED_COMPOUND_OPERAND",
                                      "%s 操作数必须为单个图元/草图拉伸" % method, node)
                c = dict(other.cmds[0])
                if method == "cut":
                    if not c["op"].startswith("ADD_"):
                        raise Unsupported("UNSUPPORTED_COMPOUND_OPERAND", "cut 操作数非 ADD", node)
                    c["op"] = "CUT_" + c["op"][4:]
                self.b.emit(c)
                return _SolidResult(self.b.cmds, self.b.root_var, self.b.vars)
            raise Unsupported("UNSUPPORTED_OPERAND", "%s 操作数类型不支持" % method, node)
        if method == "face":
            if not node.args or node.keywords and set(k.arg for k in node.keywords) - {"mode"}:
                raise Unsupported("BAD_ARGS", "face(sketch, mode=...) 参数不合法", node)
            mode_node = _kw(node, "mode")
            sub = isinstance(mode_node, ast.Constant) and mode_node.value == "s"
            wp, sign, _dist = _resolve_face(self.b, self.eval_expr(node.args[0]))
            return _FaceSel(wp, "sub" if sub else "add", normal_sign=sign)
        raise Unsupported("UNSUPPORTED_METHOD", "不支持的实体方法 .%s()" % method, node)

    # ---- FaceSel（.reset().face(sketch, mode='s') 之后的草图/打孔链）----
    def _on_facesel(self, fsel, method, node):
        if method == "reset":
            return _SolidResult(self.b.cmds, self.b.root_var, self.b.vars)
        sk = _Sketch(fsel.wp, face_mode=fsel.mode, face_sign=fsel.normal_sign)
        if method == "sketch":
            if node.args or node.keywords:
                raise Unsupported("BAD_ARGS", "sketch() 不接受参数", node)
            return sk
        res = self._on_sketch(sk, method, node)
        if isinstance(res, _Faces):
            return res
        return sk

    def _union_faces(self, faces, method):
        """union/cut 的操作数是草图时，其深度已在内层 extrude 命令中给出，这里需要回退处理。"""
        raise Unsupported("UNSUPPORTED_OPERAND", "union/cut 直接接收草图（缺 extrude）")

    def assign(self, target, value_node):
        if not isinstance(target, ast.Name):
            raise Unsupported("UNSUPPORTED_TARGET", "只支持简单变量赋值", value_node)
        self.b._target = target.id
        try:
            val = self.eval_expr(value_node)
        finally:
            self.b._target = None
        if isinstance(val, _SolidResult):
            if self.b.root_var is None:
                self.b.root_var = target.id
            elif self.b.root_var != target.id:
                raise Unsupported("UNSUPPORTED_MULTI_ROOT",
                                  "只翻译单根实体链（根 %r，当前 %r）" % (self.b.root_var, target.id),
                                  value_node)
            self.b.vars[target.id] = val
        else:
            self.b.vars[target.id] = val


def translate(code, max_chars=20000):
    """纯 AST 翻译 CAD-Recode Sketch 链；返回与 cadquery_translator.translate 同构的字典。"""
    code = code.strip()
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as e:
        return {"ok": False, "status": "rejected", "code": "CADQUERY_SYNTAX_ERROR",
                "errors": [{"code": "CADQUERY_SYNTAX_ERROR", "lineno": e.lineno,
                            "message": str(e.msg)}],
                "text": "CadQuery 源码语法错误（第 %s 行）：%s" % (e.lineno, e.msg)}
    tr = _SketchTranslator()
    sketch_kernel.reset_repair_log()
    errors = []
    for stmt in tree.body:
        try:
            if isinstance(stmt, ast.Import):
                for a in stmt.names:
                    if a.name == "cadquery" and a.asname == "cq":
                        tr.b.vars["cq"] = "module"
                    else:
                        raise Unsupported("UNSUPPORTED_IMPORT", "只允许 `import cadquery as cq`", stmt)
            elif isinstance(stmt, ast.Assign):
                if len(stmt.targets) != 1:
                    raise Unsupported("UNSUPPORTED_TARGET", "不支持多重赋值", stmt)
                tr.assign(stmt.targets[0], stmt.value)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
                    and isinstance(stmt.value.value, str):
                continue
            else:
                raise Unsupported("UNSUPPORTED_STATEMENT",
                                  "不在白名单内的语句：%s" % type(stmt).__name__, stmt)
        except Unsupported as e:
            errors.append({"code": e.code, "lineno": e.lineno, "col": e.col, "message": e.message})
            break
        except Exception as e:
            errors.append({"code": "TRANSLATOR_INTERNAL_ERROR",
                           "lineno": getattr(stmt, "lineno", None), "message": repr(e)})
            break
    if errors:
        e0 = errors[0]
        return {"ok": False, "status": "rejected", "code": "UNSUPPORTED_CADQUERY",
                "errors": errors, "ops_so_far": len(tr.b.cmds),
                "sketch_repairs": sketch_kernel.repair_log(),
                "text": "Sketch 链不在受控翻译白名单内（%s，第 %s 行）：%s" % (
                    e0["code"], e0["lineno"], e0["message"])}
    if not tr.b.cmds or tr.b.root_var is None:
        return {"ok": False, "status": "rejected", "code": "NO_SOLID_OPERATION",
                "errors": [{"code": "NO_SOLID_OPERATION", "message": "未翻译出任何实体操作"}],
                "text": "未翻译出任何实体操作"}
    program = {"schema": "cadcmd/1", "template": "generic_csg",
               "commands": [{"op": "BUILD_TEMPLATE"}] + tr.b.cmds}
    v = cad_candidate.validate_program(program)
    if not v["ok"]:
        e0 = v["errors"][0]
        return {"ok": False, "status": "rejected", "code": "TRANSLATED_PROGRAM_INVALID",
                "errors": v["errors"], "program": program,
                "text": "翻译结果未通过 cadcmd/1 校验：%s %s" % (e0["code"], e0["message"])}
    repairs = sketch_kernel.repair_log()
    return {"ok": True, "status": "ok", "code": None, "program": program,
            "op_count": len(tr.b.cmds), "ops": [c["op"] for c in tr.b.cmds],
            "root_var": tr.b.root_var, "validation": v, "executed_python": False,
            "translator": "sketch_ast_v1", "repaired": bool(repairs),
            "sketch_repairs": repairs,
            "text": "Sketch 链经纯 AST 白名单翻译为 %d 条 cadcmd/1 命令（%s），未执行任何 Python%s" % (
                len(tr.b.cmds), "→".join(c["op"] for c in tr.b.cmds),
                "；几何修复：%s" % "; ".join(a for rp in repairs for a in rp["actions"])
                if repairs else "")}
