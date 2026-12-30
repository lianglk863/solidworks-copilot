# -*- coding: utf-8 -*-
"""V4.1 收口测试：筋/拔模、派生视图、视觉误报过滤、Windows WSL Docker、商用授权门禁。"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, sandbox_exec as sb, sw_license_gate, sw_native_ext, vlm_review  # noqa: E402
try:
    from pipeline import sw_derived_views  # noqa: E402
except ImportError:
    sw_derived_views = None


def test_v41_native_routes_registered():
    assert callable(sw_native_ext.draft_native)
    assert callable(sw_native_ext.rib_draft_native)
    assert "draft" in sw_native_ext.native_features.__doc__
    assert "rib_draft" in sw_native_ext.native_features.__doc__


def test_v41_agent_tools_registered():
    names = {t["name"] for t in agent.TOOL_SPECS}
    assert {"sw_derived_view", "license_check", "sw_native_features"} <= names
    assert sw_license_gate.check_commercial_use("cad_recode", True)["code"] == "UPSTREAM_LICENSE_BLOCKED"
    assert sw_license_gate.check_commercial_use("addin.simulation", True)["code"] == "LICENSE_REQUIRED"
    assert sw_license_gate.check_commercial_use("cad_recode", False)["ok"] is True
    assert agent.tool_license_check("vggt_1b_weights", True)["auto_release_allowed"] is False


def test_v41_license_audit_completeness():
    a = sw_license_gate.audit()
    assert a["ok"] and a["summary"]["restricted_total"] >= 11
    ids = {e["id"] for e in a["restricted"]}
    assert {"cad_recode", "addin.simulation", "addin.motion", "addin.flow_simulation",
            "addin.plastics", "solidworks_host", "vggt_1b_weights"} <= ids
    for e in a["restricted"]:
        assert e["commercial_allowed"] is False
        assert e["authorization"] and e["alternative"]


def test_v41_vlm_false_positive_filter():
    raw = [
        {"type": "crack", "severity": "high", "confidence": 0.0, "description": "假裂纹"},
        {"type": "missing component", "severity": "high", "confidence": 0.0, "description": "假缺件"},
        {"type": "missing_hole", "severity": "high", "confidence": 0.9, "description": "真缺孔"},
        {"type": "wrong_hole_count", "severity": "high", "confidence": 0.3, "description": "低置信"},
    ]
    kept, filt = vlm_review._filter_findings(raw)
    assert len(kept) == 2
    assert {d["type"] for d in kept} == {"missing_hole", "wrong_hole_count"}
    assert [d["severity"] for d in kept] == ["high", "low"]
    codes = {f["code"] for f in filt}
    assert "VLM_UNVERIFIABLE_FILTERED" in codes and "VLM_LOW_CONFIDENCE_HIGH_DOWNGRADED" in codes


def test_v41_wsl_docker_path_conversion():
    assert sb._win_to_wsl("E:/sw_gap_probe/_v41_docker") == "/mnt/e/sw_gap_probe/_v41_docker"
    assert sb._win_to_wsl(r"C:\Users\zhang\work") == "/mnt/c/Users/zhang/work"
    argv = sb.build_docker_argv("sw-sandbox:py312-ocp801", "E:/repo/pipeline", "E:/tmp/work")
    assert argv[0] == "docker" and "--network=none" in argv and "--read-only" in argv


@pytest.mark.skipif(os.name != "nt", reason="SW2023 .drwdot 模板仅 Windows 本机安装")
def test_v41_derived_views_module():
    assert sw_derived_views is not None
    assert callable(sw_derived_views.derived_views)
    tpl = sw_derived_views.find_template()
    assert tpl and tpl.endswith(".drwdot")


def test_v41_sw2023_l2_evidence_if_present():
    p = os.path.join(ROOT, "_v41_verify", "v41_native_verify.json")
    if os.path.isfile(p):
        d = json.load(open(p, encoding="utf-8"))
        assert d.get("draft", {}).get("ok") is True
        assert d.get("rib_draft", {}).get("ok") is True
        assert d["rib_draft"]["reopen"]["draft_enabled"] is True
    pv = os.path.join(ROOT, "_v41_verify", "v41_derived_verify.json")
    if os.path.isfile(pv):
        d = json.load(open(pv, encoding="utf-8"))
        assert d.get("ok") is True
        assert set(d["verified"].values()) == {True}
        assert {2, 3, 5} <= {v["type"] for v in d["views"]}
