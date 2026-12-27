# -*- coding: utf-8 -*-
"""参数系列派生（V3.5，补足不足 4：改参数即重生成 + 派生系列）。

同一模板给定 base_params 与若干 variants，逐个无头重生成 STEP/GLB，
输出参数差异与数值对照表；每个成员都过 step_verify 独立复测。
"""
import os
try:
    from . import oss_build
except ImportError:
    import oss_build

# 市场调研 TCQY 系列（与《市场调研与配件参数清单》对应，仅作参数化派生演示）
TCQY_SERIES = {
    "template": "drum_screen",
    "base_params": {"body_z0": 430.0, "top_cut": 290.0, "hole_r": 5.0,
                    "hole_cols": 48, "hole_rows": 8},
    "variants": [
        {"name": "TCQY63", "params": {"body_w": 760, "body_d": 900, "drum_od": 630, "drum_len": 680, "drum_z": 790}},
        {"name": "TCQY80", "params": {"body_w": 1000, "body_d": 1000, "drum_od": 800, "drum_len": 950, "drum_z": 930}},
        {"name": "TCQY100", "params": {"body_w": 1120, "body_d": 1100, "drum_od": 1000, "drum_len": 1100, "drum_z": 1030}},
    ],
}


def derive(spec, out_dir=None, verify=True):
    tpl = spec.get("template", "")
    if tpl not in oss_build.TEMPLATES:
        return {"ok": False, "status": "needs_input", "code": "UNKNOWN_TEMPLATE",
                "text": "未知模板 %r，可选：%s" % (tpl, ", ".join(oss_build.TEMPLATES))}
    variants = spec.get("variants") or []
    if not variants:
        return {"ok": False, "status": "needs_input", "text": "variants 至少需要 1 个变体"}
    out_dir = out_dir or os.getcwd()
    base = dict(oss_build.DEFAULTS[tpl])
    base.update(spec.get("base_params") or {})
    rows, all_ok = [], True
    for var in variants[:12]:
        name = var.get("name") or ("variant_%02d" % (len(rows) + 1))
        p = dict(base)
        p.update(var.get("params") or {})
        r = oss_build.build({"template": tpl, "params": p, "name": name,
                             "verify": verify}, out_dir=os.path.join(out_dir, name), verify=verify)
        ok = bool(r.get("ok"))
        all_ok = all_ok and ok
        rows.append({
            "name": name, "ok": ok, "params": var.get("params") or {},
            "metrics": r.get("metrics"), "step": r.get("step"), "glb": r.get("glb"),
            "step_verify": r.get("step_verify"),
            "error": None if ok else r.get("text"),
        })
    changed = sorted({k for row in rows for k in row["params"]})
    return {
        "ok": all_ok, "status": "ok" if all_ok else "failed",
        "template": tpl, "count": len(rows), "variants": rows,
        "varying_keys": changed,
        "text": "派生 %d 个 %s 变体（%s）：%s" % (
            len(rows), tpl, ", ".join(changed),
            "全部通过 STEP 独立复测" if all_ok else "部分失败，详见 variants[].error"),
    }


if __name__ == "__main__":
    import json, sys
    print(json.dumps(derive(TCQY_SERIES, sys.argv[1] if len(sys.argv) > 1 else os.getcwd()),
                     ensure_ascii=False, indent=2))
