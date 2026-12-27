# -*- coding: utf-8 -*-
"""CAD-Recode 点云 → CadQuery 源码 HTTP 推理服务（C 路线，GPU 侧，零信任输出）。

职责边界（刻意做窄）：
  - 只做「256×3 归一化点云 → CadQuery Python 源码文本」的神经推理；
  - 绝不在服务端 exec 模型生成代码（防止 RCE），只做 ast.parse 语法体检；
  - 返回 {"cadquery_code": "...", "backend_kind": "...", "is_neural_inference": true}，
    由 solidworks-copilot 侧 pipeline/cadquery_translator.py 纯 AST 白名单翻译为
    cadcmd/1 generic_csg 程序，再过 OCP 内核 / 视觉判官 / 人工确认四段门禁。

启动（容器内）：python -u server.py；健康检查：GET /health；推理：POST /infer
请求体：{"model":"cad_recode","observation":{"points":[[x,y,z], ... 256 个]}}
       points 须归一化到 [-1,1]^3（官方 demo 约定：网格缩放到边长 2、中心在原点）。
可选环境变量：CADRECODE_MODEL_DIR（默认 filapro/cad-recode-v1.5）
            CADRECODE_BASE_MODEL（默认 Qwen/Qwen2-1.5B）
            CADRECODE_PORT（默认 8091）CADRECODE_MAX_NEW_TOKENS（默认 768）
            CADRECODE_DEVICE（默认 auto：cuda→cpu）
"""
import ast
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HISTORY = []  # 最近推理记录（不含生成源码全文，只保留长度/耗时/语法状态）
_LOCK = threading.Lock()
_MODEL = {"loaded": False, "model": None, "tokenizer": None, "device": None,
          "torch": None, "error": None, "model_dir": None, "load_seconds": None}


def validate_points(points):
    """校验 256×3 有限数值点云；返回 (ok, error_text)。"""
    if not isinstance(points, list) or len(points) != 256:
        return False, "points 必须是 256 个 [x,y,z] 的数组（CAD-Recode 约定）"
    for i, p in enumerate(points):
        if not isinstance(p, (list, tuple)) or len(p) != 3:
            return False, "points[%d] 必须是三元数组" % i
        for v in p:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return False, "points[%d] 含非数值" % i
            fv = float(v)
            if fv != fv or abs(fv) == float("inf"):
                return False, "points[%d] 含 NaN/Inf" % i
            if abs(fv) > 1.5:
                return False, "points[%d] 超出归一化范围 [-1,1]（请先缩放/居中）" % i
    return True, None


def extract_code(decoded):
    """按官方 demo 的起止标记切出 CadQuery 源码；找不到起止标记返回 None。"""
    if not isinstance(decoded, str):
        return None
    begin = decoded.find("<|im_start|>")
    end = decoded.find("<|endoftext|>")
    if begin < 0 or end < 0 or end <= begin + 12:
        return None
    return decoded[begin + 12:end].strip()


def syntax_check(code):
    try:
        ast.parse(code, mode="exec")
        return {"ok": True, "error": None}
    except SyntaxError as e:
        return {"ok": False, "error": "SyntaxError line %s: %s" % (e.lineno, e.msg)}


def load_model(model_dir=None, base_model=None, device=None):
    """加载 CADRecode；失败保留错误文本供 /health 暴露（不伪造可用）。"""
    model_dir = model_dir or os.environ.get("CADRECODE_MODEL_DIR", "filapro/cad-recode-v1.5")
    base_model = base_model or os.environ.get("CADRECODE_BASE_MODEL", "Qwen/Qwen2-1.5B")
    with _LOCK:
        if _MODEL["loaded"]:
            return _MODEL
        t0 = time.time()
        try:
            import torch
            from transformers import AutoTokenizer
            from cadrecode_model import CADRecode  # extract_model_class.py 生成
            dev = device or os.environ.get("CADRECODE_DEVICE", "auto")
            if dev == "auto":
                dev = "cuda" if torch.cuda.is_available() else "cpu"
            attn = "flash_attention_2" if dev == "cuda" else None
            try:
                tok = AutoTokenizer.from_pretrained(base_model, pad_token="<|im_end|>",
                                                   padding_side="left")
                mdl = CADRecode.from_pretrained(model_dir, torch_dtype="auto",
                                                attn_implementation=attn).eval().to(dev)
            except Exception:
                if attn is None:
                    raise
                # 未装 flash-attn 时退回默认注意力（慢一些但能用）
                tok = AutoTokenizer.from_pretrained(base_model, pad_token="<|im_end|>",
                                                   padding_side="left")
                mdl = CADRecode.from_pretrained(model_dir, torch_dtype="auto").eval().to(dev)
            _MODEL.update({"loaded": True, "model": mdl, "tokenizer": tok, "device": dev,
                           "torch": torch, "error": None, "model_dir": model_dir,
                           "base_model": base_model,
                           "load_seconds": round(time.time() - t0, 2)})
        except Exception as e:
            _MODEL.update({"loaded": False, "error": repr(e), "model_dir": model_dir,
                           "load_seconds": round(time.time() - t0, 2)})
        return _MODEL


def infer(points, max_new_tokens=None):
    """单次贪心推理；返回 (response_dict, http_status)。"""
    ok, err = validate_points(points)
    if not ok:
        return {"ok": False, "code": "BAD_POINTS", "error": err}, 400
    m = load_model()
    if not m["loaded"]:
        return {"ok": False, "code": "MODEL_NOT_LOADED", "error": m["error"],
                "backend_kind": "cad_recode_unavailable", "is_neural_inference": False}, 503
    torch, mdl, tok, dev = m["torch"], m["model"], m["tokenizer"], m["device"]
    n = int(max_new_tokens or os.environ.get("CADRECODE_MAX_NEW_TOKENS", "768"))
    t0 = time.time()
    try:
        with torch.no_grad():
            input_ids = [tok.pad_token_id] * len(points) + [tok("<|im_start|>")["input_ids"][0]]
            attn_mask = [-1] * len(points) + [1]
            out = mdl.generate(
                input_ids=torch.tensor(input_ids).unsqueeze(0).to(mdl.device),
                attention_mask=torch.tensor(attn_mask).unsqueeze(0).to(mdl.device),
                point_cloud=torch.tensor(points, dtype=torch.float32).unsqueeze(0).to(mdl.device),
                max_new_tokens=n, pad_token_id=tok.pad_token_id)
        decoded = tok.batch_decode(out)[0]
    except Exception as e:
        return {"ok": False, "code": "INFER_FAILED", "error": repr(e),
                "backend_kind": "cad_recode_error"}, 500
    code = extract_code(decoded)
    if not code:
        # 模型确实跑了（GPU 神经推理发生了），只是没吐出起止标记（常见：768 token 上限截断）
        rec = {"ts": round(time.time(), 1), "seconds": round(time.time() - t0, 2),
               "chars": 0, "syntax_ok": False, "device": dev, "max_new_tokens": n}
        with _LOCK:
            HISTORY.append(rec)
            del HISTORY[:-50]
        return {"ok": False, "code": "EMPTY_OUTPUT",
                "error": "解码结果缺少起止标记（可能达到 max_new_tokens=%d 截断）" % n,
                "device": dev, "elapsed_s": rec["seconds"],
                "backend_kind": "cad_recode_v1.5_%s" % dev,
                "is_neural_inference": True}, 502
    chk = syntax_check(code)
    rec = {"ts": round(time.time(), 1), "seconds": round(time.time() - t0, 2),
           "chars": len(code), "syntax_ok": chk["ok"], "device": dev, "max_new_tokens": n}
    with _LOCK:
        HISTORY.append(rec)
        del HISTORY[:-50]
    return {"ok": True, "cadquery_code": code,
            "syntax": chk, "elapsed_s": rec["seconds"], "device": dev,
            "backend_kind": "cad_recode_v1.5_%s" % dev,
            "is_neural_inference": True,
            "note": "CAD-Recode v1.5 greedy decode; output is untrusted source text and is "
                    "NOT executed on this server; translated client-side via AST whitelist"}, 200


class _Handler(BaseHTTPRequestHandler):
    def _send(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            self._send({"ok": bool(_MODEL["loaded"]), "loaded": _MODEL["loaded"],
                        "device": _MODEL["device"], "model_dir": _MODEL["model_dir"],
                        "load_seconds": _MODEL["load_seconds"], "error": _MODEL["error"],
                        "recent": HISTORY[-5:]})
        else:
            self._send({"ok": False, "code": "NOT_FOUND"}, 404)

    def do_POST(self):
        if self.path.rstrip("/") != "/infer":
            self._send({"ok": False, "code": "NOT_FOUND"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 4 * 1024 * 1024:
                self._send({"ok": False, "code": "BAD_BODY_SIZE"}, 413)
                return
            req = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception as e:
            self._send({"ok": False, "code": "BAD_JSON", "error": repr(e)}, 400)
            return
        obs = (req or {}).get("observation") or {}
        pts = obs.get("points")
        if isinstance(pts, str) and os.path.isfile(pts):
            with open(pts, "r", encoding="utf-8") as f:
                pts = json.load(f)
            if isinstance(pts, dict):
                pts = pts.get("points")
        resp, status = infer(pts, obs.get("max_new_tokens"))
        self._send(resp, status)

    def log_message(self, fmt, *args):
        sys.stderr.write("[cadrecode] " + (fmt % args) + "\n")


def make_server(host="0.0.0.0", port=None):
    port = int(port or os.environ.get("CADRECODE_PORT", "8091"))
    return ThreadingHTTPServer((host, port), _Handler)


if __name__ == "__main__":
    srv = make_server()
    sys.stderr.write("[cadrecode] listening on %s:%d\n" % srv.server_address[:2])
    srv.serve_forever()
