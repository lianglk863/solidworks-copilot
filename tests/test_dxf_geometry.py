# -*- coding: utf-8 -*-
"""ezdxf 几何层体检单测：单位、封闭性、重复/零长线、折弯线层、1:1 比例。"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import ezdxf  # noqa: E402
import drawing_check as dc  # noqa: E402
import cutlist  # noqa: E402
import spec as spec_mod  # noqa: E402
import json  # noqa: E402

TRUTH = {"bbox": {"size_mm": {"x": 50.0, "y": 30.0, "z": 10.0}}}


def _codes(g):
    return {i["code"] for i in g.get("issues") or []}


def test_clean_dxf():
    d = tempfile.mkdtemp(prefix="wb_dxfgeo_")
    try:
        p = os.path.join(d, "clean.dxf")
        doc = ezdxf.new("R2010")
        doc.header["$INSUNITS"] = 4
        doc.layers.add("OUTLINE")
        doc.layers.add("HOLES")
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (50, 0), (50, 30), (0, 30)], close=True, dxfattribs={"layer": "OUTLINE"})
        msp.add_circle((10, 10), 4, dxfattribs={"layer": "HOLES"})
        doc.saveas(p)
        g = dc.dxf_geometry_check(p, truth=TRUTH)
        assert g["status"] == "pass", g
        assert g["units"] == "mm" and g["circles"] == 1
        assert g["contours"]["closed"] == 2 and g["contours"]["open"] == 0  # 1 闭合多段线 + 1 圆孔
        assert g["size_mm"] == [50.0, 30.0]
        assert not _codes(g)
        rep = dc.check(p, truth=TRUTH)
        assert "DXF 几何体检（ezdxf）" in rep["report_md"]
        assert rep["dxf_geometry"]["status"] == "pass"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_defects_detected():
    d = tempfile.mkdtemp(prefix="wb_dxfgeo_")
    try:
        p = os.path.join(d, "defect.dxf")
        doc = ezdxf.new("R2010")  # 默认 $INSUNITS=6 英寸
        msp = doc.modelspace()
        # 未闭合轮廓（1:10 比例错）
        msp.add_lwpolyline([(0, 0), (500, 0), (500, 300), (0, 300)], close=False)
        # 重复线 + 零长线
        msp.add_line((0, 0), (10, 0))
        msp.add_line((10, 0), (0, 0))
        msp.add_line((5, 5), (5, 5))
        doc.saveas(p)
        g = dc.dxf_geometry_check(p, truth=TRUTH)
        codes = _codes(g)
        assert {"DXF-OPEN", "DXF-DUP", "DXF-ZERO", "DXF-UNIT", "DXF-SCALE"} <= codes, g
        assert g["status"] == "fail"
        rep = dc.check(p, truth=TRUTH)
        assert rep["summary"]["status"] == "fail"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_bend_layer_detected():
    d = tempfile.mkdtemp(prefix="wb_dxfgeo_")
    try:
        p = os.path.join(d, "flat.dxf")
        doc = ezdxf.new("R2010")
        doc.header["$INSUNITS"] = 4
        doc.layers.add("OUTLINE")
        doc.layers.add("BEND_UP")
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (50, 0), (50, 30), (0, 30)], close=True, dxfattribs={"layer": "OUTLINE"})
        msp.add_line((20, 0), (20, 30), dxfattribs={"layer": "BEND_UP"})
        doc.saveas(p)
        g = dc.dxf_geometry_check(p, truth=TRUTH)
        assert "BEND_UP" in g["bend_layers"]
        assert "折弯线层：BEND_UP" in dc.check(p, truth=TRUTH)["report_md"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_cutlist_dxf_units_mm():
    """真实修复：下料 DXF 的 $INSUNITS 必须是 4(mm)，不再是 ezdxf 默认 6(英寸)。"""
    d = tempfile.mkdtemp(prefix="wb_dxfgeo_")
    try:
        s, _ = spec_mod.validate(json.load(open(
            os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json"), encoding="utf-8")))
        cl = cutlist.build(s, d, do_nest=False)
        for it in cl["items"]:
            g = dc.dxf_geometry_check(os.path.join(d, it["dxf"]))
            assert g["units"] == "mm", (it["dxf"], g.get("units_code"))
            assert g["contours"]["open"] == 0
            assert g["status"] in ("pass", "warn"), g.get("issues")
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    for fn in (test_clean_dxf, test_defects_detected, test_bend_layer_detected, test_cutlist_dxf_units_mm):
        fn()
        print("PASS", fn.__name__)
