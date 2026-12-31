# -*- coding: utf-8 -*-
"""V3.7 P1 视觉闭环实测单测：独立视觉判官 / 标尺与相机标定 / 公开基准。"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import capabilities  # noqa: E402
from pipeline import agent, agent_mcp, visual_judge, photo_scale, benchmark  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
DRUM = r"D:/deliverables/滚筒筛/2026-12-26"
V2_RENDER = DRUM + "/三维效果图/02_正视图.png"
V2_STEP = DRUM + "/滚筒筛.step"
V1_STEP = DRUM + "/备份/V1_初版/滚筒筛.step"
V1_RENDER = os.path.join(ROOT, "benchmarks", "samples", "V1_front.png")
OUT = os.path.join(ROOT, "_v37_verify")
BENCH_REPORT = os.path.join(OUT, "benchmark", "benchmark_report.json")
# 本机实拍照片与滚筒筛交付件不入库；缺失时显式跳过而非误判失败
NEED_ASSETS = (
    all(os.path.isfile(p) for p in (PHOTO, V2_RENDER, V2_STEP, V1_STEP, V1_RENDER))
    and os.path.isdir(os.path.join(ROOT, "_v36_verify", "param"))
)
SKIP_ASSETS = pytest.mark.skipif(
    not NEED_ASSETS,
    reason="依赖本机照片/滚筒筛 STEP 资产与 _v36_verify/param（不入库）")


def test_v37_registration_and_capabilities():
    assert open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip() == "4.3.0"
    assert agent_mcp.SERVER_VERSION == "4.3.0"
    assert len(agent.TOOL_SPECS) == 57 and len(agent.tool_schemas()) == 57
    m = capabilities.matrix()
    assert m["counts"] == {"total": 87, "verified": 63, "stable": 22, "pilot": 0, "blocked": 2}
    assert capabilities.validate([t["name"] for t in agent.TOOL_SPECS])["ok"]
    assert set(("visual_judge", "photo_scale", "benchmark_run")) <= set(agent._TOOLS)


@SKIP_ASSETS
def test_v37_visual_judge_accepts_v2_rejects_v1():
    assert os.path.isfile(PHOTO) and os.path.isfile(V2_RENDER) and os.path.isfile(V1_RENDER)
    v2 = visual_judge.judge(PHOTO, V2_RENDER, V2_STEP,
                            out_dir=os.path.join(OUT, "judge"), label="V2")
    v1 = visual_judge.judge(PHOTO, V1_RENDER, V1_STEP,
                            out_dir=os.path.join(OUT, "judge"), label="V1")
    assert v2["ok"] and v2["passed"] and v2["delivery_gate"] == "allow"
    assert v2["metrics"]["teal_iou"] >= 0.70
    assert v2["metrics"]["window_iou"] >= 0.50
    assert v2["metrics"]["projection_iou"] >= 0.70
    assert v1["ok"] and not v1["passed"] and v1["delivery_gate"] == "block"
    assert not v1["checks"]["teal_iou"] and not v1["checks"]["window_iou"]
    # V4.1 整门联合归一化后 V1 从 0.3222 升至 0.5387（仍被双门控阈值拒绝）；真实分差 0.2103
    assert v2["score"] - v1["score"] > 0.15
    assert v2["score"] >= 0.70 and v1["score"] <= 0.60
    assert os.path.isfile(v2["heatmaps"]["panel"]) and os.path.isfile(v2["heatmaps"]["window"])


@SKIP_ASSETS
def test_v37_visual_judge_rejects_no_panel_candidate():
    cand = os.path.join(OUT, "judge", "no_panel_probe.png")
    visual_judge.project_step(V1_STEP, view="front", out_png=cand)
    r = visual_judge.judge(PHOTO, cand, V1_STEP,
                           out_dir=os.path.join(OUT, "judge"), label="no_panel_probe")
    assert r["ok"] and r["passed"] is False and r["delivery_gate"] == "block"
    assert r["metrics"]["teal_iou"] == 0.0 and r["metrics"]["window_iou"] == 0.0


@SKIP_ASSETS
def test_v37_scale_gate_blocks_without_reference():
    no = photo_scale.scale_from_reference(PHOTO)
    assert no["status"] == "needs_input" and no["absolute_mm_allowed"] is False
    assert no["model_label"] == "仅比例模型，待标定" and no["delivery_gate"] == "block"
    yes = photo_scale.scale_from_reference(PHOTO, 559.0, 550.0, expected_mm=559.0)
    assert yes["ok"] and yes["absolute_mm_allowed"] and yes["delivery_gate"] == "allow"
    assert abs(yes["scale_mm_per_px"] - 1.016364) < 1e-5
    assert abs(yes["bbox_mm"][0] - 559.0) < 0.5
    assert abs(yes["bbox_mm"][1] - 1057.0) < 6.0


def test_v37_camera_calibration_and_pose():
    import cv2
    import numpy as np
    out = os.path.join(OUT, "scale")
    K = np.array([[1200, 0, 450], [0, 1200, 350], [0, 0, 1]], np.float64)
    poses = [([0.10, -0.15, 0.20], [0, 0, 700]),
             ([-0.12, 0.18, -0.15], [35, -20, 740]),
             ([0.22, 0.10, 0.32], [-30, 25, 760]),
             ([-0.20, -0.22, 0.08], [20, 40, 720])]
    views = [photo_scale.synth_checkerboard(os.path.join(out, "cb_%d.png" % i),
                                            K=K, rvec=rv, tvec=tv)
             for i, (rv, tv) in enumerate(poses)]
    cal = photo_scale.calibrate_camera_from_views(
        views, out_intrinsics=os.path.join(out, "intrinsics.json"))
    assert cal["ok"] and abs(cal["fx_px"] - 1200) / 1200 < 0.02
    assert abs(cal["fy_px"] - 1200) / 1200 < 0.02 and cal["rms_reprojection_px"] < 1.0
    o = np.asarray(views[0]["object_points_mm"], np.float64)
    p1, _ = cv2.projectPoints(o, np.array(poses[0][0], np.float64),
                              np.array(poses[0][1], np.float64), K, None)
    p2, _ = cv2.projectPoints(o, np.array(poses[1][0], np.float64),
                              np.array(poses[1][1], np.float64), K, None)
    assert photo_scale.pose_from_known_points(o, p1.reshape(-1, 2), K)["reprojection_rmse_px"] < 0.1
    e = photo_scale.essential_pose_from_correspondences(p1.reshape(-1, 2), p2.reshape(-1, 2), K)
    assert e["ok"] and e["inlier_ratio"] >= 0.6
    sc = photo_scale.multiview_scale_check([1.01636, 1.01590, 1.01710])
    assert sc["ok"] and sc["max_deviation_pct"] < 0.5
    assert not photo_scale.multiview_scale_check([1.01636, 1.08100])["ok"]


@SKIP_ASSETS
def test_v37_geometry_and_editability_metrics():
    g = benchmark.geometry_metrics(V2_STEP, V1_STEP)
    assert g["chamfer_mm"] > 50.0 and g["bbox_iou_3d"] < 0.8
    assert g["ground_truth"]["brep_valid"] and g["ground_truth"]["solid_count"] == 386
    e = benchmark.editability_metrics(os.path.join(ROOT, "_v36_verify", "param"))
    assert e["ok"] and e["status"] == "verified"
    assert e["expression_count"] == 30 and e["edit_linked"] and e["undo_restored"] and e["redo_restored"]


@pytest.mark.skipif(not os.path.isfile(BENCH_REPORT), reason="需先运行 _v37_verify 生成基准报告")
def test_v37_public_benchmark_report():
    rp = os.path.join(OUT, "benchmark", "benchmark_report.json")
    assert os.path.isfile(rp)
    with open(rp, "r", encoding="utf-8") as f:
        d = json.load(f)
    assert d["ok"] and d["version"] == "3.7.0" and d["sample_count"] == 6
    assert d["aggregate"]["gate_accuracy"] == 1.0
    assert d["aggregate"]["false_accept_count"] == 0
    assert d["aggregate"]["reject_count"] >= 2   # V1 返工 + 异拓扑负探针必须被公开拒绝
    assert set(("geometry", "visual", "editability")) <= set(d["metric_groups"])
    assert d["metric_groups"]["editability"]["status"] == "verified"
    assert os.path.isfile(os.path.join(ROOT, "benchmarks", "manifest.json"))
