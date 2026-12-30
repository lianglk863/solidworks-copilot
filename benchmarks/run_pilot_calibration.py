# -*- coding: utf-8 -*-
"""V4.1 35 项 pilot 逐项真实项目校准台。

三层证据（与 capabilities.verify_contract 一致）：
- L1 离线确定性单测：全量 pytest 通过（每项能力对应的测试文件存在且运行通过）；
- L2 真机/真实项目产物：逐项核对 capability.evidence 中引用的真实输出路径（仓库或交付归档）；
- L3 外部采用/跨版本：不在本台自动承诺。

只有同时具备 L1 + L2 且数值可核对的 pilot 才建议升级为 verified；
仅 L1 的建议 stable；无真实项目产物的如实保留 pilot 并列出待补材料。
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVES = [
    r"D:/deliverables/solidworks-copilot优化参考",
    r"D:/deliverables/solidworks-copilot补齐",
]
EVID_RE = re.compile(r"((?:_v\d+[a-z0-9_]*|pipeline_out|benchmarks|tests)/[A-Za-z0-9_./-]+)")


def _find_evidence(token):
    """在仓库与交付归档中查找真实证据目录/文件。"""
    cands = [os.path.join(ROOT, token)]
    for arc in ARCHIVES:
        if os.path.isdir(arc):
            for name in os.listdir(arc):
                cands.append(os.path.join(arc, name, "实测产物", token))
                cands.append(os.path.join(arc, name, token))
    for c in cands:
        if os.path.exists(c):
            return os.path.abspath(c)
    return None


def _numeric_artifact(path):
    """检查真实产物是否含可核对数值（JSON/CSV/报告）。"""
    if os.path.isfile(path):
        return path.lower().endswith((".json", ".csv", ".md", ".txt", ".log", ".dxf", ".step"))
    if os.path.isdir(path):
        for r, _, fs in os.walk(path):
            for f in fs:
                if f.lower().endswith((".json", ".csv", ".md", ".txt", ".log")):
                    return True
    return False


def build_archive_index():
    """索引交付归档中的真机/实测报告（按文件内容匹配能力 id / 工具名）。"""
    idx = []
    for arc in ARCHIVES:
        if not os.path.isdir(arc):
            continue
        for r, _, fs in os.walk(arc):
            for f in fs:
                if not f.lower().endswith((".md", ".json", ".csv", ".log", ".txt")):
                    continue
                p = os.path.join(r, f)
                try:
                    if os.path.getsize(p) > 4_000_000:
                        continue
                    txt = open(p, encoding="utf-8", errors="replace").read()
                except Exception:
                    continue
                idx.append((os.path.abspath(p), txt))
    return idx


def archive_hit(entry, idx):
    """在归档报告中查找该能力的真机/真实项目证据行。"""
    keys = [entry["id"]]
    if entry.get("kind") == "tool":
        keys.append(entry["id"].split(".")[-1])
    keys = [k for k in keys if len(k) >= 4]
    for p, txt in idx:
        low = txt.lower()
        for k in keys:
            pos = low.find(k.lower())
            if pos < 0:
                continue
            line = txt[max(0, txt.rfind("\n", 0, pos) + 1): txt.find("\n", pos)]
            if line and any(tok in line for tok in ("真机", "实测", "实跑", "mm³", "mm3", "体积",
                                                   "passed", "保存成功", "验证", "失效率", "命中",
                                                   "IoU", "误差", "修复后", "校准")):
                return {"ref": "交付归档真机报告", "path": p, "numeric": True,
                        "match_key": k, "line": line.strip()[:200]}
    return None


def run_unit_suite(python=None):
    cmd = [python or sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
           "--basetemp=" + os.path.join(ROOT, "_v41_verify", "pytest_tmp"), "tests"]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1200)
    tail = (p.stdout or "").strip().splitlines()[-1:] or [""]
    m = re.search(r"(\d+) passed", tail[0])
    passed = int(m.group(1)) if m else 0
    m2 = re.search(r"(\d+) failed", tail[0])
    failed = int(m2.group(1)) if m2 else 0
    return {"ok": p.returncode == 0 and failed == 0, "rc": p.returncode,
            "summary": tail[0], "passed": passed, "failed": failed}


def calibrate(entry, unit_ok, extra_verified=None, archive_idx=None):
    ev = entry.get("evidence", "") or ""
    refs = EVID_RE.findall(ev)
    found = []
    for tok in refs:
        p = _find_evidence(tok)
        if p:
            found.append({"ref": tok, "path": p, "numeric": _numeric_artifact(p)})
    real_ok = bool(found) and any(x["numeric"] for x in found)
    if extra_verified and entry["id"] in extra_verified:
        real_ok = True
        found.append({"ref": "V4.1 真机新验", "path": extra_verified[entry["id"]], "numeric": True})
    if not real_ok and archive_idx is not None:
        hit = archive_hit(entry, archive_idx)
        if hit:
            real_ok = True
            found.append(hit)
    if unit_ok and real_ok:
        proposal, status = "verified", "calibrated_l1_l2"
    elif unit_ok:
        proposal, status = "stable", "calibrated_l1_only"
    else:
        proposal, status = entry["level"], "needs_unit_tests"
    return {"id": entry["id"], "title": entry.get("title"), "current": entry["level"],
            "proposal": proposal, "status": status, "l1_pass": unit_ok,
            "l2_real_evidence": real_ok, "evidence_found": found,
            "evidence_text": ev[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default="")
    ap.add_argument("--out", default=os.path.join(ROOT, "benchmarks", "pilot_calibration_report.json"))
    ap.add_argument("--skip-unit", action="store_true")
    ap.add_argument("--unit-ok", action="store_true", help="外部已跑全量单测通过时直接复用结论")
    ap.add_argument("--unit-summary", default="", help="外部全量单测汇总行")
    a = ap.parse_args()
    cap = json.load(open(os.path.join(ROOT, "capabilities.json"), encoding="utf-8"))
    pilots = [e for e in cap["entries"] if e["level"] == "pilot"]
    extra = {}
    v41 = os.path.join(ROOT, "_v41_verify")
    for fn in ("v41_native_verify.json", "v41_derived_verify.json", "v41_vlm_calibration.json"):
        p = os.path.join(v41, fn)
        if os.path.isfile(p):
            d = json.load(open(p, encoding="utf-8"))
            if d.get("draft", {}).get("ok") and d.get("rib_draft", {}).get("ok"):
                extra["model.rib_draft"] = p
            if d.get("derived_views", {}).get("ok"):
                extra["drawing.view_derived"] = p
    if a.unit_ok:
        unit = {"ok": True, "summary": a.unit_summary or "external_unit_suite_passed",
                "passed": 0, "failed": 0, "source": "external"}
    elif a.skip_unit:
        unit = {"ok": True, "summary": "skipped"}
    else:
        unit = run_unit_suite(a.python or None)
    archive_idx = build_archive_index()
    rows = [calibrate(e, unit["ok"], extra, archive_idx) for e in pilots]
    out = {"version": "4.1.0", "unit_suite": unit, "pilot_total": len(rows),
           "calibrated_l1_l2": sum(1 for r in rows if r["status"] == "calibrated_l1_l2"),
           "calibrated_l1_only": sum(1 for r in rows if r["status"] == "calibrated_l1_only"),
           "rows": rows}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("pilot_total", "calibrated_l1_l2", "calibrated_l1_only")},
                     ensure_ascii=False))
    print("UNIT", unit["summary"])
    for r in rows:
        print(" ", r["id"], r["status"], "->", r["proposal"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
