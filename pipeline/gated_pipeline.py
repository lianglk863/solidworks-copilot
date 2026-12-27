# -*- coding: utf-8 -*-
"""四段式强制门禁流水线（V3.8）：AI 出候选 → 几何内核校验 → 视觉判官打分 → 人工确认。

核心纪律（结构性强制，不是文档口号）：
  - skip_gates / 自动出图请求一律返回 GATE_BYPASS_DENIED，绝不执行；
  - 生成式神经模型未完成真机接线时返回 needs_adapter 并降级到本地受控候选，
    不伪造神经推理结果；
  - 任何候选未过 OCP B-Rep + 磁盘 STEP 复检不得进入视觉打分；
  - 任何候选未过独立视觉判官数值门不得进入人工确认；
  - 人工确认必须提供 operator 与四项检查清单（尺寸/拓扑/材料工艺/干涉安全），
    缺任一项 delivery_gate='block'、status='pending_human_confirmation'；
  - 无标尺照片强制「仅比例模型，待标定」，阻断绝对毫米交付。

输出完整 pipeline_trace.json，记录每道门的实测数值、失败原因与放行主体。
"""
import copy
import json
import os
import time

try:
    from . import cad_candidate, gen_adapter, visual_judge, photo_scale, benchmark, step_verify
except ImportError:
    import cad_candidate
    import gen_adapter
    import visual_judge
    import photo_scale
    import benchmark
    import step_verify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "_v38_verify", "pipeline")
REQUIRED_CHECKLIST = ("尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全")


def _deny(reason, code="GATE_BYPASS_DENIED"):
    return {"ok": False, "status": "rejected", "code": code,
            "delivery_gate": "block", "auto_release_allowed": False,
            "architecture": "AI出候选 → 几何内核校验 → 视觉判官打分 → 人工确认",
            "text": "门禁拒绝：%s；禁止跳过任一环节自动出图" % reason}


def _stage1_propose(spec, out_dir):
    photo = spec.get("photo_path")
    tpl = spec.get("template", "drum_screen")
    upstream = spec.get("upstream_model")
    adapter_result = None
    if upstream:
        adapter_result = gen_adapter.propose_from_upstream(
            upstream, observation={"photo_path": photo, "reference_mm": spec.get("reference_mm"),
                                   "reference_px": spec.get("reference_px")},
            allow_upstream=bool(spec.get("allow_upstream", False)),
            infer_fn=spec.get("infer_fn"), out_dir=out_dir,
            config_path=spec.get("config_path"),
            commercial_use=bool(spec.get("commercial_use", False)))
    prop = cad_candidate.local_propose(
        photo_path=photo, reference_mm=spec.get("reference_mm"),
        reference_px=spec.get("reference_px"), template=tpl,
        n_candidates=int(spec.get("n_candidates", 3)),
        out_dir=out_dir, view_paths=spec.get("view_paths"),
        extra_programs=spec.get("candidate_programs"))
    cands = []
    if adapter_result and adapter_result.get("program"):
        bk = (adapter_result.get("backend") or {}).get("backend_kind", "unknown")
        cands.append({
            "id": "neural_%s" % (upstream or "model"),
            "kind": "program", "source": "upstream_neural:" + str(bk),
            "hypothesis": "外部/神经候选（%s，%s）" % (
                adapter_result.get("model_name") or upstream,
                adapter_result.get("inference_claim") or ""),
            "program": copy.deepcopy(adapter_result["program"]),
            "validation": adapter_result.get("validation"),
            "is_neural_inference": adapter_result.get("is_neural_inference"),
            "inference_claim": adapter_result.get("inference_claim"),
        })
    for c in prop.get("candidates", []):
        cands.append({"id": c["id"], "kind": "program", "source": c["source"],
                      "hypothesis": c["hypothesis"], "program": c["program"],
                      "validation": c["validation"]})
    for i, cf in enumerate(spec.get("candidate_files") or []):
        cands.append({"id": cf.get("id") or ("file_%02d" % i), "kind": "file",
                      "source": "external_step_render", "hypothesis": cf.get("hypothesis", "外部候选实件"),
                      "step": cf["step"], "render": cf.get("render")})
    return {"stage": "1_propose", "ok": bool(prop.get("ok")),
            "upstream_adapter": adapter_result,
            "neural_candidate_included": bool(cands and cands[0]["source"].startswith("upstream_neural:")),
            "local_proposal": {
                k: v for k, v in prop.items() if k != "candidates"},
            "candidate_count": len(cands), "candidates": cands,
            "auto_release_allowed": False,
            "text": ("候选初模：神经/外部候选 %d 个、本地受控提议 %d 个；生成式模型 %s" % (
                sum(1 for c in cands if c["source"].startswith("upstream_neural:")),
                len(prop.get("candidates", [])),
                ("接线失败降级（%s）" % adapter_result.get("code")) if adapter_result
                else "未指定，默认不伪造神经输出"))}


def _stage2_kernel(trace, out_dir, verify_independent=True):
    cdir = os.path.join(out_dir, "candidates")
    os.makedirs(cdir, exist_ok=True)
    passed, failed = [], []
    for c in trace["candidates"]:
        cid = c["id"]
        if c["kind"] == "program":
            r = cad_candidate.execute_with_repair(
                c["program"], out_dir=cdir, name=cid, export=True)
            final = r["final"]
            c["repair"] = {"raw_ok": r["raw_ok"], "repaired": r["repaired"],
                           "repairs": r["repairs"], "raw_code": r["raw_code"],
                           "final_code": r["final_code"]}
        else:
            final = {"ok": False, "status": "rejected", "failure_code": "STEP_MISSING"}
            if os.path.isfile(c.get("step", "")):
                ks = cad_candidate.kernel_check_step(c["step"])
                final = {"ok": ks["ok"], "status": "ok" if ks["ok"] else "rejected",
                         "failure_code": None if ks["ok"] else ks["code"],
                         "kernel": {"step_roundtrip": ks},
                         "step": os.path.abspath(c["step"]),
                         "text": "外部 STEP 内核检查：%s" % ks["code"]}
        c["kernel_compile"] = {k: v for k, v in final.items() if k != "raw" and k != "validation"}
        if c.get("render"):
            c["render"] = os.path.abspath(c["render"])
        elif final.get("glb"):
            rp = os.path.join(cdir, cid + "_front.png")
            try:
                visual_judge.project_glb(final["glb"], view="front", out_png=rp)
                c["render"] = os.path.abspath(rp)
            except Exception as e:
                c["render_error"] = repr(e)
        elif final.get("step"):
            rp = os.path.join(cdir, cid + "_front.png")
            try:
                visual_judge.project_step(final["step"], view="front", out_png=rp)
                c["render"] = os.path.abspath(rp)
            except Exception as e:
                c["render_error"] = repr(e)
        if final.get("step") and verify_independent:
            iv = step_verify.verify(final["step"])
            c["independent_step_verify"] = {
                "ok": bool(iv.get("ok")), "status": iv.get("status"),
                "code": iv.get("code"), "via": iv.get("via"),
                "detail": iv.get("detail") or iv.get("text")}
        if final["ok"]:
            c["step"] = os.path.abspath(final["step"])
            passed.append(cid)
        else:
            failed.append({"id": cid, "code": final.get("failure_code"),
                           "stage": final.get("stage")})
    trace["kernel_gate"] = {
        "stage": "2_kernel_validate", "ok": len(passed) > 0,
        "passed": passed, "rejected": failed,
        "independent_backend": "隔离 venv 子进程 SimpleCADAPI/OCP" if verify_independent else "disabled",
        "auto_release_allowed": False,
        "text": "几何内核校验：%d/%d 候选通过 B-Rep + 磁盘 STEP 复检%s" % (
            len(passed), len(trace["candidates"]),
            ("；隔离子进程独立复测通过 %d 组" % sum(
                1 for c in trace["candidates"] if (c.get("independent_step_verify") or {}).get("ok")))
            if verify_independent else "")}
    return trace


def _stage3_visual(trace, out_dir, spec):
    photo = spec.get("photo_path")
    view = spec.get("view", "front")
    vdir = os.path.join(out_dir, "visual")
    os.makedirs(vdir, exist_ok=True)
    scale = photo_scale.scale_from_reference(photo, spec.get("reference_mm"),
                                             spec.get("reference_px")) if photo else None
    jdir = os.path.join(vdir, "judge")
    os.makedirs(jdir, exist_ok=True)
    ranked = []
    for c in trace["candidates"]:
        if c["id"] not in trace["kernel_gate"]["passed"]:
            c["visual"] = {"passed": False, "skipped": "kernel_gate_failed"}
            continue
        if photo and c.get("render") and os.path.isfile(c["render"]):
            vj = visual_judge.judge(photo, c["render"], c.get("step"), view=view,
                                    thresholds=spec.get("visual_thresholds"),
                                    anchor_specs=spec.get("visual_anchors"),
                                    out_dir=jdir, label=c["id"])
            c["visual"] = {k: vj.get(k) for k in ("ok", "passed", "score", "delivery_gate",
                                                  "metrics", "checks", "heatmaps", "text",
                                                  "mirror_verified", "chirality_status",
                                                  "anchor_status")}
        else:
            c["visual"] = {"passed": False, "status": "needs_input",
                           "text": "缺少照片或候选渲染图，无法视觉判分"}
        if spec.get("gt_step") and c.get("step"):
            try:
                c["geometry"] = benchmark.geometry_metrics(spec["gt_step"], c["step"])
            except Exception as e:
                c["geometry"] = {"ok": False, "error": repr(e)}
        rank = float(c["visual"].get("score") or 0.0)
        if c.get("geometry", {}).get("ok"):
            rank += 0.05
        ranked.append({"id": c["id"], "rank_score": round(rank, 4),
                       "visual_passed": bool(c["visual"].get("passed")),
                       "score": c["visual"].get("score")})
    ranked.sort(key=lambda x: -x["rank_score"])
    visual_ok = any(x["visual_passed"] for x in ranked)
    selected = ranked[0]["id"] if ranked else None
    absolute_ok = bool(scale and scale.get("absolute_mm_allowed"))
    trace["visual_gate"] = {
        "stage": "3_visual_judge", "ok": visual_ok,
        "ranking": ranked, "selected_candidate": selected,
        "scale": ({k: scale.get(k) for k in ("scale_status", "model_label",
                                             "delivery_gate", "absolute_mm_allowed",
                                             "scale_mm_per_px")} if scale else None),
        "absolute_mm_allowed": absolute_ok,
        "delivery_gate": "allow" if visual_ok and absolute_ok else "block",
        "auto_release_allowed": False,
        "text": "视觉判官：%d 组通过数值门，最优 %s（%.4f）；标尺 %s" % (
            sum(1 for x in ranked if x["visual_passed"]), selected,
            ranked[0]["rank_score"] if ranked else 0.0,
            "已定标" if absolute_ok else "仅比例模型，待标定")}
    return trace


def _stage4_human(trace, spec):
    req = spec.get("human_confirm") is True
    operator = str(spec.get("operator") or "").strip()
    checklist = spec.get("confirm_checklist") or []
    missing = []
    if not req:
        missing.append("human_confirm=True（人工显式确认）")
    if not operator:
        missing.append("operator（确认人签名）")
    for item in REQUIRED_CHECKLIST:
        if not any(item in str(x) for x in checklist):
            missing.append("检查项「%s」" % item)
    prior_ok = (trace["kernel_gate"]["ok"] and trace["visual_gate"]["ok"]
                and trace["visual_gate"]["absolute_mm_allowed"])
    allow = prior_ok and not missing
    trace["human_gate"] = {
        "stage": "4_human_confirm", "ok": allow,
        "required_checklist": list(REQUIRED_CHECKLIST),
        "provided_checklist": checklist, "operator": operator or None,
        "note": spec.get("confirm_note"), "missing": missing,
        "prior_gates_passed": prior_ok,
        "delivery_gate": "allow" if allow else "block",
        "auto_release_allowed": False,
        "text": ("人工确认齐备，放行候选 %s（确认人：%s）；仍须按企业流程归档"
                 % (trace["visual_gate"]["selected_candidate"], operator)) if allow
                else ("等待人工确认或前序门禁未过：%s" % ("；".join(missing) if missing
                      else "几何内核/视觉判官/标尺门禁未全过"))}
    return trace


def run(spec=None, out_dir=None):
    """执行四段式门禁；任何阶段失败都不得自动出图。"""
    spec = spec or {}
    if spec.get("skip_gates") or spec.get("auto_release"):
        return _deny("请求 skip_gates / auto_release 自动出图")
    out_dir = out_dir or spec.get("out_dir") or DEFAULT_OUT
    os.makedirs(out_dir, exist_ok=True)
    t0 = time.time()
    trace = {
        "ok": False, "status": "running", "version": "3.13.0",
        "architecture": "AI出候选 → 几何内核校验 → 视觉判官打分 → 人工确认",
        "auto_release_allowed": False, "delivery_gate": "block",
        "input": {k: v for k, v in spec.items() if k not in ("infer_fn", "candidate_programs")},
        "out_dir": os.path.abspath(out_dir), "stages": []}
    s1 = _stage1_propose(spec, out_dir)
    trace["stage1"] = {k: v for k, v in s1.items() if k != "candidates"}
    trace.update(s1)
    trace = _stage2_kernel(trace, out_dir,
                           verify_independent=bool(spec.get("verify_independent_step", True)))
    trace = _stage3_visual(trace, out_dir, spec)
    trace = _stage4_human(trace, spec)
    trace["stages"] = ["1_propose", "2_kernel_validate", "3_visual_judge", "4_human_confirm"]
    trace["delivery_gate"] = trace["human_gate"]["delivery_gate"]
    trace["status"] = "ok" if trace["human_gate"]["ok"] else "pending_human_confirmation" \
        if (trace["kernel_gate"]["ok"] and trace["visual_gate"]["ok"]) else "rejected"
    trace["ok"] = trace["human_gate"]["ok"]
    trace["elapsed_s"] = round(time.time() - t0, 1)
    trace["honest_boundary"] = [
        "生成式模型未接线前仅输出本地受控候选，不伪造神经推理结果",
        "视觉判官仍为包围盒相似归一化 + 主色面板/观察窗代理特征",
        "无标尺照片强制「仅比例模型，待标定」，阻断绝对毫米交付",
        "人工确认只记录责任人/清单证据，不替代企业投产签审流程",
    ]
    rp = os.path.join(out_dir, "pipeline_trace.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(trace, f, ensure_ascii=False, indent=2, default=str)
    trace["trace_path"] = os.path.abspath(rp)
    trace["text"] = "四段门禁：候选 %d → 内核通过 %d → 视觉通过 %d → 人工确认 %s" % (
        trace["stage1"]["candidate_count"], len(trace["kernel_gate"]["passed"]),
        sum(1 for x in trace["visual_gate"]["ranking"] if x["visual_passed"]),
        "放行" if trace["ok"] else "阻断/待确认")
    return trace


def confirm_trace(trace_path, operator, checklist, note=""):
    """在已通过的流水线证据上补盖人工确认章；前序门未过则拒绝盖章。"""
    with open(trace_path, "r", encoding="utf-8") as f:
        tr = json.load(f)
    if not (tr.get("kernel_gate", {}).get("ok") and tr.get("visual_gate", {}).get("ok")
            and tr.get("visual_gate", {}).get("absolute_mm_allowed")):
        return {"ok": False, "status": "rejected", "delivery_gate": "block",
                "code": "PRIOR_GATES_NOT_PASSED",
                "text": "前序几何内核/视觉判官/标尺门禁未全过，拒绝人工放行"}
    spec = {"human_confirm": True, "operator": operator, "confirm_checklist": checklist,
            "confirm_note": note}
    out = os.path.dirname(os.path.abspath(trace_path))
    tr2 = _stage4_human(tr, spec)
    tr2["delivery_gate"] = tr2["human_gate"]["delivery_gate"]
    tr2["status"] = "ok" if tr2["human_gate"]["ok"] else "pending_human_confirmation"
    tr2["ok"] = tr2["human_gate"]["ok"]
    with open(trace_path, "w", encoding="utf-8") as f:
        json.dump(tr2, f, ensure_ascii=False, indent=2, default=str)
    return {"ok": tr2["ok"], "status": tr2["status"], "delivery_gate": tr2["delivery_gate"],
            "missing": tr2["human_gate"]["missing"], "approved_by": operator if tr2["ok"] else None,
            "text": tr2["human_gate"]["text"]}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="JSON 规格文件")
    args = ap.parse_args()
    with open(args.spec, "r", encoding="utf-8") as f:
        s = json.load(f)
    r = run(s)
    print(json.dumps({k: r.get(k) for k in ("ok", "status", "delivery_gate", "trace_path", "text")},
                     ensure_ascii=False, indent=2))
