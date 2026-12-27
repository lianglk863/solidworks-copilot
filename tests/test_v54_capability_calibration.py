# -*- coding: utf-8 -*-
"""V3.17 过程能力（Cpk）标定：实测样本通道 + 每环/装配能力口径 + 4 条真实链能力报告。"""
import json
import math
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import tolerance_chain as tc  # noqa: E402


def test_measured_samples_capability_math():
    samples = [26480.2, 26482.8, 26481.5, 26483.1, 26479.6, 26482.0, 26481.1, 26483.9, 26480.8, 26482.4]
    n = len(samples)
    mean = sum(samples) / n
    sigma = math.sqrt(sum((x - mean) ** 2 for x in samples) / (n - 1))
    chain = {"name": "实测样本链", "links": [
        {"name": "筒身实测", "nominal": 26482, "tol_plus": 8.0, "tol_minus": 8.0, "dir": 1, "samples": samples},
        {"name": "顶帽", "nominal": 200, "tol_plus": 0.5, "tol_minus": 0.5, "dir": 1}],
        "mc": {"samples": 4000, "seed": 7, "dist": "uniform"}}
    r = tc.check(chain)
    assert r["ok"], r.get("detail")
    cap = r["capability"]
    row = cap["links"][0]
    assert row["source"] == "measured" and row["n"] == n
    assert row["mean_mm"] == pytest.approx(mean, abs=1e-6)
    assert row["sigma_mm"] == pytest.approx(sigma, abs=1e-6)
    ref_cpk = min(26482 + 8.0 - mean, mean - (26482 - 8.0)) / (3.0 * sigma)
    assert row["cpk_link"] == pytest.approx(ref_cpk, abs=1e-3)
    # 第二环仍是均匀假设（未实测），必须如实标注
    assert cap["links"][1]["source"] == "assumed_uniform"
    assert cap["links"][1]["cpk_link"] == pytest.approx(math.sqrt(12.0) / 6.0, abs=1e-3)
    assert cap["measured_links"] == ["筒身实测"] and cap["assumed_links"] == ["顶帽"]
    # 装配 σ = sqrt(Σσ²)（方差传播，独立假设）
    s0 = math.sqrt(sigma ** 2 + (1.0 / math.sqrt(12.0)) ** 2)
    assert cap["assembly"]["sigma_mm"] == pytest.approx(s0, abs=1e-6)
    assert cap["assembly"]["mean_mm"] == pytest.approx(26482 + (mean - 26482) + 200, abs=1e-6)
    # 实测样本的蒙特卡洛必须只从样本取值（有放回重抽样），不会出现样本外数值
    assert r["mc"]["available"]
    assert r["mc"]["min"] >= 26482 + 200 + (min(samples) - 26482) - 0.5 - 1e-6
    assert r["mc"]["max"] <= 26482 + 200 + (max(samples) - 26482) + 0.5 + 1e-6
    assert r["mc"]["sigma"] == pytest.approx(s0, rel=0.08)


def test_measured_samples_needs_input_cases():
    base = {"nominal": 100, "tol_plus": 1.0, "tol_minus": 1.0, "dir": 1}
    r = tc.check({"name": "x", "links": [dict(base, name="A", samples=[100.1])],
                  "mc": {"samples": 1000, "seed": 1}})
    assert r["ok"] is False and r["status"] == "needs_input" and any("samples" in m for m in r["missing"])
    r = tc.check({"name": "x", "links": [dict(base, name="A", samples=[100.1, 100.1, 100.1])],
                  "mc": {"samples": 1000, "seed": 1}})
    assert r["ok"] is False and r["status"] == "needs_input" and any("方差为 0" in m for m in r["missing"])
    r = tc.check({"name": "x", "links": [dict(base, name="A", dist="measured")],
                  "mc": {"samples": 1000, "seed": 1}})
    assert r["ok"] is False and r["status"] == "needs_input" and any("未给 samples" in m for m in r["missing"])
    # process.samples 写法等价
    r = tc.check({"name": "x", "links": [dict(base, name="A", process={"samples": [100.1, 99.9, 100.0, 100.2]})],
                  "mc": {"samples": 1000, "seed": 1}})
    assert r["ok"] is True and r["capability"]["links"][0]["source"] == "measured"


def test_capability_calibration_on_real_chains(tmp_path):
    out = tmp_path / "cap.json"
    p = subprocess.run([sys.executable, os.path.join(ROOT, "benchmarks", "run_capability_calibration.py"),
                        "--out", str(out)], capture_output=True, text=True, cwd=ROOT)
    assert p.returncode == 0, p.stdout + p.stderr
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["all_ok"] is True and len(rep["chains"]) == 4
    by = {c["id"]: c for c in rep["chains"]}
    # 独立复核全部通过
    for c in rep["chains"]:
        assert c["ok"] is True and all(x["ok"] for x in c["checks"]), c["id"]
    # 粮仓总高：σ=4.74763（各环均匀假设 σ=T/√12 的方差传播）
    assert by["liangcang_v30_total_height"]["capability"]["assembly"]["sigma_mm"] == pytest.approx(4.74763, abs=1e-4)
    # M16 穿孔：Cpk≈0.796（按均匀假设口径，不是实测能力）；DPMO 有值
    bolt = by["liangcang_v30_bolt_clearance"]["capability"]["assembly"]
    assert bolt["cpk"] == pytest.approx(0.796, abs=1e-3)
    assert bolt["dpmo_est"] > 0 and bolt["yield_est_pct"] < 100.0
    # 滚筒筛排料净空：Cpk≈7.50（极宽裕），σ=1.24365
    dis = by["drum_screen_v2_discharge_clearance"]["capability"]
    assert dis["assembly"]["cpk"] == pytest.approx(7.5048, abs=1e-2)
    assert dis["assembly"]["sigma_mm"] == pytest.approx(1.24365, abs=1e-4)
    assert dis["sigma_budget"]["cpk_1.33"] == pytest.approx(60.0 / 6.0 / 1.33, abs=1e-6)
    # 所有环在未给样本时都标为假设（不冒充实测）
    for c in rep["chains"]:
        assert c["capability"]["measured_links"] == []
    # 筒身 ±8 假设：如实 awaiting，且 what-if 单调
    sc = rep["silo_shell_channel"]
    assert sc["status"] == "awaiting_measured_samples" and sc["measured_replaced"] is None
    rows = sc["what_if"]
    assert rows[0]["scenario"] == "uniform(present)" and rows[0]["shell_sigma_mm"] == pytest.approx(16.0 / math.sqrt(12.0), abs=1e-6)
    sigs = [x["shell_sigma_mm"] for x in rows[1:]]
    assert sigs[0] > sigs[1] > sigs[2]                     # Cpk 1.0 → 1.33 → 1.67 所需 σ 递减
    assert rows[1]["assembly_rss_sigma_mm"] < rows[0]["assembly_rss_sigma_mm"]
    # 落库报告与现跑一致
    committed = json.loads(open(os.path.join(ROOT, "benchmarks", "tolerance_chains", "capability_report.json"),
                                encoding="utf-8").read())
    assert committed["all_ok"] == rep["all_ok"] and [c["id"] for c in committed["chains"]] == [c["id"] for c in rep["chains"]]
    for a, b in zip(committed["chains"], rep["chains"]):
        assert a["capability"]["assembly"] == b["capability"]["assembly"]
