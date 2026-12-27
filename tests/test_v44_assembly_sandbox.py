# -*- coding: utf-8 -*-
"""V3.10 实测：隔离沙箱执行模型源码（承接翻译器覆盖不到的 CadQuery 输出）+ 装配层级交付。"""
import json
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, assembly_package as ap, gen_adapter, sandbox_exec as sb  # noqa: E402

GOOD_CQ = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(100, 60, 10).faces('>Z').workplane().circle(15).cutBlind(-5)\n"
    "r = cq.Workplane('XY').cylinder(8, 30)\n"
    "result = w.cut(r)\n"
)
ANALYTIC_MM3 = 100 * 60 * 10 - 3.141592653589793 * 15 ** 2 * 5 - 3.141592653589793 * 8 ** 2 * 5

BASE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [100, 60, 10], "center": [0, 0, 0]}]}
PLATE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [40, 30, 8], "center": [0, 0, 0]},
    {"op": "CUT_CYL", "radius": 5, "height": 20, "center": [0, 0, 0], "axis": "Z"}]}
PIN = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 4.5, "height": 18, "center": [0, 0, 0], "axis": "Z"}]}


def _asm_inputs():
    parts = [{"name": "base", "program": BASE}, {"name": "plate", "program": PLATE},
             {"name": "pin", "program": PIN}]
    mates = [{"type": "fix", "part": "base", "at": [0, 0, 0]},
             {"type": "mate", "a": "base", "b": "plate", "gap": 0},
             {"type": "mate", "a": "plate", "b": "pin", "gap": 0}]
    tree = {"name": "demo_asm", "children": [
        {"name": "welded_base", "children": [{"part": "base", "qty": 1}]},
        {"name": "top_cover", "children": [{"part": "plate", "qty": 1}, {"part": "pin", "qty": 2}]}]}
    return parts, mates, tree


# ---------------------------------------------------------------- 沙箱
def test_sandbox_executes_cadquery_and_reports_isolation(tmp_path):
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="v44")
    assert r["ok"] and r["status"] == "ok", r.get("text")
    assert r["step"] and os.path.getsize(r["step"]) > 1000
    v = float((r["kernel"] or {}).get("volume_mm3") or r["stats"]["volume_mm3"])
    assert abs(v - ANALYTIC_MM3) < 5.0, (v, ANALYTIC_MM3)
    iso = r["isolation"]
    assert iso["level"] == "process_guarded" and iso["container"] is False
    assert iso["network_isolated"] is False and iso["filesystem_isolated"] is False
    assert r["auto_release_allowed"] is False
    # 垫片未实现的构造如实拒绝
    f = sb.execute_cadquery("import cadquery as cq\nresult = cq.Workplane('XY').box(10, 10, 10).fillet(1)\n",
                            out_dir=str(tmp_path / "sbx"), name="fillet")
    assert f["ok"] is False and f["code"] == "CQ_SHIM_UNSUPPORTED"


def test_sandbox_static_whitelist_rejects_without_side_effects(tmp_path):
    marker = tmp_path / "pwned.txt"
    bad_cases = [
        ("import os\nresult = None\n", "FORBIDDEN_IMPORT"),
        ("open(%r, 'w')\n" % str(marker), "FORBIDDEN_NAME"),
        ("import cadquery as cq\nx = cq.Workplane.__class__\n", "FORBIDDEN_ATTRIBUTE"),
        ("import subprocess\n", "FORBIDDEN_IMPORT"),
        ("with x:\n    pass\n", "FORBIDDEN_STATEMENT"),
        ("import math\n__import__('os')\n", "FORBIDDEN_NAME"),
        ("import cadquery as cq\nresult = cq.Workplane('XY').box(1, 1, 1)\n", None),
    ]
    for code, want in bad_cases[:-1]:
        r = sb.execute_cadquery(code, out_dir=str(tmp_path / "sbx"), name="bad")
        assert r["ok"] is False and r["code"] == "SANDBOX_CODE_REJECTED", (code, r)
        assert (r.get("violation") or {}).get("code") == want, (code, r.get("violation"))
    assert not marker.exists()
    assert sb.sandbox_info()["isolation"]["network_isolated"] is False


def test_http_backend_untranslatable_falls_back_to_sandbox(tmp_path):
    def infer(_obs):
        return {"cadquery_code": GOOD_CQ}

    gen_adapter.register_backend("cad_recode", infer, backend_kind="http_cadquery_v1.5")
    try:
        # 翻译器覆盖不到（faces/cutBlind）→ 未开沙箱时直接拒绝
        rej = gen_adapter.propose_from_upstream("cad_recode", {}, allow_upstream=True,
                                                out_dir=str(tmp_path / "a"), config_path="")
        assert rej["ok"] is False and rej["code"] == "UPSTREAM_TRANSLATE_FAILED"
        # 开沙箱 → 进程隔离执行 + OCP 内核复检；V3.11 起 trace 可重建为可编辑 cadcmd/1 程序
        ok = gen_adapter.propose_from_upstream("cad_recode", {}, allow_upstream=True,
                                               out_dir=str(tmp_path / "b"), config_path="",
                                               allow_sandbox=True)
        assert ok["ok"] is True and ok["program_source"] == "sandbox_trace_rebuilt", ok.get("text")
        assert ok["program"]["template"] == "generic_csg"
        assert ok["volume_check"]["ok"] is True and ok["volume_check"]["relative_diff"] < 0.005
        assert os.path.isfile(ok["step"]) and ok["auto_release_allowed"] is False
        assert ok["sandbox"]["isolation"]["level"] == "process_guarded"
        assert ok["translation"]["code"] == "UNSUPPORTED_CADQUERY"
    finally:
        gen_adapter.unregister_backend("cad_recode")

    gen_adapter.register_backend("cad_recode", lambda _o: {"cadquery_code": "import os\nresult = os.system('echo x')\n"},
                                backend_kind="http_cadquery_v1.5")
    try:
        bad = gen_adapter.propose_from_upstream("cad_recode", {}, allow_upstream=True,
                                                out_dir=str(tmp_path / "c"), config_path="",
                                                allow_sandbox=True)
        assert bad["ok"] is False and bad["code"] == "SANDBOX_CANDIDATE_FAILED"
        assert bad["sandbox"]["code"] == "SANDBOX_CODE_REJECTED"
    finally:
        gen_adapter.unregister_backend("cad_recode")


# ---------------------------------------------------------------- 装配
def test_assembly_delivery_end_to_end(tmp_path):
    parts, mates, tree = _asm_inputs()
    r = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "asm"), name="v44_asm",
                          explode={"mode": "direction", "direction": [0, 0, 1], "spacing_mm": 30})
    assert r["ok"] and r["status"] == "ok", r.get("text")
    st = r["stages"]
    assert st["parts_ready"]["ok"] and st["mate_solve"]["ok"] and st["assembly_fcstd"]["ok"]
    placed = st["mate_solve"]["placed"]
    assert placed["base"] == [0.0, 0.0, 0.0]
    assert placed["plate"] == [0.0, 0.0, 9.0]      # 基体顶面 z=5 + 板半高 4
    assert placed["pin"] == [0.0, 0.0, 22.0]       # 板顶面 13 + 销半高 9
    assert st["interference"]["ok"] and st["interference"]["intersecting_pairs"] == 0
    assert st["assembly_fcstd"]["reopen"]["ok"] is True
    assert st["assembly_fcstd"]["reopen"]["groups"] == 3 and st["assembly_fcstd"]["reopen"]["features"] == 3
    bom = st["bom_tree"]
    assert len(bom["rows"]) == 3 and bom["totals"]["instances"] == 4
    assert [c.get("name") for c in bom["tree"]["children"]] == ["welded_base", "top_cover"]
    assert abs(bom["totals"]["volume_mm3"] - 70116.792) < 0.5
    assert abs(bom["totals"]["mass_kg"] - 0.5594) < 0.002
    ex = st["exploded_view"]
    assert ex["ok"] and ex["offsets"] == {"base": [0.0, 0.0, 0.0], "plate": [0.0, 0.0, 30.0],
                                          "pin": [0.0, 0.0, 60.0]}
    for k in ("assembly_fcstd", "exploded_fcstd", "exploded_step", "exploded_svg"):
        assert os.path.isfile(r["artifacts"][k]) and os.path.getsize(r["artifacts"][k]) > 500
    root = ET.parse(r["artifacts"]["exploded_svg"]).getroot()
    tags = [e.tag.split("}")[-1] for e in root.iter()]
    assert tags.count("polygon") > 20 and "base" in ET.tostring(root, encoding="unicode")
    m = json.load(open(r["manifest"], encoding="utf-8"))
    assert m["auto_release_allowed"] is False and m["ok"] is True
    assert len(m.get("artifact_sha256") or {}) >= 4


def test_assembly_fail_closed_and_interference(tmp_path):
    parts, mates, tree = _asm_inputs()
    # 1) 欠约束：去掉 fix，mate 链无绝对位置
    r1 = ap.build_assembly(parts, mates[1:], tree, out_dir=str(tmp_path / "u"), name="u")
    assert r1["ok"] is False and r1["code"] == "ASSEMBLY_UNDER_CONSTRAINED"
    assert any(f["part"] in ("base", "plate", "pin") for f in r1.get("floating") or [])
    # 2) 冲突：同一零件被 fix 两次到不同位置
    cm = mates + [{"type": "fix", "part": "base", "at": [5, 0, 0]}]
    r2 = ap.build_assembly(parts, cm, tree, out_dir=str(tmp_path / "c"), name="c")
    assert r2["ok"] is False and r2["code"] == "MATE_CONFLICT"
    # 3) 干涉：plate 被强制压进 base 内部（fix z=0）
    im = [{"type": "fix", "part": "base", "at": [0, 0, 0]}, {"type": "fix", "part": "plate", "at": [0, 0, 0]},
          {"type": "mate", "a": "plate", "b": "pin", "gap": 0}]
    r3 = ap.build_assembly(parts, im, tree, out_dir=str(tmp_path / "i"), name="i")
    assert r3["ok"] is False and r3["code"] == "ASSEMBLY_INTERFERENCE"
    ix = r3["stages"]["interference"]
    assert ix["checked"] and ix["intersecting_pairs"] >= 1
    assert any({p["a"], p["b"]} == {"base", "plate"} for p in ix["pairs"])
    # 4) 输入非法 / BOM 树引用不存在的零件
    r4 = ap.build_assembly(parts, mates, {"name": "x", "children": [{"part": "ghost"}]},
                           out_dir=str(tmp_path / "t"), name="t")
    assert r4["ok"] is False and r4["code"] == "TREE_UNKNOWN_PART"
    r5 = ap.build_assembly(parts[:1], [], None, out_dir=str(tmp_path / "s"), name="s")
    assert r5["ok"] is False and r5["code"] == "ASSEMBLY_NEEDS_MULTIPLE_PARTS"


def test_agent_tools_registered_and_schema(tmp_path):
    names = {t["name"]: t for t in agent.TOOL_SPECS}
    for n in ("sandbox_execute", "assembly_delivery", "cadquery_translate", "candidate_delivery"):
        assert n in names
    assert names["sandbox_execute"]["parameters"]["required"] == ["code"]
    assert names["assembly_delivery"]["parameters"]["required"] == ["parts"]
    r = agent.dispatch("sandbox_execute", {"code": GOOD_CQ, "out_dir": str(tmp_path / "d")})
    assert r["ok"] and r["step"] and os.path.isfile(r["step"])
    bad = agent.dispatch("sandbox_execute", {"code": "import os\nresult=None\n"})
    assert bad["ok"] is False and bad["code"] == "SANDBOX_CODE_REJECTED"
