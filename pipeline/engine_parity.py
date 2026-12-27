# -*- coding: utf-8 -*-
"""双引擎一致性校验（V3.15，收敛 B/C 清单矛盾 6）。

同一份 CadQuery 源码：
  A 支线：cadquery_translator（纯 AST）→ cadcmd/1 → cad_candidate._compile_shape
          （build123d / OCP 8.0.1 主内核）
  B 支线：sandbox_exec.execute_cadquery → _cq_shim（OCP 直连垫片 + sketch_kernel）
比较体积与包围盒相对差；任一失败如实返回 parity_ok=False 与失败原因，不猜测、不放行。
"""
import os

try:
    from . import cad_candidate, cadquery_translator, sandbox_exec
except ImportError:
    import cad_candidate
    import cadquery_translator
    import sandbox_exec

TOL_REL = 0.005


def check(code, out_dir=None, name="parity", isolation="process"):
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    result = {
        "ok": False, "parity_ok": False, "relative_diff": None,
        "engine_a": "build123d+OCP(cadcmd/1)", "engine_b": "ocp_cq_shim_v2",
        "translator": None, "compile": None, "sandbox": None,
        "auto_release_allowed": False,
    }
    tr = cadquery_translator.translate(code)
    result["translator"] = {"ok": bool(tr.get("ok")), "code": tr.get("code"),
                            "ops": tr.get("ops"), "text": tr.get("text")}
    if not tr.get("ok"):
        result["code"] = "PARITY_TRANSLATE_FAILED"
        result["text"] = "翻译支线拒绝：%s" % tr.get("text")
        return result
    comp = cad_candidate.compile_program(tr["program"], out_dir=os.path.join(out_dir, "a"),
                                         name=name + "_a", export=False)
    ka = comp.get("kernel") or {}
    result["compile"] = {"ok": bool(comp.get("ok")), "code": comp.get("failure_code"),
                         "volume_mm3": ka.get("volume_mm3"), "bbox_mm": ka.get("bbox_mm")}
    if not comp.get("ok"):
        result["code"] = "PARITY_COMPILE_FAILED"
        result["text"] = "翻译支线内核编译失败：%s" % comp.get("text")
        return result
    sb = sandbox_exec.execute_cadquery(code, out_dir=os.path.join(out_dir, "b"),
                                       name=name + "_b", isolation=isolation)
    st = sb.get("stats") or {}
    kb = sb.get("kernel") or {}
    result["sandbox"] = {"ok": bool(sb.get("ok")), "code": sb.get("code"),
                         "volume_mm3": st.get("volume_mm3") or kb.get("volume_mm3"),
                         "bbox_mm": st.get("bbox_mm"),
                         "isolation": (sb.get("isolation") or {}).get("level")}
    if not sb.get("ok"):
        result["code"] = "PARITY_SANDBOX_FAILED"
        result["text"] = "沙箱支线执行失败：%s" % sb.get("text")
        return result
    va, vb = float(ka.get("volume_mm3") or 0.0), float(result["sandbox"]["volume_mm3"] or 0.0)
    rel = abs(va - vb) / va if va > 0 else 1.0
    ba, bb = ka.get("bbox_mm") or [], result["sandbox"]["bbox_mm"] or []
    bbox_diff = max([abs(float(x) - float(y)) for x, y in zip(ba, bb)] or [1.0]) if len(ba) == len(bb) == 3 else 1.0
    result["relative_diff"] = round(rel, 8)
    result["bbox_max_diff_mm"] = round(bbox_diff, 4)
    ok = rel <= TOL_REL and bbox_diff <= max(0.5, 0.005 * max(ba or [1.0]))
    result["ok"] = ok
    result["parity_ok"] = ok
    result["code"] = "ok" if ok else "PARITY_MISMATCH"
    result["text"] = ("双引擎体积一致：A %.3f mm³ vs B %.3f mm³（相对差 %.2e）；"
                      "包围盒最大差 %.3f mm" % (va, vb, rel, bbox_diff)) if ok else \
                     ("双引擎几何不一致：A %.3f vs B %.3f mm³（相对差 %.2e），"
                      "包围盒最大差 %.3f mm，拒绝放行" % (va, vb, rel, bbox_diff))
    return result


if __name__ == "__main__":
    import json
    import sys
    code = sys.stdin.read()
    print(json.dumps(check(code), ensure_ascii=False, indent=2))
