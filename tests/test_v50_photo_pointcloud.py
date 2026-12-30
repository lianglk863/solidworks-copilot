# -*- coding: utf-8 -*-
"""V3.15 B/C 矛盾 4：已标定照片→256×3 点云桥接、域偏差量化与 agent 接线。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw  # noqa: E402

from pipeline import agent, photo_pointcloud as pp  # noqa: E402


def _make_photo(path, rect, size=(160, 160)):
    im = Image.new("RGB", size, (245, 245, 245))
    ImageDraw.Draw(im).rectangle(rect, fill=(40, 90, 150))
    im.save(path)
    return str(path)


def test_calibration_required_fail_closed(tmp_path):
    p = _make_photo(tmp_path / "front.png", (30, 40, 130, 120))
    r = pp.point_cloud_from_photos([p])
    assert r["ok"] is False and r["code"] == "CALIBRATION_REQUIRED"
    assert "不编造绝对尺寸" in r["text"]


def test_single_and_two_view_calibrated_pointcloud_and_domain_shift(tmp_path):
    p1 = _make_photo(tmp_path / "front.png", (30, 40, 130, 120))
    p2 = _make_photo(tmp_path / "side.png", (45, 50, 115, 110))
    r1 = pp.point_cloud_from_photos([p1], reference_mm=200.0, reference_px=100.0,
                                    thickness_mm=40.0)
    assert r1["ok"] is True and r1["n_points"] == 256
    assert r1["source"] == "calibrated_silhouette_extrusion"
    assert r1["domain_shift"] == "unverified"
    assert abs(r1["estimated_bbox_mm"][0] - 202.0) < 1.0  # 含端点像素栅格化 101px × 2mm/px
    assert abs(r1["estimated_bbox_mm"][2] - 40.0) < 1e-6
    ds = pp.domain_shift_report(r1["points"])
    assert ds["ok"] and ds["count_match"] and ds["normalized_range_ok"]
    assert 0.0 <= ds["axis_plane_ratio"] <= 1.0
    assert ds["domain_shift"] == "unverified"

    r2 = pp.point_cloud_from_photos([p1, p2], scale_mm_per_px=2.0, thickness_mm=40.0)
    assert r2["ok"] is True and r2["source"] == "calibrated_orthogonal_visual_hull"
    assert pp.domain_shift_report(r2["points"])["count_match"] is True


def test_agent_photo_to_pointcloud_wired(tmp_path):
    p = _make_photo(tmp_path / "front.png", (30, 40, 130, 120))
    r = agent.dispatch("photo_to_pointcloud", {"photo_paths": [p],
                                               "reference_mm": 200.0, "reference_px": 100.0,
                                               "thickness_mm": 40.0})
    assert r["ok"] is True and r["status"] == "ok"
    assert r["domain_shift_report"]["count_match"] is True
    bad = agent.dispatch("photo_to_pointcloud", {"photo_paths": [p]})
    assert bad["ok"] is False and bad["code"] == "CALIBRATION_REQUIRED"
    spec = {s["function"]["name"]: s["function"] for s in agent.tool_schemas()}
    assert spec["photo_to_pointcloud"]["level"] == "verified"
    assert spec["engine_parity"]["level"] == "verified"
