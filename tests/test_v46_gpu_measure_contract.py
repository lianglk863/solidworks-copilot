# -*- coding: utf-8 -*-
"""V3.12 真实 GPU 推理实测暴露的三处契约修复回归：
1) measure_hit_rate 请求体必须与 server.py / gen_adapter 同契约 {model, observation:{points}}；
2) 服务端 502 EMPTY_OUTPUT（截断）也带 is_neural_inference=true，测量端从 HTTPError 体里读回；
3) extract_model_class 过滤 demo 可视化依赖，只留 torch/transformers。
"""
import importlib.util
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _load(name, rel):
    path = os.path.join(ROOT, rel)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_measure():
    return _load("measure_hit_rate_t", os.path.join("tools", "cadrecode", "measure_hit_rate.py"))


def test_extract_model_class_strips_demo_imports(tmp_path):
    ex = _load("extract_model_class_t",
               os.path.join("tools", "cadrecode", "extract_model_class.py"))
    nb = {"cells": [{"cell_type": "code", "source": [
        "import open3d\n", "import torch\n", "from torch import nn\n",
        "from pytorch3d.ops import sample_farthest_points\n",
        "from transformers import AutoTokenizer\n",
        "class FourierPointEncoder:\n", "    pass\n",
        "class CADRecode:\n", "    pass\n"]}]}
    nb_path = tmp_path / "demo.ipynb"
    nb_path.write_text(json.dumps(nb), encoding="utf-8")
    out = tmp_path / "model.py"
    info = ex.extract(str(nb_path), str(out))
    text = out.read_text(encoding="utf-8")
    assert info["chunks"] == 1 and info["dropped_imports"] == 2
    assert "import torch" in text and "from torch import nn" in text
    assert "from transformers import AutoTokenizer" in text
    assert "open3d" not in text and "pytorch3d" not in text
    assert "class CADRecode" in text


def test_measure_sends_server_contract_and_reads_error_flags(tmp_path):
    m = _load_measure()
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj, status=200):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8"))
            pts = (body.get("observation") or {}).get("points") or []
            seen.append(body)
            # 只认 server.py 的契约；老写法（顶层 points）会被真实服务 400
            if body.get("model") != "cad_recode" or len(pts) != 256:
                self._send({"ok": False, "code": "BAD_POINTS", "error": "contract"}, 400)
                return
            if self.server.seq == 0:
                self.server.seq += 1
                self._send({"ok": False, "code": "EMPTY_OUTPUT", "error": "截断",
                            "backend_kind": "cad_recode_v1.5_cuda",
                            "is_neural_inference": True}, 502)
                return
            self.server.seq += 1
            self._send({"ok": True, "backend_kind": "cad_recode_v1.5_cuda",
                        "is_neural_inference": True,
                        "cadquery_code": "import cadquery as cq\n"
                                         "result = cq.Workplane('XY').box(100, 60, 10)\n"})

    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.seq = 0
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        pts = [[0.1, -0.1, 0.0]] * 256
        samples = [{"id": "a", "ok": True, "points": pts},
                   {"id": "b", "ok": True, "points": pts}]
        rep = m.evaluate(samples, "http://127.0.0.1:%d/infer" % srv.server_address[1],
                         timeout=10, with_sandbox=False, out_dir=str(tmp_path))
    finally:
        srv.shutdown()
    assert all(b.get("observation") and b["observation"].get("points") for b in seen)
    assert [b["model"] for b in seen] == ["cad_recode", "cad_recode"]
    rows = rep["rows"]
    assert rows[0]["outcome"] == "HTTP_ERROR" and rows[0]["http_status"] == 502
    assert rows[0]["is_neural_inference"] is True and "EMPTY_OUTPUT" in rows[0]["error"]
    assert rows[1]["outcome"] == "TRANSLATED" and rows[1]["is_neural_inference"] is True
    # 502 那条也是真 GPU 服务（自报 true），整体不能被误判成“非神经推理”
    assert rep["is_neural_inference"] is True
    assert rep["server_flagged_rows"] == 2 and rep["server_claims_neural"] == 2
    assert rep["http_ok"] == 1 and rep["code_outputs"] == 1
    assert rep["counts"] == {"HTTP_ERROR": 1, "TRANSLATED": 1}
    assert rep["translate_hit_rate"] == 0.5
    # V3.18 口径拆分：原始通过（未修）与修复后通过分列，不混算
    assert rows[1].get("repaired") is False and rows[1].get("repair_actions") == []
    assert rep["raw_translate_hits"] == 1 and rep["repaired_translate_hits"] == 0
    assert rep["raw_translate_hit_rate"] == 0.5 and rep["repaired_only_rate"] == 0.0
    assert rep["compile_checked"] == 0 and rep["compile_hit_rate"] is None


def test_server_empty_output_and_success_report_neural_flag():
    srv = _load("cadrecode_server_t2", os.path.join("tools", "cadrecode", "server.py"))
    torch = pytest.importorskip("torch")

    class _Tok:
        pad_token_id = 0

        def __call__(self, s):
            return {"input_ids": [151644]}

        def batch_decode(self, out):
            return [self.text]

    class _Mdl:
        device = "cpu"

        def generate(self, **kw):
            return torch.tensor([[1, 2, 3]])

    old = dict(srv._MODEL)
    try:
        tok = _Tok()
        tok.text = "<|im_start|>import cadquery as cq\nr = cq.Workplane('XY').box(1,1,1)"  # 无结束标记
        srv._MODEL.update({"loaded": True, "model": _Mdl(), "tokenizer": tok,
                           "torch": torch, "device": "cpu", "error": None})
        body, status = srv.infer([[0.0, 0.0, 0.0]] * 256)
        assert status == 502 and body["code"] == "EMPTY_OUTPUT"
        assert body["is_neural_inference"] is True and body["device"] == "cpu"
        assert body["backend_kind"] == "cad_recode_v1.5_cpu"
        # 正常带结束标记 → 200，语法体检通过，is_neural_inference=true
        tok.text = "<|im_start|>import cadquery as cq\nr = cq.Workplane('XY').box(1,1,1)<|endoftext|>"
        body2, status2 = srv.infer([[0.0, 0.0, 0.0]] * 256)
        assert status2 == 200 and body2["ok"] is True
        assert body2["is_neural_inference"] is True and "box(1,1,1)" in body2["cadquery_code"]
        assert body2["syntax"]["ok"] is True
    finally:
        srv._MODEL.clear()
        srv._MODEL.update(old)
