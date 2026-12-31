# -*- coding: utf-8 -*-
"""离线证据校验：清单 SHA256 + 版本一致性 + 能力契约 + 核心离线单测。

    python evidence/verify.py

注意：本脚本不连接 SolidWorks，也不声称 L2 真机能力在本机可用；
      L2 复现命令见 docs/EVIDENCE.md。
"""
import hashlib
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "evidence", "v4.2.0")


def sha256_lf(path):
    """按 LF 归一化文本计算 SHA256，兼容 Windows core.autocrlf=true 的 checkout。"""
    return hashlib.sha256(io.open(path, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def main():
    man = json.load(io.open(os.path.join(EV, "MANIFEST.json"), encoding="utf-8"))
    bad = []
    for nm, h in man["files"].items():
        p = os.path.join(EV, nm)
        if not os.path.isfile(p):
            bad.append("missing: %s" % nm)
            continue
        got = sha256_lf(p)
        if got != h:
            bad.append("sha mismatch: %s" % nm)
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import capabilities
    import version_check
    v = version_check.check()
    m = capabilities.matrix()
    c = capabilities.verify_contract()
    res = {
        "evidence_manifest_ok": not bad,
        "evidence_issues": bad,
        "version_ok": v["ok"],
        "version": v["version"],
        "capabilities_counts": m["counts"],
        "capabilities_contract_ok": c["ok"],
        "portable_tests": "run `python -m pytest -q tests/test_v59_five_dim_closure.py`",
        "l2_reproduction": "requires local SolidWorks 2023; see docs/EVIDENCE.md",
    }
    ok = res["evidence_manifest_ok"] and res["version_ok"] and res["capabilities_contract_ok"]
    if "--pytest" in sys.argv:
        p = subprocess.run([sys.executable, "-m", "pytest", "-q",
                            "tests/test_v59_five_dim_closure.py"], cwd=ROOT)
        res["portable_tests_exit"] = p.returncode
        ok = ok and p.returncode == 0
    res["ok"] = ok
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
