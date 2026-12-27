# -*- coding: utf-8 -*-
"""V3.15：CAD-Recode 真实 Sketch 链的纯 AST 翻译 + 双引擎一致性 + 可编辑特征树。"""
import json
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import (cad_candidate, cadquery_translator, candidate_fc,
                      sandbox_exec, sketch_kernel)  # noqa: E402

ZX_CHAIN = """import cadquery as cq
w0=cq.Workplane('ZX',origin=(0,-30,0))
result=w0.sketch().segment((-50,-50),(50,-50)).segment((50,-50),(50,50)).segment((50,50),(-50,50)).close().assemble().finalize().extrude(-10).union(w0.sketch().segment((-20,-20),(20,-20)).segment((20,-20),(20,20)).segment((20,20),(-20,20)).close().assemble().finalize().extrude(10))
"""

FACE_HOLE = """import cadquery as cq
w0=cq.Workplane('XY',origin=(0,0,0))
result=w0.sketch().segment((-50,-30),(50,-30)).segment((50,-30),(50,30)).segment((50,30),(-50,30)).close().assemble().finalize().extrude(10).reset().face(w0.sketch().segment((-50,-30),(50,-30)).segment((50,-30),(50,30)).segment((50,30),(-50,30)).close().assemble(), mode='s').push([(20,0)]).circle(8,mode='s').finalize().extrude(-10)
"""


def test_sketch_chain_translate_compile_and_fcstd(tmp_path):
    r = cadquery_translator.translate(ZX_CHAIN)
    assert r["ok"] is True and r["executed_python"] is False
    assert r["ops"] == ["ADD_SKETCH", "ADD_SKETCH"]
    assert r["translator"] == "sketch_ast_v1"
    prog = r["program"]
    assert prog["template"] == "generic_csg"
    c = cad_candidate.compile_program(prog, out_dir=str(tmp_path), name="zx")
    assert c["ok"] and abs(c["kernel"]["volume_mm3"] - 116000.0) < 1.0

    fc = candidate_fc.to_fcstd(prog, out_dir=str(tmp_path / "fc"), name="zx_fc",
                               verify=False, timeout=300)
    assert fc["ok"], fc.get("text")
    para = fc["parametric"]
    assert para["ok"] is True
    assert para["native_feature_count"] >= 3
    assert abs((fc["tree"]["baseline"] or {}).get("volume_mm3", 0.0) - 116000.0) < 1.0
    et = para["edit_trace"]
    assert et["after_edit"]["volume_mm3"] > et["after_undo"]["volume_mm3"] > 0
    assert abs(et["after_redo"]["volume_mm3"] - et["after_edit"]["volume_mm3"]) < 1e-3


def test_face_selection_hole_and_compound_loop(tmp_path):
    r = cadquery_translator.translate(FACE_HOLE)
    assert r["ok"] is True, r.get("text")
    assert r["ops"] == ["ADD_SKETCH", "CUT_SKETCH"]
    c = cad_candidate.compile_program(r["program"], out_dir=str(tmp_path), name="fh")
    expect = 100 * 60 * 10 - math.pi * 64 * 10
    assert c["ok"] and abs(c["kernel"]["volume_mm3"] - expect) < 1.0


def test_arc3_sketch_and_holes_in_kernel():
    arc = {"edges": [
        {"type": "arc3", "a": [0, 0], "m": [10, 10], "b": [20, 0]},
        {"type": "line", "a": [20, 0], "b": [0, 0]},
    ]}
    s = sketch_kernel.extrude_sketch([arc], "XY", [0, 0, 0], 5)
    # 半圆半径 10（过 (0,0)-(10,10)-(20,0)），面积 π·10²/2，拉伸 5
    assert abs(sketch_kernel.volume_mm3(s) - math.pi * 100 / 2 * 5) < 1.0
    rect = {"edges": [
        {"type": "line", "a": [0, 0], "b": [100, 0]},
        {"type": "line", "a": [100, 0], "b": [100, 60]},
        {"type": "line", "a": [100, 60], "b": [0, 60]},
        {"type": "line", "a": [0, 60], "b": [0, 0]},
    ]}
    hole = {"edges": [{"type": "circle", "center": [50, 30], "radius": 10}]}
    s2 = sketch_kernel.extrude_sketch([rect, hole], "XY", [0, 0, 0], 10)
    assert abs(sketch_kernel.volume_mm3(s2) - (60000 - math.pi * 100 * 10)) < 1.0


def test_translator_and_sandbox_engine_parity(tmp_path):
    code = ZX_CHAIN.replace("result=", "r=").replace("\nr=", "\nresult=", 1)
    tr = cadquery_translator.translate(code)
    assert tr["ok"] is True
    c = cad_candidate.compile_program(tr["program"], out_dir=str(tmp_path), name="p_tr")
    sb = sandbox_exec.execute_cadquery(code, out_dir=str(tmp_path), name="p_sb")
    assert sb["ok"], sb.get("text")
    assert c["ok"] and abs(c["kernel"]["volume_mm3"] - sb["stats"]["volume_mm3"]) < 1.0


def test_sketch_fail_closed_never_executes_model_code(tmp_path):
    marker = tmp_path / "pwned.txt"
    cases = [
        "import os\nopen(%r, 'w').write('x')\n" % str(marker).replace("\\", "/"),
        "import cadquery as cq\nresult = cq.Workplane('XY').sketch().segment((0,0),(10,0)).assemble().finalize().extrude(5)",
        "import cadquery as cq\nw=cq.Workplane('XY')\nresult=w.sketch().segment((0,0),(10,0)).segment((10,0),(10,10)).assemble().finalize().extrude(5)",
    ]
    for code in cases:
        r = cadquery_translator.translate(code)
        assert r["ok"] is False and r["status"] == "rejected", (code, r)
    assert not marker.exists()


def test_real_v312_model_outputs_recorded_as_fixtures():
    """V3.12 实测模型输出（截断版）作为回归夹具：不得崩溃；V3.18 起自相交轮廓由修复层
    修过后接受（动作须记账），关闭修复时仍 fail-closed。"""
    path = os.path.join(ROOT, "tests", "fixtures", "cadrecode_v312_outputs.json")
    if not os.path.isfile(path):
        return
    fx = json.load(open(path, "r", encoding="utf-8"))
    for name, item in fx.items():
        code = item.get("code") or ""
        if not code.startswith("import"):
            continue
        r = cadquery_translator.translate(code)
        assert r.get("status") in ("ok", "rejected"), (name, r)
        if name == "box_flange":
            actions = [a for rp in (r.get("sketch_repairs") or []) for a in rp.get("actions", [])]
            assert r["ok"] is True and r["repaired"] is True, r.get("text")
            assert any(a.startswith("self_intersection_resolved") for a in actions), actions
            try:
                sketch_kernel.set_repair_enabled(False)
                raw = cadquery_translator.translate(code)
            finally:
                sketch_kernel.set_repair_enabled(True)
            assert raw["ok"] is False and raw["code"] == "UNSUPPORTED_CADQUERY"


def test_real_v315_full_outputs_fail_on_model_geometry_not_api():
    """V3.15 真实 GPU 完整输出（1536 token）：原始口径报错只可能是模型几何缺陷（非缺 Sketch API）；
    V3.18 起确定性修复层使其全部可翻译（动作记账），关闭修复时仍 0/5 拒绝。"""
    path = os.path.join(ROOT, "tests", "fixtures", "cadrecode_v315_full_outputs.json")
    if not os.path.isfile(path):
        return
    fx = json.load(open(path, "r", encoding="utf-8"))
    geom_codes = {"SKETCH_FACE_GEOMETRY_INVALID", "SKETCH_GEOMETRY_INVALID"}
    api_codes = {"SKETCH_FACE_NO_SOLID", "SKETCH_FACE_UNRESOLVED", "UNSUPPORTED_METHOD",
                 "UNSUPPORTED_PLANE", "NON_LITERAL_ARGS", "CADQUERY_SYNTAX_ERROR"}
    assert len(fx) == 5
    for name, item in fx.items():
        # 原始口径（关修复）：拒绝原因必须落在几何缺陷上
        try:
            sketch_kernel.set_repair_enabled(False)
            r0 = cadquery_translator.translate(item["code"])
        finally:
            sketch_kernel.set_repair_enabled(True)
        assert r0["ok"] is False, (name, r0.get("text"))
        code = (r0.get("errors") or [{}])[0].get("code")
        assert code not in api_codes, (name, code, r0.get("text"))
        assert code in geom_codes or r0["code"] == "TRANSLATED_PROGRAM_INVALID", (name, code)
        # 修复口径：翻译通过且修复动作非空（不是静默放行）
        r1 = cadquery_translator.translate(item["code"])
        assert r1["ok"] is True and r1["repaired"] is True, (name, r1.get("text"))
        acts = [a for rp in (r1.get("sketch_repairs") or []) for a in rp.get("actions", [])]
        assert len(acts) >= 1, name
        # 沙箱支线（直接执行模型代码）仍整体 fail-closed，不得因修复层而放行未经翻译的代码
        sb = sandbox_exec.execute_cadquery(item["code"], out_dir=None, name="v315fx_" + name)
        assert sb["ok"] is False and sb["code"] in (
            "SANDBOX_CODE_REJECTED", "SANDBOX_EXEC_ERROR", "CQ_SHIM_SKETCH_INVALID",
            "SANDBOX_NO_RESULT"), (name, sb.get("code"))
