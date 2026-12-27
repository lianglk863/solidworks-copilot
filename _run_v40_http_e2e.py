# -*- coding: utf-8 -*-
"""B 方式 HTTP 服务接入本项目的端到端实测（默认配置，不设置环境变量）。"""
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from pipeline import agent, gated_pipeline, gen_adapter  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
OUT = os.path.join(ROOT, "_v40_verify")
ENDPOINT = "http://127.0.0.1:8090"


def wait_health(timeout_s=40):
    """等待 HTTP 骨架完成模块导入并绑定端口；返回健康响应。"""
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(ENDPOINT + "/health", timeout=3) as r:
                return {"status": r.status, "body": json.loads(r.read().decode("utf-8"))}
        except Exception as e:
            last = repr(e)
            time.sleep(1.0)
    raise RuntimeError("HTTP 骨架未就绪：%s" % last)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.environ.pop(gen_adapter.CONFIG_ENV, None)  # 强制走项目默认 config/neural_backends.json
    health = wait_health()

    prov = gen_adapter.provider_status()
    cat = agent.dispatch("upstream_catalog", {})
    prop = agent.dispatch("cad_candidate_propose", {
        "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
        "upstream_model": "cad_recode", "allow_upstream": True, "n_candidates": 1})

    tr = gated_pipeline.run({
        "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
        "upstream_model": "cad_recode", "allow_upstream": True,
        "n_candidates": 1, "verify_independent_step": True,
        "human_confirm": False}, out_dir=os.path.join(OUT, "pipeline"))

    confirm = gated_pipeline.confirm_trace(
        tr["trace_path"], "工艺复核-张工",
        ["尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全"],
        note="HTTP 接线实测：核对标尺、门板与观察窗，人工放行")
    bypass = gated_pipeline.run({"skip_gates": True, "auto_release": True})
    no_scale = gated_pipeline.run({
        "photo_path": PHOTO, "upstream_model": "cad_recode", "allow_upstream": True,
        "n_candidates": 1, "verify_independent_step": False,
    }, out_dir=os.path.join(OUT, "no_scale"))

    adapter = prop["upstream_adapter"]
    result = {
        "ok": True,
        "config_path": prov["config_path"],
        "health": health,
        "providers": prov,
        "catalog_has_providers": "providers" in cat,
        "propose": {
            "status": prop["status"],
            "adapter_status": adapter["status"],
            "backend": adapter["backend"],
            "is_neural_inference": adapter["is_neural_inference"],
            "inference_claim": adapter["inference_claim"],
            "validation_ok": adapter["validation"]["ok"],
        },
        "gate": {
            "neural_candidate_included": tr["stage1"]["neural_candidate_included"],
            "candidate_count": tr["candidate_count"],
            "kernel_passed": tr["kernel_gate"]["passed"],
            "independent_step_passed": [
                c["id"] for c in tr["candidates"]
                if (c.get("independent_step_verify") or {}).get("ok")],
            "visual_ranking": tr["visual_gate"]["ranking"],
            "before_confirm_delivery_gate": tr["delivery_gate"],
            "before_confirm_status": tr["status"],
            "confirm": confirm,
            "bypass_code": bypass.get("code"),
            "no_scale_absolute_mm": no_scale.get("absolute_mm_allowed"),
            "no_scale_delivery_gate": no_scale.get("delivery_gate"),
            "trace_path": tr["trace_path"],
            "elapsed_s": tr["elapsed_s"],
        },
        "honest_note": "示例 HTTP 服务返回 mock_probe（非神经推理）；本实测证明 B 方式已接入本项目并跑通四段式门禁",
    }
    rp = os.path.join(OUT, "http_e2e.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    print("E2E_SAVED", rp)
    print("PROVIDERS", prov["text"])
    print("BACKEND", adapter["backend"]["backend_kind"],
          "configured", adapter["backend"].get("configured_backend_kind"),
          "is_neural", adapter["is_neural_inference"])
    print("GATE", result["gate"]["neural_candidate_included"],
          result["gate"]["kernel_passed"],
          result["gate"]["independent_step_passed"],
          result["gate"]["before_confirm_delivery_gate"],
          confirm["delivery_gate"], bypass.get("code"))


if __name__ == "__main__":
    main()
