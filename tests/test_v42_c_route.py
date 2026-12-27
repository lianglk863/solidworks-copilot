# -*- coding: utf-8 -*-
"""V3.9 C 路线（CAD-Recode 部署接线）：CadQuery→cadcmd/1 安全翻译 + HTTP 后端 + GPU 服务契约。"""
import importlib.util
import json
import math
import os
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import cad_candidate, cadquery_translator as cqt, gen_adapter  # noqa: E402

GOOD_CODE = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(100, 60, 10).cut("
    "cq.Workplane('XY', origin=(0, 0, 0)).cylinder(8, 30))\n"
    "r = w.union(cq.Workplane('XY', origin=(70, 0, 0)).box(20, 20, 10))\n"
)


def _load_server_module():
    path = os.path.join(ROOT, "tools", "cadrecode", "server.py")
    spec = importlib.util.spec_from_file_location("cadrecode_server", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _CqHandler(BaseHTTPRequestHandler):
    def _send(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n).decode("utf-8"))
        if req.get("observation", {}).get("mode") == "bad":
            # 真实 CAD-Recode 常见输出：草图/圆角等不在受控子集
            self._send({"cadquery_code": "import cadquery as cq\nr = cq.Workplane('XY').box(1,1,1).fillet(0.2)",
                        "backend_kind": "cad_recode_v1.5_cuda", "is_neural_inference": True})
            return
        if req.get("observation", {}).get("mode") == "exec":
            self._send({"cadquery_code": "import os\nos.system('echo pwned')",
                        "backend_kind": "cad_recode_v1.5_cuda", "is_neural_inference": True})
            return
        self._send({"cadquery_code": GOOD_CODE,
                    "backend_kind": "cad_recode_v1.5_cuda", "is_neural_inference": True,
                    "note": "unit-test stub speaking CAD-Recode HTTP contract"})

    def log_message(self, fmt, *args):
        pass


def test_translate_whitelist_compile_and_reject(tmp_path):
    r = cqt.translate(GOOD_CODE)
    assert r["ok"] and r["executed_python"] is False
    assert r["ops"] == ["ADD_BOX", "CUT_CYL", "ADD_BOX"]
    prog = r["program"]
    assert prog["template"] == "generic_csg" and prog["schema"] == "cadcmd/1"
    c = cad_candidate.compile_program(prog, out_dir=str(tmp_path), name="cqt")
    assert c["ok"], c.get("text")
    # 解析体积：100*60*10 - π*8²*10 + 20*20*10
    expect = 100 * 60 * 10 - math.pi * 64 * 10 + 20 * 20 * 10
    assert abs(c["kernel"]["volume_mm3"] - expect) < 2.0
    assert c["kernel"]["solids"] == 2 and c["kernel"]["step_roundtrip"]["ok"]

    # 白名单外一律 fail-closed，且绝不执行任何输入代码
    cases = {
        "import os": "UNSUPPORTED_IMPORT",
        "import cadquery as cq\nfor i in range(3):\n    pass": "UNSUPPORTED_STATEMENT",
        "import cadquery as cq\ndef f():\n    pass": "UNSUPPORTED_STATEMENT",
        "import cadquery as cq\nr = cq.Workplane('XY').box(10,10,10).fillet(1)": "UNSUPPORTED_METHOD",
        "import cadquery as cq\nr = cq.Workplane('XY').faces('>Z').workplane().circle(2).cutThruAll()": "UNSUPPORTED_METHOD",
        "import cadquery as cq\nr = cq.Workplane('XY').box(10,10,10)\nq = cq.Workplane('XY').box(5,5,5)": "UNSUPPORTED_MULTI_ROOT",
        "import cadquery as cq\nr = cq.Workplane('XY').box(len('ab'), 10, 10)": "NON_LITERAL_ARGS",
        "import cadquery as cq\nr = cq.Workplane('YZ').box(10, 10, 10)": "UNSUPPORTED_PLANE",
        "": "EMPTY_CODE",
    }
    for code, want in cases.items():
        x = cqt.translate(code)
        assert x["ok"] is False and x["status"] == "rejected", (code, x)
        got = (x.get("errors") or [{}])[0].get("code") or x["code"]
        assert got == want, (code, got, want, x)
    marker = tmp_path / "pwned.txt"
    evil = "import os\nopen(%r, 'w').write('x')\n" % str(marker).replace("\\", "/")
    x = cqt.translate(evil)
    assert x["ok"] is False and not marker.exists()
    deep = cqt.translate("import cadquery as cq\nr = " + "1+" * 3000 + "1")
    assert deep["ok"] is False and deep["status"] == "rejected"
    # Python 3.13 在 ast.parse 阶段 RecursionError -> AST_TOO_DEEP；
    # Python 3.12 可解析后再按节点上限拒绝 -> AST_TOO_LARGE，两者均为合法拒绝
    assert deep["code"] in ("AST_TOO_DEEP", "AST_TOO_LARGE", "CODE_TOO_LONG", "UNSUPPORTED_CADQUERY")


def test_http_cadquery_code_backend_translated_to_program(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _CqHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        url = "http://127.0.0.1:%d/infer" % srv.server_address[1]
        cfg = tmp_path / "backends.json"
        cfg.write_text(json.dumps({"backends": [{
            "model": "cad_recode", "endpoint": url, "enabled": True,
            "timeout_s": 10, "backend_kind": "http_cadquery_v1.5"}]}), encoding="utf-8")
        r = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True,
                                              config_path=str(cfg))
        assert r["ok"], r
        assert r["program_source"] == "cadquery_translated"
        assert r["backend"]["translation"]["ok"] is True
        assert r["backend"]["translation"]["executed_python"] is False
        assert r["is_neural_inference"] is True  # 服务端自报（本测试即 CAD-Recode HTTP 契约桩）
        assert r["program"]["template"] == "generic_csg"
        c = cad_candidate.compile_program(r["program"], out_dir=str(tmp_path / "c"), name="http_cq")
        assert c["ok"], c.get("text")
        # 白名单外源码 → 结构化拒绝，不返回可编译程序
        bad = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True,
                                                config_path=str(cfg),
                                                observation={"mode": "bad"})
        assert bad["ok"] is False and bad["code"] == "UPSTREAM_TRANSLATE_FAILED"
        assert bad["translation"]["errors"][0]["code"] == "UNSUPPORTED_METHOD"
        # 模型吐出命令执行代码 → 只当文本解析，翻译阶段即拒
        evil = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True,
                                                 config_path=str(cfg),
                                                 observation={"mode": "exec"})
        assert evil["ok"] is False and evil["code"] == "UPSTREAM_TRANSLATE_FAILED"
        assert evil["translation"]["errors"][0]["code"] == "UNSUPPORTED_IMPORT"
    finally:
        srv.shutdown()
        srv.server_close()


def test_cadrecode_gpu_server_contract_offline():
    srv = _load_server_module()
    pts = [[0.1 * ((i % 5) - 2), 0.1 * ((i % 7) - 3), 0.1 * ((i % 3) - 1)] for i in range(256)]
    ok, err = srv.validate_points(pts)
    assert ok and err is None
    assert srv.validate_points(pts[:255])[0] is False
    assert srv.validate_points([["a", 0, 0]] + pts[1:])[0] is False
    bad_pts = list(pts)
    bad_pts[3] = [5.0, 0.0, 0.0]
    assert srv.validate_points(bad_pts)[0] is False
    assert srv.extract_code("<|im_start|>import cadquery as cq\nr=1<|endoftext|>") == \
        "import cadquery as cq\nr=1"
    assert srv.extract_code("no markers") is None
    assert srv.syntax_check("import cadquery as cq\nr = 1")["ok"] is True
    assert srv.syntax_check("def broken(")["ok"] is False
    # /infer 无模型/坏点云时给出结构化错误（不伪造推理成功）
    assert srv.infer(pts[:10])[1] == 400
    # /health 可访问（本机没有 torch/权重 → loaded=False，如实自报）
    httpd = srv.make_server("127.0.0.1", 0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        body = json.loads(urllib.request.urlopen(
            "http://127.0.0.1:%d/health" % httpd.server_address[1], timeout=5).read().decode())
        assert body["loaded"] is False and body["ok"] is False
        assert not body.get("error") or "cadrecode_model" in body["error"] or "torch" in body["error"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_deploy_kit_files_and_set_backend_backup(tmp_path):
    kit = os.path.join(ROOT, "tools", "cadrecode")
    for fn in ("Dockerfile", "server.py", "extract_model_class.py", "set_backend.py",
               "colab_cadrecode.ipynb"):
        assert os.path.isfile(os.path.join(kit, fn)), fn
    with open(os.path.join(kit, "Dockerfile"), "r", encoding="utf-8") as f:
        df = f.read()
    assert "cadquery-ocp==7.7.2" in df and "pytorch:2.5.1-cuda12.4" in df
    assert "expose" in df.lower() and "exec" not in df.lower()
    nb = json.load(open(os.path.join(kit, "colab_cadrecode.ipynb"), encoding="utf-8"))
    assert nb["nbformat"] == 4 and len(nb["cells"]) >= 4
    # 抽取脚本（对合成 notebook，不依赖官方源码）
    tmp_nb = tmp_path / "demo.ipynb"
    tmp_nb.write_text(json.dumps({"cells": [
        {"cell_type": "code", "source": ["class FourierPointEncoder:\n", "    pass\n"]},
        {"cell_type": "markdown", "source": ["x"]},
        {"cell_type": "code", "source": ["class CADRecode:\n", "    pass\n"]}]}), encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "extract_model_class", os.path.join(kit, "extract_model_class.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    out_py = tmp_path / "model.py"
    info = ex.extract(str(tmp_nb), str(out_py))
    text = out_py.read_text(encoding="utf-8")
    assert info["chunks"] == 2 and "class CADRecode" in text and "CC-BY-NC-4.0" in text
    # set_backend：写前备份 + 更新条目 + disable 保留 endpoint
    sb_spec = importlib.util.spec_from_file_location(
        "set_backend", os.path.join(kit, "set_backend.py"))
    sb = importlib.util.module_from_spec(sb_spec)
    sb_spec.loader.exec_module(sb)
    cfg = tmp_path / "config" / "neural_backends.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"backends": [
        {"model": "cad_recode", "endpoint": "http://127.0.0.1:8090/infer", "enabled": True}]}),
        encoding="utf-8")
    r1 = sb.configure(str(cfg), "https://demo.trycloudflare.com/infer")
    assert r1["backup"] and os.path.isfile(r1["backup"])
    assert json.load(open(cfg, encoding="utf-8"))["backends"][0]["endpoint"] == \
        "https://demo.trycloudflare.com/infer"
    r2 = sb.configure(str(cfg), "", enabled=False)
    b = json.load(open(cfg, encoding="utf-8"))["backends"][0]
    assert b["enabled"] is False and b["endpoint"] == "https://demo.trycloudflare.com/infer"
    assert os.path.isfile(r2["backup"])
