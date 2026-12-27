# -*- coding: utf-8 -*-
"""V3.5 开源补足层确定性与实跑回归（补足 6 条不足中的 1/2/3/4/5/6）。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import capabilities  # noqa: E402
from pipeline import agent, oss_build, oss_photo, oss_preview, oss_series  # noqa: E402

OSS_TOOLS = ("oss_build", "oss_series", "oss_photo", "oss_preview")


def test_v35_tool_registration_and_capabilities():
    assert len(agent.TOOL_SPECS) == 49
    assert len(agent.tool_schemas()) == 49
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"] and not v["issues"]
    for name in OSS_TOOLS:
        assert capabilities.tool_level(name) in ("verified", "stable", "pilot")
        assert capabilities.gate(name)["allowed"] is True
    assert capabilities.tool_level("oss_build") == "verified"


@pytest.mark.parametrize("tpl", oss_build.TEMPLATES)
def test_v35_four_templates_headless_step_glb(tmp_path, tpl):
    r = oss_build.build({"template": tpl, "verify": True}, out_dir=str(tmp_path))
    assert r["ok"], r.get("text")
    assert r["step_verify"]["ok"] is True
    assert r["step_verify"]["valid"] is True
    assert r["step_verify"]["matches_local"] is True
    assert os.path.getsize(r["step"]) > 1000
    assert os.path.getsize(r["glb"]) > 1000
    assert "SolidWorks" in r["backend"] or "headless" in r["backend"]


def test_v35_parameter_drives_geometry(tmp_path):
    a = oss_build.build({"template": "bracket_plate", "params": {"base_w": 200}}, out_dir=str(tmp_path / "a"), verify=False)
    b = oss_build.build({"template": "bracket_plate", "params": {"base_w": 320}}, out_dir=str(tmp_path / "b"), verify=False)
    assert a["ok"] and b["ok"]
    assert a["metrics"]["bbox_mm"][0] == pytest.approx(200.0, abs=0.1)
    assert b["metrics"]["bbox_mm"][0] == pytest.approx(320.0, abs=0.1)
    assert b["metrics"]["volume_mm3"] > a["metrics"]["volume_mm3"]


def test_v35_true_perforation_not_texture(tmp_path):
    r = oss_build.build({"template": "drum_screen",
                         "params": {"hole_cols": 16, "hole_rows": 3},
                         "verify": True}, out_dir=str(tmp_path))
    assert r["ok"], r.get("text")
    assert r["extra"]["holes"] == 48
    assert r["metrics"]["faces"] > 48  # 每个真实圆孔增加一个圆柱面
    with open(r["step"], "r", encoding="utf-8", errors="ignore") as f:
        head = f.read(4000)
    assert "ISO-10303-21" in head


def test_v35_series_derive(tmp_path):
    spec = {"template": "box_flange", "base_params": {"wall": 6},
            "variants": [{"name": "S", "params": {"w": 300, "h": 250}},
                         {"name": "L", "params": {"w": 500, "h": 450}}]}
    r = oss_series.derive(spec, out_dir=str(tmp_path), verify=True)
    assert r["ok"], r.get("text")
    assert r["count"] == 2
    assert set(r["varying_keys"]) == {"w", "h"}
    assert r["variants"][0]["metrics"]["bbox_mm"][0] == pytest.approx(370.0, abs=0.1)
    assert r["variants"][1]["metrics"]["bbox_mm"][0] == pytest.approx(570.0, abs=0.1)


def test_v35_photo_measure_synthetic(tmp_path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (400, 400), (240, 240, 240))
    ImageDraw.Draw(img).rectangle((50, 40, 250, 340), fill=(47, 154, 150))
    p = tmp_path / "sample.png"
    img.save(p)
    r = oss_photo.measure_photo(str(p), reference_mm=200.0, reference_px=201.0,
                                color="teal", out_annotated=str(tmp_path / "ann.png"))
    assert r["ok"], r.get("text")
    assert r["bbox_px"] == [50, 40, 250, 340]
    assert r["bbox_mm"][0] == pytest.approx(200.0, abs=1.0)
    assert r["bbox_mm"][1] == pytest.approx(298.5, abs=2.0)
    assert os.path.isfile(r["annotated"])
    assert len(r["limits"]) == 3
    # 中文路径：cv2.imwrite 会静默失败，imencode+tofile 必须可用
    cn = tmp_path / "照片标注_中文.jpg"
    r2 = oss_photo.measure_photo(str(p), reference_mm=200.0, reference_px=201.0,
                                 color="teal", out_annotated=str(cn))
    assert r2["ok"] and os.path.isfile(str(cn)) and os.path.getsize(str(cn)) > 1000


def test_v35_web_preview_self_contained(tmp_path):
    r0 = oss_build.build({"template": "bracket_plate"}, out_dir=str(tmp_path), verify=False)
    assert r0["ok"]
    r = oss_preview.html_from_glb(r0["glb"], str(tmp_path / "view.html"))
    assert r["ok"], r.get("text")
    with open(r["html"], "r", encoding="utf-8") as f:
        s = f.read()
    assert "THREE.WebGLRenderer" in s and "THREE.BufferGeometry" in s
    assert "three.min.js" not in s.split("<script>")[1][:200]  # 已内嵌而非外链
    assert r["payload"]["triangles"] > 0


def test_v35_dispatch_oss_tools(tmp_path):
    r = agent.dispatch("oss_build", {"spec": {"template": "box_flange"},
                                     "out_dir": str(tmp_path), "verify": False})
    assert r["ok"] is True and r["status"] == "ok"
    assert r["capability"]["id"] == "oss_build"
    assert r["capability"]["level"] == "verified"
    bad = agent.dispatch("oss_build", {"spec": {"template": "not_a_template"}})
    assert bad["ok"] is False and bad["code"] == "UNKNOWN_TEMPLATE"
