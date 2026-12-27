# -*- coding: utf-8 -*-
"""沙箱子进程 worker：受限 builtins + 导入白名单执行 CadQuery 源码并导出 STEP。

以 `python -I _sandbox_exec_worker.py in.json out.json` 运行；输入/输出均为 JSON 文件。
不信任输入：先在子进程内复查 AST 白名单，再用最小 builtins 命名空间 exec。
"""
import builtins
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "range": range, "len": len, "print": print,
    "round": round, "float": float, "int": int, "str": str, "bool": bool, "list": list,
    "tuple": tuple, "dict": dict, "set": set, "enumerate": enumerate, "zip": zip,
    "sum": sum, "sorted": sorted, "map": map, "filter": filter, "any": any, "all": all,
    "pow": pow, "divmod": divmod, "reversed": reversed, "isinstance": isinstance,
    "ValueError": ValueError, "TypeError": TypeError, "RuntimeError": RuntimeError,
    "Exception": Exception, "IndexError": IndexError, "ZeroDivisionError": ZeroDivisionError,
    "True": True, "False": False, "None": None,
}


def _install_import(reqs):
    real_import = builtins.__import__

    def guarded(name, globals=None, locals=None, fromlist=(), level=0):
        root = name.split(".")[0]
        if level != 0 or (root not in ("cadquery", "math") and name not in ("cadquery", "math")):
            raise ImportError("SANDBOX_IMPORT_DENIED: %s" % name)
        if root == "math":
            return real_import("math")
        import _cq_shim
        if reqs.get("_shim") is None:
            reqs["_shim"] = _cq_shim.make_module()
        return reqs["_shim"]
    return guarded


def _with_result(code):
    """若最后一个语句是表达式，改写成 result = <expr>（CadQuery 常用约定）。"""
    import ast
    tree = ast.parse(code, mode="exec")
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = tree.body.pop()
        assign = ast.Assign(targets=[ast.Name(id="result", ctx=ast.Store())], value=last.value)
        ast.fix_missing_locations(assign)
        tree.body.append(assign)
    return ast.fix_missing_locations(tree)


def run(payload):
    t0 = time.time()
    code = payload.get("code") or ""
    out_step = payload.get("out_step")
    import sandbox_exec
    rv = sandbox_exec.review_code(code)
    if not rv["ok"]:
        v = rv["violations"][0]
        return {"ok": False, "code": "SANDBOX_CODE_REJECTED",
                "error": "%s: %s" % (v["code"], v["message"]), "engine": "ocp_cq_shim_v1"}
    tree = _with_result(code)
    compiled = compile(tree, "<model_output>", "exec")
    reqs = {}
    safe = dict(SAFE_BUILTINS)
    safe["__import__"] = _install_import(reqs)
    env = {"__builtins__": safe, "__name__": "model_output"}
    try:
        exec(compiled, env, env)
    except Exception as e:
        name = type(e).__name__
        msg = str(e)[:300]
        if name == "ShimError":
            code_ = str(msg).split(":")[0] if msg.startswith("CQ_SHIM_") else "CQ_SHIM_UNSUPPORTED"
            return {"ok": False, "code": code_, "error": msg,
                    "engine": "ocp_cq_shim_v1", "elapsed_ms": int((time.time() - t0) * 1000)}
        return {"ok": False, "code": "SANDBOX_EXEC_ERROR", "error": "%s: %s" % (name, msg),
                "trace": traceback.format_exc()[-1200:], "engine": "ocp_cq_shim_v1"}
    result = env.get("result")
    if result is None:
        return {"ok": False, "code": "SANDBOX_NO_RESULT",
                "error": "代码未产出 result（CadQuery 约定变量名 result）"}
    # V3.11：取垫片执行时记录的 CSG 结构 trace（None=不可重建）
    trace = getattr(result, "trace", None) if hasattr(result, "val") else None
    shape = result.val() if hasattr(result, "val") else result
    try:
        import _cq_shim
        stats = _cq_shim.shape_stats(shape)
        if not stats["solids"] or not (stats["volume_mm3"] > 0):
            return {"ok": False, "code": "SANDBOX_EMPTY_SHAPE",
                    "error": "结果实体为空或体积为 0：%s" % stats}
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCP.Interface import Interface_Static
        w = STEPControl_Writer()
        Interface_Static.SetCVal_s("write.step.unit", "MM")
        st = w.Transfer(shape, STEPControl_AsIs)
        written = w.Write(out_step)
        if not (str(st).endswith("IFSelect_RetDone") and str(written).endswith("IFSelect_RetDone")) \
                or not os.path.isfile(out_step):
            return {"ok": False, "code": "SANDBOX_STEP_EXPORT_FAILED",
                    "error": "STEP 导出失败", "stats": stats}
        return {"ok": True, "step": out_step, "stats": stats, "engine": "ocp_cq_shim_v1",
                "trace": trace, "trace_ok": trace is not None,
                "elapsed_ms": int((time.time() - t0) * 1000)}
    except Exception as e:
        return {"ok": False, "code": "SANDBOX_EXPORT_ERROR", "error": repr(e),
                "trace": traceback.format_exc()[-1200:], "engine": "ocp_cq_shim_v1"}


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        payload = json.load(f)
    try:
        r = run(payload)
    except Exception as e:
        r = {"ok": False, "code": "SANDBOX_WORKER_ERROR", "error": repr(e),
             "trace": traceback.format_exc()[-1200:]}
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
