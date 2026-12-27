# -*- coding: utf-8 -*-
"""尺寸链 / 公差累积计算（V3.1，确定性数学）。

借鉴 almightyshui/Mechanical-AI-Skill 的「公差链/GD&T 规则」与 OmniGB 的尺寸链校验：
- 封闭环（目标环）公称值 = Σ 增环 − Σ 减环；
- 极值法（完全互换）：ES0 = Σ增环 ES − Σ减环 EI，EI0 = Σ增环 EI − Σ减环 ES，T0 = ES0 − EI0；
- 均方根法（RSS，统计公差）：T0 = sqrt(Σ Ti²)，按 ±3σ、各组成环对称独立分布假设；
- 输出各环贡献比（Ti / ΣTi），并给出异常校验（缺字段/非数/负公差/公称≤0）；
- 只算不猜：缺信息返回 needs_input 列出缺什么，绝不补默认值。
- V3.2（借鉴 RamunasSab/cad-design-review stackup.py，MIT）：蒙特卡洛抽样 + 灵敏度排序
  （方差贡献 % / 最坏情况贡献 % / 与结果的相关系数）。
  * 默认每环均匀分布 U(-tol_minus, +tol_plus)（无过程数据时的保守假设），固定 seed 可复现；
  * 某环要按正态分布须显式给 `"dist": "normal", "cpk": 1.33`（sigma = 半公差 / (3·Cpk)），
    不给 Cpk 一律 needs_input，不拿 1.33 当默认能力；
  * 可选 `"spec": {nominal, tol_plus, tol_minus}` 或 `"requirement": {min, max}` 作为合格区间，
    给出蒙特卡洛超差比例与装配 Cpk（建模值，不是实测能力）。

用法：
    python pipeline/tolerance_chain.py chain.json
输入 chain（dict）：
    {"name": "轴孔配合",
     "links": [{"name": "A", "nominal": 120, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
               {"name": "B", "nominal": 10,  "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}],
     "method": "both"}
dir：+1 增环 / -1 减环（也接受 "+"/"-"/"增环"/"减环"）。
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_DIR_MAP = {1: 1, "+1": 1, "+": 1, "增环": 1, "inc": 1, -1: -1, "-1": -1, "-": -1, "减环": -1, "dec": -1}
DEFAULT_MC_SAMPLES = 20000
MAX_MC_SAMPLES = 1000000
DEFAULT_MC_SEED = 20261226


def _num(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
        return v if v == v and abs(v) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _dir(x):
    if isinstance(x, str):
        return _DIR_MAP.get(x.strip().lower()) or _DIR_MAP.get(x.strip())
    return _DIR_MAP.get(x)


def _process_samples(l):
    """取某环的实测样本（V3.17）：link.samples 或 link.process.samples（mm 绝对尺寸，≥2 个数值）。"""
    proc = l.get("process") if isinstance(l.get("process"), dict) else {}
    raw = l.get("samples", proc.get("samples"))
    if raw is None:
        return None, None
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None, "%s.samples（实测样本须为 ≥2 个数值的数组，单位 mm 绝对尺寸）" % l["name"]
    vals = []
    for x in raw:
        v = _num(x)
        if v is None:
            return None, "%s.samples（含非数值项）" % l["name"]
        vals.append(v)
    return vals, None


def _mc_setup(chain, links):
    """校验蒙特卡洛配置并给每环补 dist/cpk/sigma。返回 (cfg, missing)。

    V3.17：每环可给实测样本 samples=[..]（或 process={"samples":[..]}）→ dist="measured"，
    均值/样本标准差（ddof=1）由样本直接算出，蒙特卡洛从样本经验分布有放回抽样；
    不再允许给它再套 uniform/normal 假设；样本方差为 0 → needs_input（无法标定能力）。
    """
    mcfg = chain.get("mc") if isinstance(chain.get("mc"), dict) else {}
    norm = {"均匀": "uniform", "正态": "normal", "实测": "measured", "measured": "measured"}
    default_dist = str(mcfg.get("dist") or chain.get("dist") or "uniform").strip().lower()
    default_dist = norm.get(default_dist, default_dist)
    if default_dist not in ("uniform", "normal", "measured"):
        return None, ["dist（只支持 uniform / normal / measured）"]
    missing = []
    samples = mcfg.get("samples", chain.get("samples", DEFAULT_MC_SAMPLES))
    seed = mcfg.get("seed", chain.get("seed", DEFAULT_MC_SEED))
    if isinstance(samples, bool) or not isinstance(samples, int) or not 1 <= samples <= MAX_MC_SAMPLES:
        missing.append("samples（1–%d 的整数）" % MAX_MC_SAMPLES)
    if isinstance(seed, bool) or not isinstance(seed, int):
        missing.append("seed（整数）")
    for l in links:
        vals, err = _process_samples(l)
        if err:
            missing.append(err)
            continue
        if vals is not None:
            n = len(vals)
            mean = sum(vals) / n
            var = sum((x - mean) ** 2 for x in vals) / (n - 1)
            sd = math.sqrt(max(var, 0.0))
            if sd <= 1e-12:
                missing.append("%s.samples（实测样本方差为 0，无法标定过程能力）" % l["name"])
                continue
            l["dist"] = "measured"
            l["measured"] = {"n": n, "mean": round(mean, 8), "sigma": round(sd, 8)}
            l["sigma"] = round(sd, 8)
            l.pop("cpk", None)
            continue
        dist = str(l.get("dist") or default_dist).strip().lower()
        dist = norm.get(dist, dist)
        tol_total = l["tol_plus"] + l["tol_minus"]
        if dist == "measured":
            missing.append("%s.dist=measured 但未给 samples（实测样本）" % l["name"])
            continue
        if dist not in ("uniform", "normal"):
            missing.append("%s.dist（只支持 uniform / normal / measured）" % l["name"])
            continue
        l["dist"] = dist
        if dist == "normal":
            cpk = _num(l.get("cpk", mcfg.get("cpk", chain.get("cpk"))))
            if cpk is None or cpk <= 0:
                missing.append("%s.cpk（normal 分布必须给 Cpk > 0，不设默认值）" % l["name"])
                continue
            l["cpk"] = cpk
            l["sigma"] = round(tol_total / (6.0 * cpk), 8)     # 半公差 / (3·Cpk)
        else:
            l.pop("cpk", None)
            l["sigma"] = round(tol_total / math.sqrt(12.0), 8)  # U(-EI, +ES) 标准差
    sp = None
    req, spec = chain.get("requirement"), chain.get("spec")
    if isinstance(req, dict) and req:
        lo, hi = _num(req.get("min")), _num(req.get("max"))
        if lo is None or hi is None or lo > hi:
            missing.append("requirement（min ≤ max，均为数值）")
        else:
            sp = {"lower": lo, "upper": hi, "source": "requirement"}
    elif isinstance(spec, dict) and spec:
        nom, tp, tm = _num(spec.get("nominal")), _num(spec.get("tol_plus")), _num(spec.get("tol_minus"))
        if None in (nom, tp, tm) or tp < 0 or tm < 0:
            missing.append("spec（nominal 与非负的 tol_plus / tol_minus）")
        else:
            sp = {"lower": nom - tm, "upper": nom + tp, "source": "spec"}
    return {"samples": samples, "seed": seed, "dist": default_dist, "spec": sp}, missing


def _monte_carlo(links, nominal, cfg):
    """确定性蒙特卡洛抽样（numpy PCG64 固定 seed）。返回均值/σ/分位点/超差率（可选）与相关系数。"""
    try:
        import numpy as np
    except Exception as e:  # pragma: no cover - 依赖缺失时如实说明，极值/RSS 仍有效
        return {"available": False, "note": "未安装 numpy，跳过蒙特卡洛（极值法/RSS 结果仍有效）：%s" % e}
    samples, seed = cfg["samples"], cfg["seed"]
    rng = np.random.default_rng(seed)
    total = np.zeros(samples, dtype=float)
    cols = []
    for l in links:
        if l["dist"] == "measured":
            raw = l.get("samples", (l.get("process") or {}).get("samples"))
            arr = np.asarray([float(v) for v in raw], dtype=float) - l["nominal"]
            x = rng.choice(arr, size=samples, replace=True)
        elif l["dist"] == "normal":
            mid = (l["tol_plus"] - l["tol_minus"]) / 2.0
            x = mid + rng.normal(0.0, l["sigma"], samples)
        else:
            x = rng.uniform(-l["tol_minus"], l["tol_plus"], samples)
        c = l["dir"] * x
        cols.append(c)
        total += c
    vals = nominal + total
    mean, std = float(total.mean()) + nominal, float(total.std(ddof=0))
    p = np.percentile(total, [0.135, 0.5, 99.5, 99.865])
    out = {"available": True, "samples": samples, "seed": seed, "dist": cfg["dist"],
           "mean": round(mean, 6), "sigma": round(std, 6),
           "min": round(float(vals.min()), 6), "max": round(float(vals.max()), 6),
           "p0_135": round(nominal + float(p[0]), 6), "p99_865": round(nominal + float(p[3]), 6),
           "p0_5": round(nominal + float(p[1]), 6), "p99_5": round(nominal + float(p[2]), 6),
           "assumption": "各环独立；默认均匀分布 U(-EI,+ES)；normal 须显式给 cpk（sigma=半公差/(3·Cpk)）；结果为建模抽样，不是实测能力"}
    sp = cfg.get("spec")
    if sp:
        lower, upper = sp["lower"], sp["upper"]
        bad = int(((vals < lower - 1e-12) | (vals > upper + 1e-12)).sum())
        cpk = min((upper - mean) / (3.0 * std), (mean - lower) / (3.0 * std)) if std > 0 else None
        out["spec"] = {"lower": lower, "upper": upper, "source": sp["source"],
                       "out_of_spec_samples": bad, "out_of_spec_pct": round(100.0 * bad / samples, 4),
                       "cpk": round(cpk, 3) if cpk is not None else None}
    tstd = float(total.std())
    out["_corr"] = [round(float(np.corrcoef(c, total)[0, 1]), 3) if float(c.std()) > 0 and tstd > 0 else 0.0
                    for c in cols]
    return out


def check(chain):
    """计算尺寸链。返回 {ok, status, ...}；status ∈ trust 状态词表：ok / needs_input / failed。"""
    if not isinstance(chain, dict) or not isinstance(chain.get("links"), list) or not chain["links"]:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "missing": ["links（至少 1 个组成环）"], "detail": "尺寸链数据为空或缺少 links"}
    missing, bad = [], []
    links = []
    for i, it in enumerate(chain["links"]):
        if not isinstance(it, dict):
            bad.append("第 %d 环不是对象" % (i + 1))
            continue
        nm = str(it.get("name") or "环%d" % (i + 1))
        nom, tp, tm = _num(it.get("nominal")), _num(it.get("tol_plus")), _num(it.get("tol_minus"))
        d = _dir(it.get("dir", 1))
        for key, val in (("nominal", nom), ("tol_plus", tp), ("tol_minus", tm)):
            if val is None:
                missing.append("%s.%s" % (nm, key))
        if d is None:
            missing.append("%s.dir" % nm)
        if None in (nom, tp, tm, d):
            continue
        if tp < 0 or tm < 0:
            bad.append("%s：公差不能为负（上偏差 %g / 下偏差 %g）" % (nm, tp, tm))
            continue
        if nom <= 0:
            bad.append("%s：公称尺寸必须 > 0（当前 %g）" % (nm, nom))
            continue
        rec = {"name": nm, "nominal": nom, "tol_plus": tp, "tol_minus": tm, "dir": d}
        for _k in ("dist", "cpk", "samples", "process"):   # V3.2/V3.17：把分布与实测样本配置带进后续校验
            if it.get(_k) is not None:
                rec[_k] = it[_k]
        links.append(rec)
    if missing:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "missing": missing, "bad": bad, "detail": "缺少或非法字段：" + "、".join(missing[:10])}
    if bad:
        return {"ok": False, "status": "failed", "code": "INVALID_CHAIN",
                "bad": bad, "detail": "尺寸链数据非法：" + "；".join(bad[:5])}
    cfg, mc_missing = _mc_setup(chain, links)
    if mc_missing:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "missing": mc_missing,
                "detail": "蒙特卡洛/合格区间配置不完整：" + "、".join(mc_missing[:10])}

    nominal = sum(l["dir"] * l["nominal"] for l in links)
    es = sum(l["tol_plus"] if l["dir"] == 1 else l["tol_minus"] for l in links)
    ei = sum(-l["tol_minus"] if l["dir"] == 1 else -l["tol_plus"] for l in links)
    t_worst = es - ei
    t_rss = math.sqrt(sum((l["tol_plus"] + l["tol_minus"]) ** 2 for l in links))
    sum_t = sum(l["tol_plus"] + l["tol_minus"] for l in links) or 1.0
    for l in links:
        l["tol_total"] = l["tol_plus"] + l["tol_minus"]
        l["contrib_pct"] = round(100.0 * l["tol_total"] / sum_t, 1)

    # V3.2 蒙特卡洛 + 灵敏度（方差贡献 / 最坏情况贡献 / 相关系数）
    sigma_sq = sum(l["sigma"] ** 2 for l in links) or 1.0
    tol_sum = sum(l["tol_total"] for l in links) or 1.0
    mc = _monte_carlo(links, nominal, cfg)
    corr = mc.pop("_corr", None)
    sensitivity = []
    for i, l in enumerate(links):
        row = {"name": l["name"], "dir": l["dir"], "tol_total": round(l["tol_total"], 6),
               "sigma": round(l["sigma"], 6),
               "variance_pct": round(100.0 * l["sigma"] ** 2 / sigma_sq, 1),
               "worst_case_pct": round(100.0 * l["tol_total"] / tol_sum, 1)}
        if corr is not None:
            row["corr"] = corr[i]
        sensitivity.append(row)
    sensitivity.sort(key=lambda r: (-r["variance_pct"], r["name"]))
    if cfg.get("spec") and mc.get("available"):
        sp = mc["spec"]
        sp["worst_case_pass"] = bool(nominal + ei >= sp["lower"] - 1e-9 and nominal + es <= sp["upper"] + 1e-9)

    # V3.17 过程能力标定：每环 Cpk（实测样本 / 声明 Cpk / 均匀假设）+ 装配能力（方差传播 + 正态良率）
    cap_rows = []
    src_cn = {"measured": "实测样本", "declared_cpk": "声明Cpk", "assumed_uniform": "均匀假设"}
    for l in links:
        usl, lsl = l["nominal"] + l["tol_plus"], l["nominal"] - l["tol_minus"]
        if l["dist"] == "measured":
            mean, sigma, src = l["measured"]["mean"], l["measured"]["sigma"], "measured"
            n_obs = l["measured"]["n"]
        elif l["dist"] == "normal":
            mean, sigma, src = l["nominal"] + (l["tol_plus"] - l["tol_minus"]) / 2.0, l["sigma"], "declared_cpk"
            n_obs = None
        else:
            mean, sigma, src = l["nominal"] + (l["tol_plus"] - l["tol_minus"]) / 2.0, l["sigma"], "assumed_uniform"
            n_obs = None
        cpk_i = min(usl - mean, mean - lsl) / (3.0 * sigma) if sigma > 0 else None
        row = {"name": l["name"], "source": src, "source_text": src_cn[src], "mean_mm": round(mean, 6),
               "bias_mm": round(mean - l["nominal"], 6), "sigma_mm": round(sigma, 6),
               "lsl": round(lsl, 6), "usl": round(usl, 6),
               "cpk_link": round(cpk_i, 4) if cpk_i is not None else None}
        if n_obs is not None:
            row["n"] = n_obs
        cap_rows.append(row)
    asm_mean = nominal + sum(l["dir"] * (r["mean_mm"] - l["nominal"]) for l, r in zip(links, cap_rows))
    asm_sigma = math.sqrt(sum(r["sigma_mm"] ** 2 for r in cap_rows))
    cap = {"links": cap_rows,
           "assembly": {"mean_mm": round(asm_mean, 6), "sigma_mm": round(asm_sigma, 6)},
           "measured_links": [r["name"] for r in cap_rows if r["source"] == "measured"],
           "assumed_links": [r["name"] for r in cap_rows if r["source"] != "measured"],
           "basis": "Cpk_link = min(USL−均值, 均值−LSL)/(3σ)；σ 来源：实测样本（ddof=1）/ normal 声明 Cpk（σ=T/(6·Cpk)）/ "
                    "默认均匀假设（σ=T/√12，隐含 Cpk≈0.577，不代表过程能力）"}
    if cfg.get("spec") and asm_sigma > 0:
        lo, hi = cfg["spec"]["lower"], cfg["spec"]["upper"]
        z1, z2 = (lo - asm_mean) / asm_sigma, (hi - asm_mean) / asm_sigma
        y = 0.5 * (math.erf(z2 / math.sqrt(2.0)) - math.erf(z1 / math.sqrt(2.0)))
        cap["assembly"].update({"cpk": round(min(hi - asm_mean, asm_mean - lo) / (3.0 * asm_sigma), 4),
                                "spec_lower": lo, "spec_upper": hi,
                                "yield_est_pct": round(100.0 * y, 5), "dpmo_est": round((1.0 - y) * 1e6, 1),
                                "note": "装配均值含各环均值漂移（按 dir 传播）；良率为正态近似估计，不是实测良率"})
        cap["sigma_budget"] = {"cpk_1.0": round((hi - lo) / 6.0, 6), "cpk_1.33": round((hi - lo) / 6.0 / 1.33, 6),
                               "cpk_1.67": round((hi - lo) / 6.0 / 1.67, 6),
                               "note": "装配均值居中于规格中点时，Cpk≥目标 允许的总 σ 上限 (USL−LSL)/(6·Cpk_target)"}
    mc_note = None
    if mc.get("available"):
        mc_note = "蒙特卡洛：N=%d，seed=%d，默认分布 %s（均匀 U(-EI,+ES) / 正态 sigma=半公差/(3·Cpk)）；固定种子可复现" % (
            mc["samples"], mc["seed"], mc["dist"])
        if mc.get("spec"):
            sp = mc["spec"]
            mc_note += "；合格区间 [%g, %g]（%s）：蒙特卡洛超差 %.4f%%（%d/%d），装配 Cpk=%s（建模值，非实测）" % (
                sp["lower"], sp["upper"], sp["source"], sp["out_of_spec_pct"], sp["out_of_spec_samples"],
                mc["samples"], sp["cpk"])
    else:
        mc_note = mc.get("note") or "蒙特卡洛未执行"

    notes = ["极值法：完全互换，T0 = 各环公差之和（%d 环）" % len(links),
             "均方根法：按 ±3σ、各环对称独立分布假设，T0 = sqrt(ΣTi²)，未乘分布系数，量产后须用实测数据复核",
             mc_note]
    warnings = []
    if mc.get("spec") and not mc["spec"].get("worst_case_pass", True):
        sp = mc["spec"]
        warnings.append("极值法范围 [%g, %g] 超出合格区间 [%g, %g]" % (nominal + ei, nominal + es, sp["lower"], sp["upper"]))
    if len(links) > 1 and sensitivity:
        notes.append("灵敏度第一：%s 方差贡献 %.1f%%（最坏情况 %.1f%%）" % (
            sensitivity[0]["name"], sensitivity[0]["variance_pct"], sensitivity[0]["worst_case_pct"]))
    if nominal <= 0:
        warnings.append("封闭环公称尺寸为 %g ≤ 0，请检查增环/减环方向或公称值" % nominal)
    max_link = max(links, key=lambda l: l["tol_total"])
    if max_link["contrib_pct"] >= 50 and len(links) > 1:
        notes.append("公差贡献最大：%s 占 %.1f%%，收紧它最有效" % (max_link["name"], max_link["contrib_pct"]))
    cap_note = "过程能力：%d 环中实测 %d 环、假设/声明 %d 环；装配 σ=%.6g mm，均值 %.6g mm" % (
        len(cap_rows), len(cap["measured_links"]), len(cap["assumed_links"]), asm_sigma, asm_mean)
    if cap["assembly"].get("cpk") is not None:
        cap_note += "，装配 Cpk=%.3f（正态近似良率 %.4f%%，DPMO≈%s）" % (
            cap["assembly"]["cpk"], cap["assembly"]["yield_est_pct"], cap["assembly"]["dpmo_est"])
    if cap["assumed_links"]:
        cap_note += "；未实测环按假设分布，其 Cpk 仅表示假设口径，不是过程能力"
    notes.append(cap_note)
    return {
        "ok": True, "status": "ok", "name": chain.get("name") or "封闭环",
        "method": chain.get("method") or "both",
        "capability": cap,
        "nominal": round(nominal, 6),
        "worst": {"es": round(es, 6), "ei": round(ei, 6), "tolerance": round(t_worst, 6),
                  "upper": round(nominal + es, 6), "lower": round(nominal + ei, 6)},
        "rss": {"tolerance": round(t_rss, 6), "half": round(t_rss / 2.0, 6),
                "upper": round(nominal + t_rss / 2.0, 6), "lower": round(nominal - t_rss / 2.0, 6),
                "assumption": "±3σ 对称独立分布"},
        "links": links, "mc": mc, "sensitivity": sensitivity,
        "warnings": warnings, "notes": notes,
    }


def position_bonus(geo_tol, actual_size, mmc_size, internal_feature=False):
    """最大实体要求(MMC)位置度奖励公差：奖励量 = |实际尺寸 − MMC 尺寸|（不超尺寸合格时）。"""
    gt, a, m = _num(geo_tol), _num(actual_size), _num(mmc_size)
    if None in (gt, a, m) or gt < 0:
        return {"ok": False, "status": "needs_input", "detail": "需要 geo_tol / actual_size / mmc_size 三个数值"}
    if internal_feature:   # 孔：MMC = 最小孔径，实际 ≥ MMC 才合格
        if a < m - 1e-9:
            return {"ok": False, "status": "failed", "detail": "孔实际尺寸 %g < MMC %g（尺寸已不合格）" % (a, m)}
        bonus = a - m
    else:                  # 轴：MMC = 最大轴径，实际 ≤ MMC 才合格
        if a > m + 1e-9:
            return {"ok": False, "status": "failed", "detail": "轴实际尺寸 %g > MMC %g（尺寸已不合格）" % (a, m)}
        bonus = m - a
    return {"ok": True, "status": "ok", "geo_tol": gt, "bonus": round(bonus, 6),
            "total_tol": round(gt + bonus, 6),
            "detail": "位置度奖励公差 %g，总允许位置度 %g" % (bonus, gt + bonus)}


def render_text(r):
    if not r.get("ok"):
        return "尺寸链计算未完成（%s）：%s" % (r.get("status"), r.get("detail") or "")
    w, rs = r["worst"], r["rss"]
    lines = ["尺寸链「%s」：封闭环公称 %g" % (r["name"], r["nominal"]),
             "- 极值法：ES=%+g EI=%+g → 公差 %g，范围 [%g, %g]" % (w["es"], w["ei"], w["tolerance"], w["lower"], w["upper"]),
             "- 均方根法（±3σ 假设）：T0=%g，范围 [%g, %g]" % (rs["tolerance"], rs["lower"], rs["upper"]),
             "- 各环贡献：" + "；".join("%s(%s) T=%g 占 %.1f%%" % (
                 l["name"], "增" if l["dir"] == 1 else "减", l["tol_total"], l["contrib_pct"]) for l in r["links"])]
    mc = r.get("mc") or {}
    if mc.get("available"):
        lines.append("- 蒙特卡洛（N=%d，seed=%d，默认 %s）：均值 %g，σ %g，P0.135~P99.865 [%g, %g]，抽样范围 [%g, %g]" % (
            mc["samples"], mc["seed"], mc["dist"], mc["mean"], mc["sigma"],
            mc["p0_135"], mc["p99_865"], mc["min"], mc["max"]))
        sp = mc.get("spec")
        if sp:
            lines.append("- 合格区间 [%g, %g]（%s）：蒙特卡洛超差 %.4f%%（%d/%d），装配 Cpk=%s（建模值）；极值法%s" % (
                sp["lower"], sp["upper"], sp["source"], sp["out_of_spec_pct"], sp["out_of_spec_samples"],
                mc["samples"], sp["cpk"], "在区间内" if sp.get("worst_case_pass") else "超出区间"))
    elif mc:
        lines.append("- 蒙特卡洛未执行：%s" % mc.get("note"))
    sens = r.get("sensitivity") or []
    if sens:
        lines.append("- 灵敏度排序（方差贡献 / 最坏情况贡献）：" + "；".join(
            "%s %.1f%% / %.1f%%%s" % (x["name"], x["variance_pct"], x["worst_case_pct"],
                                      (" 相关 %.2f" % x["corr"]) if "corr" in x else "") for x in sens))
    cap = r.get("capability") or {}
    if cap.get("links"):
        lines.append("- 过程能力（每环 Cpk，来源）：" + "；".join(
            "%s σ=%g Cpk=%s（%s）" % (x["name"], x["sigma_mm"], x["cpk_link"], x["source_text"]) for x in cap["links"]))
        a = cap.get("assembly") or {}
        lines.append("- 装配能力：均值 %g，σ %g%s" % (
            a.get("mean_mm"), a.get("sigma_mm"),
            "，Cpk=%s，正态近似良率 %s%%，DPMO≈%s" % (a.get("cpk"), a.get("yield_est_pct"), a.get("dpmo_est"))
            if a.get("cpk") is not None else ""))
    for n in r["notes"]:
        lines.append("- 注：%s" % n)
    for w_ in r["warnings"]:
        lines.append("- 警：%s" % w_)
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="尺寸链/公差累积计算")
    ap.add_argument("path", nargs="?", default="", help="chain JSON 路径（不给则用内置样例）")
    a = ap.parse_args()
    if a.path:
        data = json.load(open(a.path, "r", encoding="utf-8"))
    else:
        data = {"name": "样例：两段台阶轴总长", "links": [
            {"name": "段1", "nominal": 40, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
            {"name": "段2", "nominal": 30, "tol_plus": 0.03, "tol_minus": 0.03, "dir": 1},
            {"name": "退刀槽宽", "nominal": 4, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]}
    r = check(data)
    print(render_text(r))
