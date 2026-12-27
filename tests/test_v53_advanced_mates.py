# -*- coding: utf-8 -*-
"""V3.17 高级/机械配合（width/gear/rack/cam/slot/hinge）+ 子装配：确定性求解 → 几何复核 → 自由度。"""
import math
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, assembly_package as ap  # noqa: E402

# φ12 孔底板：孔心 (30,10)
BASE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [100, 60, 10], "center": [0, 0, 0]},
    {"op": "CUT_CYL", "radius": 6, "height": 20, "center": [30, 10, 0], "axis": "Z"}]}
# 双孔底板：孔心 (30,10) 与 (−30,10)
BASE2 = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [100, 60, 10], "center": [0, 0, 0]},
    {"op": "CUT_CYL", "radius": 6, "height": 20, "center": [30, 10, 0], "axis": "Z"},
    {"op": "CUT_CYL", "radius": 6, "height": 20, "center": [-30, 10, 0], "axis": "Z"}]}
PIN_Z = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 5, "height": 18, "center": [0, 0, 0], "axis": "Z"}]}
GEAR_A = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 20, "height": 10, "center": [0, 0, 0], "axis": "Z"}]}
GEAR_B = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_CYL", "radius": 10, "height": 10, "center": [0, 0, 0], "axis": "Z"}]}
BOX20 = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [20, 20, 20], "center": [0, 0, 0]}]}
RACK = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [80, 20, 10], "center": [0, 0, 0]}]}
# 两平行立板（x=±20..±30）→ 内净距 40，中面 x=0
CHANNEL = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [10, 60, 40], "center": [-25, 0, 0]},
    {"op": "ADD_BOX", "size": [10, 60, 40], "center": [25, 0, 0]}]}
# 带 60×12 直槽的底板（槽沿 X，端面在 x=±30）
SLOT_PLATE = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [80, 40, 10], "center": [0, 0, 0]},
    {"op": "CUT_BOX", "size": [60, 12, 20], "center": [0, 0, 0]}]}


def _b(tmp_path, tag, parts, mates, **kw):
    return ap.build_assembly(parts, mates, out_dir=str(tmp_path / tag), name=tag,
                             explode={"mode": "direction", "direction": [0, 0, 1], "spacing_mm": 20}, **kw)


def test_gear_ratio_and_verify(tmp_path):
    r = _b(tmp_path, "gear", [{"name": "base", "program": BASE2},
                              {"name": "g1", "program": GEAR_A}, {"name": "g2", "program": GEAR_B}],
           [{"type": "fix", "part": "base", "at": [0, 0, 0]},
            {"type": "concentric", "a": "base", "b": "g1", "offset_mm": 15.0,
             "axis_a": {"dir": "Z", "origin": [30, 10, 0]}},
            {"type": "concentric", "a": "base", "b": "g2", "offset_mm": 15.0,
             "axis_a": {"dir": "Z", "origin": [-30, 10, 0]}},
            {"type": "gear", "a": "g1", "b": "g2", "teeth_a": 20, "teeth_b": 40, "angle_a": 90.0}])
    assert r["ok"], r.get("text")
    av = {v["type"]: v for v in r["advanced_verify"]}
    g = av["gear"]
    assert g["ok"] is True
    assert abs(g["spin_a_deg"] - 90.0) < 1e-6
    assert abs(g["spin_b_deg"] - (-45.0)) < 1e-6          # 外啮合反向 ratio = −20/40
    assert abs(g["ratio"] - (-0.5)) < 1e-12
    # 从动轮自由度里记了 gear 约束；两轮都带旋转
    dof = r["dof_analysis"]["parts"]["g2"]
    assert any(c["type"] == "gear" for c in dof["constraints"])
    assert r["stages"]["interference"]["ok"] is True


def test_rack_travel_and_cam_lift(tmp_path):
    # 齿条：θ=90°、节圆半径 15 → 位移 = 15·π/2 = 23.5619 mm（+X）
    r = _b(tmp_path, "rack", [{"name": "pinion", "program": GEAR_A}, {"name": "rack", "program": RACK}],
           [{"type": "fix", "part": "pinion", "at": [0, 0, 40]},
            {"type": "rack", "a": "pinion", "b": "rack", "pitch_radius_mm": 15.0,
             "angle_deg": 90.0, "travel_axis": "X"}])
    assert r["ok"], r.get("text")
    rv = {v["type"]: v for v in r["advanced_verify"]}["rack"]
    assert rv["ok"] is True
    exp = 15.0 * math.pi / 2.0
    assert abs(rv["expected_travel_mm"] - exp) < 1e-6 and abs(rv["actual_travel_mm"] - exp) < 1e-4
    assert abs(rv["pinion_angle_deg"] - 90.0) < 1e-6
    assert r["dof_analysis"]["parts"]["rack"]["free_translation_axes"] == ["x"]
    slid = [c for c in r["dof_analysis"]["parts"]["rack"]["constraints"] if c["type"] == "rack"][0]
    assert slid["slide_axis"] == "x"

    # 凸轮（简谐升程 lift_mm=10，θ=60° → 升程 10·(1−cos60)/2 = 2.5 mm）+ 升程表（profile）
    r2 = _b(tmp_path, "cam", [{"name": "base", "program": BASE},
                              {"name": "cam", "program": GEAR_A}, {"name": "follower", "program": BOX20}],
            [{"type": "fix", "part": "base", "at": [0, 0, 0]},
             {"type": "concentric", "a": "base", "b": "cam", "offset_mm": 15.0},
             {"type": "cam", "a": "cam", "b": "follower", "lift_mm": 10.0, "angle_deg": 60.0, "travel_axis": "Z",
              "base_at": [0, 0, 60]}])
    assert r2["ok"], r2.get("text")
    cv = {v["type"]: v for v in r2["advanced_verify"]}["cam"]
    assert cv["ok"] is True and abs(cv["expected_displacement_mm"] - 2.5) < 1e-6
    assert abs(cv["actual_displacement_mm"] - 2.5) < 1e-4
    assert r2["stages"]["mate_solve"]["placed"]["follower"] == [0.0, 0.0, 62.5]

    r3 = _b(tmp_path, "cam2", [{"name": "base", "program": BASE},
                               {"name": "cam", "program": GEAR_A}, {"name": "follower", "program": BOX20}],
            [{"type": "fix", "part": "base", "at": [0, 0, 0]},
             {"type": "concentric", "a": "base", "b": "cam", "offset_mm": 15.0},
             {"type": "cam", "a": "cam", "b": "follower", "angle_deg": 90.0, "travel_axis": "Z", "base_at": [0, 0, 60],
              "profile": [[0, 0], [90, 6], [180, 6], [270, 0], [360, 0]]}])
    assert r3["ok"], r3.get("text")
    cv3 = {v["type"]: v for v in r3["advanced_verify"]}["cam"]
    assert cv3["ok"] is True and abs(cv3["actual_displacement_mm"] - 6.0) < 1e-4


def test_width_slot_hinge(tmp_path):
    # 宽度：b 在两立板间居中；offset_mm=5 → 中心 x=+5
    r = _b(tmp_path, "width", [{"name": "ch", "program": CHANNEL}, {"name": "pin", "program": PIN_Z}],
           [{"type": "fix", "part": "ch", "at": [0, 0, 0]},
            {"type": "width", "a": "ch", "b": "pin", "offset_mm": 5.0}])
    assert r["ok"], r.get("text")
    wv = {v["type"]: v for v in r["advanced_verify"]}["width"]
    assert wv["ok"] is True and wv["center_error_mm"] < 1e-6
    assert r["stages"]["mate_solve"]["placed"]["pin"][0] == pytest.approx(5.0, abs=1e-6)

    # 槽：销轴落点 = 槽起点 (−30,0,0) + 12 mm → 圆心 x=−18；销轴垂直槽面
    r2 = _b(tmp_path, "slot", [{"name": "plate", "program": SLOT_PLATE}, {"name": "pin", "program": PIN_Z}],
            [{"type": "fix", "part": "plate", "at": [0, 0, 0]},
             {"type": "slot", "a": "plate", "b": "pin", "slot": {"start": [-30, 0, 0], "end": [30, 0, 0]},
              "distance_mm": 12.0}])
    assert r2["ok"], r2.get("text")
    sv = {v["type"]: v for v in r2["advanced_verify"]}["slot"]
    assert sv["ok"] is True and sv["point_to_line_mm"] < 1e-6 and sv["in_range"] is True
    assert abs(sv["param_mm"] - 12.0) < 1e-4 and sv["pin_axis_angle_deg"] < 1e-6
    assert r2["stages"]["mate_solve"]["placed"]["pin"] == [pytest.approx(-18.0, abs=1e-4), 0.0, 0.0]
    assert r2["stages"]["interference"]["ok"] is True          # φ10 销在 12 宽槽内不干涉
    pd = r2["dof_analysis"]["parts"]["pin"]
    assert pd["dof"] == 2 and "x" in pd["free_translation_axes"] and "rz" in pd["free_rotation_axes"]
    # 超程 distance_mm → clamp 到槽长 60
    r2b = _b(tmp_path, "slot2", [{"name": "plate", "program": SLOT_PLATE}, {"name": "pin", "program": PIN_Z}],
             [{"type": "fix", "part": "plate", "at": [0, 0, 0]},
              {"type": "slot", "a": "plate", "b": "pin", "slot": {"start": [-30, 0, 0], "end": [45, 0, 0]},
               "distance_mm": 99.0}])
    assert r2b["ok"], r2b.get("text")
    sv2 = {v["type"]: v for v in r2b["advanced_verify"]}["slot"]
    assert abs(sv2["param_mm"] - 75.0) < 1e-4 and sv2["ok"] is True     # clamp 到槽长 75

    # 铰链：同轴心 + 相对转角 30°（限位内）
    r3 = _b(tmp_path, "hinge", [{"name": "base", "program": BASE}, {"name": "pin", "program": PIN_Z}],
            [{"type": "fix", "part": "base", "at": [0, 0, 0]},
             {"type": "hinge", "a": "base", "b": "pin", "angle_deg": 30.0, "limits_deg": [0, 120]}])
    assert r3["ok"], r3.get("text")
    hv = {v["type"]: v for v in r3["stages"]["mate_solve"]["concentric_verify"]}["hinge"]
    assert hv["ok"] is True and abs(hv["twist_deg"] - 30.0) < 1e-6 and hv["limits_ok"] is True
    hd = r3["dof_analysis"]["parts"]["pin"]
    assert hd["free_rotation_axes"] == [] and hd["dof"] == 0
    assert any(c["type"] == "hinge" and c["angle_deg"] == 30.0 for c in hd["constraints"])


def test_advanced_mates_fail_closed(tmp_path):
    # 铰链超限位 → MATE_HINGE_LIMIT
    r = _b(tmp_path, "h1", [{"name": "base", "program": BASE}, {"name": "pin", "program": PIN_Z}],
           [{"type": "fix", "part": "base", "at": [0, 0, 0]},
            {"type": "hinge", "a": "base", "b": "pin", "angle_deg": 150.0, "limits_deg": [0, 120]}])
    assert r["ok"] is False and r["code"] == "MATE_HINGE_LIMIT", r.get("code")
    # 齿轮缺齿数/传动比 → 输入校验 MATE_BAD_GEAR
    r = _b(tmp_path, "g1", [{"name": "base", "program": BASE2}, {"name": "g1", "program": GEAR_A}, {"name": "g2", "program": GEAR_B}],
           [{"type": "fix", "part": "base", "at": [0, 0, 0]},
            {"type": "concentric", "a": "base", "b": "g1", "offset_mm": 15.0,
             "axis_a": {"dir": "Z", "origin": [30, 10, 0]}},
            {"type": "concentric", "a": "base", "b": "g2", "offset_mm": 15.0,
             "axis_a": {"dir": "Z", "origin": [-30, 10, 0]}},
            {"type": "gear", "a": "g1", "b": "g2"}])
    assert r["ok"] is False and r["code"] == "MATE_BAD_GEAR", r.get("code")
    # 齿轮无圆柱面可识别轴（b 是 box）→ MATE_NO_CYLINDER
    r = _b(tmp_path, "g2", [{"name": "base", "program": BASE}, {"name": "pin", "program": PIN_Z}, {"name": "box", "program": BOX20}],
           [{"type": "fix", "part": "base", "at": [0, 0, 0]}, {"type": "fix", "part": "box", "at": [0, 0, 40]},
            {"type": "concentric", "a": "base", "b": "pin", "offset_mm": 15.0},
            {"type": "gear", "a": "box", "b": "pin", "teeth_a": 20, "teeth_b": 20, "angle_a": 10}])
    assert r["ok"] is False and r["code"] == "MATE_NO_CYLINDER", r.get("code")
    # 齿条从动件已被 fix 定死 x → 与齿条位移冲突 MATE_CONFLICT
    r = _b(tmp_path, "rk", [{"name": "pinion", "program": GEAR_A}, {"name": "rack", "program": RACK}],
           [{"type": "fix", "part": "pinion", "at": [0, 0, 40]}, {"type": "fix", "part": "rack", "at": [0, 0, 0]},
            {"type": "rack", "a": "pinion", "b": "rack", "pitch_radius_mm": 15.0, "angle_deg": 90.0, "travel_axis": "X"}])
    assert r["ok"] is False and r["code"] == "MATE_CONFLICT", r.get("code")
    # 宽度：对圆柱件按 X 向找不到平面面（销只有 Z 向端面）→ MATE_WIDTH_NO_FACES
    r = _b(tmp_path, "w2", [{"name": "pin", "program": PIN_Z}, {"name": "box", "program": BOX20}],
           [{"type": "fix", "part": "pin", "at": [0, 0, 0]}, {"type": "width", "a": "pin", "b": "box", "axis": "X"}])
    assert r["ok"] is False and r["code"] == "MATE_WIDTH_NO_FACES", r.get("code")
    # 非法输入：rack 缺节圆半径、slot 端点缺失
    r = _b(tmp_path, "rk2", [{"name": "base", "program": BASE},
                             {"name": "pinion", "program": GEAR_A}, {"name": "rack", "program": RACK}],
           [{"type": "fix", "part": "base", "at": [0, 0, 0]},
            {"type": "rack", "a": "pinion", "b": "rack", "angle_deg": 90.0, "travel_axis": "X"}])
    assert r["ok"] is False and r["code"] == "MATE_BAD_RACK", r.get("code")
    r = _b(tmp_path, "sl", [{"name": "plate", "program": SLOT_PLATE}, {"name": "pin", "program": PIN_Z}],
           [{"type": "fix", "part": "plate", "at": [0, 0, 0]},
            {"type": "slot", "a": "plate", "b": "pin", "slot": {"start": [0, 0, 0]}, "distance_mm": 5.0}])
    assert r["ok"] is False and r["code"] == "MATE_BAD_SLOT", r.get("code")


def test_subassembly_rigid_group(tmp_path):
    # 子装配 hinge_unit = base + pin（组内同轴心），父级 fix 到 (100,0,0) 再绕 Z 转 90°
    subs = [{"name": "hinge_unit", "parts": ["base", "pin"],
             "mates": [{"type": "fix", "part": "base", "at": [0, 0, 0]},
                       {"type": "concentric", "a": "base", "b": "pin"}]}]
    parts = [{"name": "base", "program": BASE}, {"name": "pin", "program": PIN_Z}]
    r = _b(tmp_path, "sub", parts,
           [{"type": "fix", "part": "hinge_unit", "at": [100, 0, 0]},
            {"type": "angle", "part": "hinge_unit", "axis": "Z", "deg": 90.0}],
           subassemblies=subs)
    assert r["ok"], r.get("text")
    ms = r["stages"]["mate_solve"]
    assert ms["subassemblies"][0]["name"] == "hinge_unit"
    # 刚性不变量：base→pin 的相对向量 (30,10,0) 被父级整体转到 (−10,30,0)，再平移 (100,0,0)
    pb, pp = ms["placed"]["base"], ms["placed"]["pin"]
    dv = [round(pp[i] - pb[i], 4) for i in range(3)]
    assert dv == [-10.0, 30.0, 0.0], dv
    assert abs(pb[0] - 100.0) < 1e-3 and abs(pb[1]) < 1e-3
    assert r["stages"]["interference"]["intersecting_pairs"] == 0
    assert r["stages"]["interference"]["ok"] is True
    # 组内同轴心经父级刚体变换后仍同轴（复核未报错即说明复核通过）
    assert all(v["ok"] for v in ms["concentric_verify"])
    # 失败闭环：子装配成员欠约束 → SUBASSEMBLY_UNDERCONSTRAINED
    subs_bad = [{"name": "unit2", "parts": ["base", "pin"],
                 "mates": [{"type": "fix", "part": "base", "at": [0, 0, 0]}]}]
    r2 = _b(tmp_path, "sub2", parts, [{"type": "fix", "part": "unit2", "at": [0, 0, 0]}], subassemblies=subs_bad)
    assert r2["ok"] is False and r2["code"] == "SUBASSEMBLY_UNDERCONSTRAINED", r2.get("code")
    # 失败闭环：未知成员/共享成员
    r3 = _b(tmp_path, "sub3", parts, [{"type": "fix", "part": "u", "at": [0, 0, 0]}],
            subassemblies=[{"name": "u", "parts": ["base", "ghost"], "mates": []}])
    assert r3["ok"] is False and r3["code"] in ("SUBASSEMBLY_BAD_PARTS", "SUBASSEMBLY_UNKNOWN_PART"), r3.get("code")


def test_agent_schema_documents_advanced_mates():
    spec = {t["name"]: t for t in agent.TOOL_SPECS}["assembly_delivery"]
    for k in ("hinge", "width", "gear", "rack", "cam", "slot", "subassemblies"):
        assert k in spec["description"] or k in spec["parameters"]["properties"], k
    assert "subassemblies" in spec["parameters"]["properties"]
