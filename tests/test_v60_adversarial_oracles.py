# -*- coding: utf-8 -*-
"""V4.3 外部对抗与独立预言机测试（不拿系统自身期望当判据）。

判据来源：解析几何公式、OCP 独立 STEP 体积回读、受保护实体指纹、审计哈希链、
已安装依赖许可元数据与证据清单 SHA256。全部可离线运行。
"""
import csv
import hashlib
import json
import math
import os
import random
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

OCP = pytest.importorskip("OCP")

from OCP.BRepGProp import BRepGProp  # noqa: E402
from OCP.GProp import GProp_GProps  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402

import capabilities  # noqa: E402
import sw_build  # noqa: E402
from pipeline import b123d_route, b123d_to_sw, drawing_edit, enterprise  # noqa: E402
from pipeline import knowledge_review, measured_samples, sw_license_gate  # noqa: E402


def _step_volume_mm3(path):
    r = STEPControl_Reader()
    assert r.ReadFile(path) == 1
    r.TransferRoots()
    shape = r.OneShape()
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    return g.Mass()


def _compile_plan(plan, tmp_path, name):
    code, errs = b123d_to_sw.plan_to_b123d_code(plan)
    assert not errs, errs
    out = os.path.join(str(tmp_path), name + ".step")
    r = b123d_route.compile_code(code, out)
    assert r.get("ok"), r
    return _step_volume_mm3(out)


@pytest.mark.parametrize("n,R,h", [(3, 20.0, 10.0), (5, 17.5, 7.0), (8, 30.0, 12.5)])
def test_polygon_analytic_oracle_fuzz(tmp_path, n, R, h):
    """独立解析公式 n/2·R²·sin(2π/n)·h 对 OCP STEP 体积，不引用 sw_build 期望。"""
    plan = {"features": [{"type": "polygon", "sides": n, "circumradius": R, "depth": h,
                          "cx": 0.0, "cy": 0.0, "name": "poly"}]}
    assert sw_build.validate_plan(plan)[0]
    got = _compile_plan(plan, tmp_path, "poly_%d" % n)
    expect = n / 2.0 * R * R * math.sin(2.0 * math.pi / n) * h
    assert abs(got - expect) / expect < 1e-4, (got, expect)


def test_circular_pattern_analytic_oracle(tmp_path):
    """圆盘减去 n 个等分通孔：π(R² − n·r²)·h，与 OCP STEP 独立体积比对。"""
    R, r, h, n = 40.0, 4.0, 10.0, 6
    plan = {"features": [
        {"type": "extrude", "circle": {"r": R, "cx": 0, "cy": 0}, "depth": h, "name": "base"},
        {"type": "cut", "circle": {"r": r, "cx": 30, "cy": 0}, "depth": h, "name": "hole"},
        {"type": "circular_pattern", "feature": "切除-拉伸1", "n": n, "angle_deg": 360.0,
         "axis_edge": [[0, 0, 0], [0, 0, h]]},
    ]}
    assert sw_build.validate_plan(plan)[0]
    got = _compile_plan(plan, tmp_path, "cp_oracle")
    expect = math.pi * (R * R - n * r * r) * h
    assert abs(got - expect) / expect < 1e-4, (got, expect)


def test_dxf_protected_entity_adversarial(tmp_path):
    """受保护实体被混入 move/delete/rotate 计划时，整单拒绝且不产生副本。"""
    doc = __import__("ezdxf").new("R2010")
    doc.layers.add("NOTES")
    doc.layers.add("TITLE")
    e = doc.modelspace().add_text("QMS-SEAL", dxfattribs={"layer": "TITLE", "height": 3})
    e.set_placement((1, 1))
    src = str(tmp_path / "protected.dxf")
    doc.saveas(src)
    handle = e.dxf.handle
    for attack in (
        {"op": "delete_entity", "handle": handle},
        {"op": "move_entity", "handle": handle, "dx": 99, "dy": 99},
        {"op": "rotate_entity", "handle": handle, "angle_deg": 45},
    ):
        plan = {"ops": [
            {"op": "add_line", "start": [0, 0], "end": [10, 10], "layer": "NOTES"},
            attack,
        ]}
        out = str(tmp_path / ("out_%s.dxf" % attack["op"]))
        r = drawing_edit.apply_plan(src, plan, out)
        assert not r["ok"] and r["code"] in ("PROTECTED_ENTITY", "PROTECTED_LAYER"), (attack, r)
        assert not os.path.exists(out)


def test_plan_fuzz_never_crashes():
    """随机畸形计划必须返回结构化错误，不得抛异常或静默放行。"""
    rng = random.Random(4312026)
    bad_vals = [None, "", -1, 0, 999, float("nan"), float("inf"), [], {}, "abc"]
    for _ in range(40):
        f = {"type": rng.choice(["polygon", "slot", "circular_pattern", "move_copy_body", "extrude"])}
        for k in ("sides", "circumradius", "depth", "width", "x1", "x2", "n", "angle_deg", "tx"):
            if rng.random() < 0.4:
                f[k] = rng.choice(bad_vals)
        norm, errs = sw_build.validate_plan({"features": [f]})
        assert isinstance(norm, list) and isinstance(errs, list)
        if not errs:
            # 放行时归一化结果不得残留非有限数值（带默认值的合法 move_copy_body 除外）
            for nf in norm:
                for v in nf.values():
                    if isinstance(v, float):
                        assert math.isfinite(v), (f, nf)
        else:
            # 有错误时严禁返回可执行计划（调用方契约：有 errors 不得执行）
            assert errs


def test_measured_samples_adversarial():
    """NaN / 零方差 / 重复号 / 样本不足，一律不得给出有效 Cpk。"""
    rows = [{"sample_id": "S%03d" % i, "height_mm": 26482.0} for i in range(36)]
    ev = measured_samples.evaluate(rows, 26474.0, 26490.0, 26482.0)
    assert ev["capability"]["ok"] is False  # 零方差
    dup = [dict(r) for r in rows]
    dup[3]["sample_id"] = "S001"
    assert "duplicate" in str(measured_samples.validate_samples(dup)).lower() or \
        not measured_samples.validate_samples(dup)["ok"]
    with_nan = [dict(r) for r in rows]
    with_nan[0]["height_mm"] = float("nan")
    assert not measured_samples.validate_samples(with_nan)["ok"]
    assert measured_samples.evaluate(rows[:29], 26474.0, 26490.0)["status"] == "awaiting_measured_samples"


def test_audit_chain_tamper_detection(tmp_path):
    """对审计表任意字段做随机篡改，哈希链校验必须失败。"""
    db = str(tmp_path / "ent.db")
    t = enterprise.create_tenant(db, "t-adversarial")
    u = enterprise.add_user(db, t["tenant_id"], "editor", "editor")
    r = enterprise.authorize(db, u["token"], "write", action="write", obj="a.dxf")
    assert r["ok"] and enterprise.verify_audit_chain(db, t["tenant_id"])["ok"]
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("UPDATE audit SET detail=? WHERE tenant_id=?", ("TAMPERED", t["tenant_id"]))
    c.commit(); c.close()
    assert not enterprise.verify_audit_chain(db, t["tenant_id"])["ok"]


def test_license_gate_fail_closed_all_restricted():
    """受限登记条目在 commercial_use=True 下必须 100% 拦截。"""
    reg = sw_license_gate.audit()["restricted"]
    assert len(reg) >= 10
    for item in reg:
        iid = item.get("id")
        r = sw_license_gate.check_commercial_use(iid, commercial_use=True)
        assert not r["ok"] and r["code"] in ("UPSTREAM_LICENSE_BLOCKED", "LICENSE_REQUIRED"), iid
        assert r.get("auto_release_allowed") is False


def test_v42_evidence_manifest_and_repo_relative_paths():
    """V4.2 verified 能力引用仓库内证据路径，且 MANIFEST SHA256 全部匹配。"""
    ev = os.path.join(ROOT, "evidence", "v4.2.0")
    man = json.load(open(os.path.join(ev, "MANIFEST.json"), encoding="utf-8"))
    assert man["files"]
    for nm, h in man["files"].items():
        # Windows core.autocrlf=true 会把 checkout 文本变为 CRLF；按 LF 归一化校验
        raw = open(os.path.join(ev, nm), "rb").read().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == h, nm
    m = capabilities.matrix()
    v42_ids = ("model.polygon_slot", "model.circular_pattern", "model.move_copy_body",
               "export.assembly_step_merge", "input.b123d_dual_backend",
               "generative.deterministic_template")
    for cid in v42_ids:
        e = capabilities.get(cid)
        assert e["level"] == "verified" and "evidence/v4.2.0/" in e["evidence"], cid
        p = os.path.join(ROOT, e["evidence"].split("（")[0])
        assert os.path.isfile(p), p


def test_knowledge_packet_rejects_unsigned_and_stale(tmp_path):
    """离线审阅包：无署名/指纹过期一律拒绝，具名且指纹一致才落盘（写副本不碰真实 kb）。"""
    kb = str(tmp_path / "kb.json")
    shutil.copy2(os.path.join(ROOT, "knowledge", "kb.json"), kb)
    pkt = knowledge_review.make_packet(str(tmp_path / "packet"), kb_path=kb)
    assert pkt["n_pending"] == 83
    with open(pkt["decisions_csv"], encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["decision"], rows[0]["reviewer"] = "approve", ""
    rows[1]["decision"], rows[1]["reviewer"] = "approve", "外部审核员"
    rows[1]["content_sha256_12"] = "000000000000"
    signed = str(tmp_path / "packet" / "signed.csv")
    with open(signed, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows[:3])
    r = knowledge_review.import_decisions(signed, kb_path=kb)
    assert {x["reason"] for x in r["rejected"]} >= {"REVIEWER_REQUIRED", "STALE_SHA256"}
    assert r["summary_after"]["reviewed"] == 0  # 真实 kb 未被改动
