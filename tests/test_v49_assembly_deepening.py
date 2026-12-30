# -*- coding: utf-8 -*-
"""V3.15 B/C 遗留处置：装配角度配合/自由度分析/qty>1 实体实例/装配尺寸链。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, assembly_package as ap  # noqa: E402

BASE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [100, 60, 10], "center": [0, 0, 0]}]}
PLATE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [40, 30, 8], "center": [0, 0, 0]},
    {"op": "CUT_CYL", "radius": 5, "height": 20, "center": [0, 0, 0], "axis": "Z"}]}
PIN = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 4.5, "height": 18, "center": [0, 0, 0], "axis": "Z"}]}


def _inputs():
    parts = [{"name": "base", "program": BASE}, {"name": "plate", "program": PLATE},
             {"name": "pin", "program": PIN}]
    mates = [{"type": "fix", "part": "base", "at": [0, 0, 0]},
             {"type": "mate", "a": "base", "b": "plate", "gap": 0},
             {"type": "mate", "a": "plate", "b": "pin", "gap": 0}]
    tree = {"name": "demo_asm", "children": [
        {"name": "welded_base", "children": [{"part": "base", "qty": 1}]},
        {"name": "top_cover", "children": [{"part": "plate", "qty": 1}, {"part": "pin", "qty": 2}]}]}
    return parts, mates, tree


def test_angle_mate_and_dof_analysis(tmp_path):
    parts, mates, tree = _inputs()
    r = ap.build_assembly(parts, mates + [{"type": "angle", "part": "plate", "axis": "Z", "deg": 90}],
                          tree, out_dir=str(tmp_path / "ang"), name="ang")
    assert r["ok"] and r["status"] == "ok", r.get("text")
    dof = r["stages"]["dof_analysis"]
    assert dof["ok"] is True and dof["rotation_solver"] == "explicit_angle_only"
    assert dof["parts"]["plate"]["rotation_constrained"] is True
    assert dof["parts"]["plate"]["rotation"]["deg"] == 90.0
    assert len(dof["parts"]["plate"]["free_rotation_axes"]) == 2
    assert dof["parts"]["base"]["rotation_constrained"] is False
    assert r["stages"]["mate_solve"]["rot_constrained"] == ["plate"]
    assert r["stages"]["interference"]["ok"] is True


def test_angle_conflict_fail_closed(tmp_path):
    parts, mates, tree = _inputs()
    am = [{"type": "angle", "part": "plate", "axis": "Z", "deg": 90},
          {"type": "angle", "part": "plate", "axis": "Z", "deg": 45}]
    r = ap.build_assembly(parts, mates + am, tree, out_dir=str(tmp_path / "ac"), name="ac")
    assert r["ok"] is False and r["code"] == "MATE_CONFLICT"


def test_qty_gt_1_explicit_instance_realization(tmp_path):
    parts, mates, tree = _inputs()
    # 默认 bom_only：qty=2 不生成重复实体，manifest 如实标注
    r0 = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "bom"), name="bom")
    assert r0["ok"] and r0["qty_realization"] == "bom_only"
    assert r0["stages"]["assembly_fcstd"]["reopen"]["features"] == 3

    # 给实例偏移 → 4 个物理实例（含 2 个 pin）全部进 FCStd/爆炸/逐实例干涉
    ip = {"pin": [[0.0, 0.0, 0.0], [25.0, 0.0, 0.0]]}
    r = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "inst"), name="inst",
                          instance_placements=ip,
                          explode={"mode": "direction", "direction": [0, 0, 1], "spacing_mm": 20})
    assert r["ok"] and r["qty_realization"] == "explicit_instances", r.get("text")
    assert r["stages"]["assembly_fcstd"]["reopen"]["features"] == 4
    assert r["totals"]["realized_physical_instances"] == 4
    assert r["totals"]["instances"] == 4
    assert abs(r["totals"]["realized_volume_mm3"] - (r["totals"]["volume_mm3"] + 1145.115)) < 1.0
    assert any(k.startswith("pin#") for k in r["stages"]["exploded_view"]["offsets"])
    assert r["stages"]["interference"]["ok"] and r["stages"]["interference"]["intersecting_pairs"] == 0
    # 重叠的两个 pin 实例必须被干涉门禁拦住
    bad = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "ov"), name="ov",
                            instance_placements={"pin": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]})
    assert bad["ok"] is False and bad["code"] == "ASSEMBLY_INTERFERENCE"
    assert any({p["a"], p["b"]} == {"pin#1", "pin#2"} for p in bad["stages"]["interference"]["pairs"])
    # 缺少 qty>1 的偏移 → fail-closed
    miss = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "ms"), name="ms",
                             instance_placements={"plate": [[0.0, 0.0, 0.0]]})
    assert miss["ok"] is False and miss["code"] == "INSTANCE_PLACEMENTS_INCOMPLETE"


def test_assembly_tolerance_chain_stage(tmp_path):
    parts, mates, tree = _inputs()
    chain = {"links": [
        {"name": "底板厚度", "nominal": 10, "tol_plus": 0.1, "tol_minus": 0.1, "dir": -1},
        {"name": "间隙", "nominal": 2, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
        {"name": "板厚", "nominal": 8, "tol_plus": 0.1, "tol_minus": 0.1, "dir": -1},
    ]}
    r = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "tc"), name="tc",
                          tolerance_chain=chain)
    assert r["ok"] and r["stages"]["tolerance_chain"]["ok"] is True
    bad = ap.build_assembly(parts, mates, tree, out_dir=str(tmp_path / "tcb"), name="tcb",
                            tolerance_chain={"links": [{"name": "缺字段", "nominal": 10}]})
    assert bad["ok"] is False and bad["code"] == "ASSEMBLY_TOLERANCE_CHAIN_FAILED"


def test_agent_assembly_schema_exposes_new_params():
    spec = {t["name"]: t for t in agent.TOOL_SPECS}["assembly_delivery"]
    assert "angle" in spec["description"]
    assert "instance_placements" in spec["parameters"]["properties"]
    assert "tolerance_chain" in spec["parameters"]["properties"]
    schemas = {s["function"]["name"]: s["function"] for s in agent.tool_schemas()}
    assert schemas["assembly_delivery"]["level"] == "verified"
