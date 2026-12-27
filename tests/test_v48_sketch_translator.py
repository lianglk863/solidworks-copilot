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
    """V3.12 实测模型输出（截断版）作为回归夹具：不得崩溃，非法几何如实拒绝。"""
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
        # 真实输出里的自相交轮廓必须 fail-closed，不得伪装成功
        if name == "box_flange":
            assert r["ok"] is False and r["code"] == "UNSUPPORTED_CADQUERY"


def test_real_v315_full_outputs_fail_on_model_geometry_not_api():
    """V3.15 真实 GPU 完整输出（1536 token）：Sketch API 已全覆盖，.fail() 原因仅为模型几何缺陷。"""
    path = os.path.join(ROOT, "tests", "fixtures", "cadrecode_v315_full_outputs.json")
    if not os.path.isfile(path):
        return
    fx = json.load(open(path, "r", encoding="utf-8"))
    geom_codes = {"SKETCH_FACE_GEOMETRY_INVALID", "SKETCH_GEOMETRY_INVALID"}
    api_codes = {"SKETCH_FACE_NO_SOLID", "SKETCH_FACE_UNRESOLVED", "UNSUPPORTED_METHOD",
                 "UNSUPPORTED_PLANE", "NON_LITERAL_ARGS", "CADQUERY_SYNTAX_ERROR"}
    assert len(fx) == 5
    for name, item in fx.items():
        r = cadquery_translator.translate(item["code"])
        assert r["status"] in ("ok", "rejected"), (name, r)
        if not r["ok"]:
            code = (r.get("errors") or [{}])[0].get("code")
            assert code not in api_codes, (name, code, r.get("text"))
            assert code in geom_codes or r["code"] == "TRANSLATED_PROGRAM_INVALID", (name, code)
        # 沙箱支线必须在同一几何缺陷上 fail-closed，不得与翻译支线口径矛盾
        sb = sandbox_exec.execute_cadquery(item["code"], out_dir=None, name="v315fx_" + name)
        assert sb["ok"] is False and sb["code"] in (
            "SANDBOX_CODE_REJECTED", "SANDBOX_EXEC_ERROR", "CQ_SHIM_SKETCH_INVALID"), (name, sb.get("code"))
