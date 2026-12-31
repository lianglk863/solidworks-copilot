# -*- coding: utf-8 -*-
"""依赖许可审计（V4.3）：核对声明依赖实测许可 + 受限对象 fail-closed 门禁。

    python tools/license_audit.py [--json]
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

# 允许进入商用路径的依赖许可片段（按实测元数据判定）
ALLOWED = ("MIT", "BSD", "Apache", "PSF", "Python Software Foundation",
           "0BSD", "Zlib", "CC0-1.0", "ISC", "LGPL")
# 明确禁止随项目分发的许可（注意不要把 LGPL 误判成 GPL）
FORBIDDEN = ("AGPL", "CC-BY-NC", "Unlicense-NO")
import re  # noqa: E402
GPL_LINK_RE = re.compile(r"(?<![A-Z])GPL-[23]\.0", re.I)

CORE = ["PyYAML", "ezdxf", "numpy", "shapely", "Flask", "reportlab", "pypdf", "pywin32"]
CAD = ["cadquery-ocp", "build123d", "trimesh", "opencv-python-headless", "svglib", "svgelements"]
DEV = ["pytest"]
# LGPL 需履行额外义务（记录但不视为自动通过）
CONDITIONAL = {"svglib": "LGPLv3（进程内使用；分发须履行源码可得/可替换义务，法务复核）"}


def _lic(meta):
    parts = [meta.get("License-Expression") or "", meta.get("License") or ""]
    parts += list(meta.get_all("Classifier") or [])
    return " | ".join(p for p in parts if p)


def audit():
    from importlib import metadata as md
    from pipeline import sw_license_gate as lg
    pkgs = {}
    issues = []
    for group, names in (("core", CORE), ("cad", CAD), ("dev", DEV)):
        for n in names:
            try:
                m = md.metadata(n)
                text = _lic(m)
                pkgs[n] = {"group": group, "version": m["Version"], "license": text[:200]}
                if any(x.lower() in text.lower() for x in FORBIDDEN) or GPL_LINK_RE.search(text):
                    issues.append("forbidden license in %s: %s" % (n, text[:120]))
                elif not any(x.lower() in text.lower() for x in ALLOWED):
                    issues.append("license not allowlisted (manual review required): %s -> %s" % (n, text[:120]))
                elif n in CONDITIONAL:
                    pkgs[n]["conditional_note"] = CONDITIONAL[n]
            except md.PackageNotFoundError:
                issues.append("declared package not installed: %s" % n)
    gate = lg.audit()
    checks = {}
    for item in ("CAD-Recode", "VGGT-1B", "solidworks-premium-2023", "odooplm"):
        r = lg.check_commercial_use(item, commercial_use=True)
        checks[item] = {"blocked": not r.get("ok"), "code": r.get("code")}
        if r.get("ok"):
            issues.append("license gate failed closed: %s" % item)
    return {"ok": not issues, "packages": pkgs, "issues": issues,
            "conditional_obligations": CONDITIONAL,
            "restricted_registry_total": gate["summary"]["restricted_total"],
            "gate_checks": checks,
            "note": "元数据审计不替代法律意见；LGPLv3/GPLv2 子进程/商业宿主须法务复核"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = audit()
    print(json.dumps(r, ensure_ascii=False, indent=2) if a.json
          else ("许可审计: %s | 已核验依赖 %d | 受限登记 %d | 问题 %d\n%s" % (
              "PASS" if r["ok"] else "FAIL", len(r["packages"]),
              r["restricted_registry_total"], len(r["issues"]),
              "\n".join("  - " + x for x in r["issues"]))))
    raise SystemExit(0 if r["ok"] else 1)
