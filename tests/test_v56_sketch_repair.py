# -*- coding: utf-8 -*-
"""V3.18：草图轮廓确定性修复层（仅构造失败后启用）+ 内孔绕向按带符号面积判定。

覆盖：
1) 共线三点圆弧 → 直线（模型用 arc 画直线导致 GC_MakeArcOfCircle 失败）；
2) 自交轮廓 → shapely 平面化，保留最大有效多边形，丢弃面积如实记账；
3) 布尔还原内孔绕向（Orientation 标志不可靠）按带符号面积判定，且不触发修复；
4) 修复开关关闭时与旧行为一致 fail-closed（测「原始命中率」口径）；
5) V3.15/V3.17 真实 GPU 输出（贪心解码逐字节相同）：原始 0/5，修复后 5/5 且可编译为有效实体。
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import cad_candidate, cadquery_translator, sketch_kernel  # noqa: E402

COL_CODE = """import cadquery as cq
w0=cq.Workplane('XY',origin=(0,0,0))
result=w0.sketch().segment((0,0),(100,0)).segment((100,0),(100,60)).arc((50,60),(0,60)).segment((0,60),(0,0)).close().assemble().finalize().extrude(10)
"""

# 12 边自交折线：make_valid 得 3 块 [200, 800, 6700]，最大 6700 保留、1000 丢弃
CROSS_PTS = [(0, 0), (100, 0), (100, 100), (0, 100), (0, 60), (80, 60), (80, 30),
             (30, 30), (30, -20), (20, -20), (20, 40), (0, 40), (0, 0)]
CROSS_CODE = ("import cadquery as cq\nw0=cq.Workplane('XY',origin=(0,0,0))\nresult=w0.sketch()"
              + "".join(".segment(%s,%s)" % (a, b) for a, b in zip(CROSS_PTS[:-1], CROSS_PTS[1:]))
              + ".close().assemble().finalize().extrude(10)\n")


@pytest.fixture(autouse=True)
def _restore_repair_state():
    sketch_kernel.set_repair_enabled(True)
    sketch_kernel.reset_repair_log()
    yield
    sketch_kernel.set_repair_enabled(True)
    sketch_kernel.reset_repair_log()


def _actions(r):
    return [a for rp in (r.get("sketch_repairs") or []) for a in rp.get("actions", [])]


def test_collinear_arc_degrades_to_line_and_translates(tmp_path):
    sketch_kernel.set_repair_enabled(False)
    raw = cadquery_translator.translate(COL_CODE)
    assert raw["ok"] is False and raw["code"] == "UNSUPPORTED_CADQUERY"
    sketch_kernel.set_repair_enabled(True)
    rep = cadquery_translator.translate(COL_CODE)
    assert rep["ok"] is True and rep["repaired"] is True
    assert _actions(rep) == ["collinear_arc_to_line"]
    c = cad_candidate.compile_program(rep["program"], out_dir=str(tmp_path), name="col")
    assert c["ok"] and abs(c["kernel"]["volume_mm3"] - 60000.0) < 1.0


def test_self_intersection_planarized_largest_part_kept(tmp_path):
    sketch_kernel.set_repair_enabled(False)
    raw = cadquery_translator.translate(CROSS_CODE)
    assert raw["ok"] is False and raw["code"] == "UNSUPPORTED_CADQUERY"
    sketch_kernel.set_repair_enabled(True)
    rep = cadquery_translator.translate(CROSS_CODE)
    assert rep["ok"] is True and rep["repaired"] is True
    acts = _actions(rep)
    assert len(acts) == 1
    assert acts[0].startswith("self_intersection_resolved(parts=3,kept_area=6700.00,dropped_area=1000.00")
    c = cad_candidate.compile_program(rep["program"], out_dir=str(tmp_path), name="cross")
    assert c["ok"] and abs(c["kernel"]["volume_mm3"] - 67000.0) < 1.0


def _sq(n, cw=False):
    pts = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
    a, b = pts[n], pts[(n + 1) % 4]
    if cw:
        a, b = b, a
    return {"type": "line", "a": list(a), "b": list(b)}


def _hole(cw):
    pts = [(30.0, 30.0), (30.0, 70.0), (70.0, 70.0), (70.0, 30.0)]
    if not cw:
        pts = pts[::-1]
    return {"edges": [{"type": "line", "a": list(pts[i]), "b": list(pts[(i + 1) % 4])}
                      for i in range(4)]}


def test_signed_winding_inner_hole_needs_no_repair():
    """内孔环若已是顺时针（布尔还原常见），不得再被 Orientation 标志误反转。"""
    outer = {"edges": [_sq(i) for i in range(4)]}          # 逆时针 +10000
    for cw in (True, False):
        sketch_kernel.reset_repair_log()
        s = sketch_kernel.extrude_sketch([outer, _hole(cw)], "XY", [0, 0, 0], 10)
        assert abs(sketch_kernel.volume_mm3(s) - 84000.0) < 1.0, cw
        assert sketch_kernel.repair_log() == [], cw


def test_repair_disabled_fails_closed_and_toggle_restores():
    sketch_kernel.set_repair_enabled(False)
    assert cadquery_translator.translate(CROSS_CODE)["ok"] is False
    assert sketch_kernel.set_repair_enabled(True) is True
    r = cadquery_translator.translate(CROSS_CODE)
    assert r["ok"] is True and r["repaired"] is True
    # 修不了的退化轮廓：不得伪装成功
    bad = ("import cadquery as cq\nw0=cq.Workplane('XY',origin=(0,0,0))\nresult=w0.sketch()"
           ".segment((0,0),(10,0)).segment((10,0),(0,0)).close().assemble().finalize().extrude(5)\n")
    rb = cadquery_translator.translate(bad)
    assert rb["ok"] is False and rb["status"] == "rejected"


def test_real_gpu_outputs_v315_raw_zero_repaired_five(tmp_path):
    """V3.17 复跑与 V3.15 贪心解码输出逐字节一致（同一夹具）；原始 0/5 → 修复后 5/5。"""
    path = os.path.join(ROOT, "tests", "fixtures", "cadrecode_v315_full_outputs.json")
    fx = json.load(open(path, "r", encoding="utf-8"))
    assert len(fx) == 5
    # 原始口径：全部几何非法被拒
    sketch_kernel.set_repair_enabled(False)
    for name, item in fx.items():
        r0 = cadquery_translator.translate(item["code"])
        assert r0["ok"] is False and r0["code"] == "UNSUPPORTED_CADQUERY", (name, r0.get("text"))
    # 修复口径：全部翻译通过，动作如实记录，且均可编译为有效实体
    sketch_kernel.set_repair_enabled(True)
    for name, item in fx.items():
        r1 = cadquery_translator.translate(item["code"])
        assert r1["ok"] is True and r1["repaired"] is True, (name, r1.get("text"))
        assert len(_actions(r1)) >= 1, name
        c = cad_candidate.compile_program(r1["program"], out_dir=str(tmp_path), name="fx_" + name)
        assert c["ok"] and (c["kernel"] or {}).get("volume_mm3", 0) > 1.0, (name, c.get("text"))
