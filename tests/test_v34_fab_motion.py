# -*- coding: utf-8 -*-
"""V3.4 补全：钣金自动建模 / 焊件自动建模 / Motion 运动算例 3 项原 blocked 接入（离线测试）。

覆盖（不需要 SolidWorks 在线）：
1) sw_sheetmetal.validate_spec 纯校验 + mock 演练 + 输出路径拒绝；
2) sw_weldment.validate_spec 纯校验 + mock 演练 + 输出路径拒绝；
3) sw_motion.validate_spec 纯校验 + mock 演练 + 路径/覆盖拒绝；
4) 工具登记 31 个 / 能力矩阵 43 项（pilot 20、blocked 6，version 1.4）/ 5 项原 blocked 升级；
5) agent.dispatch 三个新工具 mock 与拒绝路径 / MCP 指令。

真机验证（SolidWorks 2023）记录见：
  D:/deliverables/solidworks-copilot优化参考/2026-12-26/V3.4.0_融合交付报告.md（补全节）
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import agent  # noqa: E402
import capabilities  # noqa: E402
import sw_motion  # noqa: E402
import sw_sheetmetal  # noqa: E402
import sw_weldment  # noqa: E402


# ---------------------------------------------------------------- 1) 钣金
def _sm_spec(**kw):
    base = {"plane": "front", "thickness": 2.0, "bend_radius": 2.0,
            "rect": {"x0": 0, "y0": 0, "L": 100, "W": 60},
            "flanges": [{"edge": "y0", "length": 20, "angle": 90}]}
    base.update(kw)
    return base


def test_sheetmetal_validate_spec():
    norm, errs = sw_sheetmetal.validate_spec(_sm_spec())
    assert errs == [] and norm["plane"] == "front" and norm["thickness"] == 2.0
    assert norm["rect"] == {"x0": 0.0, "y0": 0.0, "L": 100.0, "W": 60.0}
    assert norm["flanges"] == [{"edge": "y0", "length": 20.0, "angle": 90.0, "radius": 0.0}]
    # 默认值：plane=front / bend_radius=2.0 / flanges 可省
    n2, e2 = sw_sheetmetal.validate_spec({"thickness": 1.5, "rect": {"L": 80, "W": 50}})
    assert e2 == [] and n2["plane"] == "front" and n2["bend_radius"] == 2.0 and n2["flanges"] == []
    # 两条同侧非法：重复边拒绝
    n3, e3 = sw_sheetmetal.validate_spec(_sm_spec(flanges=[{"edge": "y0", "length": 10}, {"edge": "y0", "length": 10}]))
    assert n3 is None and any("只能加一次" in x for x in e3)
    # 四边各一次合法
    n4, e4 = sw_sheetmetal.validate_spec(_sm_spec(flanges=[{"edge": k, "length": 15} for k in ("y0", "y1", "x0", "x1")]))
    assert e4 == [] and len(n4["flanges"]) == 4
    # 越界/非法项
    bad = [
        _sm_spec(thickness=0.05), _sm_spec(thickness=200), _sm_spec(thickness="2"),
        _sm_spec(plane="bottom"), _sm_spec(bend_radius=-1),
        _sm_spec(rect={"x0": 0, "y0": 0, "L": 0.2, "W": 60}), _sm_spec(rect={"L": 100}),
        _sm_spec(flanges="y0"), _sm_spec(flanges=[{"edge": "z9", "length": 20}]),
        _sm_spec(flanges=[{"edge": "y0", "length": 0}]), _sm_spec(flanges=[{"edge": "y0", "length": 20, "angle": 200}]),
        _sm_spec(flanges=[{"edge": k, "length": 10} for k in ("y0", "y1", "x0", "x1", "y0")]),
    ]
    for sp in bad:
        n, e = sw_sheetmetal.validate_spec(sp)
        assert n is None and e, sp
    assert sw_sheetmetal.validate_spec("not a dict")[1]


def test_sheetmetal_mock_and_paths(tmp_path):
    out = tmp_path / "sm.SLDPRT"
    r = sw_sheetmetal.sheetmetal_build(_sm_spec(flanges=[{"edge": "y0", "length": 20}, {"edge": "x1", "length": 15}]), str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and len(r["steps"]) == 3 and r["steps"][0]["type"] == "base_flange"
    assert r["steps"][1]["edge"] == "y0" and not out.exists()
    # 规格非法
    r2 = sw_sheetmetal.sheetmetal_build(_sm_spec(thickness=-1), str(out))
    assert r2["status"] == "needs_input" and r2["code"] == "SPEC_INVALID" and r2["errors"]
    # 路径拒绝
    assert sw_sheetmetal.sheetmetal_build(_sm_spec(), "")["code"] == "OUT_PATH_REQUIRED"
    assert sw_sheetmetal.sheetmetal_build(_sm_spec(), str(tmp_path / "sm.step"))["code"] == "BAD_EXTENSION"
    d = tmp_path / "dir.SLDPRT"
    d.mkdir()
    assert sw_sheetmetal.sheetmetal_build(_sm_spec(), str(d))["code"] == "OUT_PATH_IS_DIR"
    out.write_bytes(b"x")
    assert sw_sheetmetal.sheetmetal_build(_sm_spec(), str(out))["code"] == "OUTPUT_EXISTS"


# ---------------------------------------------------------------- 2) 焊件
def _wd_spec(**kw):
    base = {"plane": "front", "profile": {"file": "iso/square tube.sldlfp", "size": "20 x 20 x 2"},
            "rect": {"x0": 0, "y0": 0, "L": 200, "W": 100}, "corner": "miter"}
    base.update(kw)
    return base


def test_weldment_validate_spec():
    norm, errs = sw_weldment.validate_spec(_wd_spec())
    assert errs == [] and norm["corner"] == "miter" and norm["corner_code"] == 1
    assert norm["profile"] == {"file": "iso/square tube.sldlfp", "size": "20 x 20 x 2"}
    assert norm["connected_code"] == 1 and norm["mirror_profile"] is True and norm["allow_protrusion"] is False
    # 字符串简写 + 反斜杠归一 + 默认配置
    n2, e2 = sw_weldment.validate_spec({"profile": "GB\\square-rods.sldlfp", "rect": {"L": 100, "W": 50}, "corner": "none"})
    assert e2 == [] and n2["profile"] == {"file": "GB/square-rods.sldlfp", "size": ""}
    assert n2["corner_code"] == 0 and n2["plane"] == "front" and n2["angle"] == 0.0
    for c in ("butt1", "butt2"):
        n, e = sw_weldment.validate_spec(_wd_spec(corner=c))
        assert e == [] and n["corner_code"] == sw_weldment.CORNERS[c]
    bad = [
        _wd_spec(profile=""), _wd_spec(profile="iso/square tube.step"),
        _wd_spec(profile={"file": "C:/abs/a.sldlfp"}), _wd_spec(profile={"file": "../escape.sldlfp"}),
        _wd_spec(profile={"file": "iso/a.sldlfp", "size": "x" * 61}),
        _wd_spec(corner="weld"), _wd_spec(angle=400), _wd_spec(plane="back"),
        _wd_spec(rect={"L": -1, "W": 10}), _wd_spec(mirror_profile="yes"), _wd_spec(connected="magic"),
        "x",
    ]
    for sp in bad:
        n, e = sw_weldment.validate_spec(sp)
        assert n is None and e, sp


def test_weldment_mock_and_paths(tmp_path):
    out = tmp_path / "wd.SLDPRT"
    r = sw_weldment.weldment_build(_wd_spec(), str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and r["steps"][0]["profile"]["file"] == "iso/square tube.sldlfp"
    assert not out.exists()
    assert sw_weldment.weldment_build(_wd_spec(corner="x"), str(out))["status"] == "needs_input"
    assert sw_weldment.weldment_build(_wd_spec(corner="x"), str(out))["code"] == "SPEC_INVALID"
    assert sw_weldment.weldment_build(_wd_spec(), "")["code"] == "OUT_PATH_REQUIRED"
    assert sw_weldment.weldment_build(_wd_spec(), str(tmp_path / "wd.igs"))["code"] == "BAD_EXTENSION"
    out.write_bytes(b"x")
    assert sw_weldment.weldment_build(_wd_spec(), str(out))["code"] == "OUTPUT_EXISTS"


# ---------------------------------------------------------------- 3) 运动算例
def _mo_spec(**kw):
    base = {"duration": 2.0, "gravity": {"strength": 9.8},
            "motor": {"kind": "rotary", "component": "gusset-1", "face": "plane", "speed": 0.5}}
    base.update(kw)
    return base


def test_motion_validate_spec():
    norm, errs = sw_motion.validate_spec(_mo_spec())
    assert errs == [] and norm["duration"] == 2.0 and norm["gravity"] == {"strength": 9.8}
    assert norm["motor"] == {"kind": "rotary", "component": "gusset-1", "face": "plane", "speed": 0.5, "reverse": False}
    # gravity=true 用默认重力加速度；无重力仅马达；仅重力
    n2, e2 = sw_motion.validate_spec({"duration": 1.0, "gravity": True, "motor": {"kind": "linear", "component": "upright-1", "face": 2, "speed": 0.05}})
    assert e2 == [] and n2["gravity"]["strength"] == sw_motion.DEFAULT_GRAVITY and n2["motor"]["face"] == 2
    n3, e3 = sw_motion.validate_spec({"gravity": {"strength": 0}, "duration": 0.5})
    assert e3 == [] and n3["motor"] is None and n3["gravity"]["strength"] == 0.0 and n3["duration"] == 0.5
    n4, e4 = sw_motion.validate_spec({"motor": {"component": "base-1", "face": "cylinder", "speed": 1, "reverse": True}})
    assert e4 == [] and n4["gravity"] is None and n4["motor"]["kind"] == "rotary" and n4["motor"]["reverse"] is True
    n5, e5 = sw_motion.validate_spec(_mo_spec(study="运动算例 1"))
    assert e5 == [] and n5["study"] == "运动算例 1"
    bad = [
        {"duration": 2.0},                                        # 无 gravity 也无 motor
        _mo_spec(gravity=False, motor=None),
        _mo_spec(duration=0.001), _mo_spec(duration=61), _mo_spec(duration="2"),
        _mo_spec(gravity="9.8"), _mo_spec(gravity={"strength": -1}),
        _mo_spec(motor={"kind": "servo", "component": "g", "speed": 1}),
        _mo_spec(motor={"kind": "rotary", "component": "", "speed": 1}),
        _mo_spec(motor={"kind": "rotary", "component": "g", "face": "cone", "speed": 1}),
        _mo_spec(motor={"kind": "rotary", "component": "g", "face": True, "speed": 1}),
        _mo_spec(motor={"kind": "rotary", "component": "g", "face": -1, "speed": 1}),
        _mo_spec(motor={"kind": "rotary", "component": "g", "speed": 0}),
        _mo_spec(motor={"kind": "rotary", "component": "g", "speed": 1, "reverse": "no"}),
        _mo_spec(study=""), _mo_spec(study=5),
    ]
    for sp in bad:
        n, e = sw_motion.validate_spec(sp)
        assert n is None and e, sp
    assert sw_motion.validate_spec(None)[1]


def test_motion_mock_and_paths(tmp_path):
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"asm")
    out = tmp_path / "a_motion.SLDASM"
    r = sw_motion.motion_sim(str(asm), _mo_spec(), str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only" and [s["type"] for s in r["steps"]] == ["gravity", "motor", "duration", "calculate"]
    assert not out.exists()
    # 仅引力 → 3 步
    r2 = sw_motion.motion_sim(str(asm), {"duration": 1.0, "gravity": True}, str(out), mock=True)
    assert r2["ok"] and [s["type"] for s in r2["steps"]] == ["gravity", "duration", "calculate"]
    # 默认 out_path（源名_motion.SLDASM）
    r3 = sw_motion.motion_sim(str(asm), _mo_spec(), None, mock=True)
    assert r3["ok"] and r3["out_path"].endswith("a_motion.SLDASM")
    # 规格/路径拒绝
    assert sw_motion.motion_sim(str(asm), {"duration": 1.0})["code"] == "SPEC_INVALID"
    assert sw_motion.motion_sim(str(tmp_path / "none.SLDASM"), _mo_spec(), str(out))["code"] == "BAD_SOURCE"
    prt = tmp_path / "p.SLDPRT"
    prt.write_bytes(b"p")
    assert sw_motion.motion_sim(str(prt), _mo_spec(), str(out))["code"] == "BAD_SOURCE"
    assert sw_motion.motion_sim(str(asm), _mo_spec(), str(tmp_path / "b.step"))["code"] == "BAD_OUT_PATH"
    assert sw_motion.motion_sim(str(asm), _mo_spec(), str(asm))["code"] == "OVERWRITE_REFUSED"
    out.write_bytes(b"old")
    assert sw_motion.motion_sim(str(asm), _mo_spec(), str(out))["code"] == "OUTPUT_EXISTS"
    assert asm.read_bytes() == b"asm"


# ---------------------------------------------------------------- 4) 矩阵与登记
def test_capabilities_v34_fab_registration():
    m = capabilities.matrix()
    assert m["counts"] == {"total": 61, "verified": 17, "stable": 5, "pilot": 33, "blocked": 6}
    assert m["version"] == "2.0"
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"], v
    assert len(agent.TOOL_SPECS) == 49 and len(agent.tool_schemas()) == 49
    # 3 个新工具 pilot
    for t in ("sheetmetal_build", "weldment_build", "motion_sim"):
        assert capabilities.tool_level(t) == "pilot" and capabilities.gate(t)["allowed"] is True
    req = {t["name"]: t["parameters"].get("required", []) for t in agent.TOOL_SPECS}
    assert req["sheetmetal_build"] == ["spec", "out_path"] and req["weldment_build"] == ["spec", "out_path"]
    assert req["motion_sim"] == ["file_path", "spec"]
    # 3 项原 blocked 升级 pilot
    for cid in ("model.sheetmetal_auto", "model.weldment_auto", "assembly.motion_simulation"):
        assert capabilities.get(cid)["level"] == "pilot" and capabilities.gate(cid)["allowed"] is True
        ev = capabilities.get(cid)["evidence"]
        assert "20261226" in ev or "真机" in ev, cid
    # 剩余 6 项 blocked 仍拒绝且带理由
    blocked = {"model.sweep_loft_rib_draft", "model.hole_wizard", "drawing.view_derived",
               "assembly.advanced_mates", "addin.licensed_modules", "review.visual_llm"}
    assert {b["id"] for b in m["blocked"]} == blocked
    for cid in blocked:
        g = capabilities.gate(cid)
        assert g["allowed"] is False and g["code"] == "CAPABILITY_GAP" and g["reason"], cid


def test_agent_dispatch_v34_fab(tmp_path):
    # 钣金 mock / 拒绝
    r = agent.dispatch("sheetmetal_build", {"spec": _sm_spec(), "out_path": str(tmp_path / "s.SLDPRT"), "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"] == {"id": "sheetmetal_build", "level": "pilot"}
    assert not (tmp_path / "s.SLDPRT").exists()
    r = agent.dispatch("sheetmetal_build", {"out_path": str(tmp_path / "s2.SLDPRT")})
    assert not r["ok"] and r["status"] == "needs_input" and "spec" in r["text"]
    r = agent.dispatch("sheetmetal_build", {"spec": _sm_spec(plane="x"), "out_path": str(tmp_path / "s3.SLDPRT")})
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "SPEC_INVALID"
    # 焊件 mock / 拒绝
    r = agent.dispatch("weldment_build", {"spec": _wd_spec(), "out_path": str(tmp_path / "w.SLDPRT"), "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["id"] == "weldment_build"
    r = agent.dispatch("weldment_build", {"spec": _wd_spec(corner="?"), "out_path": str(tmp_path / "w2.SLDPRT")})
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "SPEC_INVALID"
    # 运动算例 mock / 拒绝
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"asm")
    r = agent.dispatch("motion_sim", {"file_path": str(asm), "spec": _mo_spec(), "mock": True})
    assert r["ok"] and r["status"] == "deck_only" and r["capability"]["id"] == "motion_sim"
    r = agent.dispatch("motion_sim", {"file_path": str(asm), "spec": {"duration": 1.0}})
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "SPEC_INVALID"
    r = agent.dispatch("motion_sim", {"file_path": str(tmp_path / "no.SLDASM"), "spec": _mo_spec(), "mock": True})
    assert not r["ok"] and r["status"] == "needs_input" and r["code"] == "BAD_SOURCE"
    # help / MCP 指令提到新工具
    h = agent.agent_help({})["text"]
    for kw in ("sheetmetal_build", "weldment_build", "motion_sim"):
        assert kw in h
    import agent_mcp
    for kw in ("sheetmetal_build", "weldment_build", "motion_sim"):
        assert kw in agent_mcp.INSTRUCTIONS
