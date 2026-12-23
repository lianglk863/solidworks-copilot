# -*- coding: utf-8 -*-
"""T1 续：DXF 交图体检单测（合成 DXF：漏标 1 处、错标 1 处）。

不依赖 SolidWorks，纯 Python 可跑：python tests/test_dxf_check.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ezdxf  # noqa: E402
import drawing_check as dc  # noqa: E402

TRUTH = {
    "doc": {"name": "支架.SLDPRT", "type": "part"},
    "unit": "mm",
    "bbox": {"size_mm": {"x": 50.0, "y": 30.0, "z": 10.0}},
    "holes": [{"feature": "孔1", "type": "HoleWizard", "diameter_mm": 16.0}],
    "material": "45钢",
    "mass": {"mass_kg": 0.118},
    "features": [{"name": "底板", "type": "Extrusion"}, {"name": "孔1", "type": "HoleWizard"}],
    "under_sketches": [],
}


def make_dxf(path, with_defect=True):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    lines = [
        "MAIN VIEW  scale 1:1",
        "50 +/-0.1",
        "DIA 16",
        "32" if with_defect else "30 +/-0.1",
        "Ra 3.2",
        "TITLE BLOCK",
        "Drawing No: ZJ-001   Name: Bracket   Material: 45",
        "Scale: 1:1   Designer: Li   Checker: Wang",
    ]
    if not with_defect:
        lines.append("10")
    y = 780
    for s in lines:
        msp.add_text(s, dxfattribs={"insert": (10, y), "height": 3})
        y -= 20
    doc.saveas(path)
    return path


def main():
    out = os.path.join(ROOT, "tests", "_sample_dxf")
    os.makedirs(out, exist_ok=True)
    bad = make_dxf(os.path.join(out, "sample_defect.dxf"), True)
    good = make_dxf(os.path.join(out, "sample_ok.dxf"), False)

    assert dc.detect_format(bad) == "dxf"
    with open(bad, "rb") as f:
        assert dc.detect_format(f.read()) == "dxf"

    rep_bad = dc.check(bad, truth=TRUTH)
    print("=== DXF 有缺陷样例 ===")
    print("source_format:", rep_bad["source_format"], "summary:", rep_bad["summary"])
    print("missing:", [(m["label"], m["expected_mm"]) for m in rep_bad["missing"]])
    print("mismatch:", [(m["raw"], m["pdf_value_mm"], m["expected_mm"]) for m in rep_bad["mismatch"]])
    assert rep_bad["source_format"] == "dxf"
    assert len(rep_bad["missing"]) == 1
    assert rep_bad["missing"][0]["label"] == "Z 向总高" and rep_bad["missing"][0]["expected_mm"] == 10.0
    assert len(rep_bad["mismatch"]) == 1
    assert rep_bad["mismatch"][0]["pdf_value_mm"] == 32.0 and rep_bad["mismatch"][0]["expected_mm"] == 30.0
    assert rep_bad["summary"]["status"] == "fail"

    rep_good = dc.check(good, truth=TRUTH)
    print("=== DXF 无缺陷样例 ===")
    print("summary:", rep_good["summary"])
    assert len(rep_good["missing"]) == 0 and len(rep_good["mismatch"]) == 0
    assert rep_good["summary"]["status"] == "pass"

    # bytes 上传路径（模拟 multipart）
    with open(bad, "rb") as f:
        rep_bytes = dc.check(f.read(), truth=TRUTH)
    assert rep_bytes["source_format"] == "dxf"
    assert len(rep_bytes["missing"]) == 1 and len(rep_bytes["mismatch"]) == 1

    print("\nALL PASS")


if __name__ == "__main__":
    main()
