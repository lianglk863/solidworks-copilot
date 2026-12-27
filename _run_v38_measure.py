# -*- coding: utf-8 -*-
"""V3.8 实测脚本：生成式适配边界 / 命令序列失效率修复 / 四段式门禁全链路。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from pipeline import cad_candidate, gated_pipeline, gen_adapter  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
DRUM = r"D:/deliverables/滚筒筛/2026-12-26"
V2_RENDER = DRUM + "/三维效果图/02_正视图.png"
V2_STEP = DRUM + "/滚筒筛.step"
V1_STEP = DRUM + "/备份/V1_初版/滚筒筛.step"
V1_RENDER = os.path.join(ROOT, "benchmarks", "samples", "V1_front.png")
OUT = os.path.join(ROOT, "_v38_verify")


def main():
    os.makedirs(OUT, exist_ok=True)
    sumry = {}

    # 1) 生成式/反求模型适配边界
    cat = gen_adapter.upstream_catalog()
    unavailable = gen_adapter.propose_from_upstream("cad_recode")
    reject_code = gen_adapter.propose_from_upstream(
        "cad_recode", allow_upstream=True, infer_fn=lambda _: "import cadquery as cq")
    sumry["upstream"] = {
        "model_count": len(cat["models"]),
        "runtime_probe": cat["runtime_probe"],
        "propose_status": unavailable["status"], "propose_code": unavailable["code"],
        "unsafe_code_rejected": reject_code.get("code"),
        "vggt_cad_published_invalid_rate": 0.3020,
    }
    print("[1] upstream", sumry["upstream"]["propose_code"],
          "cuda=", cat["runtime_probe"]["cuda"],
          "cq_ok=", cat["runtime_probe"]["cadquery_compatible"], flush=True)

    # 2) 命令序列损坏与有界修复
    fuzz = cad_candidate.fuzz_invalid_rate(n=40)
    sumry["command_sequence"] = fuzz
    print("[2] fuzz", fuzz["text"], flush=True)

    # 3) 四段门禁：本地受控候选 + V2 正对照 + V1 负对照
    prop = cad_candidate.local_propose(
        photo_path=PHOTO, reference_mm=559.0, reference_px=550.0,
        template="drum_screen", n_candidates=2)
    local_progs = [c["program"] for c in prop["candidates"]]
    print("[3] local propose", len(local_progs), prop["basis"], flush=True)
    spec = {
        "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
        "template": "drum_screen", "candidate_programs": local_progs,
        "candidate_files": [
            {"id": "V2_delivered", "step": V2_STEP, "render": V2_RENDER,
             "hypothesis": "人工返工后的 V2 实件（正对照）"},
            {"id": "V1_rework", "step": V1_STEP, "render": V1_RENDER,
             "hypothesis": "V1 初版（负对照）"},
        ],
        "human_confirm": False, "verify_independent_step": True,
    }
    tr = gated_pipeline.run(spec, out_dir=os.path.join(OUT, "pipeline"))
    sumry["gated_no_confirm"] = {
        "status": tr["status"], "delivery_gate": tr["delivery_gate"],
        "kernel_passed": tr["kernel_gate"]["passed"],
        "kernel_rejected": tr["kernel_gate"]["rejected"],
        "visual_ranking": tr["visual_gate"]["ranking"],
        "visual_selected": tr["visual_gate"]["selected_candidate"],
        "scale": tr["visual_gate"]["scale"],
        "human_missing": tr["human_gate"]["missing"],
        "elapsed_s": tr["elapsed_s"],
        "independent_verify": {c["id"]: c.get("independent_step_verify")
                               for c in tr["candidates"]},
        "trace_path": tr["trace_path"],
    }
    print("[4] gated no-confirm", tr["status"], tr["visual_gate"]["ranking"], flush=True)

    # 4) 绕过门禁探针 + 人工确认不完整探针 + 完整人工确认
    bypass = gated_pipeline.run({"skip_gates": True}, out_dir=os.path.join(OUT, "bypass"))
    partial = gated_pipeline.confirm_trace(
        tr["trace_path"], "复核员", ["尺寸与标尺"])
    full = gated_pipeline.confirm_trace(
        tr["trace_path"], "工艺复核-张工",
        ["尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全"],
        note="复核筛筒冲孔、双开门观察窗、559mm 门宽标尺与 BOM，同意放行")
    sumry["gates"] = {
        "bypass": {"code": bypass.get("code"), "delivery_gate": bypass.get("delivery_gate")},
        "partial_confirm": {"ok": partial["ok"], "missing": partial["missing"]},
        "full_confirm": {"ok": full["ok"], "status": full["status"],
                         "delivery_gate": full["delivery_gate"],
                         "approved_by": full.get("approved_by")},
    }
    print("[5] gates", sumry["gates"], flush=True)

    # 5) 无标尺门禁（仅比例模型）
    tr_ratio = gated_pipeline.run({
        "photo_path": PHOTO, "reference_mm": None, "candidate_programs": local_progs[:1],
        "candidate_files": [{"id": "V2_ratio", "step": V2_STEP, "render": V2_RENDER}],
        "human_confirm": True, "operator": "工艺复核-张工",
        "confirm_checklist": list(gated_pipeline.REQUIRED_CHECKLIST),
        "verify_independent_step": False,
    }, out_dir=os.path.join(OUT, "ratio_only"))
    sumry["ratio_only"] = {"status": tr_ratio["status"],
                           "delivery_gate": tr_ratio["delivery_gate"],
                           "absolute_mm_allowed": tr_ratio["visual_gate"]["absolute_mm_allowed"],
                           "model_label": (tr_ratio["visual_gate"]["scale"] or {}).get("model_label")}
    print("[6] ratio only", sumry["ratio_only"], flush=True)

    sumry["ok"] = True
    rp = os.path.join(OUT, "v38_measure.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(sumry, f, ensure_ascii=False, indent=2, default=str)
    print("MEASURE_SAVED", rp, flush=True)


if __name__ == "__main__":
    main()
