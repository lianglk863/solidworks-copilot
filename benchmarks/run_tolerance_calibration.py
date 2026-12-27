# -*- coding: utf-8 -*-
"""真实产品尺寸链校准（V3.16）：用独立参考实现复核 pipeline/tolerance_chain.py。

流程：
  1. 读取 benchmarks/tolerance_chains/*.json（真实产品：粮仓 V3.0、滚筒筛 V2）；
  2. 调 tolerance_chain.check() 得极值法 / 均方根法 / 蒙特卡洛 / 灵敏度；
  3. 用独立参考实现复核（不共用 tolerance_chain 的公式代码）：
     - 极值法：2^n 角点穷举所有组成环上下极限组合，取最大/最小；
     - 均方根法：按工具声明口径 sqrt(Σ(tp+tm)^2) 独立计算；
     - 蒙特卡洛：由各环均匀分布方差 (tp+tm)^2/12 解析求 σ 与均值，与抽样结果比对
       （σ 相对误差 ≤3%，均值偏差 ≤4σ/√N，样本全部落在极值区间内）；
     - 名义闭合环 vs 产品真实设计基准值（design_value）。
  4. 写 calibration_report.json；任何一项不过 → 退出码 2。

用法：
    python benchmarks/run_tolerance_calibration.py [--out calibration_report.json]
"""
import argparse
import json
import math
import os
import sys
from itertools import product

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pipeline import tolerance_chain as tc  # noqa: E402

CHAIN_DIR = os.path.join(HERE, "tolerance_chains")
SIGMA_REL_TOL = 0.03
ROUND_TOL = 1e-6   # 工具输出按 6 位小数取整
MEAN_SIGMA_K = 4.0


def _links(chain):
    return [dict(l) for l in chain["links"]]


def ref_closed_range(links):
    """独立参考（角点穷举）：封闭环最大/最小值。"""
    lo = hi = None
    for corner in product((0, 1), repeat=len(links)):
        v = 0.0
        for l, up in zip(links, corner):
            d = 1 if l["dir"] in (1, "+1", "+", "增环", "inc") else -1
            if d > 0:
                v += l["nominal"] + (l["tol_plus"] if up else -l["tol_minus"])
            else:
                # 减环：环值 = nom + e，e∈[-tol_minus, +tol_plus]；封闭环贡献 -(nom+e)
                v -= l["nominal"] + (l["tol_plus"] if up else -l["tol_minus"])
        lo = v if lo is None else min(lo, v)
        hi = v if hi is None else max(hi, v)
    return lo, hi


def ref_nominal(links):
    v = 0.0
    for l in links:
        d = 1 if l["dir"] in (1, "+1", "+", "增环", "inc") else -1
        v += d * l["nominal"]
    return v


def ref_rss(links):
    return math.sqrt(sum((l["tol_plus"] + l["tol_minus"]) ** 2 for l in links))


def ref_mc_moments(links):
    """各环均匀 U(-tm, +tp) 独立 → 解析均值偏移与 σ。"""
    mean_shift = 0.0
    var = 0.0
    for l in links:
        d = 1 if l["dir"] in (1, "+1", "+", "增环", "inc") else -1
        mean_shift += d * (l["tol_plus"] - l["tol_minus"]) / 2.0
        var += ((l["tol_plus"] + l["tol_minus"]) ** 2) / 12.0
    return mean_shift, math.sqrt(var)


def calibrate_chain(path):
    with open(path, "r", encoding="utf-8") as f:
        chain = json.load(f)
    links = _links(chain)
    r = tc.check(chain)
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    add("check_ok", r.get("ok") is True, {"code": r.get("code"), "status": r.get("status")})
    if not r.get("ok"):
        return {"file": os.path.basename(path), "name": chain.get("name"), "product": chain.get("product"),
                "ok": False, "checks": checks}

    nom_ref = ref_nominal(links)
    lo_ref, hi_ref = ref_closed_range(links)
    rss_ref = ref_rss(links)
    shift_ref, sigma_ref = ref_mc_moments(links)

    add("nominal", abs(r["nominal"] - nom_ref) <= ROUND_TOL,
        {"tool": r["nominal"], "ref": round(nom_ref, 9)})
    add("worst_lower", abs(r["worst"]["lower"] - lo_ref) <= ROUND_TOL,
        {"tool": r["worst"]["lower"], "ref_enum": round(lo_ref, 9)})
    add("worst_upper", abs(r["worst"]["upper"] - hi_ref) <= ROUND_TOL,
        {"tool": r["worst"]["upper"], "ref_enum": round(hi_ref, 9)})
    add("worst_tolerance", abs(r["worst"]["tolerance"] - (hi_ref - lo_ref)) <= ROUND_TOL,
        {"tool": r["worst"]["tolerance"], "ref_enum": round(hi_ref - lo_ref, 9)})
    add("rss_tolerance", abs(r["rss"]["tolerance"] - rss_ref) <= ROUND_TOL,
        {"tool": r["rss"]["tolerance"], "ref": round(rss_ref, 9)})

    mc = r.get("mc") or {}
    add("mc_available", mc.get("available") is True, {"note": mc.get("note")})
    if mc.get("available"):
        rel = abs(mc["sigma"] - sigma_ref) / sigma_ref if sigma_ref > 0 else 0.0
        add("mc_sigma_vs_analytic", rel <= SIGMA_REL_TOL,
            {"tool_sigma": mc["sigma"], "analytic_sigma": round(sigma_ref, 6), "rel_err": round(rel, 5)})
        n = mc["samples"]
        mean_ref = nom_ref + shift_ref
        bound = MEAN_SIGMA_K * sigma_ref / math.sqrt(n) + 1e-9
        dm = abs(mc["mean"] - mean_ref)
        add("mc_mean_vs_analytic", dm <= bound,
            {"tool_mean": mc["mean"], "analytic_mean": round(mean_ref, 6), "diff": round(dm, 6),
             "bound": round(bound, 6)})
        add("mc_within_worst_case", mc["min"] >= lo_ref - ROUND_TOL and mc["max"] <= hi_ref + ROUND_TOL,
            {"mc_min": mc["min"], "mc_max": mc["max"], "worst": [round(lo_ref, 6), round(hi_ref, 6)]})

    design_value = chain.get("design_value")
    if design_value is not None:
        add("design_nominal_match", abs(r["nominal"] - float(design_value)) <= ROUND_TOL,
            {"tool_nominal": r["nominal"], "design_value": design_value, "source": chain.get("source")})

    spec = (mc.get("spec") if mc.get("available") else None) or {}
    if chain.get("requirement"):
        want = chain["requirement"]
        add("spec_bounds_match_requirement",
            abs(spec.get("lower", 1e99) - want["min"]) <= ROUND_TOL and abs(spec.get("upper", 1e99) - want["max"]) <= ROUND_TOL,
            {"spec": [spec.get("lower"), spec.get("upper")], "requirement": [want["min"], want["max"]]})
        add("worst_case_meets_requirement", bool(spec.get("worst_case_pass")),
            {"worst_range": [r["worst"]["lower"], r["worst"]["upper"]],
             "requirement": [want["min"], want["max"]]})

    out = {
        "file": os.path.basename(path),
        "name": chain.get("name"), "product": chain.get("product"),
        "source": chain.get("source"), "tolerance_basis": chain.get("tolerance_basis"),
        "tolerance_is_measured": chain.get("tolerance_is_measured", False),
        "links": len(links),
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
        "result": {
            "nominal": r["nominal"],
            "worst": r["worst"], "rss": r["rss"],
            "mc": {k: mc.get(k) for k in ("samples", "seed", "dist", "mean", "sigma", "min", "max",
                                          "p0_135", "p99_865", "spec")},
            "sensitivity": r["sensitivity"],
            "warnings": r["warnings"],
        },
    }
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "tolerance_chains", "calibration_report.json"))
    a = ap.parse_args(argv)
    files = []
    for f in sorted(os.listdir(CHAIN_DIR)):
        if not f.endswith(".json") or f == "calibration_report.json":
            continue
        with open(os.path.join(CHAIN_DIR, f), "r", encoding="utf-8") as fh:
            if "links" in json.load(fh):          # 只取尺寸链夹具（跳过 capability_report.json 等报告）
                files.append(f)
    rows = [calibrate_chain(os.path.join(CHAIN_DIR, f)) for f in files]
    products = sorted({r["product"] for r in rows if r.get("product")})
    summary = {
        "ok": all(r["ok"] for r in rows),
        "chains": len(rows), "chains_ok": sum(1 for r in rows if r["ok"]),
        "products": products, "products_n": len(products),
        "sigma_rel_tol": SIGMA_REL_TOL,
        "caveat": "公差取值来自标准表（GB/T 1800.2 / GB/T 1804-m / GB/T 3103.1）或工程假设，非实测工艺数据；"
                  "校准验证的是尺寸链算法（极值/RSS/蒙特卡洛）在真实产品链上的正确性，不是过程能力 Cpk 的实测标定",
    }
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "chains": rows}, f, ensure_ascii=False, indent=2)
    for r in rows:
        bad = [c["check"] for c in r["checks"] if not c["ok"]]
        print("%s %-46s links=%d %s" % ("PASS" if r["ok"] else "FAIL", r["file"], r.get("links", 0),
                                       ("失败项：" + ",".join(bad)) if bad else ""))
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
