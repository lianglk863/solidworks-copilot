# -*- coding: utf-8 -*-
"""V4.1 镜像三层修复实测：整门固定对应 / 全轮廓 / 手性 / 层2锚点门。"""
import json
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from pipeline import visual_judge as vj  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
CAND = os.path.join(ROOT, "_v40_verify", "pipeline", "candidates",
                    "neural_cad_recode_front.png")
SAMPLES = {
    "candidate": CAND,
    "v2": r"D:/deliverables/滚筒筛/2026-12-26/三维效果图/02_正视图.png",
    "v1": os.path.join(ROOT, "benchmarks", "samples", "V1_front.png"),
}
OUT = os.path.join(ROOT, "_v41_verify")
JUDGE = os.path.join(OUT, "judge")
os.makedirs(JUDGE, exist_ok=True)


def _brief(r):
    m = r.get("metrics", {})
    return {"passed": r.get("passed"), "score": r.get("score"),
            "delivery_gate": r.get("delivery_gate"),
            "teal_iou": m.get("teal_iou"), "window_iou": m.get("window_iou"),
            "contour_iou": m.get("contour_iou"),
            "mirror_verified": r.get("mirror_verified"),
            "chirality": {k: (m.get("chirality") or {}).get(k)
                          for k in ("status", "identity_score", "mirror_score",
                                    "gap", "eps", "mirror_verified", "blocked")},
            "anchors": {k: (m.get("asymmetric_anchors") or {}).get(k)
                        for k in ("status", "code", "anchor_supported", "blocked",
                                  "checked", "mirror_verified")},
            "candidate_group": (m.get("panel_group") or {}).get("candidate")}


def _mk_door(path, window_side="left", anchor_side=None):
    img = Image.new("RGB", (600, 600), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([100, 80, 290, 520], fill=(60, 170, 175))
    d.rectangle([310, 80, 500, 520], fill=(60, 170, 175))
    if window_side in ("left", "both"):
        d.rectangle([145, 190, 250, 410], fill=(25, 25, 25))
    if window_side in ("right", "both"):
        d.rectangle([350, 190, 455, 410], fill=(25, 25, 25))
    if anchor_side == "left":
        d.rectangle([110, 100, 128, 160], fill=(200, 200, 200))
    elif anchor_side == "right":
        d.rectangle([472, 100, 490, 160], fill=(200, 200, 200))
    img.save(str(path))
    return str(path)


def main():
    res = {"photo_group": vj.panel_group(PHOTO)[2], "samples": {},
           "mirrored_input": {}, "synthetic": {}, "anchors": {}}
    for name, path in SAMPLES.items():
        r = vj.judge(PHOTO, path, out_dir=JUDGE, label=name)
        res["samples"][name] = _brief(r)
        mir = os.path.join(OUT, name + "_mirror.png")
        Image.open(path).transpose(Image.FLIP_LEFT_RIGHT).save(mir)
        rm = vj.judge(PHOTO, mir, out_dir=JUDGE, label=name + "_mirror")
        res["mirrored_input"][name] = {
            "score": rm.get("score"), "passed": rm.get("passed"),
            "chirality_status": rm.get("metrics", {}).get("chirality", {}).get("status"),
            "gap": rm.get("metrics", {}).get("chirality", {}).get("gap"),
            "score_delta_vs_original": round(float(r["score"]) - float(rm["score"]), 4)}

    sdir = os.path.join(OUT, "syn")
    os.makedirs(sdir, exist_ok=True)
    p_left = _mk_door(os.path.join(sdir, "photo_win_left.png"), "left")
    c_left = _mk_door(os.path.join(sdir, "cand_win_left.png"), "left")
    c_right = _mk_door(os.path.join(sdir, "cand_win_right.png"), "right")
    res["synthetic"]["same_orientation"] = _brief(vj.judge(
        p_left, c_left, out_dir=JUDGE, label="syn_same"))
    res["synthetic"]["mirrored_window"] = _brief(vj.judge(
        p_left, c_right, out_dir=JUDGE, label="syn_mirror"))

    pa = _mk_door(os.path.join(sdir, "photo_anchor_left.png"), "both", "left")
    ca_same = _mk_door(os.path.join(sdir, "cand_anchor_left.png"), "both", "left")
    ca_flip = _mk_door(os.path.join(sdir, "cand_anchor_right.png"), "both", "right")
    ca_miss = _mk_door(os.path.join(sdir, "cand_anchor_none.png"), "both", None)
    specs = [{"id": "hinge_left", "color": "light_gray", "expected_side": "left"}]
    th = {"teal_iou": 0.5, "window_iou": 0.5, "contour_iou": 0.5}
    for tag, cand in (("same_side", ca_same), ("flipped_side", ca_flip),
                      ("missing", ca_miss)):
        res["anchors"][tag] = _brief(vj.judge(
            pa, cand, thresholds=th, anchor_specs=specs,
            out_dir=JUDGE, label="anchor_" + tag))
    res["anchors"]["not_configured"] = _brief(vj.judge(
        pa, ca_same, thresholds=th, out_dir=JUDGE, label="anchor_off"))

    rp = os.path.join(OUT, "v41_measure.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print("SAVED", rp)


if __name__ == "__main__":
    main()
