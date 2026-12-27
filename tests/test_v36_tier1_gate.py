# -*- coding: utf-8 -*-
"""V3.6 第一梯队硬门槛确定性与实跑回归（跨平台内核 / 参数化特征树 / 工程图）。"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import capabilities  # noqa: E402
from pipeline import agent, fc_drawing, fc_param, fc_runtime, tier1_gate  # noqa: E402

TIER1_TOOLS = ("fc_runtime_status", "fc_param_tree", "fc_drawing", "tier1_gate")


@pytest.fixture(scope="module")
def built_param(tmp_path_factory):
    d = tmp_path_factory.mktemp("v36_param")
    return fc_param.build_param_tree({
        "params": {"drum_od": 904.0, "drum_len": 860.0, "hole_rows": 3, "hoop_n": 3},
        "edit": {"drum_od": 1004.0, "drum_len": 920.0, "hole_rows": 4, "hoop_n": 4},
        "name": "tier1_drum",
    }, out_dir=str(d), verify=True)


@pytest.fixture(scope="module")
def built_drawing(built_param, tmp_path_factory):
    assert built_param["ok"], built_param.get("text")
    d = tmp_path_factory.mktemp("v36_drawing")
    return fc_drawing.make_drawing({
        "fcstd": built_param["fcstd"], "name": "tier1_assembly",
        "title": "滚筒清理筛 参数化装配图", "drawing_number": "TCQY80-00-00",
    }, out_dir=str(d))


def test_v36_tool_registration_and_capabilities():
    assert len(agent.TOOL_SPECS) == 49
    assert len(agent.tool_schemas()) == 49
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"] and not v["issues"]
    for name in TIER1_TOOLS:
        assert capabilities.tool_level(name) in ("verified", "stable", "pilot")
        assert capabilities.gate(name)["allowed"] is True
    assert capabilities.tool_level("fc_param_tree") == "verified"
    assert capabilities.tool_level("fc_drawing") == "verified"


def test_v36_cross_platform_runtime_no_sw():
    info = fc_runtime.runtime_info()
    assert info["ok"], info.get("text")
    assert info["solidworks_dependent"] is False
    assert set(fc_runtime.REQUIRED_MODULES).issubset(set(info["modules"]))
    assert info["version"].startswith("1.")
    wf = os.path.join(ROOT, ".github", "workflows", "tier1_cross_platform.yml")
    assert os.path.isfile(wf)
    with open(wf, "r", encoding="utf-8") as f:
        s = f.read()
    for plat in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert plat in s


def test_v36_param_tree_linkage_and_undo_redo(built_param):
    r = built_param
    assert r["ok"], r.get("text")
    assert r["parametric"]["ok"] and not r["parametric"]["reasons"]
    assert r["parametric"]["undo_mode"] == 1
    assert r["parametric"]["expression_count"] >= 20
    assert r["parametric"]["sketch_count"] >= 5
    assert r["step_verify"]["ok"] is True and r["step_verify"]["valid"] is True
    assert os.path.getsize(r["fcstd"]) > 1000
    assert os.path.isfile(r["param_tree"])
    tree = r["tree"]
    ed = tree["edit_trace"]
    b, a, u, rd = tree["baseline"], ed["after_edit"], ed["after_undo"], ed["after_redo"]
    assert b["drum_od"] == 904.0 and a["drum_od"] == 1004.0 and u["drum_od"] == 904.0
    assert a["drum_inner_d"] == 992.0 and a["ring_radius"] == 501.5
    assert a["hoop_count"] == 4 and a["hole_rows"] == 4
    assert b["volume_mm3"] < a["volume_mm3"]
    assert u == b and rd == a


def test_v36_fcstd_reopen_recompute(built_param):
    """保存后的 .FCStd 重开仍可改 Spreadsheet 参数自动重算（非一次性脚本）。"""
    info = fc_runtime.discover()
    assert info["ok"]
    code = (
        "import sys, json, FreeCAD as App; "
        "sys.path.insert(0, sys.argv[2]); import fc_proxy; "
        "d=App.openDocument(sys.argv[1]); d.UndoMode=1; d.recompute(); "
        "sh=d.getObject('Params'); sk=d.getObject('Sketch_DrumOuter'); "
        "h=d.getObject('DrumPerforation'); "
        "b=[sh.get('B1'), sk.Geometry[0].Radius*2, round(h.Shape.Volume,1), h.Proxy is not None]; "
        "d.openTransaction('e'); sh.set('B1','1104'); d.commitTransaction(); d.recompute(); "
        "a=[sh.get('B1'), sk.Geometry[0].Radius*2, round(h.Shape.Volume,1)]; "
        "d.undo(); d.recompute(); "
        "u=[sh.get('B1'), sk.Geometry[0].Radius*2, round(h.Shape.Volume,1)]; "
        "print('REOPEN='+json.dumps({'b':b,'a':a,'u':u}))"
    )
    cp = subprocess.run([info["python"], "-c", code, built_param["fcstd"],
                         os.path.join(ROOT, "pipeline")],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", timeout=120)
    line = next((ln for ln in cp.stdout.splitlines() if ln.startswith("REOPEN=")), "")
    assert line, cp.stderr[-500:]
    d = json.loads(line[len("REOPEN="):])
    assert d["b"][3] is True  # Proxy 恢复
    assert d["b"][1] == 904.0 and d["a"][1] == 1104.0
    assert d["a"][2] > d["b"][2]  # 冲孔筒体积随直径自动重算
    assert d["u"] == d["b"][:3]  # undo 还原


def test_v36_engineering_drawing_four_views(built_drawing):
    r = built_drawing
    assert r["ok"], r.get("text")
    assert r["gate"]["ok"] and r["gate"]["views_ok"] and r["gate"]["dimensions_ok"] and r["gate"]["bom_ok"]
    assert set(r["placed_views"]) == {"Front", "Right", "Top", "Section_AA"}
    assert all("Up-to-date" in st for st in r["view_states"].values())
    assert len([d for d in r["dimensions"] if d["value_mm"] and d["value_mm"] > 0]) >= 2
    assert len(r["bom"]) >= 3
    assert r["interference"]["checked"] is True and r["interference"]["intersecting_pairs"] == 0
    for key in ("dxf", "svg", "pdf"):
        assert os.path.isfile(r[key]) and os.path.getsize(r[key]) > 1000
    with open(r["svg"], "r", encoding="utf-8") as f:
        s = f.read()
    for label in ("主视图", "左视图", "俯视图", "A-A 剖视图", "明细表 BOM", "GB/T 1804-m"):
        assert label in s
    with open(r["pdf"], "rb") as f:
        assert f.read(5) == b"%PDF-"


def test_v36_tier1_gate_honest_and_dispatch(built_param, built_drawing):
    st = tier1_gate.status(os.path.dirname(built_param["fcstd"]),
                           os.path.dirname(built_drawing["pdf"]))
    assert st["ok"] is True
    assert all(i["level"] == "verified" for i in st["items"])
    assert "Linux" in st["items"][0]["ci_platforms_pending"]
    assert "P1" in st["honest_boundary"]
    r = agent.dispatch("fc_runtime_status", {})
    assert r["ok"] is True and r["capability"]["level"] == "verified"
    g = agent.dispatch("tier1_gate", {"param_dir": os.path.dirname(built_param["fcstd"]),
                                      "drawing_dir": os.path.dirname(built_drawing["pdf"])})
    assert g["ok"] is True and "第一梯队" in g["text"]
    bad = agent.dispatch("fc_drawing", {"spec": {"fcstd": "nonexistent.FCStd"}})
    assert bad["ok"] is False and bad["code"] == "FCSTD_MISSING"
