# -*- coding: utf-8 -*-
"""T3 陪练 + T4 复盘单测：不依赖 SolidWorks，覆盖出题→画→批改与错因统计/命中率对比。"""
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from drills import drill_engine
import review
import server as srv


def test_t3_bank():
    ds = drill_engine.list_drills()
    assert len(ds) >= 8, len(ds)
    certs = {d["cert"] for d in ds}
    cats = {d["category"] for d in ds}
    assert {"CSWA", "CSWP"} <= certs
    assert {"轴", "板", "支架", "箱体"} <= cats
    # 过滤
    assert all(d["cert"] == "CSWP" for d in drill_engine.list_drills(cert="CSWP"))
    assert all(d["category"] == "箱体" for d in drill_engine.list_drills(category="箱体"))
    print("T3 题库：OK（%d 道，覆盖 CSWA/CSWP × 轴/板/支架/箱体）" % len(ds))


def test_t3_issue_grade_3_drills():
    """至少 3 道题跑通 出题→画→批改，且批改结果与评分点一一对应。"""
    cases = [
        ("D-CSWA-01", {
            "dims": {"L": 100, "W": 80, "T": 8}, "sketch_status": "fully",
            "features": ["ProfileFeature", "Extrusion", "HoleWizard"],
            "holes": {"spec": "M6", "count": 4}, "material": "Plain Carbon Steel",
        }, True),
        ("D-CSWA-02", {
            "dims": {"D1": 20, "L1": 50, "D2": 12, "L2": 30, "L_total": 80},
            "sketch_status": "fully", "features": ["Extrusion"],
            "answers": {"coaxial": "同心", "rename": "有"},
        }, True),
        ("D-CSWP-01", {
            "dims": {"D1": 25, "L1": 40, "D2": 20, "L2": 50, "D3": 15, "L3": 30,
                     "L_total": 120, "key_w": 6, "key_d": 3.5},
            "features": ["Extrusion", "Cut-Extrude"], "mass_kg": 0.35,
            "material": "AISI 1020", "answers": {"coaxial": "同心"},
        }, True),
        ("D-CSWP-04", {
            "dims": {"L": 120, "W": 90, "H": 60, "flange_T": 8},
            "features": ["Extrusion", "Shell", "HoleWizard"],
            "holes": {"spec": "M6", "count": 4}, "material": "AISI 1020",
            "sketch_status": "fully",
        }, True),
    ]
    for did, sub, expect_pass in cases:
        q = drill_engine.issue(drill_id=did)
        assert q and q["id"] == did
        assert len(q["rubric"]) >= 4
        assert all("check" not in r for r in q["rubric"]), "出题不应泄露机器判分期望值"
        rep = drill_engine.grade(did, sub)
        assert "error" not in rep, rep
        assert len(rep["items"]) == len(q["rubric"]), "批改项与评分点须一一对应"
        assert [i["id"] for i in rep["items"]] == [r["id"] for r in q["rubric"]]
        assert rep["passed"] is expect_pass, (did, rep["summary"])
        assert abs(sum(i["earned"] for i in rep["items"]) - rep["earned"]) < 0.01
    # 未达标用例
    bad = drill_engine.grade("D-CSWA-01", {"dims": {"L": 100, "W": 80, "T": 7.5}, "sketch_status": "under"})
    assert not bad["passed"] and bad["wrong_rules"]
    print("T3 出题→画→批改：OK（4 道全对通过 + 1 道未达标定位规则，评分点一一对应）")


def test_t3_endpoints():
    c = srv.app.test_client()
    ds = c.get("/api/drills")
    assert ds.status_code == 200 and len(ds.get_json()["drills"]) >= 8
    q = c.get("/api/drill?id=D-CSWA-01")
    assert q.status_code == 200 and q.get_json()["id"] == "D-CSWA-01"
    g = c.post("/api/drill_grade", json={
        "drill_id": "D-CSWA-01",
        "submission": {"dims": {"L": 100, "W": 80, "T": 8}, "sketch_status": "fully",
                       "features": ["Extrusion", "HoleWizard"],
                       "holes": {"spec": "M6", "count": 4}, "material": "Plain Carbon Steel"},
    })
    assert g.status_code == 200 and g.get_json()["passed"] is True
    assert c.post("/api/drill_grade", json={}).status_code == 400
    print("T3 HTTP 端点：OK（/api/drills + /api/drill + /api/drill_grade）")


def test_t4_weekly_stats():
    st = review.weekly_stats(log_path="D:/nonexistent/apply.log")
    assert st["has_data"] is False and st["total"] == 0
    # 合成日志（仅测试目录内存/临时文件，不写生产 apply.log）
    lines = [
        {"time": "2026-12-23T10:00:00", "action": {"type": "sketch_relation"}, "result": {"ok": True, "msg": "ok"}},
        {"time": "2026-12-23T10:01:00", "action": {"type": "rename_feature"}, "result": {"ok": False, "msg": "缺少 name / new_name"}},
        {"time": "2026-12-23T10:02:00", "action": {"type": "sketch_relation"}, "result": {"ok": False, "msg": "必须由人确认（confirm=true）才执行"}},
        {"time": "2026-12-23T10:03:00", "action": {"type": "delete_mate"}, "result": {"ok": False, "msg": "非白名单动作"}},
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
        for r in lines:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        path = f.name
    try:
        st = review.weekly_stats(log_path=path)
        assert st["has_data"] is True and st["total"] == 4 and st["ok"] == 1 and st["fail"] == 3
        causes = {c["cause"] for c in st["top_causes"]}
        assert "参数缺失" in causes and "未确认（L3 门禁）" in causes and "越权动作（白名单外）" in causes
        md = review.render_weekly_md(st)
        assert "错因分布" in md and "参数缺失" in md
    finally:
        os.unlink(path)
    print("T4 周错因统计：OK（空日志不编造 + 合成日志分类与周表正确）")


@pytest.mark.skipif(not os.path.isfile(review.BEFORE_RULES),
                    reason="依赖本机改前规则备份（不入库）")
def test_t4_hit_rate_and_endpoint():
    cmp = review.hit_rate_compare()
    assert "error_quick" not in open(review.BEFORE_RULES, encoding="utf-8").read()
    assert cmp["before"]["total"] == 18 and cmp["after"]["total"] == 18
    assert cmp["before"]["hit"] < cmp["after"]["hit"], cmp
    assert cmp["after"]["hit"] == 18 and cmp["after"]["rate"] == 1.0
    assert "改前 / 改后规则命中率对比" in review.render_compare_md(cmp)
    c = srv.app.test_client()
    r = c.get("/api/review")
    assert r.status_code == 200 and "weekly" in r.get_json() and "compare" in r.get_json()
    print("T4 命中率对比：OK（改前 %d/18 → 改后 %d/18，+%.1fpp；/api/review 正常）" % (
        cmp["before"]["hit"], cmp["after"]["hit"], cmp["delta_rate"] * 100))


if __name__ == "__main__":
    test_t3_bank()
    test_t3_issue_grade_3_drills()
    test_t3_endpoints()
    test_t4_weekly_stats()
    test_t4_hit_rate_and_endpoint()
    print("ALL PASS (T3/T4)")
