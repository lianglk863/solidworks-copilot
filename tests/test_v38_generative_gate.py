# -*- coding: utf-8 -*-
"""V3.8 生成式候选与四段式门禁实测单测。"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import capabilities  # noqa: E402
from pipeline import agent, agent_mcp, cad_candidate, gated_pipeline, gen_adapter  # noqa: E402

PHOTO = r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg"
OUT = os.path.join(ROOT, "_v38_verify")
MEASURE = os.path.join(OUT, "v38_measure.json")
TRACE = os.path.join(OUT, "pipeline", "pipeline_trace.json")
_VIEWS = [os.path.join(OUT, "pipeline", "candidates", x + "_front.png")
          for x in ("cand_00", "cand_01", "cand_02")]


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_v38_registration_and_capabilities():
    assert open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip() == "3.16.0"
    assert agent_mcp.SERVER_VERSION == "3.16.0"
    assert len(agent.TOOL_SPECS) == 51 and len(agent.tool_schemas()) == 51
    m = capabilities.matrix()
    assert m["counts"] == {"total": 63, "verified": 17, "stable": 6, "pilot": 34, "blocked": 6}
    assert capabilities.validate([t["name"] for t in agent.TOOL_SPECS])["ok"]
    assert set(("upstream_catalog", "cad_candidate_propose", "gated_pipeline")) <= set(agent._TOOLS)


def test_v38_upstream_catalog_honest_degradation():
    cat = gen_adapter.upstream_catalog()
    assert cat["ok"] and len(cat["models"]) == 4
    assert set(("cad_recode", "unicad_mllm", "vggt_cad", "vggt")) <= set(m["id"] for m in cat["models"])
    probe = cat["runtime_probe"]
    assert probe["clean_rerender_benchmark"] is True
    assert probe["shop_phone_domain_shift"] == "unverified"
    assert not any(x["ready"] for x in probe["models"].values())
    vg = [m for m in cat["models"] if m["id"] == "vggt_cad"][0]
    assert abs(vg["published_invalid_rate"] - 0.3020) < 1e-6
    unavailable = gen_adapter.propose_from_upstream("cad_recode")
    assert unavailable["status"] == "needs_adapter" and unavailable["code"] == "UPSTREAM_UNAVAILABLE"
    assert unavailable["auto_release_allowed"] is False
    unsafe = gen_adapter.propose_from_upstream(
        "cad_recode", allow_upstream=True, infer_fn=lambda _: "import cadquery as cq")
    assert unsafe["code"] == "UNSAFE_CODE_REJECTED"
    assert gen_adapter.propose_from_upstream("unknown_model")["code"] == "UNKNOWN_UPSTREAM_MODEL"


def test_v38_cadcmd_compile_and_bounded_repair(tmp_path):
    prog = cad_candidate.default_program("drum_screen")
    prog["commands"].append({"op": "ADD_FRONT_DOOR", "params": dict(cad_candidate.DOOR_DEFAULTS)})
    v = cad_candidate.validate_program(prog)
    assert v["ok"]
    out = cad_candidate.execute_with_repair(prog, out_dir=str(tmp_path), name="cand", export=True)
    assert out["ok"] and out["raw_ok"] and not out["repaired"]
    assert os.path.isfile(out["final"]["step"]) and os.path.isfile(out["final"]["glb"])
    assert out["final"]["kernel"]["step_roundtrip"]["ok"]
    assert out["final"]["kernel"]["solids"] >= 5
    bad = cad_candidate.default_program("drum_screen")
    bad["commands"].insert(0, {"op": "PARAM", "name": "shell_len", "value": -99999})
    bad["commands"].append({"op": "NO_SUCH_OP"})
    r = cad_candidate.execute_with_repair(bad, out_dir=str(tmp_path), name="repaired", export=True)
    assert r["ok"] and r["repaired"] and r["raw_code"] in ("PARAM_RANGE", "UNKNOWN_PARAM")
    assert os.path.isfile(r["final"]["step"])
    fuzz = cad_candidate.fuzz_invalid_rate(n=40)
    assert fuzz["raw_invalid_rate"] >= 0.7 and fuzz["repaired_invalid_rate"] == 0.0
    assert fuzz["repair_triggered_count"] > 0


@pytest.mark.skipif(not all(os.path.isfile(p) for p in _VIEWS),
                    reason="需先运行 _v38_verify 生成候选渲染图")
def test_v38_geometry_aware_view_selection():
    cdir = os.path.join(OUT, "pipeline", "candidates")
    views = [os.path.join(cdir, x + "_front.png") for x in ("cand_00", "cand_01", "cand_02")]
    r = cad_candidate.geometry_aware_view_select(views)
    assert r["ok"] and r["selected"] and len(r["scores"]) == 3
    assert r["selected"][0] == max(r["scores"], key=lambda x: x["quality"])["path"]
    assert cad_candidate.geometry_aware_view_select([])["status"] == "needs_input"


@pytest.mark.skipif(not (os.path.isfile(MEASURE) and os.path.isfile(TRACE)),
                    reason="需先运行 _v38_verify 生成实测证据")
def test_v38_gated_pipeline_evidence():
    assert os.path.isfile(MEASURE) and os.path.isfile(TRACE)
    d = _read(MEASURE)
    tr = _read(TRACE)
    assert d["upstream"]["propose_code"] == "UPSTREAM_UNAVAILABLE"
    assert d["upstream"]["unsafe_code_rejected"] == "UNSAFE_CODE_REJECTED"
    assert d["command_sequence"]["repaired_invalid_rate"] == 0.0
    assert d["gated_no_confirm"]["status"] == "pending_human_confirmation"
    assert d["gated_no_confirm"]["delivery_gate"] == "block"
    assert len(d["gated_no_confirm"]["kernel_passed"]) >= 3
    assert len(d["gated_no_confirm"]["visual_ranking"]) >= 3
    assert d["gates"]["bypass"]["code"] == "GATE_BYPASS_DENIED"
    assert d["gates"]["bypass"]["delivery_gate"] == "block"
    assert not d["gates"]["partial_confirm"]["ok"] and d["gates"]["partial_confirm"]["missing"]
    assert d["gates"]["full_confirm"]["ok"] and d["gates"]["full_confirm"]["delivery_gate"] == "allow"
    assert d["ratio_only"]["delivery_gate"] == "block"
    assert d["ratio_only"]["absolute_mm_allowed"] is False
    assert d["ratio_only"]["model_label"] == "仅比例模型，待标定"
    # 归档 trace 生成于 V3.8.0；新跑会写当前版本，两者都接受
    assert tr["version"] in ("3.8.0", "3.9.0") and tr["auto_release_allowed"] is False
    assert tr["stages"] == ["1_propose", "2_kernel_validate", "3_visual_judge", "4_human_confirm"]
    assert all(x["ok"] for x in (d["gated_no_confirm"]["independent_verify"] or {}).values())


def test_v38_agent_dispatch_enforces_gates():
    cat = agent.dispatch("upstream_catalog", {})
    assert cat["ok"] and len(cat["models"]) == 4
    bypass = agent.dispatch("gated_pipeline", {"spec": {"skip_gates": True}})
    assert bypass["code"] == "GATE_BYPASS_DENIED" and bypass["delivery_gate"] == "block"
    prop = agent.dispatch("cad_candidate_propose", {"photo_path": PHOTO,
                                                    "reference_mm": 559.0, "reference_px": 550.0,
                                                    "n_candidates": 1})
    assert prop["ok"] and len(prop["candidates"]) >= 1
    assert prop["auto_release_allowed"] is False
