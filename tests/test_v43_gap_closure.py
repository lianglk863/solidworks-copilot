# -*- coding: utf-8 -*-
"""V3.9 缺口补齐实测：候选→可编辑 FreeCAD 特征树→交付包（FCStd/STEP/图纸/BOM/公差链）。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, cad_candidate, cadquery_translator as cqt, candidate_fc, delivery_package  # noqa: E402

CQ_CODE = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(100, 60, 10).cut("
    "cq.Workplane('XY', origin=(0, 0, 0)).cylinder(8, 30))\n"
    "r = w.union(cq.Workplane('XY', origin=(70, 0, 0)).box(20, 20, 10))\n"
    "r = r.union(cq.Workplane('XY', origin=(-70, 0, 0)).box(20, 20, 10))\n"
)


def test_csg_candidate_delivery_end_to_end(tmp_path):
    tr = cqt.translate(CQ_CODE)
    assert tr["ok"]
    r = delivery_package.build_delivery(tr["program"], out_dir=str(tmp_path / "pkg"), name="v43")
    assert r["ok"], r.get("text")
    st = r["stages"]
    assert st["kernel_compile"]["ok"] and st["editable_fcstd"]["ok"]
    assert st["volume_consistency"]["ok"] and st["volume_consistency"]["relative_diff"] < 1e-4
    para = st["editable_fcstd"]["parametric"]
    assert para["ok"] is True and para["native_feature_count"] >= 4
    assert para["expression_count"] >= 15 and para["undo_mode"] == 1
    et = para["edit_trace"]
    assert et["applied"]["alias"] == "op00_lx"
    assert et["after_edit"]["volume_mm3"] > et["after_undo"]["volume_mm3"]
    assert abs(et["after_undo"]["volume_mm3"] - st["volume_consistency"]["fcstd_mm3"]) < 1e-2
    assert abs(et["after_redo"]["volume_mm3"] - et["after_edit"]["volume_mm3"]) < 1e-2
    assert st["editable_fcstd"]["reopen"]["ok"] is True
    assert st["editable_fcstd"]["step_verify"]["ok"] is True
    dr = st["drawing"]
    assert dr["ok"] and all(dr["gate"].get(k) is True for k in ("ok", "views_ok", "dimensions_ok", "bom_ok"))
    assert dr["gate"].get("bom_min") == 3  # 模板含基体+多 ADD 图元：阈值仍 ≥3
    assert dr["bom_count"] >= 3 and dr["interference"]["checked"] is True
    assert st["tolerance_chain"]["status"] == "needs_input"
    for k in ("drawing_dxf", "drawing_svg", "drawing_pdf", "compile_step", "fcstd", "fcstd_step"):
        assert os.path.isfile(r["artifacts"][k]) and os.path.getsize(r["artifacts"][k]) > 1000
    assert os.path.isfile(r["manifest"])
    m = json.load(open(r["manifest"], encoding="utf-8"))
    assert m["auto_release_allowed"] is False and m["ok"] is True
    assert len(m.get("artifact_sha256") or {}) >= 6


def test_delivery_with_tolerance_chain_and_agent_tools(tmp_path):
    tr = cqt.translate(CQ_CODE)
    chain = {"name": "示例尺寸链", "method": "both", "links": [
        {"name": "A", "nominal": 100, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
        {"name": "B", "nominal": 20, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]}
    r = delivery_package.build_delivery(tr["program"], out_dir=str(tmp_path / "tol"),
                                        name="v43_tol", do_drawing=False, tolerance=chain)
    assert r["ok"], r.get("text")
    tc = r["stages"]["tolerance_chain"]
    assert tc["ok"] is True and tc["status"] != "needs_input"
    # 工具层：cadquery_translate / candidate_delivery 已注册并可 dispatch
    names = [t["name"] for t in agent.TOOL_SPECS]
    assert "cadquery_translate" in names and "candidate_delivery" in names
    a = agent.dispatch("cadquery_translate", {"code": CQ_CODE})
    assert a["ok"] and a["program"]["template"] == "generic_csg"
    bad = agent.dispatch("cadquery_translate", {"code": "import os"})
    assert bad["ok"] is False and bad["code"] == "UNSUPPORTED_CADQUERY"
    b = agent.dispatch("candidate_delivery", {"program": a["program"],
                                              "out_dir": str(tmp_path / "agent"),
                                              "do_drawing": False})
    assert b["ok"] and b["stages"]["editable_fcstd"]["parametric"]["ok"] is True
    missing = agent.dispatch("candidate_delivery", {"program": None})
    assert missing["ok"] is False and missing["code"] == "PROGRAM_REQUIRED"


def test_template_candidate_fcstd_with_native_features(tmp_path):
    prog = cad_candidate.default_program("bracket_plate")
    prog["commands"] = list(prog["commands"]) + [
        {"op": "ADD_BOX", "size": [60, 40, 30], "center": [0, 0, 250]},
        {"op": "CUT_CYL", "radius": 8, "height": 80, "axis": "Z", "center": [0, 0, 250]}]
    comp = cad_candidate.compile_program(prog, out_dir=str(tmp_path / "c"), name="bp", export=True)
    assert comp["ok"], comp.get("text")
    r = candidate_fc.to_fcstd(prog, out_dir=str(tmp_path / "fc"), name="bp_fc")
    assert r["ok"], r.get("text")
    assert r["step_verify"]["ok"] is True
    tree = r["tree"]
    types = [o["type"] for o in tree["objects"]]
    assert "Part::Feature" in types  # 冻结模板基体
    assert "Part::Box" in types and "Part::Cylinder" in types
    assert "Part::Cut" in types and "Part::MultiFuse" in types
    assert r["parametric"]["ok"] is True and r["parametric"]["undo_mode"] == 1
    assert tree["reopen"]["ok"] is True
    rel = abs(tree["baseline"]["volume_mm3"] - comp["kernel"]["volume_mm3"]) / comp["kernel"]["volume_mm3"]
    assert rel < 0.005, rel


def test_delivery_rejects_invalid_program(tmp_path):
    r = delivery_package.build_delivery({"schema": "cadcmd/1", "template": "drum_screen",
                                         "commands": []}, out_dir=str(tmp_path), name="bad")
    assert r["ok"] is False and r["code"] == "MISSING_COMMANDS"
    assert r["auto_release_allowed"] is False
    r2 = delivery_package.build_delivery({"schema": "cadcmd/1", "template": "generic_csg",
                                          "commands": [{"op": "BUILD_TEMPLATE"}]},
                                         out_dir=str(tmp_path), name="bad2")
    assert r2["ok"] is False and r2["code"] == "NO_SOLID"
