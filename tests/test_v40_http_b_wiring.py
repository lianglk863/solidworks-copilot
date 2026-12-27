# -*- coding: utf-8 -*-
"""V3.8 B 方式 HTTP 服务接入实测：对称双扇配对稳定 + 四段门禁全链路放行。"""
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer

from PIL import Image
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from pipeline import gated_pipeline, visual_judge  # noqa: E402
import neural_infer_server_example as srv_example  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
CAND_PNG = os.path.join(ROOT, "_v40_verify", "pipeline", "candidates",
                        "neural_cad_recode_front.png")
_FALLBACK_PNG = os.path.join(ROOT, "_v39_verify", "pipeline", "candidates",
                             "neural_cad_recode_front.png")
SKIP_PHOTO = pytest.mark.skipif(not os.path.isfile(PHOTO), reason="依赖本机实拍照片（不入库）")


@pytest.mark.skipif(not (os.path.isfile(PHOTO) and os.path.isfile(CAND_PNG)
                         and os.path.isfile(_FALLBACK_PNG)),
                    reason="依赖本机照片与 _v39/_v40 候选渲染图（不入库）")
def test_symmetric_panel_pairing_is_mirror_stable(tmp_path):
    """左右对称双扇门镜像后仍放行且分差 <=0.01；修复前会因选错扇跌到 0.49 被误拒。"""
    src = CAND_PNG
    if not os.path.isfile(src):
        src = os.path.join(ROOT, "_v39_verify", "pipeline", "candidates",
                           "neural_cad_recode_front.png")
    assert os.path.isfile(src), "缺少候选正面渲染样本"
    out_dir = tmp_path / "judge"
    r0 = visual_judge.judge(PHOTO, src, out_dir=str(out_dir), label="orig")
    mir = tmp_path / "mirror_front.png"
    Image.open(src).transpose(Image.FLIP_LEFT_RIGHT).save(mir)
    r1 = visual_judge.judge(PHOTO, str(mir), out_dir=str(out_dir), label="mirror")
    assert r0["metrics"]["panel_pairing"]["candidate_components"] == 2
    assert len(r0["metrics"]["panel_pairing"]["pairs"]) == 4
    assert r0["passed"] is True and r1["passed"] is True
    assert abs(r0["score"] - r1["score"]) <= 0.01
    for r in (r0, r1):
        assert r["metrics"]["teal_iou"] >= 0.70 and r["metrics"]["window_iou"] >= 0.50


@SKIP_PHOTO
def test_http_b_service_full_chain_reaches_human_confirm(tmp_path):
    """HTTP 配置后端候选进门禁，视觉全过且人工四项清单齐备后放行。"""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), srv_example.Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        url = "http://127.0.0.1:%d/infer" % srv.server_address[1]
        cfg = tmp_path / "backends.json"
        cfg.write_text(json.dumps({"backends": [{
            "model": "cad_recode", "endpoint": url, "enabled": True,
            "backend_kind": "http_json", "timeout_s": 30}]}), encoding="utf-8")
        tr = gated_pipeline.run({
            "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
            "upstream_model": "cad_recode", "allow_upstream": True,
            "config_path": str(cfg), "n_candidates": 1,
            "verify_independent_step": False, "human_confirm": False,
        }, out_dir=str(tmp_path / "gate"))
        st1 = tr["stage1"]
        assert st1["neural_candidate_included"] is True
        ad = st1["upstream_adapter"]
        assert ad["backend"]["backend_kind"] == "mock_probe"
        assert ad["is_neural_inference"] is False
        assert tr["delivery_gate"] == "block" and tr["auto_release_allowed"] is False
        rank = {x["id"]: x for x in tr["visual_gate"]["ranking"]}
        assert rank["neural_cad_recode"]["visual_passed"] is True
        assert tr["visual_gate"]["selected_candidate"] == "neural_cad_recode"
        cf = gated_pipeline.confirm_trace(
            tr["trace_path"], "工艺复核-张工",
            list(gated_pipeline.REQUIRED_CHECKLIST), note="HTTP 接线实测放行")
        assert cf["ok"] and cf["delivery_gate"] == "allow", cf
        assert gated_pipeline.run({"skip_gates": True})["code"] == "GATE_BYPASS_DENIED"
    finally:
        srv.shutdown()
        srv.server_close()
