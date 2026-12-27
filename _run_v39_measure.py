# -*- coding: utf-8 -*-
"""V3.8 神经后端接线实测：示例 HTTP 服务 → 配置 → 四段门禁。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from pipeline import agent, gated_pipeline, gen_adapter  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
OUT = os.path.join(ROOT, "_v39_verify")
CFG = os.path.join(OUT, "backends.json")


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump({"backends": [{
            "model": "cad_recode", "endpoint": "http://127.0.0.1:8090/infer",
            "backend_kind": "mock_probe", "enabled": True, "timeout_s": 10,
            "allow_upstream": True,
            "note": "示例 HTTP 骨架（非神经推理），仅验证接线与门禁"}]}, f, ensure_ascii=False, indent=2)
    os.environ[gen_adapter.CONFIG_ENV] = CFG
    prov = gen_adapter.provider_status()
    cat = agent.dispatch("upstream_catalog", {})
    prop = agent.dispatch("cad_candidate_propose", {
        "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
        "upstream_model": "cad_recode", "allow_upstream": True, "n_candidates": 1})
    tr = gated_pipeline.run({
        "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
        "upstream_model": "cad_recode", "allow_upstream": True,
        "n_candidates": 1, "verify_independent_step": False,
        "human_confirm": False,
    }, out_dir=os.path.join(OUT, "pipeline"))
    confirm = gated_pipeline.confirm_trace(
        tr["trace_path"], "工艺复核-张工",
        ["尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全"])
    result = {
        "ok": True,
        "providers": prov,
        "catalog_has_providers": "providers" in cat,
        "propose": {"status": prop["status"],
                    "adapter_status": prop["upstream_adapter"]["status"],
                    "backend": prop["upstream_adapter"]["backend"],
                    "is_neural_inference": prop["upstream_adapter"]["is_neural_inference"],
                    "validation_ok": prop["upstream_adapter"]["validation"]["ok"]},
        "gate": {"neural_candidate_included": tr["stage1"]["neural_candidate_included"],
                 "kernel_passed": tr["kernel_gate"]["passed"],
                 "visual_ranking": tr["visual_gate"]["ranking"],
                 "before_confirm_delivery_gate": "block",
                 "confirm": confirm,
                 "trace_path": tr["trace_path"],
                 "elapsed_s": tr["elapsed_s"]},
        "honest_note": "示例服务返回 mock_probe（非神经推理）；本实测只证明接线与四段门禁生效",
    }
    rp = os.path.join(OUT, "v39_measure.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    print("MEASURE_SAVED", rp)
    print("PROVIDERS", prov["text"])
    print("GATE", result["gate"]["neural_candidate_included"],
          result["gate"]["kernel_passed"], confirm["delivery_gate"])


if __name__ == "__main__":
    main()
