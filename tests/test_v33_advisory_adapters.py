# -*- coding: utf-8 -*-
"""V3.3 只借思路、不接代码的 3 个项目（按评估建议落地）：
1) CADSmith（许可证未核实，只借思路）→ 实体数值硬校验 solid_metrics（包围盒/体积/面数/实体有效性，
   数值门在视觉评判之前；视觉层 review.visual_llm 仍 blocked）
2) Multi-Agent-CAD（MIT，环境冲突只借思路）→ 五角色评审链 role_review（规划/几何/实现/修复/独立评判者
   + 可审计中间产物 + 修复历史）
3) SOMA（GPL-3.0，不拷代码）→ 只落功能路线图文档，仓库里没有任何 SOMA 代码
STEP 用例需要隔离 venv（venvs/simplecadapi），缺失则 skip 并明示。
"""
import hashlib
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "knowledge"))

import agent  # noqa: E402
import capabilities  # noqa: E402
import role_review as rr  # noqa: E402
import solid_metrics as sm  # noqa: E402
import step_verify as sv  # noqa: E402

SPEC_FILE = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")
ROADMAP = os.path.join(ROOT, "docs", "SOMA_roadmap_功能路线图.md")


def _spec():
    with open(SPEC_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _make_out(tmp_path, name="out"):
    """造一个真实契约能通过的输出目录：report.json + cutlist.json + 3 件 DXF（复用 cutlist 生成）。"""
    import cutlist
    spec = _spec()
    out = tmp_path / name
    cut = out / "cutlist"
    cut.mkdir(parents=True)
    cl = cutlist.build(spec, str(cut), do_nest=False)
    cutlist.dump(cl, str(cut))
    (out / "report.json").write_text(json.dumps({"spec": spec}, ensure_ascii=False), encoding="utf-8")
    return str(out)


def _tamper_hole(out_dir, radius=5.0, fname="C-01_base.dxf"):
    import ezdxf
    p = os.path.join(out_dir, "cutlist", fname)
    doc = ezdxf.readfile(p)
    for e in doc.modelspace():
        if e.dxftype() == "CIRCLE":
            e.dxf.radius = radius
    doc.saveas(p)


# ---------------------------------------------------------------- 隔离 venv 的 STEP 样例
@pytest.fixture(scope="module")
def step_box(tmp_path_factory):
    py = sv.backend_python()
    if not os.path.isfile(py):
        pytest.skip("SimpleCADAPI 隔离 venv 不在：%s（venvs/simplecadapi）" % py)
    d = tmp_path_factory.mktemp("step_v33")
    path = str(d / "box_100x80x10.step").replace("\\", "/")
    code = ("import simplecadapi as sc\n"
            "from simplecadapi.kernel.ocp_export import export_step_shapes\n"
            "b = sc.create_box(100.0, 80.0, 10.0)\n"
            "export_step_shapes([b.wrapped], %r)\n" % path)
    p = subprocess.run([py, "-c", code], capture_output=True, timeout=300)
    if not os.path.isfile(path):
        pytest.skip("SimpleCADAPI 生成样例 STEP 失败：%s" % (p.stderr or b"")[-300:])
    return path


# ---------------------------------------------------------------- 1) 实体数值硬校验（CADSmith 借鉴）
def test_solid_metrics_pass_and_expect(step_box):
    r = sm.check(step_box)
    assert r["ok"] and r["status"] == "ok" and r["code"] is None
    m = r["metrics"]
    assert m["brep_valid"] is True and m["solids"] == 1 and m["faces"] == 6 and m["edges"] == 12 and m["vertices"] == 8
    assert m["bbox_size_mm"] == [100.0, 80.0, 10.0]
    assert abs(m["volume_mm3"] - 80000) < 1e-3 and abs(m["surface_area_mm2"] - 19600) < 1e-3
    assert m["surface_type_counts"] == {"Plane": 6} and m["edge_type_counts"] == {"Line": 12}
    # 硬规则 6 项底线全过（无需给期望）
    assert [c["name"] for c in r["checks"]] == ["brep_valid", "has_solid", "volume_positive", "area_positive",
                                                "bbox_positive", "faces_ge_4"]
    # 视觉层仍 blocked：数值过也不等于视觉过
    assert r["visual_layer"]["status"] == "blocked" and r["visual_layer"]["capability"] == "review.visual_llm"
    assert r["visual_layer"]["allowed"] is False
    txt = sm.render_text(r)
    assert "实体数值校验通过" in txt and "视觉评审层：blocked" in txt and "实体 1，面 6" in txt
    # 带期望全部对上
    r2 = sm.check(step_box, {"bbox_mm": [100, 80, 10], "solids": 1, "faces": 6, "volume_mm3": 80000, "surface_area_mm2": 19600})
    assert r2["ok"] and r2["passed"] == 11 and r2["failed"] == []
    # 允差边界：0.04 mm 在 ±0.05 内通过；0.06 mm 不通过
    assert sm.check(step_box, {"bbox_mm": [100.04, 80, 10]})["ok"]
    r3 = sm.check(step_box, {"bbox_mm": [100.06, 80, 10]})
    assert not r3["ok"] and r3["status"] == "failed" and r3["failed"] == ["bbox_mm"]
    # 期望不符：列出全部失败项，不混成通过
    r4 = sm.check(step_box, {"bbox_mm": [100, 90, 10], "faces": 8, "volume_mm3": 70000})
    assert r4["status"] == "failed" and r4["code"] == "SOLID_METRICS_FAILED"
    assert set(r4["failed"]) == {"bbox_mm", "faces", "volume_mm3"}
    assert "禁止进入视觉评审" in r4["next_step"]
    assert "实体数值校验未通过" in sm.render_text(r4)


def test_solid_metrics_fail_closed(tmp_path, step_box):
    # 未知期望键 / 格式错 → needs_input（不忽略）
    assert sm.check(step_box, {"no_such": 1})["code"] == "UNKNOWN_METRIC"
    assert sm.check(step_box, {"bbox_mm": [1, 2]})["code"] == "BAD_EXPECT"
    assert sm.check(step_box, {"faces": "x"})["code"] == "BAD_EXPECT"
    assert sm.check(step_box, {"volume_mm3": "x"})["code"] == "BAD_EXPECT"
    assert sm.check(step_box, expect="not-a-dict")["code"] == "NEEDS_INPUT"
    # 文件问题：透传 step_verify 的 fail-closed 原因
    junk = tmp_path / "junk.step"
    junk.write_text("not a step", encoding="utf-8")
    r = sm.check(str(junk))
    assert r["status"] == "failed" and r["code"] == "STEP_READ_FAILED"
    r = sm.check(str(tmp_path / "missing.step"))
    assert r["status"] == "needs_input" and r["code"] == "FILE_NOT_FOUND"
    dxf = tmp_path / "x.dxf"
    dxf.write_text("0\nSECTION\n", encoding="utf-8")
    assert sm.check(str(dxf))["code"] == "NOT_STEP"
    # 后端不在 → failed（不降级成通过）
    r = sm.check(step_box, python=str(tmp_path / "no_python.exe"))
    assert r["status"] == "failed" and r["code"] == "BACKEND_UNAVAILABLE"


# ---------------------------------------------------------------- 2) 五角色评审链（Multi-Agent-CAD 借鉴）
def test_role_review_pass_and_audit_files(tmp_path):
    out = _make_out(tmp_path)
    r = rr.review(out)
    assert r["ok"] and r["status"] == "ok" and r["verdict"] == "pass" and r["code"] is None and r["failed"] == []
    assert [x["role"] for x in r["roles"]] == ["planner", "geometry", "executor", "repairer", "judge"]
    assert all(r["role_ok"].values())
    assert r["measures"]["geometry_passed"] == r["measures"]["geometry_total"] >= 22
    assert r["issues"]["initial"] == [] and r["repair"]["resolved"] is True and r["repair"]["rounds_used"] == 0
    assert r["disagreements"] == []
    # 中间产物齐：5 个角色 JSON + 审计报告 + summary
    ad = r["audit_dir"]
    for fn in ("01_planner.json", "02_geometry.json", "03_executor.json", "04_repair_history.json",
               "05_judge.json", "audit_report.md", "summary.json"):
        assert os.path.isfile(os.path.join(ad, fn)), fn
    assert set(r["audit_files"]) == {"01_planner.json", "02_geometry.json", "03_executor.json",
                                     "04_repair_history.json", "05_judge.json", "audit_report.md"}
    # SHA256 清单与实际文件一致（可审计）
    for fn, meta in r["audit_manifest"].items():
        raw = open(os.path.join(ad, fn), "rb").read()
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"] and len(raw) == meta["bytes"], fn
    assert r["audit_manifest"]["audit_report.md"]["sha256"]
    # 规划角色：验收点覆盖契约项目与交付物
    plan = json.load(open(os.path.join(ad, "01_planner.json"), encoding="utf-8"))
    ids = {it["id"] for it in plan["items"]}
    assert {"C-01.bbox_mm", "C-01.hole_d_mm", "C-03.bbox_mm", "ALL.total_kg", "artifact.report.json",
            "artifact.cutlist/C-02_upright.dxf"} <= ids
    assert "C-03.holes_count" in ids and "C-03.hole_d_mm" not in ids    # 筋板无孔：只列孔数项，不硬凑孔径项
    assert plan["item_count"] == len(plan["items"]) and plan["contract_sha256"]
    # 实现角色：清点了 report.json + 3 件 DXF 的存在/字节/SHA256
    exe = json.load(open(os.path.join(ad, "03_executor.json"), encoding="utf-8"))
    assert [a["rel"] for a in exe["artifacts"]] == ["report.json", "cutlist/C-01_base.dxf",
                                                    "cutlist/C-02_upright.dxf", "cutlist/C-03_gusset.dxf"]
    assert all(a["ok"] and a["sha256"] and a["bytes"] > 0 for a in exe["artifacts"])
    # 独立评判者：只吃 out_dir/spec/step_path，独立重测
    judge = json.load(open(os.path.join(ad, "05_judge.json"), encoding="utf-8"))
    assert judge["independent"] is True and judge["received_only"] == ["out_dir", "spec", "step_path"]
    assert judge["verdict"] == "pass" and judge["issues"] == [] and judge["basis"]["contract"]["ok"] is True
    assert len(judge["artifact_fingerprints"]) == 4
    # 审计报告人读版要点
    md = open(os.path.join(ad, "audit_report.md"), encoding="utf-8").read()
    for kw in ("五角色评审审计报告", "结论：**通过**", "独立评判者", "分歧（以评判者为准）", "SHA256"):
        assert kw in md, kw
    # summary.json 落盘与返回值一致
    on_disk = json.load(open(os.path.join(ad, "summary.json"), encoding="utf-8"))
    assert on_disk["verdict"] == "pass" and on_disk["audit_manifest"] == r["audit_manifest"]
    # 文本摘要
    t = rr.render_text(r)
    assert "五角色评审：通过" in t and "judge=ok" in t and "审计目录" in t
    # 再跑一次（目录里已有 role_review/）仍通过：审计目录不干扰量测
    r2 = rr.review(out)
    assert r2["ok"] and r2["verdict"] == "pass" and r2["audit_dir"] == ad


def test_role_review_rejects_tampered(tmp_path):
    out = _make_out(tmp_path)
    assert rr.review(out)["ok"]
    _tamper_hole(out, radius=5.0)          # 孔径 9 → 10 mm
    r = rr.review(out)
    assert not r["ok"] and r["status"] == "failed" and r["verdict"] == "reject" and r["code"] == "JUDGE_REJECTED"
    assert r["role_ok"]["geometry"] is False and r["role_ok"]["executor"] is True and r["role_ok"]["judge"] is False
    assert "C-01.hole_d_mm" in r["failed"] and "C-01.hole_d_mm" in r["issues"]["initial"]
    assert r["issues"]["remaining"] == r["issues"]["initial"]
    assert r["judge"]["verdict"] == "reject" and "C-01.hole_d_mm" in r["judge"]["issues"]
    # 没给修复钩子：修复角色只诊断不改产物，建议写进修复历史
    hist = json.load(open(os.path.join(r["audit_dir"], "04_repair_history.json"), encoding="utf-8"))
    assert hist["resolved"] is False and len(hist["rounds"]) == 1
    rd = hist["rounds"][0]
    assert rd["actions"][0]["action"] == "none" and "孔径" in rd["actions"][0]["detail"]
    assert rd["issues_after"] == rd["issues_before"]
    # 产物未被修复角色改动（只读审计）：DNM 文件 SHA 保持不变
    exe = json.load(open(os.path.join(r["audit_dir"], "03_executor.json"), encoding="utf-8"))
    a = [x for x in exe["artifacts"] if x["rel"] == "cutlist/C-01_base.dxf"][0]
    raw = open(os.path.join(out, "cutlist", "C-01_base.dxf"), "rb").read()
    assert a["sha256"] == hashlib.sha256(raw).hexdigest()
    assert "五角色评审：驳回" in rr.render_text(r) and "C-01.hole_d_mm" in rr.render_text(r)
    md = open(os.path.join(r["audit_dir"], "audit_report.md"), encoding="utf-8").read()
    assert "结论：**驳回**" in md and "JUDGE_REJECTED" in md


def test_role_review_repair_hook_history(tmp_path):
    out = _make_out(tmp_path)
    _tamper_hole(out, radius=5.0)
    calls = []

    def hook(rnd, issues, out_dir):
        calls.append((rnd, [i["id"] for i in issues]))
        _tamper_hole(out_dir, radius=4.5)      # 把孔径改回 φ9
        return [{"issue": "C-01.hole_d_mm", "action": "reset_hole_radius_4.5", "ok": True, "detail": "4 个圆改回 r=4.5"}]

    r = rr.review(out, repair_hook=hook)
    assert r["ok"] and r["verdict"] == "pass" and r["status"] == "ok" and r["code"] is None
    assert calls == [(1, ["C-01.hole_d_mm"])]
    assert r["repair"]["rounds_used"] == 1 and r["repair"]["resolved"] is True and r["repair"]["remaining_count"] == 0
    assert r["issues"]["initial"] == ["C-01.hole_d_mm"] and r["issues"]["remaining"] == []
    # 修复历史：修前/动作/修后 都在 04_repair_history.json
    hist = json.load(open(os.path.join(r["audit_dir"], "04_repair_history.json"), encoding="utf-8"))
    rd = hist["rounds"][0]
    assert rd["issues_before"] == ["C-01.hole_d_mm"] and rd["issues_after"] == [] and rd["resolved"] is True
    assert rd["actions"][0]["action"] == "reset_hole_radius_4.5" and rd["actions"][0]["ok"] is True
    # 修复后独立评判者重新起子进程重测 → 通过
    assert r["judge"]["verdict"] == "pass" and r["role_ok"]["judge"] is True
    # 初始几何角色报了问题、评判者最终通过 → 记分歧（可审计，以评判者为准）
    assert [d["type"] for d in r["disagreements"]] == ["producers_issue_judge_pass"]
    assert "分歧" in rr.render_text(r)


def test_role_review_unresolved_rounds_and_hook_error(tmp_path):
    out = _make_out(tmp_path)
    _tamper_hole(out, radius=5.0)

    def noop_hook(rnd, issues, out_dir):
        return [{"issue": "C-01.hole_d_mm", "action": "retry_failed", "ok": False, "detail": "第 %d 轮没修好" % rnd}]

    r = rr.review(out, repair_hook=noop_hook, max_rounds=2)
    assert not r["ok"] and r["verdict"] == "reject" and r["code"] == "JUDGE_REJECTED"
    assert r["repair"]["rounds_used"] == 2 and r["repair"]["resolved"] is False
    assert r["repair"]["remaining_count"] == 1 and r["issues"]["remaining"] == ["C-01.hole_d_mm"]
    hist = json.load(open(os.path.join(r["audit_dir"], "04_repair_history.json"), encoding="utf-8"))
    assert [rd["round"] for rd in hist["rounds"]] == [1, 2]
    assert all(rd["issues_after"] == ["C-01.hole_d_mm"] and rd["resolved"] is False for rd in hist["rounds"])
    assert "仍有 1 项未解决" in hist["note"]
    # max_rounds=0：不尝试修复，只留问题单
    r0 = rr.review(out, max_rounds=0)
    assert not r0["ok"] and r0["repair"]["rounds_used"] == 0
    hist0 = json.load(open(os.path.join(r0["audit_dir"], "04_repair_history.json"), encoding="utf-8"))
    assert hist0["rounds"] == [] and "max_rounds=0" in hist0["note"]
    # 修复钩子自己抛异常：要留痕 hook_error，不许静默吞掉
    out2 = _make_out(tmp_path, "out2")
    _tamper_hole(out2, radius=5.0)

    def bad_hook(rnd, issues, out_dir):
        raise RuntimeError("修复接口炸了")

    r2 = rr.review(out2, repair_hook=bad_hook, max_rounds=1)
    assert not r2["ok"] and r2["verdict"] == "reject"
    h2 = json.load(open(os.path.join(r2["audit_dir"], "04_repair_history.json"), encoding="utf-8"))
    assert h2["rounds"][0]["actions"][0]["action"] == "hook_error" and "修复接口炸了" in h2["rounds"][0]["actions"][0]["detail"]


def test_role_review_inputs_and_step_gate(tmp_path, step_box):
    # 输入不完整：目录不存在 / 无 report.json / 设计单不全 / 轮次越界 → needs_input，不跑
    r = rr.review(str(tmp_path / "nope"))
    assert r["status"] == "needs_input" and r["code"] == "NO_OUTPUT_DIR" and r["verdict"] is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert rr.review(str(empty))["code"] == "NO_SPEC"
    assert rr.review(str(tmp_path / "nope"), max_rounds=9)["code"] == "NO_OUTPUT_DIR"
    out = _make_out(tmp_path)
    assert rr.review(out, max_rounds=9)["code"] == "BAD_ROUNDS"
    assert rr.review(out, max_rounds=-1)["code"] == "BAD_ROUNDS"
    assert rr.review(out, spec={"title": "x"})["code"] == "CONTRACT_INCOMPLETE"
    # 给 STEP：几何角色加实体数值门，通过 → 仍 pass；数值门结果写进 02_geometry.json
    r2 = rr.review(out, step_path=step_box)
    assert r2["ok"] and r2["verdict"] == "pass" and r2["failed"] == []
    geo = json.load(open(os.path.join(r2["audit_dir"], "02_geometry.json"), encoding="utf-8"))
    assert geo["solid_metrics"]["ok"] and geo["solid_metrics"]["metrics"]["faces"] == 6
    assert r2["judge"]["basis"]["solid_metrics"] == {"ok": True, "failed": []}
    # STEP 数值门不过 → 几何角色报 STEP 问题、评判者驳回（即使 DXF 契约全对）
    junk = tmp_path / "bad.step"
    junk.write_text("not a step", encoding="utf-8")
    r3 = rr.review(out, step_path=str(junk))
    assert not r3["ok"] and r3["code"] == "JUDGE_REJECTED" and "STEP.measure" in r3["failed"]
    assert r3["role_ok"]["geometry"] is False and r3["judge"]["verdict"] == "reject"


def test_role_review_cli(tmp_path):
    out = _make_out(tmp_path)
    p = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "role_review.py"), out, "--json"],
                       capture_output=True, text=True, encoding="utf-8", timeout=180, cwd=ROOT)
    assert p.returncode == 0, p.stderr[-400:]
    j = json.loads(p.stdout)
    assert j["ok"] and j["verdict"] == "pass" and [x["role"] for x in j["roles"]][-1] == "judge"
    # 篡改后 → 退出码 2
    _tamper_hole(out, radius=5.0)
    p2 = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "role_review.py"), out, "--json"],
                        capture_output=True, text=True, encoding="utf-8", timeout=180, cwd=ROOT)
    assert p2.returncode == 2
    j2 = json.loads(p2.stdout)
    assert j2["verdict"] == "reject" and j2["code"] == "JUDGE_REJECTED"
    # 纯文本模式给出人读摘要与审计报告路径
    p3 = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "role_review.py"), out],
                        capture_output=True, text=True, encoding="utf-8", timeout=180, cwd=ROOT)
    assert p3.returncode == 2 and "五角色评审：驳回" in p3.stdout and "审计报告：" in p3.stdout


# ---------------------------------------------------------------- 3) SOMA：只作路线图，不进代码
def test_soma_roadmap_only_no_code():
    assert os.path.isfile(ROADMAP), "缺 docs/SOMA_roadmap_功能路线图.md"
    md = open(ROADMAP, encoding="utf-8").read()
    for kw in ("GPL-3.0", "不拷贝", "只作路线图", "参数滑块", "爆炸", "剖面", "FEM", "导出"):
        assert kw in md, kw
    # 路线图明确「不是已实现能力」：逐项标现状
    assert "现状" in md and "排期" in md.lower() or "优先级" in md
    # 仓库源码里不出现从 SOMA 拷来的模块/引用（只有路线图文档与说明文字可提 SOMA）
    for sub in ("pipeline", "knowledge", "rules"):
        d = os.path.join(ROOT, sub)
        for fn in os.listdir(d):
            if fn.endswith((".py", ".json", ".yaml", ".yml")):
                txt = open(os.path.join(d, fn), encoding="utf-8", errors="ignore").read()
                assert "import soma" not in txt.lower() and "from soma" not in txt.lower(), fn


# ---------------------------------------------------------------- 工具登记、能力矩阵、版本
def test_capabilities_v33_registration():
    m = capabilities.matrix()
    assert m["counts"] == {"total": 61, "verified": 17, "stable": 5, "pilot": 33, "blocked": 6}   # V3.8 候选/门禁 +3
    assert capabilities.tool_level("solid_metrics") == "pilot"
    assert capabilities.tool_level("role_review") == "pilot"
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"] and len(agent.TOOL_SPECS) == 49
    assert capabilities.gate("solid_metrics")["allowed"] is True and capabilities.gate("role_review")["allowed"] is True
    assert capabilities.gate("review.visual_llm")["allowed"] is False      # 视觉评审仍 blocked
    import yaml
    y = yaml.safe_load(open(os.path.join(ROOT, "capabilities.yaml"), encoding="utf-8"))
    assert y["version"] == "2.0"
    lim = [e for e in y["entries"] if e["id"] == "review.visual_llm"][0]
    assert lim["level"] == "blocked" and "solid_metrics" in lim["evidence"]


def test_agent_dispatch_v33(tmp_path, step_box):
    r = agent.dispatch("solid_metrics", {"file_path": step_box, "expect": {"bbox_mm": [100, 80, 10], "faces": 6}})
    assert r["ok"] and r["status"] == "ok" and r["capability"] == {"id": "solid_metrics", "level": "pilot"}
    assert "实体数值校验通过" in r["text"] and r["visual_layer"]["status"] == "blocked"
    r = agent.dispatch("solid_metrics", {"file_path": step_box, "expect": {"bbox_mm": [1, 2, 3]}})
    assert not r["ok"] and r["status"] == "failed"
    r = agent.dispatch("solid_metrics", {"file_path": step_box, "expect": "{bad"})
    assert r["status"] == "needs_input"
    out = _make_out(tmp_path)
    r = agent.dispatch("role_review", {"out_dir": out, "max_rounds": 1})
    assert r["ok"] and r["status"] == "ok" and r["capability"] == {"id": "role_review", "level": "pilot"}
    assert r["verdict"] == "pass" and "五角色评审：通过" in r["text"]
    assert agent.dispatch("role_review", {"out_dir": out, "spec": "{bad"})["status"] == "needs_input"
    _tamper_hole(out, radius=5.0)
    r2 = agent.dispatch("role_review", {"out_dir": out})
    assert not r2["ok"] and r2["status"] == "failed" and r2["verdict"] == "reject"
    assert agent.dispatch("role_review", {"out_dir": str(tmp_path / "nope")})["status"] == "needs_input"


def test_mcp_version_v33():
    import agent_mcp
    assert agent_mcp.SERVER_VERSION == "3.10.0"
    assert "solid_metrics" in agent_mcp.INSTRUCTIONS and "role_review" in agent_mcp.INSTRUCTIONS
    assert open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip() == "3.10.0"
