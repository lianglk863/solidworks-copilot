# -*- coding: utf-8 -*-
"""V3.17 过程能力（Cpk）标定：对 4 条真实产品尺寸链做能力口径核算 + 「筒身 ±8 假设 → 实测样本」替换通道验证。

用法：
    python benchmarks/run_capability_calibration.py [--out benchmarks/tolerance_chains/capability_report.json]

做三件事（全部离线、确定性）：
1. 对每条链跑 pipeline.tolerance_chain.check，输出每环 σ/Cpk（区分：实测样本 / 声明 Cpk / 均匀假设）
   与装配能力（均值漂移传播、σ 方差传播、正态近似良率/DPMO、σ 预算）；用独立解析公式复核装配 σ 与每环 Cpk。
2. 筒身 ±8.0 mm 假设（粮仓总高链中方差占 94.6% 的一环）：
   - 读 `process_data/silo_shell_height_samples.csv`（列 height_mm，实测筒身板高，≥30 个样本）→ 有则用样本替换假设重算；
   - 没有实测样本时不编造数据：报告 awaiting_measured_samples，并给出「若过程能力达到 Cpk=1.0/1.33/1.67」的 what-if 情景。
3. 结果写 JSON；任何独立复核不一致 → 退出码 2。
"""
import argparse
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pipeline import tolerance_chain as tc  # noqa: E402

CHAINS = [
    ("liangcang_v30_total_height", "liangcang_v30_total_height.json"),
    ("liangcang_v30_bolt_clearance", "liangcang_v30_bolt_clearance.json"),
    ("drum_screen_v2_center_height", "drum_screen_v2_center_height.json"),
    ("drum_screen_v2_discharge_clearance", "drum_screen_v2_discharge_clearance.json"),
]
SAMPLES_CSV = os.path.join(HERE, "tolerance_chains", "process_data", "silo_shell_height_samples.csv")
SILO_SHELL_LINK = "波纹筒身板高 26482"   # 前缀匹配（全名带 z 标高区间）
MIN_SAMPLES = 30


def _load(name):
    with open(os.path.join(HERE, "tolerance_chains", name), "r", encoding="utf-8") as f:
        return json.load(f)


def _independent_check(chain, res):
    """独立解析复核：装配 σ = sqrt(Σσ_i²)、每环 Cpk = min(USL−μ, μ−LSL)/(3σ)、装配 Cpk / 良率。"""
    checks = []
    links = res["links"]
    cap = res["capability"]
    sig = []
    for l, row in zip(links, cap["links"]):
        s = l["sigma"]
        sig.append(s)
        usl, lsl = l["nominal"] + l["tol_plus"], l["nominal"] - l["tol_minus"]
        if l["dist"] == "measured":
            mu = sum(l["samples"]) / len(l["samples"])
        else:
            mu = l["nominal"] + (l["tol_plus"] - l["tol_minus"]) / 2.0
        cpk = min(usl - mu, mu - lsl) / (3.0 * s)
        ok = abs(row["sigma_mm"] - s) < 1e-6 and abs(row["cpk_link"] - cpk) < 5e-4
        checks.append({"what": "link:%s" % l["name"], "ok": bool(ok),
                       "ref_sigma": round(s, 8), "ref_cpk": round(cpk, 4)})
    s0 = math.sqrt(sum(x * x for x in sig))
    a = cap["assembly"]
    ok = abs(a["sigma_mm"] - s0) < 1e-6
    checks.append({"what": "assembly_sigma", "ok": bool(ok), "ref": round(s0, 8), "tool": a["sigma_mm"]})
    if res.get("mc", {}).get("spec") and a.get("cpk") is not None:
        lo, hi = res["mc"]["spec"]["lower"], res["mc"]["spec"]["upper"]
        cpk0 = min(hi - a["mean_mm"], a["mean_mm"] - lo) / (3.0 * s0)
        z1, z2 = (lo - a["mean_mm"]) / s0, (hi - a["mean_mm"]) / s0
        y = 0.5 * (math.erf(z2 / math.sqrt(2.0)) - math.erf(z1 / math.sqrt(2.0)))
        ok = abs(a["cpk"] - cpk0) < 5e-4 and abs(a["yield_est_pct"] - 100.0 * y) < 1e-3
        checks.append({"what": "assembly_cpk_yield", "ok": bool(ok), "ref_cpk": round(cpk0, 4),
                       "ref_yield_pct": round(100.0 * y, 5)})
    return checks


def _load_shell_samples(path):
    if not os.path.isfile(path):
        return None, None
    vals = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw = (row.get("height_mm") or "").strip()
            if not raw:
                continue
            try:
                vals.append(float(raw))
            except ValueError:
                return None, "height_mm 含非数值：%r" % raw
    if len(vals) < MIN_SAMPLES:
        return None, "样本数 %d < %d，不足" % (len(vals), MIN_SAMPLES)
    return vals, None


def _silo_shell_channel():
    """筒身 ±8 mm 假设 → 实测样本通道。返回 (status, detail, scenario_rows, replaced_result|None)。"""
    base = _load("liangcang_v30_total_height.json")
    idx = [i for i, l in enumerate(base["links"]) if l["name"].startswith(SILO_SHELL_LINK)]
    if len(idx) != 1:
        raise SystemExit("粮仓总高链中找不到唯一的筒身环：%s" % SILO_SHELL_LINK)
    i = idx[0]
    link = base["links"][i]
    link_name = link["name"]
    nominal = float(link["nominal"])

    # 1) 实测样本（有才用，没有不编）
    vals, err = _load_shell_samples(SAMPLES_CSV)
    status = "awaiting_measured_samples"
    detail = "未找到 %s（或样本不足）：筒身 ±8.0 mm 仍是工程假设，不是实测工艺能力；不得当作过程能力对外引用" % (
        os.path.relpath(SAMPLES_CSV, ROOT).replace("\\", "/"))
    replaced = None
    if vals is not None:
        n = len(vals)
        mean = sum(vals) / n
        sigma = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1))
        ch = json.loads(json.dumps(base))
        lk = ch["links"][i]
        # 公差带 ±8 保留作对比口径；能力（均值/σ/Cpk）改由实测样本直接算出（dist=measured）
        lk["samples"] = vals
        lk["basis"] = "实测样本 n=%d（%s）" % (n, os.path.relpath(SAMPLES_CSV, ROOT).replace("\\", "/"))
        res = tc.check(ch)
        if not res.get("ok"):
            status = "measured_samples_invalid"
            detail = "实测样本已读取但校验未过：%s" % res.get("detail")
            return status, detail, [base], None
        replaced = {"n": n, "mean_mm": round(mean, 6), "sigma_mm": round(sigma, 6),
                    "bias_mm": round(mean - nominal, 6), "ok": bool(res.get("ok")),
                    "assembly_sigma_mm": res.get("capability", {}).get("assembly", {}).get("sigma_mm")}
        status = "measured_samples_applied"
        detail = "已用实测样本替换筒身 ±8 假设（n=%d，均值 %.4f，σ=%.4f）" % (n, mean, sigma)

    # 2) what-if：若筒身过程能力达到 Cpk = 1.0 / 1.33 / 1.67（在 ±8 公差带内）
    scen = []
    T = float(link["tol_plus"]) + float(link["tol_minus"])
    for label, cpk in (("uniform(present)", None), ("cpk_1.0", 1.0), ("cpk_1.33", 1.33), ("cpk_1.67", 1.67)):
        ch = json.loads(json.dumps(base))
        lk = ch["links"][i]
        lk.pop("samples", None)
        lk.pop("process", None)
        if cpk is None:
            lk["dist"] = "uniform"
        else:
            lk["dist"] = "normal"
            lk["cpk"] = cpk
        res = tc.check(ch)
        row = res["capability"]["links"][i]
        scen.append({"scenario": label, "cpk_declared": cpk,
                     "shell_sigma_mm": row["sigma_mm"], "shell_variance_pct": next(
                         s["variance_pct"] for s in res["sensitivity"] if s["name"] == link_name),
                     "assembly_rss_sigma_mm": res["capability"]["assembly"]["sigma_mm"],
                     "rss_tolerance_mm": res["rss"]["tolerance"]})
    return status, detail, scen, replaced


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "tolerance_chains", "capability_report.json"))
    a = ap.parse_args(argv)
    out = {"schema": "tolerance-capability/1", "chains": [], "all_ok": True}
    for cid, fname in CHAINS:
        ch = _load(fname)
        res = tc.check(ch)
        if not res.get("ok"):
            out["all_ok"] = False
            out["chains"].append({"id": cid, "ok": False, "detail": res.get("detail")})
            continue
        checks = _independent_check(ch, res)
        ok = all(c["ok"] for c in checks)
        out["all_ok"] = out["all_ok"] and ok
        out["chains"].append({
            "id": cid, "ok": ok, "nominal": res["nominal"],
            "rss_tolerance": res["rss"]["tolerance"],
            "worst_tolerance": res["worst"]["tolerance"],
            "capability": res["capability"],
            "checks": checks,
            "note": ch.get("note"),
        })
    st, detail, scen, replaced = _silo_shell_channel()
    out["silo_shell_channel"] = {"status": st, "detail": detail, "what_if": scen, "measured_replaced": replaced,
                                 "template_csv": "process_data/silo_shell_height_samples.template.csv"}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("chains:", len(out["chains"]), "all_ok:", out["all_ok"], "silo_shell_channel:", st)
    for c in out["chains"]:
        if c.get("capability"):
            a_ = c["capability"]["assembly"]
            print("  %-38s nominal=%-10g sigma=%-10g cpk=%s yield=%s%% checks_ok=%s" % (
                c["id"], c["nominal"], a_["sigma_mm"], a_.get("cpk"), a_.get("yield_est_pct"), c["ok"]))
    for r in scen:
        print("  what-if %-16s sigma_shell=%-8g var%%=%-6g rss_total=%-10g" % (
            r["scenario"], r["shell_sigma_mm"], r["shell_variance_pct"], r["assembly_rss_sigma_mm"]))
    print("->", a.out)
    sys.exit(0 if out["all_ok"] else 2)


if __name__ == "__main__":
    main()
