# -*- coding: utf-8 -*-
"""V2.1 自建智能体离线单测：
需求解析（不编数）/ 手动指导与手动方案 / 离线路由确认门禁 / run_pipeline 确认硬门禁 /
LLM function-calling 工具循环（本地 stub）/ MCP stdio 协议往返。
不连 SolidWorks、不连真 LLM。
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import agent  # noqa: E402

T1 = ("要一个120x80的L型立式支架：底板10mm厚，四个直径11mm的安装孔离板边15mm；立板120x70x10；"
      "一片40x50x8的三角筋板；材料Q345B，表面热镀锌；技术要求去毛刺锐边倒钝，未注尺寸公差按GB/T 1804-m。")
SPEC_FILE = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")


def test_parse_requirement_full():
    p = agent.parse_requirement(T1)
    assert p["ok"], p
    s = p["spec"]
    assert (s["base"]["L"], s["base"]["W"], s["base"]["T"]) == (120.0, 80.0, 10.0)
    assert s["base"]["holes"] == {"n": 4, "d": 11.0, "edge": 15.0}
    assert (s["upright"]["W"], s["upright"]["H"], s["upright"]["T"]) == (120.0, 70.0, 10.0)
    assert (s["gusset"]["B"], s["gusset"]["H"], s["gusset"]["T"], s["gusset"]["n"]) == (40.0, 50.0, 8.0, 1)
    assert s["material"] == "Q345B" and s["surface"] == "热镀锌"
    assert any("GB/T 1804-m" in n for n in s["notes"])
    assert "孔距 90×50" in p["summary"]


def test_parse_requirement_second_sample():
    p = agent.parse_requirement("要一个100x80的L型支架：底板8mm厚，4个直径9的孔离板边12mm，立板100x60x8，两片30x40x6筋板，Q235B")
    assert p["ok"], p
    s = p["spec"]
    assert s["base"]["holes"]["d"] == 9.0 and s["gusset"]["n"] == 2
    assert s["material"] == "Q235B" and s["surface"] == ""
    assert "孔距 76×56" in p["summary"]


def test_parse_requirement_missing_not_invented():
    p = agent.parse_requirement("帮我做个支架，底板厚8mm")
    assert not p["ok"] and p["spec"] is None
    miss = "；".join(p["missing"])
    assert "底板长×宽" in miss and "立板" in miss
    p2 = agent.parse_requirement("100x80x8的支架，立板100x60x8，四个直径9的孔")
    assert not p2["ok"] and any("边距" in m or "离板边" in m for m in p2["missing"])


def test_manual_guide():
    g = agent.manual_guide("拉伸凸台怎么手动做")
    assert g["ok"] and "给定深度" in g["text"] and "拉伸凸台" in g["text"]
    g = agent.manual_guide("M8 孔多大")
    assert g["ok"] and "6.8" in g["text"] and "9.0" in g["text"]
    g = agent.manual_guide("欠定义怎么办")
    assert g["ok"] and ("欠定义" in g["text"]) and "几何关系" in g["text"]
    g = agent.manual_guide("形位公差和基准怎么标")
    assert g["ok"] and "GD&T" in g["text"]
    g = agent.manual_guide("今天天气怎么样")
    assert not g["ok"] and "内置的手动指导主题" in g["text"]


def test_manual_plan_has_numbers():
    p = agent.parse_requirement(T1)
    r = agent.manual_plan(spec=p["spec"])
    t = r["text"]
    assert r["ok"] and "标长 120、宽 80" in t and "φ11" in t and "孔距 = 90×50" in t
    assert "拉伸 70 mm" in t and "40×50×8" in t and "0.754" in t  # 底板毛重 120*80*10*7850e-9
    p2 = agent.parse_requirement("要一个100x80的支架：底板8厚，4个直径9的孔离边12，立板100x60x8，两片30x40x6筋板")
    r2 = agent.manual_plan(text="要一个100x80的支架：底板8厚，4个直径9的孔离边12，立板100x60x8，两片30x40x6筋板")
    assert r2["ok"] and "孔距 = 76×56" in r2["text"]


def _fake_report(out_dir):
    spec = {"title": "t", "material": "Q235B"}
    return {"spec": spec, "out_dir": out_dir, "elapsed_s": 1.0, "errors": [], "warnings": [],
            "parts": {"base": {"bbox_mm": [100, 80, 8], "material_applied": {"name": "Q235B", "mass_kg": 0.5024},
                               "bbox_ok": True, "volume_ok": True}},
            "assembly": {"added": [{"added": True}], "mates": [{"ok": True}], "mates_ok": True, "origins_ok": True,
                         "interference": {"checked": True, "count": 0}, "volume_ok": True},
            "drawings": [{"label": "底板", "layout": {"views": 3, "scale": "1:1"}, "dims_total": 8}],
            "cutlist": {"items": [{"dxf_ok": True}], "total_kg": 0.9}, "dfm": {}}


def test_run_pipeline_gate():
    r = agent.run_pipeline(spec_path=SPEC_FILE, confirmed=False, runner_fn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应执行")))
    assert r["need_confirm"] and not r["ok"] and "确认" in r["text"]
    r2 = agent.run_pipeline(spec={"base": {"L": 1}}, confirmed=True)
    assert not r2["ok"] and r2["stage"] == "validate"
    tmp = tempfile.mkdtemp(prefix="ag_")
    try:
        r3 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=tmp, confirmed=True, runner_fn=lambda p, o, do_drawings=True: _fake_report(o))
        assert r3["ok"] and r3["stage"] == "done"
        assert "质量 0.5024 kg" in r3["text"] and "干涉检查 0 处" in r3["text"]
        assert "配合 1 条" in r3["text"]
        assert r3["digest"]["assembly"]["mates_ok"] is True
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_offline_router_plan_confirm_cancel():
    a = agent.Agent()
    r = a.ask(T1, backend="offline")
    assert r["intent"] == "plan" and a.pending is not None and "设计单" in r["reply"]
    calls = []

    def fake_run_pipeline(spec=None, **kw):
        calls.append((spec, kw))
        return {"ok": True, "text": "假流水线已执行"}

    orig = agent.run_pipeline
    agent.run_pipeline = fake_run_pipeline
    try:
        r2 = a.ask("确认", backend="offline")
        assert r2["intent"] == "run" and len(calls) == 1 and calls[0][1].get("confirmed") is True
        assert calls[0][0]["base"]["L"] == 120.0 and a.pending is None
        r3 = a.ask(T1, backend="offline")
        assert r3["intent"] == "plan" and a.pending is not None
        r4 = a.ask("取消", backend="offline")
        assert r4["intent"] == "cancel" and a.pending is None and len(calls) == 1
        # 计划待确认时问别的，不应误执行
        a.ask(T1, backend="offline")
        r5 = a.ask("拉伸怎么手动做", backend="offline")
        assert r5["intent"] == "guide" and a.pending is None and len(calls) == 1
    finally:
        agent.run_pipeline = orig


def test_offline_router_manual_and_misc():
    a = agent.Agent()
    t = "要一个100x80的支架：底板8厚，4个直径9的孔离边12，立板100x60x8，两片30x40x6筋板，手动做"
    r = a.ask(t, backend="offline")
    assert r["intent"] == "manual_plan" and "孔距 = 76×56" in r["reply"] and a.pending is None
    assert a.ask("拉伸凸台怎么手动做", backend="offline")["intent"] == "guide"
    assert a.ask("你能做什么", backend="offline")["intent"] == "help"
    assert a.ask("有哪些输出", backend="offline")["intent"] == "list_outputs"


def test_dispatch_unknown_and_help():
    assert agent.dispatch("agent_help")["ok"] is True
    r = agent.dispatch("no_such_tool", {})
    assert not r["ok"] and "没有这个工具" in r["text"]
    r2 = agent.dispatch("manual_guide", {})
    assert not r2["ok"]
    assert len(agent.tool_schemas()) == len(agent.TOOL_SPECS) >= 12


class _StubLLM(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        _StubLLM.calls.append(body)
        msgs = body.get("messages") or []
        has_tool_result = any(m.get("role") == "tool" for m in msgs)
        if not has_tool_result:
            msg = {"role": "assistant", "content": "", "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "manual_guide", "arguments": json.dumps({"topic": "拉伸凸台怎么手动做"}, ensure_ascii=False)}}]}
        else:
            tool_txt = [m.get("content") for m in msgs if m.get("role") == "tool"][0]
            msg = {"role": "assistant", "content": "（stub）已查到手：%s" % ("给定深度" in tool_txt)}
        out = json.dumps({"choices": [{"index": 0, "message": msg}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def test_llm_tool_loop_stub():
    srv = HTTPServer(("127.0.0.1", 0), _StubLLM)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        _StubLLM.calls = []
        a = agent.Agent(base_url="http://127.0.0.1:%d/v1" % port, model="stub-model", key="k", timeout=10)
        r = a.ask("拉伸凸台怎么手动做", backend="llm")
        assert r["ok"] and r["intent"] == "llm", r
        assert r["tool_trace"] and r["tool_trace"][0]["tool"] == "manual_guide"
        assert "已查到手：True" in r["reply"]
        assert len(_StubLLM.calls) == 2 and _StubLLM.calls[0].get("tools")
        assert _StubLLM.calls[1]["messages"][-1]["role"] == "tool"
        # 端点不可达时退回离线规则并如实标注
        a2 = agent.Agent(base_url="http://127.0.0.1:9/v1", model="x", timeout=3)
        r2 = a2.ask("拉伸凸台怎么手动做", backend="llm")
        assert "LLM 端点不可用" in r2["reply"] and "给定深度" in r2["reply"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_mcp_stdio_roundtrip():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "pipeline", "agent_mcp.py")],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", env=env)
    try:
        def rpc(obj):
            p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
            p.stdin.flush()
            if obj.get("id") is None:
                return None
            line = p.stdout.readline()
            assert line.strip(), "MCP 无响应：%r" % (p.stderr.read(500) if p.stderr else "")
            return json.loads(line)

        r = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
        assert r["result"]["serverInfo"]["name"] == "solidworks-copilot-agent"
        assert "instructions" in r["result"]
        rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})
        r = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in r["result"]["tools"]]
        assert {"sw_status", "manual_guide", "manual_plan", "parse_requirement", "run_pipeline", "check_drawing", "dfm_check"} <= set(names)
        assert all("inputSchema" in t for t in r["result"]["tools"])
        r = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "parse_requirement", "arguments": {"text": T1}}})
        txt = r["result"]["content"][0]["text"]
        assert "设计单" in txt and "孔距 90×50" in txt and r["result"]["isError"] is False
        r = rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "run_pipeline", "arguments": {"spec_path": SPEC_FILE, "confirmed": False}}})
        txt = r["result"]["content"][0]["text"]
        assert "确认" in txt and r["result"]["isError"] is False and "等待用户本人确认" in txt
        r = rpc({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "manual_guide", "arguments": {"topic": "材质在哪写"}}})
        assert "gb_steel" in r["result"]["content"][0]["text"]
        r = rpc({"jsonrpc": "2.0", "id": 6, "method": "bogus/method"})
        assert r["error"]["code"] == -32601
    finally:
        try:
            p.stdin.close()
        except Exception:
            pass
        p.wait(timeout=15)


def test_py_compile_agent():
    for f in ("pipeline/agent.py", "pipeline/agent_mcp.py"):
        r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(ROOT, f)], capture_output=True, text=True)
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
            print("FAIL", fn.__name__, repr(e)[:400])
    print("passed %d/%d" % (ok, len(tests)))
    if ok != len(tests):
        sys.exit(1)
