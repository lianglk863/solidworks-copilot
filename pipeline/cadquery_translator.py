# -*- coding: utf-8 -*-
"""CadQuery Python 源码 → cadcmd/1（generic_csg 模板）受控程序翻译器（V3.9，C 路线）。

为什么需要它：
  CAD-Recode / UniCAD-MLLM 的输出是 CadQuery Python 源码字符串；直接 exec 模型输出
  等于把任意代码执行权交给模型。本模块只做「纯 AST 白名单翻译」：
    - ast.parse 解析，不 compile、不 exec、不 import 模型给出的任何模块；
    - 只识别轴对齐的盒/圆柱 CSG 子集（box / cylinder / circle+extrude / rect+extrude
      以及 cut / union / add 组合，数值必须是字面量算术表达式）；
    - 支持的白名单之外一律 fail-closed 返回 UNSUPPORTED_CADQUERY 并给出节点原因；
    - 输出 generic_csg 程序的每个数值仍是普通 JSON 数字，后续由 cad_candidate
      的 validate_program + OCP 内核 + 视觉判官 + 人工确认四段门禁复核。
覆盖不到的 CadQuery 输出（草图约束、扫掠、倒角、布尔复合体等）有两种合规出路：
  1) 在隔离沙箱（Docker/独立 venv）内执行 CadQuery 并导出 STEP，以「外部 STEP 候选」
     进同一套门禁（不可参数化编辑）；
  2) 交人工在 FreeCAD/CadQuery 环境复核后改写为受控程序。
本模块为自有实现（MIT 许可），仅借鉴 CAD-Recode 公开 README/demo 的「Workplane 链式 CSG」
输出形态，未拷贝其代码（其代码与权重为 CC-BY-NC-4.0，非商用）。
"""
import ast
import math

MAX_CODE_CHARS = 20000
MAX_AST_NODES = 4000
ALLOWED_PLANES = ("XY",)


class _Unsupported(Exception):
    def __init__(self, code, message, node=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.lineno = getattr(node, "lineno", None)
        self.col = getattr(node, "col_offset", None)


class _Frame(object):
    """尚未长出实体的工作平面（XY，沿 Z 偏移）。"""
    kind = "frame"

    def __init__(self, origin=(0.0, 0.0, 0.0), cx=0.0, cy=0.0):
        self.origin = tuple(float(v) for v in origin)
        self.cx = float(cx)
        self.cy = float(cy)

    def moved(self, dx=0.0, dy=0.0, dz=0.0):
        return _Frame((self.origin[0], self.origin[1], self.origin[2] + dz),
                      self.cx + dx, self.cy + dy)

    def center_xyz(self):
        return [self.origin[0] + self.cx, self.origin[1] + self.cy, self.origin[2]]


class _Profile(object):
    """待拉伸的二维截面（circle / rect）。"""
    kind = "profile"

    def __init__(self, shape, dims, frame):
        self.shape = shape  # "circle" | "rect"
        self.dims = tuple(float(v) for v in dims)
        self.frame = frame


class _Prim(object):
    """尚未落盘的单个轴对齐图元。"""
    kind = "prim"

    def __init__(self, geom, frame=None):
        self.geom = geom  # {"op": "box"|"cyl", ...}
        self.frame = frame


class _Solid(object):
    """已按顺序写入 ops 的实体；single_geom 记录它是否只由一条 ADD 图元构成。"""
    kind = "solid"

    def __init__(self, first_index, single_geom=None):
        self.first_index = first_index
        self.single_geom = single_geom


def _finite(v, what, node):
    v = float(v)
    if not math.isfinite(v):
        raise _Unsupported("NON_FINITE_NUMBER", "%s 必须为有限数值" % what, node)
    return v


def _num(node):
    """仅允许字面量数值算术表达式（Constant / UnaryOp / BinOp），禁止 Name/Call/Attribute。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return _finite(node.value, "数值", node)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _num(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult,
                                                            ast.Div, ast.FloorDiv, ast.Pow,
                                                            ast.Mod)):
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
            elif isinstance(node.op, ast.Pow):
                if abs(b) > 8:
                    raise _Unsupported("BAD_NUMBER_EXPR", "幂指数过大", node)
                v = a ** b
            else:
                v = a % b
        except _Unsupported:
            raise
        except Exception as e:
            raise _Unsupported("BAD_NUMBER_EXPR", "数值表达式无法求值：%r" % e, node)
        return _finite(v, "数值表达式", node)
    raise _Unsupported("NON_LITERAL_ARGS",
                       "几何参数必须是字面量数字或数字算术表达式（第 %s 行）" % getattr(node, "lineno", "?"),
                       node)


def _num3(node, what):
    """(x, y, z) 三元字面量；也接受三个独立参数拼出来的 list/tuple。"""
    if not isinstance(node, (ast.Tuple, ast.List)) or len(node.elts) != 3:
        raise _Unsupported("BAD_VECTOR", "%s 必须是三元数组" % what, node)
    return [_num(e) for e in node.elts]


def _kw(call, name, default=None):
    for k in call.keywords:
        if k.arg is None:
            raise _Unsupported("UNSUPPORTED_KWARGS", "不接受 **kwargs 展开", call)
        if k.arg == name:
            return k.value
    return default


def _reject_unknown_kw(call, allowed):
    for k in call.keywords:
        if k.arg is None or k.arg not in allowed:
            raise _Unsupported("UNSUPPORTED_KWARG", "不支持的参数 %r" % (k.arg,), call)


def _center_ok(node):
    """centered 只接受 True 或 (True, True, True)。"""
    if node is None:
        return True
    if isinstance(node, ast.Constant) and node.value is True:
        return True
    if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) == 3:
        return all(isinstance(e, ast.Constant) and e.value is True for e in node.elts)
    raise _Unsupported("UNSUPPORTED_CENTERED",
                       "仅支持 centered=True（或三元全 True）；偏置居中请改用 origin/center", node)


class _Translator(object):
    def __init__(self):
        self.ops = []
        self.vars = {}
        self.root_var = None
        self._assign_target = None
        self._continuing_root = False

    # ---------- 表达式求值 ----------
    def eval_expr(self, node):
        if isinstance(node, ast.Call):
            return self.eval_call(node)
        if isinstance(node, ast.Name):
            if node.id in self.vars:
                v = self.vars[node.id]
                if v.kind == "solid" and node.id == self.root_var:
                    self._continuing_root = True
                return v
            raise _Unsupported("UNKNOWN_NAME", "未定义变量 %r" % node.id, node)
        raise _Unsupported("UNSUPPORTED_EXPR", "不支持的表达式节点 %s" % type(node).__name__, node)

    def eval_call(self, node):
        func = node.func
        if not isinstance(func, ast.Attribute):
            raise _Unsupported("UNSUPPORTED_CALL", "只支持 cq.Workplane(...) 及其链式方法调用", node)
        # cq.Workplane(...)
        if isinstance(func.value, ast.Name) and func.value.id == "cq" and func.attr == "Workplane":
            if func.value.id not in self.vars or self.vars.get("cq") != "module":
                raise _Unsupported("UNKNOWN_NAME", "缺少 `import cadquery as cq` 约定", node)
            return self._new_workplane(node)
        receiver = self.eval_expr(func.value)
        return self.apply_method(receiver, func.attr, node, node.args, node.keywords)

    def _new_workplane(self, call):
        _reject_unknown_kw(call, ("origin",))
        if len(call.args) != 1:
            raise _Unsupported("BAD_ARGS", "cq.Workplane 需要 1 个平面字符串参数（如 'XY'）", call)
        plane_node = call.args[0]
        if not (isinstance(plane_node, ast.Constant) and isinstance(plane_node.value, str)):
            raise _Unsupported("BAD_ARGS", "Workplane 平面必须是字符串字面量", plane_node)
        if plane_node.value not in ALLOWED_PLANES:
            raise _Unsupported("UNSUPPORTED_PLANE",
                               "目前只翻译 'XY' 平面（收到 %r）；其余平面请走沙箱 STEP 或人工" % plane_node.value,
                               plane_node)
        origin_node = _kw(call, "origin")
        origin = _num3(origin_node, "origin") if origin_node is not None else [0.0, 0.0, 0.0]
        return _Frame(origin)

    # ---------- 方法分派 ----------
    def apply_method(self, recv, method, node, args, keywords):
        if recv.kind == "frame":
            return self._on_frame(recv, method, node, args, keywords)
        if recv.kind == "profile":
            return self._on_profile(recv, method, node, args, keywords)
        if recv.kind == "prim":
            return self._on_prim(recv, method, node, args, keywords)
        if recv.kind == "solid":
            return self._on_solid(recv, method, node, args, keywords)
        raise _Unsupported("UNSUPPORTED_RECEIVER", "不支持的调用接收者", node)

    def _on_frame(self, f, method, node, args, keywords):
        if method == "center":
            if len(args) != 2 or keywords:
                raise _Unsupported("BAD_ARGS", "center(x, y) 需要 2 个数值参数", node)
            return f.moved(dx=_num(args[0]), dy=_num(args[1]))
        if method == "workplane":
            _reject_unknown_kw(node, ("offset",))
            if args:
                raise _Unsupported("BAD_ARGS", "workplane() 只支持 offset= 关键字", node)
            off = _kw(node, "offset")
            dz = _num(off) if off is not None else 0.0
            return _Frame((f.origin[0], f.origin[1], f.origin[2] + dz), 0.0, 0.0)
        if method == "box":
            return self._make_box(f, node, args, keywords)
        if method == "cylinder":
            return self._make_cylinder(f, node, args, keywords)
        if method == "circle":
            if len(args) != 1 or keywords:
                raise _Unsupported("BAD_ARGS", "circle(radius) 需要 1 个数值参数", node)
            return _Profile("circle", [_num(args[0])], f)
        if method == "rect":
            if len(args) != 2 or keywords:
                raise _Unsupported("BAD_ARGS", "rect(w, h) 需要 2 个数值参数", node)
            return _Profile("rect", [_num(args[0]), _num(args[1])], f)
        if method in ("cut", "union", "add"):
            # 无实体工作平面上的 union/add 等价于以该图元起模；cut 不允许
            if method == "cut":
                raise _Unsupported("CUT_BEFORE_BASE", "cut() 之前没有基础实体", node)
            if len(args) != 1 or keywords:
                raise _Unsupported("BAD_ARGS", "%s(other) 需要 1 个图元参数" % method, node)
            return self._combine(None, method, args[0], node)
        raise _Unsupported("UNSUPPORTED_METHOD", "不支持的 Workplane 方法 .%s()" % method, node)

    def _make_box(self, f, node, args, keywords):
        _reject_unknown_kw(node, ("length", "width", "height", "centered"))
        vals = [_num(a) for a in args]
        for key in ("length", "width", "height"):
            k_node = _kw(node, key)
            if k_node is not None:
                vals.append(_num(k_node))
        if len(vals) != 3:
            raise _Unsupported("BAD_ARGS", "box 需要 length/width/height 三个数值", node)
        _center_ok(_kw(node, "centered"))
        center = f.center_xyz()
        return _Prim({"op": "box", "size": vals, "center": center}, f)

    def _make_cylinder(self, f, node, args, keywords):
        _reject_unknown_kw(node, ("radius", "height", "centered", "direct", "angle"))
        vals = [_num(a) for a in args]
        for key in ("radius", "height"):
            k_node = _kw(node, key)
            if k_node is not None:
                vals.append(_num(k_node))
        if len(vals) != 2:
            raise _Unsupported("BAD_ARGS", "cylinder 需要 radius/height 两个数值", node)
        _center_ok(_kw(node, "centered"))
        direct = _kw(node, "direct")
        if direct is not None:
            d = _num3(direct, "direct")
            if any(abs(d[i] - t) > 1e-9 for i, t in enumerate((0.0, 0.0, 1.0))):
                raise _Unsupported("UNSUPPORTED_AXIS", "只支持 Z 轴圆柱 direct=(0,0,1)", node)
        ang = _kw(node, "angle")
        if ang is not None and abs(_num(ang) - 360.0) > 1e-9:
            raise _Unsupported("UNSUPPORTED_ANGLE", "只支持整圆 angle=360", node)
        center = f.center_xyz()
        return _Prim({"op": "cyl", "radius": vals[0], "height": vals[1], "axis": "Z",
                      "center": center}, f)

    def _on_profile(self, p, method, node, args, keywords):
        if method != "extrude":
            raise _Unsupported("UNSUPPORTED_METHOD",
                               "截面只支持 .extrude()；不支持 .%s()" % method, node)
        _reject_unknown_kw(node, ("amount", "both", "taper", "twist"))
        vals = [_num(a) for a in args]
        amount_node = _kw(node, "amount")
        if amount_node is not None:
            vals.append(_num(amount_node))
        if len(vals) != 1:
            raise _Unsupported("BAD_ARGS", "extrude 需要 1 个拉伸高度", node)
        for bad in ("both", "taper", "twist"):
            v = _kw(node, bad)
            if v is not None:
                if isinstance(v, ast.Constant) and v.value in (False, 0, 0.0, None):
                    continue
                raise _Unsupported("UNSUPPORTED_EXTRUDE", "不支持 extrude(%s=...)" % bad, node)
        h = vals[0]
        if abs(h) < 1e-9:
            raise _Unsupported("ZERO_EXTRUDE", "extrude 高度不能为 0", node)
        f = p.frame
        c = f.center_xyz()
        c[2] = c[2] + h / 2.0
        if p.shape == "circle":
            return _Prim({"op": "cyl", "radius": p.dims[0], "height": abs(h), "axis": "Z",
                          "center": c}, f)
        return _Prim({"op": "box", "size": [p.dims[0], p.dims[1], abs(h)], "center": c}, f)

    def _on_prim(self, prim, method, node, args, keywords):
        if method in ("cut", "union", "add"):
            solid = self._materialize(prim)
            return self._on_solid(solid, method, node, args, keywords)
        raise _Unsupported("UNSUPPORTED_METHOD",
                           "图元后只支持 cut/union/add 链式调用；不支持 .%s()" % method, node)

    def _on_solid(self, solid, method, node, args, keywords):
        if method not in ("cut", "union", "add"):
            raise _Unsupported("UNSUPPORTED_METHOD",
                               "实体后只支持 cut/union/add；不支持 .%s()" % method, node)
        if len(args) != 1 or keywords:
            raise _Unsupported("BAD_ARGS", "%s(other) 需要 1 个图元参数" % method, node)
        return self._combine(solid, method, args[0], node)

    def _materialize(self, prim):
        self._ensure_single_root(None)
        self.ops.append(self._op_from_geom("ADD", prim.geom))
        return _Solid(len(self.ops) - 1, single_geom=prim.geom)

    def _combine(self, solid, method, arg_node, node):
        operand = self.eval_expr(arg_node)
        geom = None
        if operand.kind == "prim":
            geom = operand.geom
        elif operand.kind == "solid" and operand.single_geom is not None:
            geom = operand.single_geom
        elif operand.kind == "solid":
            raise _Unsupported("UNSUPPORTED_COMPOUND_OPERAND",
                               "cut/union 的操作数必须来自单个 box/cylinder 图元，"
                               "不支持把已累积的复合实体当刀具", node)
        else:
            raise _Unsupported("UNSUPPORTED_OPERAND",
                               "cut/union 的操作数必须是图元，收到 %s" % operand.kind, node)
        prefix = "CUT" if method == "cut" else "ADD"
        if solid is None:
            if method == "cut":
                raise _Unsupported("CUT_BEFORE_BASE", "cut() 之前没有基础实体", node)
            self._ensure_single_root(node)
            self.ops.append(self._op_from_geom(prefix, geom))
            return _Solid(len(self.ops) - 1, single_geom=geom if prefix == "ADD" else None)
        self.ops.append(self._op_from_geom(prefix, geom))
        solid.single_geom = None
        return solid

    def _ensure_single_root(self, node):
        """只允许一条根 CSG 链：已有 ops 时，新追加的 ops 必须沿用 root_var（可改名续写）。"""
        if not self.ops:
            return
        if self._assign_target != self.root_var and not self._continuing_root:
            raise _Unsupported("UNSUPPORTED_MULTI_ROOT",
                               "只翻译单根 CSG 链（已存在根实体 %r，当前赋值目标 %r）；"
                               "多根模型请走沙箱 STEP 候选" % (self.root_var, self._assign_target),
                               node)

    @staticmethod
    def _op_from_geom(prefix, geom):
        if geom["op"] == "box":
            return {"op": prefix + "_BOX", "size": [float(v) for v in geom["size"]],
                    "center": [float(v) for v in geom["center"]]}
        return {"op": prefix + "_CYL", "radius": float(geom["radius"]),
                "height": float(geom["height"]), "axis": "Z",
                "center": [float(v) for v in geom["center"]]}

    # ---------- 语句 ----------
    def assign(self, target, value_node):
        if not isinstance(target, ast.Name):
            raise _Unsupported("UNSUPPORTED_TARGET", "只支持简单变量赋值", value_node)
        before = len(self.ops)
        self._assign_target = target.id
        self._continuing_root = False
        try:
            val = self.eval_expr(value_node)
        finally:
            cont = self._continuing_root
            self._assign_target = None
            self._continuing_root = False
        grew = len(self.ops) > before
        if val.kind == "prim":
            if not grew:
                self._assign_target = target.id
                try:
                    val = self._materialize(val)
                finally:
                    self._assign_target = None
            else:
                val = _Solid(len(self.ops) - 1, single_geom=val.geom)
            grew = True
        if val.kind == "solid":
            if grew:
                if self.root_var is None:
                    self.root_var = target.id
                elif self.root_var != target.id and not cont:
                    raise _Unsupported("UNSUPPORTED_MULTI_ROOT",
                                       "只翻译单根 CSG 链：%r 与根变量 %r 并存" % (
                                           target.id, self.root_var), value_node)
                elif self.root_var != target.id:
                    self.root_var = target.id
        self.vars[target.id] = val


def _validate_with_cad_candidate(program):
    try:
        from . import cad_candidate
    except ImportError:
        import cad_candidate
    return cad_candidate.validate_program(program)


def translate(code, max_chars=MAX_CODE_CHARS):
    """把 CadQuery Python 源码翻译为 cadcmd/1 generic_csg 程序；不执行任何输入代码。

    返回：
      ok / status / code / program / op_count / unsupported / validation / text
    """
    if not isinstance(code, str):
        return {"ok": False, "status": "rejected", "code": "BAD_INPUT",
                "text": "输入必须是 CadQuery 源码字符串"}
    code = code.strip()
    if not code:
        return {"ok": False, "status": "rejected", "code": "EMPTY_CODE", "text": "源码为空"}
    if len(code) > max_chars:
        return {"ok": False, "status": "rejected", "code": "CODE_TOO_LONG",
                "text": "源码长度 %d 超过上限 %d" % (len(code), max_chars)}
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as e:
        return {"ok": False, "status": "rejected", "code": "CADQUERY_SYNTAX_ERROR",
                "errors": [{"code": "CADQUERY_SYNTAX_ERROR", "lineno": e.lineno,
                            "message": str(e.msg)}],
                "text": "CadQuery 源码语法错误（第 %s 行）：%s" % (e.lineno, e.msg)}
    except (RecursionError, MemoryError) as e:
        return {"ok": False, "status": "rejected", "code": "AST_TOO_DEEP",
                "errors": [{"code": "AST_TOO_DEEP", "lineno": None,
                            "message": "表达式嵌套过深：%s" % type(e).__name__}],
                "text": "CadQuery 源码嵌套过深（%s），拒绝解析" % type(e).__name__}
    n_nodes = sum(1 for _ in ast.walk(tree))
    if n_nodes > MAX_AST_NODES:
        return {"ok": False, "status": "rejected", "code": "AST_TOO_LARGE",
                "text": "AST 节点数 %d 超过上限 %d" % (n_nodes, MAX_AST_NODES)}
    # V3.15：真实 CAD-Recode v1.5 输出为 CadQuery 2.6 Sketch 链
    # （Workplane('ZX'|'XY'|'YZ') + .sketch().segment().arc().assemble().finalize()），
    # 路由到纯 AST Sketch 翻译器；旧 CSG 链仍由 _Translator 处理以维持既有契约。
    if ".sketch(" in code or ".arc(" in code:
        try:
            try:
                from . import cadquery_sketch_translator as cst
            except ImportError:
                import cadquery_sketch_translator as cst
            r = cst.translate(code, max_chars=max_chars)
            r["ast_nodes"] = n_nodes
            return r
        except Exception as e:  # 防御：翻译器自身异常不放行
            return {"ok": False, "status": "rejected", "code": "TRANSLATOR_INTERNAL_ERROR",
                    "ast_nodes": n_nodes, "text": "Sketch 翻译器内部异常：%r" % e}
    tr = _Translator()
    errors = []
    for stmt in tree.body:
        try:
            if isinstance(stmt, ast.Import):
                # 只认 `import cadquery as cq`，其余一律拒绝
                for a in stmt.names:
                    if a.name == "cadquery" and a.asname == "cq":
                        tr.vars["cq"] = "module"
                    else:
                        raise _Unsupported("UNSUPPORTED_IMPORT",
                                           "只允许 `import cadquery as cq`，发现 %r" % a.name, stmt)
            elif isinstance(stmt, ast.Assign):
                if len(stmt.targets) != 1:
                    raise _Unsupported("UNSUPPORTED_TARGET", "不支持多重赋值", stmt)
                tr.assign(stmt.targets[0], stmt.value)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
                    and isinstance(stmt.value.value, str):
                continue  # 文档字符串
            else:
                raise _Unsupported("UNSUPPORTED_STATEMENT",
                                   "不在白名单内的语句：%s（禁止函数/循环/导入/exec）" %
                                   type(stmt).__name__, stmt)
        except _Unsupported as e:
            errors.append({"code": e.code, "lineno": e.lineno, "col": e.col,
                           "message": e.message})
            break  # 首个不支持处 fail-closed
        except Exception as e:  # 防御：翻译器自身异常不放大成放行
            errors.append({"code": "TRANSLATOR_INTERNAL_ERROR", "lineno": getattr(stmt, "lineno", None),
                           "message": repr(e)})
            break
    if errors:
        e0 = errors[0]
        return {"ok": False, "status": "rejected", "code": "UNSUPPORTED_CADQUERY",
                "errors": errors, "ops_so_far": len(tr.ops),
                "text": "CadQuery 源码不在受控翻译白名单内（%s，第 %s 行）：%s" % (
                    e0["code"], e0["lineno"], e0["message"])}
    if not tr.ops or tr.root_var is None:
        return {"ok": False, "status": "rejected", "code": "NO_SOLID_OPERATION",
                "errors": [{"code": "NO_SOLID_OPERATION", "message": "未翻译出任何实体操作"}],
                "text": "CadQuery 源码未翻译出任何实体操作"}
    program = {"schema": "cadcmd/1", "template": "generic_csg",
               "commands": [{"op": "BUILD_TEMPLATE"}] + tr.ops}
    v = _validate_with_cad_candidate(program)
    if not v["ok"]:
        e0 = v["errors"][0]
        return {"ok": False, "status": "rejected", "code": "TRANSLATED_PROGRAM_INVALID",
                "errors": v["errors"], "program": program,
                "text": "翻译结果未通过 cadcmd/1 校验：%s %s" % (e0["code"], e0["message"])}
    op_names = [c["op"] for c in tr.ops]
    return {"ok": True, "status": "ok", "code": None, "program": program,
            "op_count": len(tr.ops), "ops": op_names, "root_var": tr.root_var,
            "validation": v, "executed_python": False,
            "text": "CadQuery 源码经纯 AST 白名单翻译为 %d 条 generic_csg 命令（%s），未执行任何 Python" % (
                len(tr.ops), "→".join(op_names))}
