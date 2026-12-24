# -*- coding: utf-8 -*-
"""V2 流水线离线单测：
设计单校验 / DFM 折算 / 下料 DXF / 配合方案与原点 / 材质映射 / 尺寸 token 解析 /
LLM 桥（本地 stub：草稿 + 闭环确认门禁 + 报告回传）。
不连 SolidWorks、不连真 LLM。
"""
import json
import os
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
import drafting  # noqa: E402
import materials  # noqa: E402
import modeler  # noqa: E402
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


def test_materials():
    assert materials.normalize("45钢") == "45"
    assert materials.normalize("Q235-B") == "Q235B"
    assert materials.normalize("Q235B") == "Q235B"
    assert materials.bundled_exists() is True
    assert materials.resolve("不存在的牌号") is None
    r = materials.resolve("Q235B")
    if r is not None:  # 本机 SW 自定义材料目录已装 gb_steel 时才会返回
        assert r["material"] == "Q235B" and r["expected_density"] == 7850.0
        assert os.path.basename(r["library"]) == "gb_steel.sldmat"


def test_expected_origins_and_mate_plan():
    s, _ = _spec()
    xs = modeler.Modeler.gusset_xs(None, s)
    assert xs == [28.0, 66.0]
    exp = modeler.expected_origins(s, xs)
    assert exp["base"] == (0.0, 0.0, 0.08) and exp["upright"] == (0.0, 0.008, 0.0)
    assert exp["gusset_1"] == (0.028, 0.008, 0.008) and exp["gusset_2"] == (0.066, 0.008, 0.008)
    plan = modeler.mate_plan(s, xs)
    assert len(plan) == 9  # 立板 3 条 + 每片筋板 3 条
    assert sum(1 for m in plan if m["kind"] == "dist") == 8
    assert sum(1 for m in plan if m["kind"] == "coinc") == 1
    # 每条配合的零件都能在期望原点表里找到
    for m in plan:
        assert m["c1"] in exp and m["c2"] in exp
    # 单筋板方案：3 + 3 = 6 条
    s2 = json.load(open(SPEC_PATH, encoding="utf-8"))
    s2["gusset"]["n"] = 1
    sp2, _ = spec_mod.validate(s2)
    xs1 = modeler.Modeler.gusset_xs(None, sp2)
    assert len(xs1) == 1 and len(modeler.mate_plan(sp2, xs1)) == 6
    # 配合值取自设计单：立板前视距离 = 底板宽 W
    up = [m for m in plan if m["c1"] == "upright" and m["kind"] == "dist"][1]
    assert up["d"] == s["base"]["W"]


def test_origin_close_and_dim_tokens():
    assert runner._origin_close([0.0, 8.0, 0.0], [0.0, 8.0, 0.0]) is True
    assert runner._origin_close([0.0, 8.0, 0.0], [0.0, 8.6, 0.0]) is False
    assert runner._origin_close([], [0.0, 0.0, 0.0]) is False
    assert runner._origin_close(None, None) is False
    toks = drafting._pdf_dim_tokens("100\n80\nφ9\n技术要求\n0.486\n第 1 张")
    assert "100" in toks and "80" in toks and "0.486" in toks
    assert all("技术要求" not in t for t in toks)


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
    requests = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(n)
        try:
            _Handler.requests.append(json.loads(raw.decode("utf-8")))
        except Exception:
            pass
        body = json.dumps({"choices": [{"message": {"content": self.reply}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _with_stub(content, fn, handler=_Handler):
    handler.reply = content
    handler.requests = []
    srv = HTTPServer(("127.0.0.1", 0), handler)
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

    r_think = _with_stub("好的\n\n" + json.dumps(good, ensure_ascii=False),
                         lambda url: ai_bridge.draft("x", base_url=url, model="stub", key="x"))
    assert r_think["ok"] and r_think["spec"]["name"] == good["name"]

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


class _LoopHandler(BaseHTTPRequestHandler):
    """按系统提示词分流：设计单草稿 -> 返回 spec JSON；报告回传 -> 返回一段汇报文本。"""
    spec_obj = None
    requests = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(n)
        try:
            req = json.loads(raw.decode("utf-8"))
        except Exception:
            req = {}
        if self.path.endswith("/api/generate"):  # release_llm（Ollama 卸载模型）
            body = b'{"done":true}'
        else:
            _LoopHandler.requests.append(req)
            sysmsg = ""
            msgs = req.get("messages") or []
            if msgs:
                sysmsg = msgs[0].get("content") or ""
            if "翻成" in sysmsg:
                content = json.dumps(_LoopHandler.spec_obj, ensure_ascii=False)
            elif "执行结果摘要" in sysmsg:
                content = "已完成：底板0.4864kg、配合9条全生效、干涉0处、下料0.9198kg。"
            else:
                content = "?"
            body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _fake_runner_factory(calls):
    def fake_runner(spec_path, out_dir, do_drawings=True):
        sp = json.load(open(spec_path, encoding="utf-8"))
        calls.append({"spec_path": spec_path, "out_dir": out_dir, "spec": sp})
        return {
            "spec": sp, "out_dir": out_dir or "O", "errors": [], "warnings": ["提醒A"],
            "elapsed_s": 1.0,
            "parts": {
                "base": {"bbox_mm": [0, 0, -80, 100, 8, 0], "volume_ok": True,
                         "material_applied": {"ok": True, "name": "Q235B", "density": 7850, "mass_kg": 0.4864},
                         "dims": ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"]},
                "upright": {"bbox_mm": [0, 0, 0, 100, 60, 8], "volume_ok": True,
                            "material_applied": {"ok": True, "name": "Q235B", "density": 7850, "mass_kg": 0.3768},
                            "dims": ["D1", "D2"]},
                "gusset": {"bbox_mm": [0, 0, 0, 6, 40, 30], "volume_ok": True,
                           "material_applied": {"ok": True, "name": "Q235B", "density": 7850, "mass_kg": 0.0283},
                           "dims": ["D1", "D2"]},
            },
            "assembly": {"added": [{"added": True}] * 4, "mates": [{}] * 9, "mates_ok": True,
                         "origins_ok": True, "volume_ok": True,
                         "interference": {"checked": True, "count": 0, "items": []}},
            "drawings": [{"label": "底板", "layout": {"ok": True, "views": 3, "scale": 1.0},
                          "dims_total": 9, "dims_per_view": [1, 8, 0], "pdf_has_note": True, "pdf_bytes": 1}],
            "dfm": {"overall": "partial", "count": {"pass": 6, "ng": 0, "skip": 1}},
            "cutlist": {"items": [{}, {}, {}], "total_kg": 0.9198, "items_ok": True},
        }
    return fake_runner


def test_ai_bridge_loop_stub():
    good = json.load(open(SPEC_PATH, encoding="utf-8"))
    _LoopHandler.spec_obj = good
    _LoopHandler.requests = []
    tmp = tempfile.mkdtemp(prefix="swcop_loop_")
    calls = []
    plans = []
    try:
        def run(url):
            return ai_bridge.run_loop(
                "要一个 100x80 支架", out_dir=os.path.join(tmp, "out"),
                spec_out=os.path.join(tmp, "spec.json"),
                confirm=lambda plan: (plans.append(plan) or True),
                base_url=url, model="stub", key="x", runner_fn=_fake_runner_factory(calls))
        r = _with_stub(None, run, handler=_LoopHandler)
        assert r["ok"] is True and r["stage"] == "done"
        assert r["confirmed"] is True and r["confirmed_by"] == "human"
        assert len(plans) == 1 and "100×80×8" in plans[0]["summary"] and "Q235B" in plans[0]["summary"]
        # 人确认发生在建模之前
        assert len(calls) == 1 and calls[0]["spec"]["base"]["L"] == 100.0
        assert os.path.isfile(os.path.join(tmp, "spec.json"))
        # 回传给 LLM 的摘要里带上了流水线数字
        assert len(_LoopHandler.requests) == 2
        last = _LoopHandler.requests[-1]["messages"][-1]["content"]
        assert '"interference_count": 0' in last and '"mass_kg": 0.4864' in last and '"total_kg": 0.9198' in last
        assert r["llm_reply_ok"] and "干涉0处" in r["llm_reply"]
        assert r["digest"]["parts"]["base"]["auto_dims_count"] == 8
        assert r["digest"]["dfm"]["skip"] == 1 and r["digest"]["dfm"]["ng"] == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_ai_bridge_loop_gates():
    """确认门禁：人拒绝 / 草稿非法 / 跑流水线抛异常 三种情况都不能假装成功。"""
    good = json.load(open(SPEC_PATH, encoding="utf-8"))
    _LoopHandler.spec_obj = good
    calls = []
    tmp = tempfile.mkdtemp(prefix="swcop_gate_")
    try:
        def run_declined(url):
            return ai_bridge.run_loop("x", out_dir=tmp, spec_out=os.path.join(tmp, "s.json"),
                                      confirm=lambda plan: False, base_url=url, model="stub", key="x",
                                      runner_fn=_fake_runner_factory(calls))
        r = _with_stub(None, run_declined, handler=_LoopHandler)
        assert r["ok"] is False and r["confirmed"] is False and r["stage"] == "confirm"
        assert calls == []  # 没确认就不许建模

        _LoopHandler.spec_obj = {"name": "bad"}
        def run_bad(url):
            return ai_bridge.run_loop("x", out_dir=tmp, spec_out=os.path.join(tmp, "s2.json"),
                                      confirm=lambda plan: True, base_url=url, model="stub", key="x",
                                      runner_fn=_fake_runner_factory(calls))
        rb = _with_stub(None, run_bad, handler=_LoopHandler)
        assert rb["ok"] is False and rb["stage"] == "draft" and calls == []

        _LoopHandler.spec_obj = good
        def boom(spec_path, out_dir, do_drawings=True):
            raise RuntimeError("SW 掉了")
        def run_boom(url):
            return ai_bridge.run_loop("x", out_dir=tmp, spec_out=os.path.join(tmp, "s3.json"),
                                      confirm=lambda plan: True, base_url=url, model="stub", key="x",
                                      runner_fn=boom)
        re_ = _with_stub(None, run_boom, handler=_LoopHandler)
        assert re_["ok"] is False and "SW 掉了" in re_["reason"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_py_compile():
    for f in ("pipeline/spec.py", "pipeline/modeler.py", "pipeline/drafting.py",
              "pipeline/cutlist.py", "pipeline/runner.py", "pipeline/ai_bridge.py",
              "pipeline/materials.py", "dfm.py"):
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
