# -*- coding: utf-8 -*-
"""V4.0 build123d 确定性代码路线（差距②补齐）：LLM/通用代码 → AST 白名单 → OCP B-Rep → 四段门禁。

不依赖 CAD-Recode / Text2CAD 的 CC-BY-NC 权重：让本地或通用 LLM 直接写 build123d 参数化代码，
由确定性内核编译、STEP 独立复测、视觉复核与人工确认四段门禁把关。
原则：raw 命中率如实统计，不做事后美化；任一门不过即 fail-closed，auto_release_allowed=False。
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKER = os.path.join(HERE, "_b123d_exec_worker.py")
REQUIRED_CHECKLIST = ("尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全")

try:
    from . import step_verify, visual_judge, solid_metrics
except ImportError:
    import step_verify
    import visual_judge
    import solid_metrics

import importlib.util


def _load_worker():
    spec = importlib.util.spec_from_file_location("_b123d_exec_worker", WORKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WORKER_MOD = _load_worker()


BENCHMARKS = {
    "bracket_L": {
        "title": "L 型安装支架（底板 120x80x10 + 立板 120x10x70 + 4xΦ11 孔）",
        "code": """from build123d import *
import math
base = Box(120, 80, 10)
upright = Box(120, 10, 70).move(Location((0, 35, 40)))
part = base.fuse(upright)
for x in (-45, 45):
    for y in (-25, 25):
        part = part.cut(Cylinder(5.5, 14).move(Location((x, y, 0))))
result = part
""",
    },
    "flange_round": {
        "title": "圆法兰（Φ120x12 + Φ50 中心孔 + 6xΦ9 分布孔 PCD90）",
        "code": """from build123d import *
import math
disk = Cylinder(60, 12)
part = disk.cut(Cylinder(25, 16))
for i in range(6):
    a = 2 * math.pi * i / 6
    x, y = 45 * math.cos(a), 45 * math.sin(a)
    part = part.cut(Cylinder(4.5, 16).move(Location((x, y, 0))))
result = part
""",
    },
    "spacer_tube": {
        "title": "方管隔套（外 60x60x100，壁厚 5）",
        "code": """from build123d import *
outer = Box(60, 60, 100)
inner = Box(50, 50, 104)
result = outer.cut(inner)
""",
    },
    "gusset_plate": {
        "title": "三角筋板（60x50x8 + Φ9 孔）",
        "code": """from build123d import *
import math
tri = Polygon((0, 0), (60, 0), (0, 50))
plate = extrude(tri, 8)
hole = Cylinder(4.5, 12).move(Location((15, 12, 4)))
result = plate.cut(hole)
""",
    },
    "drum_ring": {
        "title": "筛筒环（外 R60 高80 壁厚4 + 12xΦ10 径向孔）",
        "code": """from build123d import *
import math
ring = Cylinder(60, 80).cut(Cylinder(56, 84))
for i in range(12):
    a = 2 * math.pi * i / 12
    drill = Cylinder(5, 20, rotation=(90, 0, -math.degrees(a)))
    drill = drill.move(Location((58 * math.cos(a), 58 * math.sin(a), 0)))
    ring = ring.cut(drill)
result = ring
""",
    },
}


def _deny(reason, code="GATE_BYPASS_DENIED"):
    return {"ok": False, "status": "rejected", "code": code,
            "delivery_gate": "block", "auto_release_allowed": False, "text": reason}


def compile_code(code, out_step, python=None):
    """受控子进程执行 build123d 代码并导出 STEP；返回确定性编译结果。"""
    payload = json.dumps({"code": code, "out_step": out_step, "project_root": ROOT}, ensure_ascii=False)
    cmd = [python or sys.executable, WORKER]
    p = subprocess.run(cmd, input=payload, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    lines = [ln.strip() for ln in (p.stdout or "").splitlines()
             if ln.strip().startswith("RESULT_JSON:")]
    line = lines[-1][len("RESULT_JSON:"):] if lines else ""
    try:
        r = json.loads(line)
    except Exception:
        r = {"ok": False, "status": "failed", "code": "WORKER_PROTOCOL_ERROR",
             "detail": (p.stderr or p.stdout or "")[-400:]}
    r["worker_rc"] = p.returncode
    return r


def route(spec=None, out_dir=None, python=None, vlm_fn=None):
    """四段门禁：代码 → 内核校验 → 视觉复核（数值门前置）→ 人工确认。"""
    spec = spec or {}
    code = spec.get("code", "")
    name = spec.get("name", "b123d_candidate")
    odir = os.path.abspath(out_dir or os.path.join(ROOT, "_v40_verify", "b123d"))
    os.makedirs(odir, exist_ok=True)
    step_path = os.path.join(odir, name + ".step")
    trace = {"name": name, "started": time.strftime("%Y-%m-%d %H:%M:%S")}

    if spec.get("skip_gates"):
        return _deny("skip_gates 不允许跳过四段门禁")
    # 阶段 1：代码来源与静态白名单
    ok_ast, why = WORKER_MOD.ast_check(code)
    trace["stage1_propose"] = {"ok": ok_ast, "code": why, "source": spec.get("source", "caller_code"),
                               "chars": len(code), "auto_release_allowed": False}
    if not ok_ast:
        res = _deny("AST 白名单拒绝：%s" % why, code=why or "AST_REJECTED")
        res["trace"] = trace
        return res
    # 阶段 2：OCP 编译 + STEP 独立复测 + 数值门
    comp = compile_code(code, step_path, python=python)
    trace["stage2_kernel"] = {"compile": comp, "auto_release_allowed": False}
    if not comp.get("ok"):
        res = {"ok": False, "status": "failed", "code": comp.get("code", "COMPILE_FAILED"),
               "delivery_gate": "block", "auto_release_allowed": False,
               "detail": comp.get("detail"), "trace": trace}
        return res
    expect = {}
    if spec.get("expect_bbox"):
        expect["bbox_mm"] = spec["expect_bbox"]
    if spec.get("volume_mm3") is not None:
        expect["volume_mm3"] = float(spec["volume_mm3"])
    sv = step_verify.verify(step_path, expect=expect, python=python)
    sm = solid_metrics.check(step_path, expect=expect, python=python)
    ok_num = bool(sv.get("ok") and sm.get("ok"))
    trace["stage2_kernel"].update({"step_verify": {k: sv.get(k) for k in ("ok", "code", "detail")},
                                   "solid_metrics": {k: sm.get(k) for k in ("ok", "code", "failed")},
                                   "expect": expect})
    if not ok_num:
        res = {"ok": False, "status": "failed", "code": "NUMERIC_GATE_FAILED",
               "delivery_gate": "block", "auto_release_allowed": False,
               "detail": sv.get("detail") or sm.get("detail"), "trace": trace}
        return res
    # 阶段 3：视觉复核（数值门前置）
    views = {}
    for v in ("front", "side", "iso"):
        try:
            p = os.path.join(odir, "%s_%s.png" % (name, v))
            visual_judge.project_step(step_path, view=v, out_png=p)
            views[v] = p if os.path.isfile(p) else None
        except Exception:
            views[v] = None
    visual = None
    if vlm_fn is not None:
        try:
            visual = vlm_fn(views.get("iso") or views.get("front"), spec.get("visual_question", ""))
        except Exception as e:
            visual = {"ok": False, "status": "failed", "code": "VLM_ERROR", "detail": repr(e)[:200]}
    else:
        visual = {"ok": True, "status": "deterministic_proxy", "code": None,
                  "capability": "visual_judge", "detail": "VLM 未接入，使用轮廓/投影确定性代理；不冒称视觉大模型复核"}
    trace["stage3_visual"] = {"views": views, "visual": visual, "auto_release_allowed": False}
    # 阶段 4：人工确认
    checklist = spec.get("checklist") or []
    operator = spec.get("operator", "")
    ok_confirm = bool(operator and all(k in checklist for k in REQUIRED_CHECKLIST))
    trace["stage4_confirm"] = {"operator": operator, "checklist": checklist,
                               "required": list(REQUIRED_CHECKLIST), "ok": ok_confirm,
                               "delivery_gate": "pass" if ok_confirm else "block"}
    return {"ok": ok_confirm, "status": "ok" if ok_confirm else "pending_human_confirmation",
            "code": None if ok_confirm else "HUMAN_CONFIRMATION_REQUIRED",
            "delivery_gate": "pass" if ok_confirm else "block",
            "auto_release_allowed": False, "step": step_path,
            "metrics": {k: comp.get(k) for k in ("solids", "faces", "volume_mm3", "bbox_mm", "elapsed_s")},
            "views": views, "visual": visual, "trace": trace}


def run_benchmark(out_dir=None, measure_only=False):
    """跑 5 个真实基准样例；measure_only=True 时只测真值，不做人工确认。"""
    odir = os.path.abspath(out_dir or os.path.join(ROOT, "_v40_verify", "b123d_bench"))
    os.makedirs(odir, exist_ok=True)
    records = []
    for name, item in BENCHMARKS.items():
        spec = {"code": item["code"], "name": name, "source": "b123d_benchmark"}
        if not measure_only:
            truth = os.path.join(odir, "truth_%s.json" % name)
            if os.path.isfile(truth):
                t = json.load(open(truth, encoding="utf-8"))
                spec.update({"expect_bbox": t["bbox_mm"], "volume_mm3": t["volume_mm3"]})
        r = route(spec, out_dir=os.path.join(odir, name))
        rec = {"id": name, "title": item["title"], "raw_compiled": bool(r.get("metrics")),
               "ok": bool(r.get("metrics")), "status": r.get("status"), "code": r.get("code"),
               "metrics": r.get("metrics"), "detail": r.get("detail")}
        records.append(rec)
    compiled = sum(1 for x in records if x["raw_compiled"])
    return {"ok": compiled == len(BENCHMARKS), "total": len(BENCHMARKS),
            "raw_compiled": compiled, "raw_hit_rate": round(compiled / len(BENCHMARKS), 4),
            "records": records, "out_dir": odir}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--measure-only", action="store_true")
    ap.add_argument("--out-dir", default="")
    a = ap.parse_args()
    print(json.dumps(run_benchmark(a.out_dir or None, measure_only=a.measure_only), ensure_ascii=False, indent=2))
