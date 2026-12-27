# -*- coding: utf-8 -*-
"""V3.18 草图修复层命中率评测（可复跑，原始/修复两档分列，不混算）。

输入：一个或多个 JSON，结构为 {label: {"code": "<CadQuery 源码>"}}（measure_hit_rate 的
--codes-out 产物、重采样聚合文件均符合；多余字段忽略）。
对每条源码：
  raw      = 关闭修复层 translate（旧行为，原始命中口径）
  repaired = 开启修复层 translate（V3.18 行为），并记录 repaired/actions
  可选 --compile：repaired 通过的再走 cad_candidate.compile_program（build123d 内核）
  编译 + STEP 复检，给出 compile_ok/volume_mm3（翻译通过≠几何正确，单独统计）。
输出汇总：json（含每条明细与各档命中率）；终端打印每集合一行汇总。
用法：
  python benchmarks/run_sketch_repair_eval.py --compile \
      --inputs fixed=tests/fixtures/cadrecode_v315_full_outputs.json,resample=resample20.json \
      --out report.json
"""
import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import cadquery_translator, sketch_kernel  # noqa: E402


def _codes_of(path):
    d = json.load(open(path, "r", encoding="utf-8"))
    if isinstance(d, list):  # [{label/code...}]
        out = {}
        for i, it in enumerate(d):
            lab = it.get("label") or ("item%02d" % i)
            out[lab] = it
        d = out
    if not isinstance(d, dict):
        raise SystemExit("不支持的输入结构：%s" % path)
    out = {}
    for k, v in d.items():
        if isinstance(v, str):
            out[k] = {"code": v}
        elif isinstance(v, dict) and isinstance(v.get("code") or v.get("source"), str):
            out[k] = {"code": v.get("code") or v.get("source"), "meta": {kk: v[kk] for kk in
                      ("seed", "id", "new_tokens", "hit_limit", "backend_kind") if kk in v}}
        else:
            raise SystemExit("条目 %s 缺 code：%s" % (k, path))
    return out


def _eval_one(code, compile_on, out_dir, name):
    sketch_kernel.set_repair_enabled(False)
    r0 = cadquery_translator.translate(code)
    sketch_kernel.set_repair_enabled(True)
    r1 = cadquery_translator.translate(code)
    row = {
        "raw_ok": bool(r0.get("ok")), "raw_code": r0.get("code"),
        "repaired_ok": bool(r1.get("ok")), "repaired_code": r1.get("code"),
        "repaired": bool(r1.get("repaired")) if r1.get("ok") else None,
        "actions": [a for rp in (r1.get("sketch_repairs") or []) for a in rp.get("actions", [])],
        "code_chars": len(code),
    }
    if compile_on and r1.get("ok"):
        from pipeline import cad_candidate
        try:
            cc = cad_candidate.compile_program(r1["program"], out_dir=out_dir, name=name)
            row["compile_ok"] = bool(cc.get("ok"))
            row["volume_mm3"] = (cc.get("kernel") or {}).get("volume_mm3")
            row["compile_code"] = cc.get("failure_code")
        except Exception as e:  # noqa: BLE001
            row["compile_ok"] = False
            row["compile_error"] = repr(e)[:200]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True, help="名=路径,名=路径")
    ap.add_argument("--out", required=True)
    ap.add_argument("--compile", action="store_true")
    a = ap.parse_args()
    sets = {}
    for part in a.inputs.split(","):
        part = part.strip()
        if not part:
            continue
        nm, path = part.split("=", 1)
        sets[nm.strip()] = os.path.abspath(path)
    report = {"sets": {}, "compile_checked": bool(a.compile)}
    tmp = tempfile.mkdtemp(prefix="v318_eval_")
    for nm, path in sets.items():
        codes = _codes_of(path)
        rows = {}
        for i, (k, v) in enumerate(sorted(codes.items())):
            rows[k] = _eval_one(v["code"], a.compile, tmp, "%s_%02d" % (nm, i))
            rows[k]["meta"] = v.get("meta") or {}
        n = len(rows)
        raw = sum(1 for r in rows.values() if r["raw_ok"])
        rep = sum(1 for r in rows.values() if r["repaired_ok"])
        comp = sum(1 for r in rows.values() if r.get("compile_ok") is True)
        report["sets"][nm] = {
            "path": path, "n": n,
            "raw_hits": raw, "raw_rate": round(raw / n, 4) if n else None,
            "repaired_hits": rep, "repaired_rate": round(rep / n, 4) if n else None,
            "compile_hits": comp, "compile_rate": round(comp / n, 4) if n else None,
            "rows": rows,
        }
        print("%-10s n=%d raw=%d/%d (%.1f%%) repaired=%d/%d (%.1f%%) compile_ok=%d/%d"
              % (nm, n, raw, n, 100.0 * raw / n, rep, n, 100.0 * rep / n, comp, n), flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(report, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("written", a.out)


if __name__ == "__main__":
    main()
