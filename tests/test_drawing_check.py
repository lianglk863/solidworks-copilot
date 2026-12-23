# -*- coding: utf-8 -*-
"""T1 单测：合成工程图 PDF（漏标 1 处、错标 1 处），验证准确定位。

不依赖 SolidWorks，纯 Python 可跑：python tests/test_drawing_check.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from reportlab.pdfgen import canvas  # noqa: E402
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


def make_pdf(path, with_defect=True):
    c = canvas.Canvas(path)
    c.setFont("Helvetica", 11)
    if with_defect:
        # 50 正确、Ø16 正确、32 是把 30 错标成 32；10（Z 向总高）刻意漏标
        lines = [
            "MAIN VIEW  scale 1:1",
            "50 +/-0.1",
            "DIA 16",
            "32",
            "Ra 3.2",
            "TITLE BLOCK",
            "Drawing No: ZJ-001   Name: Bracket   Material: 45",
            "Scale: 1:1   Designer: Li   Checker: Wang",
        ]
    else:
        lines = [
            "MAIN VIEW  scale 1:1",
            "50 +/-0.1",
            "30 +/-0.1",
            "10",
            "DIA 16",
            "Ra 3.2",
            "TITLE BLOCK",
            "Drawing No: ZJ-001   Name: Bracket   Material: 45",
            "Scale: 1:1   Designer: Li   Checker: Wang",
        ]
    y = 780
    for s in lines:
        c.drawString(50, y, s)
        y -= 20
    c.showPage()
    c.save()
    return path


def main():
    out = os.path.join(ROOT, "tests", "_sample_pdf")
    os.makedirs(out, exist_ok=True)
    bad = make_pdf(os.path.join(out, "sample_defect.pdf"), True)
    good = make_pdf(os.path.join(out, "sample_ok.pdf"), False)

    rep_bad = dc.check(bad, truth=TRUTH)
    print("=== 有缺陷样例 ===")
    print("summary:", rep_bad["summary"])
    print("missing:", [(m["label"], m["expected_mm"]) for m in rep_bad["missing"]])
    print("mismatch:", [(m["raw"], m["pdf_value_mm"], m["expected_mm"], m["page"]) for m in rep_bad["mismatch"]])
    assert len(rep_bad["missing"]) == 1, "应检出 1 处漏标"
    assert rep_bad["missing"][0]["label"] == "Z 向总高" and rep_bad["missing"][0]["expected_mm"] == 10.0
    assert len(rep_bad["mismatch"]) == 1, "应检出 1 处错标"
    assert rep_bad["mismatch"][0]["pdf_value_mm"] == 32.0 and rep_bad["mismatch"][0]["expected_mm"] == 30.0
    assert rep_bad["mismatch"][0]["page"] == 1
    assert rep_bad["summary"]["status"] == "fail"

    rep_good = dc.check(good, truth=TRUTH)
    print("=== 无缺陷样例 ===")
    print("summary:", rep_good["summary"])
    assert len(rep_good["missing"]) == 0 and len(rep_good["mismatch"]) == 0
    assert rep_good["summary"]["status"] == "pass"

    # 真实 SolidWorks 2023 GB A4 工程图 PDF 校准（标题栏/图框噪声必须过滤）
    real_pdf = os.path.join(out, "real_gb_drawing.pdf")
    real_truth = os.path.join(out, "real_gb_truth.json")
    if os.path.isfile(real_pdf) and os.path.isfile(real_truth):
        rep_real = dc.check(real_pdf, truth=real_truth)
        print("=== 真实国标 PDF ===")
        print("dims kept:", [(d["value"], d["raw"]) for d in rep_real["dimensions"]])
        print("summary:", rep_real["summary"])
        print("missing:", [(m["label"], m["expected_mm"]) for m in rep_real["missing"]])
        print("mismatch:", [m["raw"] for m in rep_real["mismatch"]])
        vals = sorted(d["value"] for d in rep_real["dimensions"])
        assert vals == [30.0, 50.0], "真实国标 PDF 应只保留视图区尺寸 30/50，过滤标题栏噪声"
        assert len(rep_real["mismatch"]) == 0, "标题栏数字 11 不得被误判为错标"
        assert len(rep_real["missing"]) == 1 and rep_real["missing"][0]["label"] == "Z 向总高"
        print("真实国标 PDF 校准 PASS")

    with open(os.path.join(out, "report_defect.json"), "w", encoding="utf-8") as f:
        json.dump(rep_bad, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "report_defect.md"), "w", encoding="utf-8") as f:
        f.write(rep_bad["report_md"])
    print("\nALL PASS")


if __name__ == "__main__":
    main()
