# -*- coding: utf-8 -*-
"""V3.13 实测：Docker 容器强隔离（可选项 + fail-closed）与模型许可门禁。"""
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline import agent, gen_adapter, sandbox_exec as sb  # noqa: E402

GOOD_CQ = (
    "import cadquery as cq\n"
    "w = cq.Workplane('XY').box(100, 60, 10).faces('>Z').workplane().circle(15).cutBlind(-5)\n"
    "r = cq.Workplane('XY').cylinder(8, 30)\n"
    "result = w.cut(r)\n"
)
ANALYTIC_MM3 = 100 * 60 * 10 - 3.141592653589793 * 15 ** 2 * 5 - 3.141592653589793 * 8 ** 2 * 5

VALID_PROGRAM = {"schema": "cadcmd/1", "template": "generic_csg", "commands": [
    {"op": "BUILD_TEMPLATE"}, {"op": "ADD_BOX", "size": [10, 10, 10], "center": [0, 0, 0]}]}


def _no_docker(monkeypatch, cli=None, image="sw-sandbox:py312-ocp801"):
    st = {"available": False, "cli": cli, "image": image, "image_present": False,
          "reason": "未找到 docker 命令（PATH 无 docker）" if not cli else "镜像不存在"}
    monkeypatch.setattr(sb, "docker_status", lambda image=None: dict(st, image=image or st["image"]))


# ---------------------------------------------------------------- 容器隔离参数（纯函数）
def test_docker_argv_contains_all_isolation_flags():
    argv = sb.build_docker_argv("img:test", "/repo/pipeline", "/tmp/work dir")
    joined = " ".join(argv)
    for flag in ("--rm", "--network=none", "--read-only", "--memory=1g", "--memory-swap=1g",
                 "--pids-limit=64", "--cpus=1", "--cap-drop=ALL",
                 "--security-opt=no-new-privileges"):
        assert flag in argv, flag
    assert argv[argv.index("--user") + 1] == "65534:65534"
    assert argv[argv.index("--tmpfs") + 1].startswith("/tmp:rw,noexec,nosuid")
    assert "/repo/pipeline:/app/pipeline:ro" in argv
    assert "/tmp/work dir:/work:rw" in argv
    assert argv[argv.index("-w") + 1] == "/work"
    img_i = argv.index("img:test")
    assert argv[img_i + 1:img_i + 4] == ["python", "-I", "-B"]
    assert argv[-3] == "/app/pipeline/_sandbox_exec_worker.py"
    assert argv[-2:] == ["/work/in.json", "/work/out.json"]
    assert joined.count("docker") == 1  # 只有 docker 本体，无嵌套 docker 调用


def test_isolation_meta_contract():
    p = sb.process_isolation()
    assert p["level"] == "process_guarded" and p["container"] is False
    assert p["network_isolated"] is False and p["filesystem_isolated"] is False
    c = sb.container_isolation("img:x")
    assert c["level"] == "container" and c["container"] is True
    assert c["network_isolated"] is True and c["filesystem_isolated"] is True
    assert "--network=none" in c["docker_args"] and c["docker_image"] == "img:x"
    info = sb.sandbox_info()
    assert info["isolation"]["level"] == "process_guarded"
    assert "docker" in info and "image" in info["docker"] and "available" in info["docker"]


def test_docker_requested_without_cli_is_fail_closed(tmp_path, monkeypatch):
    _no_docker(monkeypatch, cli=None)
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="nodocker",
                            isolation="docker")
    assert r["ok"] is False and r["code"] == "SANDBOX_DOCKER_UNAVAILABLE"
    assert r["isolation"]["container"] is False
    assert r["isolation"]["level"] == "container_unavailable"
    assert "未降级执行" in r["text"]
    # 没有偷偷落到进程模式生成 STEP
    assert not os.path.exists(str(tmp_path / "sbx" / "nodocker.step"))


def test_docker_requested_without_image_is_fail_closed(tmp_path, monkeypatch):
    _no_docker(monkeypatch, cli="/usr/bin/docker")
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="noimg",
                            isolation="docker")
    assert r["ok"] is False and r["code"] == "SANDBOX_DOCKER_IMAGE_MISSING"
    assert r["isolation"]["level"] == "container_unavailable"
    assert not os.path.exists(str(tmp_path / "sbx" / "noimg.step"))


def test_auto_without_docker_falls_back_to_process_with_honest_label(tmp_path, monkeypatch):
    _no_docker(monkeypatch, cli=None)
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(tmp_path / "sbx"), name="auto_proc",
                            isolation="auto")
    assert r["ok"] is True
    assert r["isolation"]["level"] == "process_guarded"
    assert r["isolation"]["container"] is False
    v = float((r["kernel"] or {}).get("volume_mm3") or r["stats"]["volume_mm3"])
    assert abs(v - ANALYTIC_MM3) < 5.0


def test_bad_isolation_value_rejected():
    r = sb.execute_cadquery(GOOD_CQ, out_dir="_never_created_sbx", name="bad", isolation="vm")
    assert r["ok"] is False and r["code"] == "SANDBOX_BAD_ISOLATION"
    assert not os.path.exists("_never_created_sbx")


# ---------------------------------------------------------------- 真实容器（有 docker+镜像才跑）
def _docker_ready():
    st = sb.docker_status()
    return bool(st.get("available"))


@pytest.mark.skipif(not _docker_ready(), reason="本机无 docker 或沙箱镜像未构建")
def test_docker_real_container_isolation(tmp_path):
    out = tmp_path / "sbx"
    r = sb.execute_cadquery(GOOD_CQ, out_dir=str(out), name="v47_container", isolation="docker")
    assert r["ok"] is True and r["status"] == "ok", r.get("text")
    iso = r["isolation"]
    assert iso["level"] == "container" and iso["container"] is True
    assert iso["network_isolated"] is True and iso["filesystem_isolated"] is True
    assert "--network=none" in iso["docker_args"] and "--read-only" in iso["docker_args"]
    assert iso["docker_image"] == sb.docker_image()
    v = float((r["kernel"] or {}).get("volume_mm3") or r["stats"]["volume_mm3"])
    assert abs(v - ANALYTIC_MM3) < 5.0, (v, ANALYTIC_MM3)
    assert r["step"] and os.path.getsize(r["step"]) > 1000
    assert "容器级隔离" in r["text"] and r["auto_release_allowed"] is False


# ---------------------------------------------------------------- 许可门禁
def test_catalog_license_fields_and_gate_summary():
    cat = gen_adapter.upstream_catalog()
    by_id = {m["id"]: m for m in cat["models"]}
    for mid in ("cad_recode", "unicad_mllm", "vggt_cad", "vggt"):
        m = by_id[mid]
        assert m["license_spdx"], mid
        assert m["commercial_use_allowed"] is False, mid
        assert m["commercial_block_reason"], mid
    assert by_id["cad_recode"]["license_spdx"] == "CC-BY-NC-4.0"
    gate = cat["license_gate"]
    assert gate["blocked_code"] == "UPSTREAM_LICENSE_BLOCKED"
    assert gate["commercial_allowed_models"] == []
    assert set(gate["blocked_for_commercial"]) == set(gen_adapter.UPSTREAM_MODELS)


def test_commercial_use_blocked_before_any_backend_call():
    calls = []
    r = gen_adapter.propose_from_upstream(
        "cad_recode", allow_upstream=True, commercial_use=True,
        infer_fn=lambda obs: (calls.append(1) or VALID_PROGRAM))
    assert r["ok"] is False and r["code"] == "UPSTREAM_LICENSE_BLOCKED"
    assert r["status"] == "rejected" and r["commercial_use"] is True
    assert r["license"]["commercial_use_allowed"] is False
    assert r["license"]["license_spdx"] == "CC-BY-NC-4.0"
    assert "CC-BY-NC-4.0" in r["text"]
    assert calls == [], "被许可门禁拦截时不应调用推理后端"
    assert r["auto_release_allowed"] is False


def test_research_use_passes_gate_and_carries_license():
    calls = []
    r = gen_adapter.propose_from_upstream(
        "cad_recode", allow_upstream=True,
        infer_fn=lambda obs: (calls.append(1) or VALID_PROGRAM))
    assert r["ok"] is True and r["program"] == VALID_PROGRAM, r
    assert calls == [1]
    assert r["commercial_use"] is False
    assert r["license"]["license_spdx"] == "CC-BY-NC-4.0"
    assert r["license"]["commercial_use_allowed"] is False


def test_agent_tool_forwards_commercial_use():
    r = agent.tool_cad_candidate_propose(upstream_model="cad_recode", allow_upstream=True,
                                         commercial_use=True)
    ad = r.get("upstream_adapter") or {}
    assert ad.get("code") == "UPSTREAM_LICENSE_BLOCKED", ad
    assert ad.get("commercial_use") is True
    assert r.get("auto_release_allowed") is False


def test_unknown_model_not_blocked_by_gate_but_unknown():
    r = gen_adapter.propose_from_upstream("no_such_model", allow_upstream=True, commercial_use=True)
    assert r["ok"] is False and r["code"] == "UNKNOWN_UPSTREAM_MODEL"
    assert gen_adapter.license_info("no_such_model")["commercial_use_allowed"] is False
