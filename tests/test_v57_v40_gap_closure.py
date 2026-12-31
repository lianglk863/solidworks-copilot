# -*- coding: utf-8 -*-
"""V4.0 五项硬差距补齐的离线契约测试（L1）。

真机/实跑证据（L2）见：
- D:/deliverables/solidworks-copilot补齐/2026-12-29/_b123d_bench_full.log
- D:/deliverables/solidworks-copilot补齐/2026-12-29/_vlm_verify/
- D:/deliverables/solidworks-copilot补齐/2026-12-29/_sw_native_ext_verify/SW2023_原生扩展实机验证.json
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
PIPE = os.path.join(ROOT, "pipeline")
if PIPE not in sys.path:
    sys.path.insert(0, PIPE)

import agent            # noqa: E402
import agent_mcp        # noqa: E402
import capabilities     # noqa: E402
import b123d_route      # noqa: E402
import vlm_review       # noqa: E402
import sw_native_ext    # noqa: E402


EVIDENCE = r"D:/deliverables/solidworks-copilot补齐/2026-12-29"


def test_v40_version_and_capability_counts():
    assert open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip() == "4.3.0"
    assert agent_mcp.SERVER_VERSION == "4.3.0"
    m = capabilities.matrix()
    assert m["counts"] == {"total": 87, "verified": 63, "stable": 22, "pilot": 0, "blocked": 2}
    assert len(agent.TOOL_SPECS) == 57 and len(agent.tool_schemas()) == 57
    assert capabilities.validate()["ok"]
    c = capabilities.verify_contract()
    assert c["ok"] and c["issues"] == [] and c["verified_with_evidence"] == 63


def test_v40_new_tools_registered_and_verified():
    new_tools = ("b123d_code_route", "vlm_review", "sw_hole_wizard", "sw_native_features",
                 "sw_derived_view", "license_check")
    names = {s["name"] if isinstance(s, dict) else s for s in agent.TOOL_SPECS}
    for t in new_tools:
        assert t in names
        assert capabilities.tool_level(t) == "verified"
    for cid in ("model.sweep_loft", "model.hole_wizard", "model.threaded_hole", "review.visual_llm",
                "model.rib_draft", "drawing.view_derived", "commercial.license_gate", "sandbox.wsl_docker"):
        assert capabilities.get(cid)["level"] == "verified"
    blocked = {e["id"] for e in capabilities.entries() if e.get("level") == "blocked"}
    assert blocked == {"addin.licensed_modules", "drawing.dimxpert_center_symbols"}


def test_v40_build123d_route_ast_whitelist_and_benchmark(tmp_path):
    # 禁用危险导入与内建
    bad = b123d_route.compile_code("import os\nBOX = Box(1, 1, 1)\n", str(tmp_path / "bad.step"))
    assert not bad.get("ok") and bad.get("code") != ""
    bad2 = b123d_route.compile_code("BOX = eval('1+1')\n", str(tmp_path / "bad2.step"))
    assert not bad2.get("ok")
    # 5 个基准 raw 全通过内核编译（measure_only 不触发外部 VLM 服务）
    b = b123d_route.run_benchmark(out_dir=str(tmp_path / "bench"), measure_only=True)
    assert b["raw_compiled"] == 5 and b["total"] == 5 and b["raw_hit_rate"] == pytest.approx(1.0)


def test_v40_vlm_normalize_fail_closed():
    out, warns = vlm_review._normalize({"visible_features": ["hole"], "defects": [], "confidence": 0.0})
    assert out["defects"] == [] and out["confidence"] == 0.0
    out2, warns2 = vlm_review._normalize({"defects": "looks broken"})
    assert out2 is None and "DEFECTS_NOT_LIST" in warns2
    # V4.1：渲染图不可证实的 crack 被确定性过滤，不再产生假高严重度
    out3, warns3 = vlm_review._normalize({"defects": [{"type": "crack", "severity": "high"}]})
    assert out3["defects"] == [] and "CONFIDENCE_INVALID" in warns3
    assert out3["filtered_findings"][0]["code"] == "VLM_UNVERIFIABLE_FILTERED"
    assert vlm_review._extract_json("prefix {\"a\": 1} suffix") == {"a": 1}


def test_v40_sw_native_ext_constants_and_gap():
    assert sw_native_ext.SW_END_THROUGH_ALL == 1
    assert sw_native_ext.SW_FM_SWEEP_THREAD == 87
    assert sw_native_ext.ISO_COARSE["M8"] == (1.25, 6.8)
    # V4.1：rib/draft 已由原生草图带拔模拉伸 + InsertMultiFaceDraft 落地，不再返回 CAPABILITY_GAP
    assert callable(sw_native_ext.draft_native) and callable(sw_native_ext.rib_draft_native)
    assert sw_native_ext.native_features({"op": "rib"})["code"] != "CAPABILITY_GAP"
    assert sw_native_ext.native_features({"op": "draft"})["code"] != "CAPABILITY_GAP"
    assert sw_native_ext.threaded_hole({"size": "M99"})["code"] == "THREAD_SPEC_UNSUPPORTED"


@pytest.mark.skipif(not os.path.isfile(os.path.join(EVIDENCE, "_sw_native_ext_verify", "SW2023_原生扩展实机验证.json")),
                    reason="本机 L2 实机证据不存在")
def test_v40_sw2023_l2_evidence_present():
    p = os.path.join(EVIDENCE, "_sw_native_ext_verify", "SW2023_原生扩展实机验证.json")
    d = json.load(open(p, encoding="utf-8"))
    assert d["sw_revision"] == "31.1.0"
    assert d["all_ops_ok"] and d["all_reopen_ok"]
    assert d["auto_release_allowed"] is False
    bench = os.path.join(EVIDENCE, "_b123d_bench_full.log")
    assert os.path.isfile(bench)
    b = json.load(open(bench, encoding="utf-8"))
    assert b["raw_compiled"] == b["total"] == 5 and b["raw_hit_rate"] == pytest.approx(1.0)
