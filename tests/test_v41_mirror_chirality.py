# -*- coding: utf-8 -*-
"""V4.1 镜像三层修复单测：整门联合归一化 / 全轮廓填充 / 显式手性 / 层2 锚点门。"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pipeline import visual_judge  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
CAND_PNG = os.path.join(ROOT, "_v40_verify", "pipeline", "candidates",
                        "neural_cad_recode_front.png")
if not os.path.isfile(CAND_PNG):
    CAND_PNG = os.path.join(ROOT, "_v39_verify", "pipeline", "candidates",
                            "neural_cad_recode_front.png")
V2_RENDER = r"D:/deliverables/滚筒筛/2026-12-26/三维效果图/02_正视图.png"
V1_RENDER = os.path.join(ROOT, "benchmarks", "samples", "V1_front.png")
SKIP_ASSETS = pytest.mark.skipif(
    not all(os.path.isfile(p) for p in (PHOTO, CAND_PNG, V2_RENDER, V1_RENDER)),
    reason="依赖本机照片/候选渲染/滚筒筛视图资产（不入库）")

TEAL = (60, 170, 175)
DARK = (25, 25, 25)
GRAY = (200, 200, 200)


def _mk_door(path, window_side="left", anchor_side=None):
    """合成双扇门夹具：门板接近对称，窗/锚点可指定在哪一侧。"""
    img = Image.new("RGB", (600, 600), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([100, 80, 290, 520], fill=TEAL)
    d.rectangle([310, 80, 500, 520], fill=TEAL)
    if window_side in ("left", "both"):
        d.rectangle([145, 190, 250, 410], fill=DARK)
    if window_side in ("right", "both"):
        d.rectangle([350, 190, 455, 410], fill=DARK)
    if anchor_side == "left":
        d.rectangle([110, 100, 128, 160], fill=GRAY)
    elif anchor_side == "right":
        d.rectangle([472, 100, 490, 160], fill=GRAY)
    img.save(str(path))
    return str(path)


@SKIP_ASSETS
def test_group_norm_is_order_independent(tmp_path, monkeypatch):
    """分量顺序打乱（reversed）后整门指标与分数完全一致，消除选侧偶然。"""
    _, _, info_p = visual_judge.panel_group(PHOTO)
    _, _, info_c = visual_judge.panel_group(CAND_PNG)
    assert info_p["is_double_leaf"] and info_c["is_double_leaf"]
    assert info_p["used_components"] == 2 and info_c["used_components"] == 2

    base = visual_judge.judge(PHOTO, CAND_PNG, out_dir=str(tmp_path / "a"), label="base")
    orig = visual_judge.panel_components
    monkeypatch.setattr(visual_judge, "panel_components",
                        lambda *a, **k: list(reversed(orig(*a, **k))))
    rev = visual_judge.judge(PHOTO, CAND_PNG, out_dir=str(tmp_path / "b"), label="rev")
    assert rev["score"] == base["score"] and rev["passed"] == base["passed"]
    for k in ("teal_iou", "window_iou", "contour_iou"):
        assert rev["metrics"][k] == base["metrics"][k]
    assert (rev["metrics"]["chirality"]["status"]
            == base["metrics"]["chirality"]["status"] == "symmetric_ambiguous")
    assert rev["metrics"]["panel_group"]["photo"]["group_bbox"] == \
        base["metrics"]["panel_group"]["photo"]["group_bbox"]


@SKIP_ASSETS
def test_group_fixed_correspondence_keeps_pass_reject(tmp_path):
    """整门固定对应：候选 0.7888 / V2 0.7490 放行，V1 0.5387 拒绝（正负对照不反转）。"""
    out = str(tmp_path / "judge")
    cand = visual_judge.judge(PHOTO, CAND_PNG, out_dir=out, label="cand")
    v2 = visual_judge.judge(PHOTO, V2_RENDER, out_dir=out, label="V2")
    v1 = visual_judge.judge(PHOTO, V1_RENDER, out_dir=out, label="V1")
    assert cand["passed"] and abs(cand["score"] - 0.7888) < 0.005
    assert v2["passed"] and abs(v2["score"] - 0.7490) < 0.005
    assert v1["passed"] is False and v1["delivery_gate"] == "block"
    assert abs(v1["score"] - 0.5387) < 0.005
    assert v1["metrics"]["teal_iou"] < 0.70 and v1["metrics"]["window_iou"] < 0.50
    for r in (cand, v2, v1):
        c = r["metrics"]["chirality"]
        assert c["status"] == "symmetric_ambiguous" and c["mirror_verified"] is False
        assert abs(c["gap"]) <= c["eps"]


@SKIP_ASSETS
def test_all_external_contours_filled(tmp_path):
    """双连通域组掩膜必须填全部外轮廓（回归旧 argmax 单块导致 0.9295 -> 0.0）。"""
    m = np.zeros((100, 100), np.uint8)
    m[10:30, 10:30] = 1
    m[10:30, 60:80] = 1
    ou = visual_judge.outer_union(m)
    assert int(m.sum()) == 800 and int(ou.sum()) == 800
    assert visual_judge.contour_iou_of(m, m) == 1.0

    pg, _, info_p = visual_judge.panel_group(PHOTO)
    cg, _, info_c = visual_judge.panel_group(CAND_PNG)
    assert info_p["is_double_leaf"] and info_c["is_double_leaf"]
    assert abs(visual_judge.contour_iou_of(pg, cg) - 0.9295) < 0.005


@SKIP_ASSETS
def test_chirality_decision_rules_and_mirror_fixture(tmp_path):
    """层1 手性规则（EPS 边界 + 镜像更优阻断）与合成手性夹具实测。"""
    d = visual_judge.chirality_decision
    eq = d(0.80, 0.80)
    assert eq["status"] == "symmetric_ambiguous" and eq["mirror_verified"] is False
    edge = d(0.80, 0.78)  # gap == eps -> 仍视为近似对称
    assert edge["status"] == "symmetric_ambiguous"
    ok = d(0.82, 0.78)
    assert ok["status"] == "chiral_ok" and ok["mirror_verified"] is True
    mm = d(0.78, 0.82)
    assert mm["status"] == "MIRROR_MISMATCH" and mm["blocked"] and not mm["mirror_verified"]

    photo = _mk_door(tmp_path / "photo.png", window_side="left")
    same = _mk_door(tmp_path / "cand_l.png", window_side="left")
    mirrored = _mk_door(tmp_path / "cand_r.png", window_side="right")
    r_ok = visual_judge.judge(photo, same, out_dir=str(tmp_path / "j1"), label="ok")
    assert r_ok["passed"] and r_ok["metrics"]["chirality"]["status"] == "chiral_ok"
    assert r_ok["mirror_verified"] is True
    r_mm = visual_judge.judge(photo, mirrored, out_dir=str(tmp_path / "j2"), label="mir")
    assert r_mm["metrics"]["chirality"]["status"] == "MIRROR_MISMATCH"
    assert r_mm["checks"]["chirality"] is False
    assert r_mm["passed"] is False and r_mm["delivery_gate"] == "block"


@SKIP_ASSETS
def test_symmetric_declares_unverified(tmp_path):
    """真实照片/候选对：手性如实标 symmetric_ambiguous、mirror_verified=False。"""
    r = visual_judge.judge(PHOTO, CAND_PNG, out_dir=str(tmp_path / "j"), label="cand")
    chir = r["metrics"]["chirality"]
    assert chir["status"] == "symmetric_ambiguous"
    assert chir["mirror_verified"] is False
    assert r["mirror_verified"] is False
    assert r["passed"] is True and r["chirality_status"] == "symmetric_ambiguous"
    anc = r["metrics"]["asymmetric_anchors"]
    assert anc["status"] == "not_configured" and anc["anchor_supported"] is False
    assert anc["blocked"] is False


@SKIP_ASSETS
def test_layer2_anchor_gate_requires_same_side_and_supported(tmp_path):
    """层2 锚点门：同侧通过；镜像异侧阻断；候选缺锚点不得默认通过。"""
    photo = _mk_door(tmp_path / "p.png", window_side="both", anchor_side="left")
    same = _mk_door(tmp_path / "same.png", window_side="both", anchor_side="left")
    flipped = _mk_door(tmp_path / "flip.png", window_side="both", anchor_side="right")
    missing = _mk_door(tmp_path / "miss.png", window_side="both", anchor_side=None)
    specs = [{"id": "hinge_left", "color": "light_gray", "expected_side": "left"}]
    th = {"teal_iou": 0.5, "window_iou": 0.5, "contour_iou": 0.5}

    r_ok = visual_judge.judge(photo, same, thresholds=th, anchor_specs=specs,
                              out_dir=str(tmp_path / "j1"), label="same")
    a_ok = r_ok["metrics"]["asymmetric_anchors"]
    assert a_ok["status"] == "anchor_side_ok" and a_ok["anchor_supported"] is True
    assert a_ok["items"][0]["photo_side"] == a_ok["items"][0]["candidate_side"] == "left"
    assert r_ok["passed"] is True and r_ok["mirror_verified"] is True

    r_bad = visual_judge.judge(photo, flipped, thresholds=th, anchor_specs=specs,
                               out_dir=str(tmp_path / "j2"), label="flip")
    a_bad = r_bad["metrics"]["asymmetric_anchors"]
    assert a_bad["status"] == "anchor_side_mismatch"
    assert a_bad["code"] == "ANCHOR_SIDE_MISMATCH"
    assert r_bad["metrics"]["chirality"]["status"] == "symmetric_ambiguous"
    assert r_bad["passed"] is False and r_bad["delivery_gate"] == "block"

    r_miss = visual_judge.judge(photo, missing, thresholds=th, anchor_specs=specs,
                                out_dir=str(tmp_path / "j3"), label="miss")
    a_miss = r_miss["metrics"]["asymmetric_anchors"]
    assert a_miss["status"] == "anchor_unsupported"
    assert a_miss["code"] == "ANCHOR_UNSUPPORTED"
    assert a_miss["anchor_supported"] is False and a_miss["blocked"] is True
    assert a_miss["items"][0]["status"] == "missing_in_candidate"
    assert r_miss["passed"] is False and r_miss["delivery_gate"] == "block"
