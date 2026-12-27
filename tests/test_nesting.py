# -*- coding: utf-8 -*-
"""Nestbolt 2D 套料单测：组合 DXF / 真实排样 / 按厚度分组 / 缺二进制降级。"""
import json
import os
import shutil
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import cutlist  # noqa: E402
import nesting  # noqa: E402
import spec as spec_mod  # noqa: E402
import ezdxf  # noqa: E402


@pytest.mark.skipif(sys.platform != "win32", reason="Nestbolt 为 Windows PE 可执行文件")
def test_exe_bundled():
    exe = nesting.nestbolt_exe()
    assert exe and os.path.isfile(exe), "Nestbolt 二进制缺失"
    assert nesting.version(exe) == "0.5.0"
    assert len(nesting._sha256(exe)) == 64


def test_compose_dxf_keeps_holes_and_units():
    items = [
        {"code": "C-01", "name": "底板", "qty": 1, "t_mm": 8,
         "outline": [[0, 0], [100, 0], [100, 80], [0, 80]],
         "holes": [{"x": 12, "y": 12, "d": 9}, {"x": 88, "y": 68, "d": 9}],
         "area_mm2": 8000 - 2 * 3.14159265 * 4.5 ** 2},
    ]
    d = tempfile.mkdtemp(prefix="wb_nest_compose_")
    try:
        p = os.path.join(d, "combo.dxf")
        meta = nesting.compose_dxf(nesting._expand_instances(items), p)
        assert len(meta) == 1 and meta[0]["part_id"] == "combined-1"
        doc = ezdxf.readfile(p)
        assert int(doc.header.get("$INSUNITS", 0)) == 4
        ents = list(doc.modelspace())
        assert sum(1 for e in ents if e.dxftype() == "LWPOLYLINE") == 1
        assert sum(1 for e in ents if e.dxftype() == "CIRCLE") == 2
        assert {e.dxf.layer for e in ents} == {"OUTLINE", "HOLES"}
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Nestbolt 为 Windows PE 可执行文件，Linux/WSL 下无法读取 /tmp 临时图纸")
def test_real_nest_group():
    """真调用 Nestbolt：2 件（1 带孔）排到 1 张板，验证孔识别、valid、放置映射。"""
    exe = nesting.nestbolt_exe()
    if not exe:
        return
    items = [
        {"code": "C-01", "name": "底板", "qty": 1, "t_mm": 8,
         "outline": [[0, 0], [100, 0], [100, 80], [0, 80]],
         "holes": [{"x": 12, "y": 12, "d": 9}, {"x": 88, "y": 68, "d": 9}],
         "area_mm2": 7872.77},
        {"code": "C-02", "name": "立板", "qty": 1, "t_mm": 8,
         "outline": [[0, 0], [100, 0], [100, 60], [0, 60]],
         "holes": [], "area_mm2": 6000.0},
    ]
    insts = nesting._expand_instances(items)
    d = tempfile.mkdtemp(prefix="wb_nest_real_")
    try:
        g = nesting._nest_group(insts, (600, 400), d, exe, seconds=2, tag="T01")
        assert g["ok"], g.get("error")
        assert g["valid"] and g["violations"] == 0
        assert g["maximum_overlap_ratio"] == 0.0
        assert g["placed_parts"] == 2 and g["requested_parts"] == 2
        assert g["sheets"] >= 1
        assert len(g["sheet_dxfs"]) == g["sheets"]
        codes = sorted(p["code"] for p in g["placements"])
        assert codes == ["C-01", "C-02"]
        p0 = next(p for p in g["placements"] if p["code"] == "C-01")
        assert p0.get("nest_holes") == 2, "孔未被 Nestbolt 识别"
        # 1:1 套料 DXF 可读
        chk = ezdxf.readfile(os.path.join(d, g["sheet_dxfs"][0]))
        assert int(chk.header.get("$INSUNITS", 0)) == 4
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Nestbolt 为 Windows PE 可执行文件，Linux/WSL 下无法读取 /tmp 临时图纸")
def test_cutlist_nesting_by_thickness():
    """真实设计单：按板厚分组套料，两厚度组都成功，报告与 MD 同步。"""
    d = tempfile.mkdtemp(prefix="wb_nest_cl_")
    try:
        s, _ = spec_mod.validate(json.load(open(
            os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json"), encoding="utf-8")))
        cl = cutlist.build(s, d, do_nest=True, nest_seconds=2)
        n = cl.get("nesting") or {}
        assert n.get("ok"), n.get("errors")
        assert n["placed_parts"] == n["requested_parts"] == 4
        assert sorted(g["t_mm"] for g in n["groups"]) == [6.0, 8.0]
        assert all(g["valid"] and g["maximum_overlap_ratio"] == 0.0 for g in n["groups"])
        assert "Nestbolt" in cl["nesting_note"]
        j, m = cutlist.dump(cl, d)
        assert os.path.isfile(j) and os.path.isfile(m)
        assert "下料套料（Nestbolt）" in open(m, encoding="utf-8").read()
        assert os.path.isfile(os.path.join(d, "nesting.json"))
        assert os.path.isfile(os.path.join(d, "nesting.md"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_missing_exe_degrades_honestly():
    """缺二进制时如实返回失败，不编造套料成功。"""
    d = tempfile.mkdtemp(prefix="wb_nest_missing_")
    try:
        cl = {"items": [{"code": "X", "name": "板", "qty": 1, "t_mm": 5,
                         "outline": [[0, 0], [10, 0], [10, 10], [0, 10]], "holes": []}]}
        res = nesting.nest_cutlist(cl, d, exe=os.path.join(d, "no_such_nestbolt.exe"))
        assert res["ok"] is False
        assert "未找到" in res["nesting_note"] or "未全部完成" in res["nesting_note"]
        assert os.path.isfile(os.path.join(d, "nesting.json"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    for fn in (test_exe_bundled, test_compose_dxf_keeps_holes_and_units,
               test_real_nest_group, test_cutlist_nesting_by_thickness,
               test_missing_exe_degrades_honestly):
        fn()
        print("PASS", fn.__name__)
