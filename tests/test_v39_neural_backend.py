# -*- coding: utf-8 -*-
"""V3.8 神经后端接线口实测：进程内注册 / HTTP 配置 / 候选进四段门禁。"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pipeline import agent, cad_candidate, gated_pipeline, gen_adapter  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
SKIP_PHOTO = pytest.mark.skipif(not os.path.isfile(PHOTO), reason="依赖本机实拍照片（不入库）")


class _MockHandler(BaseHTTPRequestHandler):
    def _send(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n).decode("utf-8"))
        if req.get("observation", {}).get("mode") == "unsafe":
            self._send({"program": "import cadquery as cq"})
            return
        prog = cad_candidate.default_program("drum_screen")
        self._send({"program": prog, "backend_kind": "mock_probe"})

    def log_message(self, fmt, *args):
        pass


def _http_fixture():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, "http://127.0.0.1:%d/infer" % srv.server_address[1]


def test_register_backend_and_honest_claim():
    gen_adapter.unregister_backend("cad_recode")
    st = gen_adapter.register_backend(
        "cad_recode", lambda obs: cad_candidate.default_program("drum_screen"),
        backend_kind="mock_probe", note="接线自检")
    assert st["ok"] and any(x["model"] == "cad_recode" for x in st["registered"])
    # 默认 allow_upstream=False 仍不得调用任何后端
    assert gen_adapter.propose_from_upstream("cad_recode")["code"] == "UPSTREAM_UNAVAILABLE"
    r = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True)
    assert r["ok"] and r["validation"]["ok"] and r["backend"]["source"] == "registered"
    assert r["is_neural_inference"] is False and "非神经推理" in r["inference_claim"]
    assert r["auto_release_allowed"] is False
    assert gen_adapter.propose_from_upstream(
        "cad_recode", allow_upstream=True,
        infer_fn=lambda _: "import cadquery as cq")["code"] == "UNSAFE_CODE_REJECTED"
    gen_adapter.unregister_backend("cad_recode")


@SKIP_PHOTO
def test_http_backend_config_provider_and_gate(tmp_path):
    srv, url = _http_fixture()
    try:
        cfg = tmp_path / "backends.json"
        cfg.write_text(json.dumps({"backends": [{
            "model": "cad_recode", "endpoint": url, "enabled": True,
            "timeout_s": 10, "backend_kind": "mock_probe"}]}), encoding="utf-8")
        ps = gen_adapter.provider_status(config_path=str(cfg))
        assert ps["ok"] and len(ps["configured"]) == 1
        assert ps["configured"][0]["endpoint"] == url
        r = gen_adapter.propose_from_upstream(
            "cad_recode", allow_upstream=True, config_path=str(cfg))
        assert r["ok"] and r["backend"]["source"] == "http_config"
        assert r["validation"]["ok"] and r["is_neural_inference"] is False
        unsafe = gen_adapter.propose_from_upstream(
            "cad_recode", allow_upstream=True, config_path=str(cfg),
            observation={"mode": "unsafe"})
        assert unsafe["code"] == "UNSAFE_CODE_REJECTED"
        bad = gen_adapter.propose_from_upstream(
            "unicad_mllm", allow_upstream=True, config_path=str(cfg))
        assert bad["code"] == "UPSTREAM_UNAVAILABLE"
        tr = gated_pipeline.run({
            "photo_path": PHOTO, "reference_mm": 559.0, "reference_px": 550.0,
            "upstream_model": "cad_recode", "allow_upstream": True,
            "config_path": str(cfg), "n_candidates": 1,
            "verify_independent_step": False,
        }, out_dir=str(tmp_path / "gate"))
        assert tr["stage1"]["neural_candidate_included"] is True
        assert "neural_cad_recode" in tr["kernel_gate"]["passed"]
        assert "neural_cad_recode" in [x["id"] for x in tr["visual_gate"]["ranking"]]
        assert tr["delivery_gate"] == "block" and tr["auto_release_allowed"] is False
        assert gated_pipeline.run({"skip_gates": True})["code"] == "GATE_BYPASS_DENIED"
        cat = agent.dispatch("upstream_catalog", {})
        assert cat["ok"] and "providers" in cat and "backend_config_env" in cat
    finally:
        srv.shutdown()
        srv.server_close()


def test_http_server_metadata_overrides_transport_label(tmp_path):
    """配置模板写 http_json 时，服务端自报 mock_probe 仍必须标为非神经推理。"""
    srv, url = _http_fixture()
    try:
        cfg = tmp_path / "backends.json"
        cfg.write_text(json.dumps({"backends": [{
            "model": "cad_recode", "endpoint": url, "enabled": True,
            "backend_kind": "http_json"}]}), encoding="utf-8")
        r = gen_adapter.propose_from_upstream(
            "cad_recode", allow_upstream=True, config_path=str(cfg))
        assert r["ok"] and r["validation"]["ok"]
        assert r["backend"]["configured_backend_kind"] == "http_json"
        assert r["backend"]["backend_kind"] == "mock_probe"
        assert r["is_neural_inference"] is False
        assert "非神经推理" in r["inference_claim"]
    finally:
        srv.shutdown()
        srv.server_close()
