# -*- coding: utf-8 -*-
"""V2 流水线离线单测：设计单校验 / DFM 折算 / 下料 DXF / LLM 桥（本地 stub）。"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import ai_bridge  # noqa: E402
import cutlist  # noqa: E402
import dfm  # noqa: E402
import runner  # noqa: E402
import spec as spec_mod  # noqa: E402

SPEC_PATH = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")


def _spec():
    return spec_mod.validate(json.load(open(SPEC_PATH, encoding="utf-8")))


def test_spec_ok():
    s, w = _spec()
    assert s["base"]["L"] == 100.0 and s["base"]["holes"]["n"] == 4
    assert s["gusset"]["n"] == 2 and s["density_kg_m3"] == 7850.0
    assert w == []


def test_spec_rejects():
    bad = json.load(open(SPEC_PATH, encoding="utf-8"))
    bad["base"]["holes"]["edge"] = 2  # 边距小于孔径
    try:
        spec_mod.validate(bad)
        raise AssertionError("should reject edge<d")
    except spec_mod.SpecError as e:
        assert any("edge" in x for x in e.errors)
    bad2 = json.load(open(SPEC_PATH, encoding="utf-8"))
    bad2["upright"]["W"] = 200  # 立板比底板长
    try:
        spec_mod.validate(bad2)
        raise AssertionError("should reject upright.W > base.L")
    except spec_mod.SpecError as e:
        assert any("upright.W" in x for x in e.errors)
    bad3 = json.load(open(SPEC_PATH, encoding="utf-8"))
    bad3["base"]["T"] = "8mm"
    try:
        spec_mod.validate(bad3)
        raise AssertionError("should reject string thickness")
    except spec_mod.SpecError as e:
        assert any("base.T" in x for x in e.errors)


def test_dfm():
    s, _ = _spec()
    p = spec_mod.dfm_params(s)
    assert p["wall_mm"] == 6 and p["hole_d_mm"] == 9 and p["edge_dist_mm"] == 12
    rep = dfm.check_params(p)
    st = {i["id"]: i["status"] for i in rep["items"]}
    assert st["DFM-01"] == "pass" and st["DFM-02"] == "pass" and st["DFM-R1"] == "pass"
    assert st["DFM-04"] == "skip"  # 未给圆角 -> skip，不臆断


def test_clash_detects():
    s, _ = _spec()
    assert runner._clash(s, [28, 66]) == []
    # 把筋板放到孔正上方，应报干涉
    assert len(runner._clash(s, [10])) == 1


def test_cutlist():
    s, _ = _spec()
    tmp = tempfile.mkdtemp(prefix="swcop_cut_")
    try:
        cl = cutlist.build(s, tmp)
        codes = [i["code"] for i in cl["items"]]
        assert codes == ["C-01", "C-02", "C-03"]
        assert all(i["dxf_ok"] for i in cl["items"])
        assert abs(cl["total_kg"] - 0.9197) < 0.002
        it0 = cl["items"][0]
        assert it0["dxf_readback"] == {"OUTLINE": 1, "HOLES": 4, "NOTE": 1}
        assert cl["items"][2]["qty"] == 2
        j, m = cutlist.dump(cl, tmp)
        assert os.path.isfile(j) and "C-01" in open(m, encoding="utf-8").read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class _Handler(BaseHTTPRequestHandler):
    reply = None

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(n)
        body = json.dumps({"choices": [{"message": {"content": self.reply}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _with_stub(content, fn):
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    _Handler.reply = content
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        return fn("http://127.0.0.1:%d/v1" % srv.server_address[1])
    finally:
        srv.shutdown()
        srv.server_close()


def test_ai_bridge_stub():
    good = json.load(open(SPEC_PATH, encoding="utf-8"))
    content = "好的：\n```json\n" + json.dumps(good, ensure_ascii=False) + "\n```\n"
    r = _with_stub(content, lambda url: ai_bridge.draft("要一个 100x80 的支架", base_url=url, model="stub", key="x"))
    assert r["ok"] and r["spec"]["base"]["L"] == 100.0

    r2 = _with_stub("不是 JSON", lambda url: ai_bridge.draft("x", base_url=url, model="stub", key="x"))
    assert not r2["ok"] and "JSON" in r2["reason"]

    bad = dict(good)
    bad["upright"] = {"W": 500, "H": 60, "T": 8}
    r3 = _with_stub(json.dumps(bad), lambda url: ai_bridge.draft("x", base_url=url, model="stub", key="x"))
    assert not r3["ok"] and any("upright.W" in e for e in r3["errors"])

    saved = {k: os.environ.pop(k, None) for k in ("SW_AI_BASE_URL", "SW_AI_MODEL", "SW_AI_API_KEY")}
    try:
        r4 = ai_bridge.draft("x")
        assert not r4["ok"] and "SW_AI_BASE_URL" in r4["reason"]
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def test_py_compile():
    for f in ("pipeline/spec.py", "pipeline/modeler.py", "pipeline/drafting.py",
              "pipeline/cutlist.py", "pipeline/runner.py", "pipeline/ai_bridge.py"):
        r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(ROOT, f)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:300]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    ok = 0
    for fn in tests:
        try:
            fn()
            print("PASS", fn.__name__)
            ok += 1
        except Exception as e:
            print("FAIL", fn.__name__, repr(e)[:300])
    print("passed %d/%d" % (ok, len(tests)))
    if ok != len(tests):
        sys.exit(1)
