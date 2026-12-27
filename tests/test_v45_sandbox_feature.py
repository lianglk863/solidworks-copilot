# -*- coding: utf-8 -*-
"""V3.11 沙箱→可编辑特征树回退路径回归（4 项）。

验证 B/C 矛盾 1 的回退阶梯：
  L1 沙箱 trace → cadcmd/1 generic_csg → 主内核重编译体积交叉校验（≤0.005）
     → candidate_fc 原生 Part::Box/Cylinder/Cut 特征树（编辑联动 + undo/redo）
  L2 不可表达（cutThruAll / sphere / .val() 原始形）或校验/体积不过 → 降级 STEP 候选，不冒充可编辑
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, gen_adapter, sandbox_exec as sb, sandbox_feature as sf  # noqa: E402

GOOD_CQ = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(100, 60, 10).faces('>Z').workplane().circle(15).cutBlind(-5)\n"
    "r = cq.Workplane('XY').cylinder(8, 30)\n"
    "result = w.cut(r)\n"
)
ANALYTIC_MM3 = 100 * 60 * 10 - 3.141592653589793 * 15 ** 2 * 5 - 3.141592653589793 * 8 ** 2 * 5

THRUALL_CQ = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(60, 40, 10).faces('>Z').workplane().circle(5).cutThruAll()\n"
    "result = w\n"
)
SPHERE_CQ = (
    "import cadquery as cq\n"
    "result = cq.Workplane('XY').box(40, 40, 10).union(cq.Workplane('XY').sphere(8))\n"
)
VAL_CQ = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(30, 20, 10)\n"
    "result = w.val()\n"
)


def test_sandbox_trace_rebuilds_editable_fcstd(tmp_path):
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="v45")
    assert r["ok"] and r.get("trace_ok") is True
    assert [t["op"] for t in r["trace"]] == ["ADD_BOX", "CUT_CYL", "CUT_CYL"]
    assert r["trace"][0]["size"] == [100.0, 60.0, 10.0]

    rb = sf.rebuild(r, out_dir=str(tmp_path / "feat"), name="v45", to_fcstd=True)
    assert rb["ok"] and rb["status"] == "ok" and rb["program_source"] == "sandbox_trace_rebuilt"
    assert [c["op"] for c in rb["program"]["commands"]] == ["BUILD_TEMPLATE", "ADD_BOX", "CUT_CYL", "CUT_CYL"]
    vc = rb["volume_check"]
    assert vc["ok"] is True and vc["relative_diff"] < 0.005
    assert abs(vc["compile_mm3"] - ANALYTIC_MM3) < 1.0 and abs(vc["sandbox_mm3"] - ANALYTIC_MM3) < 1.0

    fr = rb["fcstd"]
    assert fr["ok"] is True and fr["step_verify"]["ok"] is True, fr
    assert fr["parametric"]["ok"] is True and fr["parametric"]["undo_mode"] == 1
    assert fr["parametric"]["native_feature_count"] >= 3
    assert fr["parametric"]["expression_count"] >= 9
    assert os.path.isfile(fr["fcstd"]) and os.path.getsize(fr["fcstd"]) > 2000
    # 编辑联动铁证：op00_lx 100→125（+25×60×10=+15000 mm³），undo 还原、redo 再改回
    assert "55460.4" in fr["text"] and "70460.4" in fr["text"], fr["text"]
    assert rb["auto_release_allowed"] is False


def test_unrepresentable_trace_falls_back_to_step_candidate(tmp_path):
    for code, name in ((THRUALL_CQ, "thru"), (SPHERE_CQ, "sph"), (VAL_CQ, "val")):
        r = sb.execute_cadquery(code, out_dir=str(tmp_path / "sbx"), name=name)
        assert r["ok"] is True and r.get("trace_ok") is False, (name, r.get("code"))
        assert r.get("trace") is None
        rb = sf.rebuild(r, out_dir=str(tmp_path / "feat"), name=name)
        assert rb["ok"] is False and rb["status"] == "fallback_step"
        assert rb["code"] == "SANDBOX_TRACE_MISSING"
        assert rb["program"] is None and rb["program_source"] == "sandbox_step"
        assert rb["step"] == r["step"] and os.path.isfile(rb["step"])
        assert "L2" in rb["text"] and rb["auto_release_allowed"] is False


def test_trace_validation_and_volume_mismatch_fail_closed(tmp_path):
    # 1) CUT 先于 ADD → 校验拒（CUT_BEFORE_BASE）
    p = sf.program_from_trace([{"op": "CUT_BOX", "size": [10, 10, 10], "center": [0, 0, 0]}])
    assert p["ok"] is False and p["code"] == "SANDBOX_TRACE_NOT_REPRESENTABLE"
    assert p["violation"]["code"] == "CUT_BEFORE_BASE"
    # 2) 非白名单图元
    p2 = sf.program_from_trace([{"op": "ADD_SPHERE", "radius": 5, "center": [0, 0, 0]}])
    assert p2["ok"] is False and p2["code"] == "SANDBOX_TRACE_NOT_REPRESENTABLE"
    # 3) 空/非列表 trace
    assert sf.program_from_trace([])["code"] == "SANDBOX_TRACE_NOT_REPRESENTABLE"
    assert sf.program_from_trace("x")["code"] == "SANDBOX_TRACE_NOT_REPRESENTABLE"
    # 4) 无有效沙箱结果
    assert sf.rebuild({})["code"] == "SANDBOX_RESULT_REQUIRED"
    # 5) 体积对不上（篡改沙箱自报体积）→ 不冒充可编辑，降级 STEP 候选
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="vm")
    tampered = dict(r)
    tampered["stats"] = dict(r["stats"], volume_mm3=r["stats"]["volume_mm3"] * 2.0)
    rb = sf.rebuild(tampered, out_dir=str(tmp_path / "feat"), name="vm")
    assert rb["ok"] is False and rb["code"] == "SANDBOX_VOLUME_MISMATCH"
    assert rb["program"] is None and rb["program_source"] == "sandbox_step"
    assert rb["volume_check"]["ok"] is False and rb["volume_check"]["relative_diff"] > 0.45


def test_upstream_and_agent_expose_feature_rebuild(tmp_path):
    # gen_adapter：可重建 → program 直接出可编辑程序；不可表达 → 降级 STEP 候选并标码
    gen_adapter.register_backend("cad_recode", lambda _o: {"cadquery_code": GOOD_CQ},
                                 backend_kind="http_cadquery_v1.5")
    try:
        ok = gen_adapter.propose_from_upstream(
            "cad_recode", {}, allow_upstream=True, out_dir=str(tmp_path / "up_ok"),
            config_path="", allow_sandbox=True)
        assert ok["ok"] is True and ok["program_source"] == "sandbox_trace_rebuilt", ok.get("text")
        assert ok["program"]["template"] == "generic_csg"
        assert ok["volume_check"]["ok"] is True
        assert ok["editable_rebuild"]["ok"] is True
        assert ok["auto_release_allowed"] is False
    finally:
        gen_adapter.unregister_backend("cad_recode")

    gen_adapter.register_backend("cad_recode", lambda _o: {"cadquery_code": SPHERE_CQ},
                                 backend_kind="http_cadquery_v1.5")
    try:
        fb = gen_adapter.propose_from_upstream(
            "cad_recode", {}, allow_upstream=True, out_dir=str(tmp_path / "up_fb"),
            config_path="", allow_sandbox=True)
        assert fb["ok"] is True and fb["program_source"] == "sandbox_step"
        assert fb["program"] is None and fb["editable_rebuild"]["ok"] is False
        assert fb["editable_rebuild"]["code"] == "SANDBOX_TRACE_MISSING"
        assert "降级为 STEP 候选" in fb["text"]
    finally:
        gen_adapter.unregister_backend("cad_recode")

    # agent 工具：sandbox_execute 结果里直接给 feature_program 与回退说明
    r = agent.dispatch("sandbox_execute", {"code": GOOD_CQ, "out_dir": str(tmp_path / "ag")})
    assert r["ok"] is True and r["feature_rebuild"]["available"] is True
    assert r["feature_program"]["template"] == "generic_csg"
    assert "candidate_delivery" in r["feature_rebuild"]["how"]
    bad = agent.dispatch("sandbox_execute", {"code": THRUALL_CQ, "out_dir": str(tmp_path / "ag2")})
    assert bad["ok"] is True and bad["feature_rebuild"]["available"] is False
    assert bad["feature_rebuild"]["code"] == "SANDBOX_TRACE_MISSING"
    assert "feature_program" not in bad and "L2" in bad["feature_rebuild"]["how"]


def test_sandbox_rebuilt_program_runs_candidate_delivery(tmp_path):
    """L1 全程：沙箱 trace → 可编辑程序 → candidate_delivery 出 STEP/FCStd/图纸/清单。"""
    from pipeline import delivery_package as dp
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="v45d")
    rb = sf.rebuild(r, out_dir=str(tmp_path / "feat"), name="v45d")
    assert rb["ok"] and rb["program_source"] == "sandbox_trace_rebuilt"
    d = dp.build_delivery(rb["program"], out_dir=str(tmp_path / "deliv"), name="sbx_deliv")
    assert d["ok"] is True, d.get("text")
    st = d["stages"]
    assert st["kernel_compile"]["ok"] and st["editable_fcstd"]["ok"] and st["volume_consistency"]["ok"]
    dr = st["drawing"]
    assert dr["ok"] is True and dr["gate"]["ok"] is True
    assert dr["gate"]["bom_ok"] is True and dr["gate"]["bom_min"] == 1 and dr["bom_count"] == 1
    assert dr["gate"]["views_ok"] is True and dr["gate"]["dimensions_ok"] is True
    for k in ("drawing_dxf", "drawing_svg", "drawing_pdf", "compile_step", "fcstd"):
        assert os.path.isfile(d["artifacts"][k]) and os.path.getsize(d["artifacts"][k]) > 1000
    assert d.get("manifest") and os.path.isfile(d["manifest"])
