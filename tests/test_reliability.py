# -*- coding: utf-8 -*-
"""V3.1 可靠性场景库：43 个确定性场景 = 12 个正常路径 + 31 个故障注入。

借鉴 wzyn20051216/solidworks-automation-skill 的「Tool success != Task success」可靠性场景思路：
每个场景都是「输入 → 期望结果」的确定性断言；故障注入必须被系统明确识别并如实报错/降级
（needs_input / deck_only / failed / CAPABILITY_GAP），不允许静默通过或谎报成功。

用 pytest 跑：
    python -m pytest tests/test_reliability.py -q
单独跑并打印清单：
    python tests/test_reliability.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "knowledge"))

import agent  # noqa: E402
import capabilities  # noqa: E402
import drawing_check  # noqa: E402
import freshness  # noqa: E402
import provenance  # noqa: E402
import risk  # noqa: E402
import runner  # noqa: E402
import tolerance_chain as tc  # noqa: E402
import trust  # noqa: E402

SPEC_FILE = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")
T1 = ("要一个120x80的L型立式支架：底板10mm厚，四个直径11mm的安装孔离板边15mm；立板120x70x10；"
      "一片40x50x8的三角筋板；材料Q345B，表面热镀锌")
PREFLIGHT_GOOD = {"sheet": "A1", "scale": "1:10", "font_h": 3.5, "hole_d": 18, "hole_edge_clear": 35.5,
                  "weld_k": 6, "thin_plate_t": 12, "weld_method": "135", "density": 7850, "first_angle": True}

NORMAL_SCENARIOS = []
FAULT_SCENARIOS = []


def _reg(bucket, name):
    def deco(fn):
        bucket.append((name, fn))
        return fn
    return deco


def normal(name):
    return _reg(NORMAL_SCENARIOS, name)


def fault(name):
    return _reg(FAULT_SCENARIOS, name)


def _pdf(text="120"):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 12)
    c.drawString(72, 700, str(text))
    c.save()
    return buf.getvalue()


def _tmp():
    return tempfile.mkdtemp(prefix="rel_")


# ======================================================================
# 一、12 个正常路径
# ======================================================================
@normal("N01 能力矩阵登记完整且等级合法")
def n01():
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"], v
    m = capabilities.matrix()
    assert m["tools"]["run_pipeline"] == "verified" and m["counts"]["blocked"] >= 3


@normal("N02 capability_matrix 工具返回四级标签与 blocked 清单")
def n02():
    r = agent.dispatch("capability_matrix", {})
    assert r["ok"] and r["status"] == "ok" and r["capability"]["level"] == "stable"
    assert "blocked" in r["text"] and "verified" in r["text"] and "pilot" in r["text"]


@normal("N03 需求完整 → 设计单解析 ok")
def n03():
    r = agent.dispatch("parse_requirement", {"text": T1})
    assert r["ok"] and r["status"] == "ok" and "孔距 90×50" in r["text"]


@normal("N04 需求缺项 → 只列缺失清单（needs_input，不编数）")
def n04():
    r = agent.dispatch("parse_requirement", {"text": "帮我做个支架，底板厚8mm"})
    assert (not r["ok"]) and r["status"] == "needs_input" and ("缺" in r["text"]) and r["spec"] is None


@normal("N05 DFM 合规参数 → pass/ok")
def n05():
    r = agent.dispatch("dfm_check", {"params": {"wall_mm": 2, "edge_dist_mm": 10, "hole_pitch_mm": 20,
                                                 "fillet_r_mm": 1, "hole_d_mm": 6}})
    assert r["ok"] and r["status"] == "ok" and r["report"]["overall"] == "pass"


@normal("N06 DFM 违规参数 → overall ng / needs_input（如实报风险）")
def n06():
    r = agent.dispatch("dfm_check", {"params": {"wall_mm": 1.0, "edge_dist_mm": 5, "hole_pitch_mm": 8,
                                                 "fillet_r_mm": 0.2, "hole_d_mm": 6}})
    assert r["status"] == "needs_input" and r["report"]["overall"] == "ng" and r["report"]["count"]["ng"] > 0


@normal("N07 干净 PDF 交图体检 → 尺寸匹配无漏标错标，追加检查不阻断")
def n07():
    td = _tmp()
    try:
        p = os.path.join(td, "d.pdf")
        with open(p, "wb") as f:
            f.write(_pdf("120"))
        r = agent.dispatch("check_drawing", {"file_path": p, "truth": {"bbox": {"size_mm": {"x": 120.0}}}})
        # 文本层只给了单个尺寸：清单里「公差/粗糙度」「比例」等需人工/警示 → needs_input 属正常
        assert r["ok"] and r["overall"] in ("pass", "warn") and r["status"] in ("ok", "needs_input"), r
        assert r["extra"] == "pass" and r["count"]["fail"] == 0
    finally:
        shutil.rmtree(td, ignore_errors=True)


@normal("N08 图纸追加检查：BOM-气泡对应 + 尺寸链开口 → 两项均 pass")
def n08():
    r = drawing_check.drawing_extra([], {"bom": [{"no": 1}, {"no": 2}, {"no": 3}], "balloons": [1, 2, 3],
                                         "chains": [{"name": "总长", "links": [30, 70]}]})
    by = {i["id"]: i for i in r["items"]}
    assert len(r["items"]) == 4 and r["status"] != "fail"
    assert by["X-BOM-BALLOON"]["status"] == "pass" and by["X-CHAIN"]["status"] == "pass"


@normal("N09 尺寸链极值法 + 均方根法数值正确")
def n09():
    r = tc.check({"name": "总长", "links": [
        {"name": "段1", "nominal": 40, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
        {"name": "段2", "nominal": 30, "tol_plus": 0.03, "tol_minus": 0.03, "dir": 1},
        {"name": "槽", "nominal": 4, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]})
    assert r["ok"] and r["status"] == "ok" and abs(r["nominal"] - 66.0) < 1e-9
    assert abs(r["worst"]["tolerance"] - 0.20) < 1e-9 and abs(r["rss"]["tolerance"] - 0.123288) < 1e-5


@normal("N10 知识库检索命中且带审核状态（不冒充已审核）")
def n10():
    r = agent.dispatch("kb_search", {"query": "焊缝", "limit": 3})
    assert r["ok"] and r["total"] > 0 and r["review_status"]["pending"] >= 0
    assert "已人工审核" in r["text"] and "待人工复核" in r["text"]


@normal("N11 知识库来源核验 + 出图预检 28 项 + 交付门禁 8 道")
def n11():
    kp = agent.dispatch("kb_provenance", {})
    assert kp["ok"] and kp["status"] == "ok" and kp["total"] == 83
    pf = agent.dispatch("preflight_check", {"params": PREFLIGHT_GOOD})
    assert pf["ok"] and pf["status"] == "ok" and pf["pass"] == len(pf["checks"])
    import delivery_gates
    g = delivery_gates.evaluate()
    assert g["total"] == 8 and g["status"] in ("needs_input", "ok") and "gates" in g


@normal("N12 交付落盘：新鲜度通过 → status ok + 清单回读一致")
def n12():
    td = _tmp()
    try:
        before = freshness.snapshot(td)
        rs = time.time()
        with open(os.path.join(td, "report.md"), "w", encoding="utf-8") as f:
            f.write("r")
        rep = {"errors": [], "warnings": [], "dfm": {}}
        fr, rk = runner.compute_delivery(td, rep, rs, before=before)
        assert fr["ok"] and rk["score"] == 0 and rep["status"] == "ok"
        t = trust.Trace("n12")
        t.add("建模 base", "ok", 0.1)
        sd = runner.write_delivery_files(td, rep, trace=t)
        assert sd["status"] == "ok" and sd["code"] is None and freshness.verify_manifest(td)["ok"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ======================================================================
# 二、31 个故障注入
# ======================================================================
@fault("F01 调不存在的工具 → CAPABILITY_GAP，不谎报成功")
def f01():
    r = agent.dispatch("auto_magic_modeler", {})
    assert (not r["ok"]) and r["code"] == "CAPABILITY_GAP" and r["status"] == "failed"


@fault("F02 调 blocked 能力 → 门禁拒绝并给替代路径")
def f02():
    g = capabilities.gate("model.sweep_loft_rib_draft")
    assert (not g["allowed"]) and g["code"] == "CAPABILITY_GAP" and g["alternative"]


@fault("F03 工具参数不是 JSON 对象 → failed")
def f03():
    r = agent.dispatch("agent_help", ["not", "a", "dict"])
    assert (not r["ok"]) and r["status"] == "failed" and "JSON 对象" in r["text"]


@fault("F04 空问题 / 无法匹配 → ok=False + failed，不崩并给可用主题")
def f04():
    r = agent.dispatch("manual_guide", {})
    assert (not r["ok"]) and r["status"] == "failed" and "没匹配到" in r["text"]


@fault("F05 交图体检：文件不存在 → needs_input 明确报错")
def f05():
    r = agent.dispatch("check_drawing", {"file_path": os.path.join(_tmp(), "no_such.pdf")})
    assert (not r["ok"]) and r["status"] == "needs_input" and "文件不存在" in r["text"]


@fault("F06 交图体检：非图纸垃圾文件 → 判定 failed 并带 error")
def f06():
    td = _tmp()
    try:
        p = os.path.join(td, "junk.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("this is not a drawing")
        r = agent.dispatch("check_drawing", {"file_path": p})
        assert r["overall"] == "fail" and r["status"] == "failed"
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F07 BOM 有项但图上缺气泡 → X-BOM-BALLOON fail")
def f07():
    it = drawing_check._extra_bom_balloon({"bom": [{"no": 1}, {"no": 2}], "balloons": [1]})
    assert it["status"] == "fail" and "缺气泡" in it["detail"]


@fault("F08 图上有气泡但 BOM 无此项 → X-BOM-BALLOON fail")
def f08():
    it = drawing_check._extra_bom_balloon({"bom": [{"no": 1}], "balloons": [1, 7]})
    assert it["status"] == "fail" and "无对应 BOM" in it["detail"]


@fault("F09 BOM 项缺序号 → X-BOM-BALLOON fail")
def f09():
    it = drawing_check._extra_bom_balloon({"bom": [{"name": "无序号"}], "balloons": [1]})
    assert it["status"] == "fail"


@fault("F10 同值同上下文重复标注 → X-DUP-DIM warn")
def f10():
    dims = [{"kind": "linear", "page": 1, "value": 50, "context": "50"},
            {"kind": "linear", "page": 1, "value": 50.0, "context": "50"}]
    assert drawing_check._extra_dup_dims(dims)["status"] == "warn"


@fault("F11 标注越出纸面边界 → X-FRAME-BOUNDS fail")
def f11():
    it = drawing_check._extra_frame_bounds([{"xp": 0.99, "yp": 0.5, "raw": "50"}])
    assert it["status"] == "fail"


@fault("F12 尺寸链各段之和 ≠ 总尺寸 → X-CHAIN fail")
def f12():
    it = drawing_check._extra_chains({"chains": [{"name": "总长", "total": 100, "links": [30, 60]}]})
    assert it["status"] == "fail" and "≠" in it["detail"]


@fault("F13 封闭尺寸链（总=各段之和）→ X-CHAIN warn")
def f13():
    it = drawing_check._extra_chains({"chains": [{"name": "总长", "total": 100, "links": [30, 70]}]})
    assert it["status"] == "warn" and "封闭尺寸链" in it["detail"]


@fault("F14 尺寸链含非数值段 → X-CHAIN fail")
def f14():
    it = drawing_check._extra_chains({"chains": [{"name": "x", "links": ["abc"]}]})
    assert it["status"] == "fail"


@fault("F15 公差链缺字段 → needs_input 并列出缺项（不补默认数）")
def f15():
    r = tc.check({"links": [{"name": "A", "nominal": 10}]})
    assert (not r["ok"]) and r["status"] == "needs_input" and r["missing"] == ["A.tol_plus", "A.tol_minus"]


@fault("F16 公差链负公差 → INVALID_CHAIN failed")
def f16():
    r = tc.check({"links": [{"name": "A", "nominal": 10, "tol_plus": -0.1, "tol_minus": 0.1, "dir": 1}]})
    assert r["status"] == "failed" and r["code"] == "INVALID_CHAIN"


@fault("F17 公差链公称尺寸≤0 → failed")
def f17():
    r = tc.check({"links": [{"name": "A", "nominal": 0, "tol_plus": 0.1, "tol_minus": 0.1, "dir": 1}]})
    assert r["status"] == "failed"


@fault("F18 公差链 links 为空 → needs_input")
def f18():
    r = tc.check({"links": []})
    assert (not r["ok"]) and r["status"] == "needs_input"


@fault("F19 公差链入参非对象（None / 字符串）→ needs_input")
def f19():
    assert tc.check(None)["status"] == "needs_input"
    r = agent.dispatch("tolerance_chain_check", {"chain": "{bad json"})
    assert r["status"] == "needs_input"


@fault("F20 输出目录已有旧文件未重写 → 新鲜度门禁拒绝（STALE_ARTIFACT）")
def f20():
    td = _tmp()
    try:
        with open(os.path.join(td, "old.sldprt"), "w", encoding="utf-8") as f:
            f.write("old")
        before = freshness.snapshot(td)
        with open(os.path.join(td, "new.txt"), "w", encoding="utf-8") as f:
            f.write("new")
        r = freshness.check(td, before=before, run_start=time.time() - 10)
        assert (not r["ok"]) and r["code"] == "STALE_ARTIFACT" and "old.sldprt" in r["stale"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F21 空输出目录 / 不存在的目录 → NO_ARTIFACTS / NO_OUTPUT_DIR")
def f21():
    td = _tmp()
    try:
        assert freshness.check(td)["code"] == "NO_ARTIFACTS"
        assert freshness.check(os.path.join(td, "nope"))["code"] == "NO_OUTPUT_DIR"
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F22 文件时间戳早于本轮运行 → STALE_ARTIFACT")
def f22():
    td = _tmp()
    try:
        p = os.path.join(td, "x.bin")
        with open(p, "wb") as f:
            f.write(b"abc")
        old = time.time() - 3600
        os.utime(p, (old, old))
        r = freshness.check(td, before={}, run_start=time.time())
        assert (not r["ok"]) and r["code"] == "STALE_ARTIFACT" and "x.bin" in r["old_mtime"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F23 交付物落盘后被篡改 → 清单回读 MANIFEST_TAMPERED")
def f23():
    td = _tmp()
    try:
        p = os.path.join(td, "part.sldprt")
        with open(p, "wb") as f:
            f.write(b"original")
        freshness.write_manifest(td)
        with open(p, "wb") as f:
            f.write(b"tampered!")
        v = freshness.verify_manifest(td)
        assert (not v["ok"]) and v["code"] == "MANIFEST_TAMPERED" and "part.sldprt" in v["tampered"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F24 交付物被删件 → 清单回读 MANIFEST_MISSING")
def f24():
    td = _tmp()
    try:
        p = os.path.join(td, "part.sldprt")
        with open(p, "wb") as f:
            f.write(b"original")
        freshness.write_manifest(td)
        os.remove(p)
        v = freshness.verify_manifest(td)
        assert (not v["ok"]) and v["code"] == "MANIFEST_MISSING" and "part.sldprt" in v["missing"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F25 没有交付清单 → NO_MANIFEST")
def f25():
    td = _tmp()
    try:
        v = freshness.verify_manifest(td)
        assert (not v["ok"]) and v["code"] == "NO_MANIFEST"
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F26 知识条目被篡改 → 内容指纹不符")
def f26():
    td = _tmp()
    try:
        p = os.path.join(td, "kb.json")
        shutil.copy2(os.path.join(ROOT, "knowledge", "kb.json"), p)
        kb = provenance._load(p)
        kb["entries"][3]["summary"] += "（私自改）"
        provenance._save(kb, p)
        v = provenance.verify(path=p)
        assert (not v["ok"]) and kb["entries"][3]["id"] in v["mismatch"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F27 条目未打标（无指纹）→ unstamped，不假定可信")
def f27():
    td = _tmp()
    try:
        p = os.path.join(td, "kb.json")
        shutil.copy2(os.path.join(ROOT, "knowledge", "kb.json"), p)
        kb = provenance._load(p)
        del kb["entries"][2]["content_sha256"]
        provenance._save(kb, p)
        v = provenance.verify(path=p)
        assert (not v["ok"]) and kb["entries"][2]["id"] in v["unstamped"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F28 审核异常：不填审核人 / 审核不存在条目 → 拒绝")
def f28():
    td = _tmp()
    try:
        p = os.path.join(td, "kb.json")
        shutil.copy2(os.path.join(ROOT, "knowledge", "kb.json"), p)
        assert not provenance.approve("GB-T-14689", "", path=p)["ok"]
        assert not provenance.approve("NO-SUCH-ID", "张工", path=p)["ok"]
        assert provenance.verify(path=p)["reviewed"] == 0
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F29 风险分阻断规则：错误/过期/干涉 → failed 且分数封顶 100")
def f29():
    r = risk.score(errors=["e"] * 20, freshness={"ok": False, "code": "STALE_ARTIFACT", "detail": "旧"})
    assert r["blocking"] and r["status"] == "failed" and r["score"] == 100 and r["level"] == "critical"
    r2 = risk.score(drawing={"extra_checks": {"items": [{"id": "X-BOM-BALLOON", "status": "fail", "detail": "缺气泡"}]}})
    assert r2["blocking"] and r2["status"] == "failed"


@fault("F30 流水线报告带错误 → 落 delivery_blocked.json 并标 failed_stage")
def f30():
    td = _tmp()
    try:
        with open(os.path.join(td, "report.md"), "w", encoding="utf-8") as f:
            f.write("r")
        rep = {"errors": ["建模 base 失败：RPC 服务器不可用"], "warnings": [], "dfm": {}}
        t = trust.Trace("f30")
        t.add("建模 base", "failed", 1.0, "+1 errors")
        t.add("装配", "ok", 0.5)
        runner.compute_delivery(td, rep, time.time() - 5, before={})
        assert rep["status"] == "failed"
        sd = runner.write_delivery_files(td, rep, trace=t)
        assert sd["status"] == "failed" and sd["code"] == "HAS_ERRORS"
        b = json.load(open(os.path.join(td, "delivery_blocked.json"), encoding="utf-8"))
        assert b["failed_stage"] == "建模 base" and b["next_actions"]
    finally:
        shutil.rmtree(td, ignore_errors=True)


@fault("F31 未确认不执行；SW 不可用降级 deck_only；其他异常 failed")
def f31():
    td = _tmp()
    try:
        called = []
        r = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "u"), confirmed=False,
                               runner_fn=lambda *a, **k: called.append(1))
        assert r["need_confirm"] and r["status"] == "needs_input" and not called
        assert not os.path.exists(os.path.join(td, "u", "approval.json"))

        def sw_down(*a, **k):
            raise RuntimeError("连不上 SolidWorks：没有检测到正在运行的 SolidWorks")
        r2 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "d"), confirmed=True, runner_fn=sw_down)
        assert (not r2["ok"]) and r2["status"] == "deck_only" and r2["code"] == "SW_UNAVAILABLE"
        assert "未建模" in r2["text"] and "deck_only" in r2["text"]

        def other(*a, **k):
            raise ValueError("unexpected geometry")
        r3 = agent.run_pipeline(spec_path=SPEC_FILE, out_dir=os.path.join(td, "f"), confirmed=True, runner_fn=other)
        assert (not r3["ok"]) and r3["status"] == "failed" and r3["stage"] == "run"
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ======================================================================
# 三、汇总入口
# ======================================================================
def test_scenario_counts():
    assert len(NORMAL_SCENARIOS) == 12, [n for n, _ in NORMAL_SCENARIOS]
    assert len(FAULT_SCENARIOS) == 31, [n for n, _ in FAULT_SCENARIOS]
    assert len(NORMAL_SCENARIOS) + len(FAULT_SCENARIOS) == 43


def test_normal_paths_12():
    fails = []
    for name, fn in NORMAL_SCENARIOS:
        try:
            fn()
        except Exception as e:
            fails.append("%s: %r" % (name, e))
    assert not fails, fails


def test_fault_injection_31():
    fails = []
    for name, fn in FAULT_SCENARIOS:
        try:
            fn()
        except Exception as e:
            fails.append("%s: %r" % (name, e))
    assert not fails, fails


def test_all_43_scenarios():
    """一次性跑完 43 个场景并核对计数（12 正常 + 31 故障注入）。"""
    ok = 0
    fails = []
    for bucket in (NORMAL_SCENARIOS, FAULT_SCENARIOS):
        for name, fn in bucket:
            try:
                fn()
                ok += 1
            except Exception as e:
                fails.append("%s: %r" % (name, e))
    assert ok == 43 and not fails, fails


if __name__ == "__main__":
    passed, failed = [], []
    for bucket, tag in ((NORMAL_SCENARIOS, "正常"), (FAULT_SCENARIOS, "故障注入")):
        for name, fn in bucket:
            try:
                fn()
                passed.append(name)
                print("[PASS] %s %s" % (tag, name))
            except Exception as e:
                failed.append(name)
                print("[FAIL] %s %s -> %r" % (tag, name, e))
    print("RELIABILITY: %d/%d pass, %d fail" % (len(passed), len(passed) + len(failed), len(failed)))
    sys.exit(1 if failed else 0)
