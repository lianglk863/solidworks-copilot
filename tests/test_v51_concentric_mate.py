# -*- coding: utf-8 -*-
"""V3.16 同轴心配合（concentric）：圆柱面轴线识别 → 旋转对齐 → 轴线重合 → 自由度/复核/fail-closed。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, assembly_package as ap  # noqa: E402

# 100×60×10 底板（z −5..5），在 (30,10) 处有 φ12（r6）通孔，孔圆柱面 z −5..5、轴线中点 (30,10,0)
BASE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [100, 60, 10], "center": [0, 0, 0]},
    {"op": "CUT_CYL", "radius": 6, "height": 20, "center": [30, 10, 0], "axis": "Z"}]}
# φ10×18 销轴（r5 < r6 间隙配合），轴向分别沿 Z / X
PIN_Z = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 5, "height": 18, "center": [0, 0, 0], "axis": "Z"}]}
PIN_X = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 5, "height": 18, "center": [0, 0, 0], "axis": "X"}]}
# 过盈销（r7 > r6）→ 必须被干涉门禁拦住
PIN_BIG = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 7, "height": 18, "center": [0, 0, 0], "axis": "Z"}]}
BOX = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [20, 20, 20], "center": [0, 0, 0]}]}


def _build(tmp_path, tag, parts, mates):
    return ap.build_assembly(parts, mates, out_dir=str(tmp_path / tag), name=tag,
                             explode={"mode": "direction", "direction": [0, 0, 1], "spacing_mm": 20})


def test_concentric_axis_alignment_and_dof(tmp_path):
    r = _build(tmp_path, "cz", [{"name": "base", "program": BASE}, {"name": "pin", "program": PIN_Z}],
               [{"type": "fix", "part": "base", "at": [0, 0, 0]},
                {"type": "concentric", "a": "base", "b": "pin"}])
    assert r["ok"] and r["status"] == "ok", r.get("text")
    # 销轴被移到孔中心 (30,10,0)
    assert r["stages"]["mate_solve"]["placed"]["pin"] == [30.0, 10.0, 0.0]
    cv = r["stages"]["mate_solve"]["concentric_verify"]
    assert len(cv) == 1 and cv[0]["ok"] is True
    assert cv[0]["line_distance_mm"] < 1e-6 and cv[0]["angle_deg"] < 1e-6
    assert abs(cv[0]["axial_offset_mm"]) < 1e-6
    # 自由度：绕 Z 旋转自由（rz），平移全约束，机械上沿轴滑移在 dof_note 如实说明
    dof = r["dof_analysis"]
    pin = dof["parts"]["pin"]
    assert pin["rotation_constrained"] is True
    assert pin["free_rotation_axes"] == ["rz"] and pin["free_translation_axes"] == []
    assert pin["dof"] == 1
    assert pin["constraints"][0]["type"] == "concentric" and pin["constraints"][0]["with"] == "base"
    assert "滑移" in pin["dof_note"]
    assert dof["rotation_solver"] == "concentric_only"
    assert dof["parts"]["base"]["rotation_constrained"] is False   # 基准件未加旋转约束，如实报告
    # 间隙配合 → 干涉 0
    assert r["stages"]["interference"]["ok"] is True
    assert r["stages"]["interference"]["intersecting_pairs"] == 0


def test_concentric_rotates_oblique_axis_offset_and_spin(tmp_path):
    # 轴向沿 X 的销轴：必须自动旋转 90° 才能进 Z 向孔
    r = _build(tmp_path, "cx", [{"name": "base", "program": BASE}, {"name": "pinx", "program": PIN_X}],
               [{"type": "fix", "part": "base", "at": [0, 0, 0]},
                {"type": "concentric", "a": "base", "b": "pinx"}])
    assert r["ok"], r.get("text")
    rot = r["stages"]["mate_solve"]["rotation"]["pinx"]
    assert abs(rot["deg"] - 90.0) < 1e-6
    assert abs(abs(rot["axis"][1]) - 1.0) < 1e-6          # 绕 Y 轴 ±90°
    cv = r["stages"]["mate_solve"]["concentric_verify"][0]
    assert cv["ok"] and cv["line_distance_mm"] < 1e-6 and cv["angle_deg"] < 1e-6
    assert r["stages"]["interference"]["ok"] is True
    assert r["stages"]["interference"]["intersecting_pairs"] == 0

    # 轴向偏移 + 自转相位：销轴中心抬到 z=20，仍保持同轴
    r2 = _build(tmp_path, "co", [{"name": "base", "program": BASE}, {"name": "pinx", "program": PIN_X}],
                [{"type": "fix", "part": "base", "at": [0, 0, 0]},
                 {"type": "concentric", "a": "base", "b": "pinx", "offset_mm": 20.0, "spin_deg": 90.0}])
    assert r2["ok"], r2.get("text")
    assert r2["stages"]["mate_solve"]["placed"]["pinx"] == [30.0, 10.0, 20.0]
    cv2 = r2["stages"]["mate_solve"]["concentric_verify"][0]
    assert cv2["ok"] and abs(cv2["axial_offset_mm"] - 20.0) < 1e-4 and cv2["line_distance_mm"] < 1e-6
    # 抬到 z=20 后销轴 z 11..29，与底板 z −5..5 不再相交
    assert r2["stages"]["interference"]["intersecting_pairs"] == 0


def test_concentric_fail_closed_cases(tmp_path):
    base = {"name": "base", "program": BASE}
    fixb = {"type": "fix", "part": "base", "at": [0, 0, 0]}

    # 1) 无圆柱面 → MATE_NO_CYLINDER（不猜轴线）
    r = _build(tmp_path, "n1", [base, {"name": "box", "program": BOX}],
               [fixb, {"type": "concentric", "a": "base", "b": "box"}])
    assert r["ok"] is False and r["code"] == "MATE_NO_CYLINDER", r.get("code")

    # 2) 显式筛选的轴向没有圆柱面 → MATE_AXIS_NOT_FOUND
    r = _build(tmp_path, "n2", [base, {"name": "pin", "program": PIN_Z}],
               [fixb, {"type": "concentric", "a": "base", "b": "pin", "axis_a": "X"}])
    assert r["ok"] is False and r["code"] == "MATE_AXIS_NOT_FOUND", r.get("code")

    # 3) 过盈（r7 销进 r6 孔）→ 几何干涉门禁拦住
    r = _build(tmp_path, "n3", [base, {"name": "big", "program": PIN_BIG}],
               [fixb, {"type": "concentric", "a": "base", "b": "big"}])
    assert r["ok"] is False and r["code"] == "ASSEMBLY_INTERFERENCE", r.get("code")
    assert any(p["a"] == "big" or p["b"] == "big" for p in r["stages"]["interference"]["pairs"])

    # 4) 同轴心与显式角度对同一零件给出不同朝向 → MATE_CONFLICT
    r = _build(tmp_path, "n4", [base, {"name": "pinx", "program": PIN_X}],
               [fixb, {"type": "concentric", "a": "base", "b": "pinx"},
                {"type": "angle", "part": "pinx", "axis": "Z", "deg": 45}])
    assert r["ok"] is False and r["code"] == "MATE_CONFLICT", r.get("code")

    # 5) 输入校验：非法 axis / 非数值 offset
    r = _build(tmp_path, "n5", [base, {"name": "pin", "program": PIN_Z}],
               [fixb, {"type": "concentric", "a": "base", "b": "pin", "axis_a": "W"}])
    assert r["ok"] is False and r["code"] == "MATE_BAD_AXIS"
    r = _build(tmp_path, "n6", [base, {"name": "pin", "program": PIN_Z}],
               [fixb, {"type": "concentric", "a": "base", "b": "pin", "offset_mm": "10"}])
    assert r["ok"] is False and r["code"] == "MATE_BAD_CONCENTRIC"


def test_agent_schema_and_capability_document_concentric():
    spec = {t["name"]: t for t in agent.TOOL_SPECS}["assembly_delivery"]
    assert "concentric" in spec["description"]
    assert "concentric" in spec["parameters"]["properties"]["mates"]["description"]
    for k in ("axis_a", "offset_mm", "spin_deg"):
        assert k in spec["parameters"]["properties"]["mates"]["description"]
    entries = {e["id"]: e for e in agent.capabilities.load()["entries"]}
    assert "concentric" in entries["assembly_delivery"]["limitation"]
    adv = entries["assembly.advanced_mates"]
    assert adv["level"] == "verified" and "FreeCAD" in adv["limitation"] and "确定性" in adv["limitation"]
    assert entries["assembly_delivery"]["level"] == "verified"
