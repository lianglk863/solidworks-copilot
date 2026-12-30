# -*- coding: utf-8 -*-
"""V4.2 五维补全回归：维度4/5/6/7 新增模块的离线确定性单测（不依赖 SolidWorks / 不依赖外部网络）。"""
import json
import math
import os
import sqlite3
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
PIPE = os.path.join(ROOT, "pipeline")
if PIPE not in sys.path:
    sys.path.insert(0, PIPE)

import sw_build  # noqa: E402
import sw_export  # noqa: E402
import drawing_edit as de  # noqa: E402
import dwg_edit  # noqa: E402
import b123d_to_sw  # noqa: E402
import gen_planner  # noqa: E402
import measured_samples as ms  # noqa: E402
import knowledge_review as kr  # noqa: E402
import enterprise as ent  # noqa: E402
import plm_adapter  # noqa: E402
import cae_open  # noqa: E402


# ---------------- 维度4：cad_build 新 op 校验 ----------------
def test_v42_cad_build_new_ops_validate():
    plan = {"features": [
        {"type": "polygon", "sides": 6, "cx": 0, "cy": 0, "circumradius": 20, "depth": 10},
        {"type": "slot", "width": 8, "x1": 0, "y1": 0, "x2": 30, "y2": 0, "depth": 10},
        {"type": "move_copy_body", "tx": 30, "ty": 0, "tz": 0, "copy": True, "n_copies": 1},
        {"type": "circular_pattern", "feature": "切除-拉伸1", "n": 6, "angle_deg": 360,
         "axis_edge": [[40, 10, 0], [40, 10, 0]]},
    ]}
    feats, errs = sw_build.validate_plan(plan)
    assert errs == [] and [f["type"] for f in feats] == ["polygon", "slot", "move_copy_body", "circular_pattern"]
    assert feats[0]["sides"] == 6 and feats[1]["width"] == 8.0 and feats[2]["copy"] is True
    assert len(sw_build.FEATURE_TYPES) == 14


def test_v42_cad_build_new_ops_invalid():
    bad = [
        {"type": "polygon", "sides": 2, "circumradius": 10, "depth": 10},
        {"type": "slot", "width": 8, "x1": 5, "y1": 5, "x2": 5, "y2": 5, "depth": 10},
        {"type": "circular_pattern", "feature": "", "n": 1, "angle_deg": 400, "axis_edge": [[0, 0, 0]]},
        {"type": "move_copy_body", "tx": 1, "copy": "yes", "n_copies": 99},
    ]
    for f in bad:
        _, errs = sw_build.validate_plan({"features": [f]})
        assert errs, f


# ---------------- 维度4：装配 STEP 受控导出 ----------------
def test_v42_sw_export_assembly_routes_to_merge(tmp_path):
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"fake")
    spec, errs, code = sw_export.validate_export(str(asm), "step")
    assert not errs and code is None and spec["assembly_merge"] is True
    spec_i, errs_i, code_i = sw_export.validate_export(str(asm), "iges")
    assert code_i == "ASSEMBLY_EXPORT_REFUSED" and errs_i


def test_v42_sw_export_assembly_mock(tmp_path):
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"fake")
    out = tmp_path / "a.step"
    r = sw_export.export_file(str(asm), "step", str(out), mock=True)
    assert r["ok"] and r["status"] == "deck_only"


def test_v42_assembly_step_mock_and_missing(tmp_path):
    import sw_assembly_step as asm_mod
    r = asm_mod.export_assembly_step(str(tmp_path / "nope.SLDASM"))
    assert r["code"] == "FILE_NOT_FOUND"
    asm = tmp_path / "a.SLDASM"
    asm.write_bytes(b"x")
    r2 = asm_mod.export_assembly_step(str(asm), mock=True)
    assert r2["ok"] and r2["status"] == "deck_only"


# ---------------- 维度4：drawing_edit 12 类 op + DWG 门禁 ----------------
def test_v42_drawing_edit_12_ops(tmp_path):
    import ezdxf
    doc = ezdxf.new("R2018")
    doc.layers.add("NOTES")
    doc.layers.add("TITLE")
    msp = doc.modelspace()
    line = msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "NOTES"})
    t = msp.add_text("审核", dxfattribs={"layer": "TITLE", "height": 3})
    t.set_placement((0, 0))
    src = str(tmp_path / "in.dxf")
    doc.saveas(src)
    h = line.dxf.handle
    plan = {"ops": [
        {"op": "add_circle", "center": [5, 5], "r": 2, "layer": "NOTES"},
        {"op": "add_arc", "center": [5, 5], "r": 3, "start_angle": 0, "end_angle": 90, "layer": "NOTES"},
        {"op": "add_polyline", "points": [[0, 0], [5, 5], [10, 0]], "closed": False, "layer": "NOTES"},
        {"op": "add_centerline", "start": [0, 0], "end": [10, 0], "layer": "NOTES"},
        {"op": "add_center_mark", "center": [5, 5], "size": 2, "layer": "NOTES"},
        {"op": "add_linear_dim", "p1": [0, 0], "p2": [10, 0], "offset": 8, "layer": "NOTES"},
        {"op": "rotate_entity", "handle": h, "angle_deg": 90, "base": [0, 0]},
        {"op": "copy_entity", "handle": h, "dx": 0, "dy": 20},
    ]}
    assert len(de.OPS) == 12
    r = de.apply_plan(src, plan)
    assert r["ok"], r.get("detail")
    assert r["diff"]["added"] == 8
    d2 = ezdxf.readfile(r["output"])
    from collections import Counter
    c = Counter(e.dxftype() for e in d2.modelspace())
    assert c["CIRCLE"] == 1 and c["ARC"] == 1 and c["LWPOLYLINE"] == 1 and c["DIMENSION"] == 1
    # 受保护图层/标题栏仍拦截新 op
    r2 = de.apply_plan(src, {"ops": [{"op": "add_circle", "center": [0, 0], "r": 1, "layer": "TITLE"}]})
    assert not r2["ok"] and r2["code"] == "PROTECTED_LAYER"
    r3 = de.apply_plan(src, {"ops": [{"op": "rotate_entity", "handle": h, "angle_deg": 45}]})
    assert r3["ok"] and r3["diff"]["removed"] == 1 and r3["diff"]["added"] == 1


def test_v42_dwg_gate_fail_closed_when_converter_missing(tmp_path):
    st = dwg_edit.converter_status()
    if st["available"]:
        pytest.skip("本机装了 ODA File Converter，跳过缺转换器分支")
    p = tmp_path / "x.dwg"
    p.write_bytes(b"AC1015")
    r = dwg_edit.edit_dwg(str(p), {"ops": []})
    assert not r["ok"] and r["code"] == "DWG_CONVERTER_MISSING"


# ---------------- 维度5：同源双后端 / 确定性生成 + 人工放行 ----------------
def test_v42_b123d_dual_codegen_mock(tmp_path):
    plan = {"features": [
        {"type": "extrude", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": 40}, "depth": 10},
        {"type": "cut", "plane": "top", "circle": {"cx": 0, "cy": 30, "r": 4}, "through": True},
        {"type": "circular_pattern", "feature": "切除-拉伸1", "n": 6, "angle_deg": 360,
         "axis_edge": [[40, 10, 0], [40, 10, 0]]},
    ]}
    code, errs = b123d_to_sw.plan_to_b123d_code(plan)
    assert not errs and "Cylinder(40.000000, 10.000000)" in code and "range(6)" in code
    r = b123d_to_sw.dual_build(plan, str(tmp_path), name="mock", mock=True)
    assert r["ok"] and r["status"] == "deck_only"
    code2, errs2 = b123d_to_sw.plan_to_b123d_code({"features": [{"type": "revolve", "profile": [[0, 0], [1, 0], [1, 1]]}]})
    assert code2 is None and errs2 and "不在双后端子集" in errs2[0]


def test_v42_gen_templates_and_params():
    plan, errs = gen_planner.plan_from_template("flange", {"od": 120, "t": 12, "id": 50, "n": 6, "d": 9})
    assert not errs and len(plan["features"]) == 4
    assert plan["features"][3]["type"] == "circular_pattern" and plan["features"][3]["n"] == 6
    # 几何矛盾（节圆落在中心孔里）必须拒绝
    bad, errs2 = gen_planner.plan_from_template("flange", {"od": 120, "t": 12, "id": 50, "pcd": 40, "d": 9})
    assert bad is None and any("pcd" in e for e in errs2)
    p = gen_planner.parse_params("圆法兰 od=120 t=12 id=50 6个Φ9孔")
    assert p["od"] == 120.0 and p["n"] == 6.0 and p["d"] == 9.0
    assert gen_planner.detect_template("六角凸台 R=20 t=10 id=12") == "hex_nut"
    r = gen_planner.generate("查无此模板随便写")
    assert not r["ok"] and r["code"] == "NO_TEMPLATE_MATCH"


def test_v42_gen_evidence_requires_human_release(tmp_path):
    r = gen_planner.generate("圆法兰 od=120 t=12 id=50 6个Φ9孔", out_dir=str(tmp_path), name="f120", use_sw=False)
    assert r["ok"] and r["status"] == "pending_human_release"
    ev = json.load(open(r["evidence_path"], encoding="utf-8"))
    assert ev["auto_release_allowed"] is False and ev["approvals"] == []
    bad = gen_planner.approve_release(r["evidence_path"], "", "approve")
    assert not bad["ok"]
    ok = gen_planner.approve_release(r["evidence_path"], "reviewer-A", "approve", "ok")
    assert ok["ok"] and ok["status"] == "released"
    ev2 = json.load(open(r["evidence_path"], encoding="utf-8"))
    assert len(ev2["approvals"]) == 1 and ev2["released_by"] == "reviewer-A"


# ---------------- 维度6：实测样本通道 / 知识库审核 ----------------
def _write_csv(path, rows, header=("sample_id", "height_mm", "operator", "measured_at", "instrument", "batch")):
    import csv
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def test_v42_measured_samples_gate(tmp_path):
    import random
    p = tmp_path / "s.csv"
    random.seed(7)
    _write_csv(p, [["S%03d" % i, "%.1f" % (26482 + random.gauss(0, 2.0)), "张工", "2026-12-30", "卷尺", "B1"]
                   for i in range(36)])
    rows, errs = ms.read_rows(str(p))
    assert not errs and len(rows) == 36
    r = ms.evaluate(rows, 26474, 26490, target=26482)
    assert r["status"] == "measured_samples_applied" and r["capability"]["ok"]
    assert 1.0 < r["capability"]["Cpk"] < 2.0
    # 少于 30 条 → 保持 awaiting 门禁
    p2 = tmp_path / "short.csv"
    _write_csv(p2, [["S%02d" % i, "26482.5"] for i in range(12)], header=("sample_id", "height_mm"))
    r2 = ms.evaluate(ms.read_rows(str(p2))[0], 26474, 26490)
    assert r2["status"] == "awaiting_measured_samples" and "30" in r2["errors"][0]
    # 重复 sample_id 必须报
    p3 = tmp_path / "dup.csv"
    _write_csv(p3, [["S1", "26482.5"], ["S1", "26483.5"]], header=("sample_id", "height_mm"))
    v = ms.validate_samples(ms.read_rows(str(p3))[0])
    assert any("重复" in e for e in v["errors"])
    # 通道当前状态：默认无样本文件时仍是 awaiting
    assert not os.path.isfile(ms.DEFAULT_OUT), "默认样本通道不应被测试写入"


def test_v42_knowledge_review_workflow():
    s = kr.summary()
    assert s["total"] == 83 and s["pending"] + s["reviewed"] + s["revoked"] == 83
    good, bad = kr.sha_check()
    assert bad == [] and len(good) == 83
    rows = kr.todo(limit=5)
    assert len(rows) == 5 and all("sha256_12" in r for r in rows)
    no_by = kr.approve_batch(["GB-T-14689"], "")
    assert not no_by["ok"]
    # 不真的 approve（人工审核必须由人做）
    assert any("approve" in ln for ln in kr.report().splitlines())


# ---------------- 维度7：企业多租户 RBAC 审计 / PLM 适配 ----------------
def test_v42_enterprise_rbac_tenant_audit(tmp_path):
    db = str(tmp_path / "ent.db")
    t1 = ent.create_tenant(db, "T1")["tenant_id"]
    t2 = ent.create_tenant(db, "T2")["tenant_id"]
    admin = ent.add_user(db, t1, "alice", "admin")
    viewer = ent.add_user(db, t1, "bob", "viewer")
    other = ent.add_user(db, t2, "carl", "admin")
    assert admin["ok"] and viewer["ok"] and other["ok"]
    # 不存明文 token
    con = sqlite3.connect(db)
    raw = con.execute("SELECT token_hash FROM users").fetchall()
    con.close()
    assert all(admin["token"] not in r[0] for r in raw)
    # RBAC：viewer 不能写
    d = ent.authorize(db, viewer["token"], "write", "cad_build", "p1")
    assert not d["ok"] and d["code"] == "FORBIDDEN"
    ok = ent.authorize(db, admin["token"], "write", "cad_build", "p1")
    assert ok["ok"]
    # 跨租户拒绝
    x = ent.authorize(db, other["token"], "read", "cad_build", "p1", tenant_id=t1)
    assert not x["ok"] and x["code"] == "CROSS_TENANT_DENIED"
    # 无效 token
    assert ent.authorize(db, "deadbeef", "read")["code"] == "UNAUTHENTICATED"
    # 审计哈希链完好且可发现篡改
    v = ent.verify_audit_chain(db, t1)
    assert v["ok"] and v["n"] >= 1
    con = sqlite3.connect(db)
    con.execute("UPDATE audit SET detail='tampered' WHERE tenant_id=?", (t1,))
    con.commit(); con.close()
    v2 = ent.verify_audit_chain(db, t1)
    assert not v2["ok"] and v2["break_at"] is not None


def test_v42_plm_local_vault_and_rest_contract(tmp_path):
    v = plm_adapter.LocalVault(str(tmp_path / "v.db"), str(tmp_path / "files"))
    assert v.create_doc("DWG-001", "支架图", "alice")["ok"]
    assert v.checkout("DWG-001", "alice")["ok"]
    assert v.checkout("DWG-001", "bob")["code"] == "CHECKED_OUT_BY_OTHER"
    f = tmp_path / "a.SLDPRT"
    f.write_bytes(b"solid" * 100)
    r = v.checkin("DWG-001", "alice", str(f), "首版")
    assert r["ok"] and r["rev"] == 1 and len(r["sha256"]) == 64
    assert v.checkin("DWG-001", "bob", str(f))["code"] == "CHECKOUT_REQUIRED"
    sa = v.approve_revision("DWG-001", 1, "alice")
    assert sa["code"] == "SELF_APPROVAL_FORBIDDEN"
    ap = v.approve_revision("DWG-001", 1, "carol")
    assert ap["ok"] and ap["status"] == "released"
    h = v.history("DWG-001")
    assert h["ok"] and len(h["revisions"]) == 1 and h["revisions"][0]["approved_by"] == "carol"
    rest = plm_adapter.RestPlmBackend(base_url="", token="")
    assert rest.status()["configured"] is False
    pr = rest.publish_revision({"doc_no": "DWG-001", "rev": 1})
    assert not pr["ok"] and pr["code"] == "PLM_NOT_CONFIGURED"


# ---------------- 维度4：开源求解器替代（CalculiX） ----------------
def test_v42_cae_open_ccx_contract():
    st = cae_open.solver_status()
    assert "available" in st and "detail" in st
    if not st["available"]:
        r = cae_open.run_job("x.inp")
        assert not r["ok"] and r["code"] == "CCX_NOT_INSTALLED"
    txt = (" displacements (vx,vy,vz) for set NALL and time  1.0000000E+00\n"
           "         1  1.000000E-03  0.000000E+00 -2.000000E-03\n"
           "         2  0.000000E+00  0.000000E+00  0.000000E+00\n\n")
    p = cae_open.parse_dat(txt)
    assert p["displacements"][1] == [0.001, 0.0, -0.002]
    assert abs(p["max_disp"] - math.sqrt(0.001 ** 2 + 0.002 ** 2)) < 1e-12
    b = cae_open.commercial_boundary()
    assert b["integration"] == "subprocess_only" and "GPL" in b["license"]
