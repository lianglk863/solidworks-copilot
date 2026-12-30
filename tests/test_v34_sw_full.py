# -*- coding: utf-8 -*-
"""V3.4.0 SolidWorks 全功能接入：把「已安装未调用 / 设计里没用上」的原生功能接成智能体工具。

覆盖（离线部分，不需要 SolidWorks 在线）：
1) sw_build 特征建模总线：validate_plan 纯校验 + 各特征字段边界 + mock 演练/拒绝路径；
2) sw_export 导出：格式/源/输出路径校验 + 装配体拒绝（CAPABILITY_GAP + 替代）+ mock；
3) sw_drawing 工程图副本标注：ops 校验（支持/未接入白名单）+ 输出路径拒绝 + mock；
4) sw_assembly 装配体副本爆炸：ops 校验（只 explode）+ 拒绝路径 + mock；
5) addin_bridge 插件盘点：classify 纯函数（安装≠加载，不误判 fworks/cmotionsw_wrapper）+ action 校验；
6) 工具登记 28 个 / 能力矩阵 40 项（pilot 14、blocked 9）/ 真机 evidence 在位 / MCP 与 VERSION 3.4.0。

真机验证（SolidWorks 2023）记录见：D:/deliverables/solidworks-copilot优化参考/2026-12-26/V3.4.0_融合交付报告.md
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import addin_bridge  # noqa: E402
import agent  # noqa: E402
import capabilities  # noqa: E402
import sw_assembly  # noqa: E402
import sw_build  # noqa: E402
import sw_drawing  # noqa: E402
import sw_export  # noqa: E402


# ---------------------------------------------------------------- 1) sw_build 特征清单校验
def _plan(*feats):
    return {"features": list(feats)}


def test_build_validate_plan_accepts_full_chain():
    plan = _plan(
        {"type": "extrude", "plane": "top", "rect": {"x0": -40, "y0": -20, "L": 80, "W": 40}, "depth": 10},
        {"type": "cut", "plane": "top", "circle": {"cx": 20, "cy": 5, "r": 4}, "through": True},
        {"type": "revolve", "plane": "right", "profile": [[0, 0], [20, 0], [20, 20], [0, 20]],
         "axis": [0, 0, 0, 1], "angle": 360},
        {"type": "fillet", "r": 5, "edges": [[[-40, 0, 20], [-40, 10, 20]]]},
        {"type": "chamfer", "d": 2, "angle": 45, "edges": [[[40, 0, 20], [40, 10, 20]]]},
        {"type": "shell", "t": 2, "face": [80, 10, -50]},
        {"type": "linear_pattern", "feature": "切除-拉伸1", "n": 2, "spacing": 12,
         "direction_edge": [[-40, 0, 20], [40, 0, 20]]},
        {"type": "mirror", "feature": "阵列(线性)1", "plane": "right"},
        {"type": "props", "values": {"图号": "SWC-V34", "材料": "Q345B", "数量": 2}},
        {"type": "configuration", "name": "L80", "comment": "80 长配置"},
    )
    feats, errs = sw_build.validate_plan(plan)
    assert errs == [] and len(feats) == 10
    assert feats[0]["plane"] == "top" and feats[0]["rect"]["x0"] == -40.0
    assert feats[8]["values"] == {"图号": "SWC-V34", "材料": "Q345B", "数量": "2"}
    assert feats[9]["name"] == "L80" and feats[9]["comment"] == "80 长配置"
    # 列表简写也可
    feats2, errs2 = sw_build.validate_plan([{"type": "extrude", "rect": {"L": 10, "W": 5}, "depth": 2}])
    assert errs2 == [] and feats2[0]["plane"] == "top" and feats2[0]["rect"]["x0"] == 0.0
    # 负下界允许（x0<0），越界仍拒
    _f, e = sw_build.validate_plan([{"type": "extrude", "rect": {"x0": -20000, "L": 10, "W": 5}, "depth": 2}])
    assert e and any("x0" in x for x in e)


def test_build_validate_plan_rejects_bad_features():
    assert sw_build.validate_plan("nope")[1]
    assert sw_build.validate_plan({"features": []})[1]
    assert sw_build.validate_plan({"features": [{"type": "extrude", "rect": {"L": 1, "W": 1}}] * 41})[1]
    cases = [
        ({"type": "loft"}, "不支持"),
        ({"type": "extrude", "rect": {"L": 10, "W": 5}, "depth": 0}, "depth"),
        ({"type": "extrude", "rect": {"L": 0, "W": 5}, "depth": 2}, "L"),
        ({"type": "extrude", "circle": {"r": 0}, "depth": 2}, "r"),
        ({"type": "extrude", "depth": 2}, "rect 或 circle"),
        ({"type": "extrude", "rect": {"L": 10, "W": 5}, "depth": 2, "plane": "back"}, "plane"),
        ({"type": "cut", "circle": {"r": 2}, "through": "yes"}, "through"),
        ({"type": "cut", "circle": {"r": 2}, "through": False}, "depth"),
        ({"type": "revolve", "profile": [[0, 0], [1, 0]]}, "profile"),
        ({"type": "revolve", "profile": [[0, 0], [1, 0], [1, 1]], "angle": 0}, "angle"),
        ({"type": "revolve", "profile": [[0, 0], [1, 0], [1, 1]], "axis": [0, 0, 1]}, "axis"),
        ({"type": "fillet", "r": 0, "edges": [[[0, 0, 0], [0, 10, 0]]]}, "r"),
        ({"type": "fillet", "r": 2, "edges": []}, "edges"),
        ({"type": "fillet", "r": 2, "edges": [[[0, 0, 0], [0, 0, 0]]]}, "相同"),
        ({"type": "chamfer", "d": 1, "angle": 90, "edges": [[[0, 0, 0], [0, 10, 0]]]}, "angle"),
        ({"type": "shell", "t": 0, "face": [1, 2, 3]}, "t"),
        ({"type": "shell", "t": 2, "face": [1, 2]}, "face"),
        ({"type": "linear_pattern", "feature": "", "n": 2, "spacing": 5,
          "direction_edge": [[0, 0, 0], [10, 0, 0]]}, "feature"),
        ({"type": "linear_pattern", "feature": "A", "n": 1, "spacing": 5,
          "direction_edge": [[0, 0, 0], [10, 0, 0]]}, "n"),
        ({"type": "linear_pattern", "feature": "A", "n": True, "spacing": 5,
          "direction_edge": [[0, 0, 0], [10, 0, 0]]}, "n"),
        ({"type": "linear_pattern", "feature": "A", "n": 2, "spacing": 0,
          "direction_edge": [[0, 0, 0], [10, 0, 0]]}, "spacing"),
        ({"type": "linear_pattern", "feature": "A", "n": 2, "spacing": 5, "direction_edge": [[0, 0, 0]]}, "direction_edge"),
        ({"type": "mirror", "feature": "A", "plane": "left"}, "plane"),
        ({"type": "mirror", "plane": "right"}, "feature"),
        ({"type": "props", "values": {}}, "values"),
        ({"type": "props", "values": {"a": True}}, "字符串/数字"),
        ({"type": "props", "values": {"   ": "x"}}, "键名"),
        ({"type": "configuration", "name": ""}, "name"),
        ({"type": "configuration", "name": "x" * 61}, "name"),
    ]
    for f, kw in cases:
        feats, errs = sw_build.validate_plan(_plan(f))
        assert errs, f
        assert any(kw in e for e in errs), (f, errs)


def test_build_mock_and_path_rejections(tmp_path):
    plan = _plan({"type": "extrude", "plane": "top", "rect": {"L": 10, "W": 5}, "depth": 2},
                 {"type": "cut", "plane": "top", "circle": {"cx": 5, "cy": 2, "r": 1}, "through": True})
    out = tmp_path / "mock_part.SLDPRT"
    r = sw_build.build_part(plan, str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["mock"] is True
    assert len(r["steps"]) == 2 and all(s["mock"] for s in r["steps"])
    assert not out.exists()
    # 清单不合法 → 不碰 SolidWorks，直接拒绝
    r = sw_build.build_part(_plan({"type": "loft"}), str(out))
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "PLAN_INVALID"
    assert not out.exists()
    # 路径拒绝
    assert sw_build.build_part(plan, "")["code"] == "OUT_PATH_REQUIRED"
    assert sw_build.build_part(plan, str(tmp_path / "x.step"))["code"] == "BAD_EXTENSION"
    d = tmp_path / "adir.SLDPRT"
    d.mkdir()
    assert sw_build.build_part(plan, str(d))["code"] == "OUT_PATH_IS_DIR"
    exist = tmp_path / "old.SLDPRT"
    exist.write_bytes(b"old")
    r = sw_build.build_part(plan, str(exist))
    assert r["code"] == "BAD_OUT_PATH" and exist.read_bytes() == b"old"


# ---------------------------------------------------------------- 2) sw_export 导出
def test_export_validate_and_refusals(tmp_path):
    assert sw_export.normalize_fmt(".STEP") == "step"
    prt = tmp_path / "part.SLDPRT"
    prt.write_bytes(b"prt")
    asm = tmp_path / "assy.SLDASM"
    asm.write_bytes(b"asm")
    txt = tmp_path / "note.txt"
    txt.write_text("x")
    # 格式白名单
    _s, e, c = sw_export.validate_export(str(prt), "dwg")
    assert c == "BAD_FORMAT" and e
    # 源不存在 / 非 SW 文件
    assert sw_export.validate_export(str(tmp_path / "no.SLDPRT"), "step")[2] == "FILE_NOT_FOUND"
    assert sw_export.validate_export(str(txt), "step")[2] == "BAD_SOURCE"
    # 装配体：STEP/STP 走受控合并导出；IGES/STL 仍拒绝（V4.2）
    spec, e, c = sw_export.validate_export(str(asm), "step")
    assert c is None and spec["assembly_merge"] is True and spec["format"] == "step" and spec["out"].endswith(".step")
    spec, e, c = sw_export.validate_export(str(asm), "stp")
    assert c is None and spec["assembly_merge"] is True
    spec, e, c = sw_export.validate_export(str(asm), "iges")
    assert spec is None and c == "ASSEMBLY_EXPORT_REFUSED" and "崩溃" in e[0]
    r = sw_export.export_file(str(asm), "stl")
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "ASSEMBLY_EXPORT_REFUSED"
    assert r["capability_gap"].startswith("CAPABILITY_GAP") and r["alternatives"]
    assert not (tmp_path / "assy.stl").exists() and not (tmp_path / "assy.step").exists()
    # 装配体 STEP mock 演练：按新路由放行（不生成文件、不调 SW）
    spec, e, c = sw_export.validate_export(str(asm), "step", str(tmp_path / "assy_mock.step"))
    assert c is None and spec["assembly_merge"] is True
    r = sw_export.export_file(str(asm), "step", str(tmp_path / "assy_mock.step"), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["mock"] and not (tmp_path / "assy_mock.step").exists()
    # 默认输出名与扩展名
    for fmt, ext in (("step", ".step"), ("stp", ".step"), ("iges", ".igs"), ("igs", ".igs"), ("stl", ".stl")):
        spec, e, c = sw_export.validate_export(str(prt), fmt)
        assert c is None and spec["out"].endswith(ext) and spec["format"] == fmt
    # 输出路径拒绝：扩展名不符 / 同源 / 已存在
    assert sw_export.validate_export(str(prt), "step", str(tmp_path / "a.stl"))[2] == "BAD_OUT_PATH"
    assert sw_export.validate_export(str(prt), "step", str(prt))[2] == "BAD_OUT_PATH"
    old = tmp_path / "part.step"
    old.write_bytes(b"keep")
    assert sw_export.validate_export(str(prt), "step")[2] == "BAD_OUT_PATH"
    # mock 演练：不生成文件、不改源
    out = tmp_path / "mock.step"
    r = sw_export.export_file(str(prt), "step", str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["mock"] and r["bytes"] == 0
    assert not out.exists() and prt.read_bytes() == b"prt" and old.read_bytes() == b"keep"


# ---------------------------------------------------------------- 3) sw_drawing 工程图副本标注
def test_drawing_validate_and_mock(tmp_path):
    norm, errs = sw_drawing.validate_ops([
        {"type": "note", "text": "技术要求：去毛刺", "x": 0.1, "y": 0.1},
        {"type": "prpsheet_note", "field": "图号"},
        {"type": "gtol", "tol1": "0.05", "datum1": "A"},
        {"type": "surface_finish", "max_roughness": 3.2},
        {"type": "weld_symbol"},
        {"type": "bom"},
        {"type": "balloons"},
        {"type": "hole_table"},
    ])
    assert errs == [] and len(norm) == 8
    assert norm[1]["field"] == "图号" and norm[2]["tol1"] == "0.05" and norm[3]["max_roughness"] == 3.2
    # 未接入的类型明确拒绝（不是「不支持」这种含糊词）
    for t in ("section_view", "detail_view", "auxiliary_view", "centerline", "center_mark", "datum", "dimxpert"):
        _n, e = sw_drawing.validate_ops([{"type": t}])
        assert e and any("未接入" in x for x in e), t
    assert sw_drawing.validate_ops([{"type": "magic"}])[1]
    assert sw_drawing.validate_ops([])[1]
    assert sw_drawing.validate_ops([{"type": "note", "text": " "}])[1]
    assert sw_drawing.validate_ops([{"type": "prpsheet_note", "field": 'a"b'}])[1]
    assert sw_drawing.validate_ops([{"type": "gtol", "tol1": ""}])[1]
    assert sw_drawing.validate_ops([{"type": "surface_finish", "max_roughness": "3.2"}])[1]
    assert sw_drawing.validate_ops([{"type": "note", "text": "x"}] * 61)[1]

    drw = tmp_path / "base.SLDDRW"
    drw.write_bytes(b"drw")
    ops = [{"type": "note", "text": "技术要求：去毛刺"}]
    assert sw_drawing.annotate_drawing(str(drw), [{"type": "section_view"}])["code"] == "OPS_INVALID"
    assert sw_drawing.annotate_drawing(str(tmp_path / "no.SLDDRW"), ops)["code"] == "BAD_SOURCE"
    assert sw_drawing.annotate_drawing(str(tmp_path / "x.SLDPRT"), ops)["code"] == "BAD_SOURCE"
    assert sw_drawing.annotate_drawing(str(drw), ops, str(drw))["code"] == "OVERWRITE_REFUSED"
    old = tmp_path / "base_annotated.SLDDRW"
    old.write_bytes(b"old")
    r = sw_drawing.annotate_drawing(str(drw), ops)
    assert not r["ok"] and r["code"] == "OUTPUT_EXISTS" and old.read_bytes() == b"old"
    # mock 用另一源名，默认输出去向 <stem>_annotated.SLDDRW
    drw2 = tmp_path / "drawing2.SLDDRW"
    drw2.write_bytes(b"drw2")
    r = sw_drawing.annotate_drawing(str(drw2), ops, mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["mock"]
    assert r["out_path"].endswith("drawing2_annotated.SLDDRW") and not os.path.exists(r["out_path"])
    assert drw2.read_bytes() == b"drw2"


# ---------------------------------------------------------------- 4) sw_assembly 装配体副本爆炸
def test_assembly_validate_and_mock(tmp_path):
    assert sw_assembly.validate_ops([{"type": "explode"}]) == ([{"type": "explode"}], [])
    for t in ("mate", "concentric_mate", "width_mate", "gear_mate", "subassembly", "motion_study", "motion"):
        _n, e = sw_assembly.validate_ops([{"type": t}])
        assert e and any("未接入" in x for x in e), t
    assert sw_assembly.validate_ops([{"type": "teleport"}])[1]
    assert sw_assembly.validate_ops([])[1]
    assert sw_assembly.validate_ops([{"type": "explode"}] * 21)[1]

    asm = tmp_path / "bracket.SLDASM"
    asm.write_bytes(b"asm")
    ops = [{"type": "explode"}]
    assert sw_assembly.assembly_op(str(asm), [{"type": "gear_mate"}])["code"] == "OPS_INVALID"
    assert sw_assembly.assembly_op(str(tmp_path / "no.SLDASM"), ops)["code"] == "BAD_SOURCE"
    assert sw_assembly.assembly_op(str(tmp_path / "x.SLDPRT"), ops)["code"] == "BAD_SOURCE"
    assert sw_assembly.assembly_op(str(asm), ops, str(asm))["code"] == "OVERWRITE_REFUSED"
    assert sw_assembly.assembly_op(str(asm), ops, str(tmp_path / "a.SLDPRT"))["code"] == "BAD_OUT_PATH"
    old = tmp_path / "bracket_edited.SLDASM"
    old.write_bytes(b"old")
    r = sw_assembly.assembly_op(str(asm), ops)
    assert not r["ok"] and r["code"] == "OUTPUT_EXISTS" and old.read_bytes() == b"old"
    asm2 = tmp_path / "asm2.SLDASM"
    asm2.write_bytes(b"asm2")
    r = sw_assembly.assembly_op(str(asm2), ops, mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["mock"]
    assert r["out_path"].endswith("asm2_edited.SLDASM") and not os.path.exists(r["out_path"])
    assert asm2.read_bytes() == b"asm2"


# ---------------------------------------------------------------- 5) addin_bridge 插件盘点
def test_addin_classify_installed_vs_loaded(tmp_path):
    root = tmp_path / "swroot"
    (root / "SOLIDWORKS" / "Simulation").mkdir(parents=True)
    (root / "SOLIDWORKS" / "DFMXpress").mkdir(parents=True)
    (root / "SOLIDWORKS" / "Dsgnchku.dll").write_bytes(b"d")
    (root / "SOLIDWORKS" / "SwAddinTolAnalyst.dll").write_bytes(b"t")
    mods = addin_bridge.classify(str(root), ["DsgnchkU.dll", "SLDWORKS.exe", "fworks.dll", "cmotionsw_wrapper.dll",
                                             "sldsimulationaddin.dll"])
    by = {m["id"]: m for m in mods}
    assert len(mods) == len(addin_bridge.MODULES) >= 15
    # 只按精确关键字命中：dsgnchku.dll → design_check；sldsimulationaddin.dll → simulation
    assert by["design_check"]["installed"] and by["design_check"]["loaded"]
    assert by["design_check"]["loaded_module"] == "dsgnchku.dll"
    assert by["simulation"]["installed"] and by["simulation"]["loaded"]
    # tolanalyst 装但未加载；fworks / cmotionsw_wrapper 不得把 motion 误判为已加载
    assert by["tolanalyst"]["installed"] and not by["tolanalyst"]["loaded"]
    assert by["motion"]["loaded"] is False
    assert by["dfmxpress"]["installed"] and not by["dfmxpress"]["loaded"]
    assert by["flow_simulation"]["installed"] is False and not by["flow_simulation"]["loaded"]
    # 空模块表：全部 loaded=False
    assert all(not m["loaded"] for m in addin_bridge.classify(str(root), []))


def test_addin_tool_actions(tmp_path):
    dll = tmp_path / "fake.dll"
    dll.write_bytes(b"d")
    assert addin_bridge.resolve_addin_dll("")[1]
    p, e = addin_bridge.resolve_addin_dll(str(dll), str(tmp_path))
    assert e is None and p == os.path.abspath(str(dll))
    assert addin_bridge.resolve_addin_dll("no_such_module", str(tmp_path))[1]
    assert addin_bridge.tool_sw_addins("bad")["code"] == "BAD_ACTION"
    assert addin_bridge.tool_sw_addins("load", target="")["code"] == "TARGET_REQUIRED"
    assert addin_bridge.tool_sw_addins("load", target="no_such_module", mock=True)["code"] == "ADDIN_NOT_FOUND"
    r = addin_bridge.tool_sw_addins("list", mock=True)
    assert r["ok"] and r["status"] == "deck_only" and "[演练]" in r["text"]
    inv = r["inventory"]
    assert inv["license_note"] and len(inv["modules"]) == len(addin_bridge.MODULES)
    assert inv["installed_count"] == sum(1 for m in inv["modules"] if m["installed"])
    assert inv["loaded_count"] == sum(1 for m in inv["modules"] if m["loaded"])
    r = addin_bridge.tool_sw_addins("probe")
    assert r["status"] == "needs_input" and r["code"] == "LICENSE_NOT_VERIFIED"
    assert "不" in r["text"] and "许可" in r["text"]


# ---------------------------------------------------------------- 6) 工具登记 / 能力矩阵 / 版本
def test_capabilities_v34_registration():
    m = capabilities.matrix()
    assert m["counts"] == {"total": 87, "verified": 63, "stable": 22, "pilot": 0, "blocked": 2}
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"], v
    assert len(agent.TOOL_SPECS) == 57 and len(agent.tool_schemas()) == 57
    # 新增 5 个工具均已校准为 verified，schema 有 required 约束
    names = {t["name"] for t in agent.TOOL_SPECS}
    for t in ("cad_build", "sw_export", "drawing_annotate", "assembly_op", "sw_addins"):
        assert t in names and capabilities.tool_level(t) == "verified"
        assert capabilities.gate(t)["allowed"] is True
    req = {t["name"]: t["parameters"].get("required", []) for t in agent.TOOL_SPECS}
    assert req["cad_build"] == ["plan", "out_path"] and req["sw_export"] == ["file_path", "fmt"]
    assert req["drawing_annotate"] == ["file_path", "ops"] and req["assembly_op"] == ["file_path", "ops"]
    assert req["sw_addins"] == []
    # 3 项原 blocked 升级为 verified
    for cid in ("model.general_topology", "drawing.gdt_auto_annotate", "assembly.exploded_view"):
        assert capabilities.get(cid)["level"] == "verified" and capabilities.gate(cid)["allowed"] is True
    # V4.1 仅剩 2 项 blocked，均拒绝且带替代理由
    blocked = {"addin.licensed_modules", "drawing.dimxpert_center_symbols"}  # V4.1 清理后剩余 2 项
    assert {b["id"] for b in m["blocked"]} == blocked
    for cid in blocked:
        g = capabilities.gate(cid)
        assert g["allowed"] is False and g["code"] == "CAPABILITY_GAP" and g["reason"], cid
    # 新增/升级条目 evidence 有真机实跑记录（20261226）
    for cid in ("cad_build", "sw_export", "drawing_annotate", "assembly_op", "sw_addins",
                "model.general_topology", "drawing.gdt_auto_annotate", "assembly.exploded_view"):
        assert "20261226" in capabilities.get(cid)["evidence"] or "真机" in capabilities.get(cid)["evidence"], cid


def test_agent_dispatch_v34(tmp_path):
    plan = _plan({"type": "extrude", "plane": "top", "rect": {"L": 20, "W": 10}, "depth": 3})
    r = agent.dispatch("cad_build", {"plan": plan, "out_path": str(tmp_path / "a.SLDPRT"), "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"] == {"id": "cad_build", "level": "verified"}
    assert not (tmp_path / "a.SLDPRT").exists()
    r = agent.dispatch("cad_build", {"plan": _plan({"type": "loft"}), "out_path": str(tmp_path / "b.SLDPRT")})
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "PLAN_INVALID"

    prt = tmp_path / "p.SLDPRT"
    prt.write_bytes(b"p")
    r = agent.dispatch("sw_export", {"file_path": str(prt), "fmt": "step", "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["level"] == "verified"
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"a")
    r = agent.dispatch("sw_export", {"file_path": str(asm), "fmt": "step", "mock": True})
    assert r["ok"] and r["status"] == "deck_only"
    r = agent.dispatch("sw_export", {"file_path": str(asm), "fmt": "iges"})
    assert r["status"] == "needs_input" and r["code"] == "ASSEMBLY_EXPORT_REFUSED"

    drw = tmp_path / "d.SLDDRW"
    drw.write_bytes(b"d")
    r = agent.dispatch("drawing_annotate", {"file_path": str(drw), "ops": [{"type": "note", "text": "技术要求"}], "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["id"] == "drawing_annotate"
    r = agent.dispatch("drawing_annotate", {"file_path": str(drw), "ops": [{"type": "section_view"}]})
    assert r["status"] == "needs_input" and r["code"] == "OPS_INVALID"

    r = agent.dispatch("assembly_op", {"file_path": str(asm), "ops": [{"type": "explode"}], "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["id"] == "assembly_op"
    r = agent.dispatch("assembly_op", {"file_path": str(asm), "ops": [{"type": "gear_mate"}]})
    assert r["status"] == "needs_input" and r["code"] == "OPS_INVALID"

    r = agent.dispatch("sw_addins", {"action": "list", "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["id"] == "sw_addins"
    assert r["inventory"]["modules"]
    assert "cad_build" in agent.agent_help({})["text"] and "sw_addins" in agent.agent_help({})["text"]


def test_mcp_and_version_v34():
    import agent_mcp
    assert agent_mcp.SERVER_VERSION == "4.2.0"
    assert open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip() == "4.2.0"
    for kw in ("cad_build", "sw_export", "drawing_annotate", "assembly_op", "sw_addins"):
        assert kw in agent_mcp.INSTRUCTIONS
