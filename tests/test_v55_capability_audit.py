# -*- coding: utf-8 -*-
"""V3.17 ③ 逐项校准底账：审计脚本自身一致性（V4.1 剩 2 blocked / 0 pilot，无空底账）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, "benchmarks") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "benchmarks"))

import audit_capability_calibration as aud  # noqa: E402


def test_audit_covers_all_blocked_and_pilot():
    res = aud.audit()
    rows = res["rows"]
    pl = [r for r in rows if r["level"] == "pilot"]
    bl = [r for r in rows if r["level"] == "blocked"]
    assert len(pl) == 0 and len(bl) == 2, (len(pl), len(bl))
    assert res["incomplete"] == 0
    # 每项 blocked 都有解锁说明，且三个字段齐全
    for r in bl:
        n = r.get("need")
        assert n and all(n.get(k) for k in ("missing", "blocker", "unlock_by")), r["id"]
    # 每个 pilot 至少能指到一个真实存在的测试文件，且不是 D_doc_only
    for r in pl:
        assert r["test_refs"] and not r["test_refs_missing"], r["id"]
        assert r["gap_class"] != "D_doc_only", r["id"]
        assert r["assert_lines"] > 0, r["id"]


def test_audit_markdown_sections():
    res = aud.audit()
    md = aud.to_md(res)
    for k in ("## 1. 汇总", "## 2. pilot 逐项", "## 3. blocked 逐项", "A_ready_review"):
        assert k in md, k
    for r in res["rows"]:
        if r["level"] == "blocked":
            assert r["id"] in md
