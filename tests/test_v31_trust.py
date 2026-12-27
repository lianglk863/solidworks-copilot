# -*- coding: utf-8 -*-
"""V3.1 可信交付层离线单测：能力矩阵 / 统一状态词表+Trace / 交付新鲜度门禁 / 0-100 风险分 /
图纸追加 4 项检查 / 知识库溯源 / 尺寸链 / runner 交付落盘 / 智能体审批与 deck_only。
不连 SolidWorks、不连真 LLM。"""
import io
import json
import os
import pickle
import shutil
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "knowledge"))

import agent  # noqa: E402
import capabilities  # noqa: E402
import drawing_check  # noqa: E402
import freshness  # noqa: E402
import preflight  # noqa: E402
import provenance  # noqa: E402
import risk  # noqa: E402
import runner  # noqa: E402
import tolerance_chain as tc  # noqa: E402
import trust  # noqa: E402

SPEC_FILE = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")


def _pdf(text="120"):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 12)
    c.drawString(72, 700, str(text))
    c.save()
    return buf.getvalue()


def _tmp():
    return tempfile.mkdtemp(prefix="v31_")


# ---------------------------------------------------------------- 能力矩阵
def test_capabilities_registry_covers_tools():
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"], v
    m = capabilities.matrix()
    assert m["counts"]["total"] >= 24
    for lv in capabilities.LEVELS:
        assert lv in m["counts"]
    assert m["counts"]["blocked"] >= 5
    for e in m["entries"]:
        assert e["level"] in capabilities.LEVELS and e.get("evidence"), e
    # 17 个工具全部登记
    assert set(m["tools"]) == {t["name"] for t in agent.TOOL_SPECS}
    assert m["tools"]["run_pipeline"] == "verified"
    assert m["tools"]["tolerance_chain_check"] == "stable"   # V3.16 真实产品校准后 pilot→stable


def test_capability_gate_and_matrix_text():
    g = capabilities.gate("model.sweep_loft_rib_draft")
    assert not g["allowed"] and g["code"] == "CAPABILITY_GAP" and g["reason"]
    g2 = capabilities.gate("no.such.capability")
    assert not g2["allowed"] and g2["code"] == "CAPABILITY_GAP"
    g3 = capabilities.gate("run_pipeline")
    assert g3["allowed"] and g3["level"] == "verified"
    txt = capabilities.render_text()
    assert "capability_matrix" in txt and "CAPABILITY_GAP" in txt and "blocked" in txt
    assert "tolerance_chain_check" in capabilities.render_text(query="tolerance")
    assert "不" in capabilities.render_text(query="sheetmetal") or "sheetmetal" in capabilities.render_text(query="sheetmetal")


# ---------------------------------------------------------------- 状态词表+Trace
def test_status_vocab_mapping():
    assert trust.STATUSES == ("ok", "needs_input", "deck_only", "failed")
    assert trust.from_overall("pass") == "ok"
    assert trust.from_overall("warn") == "needs_input"
    assert trust.from_overall("manual") == "needs_input"
    assert trust.from_overall("partial") == "needs_input"
    assert trust.from_overall("fail") == "failed"
    assert trust.from_overall("ng") == "failed"
    assert trust.from_bool(True) == "ok" and trust.from_bool(False) == "failed"
    assert trust.from_legacy({"ok": False, "need_confirm": True}) == "needs_input"
    assert trust.from_legacy({"ok": True}) == "ok"
    assert trust.from_legacy({"ok": False}) == "failed"
    assert trust.from_legacy({"ok": True, "status": "deck_only"}) == "deck_only"
    assert trust.is_sw_unavailable(RuntimeError("没有检测到正在运行的 SolidWorks"))
    assert trust.is_sw_unavailable(RuntimeError("RPC 服务器不可用"))
    assert not trust.is_sw_unavailable(ValueError("bad number"))
    assert len(trust.sha256_obj({"b": 1, "a": 2})) == 64
    assert trust.sha256_obj({"a": 2, "b": 1}) == trust.sha256_obj({"b": 1, "a": 2})


def test_trace_steps_and_write():
    t = trust.Trace(run_id="unit_trace", producer="pytest")
    t.add("step1", "ok", 0.5, inputs={"x": 1})
    with pytest.raises(ValueError):
        with t.span("step2", inputs=[1, 2]):
            raise ValueError("boom")
    d = t.to_dict()
    assert d["total_steps"] == 2 and d["failed_steps"] == 1 and d["status"] == "failed"
    assert d["steps"][0]["elapsed_ms"] == 500 and len(d["steps"][0]["inputs_sha256"]) == 64
    assert d["steps"][1]["status"] == "failed" and "boom" in d["steps"][1]["detail"]
    assert d["steps"][1]["seq"] == 2
    td = _tmp()
    try:
        tp = os.path.join(td, "trace.json")
        t.write(tp)
        assert json.load(open(tp, encoding="utf-8"))["run_id"] == "unit_trace"
        assert "2 步" in t.summary()
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------- 新鲜度门禁
def test_freshness_ok_stale_empty():
    td = _tmp()
    try:
        assert freshness.snapshot(td) == {}
        before = freshness.snapshot(td)   # 空目录开始
        rs = time.time()
        with open(os.path.join(td, "a.txt"), "w", encoding="utf-8") as f:
            f.write("new")
        r = freshness.check(td, before=before, run_start=rs)
        assert r["ok"] and r["checked"] == 1 and r["code"] is None, r
        # 空目录
        ed = os.path.join(td, "empty")
        os.makedirs(ed)
        assert freshness.check(ed)["code"] == "NO_ARTIFACTS"
        assert freshness.check(os.path.join(td, "nope"))["code"] == "NO_OUTPUT_DIR"
        # 旧文件（本轮开始前就在、本轮未重写）→ 拒绝
        od = os.path.join(td, "old")
        os.makedirs(od)
        p = os.path.join(od, "report.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("old result")
        before2 = freshness.snapshot(od)
        rs2 = time.time() - 100
        with open(os.path.join(od, "new.txt"), "w", encoding="utf-8") as f:
            f.write("fresh")
        r2 = freshness.check(od, before=before2, run_start=rs2)
        assert not r2["ok"] and r2["code"] == "STALE_ARTIFACT" and "report.md" in r2["stale"], r2
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_freshness_old_mtime_and_manifest():
    td = _tmp()
    try:
        p = os.path.join(td, "x.bin")
        with open(p, "wb") as f:
            f.write(b"abc")
        old = time.time() - 3600
        os.utime(p, (old, old))
        r = freshness.check(td, before={}, run_start=time.time())
        assert not r["ok"] and r["code"] == "STALE_ARTIFACT" and "x.bin" in r["old_mtime"], r
        # 清单回读
        now = time.time()
        os.utime(p, (now, now))
        m = freshness.write_manifest(td, meta={"k": "v"})
        assert m["count"] == 1 and os.path.isfile(os.path.join(td, "artifacts.json"))
        v = freshness.verify_manifest(td)
        assert v["ok"] and v["count"] == 1, v
        with open(p, "wb") as f:
            f.write(b"abcd")
        assert freshness.verify_manifest(td)["code"] == "MANIFEST_TAMPERED"
        os.remove(p)
        assert freshness.verify_manifest(td)["code"] == "MANIFEST_MISSING"
        assert freshness.verify_manifest(os.path.join(td, "sub"))["code"] == "NO_MANIFEST"
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------- 风险分
def test_risk_score_levels_and_blocking():
    r0 = risk.score()
    assert r0["score"] == 0 and r0["level"] == "low" and r0["status"] == "ok" and not r0["blocking"]
    r1 = risk.score(warnings=["工程图未带自动尺寸"])
    assert r1["score"] == 2 and r1["status"] == "needs_input" and not r1["blocking"]
    r2 = risk.score(errors=["建模 base 失败"])
    assert r2["score"] == 25 and r2["status"] == "failed" and r2["blocking"] and r2["level"] == "medium"
    r3 = risk.score(freshness={"ok": False, "code": "STALE_ARTIFACT", "detail": "旧文件"})
    assert r3["score"] == 40 and r3["blocking"] and r3["status"] == "failed" and r3["level"] == "medium"
    r4 = risk.score(errors=["e"] * 10)
    assert r4["score"] == 100 and r4["level"] == "critical"
    r5 = risk.score(gates={"count": {"fail": 1, "warn": 1, "manual": 1}})
    assert r5["blocking"] and r5["score"] == 25 + 8 + 3
    r6 = risk.score(dfm={"count": {"ng": 2, "pass": 1, "skip": 0}})
    assert r6["score"] == 20 and r6["status"] == "needs_input" and not r6["blocking"]
    r7 = risk.score(interference={"checked": True, "count": 1})
    assert r7["blocking"] and r7["score"] == 20
    r8 = risk.score(drawing={"missing": [{"msg": "漏标总长"}], "mismatch": []})
    assert r8["blocking"] and r8["score"] == 12
    r9 = risk.score(drawing={"extra_checks": {"items": [
        {"id": "X-BOM-BALLOON", "status": "fail", "detail": "缺气泡"},
        {"id": "X-CHAIN", "status": "warn", "detail": "封闭链"}]}})
    assert r9["blocking"] and r9["score"] == 12 + 6
    assert "风险分" in risk.render_text(r9)
    assert risk.level_of(0) == "low" and risk.level_of(20) == "medium" and risk.level_of(50) == "high" and risk.level_of(99) == "critical"


# ---------------------------------------------------------------- 图纸追加 4 项检查
def test_extra_bom_balloon():
    ok = drawing_check._extra_bom_balloon({"bom": [{"no": 1, "name": "底板"}, {"no": 2}, {"no": 3}], "balloons": [1, 2, 3]})
    assert ok["status"] == "pass"
    miss = drawing_check._extra_bom_balloon({"bom": [{"no": 1}, {"no": 2}], "balloons": [1]})
    assert miss["status"] == "fail" and "缺气泡" in miss["detail"] and "2" in miss["detail"]
    orphan = drawing_check._extra_bom_balloon({"bom": [{"no": 1}], "balloons": [1, 4]})
    assert orphan["status"] == "fail" and "无对应 BOM" in orphan["detail"]
    bad = drawing_check._extra_bom_balloon({"bom": [{"name": "无序号"}], "balloons": [1]})
    assert bad["status"] == "fail" and "缺序号" in bad["detail"]
    manual = drawing_check._extra_bom_balloon({})
    assert manual["status"] == "manual"


def test_extra_dup_frame_chain():
    dims_dup = [{"kind": "linear", "page": 1, "value": 50, "context": "50"},
                {"kind": "linear", "page": 1, "value": 50.0, "context": "50"}]
    assert drawing_check._extra_dup_dims(dims_dup)["status"] == "warn"
    dims_ok = [{"kind": "linear", "page": 1, "value": 50, "context": "50"},
               {"kind": "linear", "page": 1, "value": 50, "context": "总长50 孔距"}]
    assert drawing_check._extra_dup_dims(dims_ok)["status"] == "pass"
    assert drawing_check._extra_dup_dims([])["status"] == "manual"
    inb = [{"xp": 0.5, "yp": 0.5, "raw": "50"}]
    assert drawing_check._extra_frame_bounds(inb)["status"] == "pass"
    out = [{"xp": 0.99, "yp": 0.5, "raw": "50"}]
    assert drawing_check._extra_frame_bounds(out)["status"] == "fail"
    assert drawing_check._extra_frame_bounds([])["status"] == "manual"
    assert drawing_check._extra_chains({})["status"] == "manual"
    closed = drawing_check._extra_chains({"chains": [{"name": "总长", "total": 100, "links": [30, 70]}]})
    assert closed["status"] == "warn" and "封闭尺寸链" in closed["detail"]
    bad = drawing_check._extra_chains({"chains": [{"name": "总长", "total": 100, "links": [30, 60]}]})
    assert bad["status"] == "fail" and "≠" in bad["detail"]
    okc = drawing_check._extra_chains({"chains": [{"name": "总长", "links": [30, 70]}]})
    assert okc["status"] == "pass"
    inv = drawing_check._extra_chains({"chains": [{"name": "x", "links": ["abc"]}]})
    assert inv["status"] == "fail"
    r = drawing_check.drawing_extra([], {"bom": [{"no": 1}], "balloons": [1]})
    assert r["status"] == "pass" and len(r["items"]) == 4


def test_drawing_check_integrates_extra():
    pdf = _pdf("120")
    base = drawing_check.check(pdf, truth={"bbox": {"size_mm": {"x": 120.0}}})
    assert base["status"] in ("ok", "needs_input"), base["summary"]
    assert "extra_checks" in base and len(base["extra_checks"]["items"]) == 4
    ok = drawing_check.check(pdf, extra={"bom": [{"no": 1}, {"no": 2}], "balloons": [1, 2]})
    assert ok["extra_checks"]["items"][0]["status"] == "pass"
    bad = drawing_check.check(pdf, extra={"chains": [{"name": "总长", "total": 100, "links": [30, 60]}]})
    assert bad["summary"]["status"] == "fail" and bad["status"] == "failed"
    assert "图纸追加检查" in bad["report_md"]
    garbage = os.path.join(_tmp(), "x.txt")
    try:
        with open(garbage, "w", encoding="utf-8") as f:
            f.write("not a drawing")
        g = drawing_check.check(garbage)
        assert g["summary"]["status"] == "fail" and g["status"] == "failed" and g["error"]
    finally:
        shutil.rmtree(os.path.dirname(garbage), ignore_errors=True)


# ---------------------------------------------------------------- 知识库溯源
def test_provenance_verify_tamper_approve():
    real = provenance.verify()
    assert real["ok"] and real["total"] == 83 and real["unstamped"] == [] and real["mismatch"] == []
    assert real["reviewed"] + real["pending"] + real["revoked"] == 83
    td = _tmp()
    try:
        p = os.path.join(td, "kb.json")
        shutil.copy2(os.path.join(ROOT, "knowledge", "kb.json"), p)
        kb = provenance._load(p)
        # 篡改一条 → 指纹不符
        kb["entries"][0]["summary"] += "（被改）"
        provenance._save(kb, p)
        v = provenance.verify(path=p)
        assert not v["ok"] and v["mismatch"] == [kb["entries"][0]["id"]]
        # 未打标
        del kb["entries"][1]["content_sha256"]
        provenance._save(kb, p)
        assert kb["entries"][1]["id"] in provenance.verify(path=p)["unstamped"]
        # 重新 stamp 后 approve
        provenance.stamp(path=p)
        eid = kb["entries"][0]["id"]
        bad = provenance.approve(eid, "", path=p)
        assert not bad["ok"]
        assert not provenance.approve("NO-SUCH", "张工", path=p)["ok"]
        ok = provenance.approve(eid, "张工", path=p)
        assert ok["ok"] and ok["backup"] and os.path.isfile(ok["backup"])
        v2 = provenance.verify(path=p)
        assert v2["ok"] and v2["reviewed"] == 1
        assert provenance.revoke(eid, "张工", path=p)["ok"]
        assert provenance.verify(path=p)["revoked"] == 1
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------- 尺寸链
def test_tolerance_chain_worst_rss():
    r = tc.check({"name": "总长", "links": [
        {"name": "段1", "nominal": 40, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
        {"name": "段2", "nominal": 30, "tol_plus": 0.03, "tol_minus": 0.03, "dir": 1},
        {"name": "槽", "nominal": 4, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]})
    assert r["ok"] and r["status"] == "ok"
    assert abs(r["nominal"] - 66.0) < 1e-9
    assert abs(r["worst"]["es"] - 0.10) < 1e-9 and abs(r["worst"]["ei"] + 0.10) < 1e-9
    assert abs(r["worst"]["tolerance"] - 0.20) < 1e-9
    assert abs(r["rss"]["tolerance"] - 0.123288) < 1e-5
    assert abs(r["rss"]["upper"] - (66 + 0.123288 / 2)) < 1e-4
    assert sum(l["contrib_pct"] for l in r["links"]) == pytest.approx(100.0, abs=0.2)
    assert "极值法" in tc.render_text(r)
    # 不对称公差 + 中文方向
    r2 = tc.check({"links": [{"name": "A", "nominal": 10, "tol_plus": 0.1, "tol_minus": 0.02, "dir": "增环"},
                             {"name": "B", "nominal": 3, "tol_plus": 0.05, "tol_minus": 0.01, "dir": "减环"}]})
    assert r2["ok"] and abs(r2["worst"]["tolerance"] - (0.12 + 0.06)) < 1e-9
    assert abs(r2["worst"]["es"] - 0.11) < 1e-9 and abs(r2["nominal"] - 7) < 1e-9
    # 缺字段 / 非法
    m = tc.check({"links": [{"name": "A", "nominal": 10}]})
    assert not m["ok"] and m["status"] == "needs_input" and len(m["missing"]) == 2
    b = tc.check({"links": [{"name": "A", "nominal": 10, "tol_plus": -0.1, "tol_minus": 0.1, "dir": 1}]})
    assert b["status"] == "failed" and b["code"] == "INVALID_CHAIN"
    b2 = tc.check({"links": [{"name": "A", "nominal": 0, "tol_plus": 0.1, "tol_minus": 0.1, "dir": 1}]})
    assert b2["status"] == "failed"
    assert tc.check({"links": []})["status"] == "needs_input"
    assert tc.check(None)["status"] == "needs_input"
    neg = tc.check({"links": [{"name": "A", "nominal": 5, "tol_plus": 0.1, "tol_minus": 0.1, "dir": -1}]})
    assert neg["ok"] and neg["warnings"]


def test_position_bonus_mmc():
    r = tc.position_bonus(0.2, 11.1, 11.0, internal_feature=True)
    assert r["ok"] and abs(r["bonus"] - 0.1) < 1e-9 and abs(r["total_tol"] - 0.3) < 1e-9
    assert tc.position_bonus(0.2, 10.9, 11.0, internal_feature=True)["status"] == "failed"
    assert tc.position_bonus(0.2, 20.1, 20.0, internal_feature=False)["status"] == "failed"
    assert tc.position_bonus(0.2, 19.9, 20.0, internal_feature=False)["ok"]
    assert tc.position_bonus(0.2, None, 20.0)["status"] == "needs_input"


# ---------------------------------------------------------------- runner 交付落盘
def test_runner_compute_and_write_delivery_files():
    td = _tmp()
    try:
        before = freshness.snapshot(td)
        rs = time.time()
        for fn in ("report.md", "report.json", "parts/base.sldprt"):
            p = os.path.join(td, fn)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write("x")
        rep = {"errors": [], "warnings": [], "dfm": {"count": {"ng": 0}}}
        fr, rk = runner.compute_delivery(td, rep, rs, before=before)
        assert fr["ok"] and rk["score"] == 0 and rep["status"] == "ok" and rep["risk"]["level"] == "low"
        t = trust.Trace("r1")
        t.add("建模 base", "ok", 0.1)
        sd = runner.write_delivery_files(td, rep, trace=t)
        assert sd["status"] == "ok" and sd["code"] is None and sd["artifacts"]["count"] == 4
        for fn in ("trace.json", "artifacts.json", "delivery_status.json"):
            assert os.path.isfile(os.path.join(td, fn))
        assert not os.path.exists(os.path.join(td, "delivery_blocked.json"))
        assert freshness.verify_manifest(td)["ok"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_runner_delivery_blocked_on_errors_and_stale():
    td = _tmp()
    try:
        with open(os.path.join(td, "report.md"), "w", encoding="utf-8") as f:
            f.write("old")
        before = freshness.snapshot(td)
        rs = time.time() - 50
        rep = {"errors": ["建模 base 失败：RPC"], "warnings": [], "dfm": {}}
        fr, rk = runner.compute_delivery(td, rep, rs, before=before)
        assert not fr["ok"] and rep["status"] == "failed" and rk["blocking"] and rk["score"] >= 40
        t = trust.Trace("r2")
        t.add("建模 base", "failed", 1.0, "+1 errors")
        t.add("建模 upright", "ok", 0.5)
        sd = runner.write_delivery_files(td, rep, trace=t)
        assert sd["status"] == "failed" and sd["code"] == "STALE_ARTIFACT"
        b = json.load(open(os.path.join(td, "delivery_blocked.json"), encoding="utf-8"))
        assert b["status"] == "failed" and b["errors"] and b["next_actions"]
        # 无错误时有旧文件 → STALE_ARTIFACT 同样阻断
        td2 = _tmp()
        try:
            with open(os.path.join(td2, "a.txt"), "w", encoding="utf-8") as f:
                f.write("old")
            before2 = freshness.snapshot(td2)
            rep2 = {"errors": [], "warnings": [], "dfm": {}}
            runner.compute_delivery(td2, rep2, time.time() - 50, before=before2)
            assert rep2["status"] == "failed" and rep2["freshness"]["code"] == "STALE_ARTIFACT"
            sd2 = runner.write_delivery_files(td2, rep2, trace=None)
            assert sd2["code"] == "STALE_ARTIFACT" and os.path.isfile(os.path.join(td2, "delivery_blocked.json"))
        finally:
            shutil.rmtree(td2, ignore_errors=True)
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------- 智能体集成
def test_dispatch_status_capability_and_new_tools():
    r = agent.dispatch("no_such_tool", {})
    assert not r["ok"] and r["code"] == "CAPABILITY_GAP" and r["status"] == "failed" and "没有这个工具" in r["text"]
    h = agent.dispatch("agent_help")
    assert h["ok"] and h["status"] == "ok" and h["capability"]["level"] == "verified"
    cm = agent.dispatch("capability_matrix", {"query": "tolerance"})
    assert cm["ok"] and cm["status"] == "ok" and "tolerance_chain_check" in cm["text"]
    tc_r = agent.dispatch("tolerance_chain_check", {"chain": {"links": [
        {"name": "A", "nominal": 10, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1}]}})
    assert tc_r["ok"] and tc_r["status"] == "ok" and "均方根" in tc_r["text"]
    bad = agent.dispatch("tolerance_chain_check", {"chain": {"links": [{"name": "A", "nominal": 10}]}})
    assert bad["status"] == "needs_input"
    kp = agent.dispatch("kb_provenance", {})
    assert kp["ok"] and kp["status"] == "ok" and kp["total"] == 83
    # 参数错 / 非对象
    assert agent.dispatch("manual_guide", {})["status"] == "failed"
    assert agent.dispatch("agent_help", [1, 2])["status"] == "failed"


def test_parse_requirement_and_preflight_status():
    r = agent.dispatch("parse_requirement", {"text": "要一个120x80的L型支架：底板10mm厚，四个直径11mm的孔离边15mm；"
                                                     "立板120x70x10；一片40x50x8的三角筋板；材料Q345B"})
    assert r["ok"] and r["status"] == "ok"
    r2 = agent.dispatch("parse_requirement", {"text": "帮我做个支架，底板厚8mm"})
    assert (not r2["ok"]) and r2["status"] == "needs_input" and "缺" in r2["text"]
    ok = agent.dispatch("preflight_check", {"params": {"sheet": "A1", "scale": "1:10", "font_h": 3.5, "hole_d": 18,
                                                         "hole_edge_clear": 35.5, "weld_k": 6, "thin_plate_t": 12,
                                                         "weld_method": "135", "density": 7850, "first_angle": True}})
    assert ok["ok"] and ok["status"] == "ok"
    bad = agent.dispatch("preflight_check", {"params": {"sheet": "A4", "scale": "1:1", "font_h": 1.0, "hole_d": 18,
                                                          "hole_edge_clear": 5, "weld_k": 0.5, "thin_plate_t": 12}})
    assert not bad["ok"] and bad["status"] == "needs_input"


def _fake_report(out_dir, errors=None):
    return {"spec": {"title": "t", "material": "Q235B"}, "out_dir": out_dir, "elapsed_s": 1.0,
            "errors": errors or [], "warnings": [], "parts": {}, "drawings": [], "dfm": {}}


def test_run_pipeline_approval_deck_only_and_fail():
    td = _tmp()
    try:
        r = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "u"), confirmed=False,
                               runner_fn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应执行")))
        assert r["need_confirm"] and r["status"] == "needs_input"
        assert not os.path.exists(os.path.join(td, "u", "approval.json"))
        od = os.path.join(td, "a")
        r2 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=od, confirmed=True,
                                runner_fn=lambda p, o, do_drawings=True: _fake_report(o))
        assert r2["ok"] and r2["status"] == "ok"
        ap = json.load(open(os.path.join(od, "approval.json"), encoding="utf-8"))
        assert ap["mode"] == "chat_confirmed" and ap["confirmed"] is True and len(ap["spec_sha256"]) == 64
        # SW 不可用 → deck_only，不伪造成功
        def boom(*a, **k):
            raise RuntimeError("没有检测到正在运行的 SolidWorks，请先启动 SolidWorks")
        r3 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "d"), confirmed=True, runner_fn=boom)
        assert (not r3["ok"]) and r3["status"] == "deck_only" and r3["code"] == "SW_UNAVAILABLE"
        assert "未建模" in r3["text"]
        # 其他异常 → failed
        def boom2(*a, **k):
            raise ValueError("bad geometry")
        r4 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "f"), confirmed=True, runner_fn=boom2)
        assert (not r4["ok"]) and r4["status"] == "failed" and r4["stage"] == "run"
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_read_report_exposes_status_and_risk():
    td = _tmp()
    try:
        with open(os.path.join(td, "report.json"), "w", encoding="utf-8") as f:
            json.dump({"spec": {"title": "t", "material": "Q235B"}, "errors": [], "warnings": [],
                       "status": "ok", "risk": {"score": 0, "level": "low"}, "parts": {}}, f)
        with open(os.path.join(td, "delivery_status.json"), "w", encoding="utf-8") as f:
            json.dump({"status": "ok", "code": None, "risk": {"score": 0, "level": "low"}}, f)
        r = agent.read_report(td)
        assert r["ok"] and r["status"] == "ok" and r["delivery"]["status"] == "ok"
        assert "交付状态" in r["text"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_capabilities_yaml_is_source_and_json_mirror():
    yml = os.path.join(ROOT, "capabilities.yaml")
    js = os.path.join(ROOT, "capabilities.json")
    assert os.path.isfile(yml) and os.path.isfile(js)
    import yaml
    with io.open(yml, encoding="utf-8") as f:
        y = yaml.safe_load(f)
    with io.open(js, encoding="utf-8") as f:
        j = json.load(f)
    assert y == j, "capabilities.yaml 与 capabilities.json 不一致（改完跑 python capabilities.py export）"
    assert capabilities.load() == capabilities.load(yml) == capabilities.load(js)
    # V3.3：30 项；V3.4 新增 5 工具（cad_build/sw_export/drawing_annotate/assembly_op/sw_addins）+ 5 blocked 能力 + 3 项升级
    assert capabilities.matrix()["counts"] == {"total": 63, "verified": 17, "stable": 6, "pilot": 35, "blocked": 5}
    assert capabilities.validate()["ok"] is True
    td = _tmp()
    try:
        out = capabilities.export(yaml_path=os.path.join(td, "c.yaml"), json_path=os.path.join(td, "c.json"))
        assert out["entries"] == 63
        with io.open(out["yaml"], encoding="utf-8") as f:
            assert yaml.safe_load(f) == y
        with io.open(out["json"], encoding="utf-8") as f:
            assert json.load(f) == j
    finally:
        shutil.rmtree(td, ignore_errors=True)


def test_dfm_check_has_status_and_risk():
    import dfm
    good = dfm.check_params({"wall_mm": 2, "edge_dist_mm": 10, "hole_pitch_mm": 20,
                             "fillet_r_mm": 1, "hole_d_mm": 6})
    assert good["overall"] == "pass" and good["status"] == "ok" and good["risk"]["score"] == 0
    bad = dfm.check_params({"wall_mm": 1.0, "edge_dist_mm": 5, "hole_pitch_mm": 8,
                            "fillet_r_mm": 0.2, "hole_d_mm": 6})
    ng = bad["count"]["ng"]
    assert ng >= 4 and bad["overall"] == "ng" and bad["status"] == "needs_input"
    assert bad["risk"]["score"] == min(100, 10 * ng) and bad["risk"]["level"] == "medium"
    assert bad["risk"]["blocking"] is False and bad["risk"]["status"] == "needs_input"
    assert any(f["code"] == "dfm_ng" for f in bad["risk"]["factors"])
    partial = dfm.check_params({"wall_mm": 2})
    assert partial["overall"] == "partial" and partial["status"] == "needs_input"
    assert partial["risk"]["score"] == 0 and partial["risk"]["status"] == "needs_input"   # 未评 ≠ 通过
    md = dfm.render_md(bad)
    assert "风险分：%d/100" % bad["risk"]["score"] in md and "交付状态：needs_input" in md
    err = dfm.check_params("not-a-dict")
    assert err["status"] == "needs_input" and err["risk"]["status"] == "needs_input"
    r = agent.dispatch("dfm_check", {"params": {"wall_mm": 1.0, "edge_dist_mm": 5, "hole_pitch_mm": 8,
                                                 "fillet_r_mm": 0.2, "hole_d_mm": 6}})
    assert r["status"] == "needs_input" and r["risk"]["score"] == bad["risk"]["score"]


def test_review_report_has_status_and_risk():
    import review
    empty = review.weekly_stats(log_path=os.path.join(ROOT, "logs", "__no_such_apply__.log"))
    assert empty["has_data"] is False and empty["status"] == "needs_input"
    assert empty["risk"]["status"] == "needs_input" and empty["risk"]["score"] == 0
    assert "交付状态：needs_input" in review.render_weekly_md(empty)
    td = _tmp()
    try:
        path = os.path.join(td, "apply.log")
        with io.open(path, "w", encoding="utf-8") as f:
            for r in (
                {"time": "2026-12-23T10:00:00", "action": {"type": "sketch_relation"}, "result": {"ok": True, "msg": "ok"}},
                {"time": "2026-12-23T10:01:00", "action": {"type": "rename_feature"}, "result": {"ok": False, "msg": "缺少 name / new_name"}},
                {"time": "2026-12-23T10:02:00", "action": {"type": "sketch_relation"}, "result": {"ok": False, "msg": "必须由人确认（confirm=true）才执行"}},
            ):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        st = review.weekly_stats(log_path=path)
        assert st["total"] == 3 and st["fail"] == 2 and st["status"] == "needs_input"
        assert st["risk"]["score"] == 4 and [f["code"] for f in st["risk"]["factors"]] == ["warning", "warning"]
        assert "风险分：4/100" in review.render_weekly_md(st)
        cmp = review.hit_rate_compare()
        assert cmp["status"] == "ok" and cmp["risk"]["score"] == 0 and cmp["after"]["hit"] == 18
        assert "风险分：0/100" in review.render_compare_md(cmp)
        rep = review.build_report(out_dir=os.path.join(td, "out"), log_path=path)
        assert rep["status"] == "needs_input" and rep["risk"]["score"] == 4
        with io.open(os.path.join(rep["out_dir"], "review_status.json"), encoding="utf-8") as f:
            js = json.load(f)
        assert js["status"] == "needs_input" and js["weekly_status"] == "needs_input" and js["compare_status"] == "ok"
        api = review.api_summary(log_path=path)
        assert api["status"] == "needs_input" and api["risk"]["score"] == 4 and api["weekly"]["status"] == "needs_input"
    finally:
        shutil.rmtree(td, ignore_errors=True)
