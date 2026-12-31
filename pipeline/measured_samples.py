# -*- coding: utf-8 -*-
"""现场实测样本通道（V4.2）：采集契约 → 校验 → 过程能力 Cpk/Ppk → 对接 tol 链样本通道。

事实边界：本模块**不编造样本**。没有任何样本文件（或有效样本 <30 条）时，口径恒为
`awaiting_measured_samples`，`tolerance_chain` 中筒身 ±8 mm 仍是工程假设（非实测能力）。
只有现场把 ≥30 条真实测量填进 CSV，并由本模块校验通过后，才把状态翻成 `measured_samples_applied`，
再由 `benchmarks/run_capability_calibration.py` 重算（样本回代 tolerance_chain 的 measured 通道）。

CSV 契约（UTF-8，带表头；除 height_mm 外其余列建议给全，缺列只告警不拒收）：
    sample_id, height_mm, operator, measured_at, instrument, batch, note
  - height_mm：实测筒身板高绝对尺寸（mm），数值；「相对名义值的偏差」不算，必须填实测值；
  - ≥30 行，重复 sample_id / 明显异常值（|z|>6）逐行报出；
  - 输出路径固定到 benchmarks/tolerance_chains/process_data/silo_shell_height_samples.csv（可 --out 改）。
"""
import argparse
import csv
import json
import math
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(ROOT, "benchmarks", "tolerance_chains", "process_data", "silo_shell_height_samples.csv")
EXPECTED_COLUMNS = ("sample_id", "height_mm", "operator", "measured_at", "instrument", "batch")
MIN_SAMPLES = 30


def _f(x):
    return float(x)


def read_rows(path):
    """读 CSV → (rows, errors)。rows: list[dict]。"""
    if not os.path.isfile(path):
        return [], ["CSV 不存在：%s" % path]
    rows, errs = [], []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        if not rd.fieldnames or "height_mm" not in [c.strip().lower() for c in rd.fieldnames]:
            return [], ["CSV 表头缺 height_mm 列（当前列：%s）" % (rd.fieldnames,)]
        cols = {c.strip().lower(): c for c in rd.fieldnames}
        for i, raw in enumerate(rd, start=2):
            v = str(raw.get(cols["height_mm"]) or "").strip()
            if not v:
                errs.append("第 %d 行 height_mm 为空" % i)
                continue
            try:
                val = float(v)
            except ValueError:
                errs.append("第 %d 行 height_mm 非数值：%r" % (i, v))
                continue
            if not math.isfinite(val) or val <= 0:
                errs.append("第 %d 行 height_mm 非法（须为正的实测值）：%r" % (i, v))
                continue
            row = {"line": i, "height_mm": val}
            for k, orig in cols.items():
                if k != "height_mm":
                    row[k] = str(raw.get(orig) or "").strip()
            rows.append(row)
    return rows, errs


def stats(vals):
    n = len(vals)
    if n == 0:
        return None
    mean = sum(vals) / n
    if n < 2:
        return {"n": n, "mean_mm": mean, "sigma_mm": None}
    sig = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1))
    return {"n": n, "mean_mm": round(mean, 6), "sigma_mm": round(sig, 6),
            "min_mm": round(min(vals), 6), "max_mm": round(max(vals), 6),
            "range_mm": round(max(vals) - min(vals), 6)}


def capability(vals, lsl, usl, target=None):
    """Cp / Cpk / Ppk（样本标准差 ddof=1）；少于 2 个或 sigma=0 返回不可算。"""
    st = stats(vals)
    if not st or not st.get("sigma_mm") or st["sigma_mm"] <= 0:
        return {"ok": False, "detail": "样本不足或方差为 0，无法算能力", **({"stats": st} if st else {})}
    mu, sig = st["mean_mm"], st["sigma_mm"]
    cp = (usl - lsl) / (6.0 * sig)
    cpk = min(usl - mu, mu - lsl) / (3.0 * sig)
    # Ppk 用整体标准差（这里样本即全部数据，与 ddof=1 同值），另给单边下限估计
    out = {"ok": True, "n": st["n"], "mean_mm": round(mu, 6), "sigma_mm": round(sig, 6),
           "lsl": float(lsl), "usl": float(usl), "Cp": round(cp, 4), "Cpk": round(cpk, 4), "Ppk": round(cpk, 4),
           "out_of_spec": sum(1 for x in vals if x < lsl or x > usl)}
    if target is not None:
        out["target_mm"] = float(target)
        out["bias_mm"] = round(mu - float(target), 6)
    return out


def validate_samples(rows, min_n=MIN_SAMPLES):
    """契约校验：条数、重复 sample_id、缺列告警、|z|>6 异常值。"""
    errs, warns = [], []
    if len(rows) < min_n:
        errs.append("有效样本 %d 条 < 下限 %d（状态保持 awaiting_measured_samples）" % (len(rows), min_n))
    ids = [r.get("sample_id", "") for r in rows if r.get("sample_id")]
    dup = [k for k, c in Counter(ids).items() if c > 1]
    if dup:
        errs.append("sample_id 重复：%s" % "、".join(dup[:10]))
    # 对抗输入（直接传 rows 而非 read_rows）也必须拒绝 NaN / ±inf / 非正 / 非数值
    for i, r in enumerate(rows):
        v = r.get("height_mm")
        try:
            fv = float(v)
            ok_num = (not isinstance(v, bool)) and math.isfinite(fv) and fv > 0
        except (TypeError, ValueError):
            ok_num = False
        if not ok_num:
            errs.append("第 %s 行 height_mm 非法（须为正的有限数值）：%r" % (r.get("line", i + 1), v))
    for col in EXPECTED_COLUMNS:
        if rows and not any(r.get(col) for r in rows):
            warns.append("列 %s 全为空（建议补齐以便追溯）" % col)
    vals = [r["height_mm"] for r in rows]
    if len(vals) >= 3:
        st = stats(vals)
        mu, sig = st["mean_mm"], st["sigma_mm"]
        if sig and sig > 0:
            for r in rows:
                z = abs(r["height_mm"] - mu) / sig
                if z > 6.0:
                    warns.append("第 %s 行 height_mm=%s 偏离均值 %.2fσ（疑似录错，请复核）" % (
                        r.get("line", "?"), r["height_mm"], z))
    return {"ok": not errs, "errors": errs, "warnings": warns, "n": len(rows)}


def evaluate(rows, lsl, usl, target=None, min_n=MIN_SAMPLES, accept_without_meta=False):
    """综合判定：契约通过 → measured_samples_applied + 能力；否则 awaiting_measured_samples。"""
    v = validate_samples(rows, min_n=min_n)
    vals = [r["height_mm"] for r in rows]
    base = {"n": v["n"], "need": min_n, "lsl": float(lsl), "usl": float(usl)}
    if not v["ok"]:
        base.update({"status": "awaiting_measured_samples", "errors": v["errors"], "warnings": v["warnings"],
                     "stats": stats(vals) if vals else None})
        return base
    cap = capability(vals, lsl, usl, target=target)
    base.update({"status": "measured_samples_applied", "warnings": v["warnings"], "stats": stats(vals),
                 "capability": cap,
                 "note": "实测样本已校验通过；Cpk 为实测口径（不再是工程假设）"})
    return base


def write_normalized(rows, out_csv):
    """写规范化 CSV（列序固定，UTF-8 BOM，便于 Excel/其它脚本直接读）。"""
    out_csv = os.path.abspath(out_csv)
    os.makedirs(os.path.dirname(out_csv), exist_ok=True)
    bak = None
    if os.path.isfile(out_csv):
        bak = out_csv + ".bak"
        os.replace(out_csv, bak)
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(EXPECTED_COLUMNS) + ["note"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") if k != "height_mm" else ("%.4f" % r["height_mm"]) for k in
                        list(EXPECTED_COLUMNS) + ["note"]})
    return {"out": out_csv, "backup": bak}


def main(argv=None):
    ap = argparse.ArgumentParser(description="现场实测样本：校验 CSV → Cpk/Ppk → 对接 tolerance_chain 样本通道")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eval", help="评估一个实测样本 CSV")
    e.add_argument("csv")
    e.add_argument("--lsl", type=float, required=True)
    e.add_argument("--usl", type=float, required=True)
    e.add_argument("--target", type=float, default=None)
    e.add_argument("--min-n", type=int, default=MIN_SAMPLES)
    e.add_argument("--json", action="store_true")
    i = sub.add_parser("import", help="校验并规范化写入 tolerance_chain 样本通道 CSV")
    i.add_argument("csv")
    i.add_argument("--out", default=DEFAULT_OUT)
    i.add_argument("--lsl", type=float, default=-8.0)
    i.add_argument("--usl", type=float, default=8.0)
    i.add_argument("--min-n", type=int, default=MIN_SAMPLES)
    a = ap.parse_args(argv)
    if a.cmd == "eval":
        rows, errs = read_rows(a.csv)
        if errs:
            print(json.dumps({"status": "awaiting_measured_samples", "errors": errs}, ensure_ascii=False, indent=1))
            return 2
        r = evaluate(rows, a.lsl, a.usl, target=a.target, min_n=a.min_n)
    else:
        rows, errs = read_rows(a.csv)
        if errs:
            print(json.dumps({"status": "awaiting_measured_samples", "errors": errs}, ensure_ascii=False, indent=1))
            return 2
        r = evaluate(rows, a.lsl, a.usl, min_n=a.min_n)
        if r["status"] != "measured_samples_applied":
            print(json.dumps(r, ensure_ascii=False, indent=1))
            print("未写入样本通道：校验未过（状态仍为 awaiting_measured_samples）")
            return 2
        w = write_normalized(rows, a.out)
        r["written"] = w
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["status"] == "measured_samples_applied" else 2


if __name__ == "__main__":
    sys.exit(main())
