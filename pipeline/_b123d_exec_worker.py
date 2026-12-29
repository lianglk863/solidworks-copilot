# -*- coding: utf-8 -*-
"""build123d 代码受控执行子进程：AST 白名单 → 受限命名空间 → OCP STEP 导出。

由 pipeline/b123d_route.py 通过 stdin JSON 驱动；禁止任何文件/网络/进程/反射操作。
输出统一以 RESULT_JSON: 为前缀，避免 OCCT C++ 层直接写 stdout 干扰协议。
"""
import ast
import io
import json
import math
import sys
import time
import contextlib

ALLOWED_MODULES = {"build123d", "math"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input",
                   "globals", "locals", "vars", "getattr", "setattr", "delattr",
                   "breakpoint", "help", "exit", "quit", "dir", "type"}
MAX_CHARS = 20000
MAX_NODES = 4000

try:
    import build123d as _b3d  # noqa: F401
    from build123d import *  # noqa: F401,F403
except Exception:
    pass


def emit(obj):
    print("RESULT_JSON:" + json.dumps(obj, ensure_ascii=False))


def ast_check(code):
    if not isinstance(code, str) or not code.strip():
        return False, "EMPTY_CODE"
    if len(code) > MAX_CHARS:
        return False, "CODE_TOO_LONG"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return False, "SYNTAX_ERROR:%s" % e
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        return False, "AST_TOO_LARGE"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    return False, "IMPORT_DENIED:%s" % alias.name
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod not in ALLOWED_MODULES:
                return False, "IMPORT_FROM_DENIED:%s" % node.module
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if name in FORBIDDEN_CALLS or name.startswith("__"):
                return False, "CALL_DENIED:%s" % name
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                return False, "ATTR_DENIED:%s" % node.attr
        elif isinstance(node, (ast.Global, ast.Nonlocal, ast.With, ast.AsyncWith, ast.AsyncFor,
                               ast.AsyncFunctionDef, ast.Yield, ast.YieldFrom, ast.Await)):
            return False, "STMT_DENIED:%s" % type(node).__name__
    return True, None


def extract_shape(ns):
    for key in ("result", "part", "solid", "shape", "model", "wp"):
        obj = ns.get(key)
        if obj is None:
            continue
        if hasattr(obj, "wrapped"):
            return obj
        if hasattr(obj, "val") and hasattr(obj.val(), "wrapped"):
            return obj.val()
        if isinstance(obj, (list, tuple)):
            from build123d import Compound
            items = []
            for x in obj:
                if hasattr(x, "wrapped"):
                    items.append(x.wrapped)
                elif hasattr(x, "val") and hasattr(x.val(), "wrapped"):
                    items.append(x.val().wrapped)
            if items:
                return Compound(items)
    return None


def main():
    req = json.load(sys.stdin)
    code = req.get("code", "")
    out_step = req.get("out_step", "")
    ok, why = ast_check(code)
    if not ok:
        emit({"ok": False, "status": "rejected", "code": why, "auto_release_allowed": False})
        return
    t0 = time.time()
    try:
        import build123d as b3d  # noqa: F401
    except Exception as e:
        emit({"ok": False, "status": "failed", "code": "BACKEND_UNAVAILABLE", "detail": repr(e)[:300]})
        return
    _real_import = __import__

    def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        top = (name or "").split(".")[0]
        if top not in ALLOWED_MODULES:
            raise ImportError("IMPORT_DENIED:%s" % name)
        return _real_import(name, globals, locals, fromlist, level)

    safe_builtins = {"__import__": _safe_import}
    for _k in ("abs", "all", "any", "bool", "dict", "enumerate", "float", "int",
               "isinstance", "len", "list", "max", "min", "range", "round", "set",
               "sorted", "str", "sum", "tuple", "zip", "True", "False", "None"):
        _v = getattr(__builtins__, _k, None)
        if _v is not None:
            safe_builtins[_k] = _v
    ns = {"__builtins__": safe_builtins, "math": math}
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exec(compile(code, "<b123d_route>", "exec"), ns)
        shape = extract_shape(ns)
        if shape is None:
            emit({"ok": False, "status": "failed", "code": "NO_SHAPE_RETURNED",
                  "detail": "代码执行完但 result/part/solid/shape/model/wp 均未产生几何"})
            return
        solids = shape.solids() if hasattr(shape, "solids") else []
        faces = shape.faces() if hasattr(shape, "faces") else []
        bb = shape.bounding_box()
        vol = float(sum(s.volume for s in solids)) if solids else float(getattr(shape, "volume", 0.0))
        sys.path.insert(0, req.get("project_root", ""))
        from oss_build import export_step_ocp
        exported = export_step_ocp(shape, out_step)
        if not exported:
            emit({"ok": False, "status": "failed", "code": "STEP_EXPORT_FAILED"})
            return
        emit({"ok": True, "status": "ok", "code": None,
              "solids": len(solids), "faces": len(faces),
              "volume_mm3": round(vol, 4),
              "bbox_mm": [round(float(v), 4) for v in bb.size],
              "elapsed_s": round(time.time() - t0, 3),
              "step": out_step})
    except Exception as e:
        emit({"ok": False, "status": "failed", "code": "EXECUTION_FAILED",
              "detail": repr(e)[:400], "stdout": buf.getvalue()[-400:]})


if __name__ == "__main__":
    main()
