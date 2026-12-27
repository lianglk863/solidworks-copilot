# -*- coding: utf-8 -*-
"""神经模型 HTTP 推理服务最小骨架（接线自检用，非神经推理）。

用途：验证 gen_adapter → cad_candidate → gated_pipeline 的跨进程接线格式。
部署真模型时，把 `mock_propose()` 换成实际模型推理 + CadQuery/命令序列到
cadcmd/1 的受控翻译（不要直接把模型生成的 Python 源码字符串回传）。

启动：
  python tools/neural_infer_server_example.py --port 8090
健康检查：
  curl http://127.0.0.1:8090/health
"""
import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pipeline import cad_candidate  # noqa: E402


def mock_propose(observation):
    """确定性示例：不加载任何神经网络；只用于验证 JSON 契约与门禁流转。"""
    prog = cad_candidate.default_program("drum_screen")
    mm = (observation or {}).get("reference_mm")
    if isinstance(mm, (int, float)) and mm > 0:
        for c in prog["commands"]:
            if c.get("op") == "PARAM" and c.get("name") == "shell_len":
                c["value"] = float(mm)
    prog["commands"].append({"op": "ADD_FRONT_DOOR",
                             "params": dict(cad_candidate.DOOR_DEFAULTS)})
    return {"program": prog, "backend_kind": "mock_probe",
            "note": "接线自检骨架（非神经推理）；部署真模型时替换 mock_propose"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True, "backend_kind": "mock_probe",
                             "is_neural_inference": False})
        else:
            self._send(404, {"ok": False, "error": "NOT_FOUND"})

    def do_POST(self):
        if self.path != "/infer":
            self._send(404, {"ok": False, "error": "NOT_FOUND"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n).decode("utf-8"))
            out = mock_propose(req.get("observation") or {})
            self._send(200, out)
        except Exception as e:
            self._send(500, {"ok": False, "error": repr(e)})

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("mock neural backend listening on http://%s:%d/infer (NON-NEURAL)" % (a.host, a.port))
    srv.serve_forever()


if __name__ == "__main__":
    main()
