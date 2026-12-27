# -*- coding: utf-8 -*-
"""V3.16 尺寸链真实产品校准：粮仓 V3.0（2 链）+ 滚筒筛 V2（2 链）共 2 个真实产品 4 条链。

用独立参考实现（角点穷举 / 解析 σ / 解析均值）复核 tolerance_chain.check 的极值法、RSS、蒙特卡洛，
并核对闭合环公称值等于产品真实设计基准。公差取值来源为标准表或报告声明的工程假设（非实测工艺数据）。
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "benchmarks", "run_tolerance_calibration.py")
FIX = os.path.join(ROOT, "benchmarks", "tolerance_chains")
REPORT = os.path.join(FIX, "calibration_report.json")


def _load(name):
    with open(os.path.join(FIX, name), "r", encoding="utf-8") as f:
        return json.load(f)


def test_calibration_script_passes_on_two_real_products(tmp_path):
    out = str(tmp_path / "cal.json")
    p = subprocess.run([sys.executable, SCRIPT, "--out", out], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    d = json.load(open(out, "r", encoding="utf-8"))
    s = d["summary"]
    assert s["ok"] is True and s["chains"] == 4 and s["chains_ok"] == 4
    assert s["products_n"] >= 2
    assert any("粮仓" in x for x in s["products"]) and any("滚筒筛" in x for x in s["products"])
    # 落库的 report 与现场重跑一致（夹具未漂移）
    assert json.load(open(REPORT, "r", encoding="utf-8"))["summary"] == s
    for r in d["chains"]:
        names = {c["check"] for c in r["checks"]}
        assert {"nominal", "worst_lower", "worst_upper", "rss_tolerance", "mc_sigma_vs_analytic",
                "mc_mean_vs_analytic", "mc_within_worst_case", "design_nominal_match"} <= names
        assert all(c["ok"] for c in r["checks"]), (r["file"], [c for c in r["checks"] if not c["ok"]])


def test_liangcang_height_chain_real_numbers():
    src = _load("liangcang_v30_total_height.json")
    assert len(src["links"]) == 11
    assert sum(l["nominal"] for l in src["links"]) == 30000          # 与交付主参数 H30000 逐项吻合
    r = json.load(open(REPORT, "r", encoding="utf-8"))
    row = next(x for x in r["chains"] if x["file"] == "liangcang_v30_total_height.json")
    assert row["ok"] and row["result"]["nominal"] == 30000
    # 极值：ES=+12.6 / EI=−12.6（公差带 25.2 mm）
    assert row["result"]["worst"]["es"] == 12.6 and row["result"]["worst"]["ei"] == -12.6
    assert row["result"]["worst"]["tolerance"] == 25.2
    assert row["result"]["worst"]["lower"] == 29987.4 and row["result"]["worst"]["upper"] == 30012.6
    assert abs(row["result"]["rss"]["tolerance"] - 16.446276) < 1e-4
    mc = row["result"]["mc"]
    assert mc["samples"] == 20000 and mc["seed"] == 20261227
    assert 29987.4 <= mc["min"] <= mc["max"] <= 30012.6


def test_liangcang_bolt_clearance_gb1800_chain():
    r = json.load(open(REPORT, "r", encoding="utf-8"))
    row = next(x for x in r["chains"] if x["file"] == "liangcang_v30_bolt_clearance.json")
    assert row["ok"]
    res = row["result"]
    # φ18 H14 (+0.43/0) − M16 h13 (0/−0.27)：间隙 2.00~2.70 mm
    assert res["nominal"] == 2.0
    assert res["worst"]["lower"] == 2.0 and res["worst"]["upper"] == 2.7
    assert abs(res["rss"]["tolerance"] - 0.50774) < 1e-5
    assert abs(res["mc"]["sigma"] - 0.146572) < 0.0044
    sp = res["mc"]["spec"]
    assert sp["lower"] == 1.0 and sp["upper"] == 2.7 and sp["out_of_spec_samples"] == 0
    assert sp["worst_case_pass"] is True and 0.7 < sp["cpk"] < 0.9


def test_drum_screen_center_height_and_clearance_chains():
    r = json.load(open(REPORT, "r", encoding="utf-8"))
    c = next(x for x in r["chains"] if x["file"] == "drum_screen_v2_center_height.json")
    assert c["ok"] and c["result"]["nominal"] == 930.0              # 430 + 500 = V2 修正后中心高
    assert c["result"]["worst"]["lower"] == 928.4 and c["result"]["worst"]["upper"] == 931.6

    d = next(x for x in r["chains"] if x["file"] == "drum_screen_v2_discharge_clearance.json")
    assert d["ok"] and d["result"]["nominal"] == 48.0               # 930 − 452 − 430 = 48 mm 排料净空
    assert d["result"]["worst"]["lower"] == 45.2 and d["result"]["worst"]["upper"] == 50.8
    # 极值下限 45.2 mm 仍 ≥ 验收判据 20 mm → 任何公差组合下排料净空恒成立
    assert d["result"]["mc"]["spec"]["worst_case_pass"] is True
    assert d["result"]["mc"]["spec"]["out_of_spec_samples"] == 0
