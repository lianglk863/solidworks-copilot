# -*- coding: utf-8 -*-
"""搬运五项单测：8 道交付门禁 / 三级权限 / 验收集规 / GD&T / 防 NG。不依赖 SolidWorks。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import delivery_gates
import dfm
import permissions
import rule_engine as re_
import server as srv
import verification


def test_delivery_gates():
    r = delivery_gates.evaluate()
    assert r["total"] == 8 and len(r["gates"]) == 8
    assert all(g["status"] == "manual" for g in r["gates"])
    assert r["overall"] == "manual"
    # 带状态与体检报告时自动判定
    state = {"features": [{"name": "底板-拉伸", "type": "Extrusion"}],
             "active_sketch": {"name": "草图1", "status": "fully", "status_raw": 3},
             "mass": {"mass_kg": 0.015}, "material": "Plain Carbon Steel"}
    rep = {"source_format": "pdf", "missing": [], "mismatch": [],
           "checklist": [{"no": 9, "status": "pass"}]}
    r2 = delivery_gates.evaluate(state=state, check_report=rep)
    by = {g["id"]: g for g in r2["gates"]}
    assert by["G1"]["status"] == "pass" and by["G4"]["status"] == "pass"
    assert by["G3"]["status"] == "pass"
    assert by["G7"]["status"] == "pass" and by["G8"]["status"] == "pass"
    assert by["G2"]["status"] == "manual"          # 无自动判据如实 manual
    assert r2["overall"] == "manual"
    # 默认命名特征触发 G3 警示
    r_warn = delivery_gates.evaluate(state=dict(state, features=[{"name": "凸台-拉伸1", "type": "Extrusion"}]))
    assert r_warn["overall"] == "warn"
    rep_bad = {"source_format": "dxf", "missing": [{"msg": "x"}], "mismatch": [{"msg": "y"}],
               "checklist": []}
    r3 = delivery_gates.evaluate(state=state, check_report=rep_bad)
    assert r3["overall"] == "fail"
    md = delivery_gates.render_md(r2)
    assert "交付门禁清单（8 道）" in md and "G8" in md
    print("搬运1 交付门禁 8 道：OK（自动判据 + manual 不自动放行 + 汇总）")


def test_permissions():
    # 默认只读：白名单动作也被拒
    ok, msg, _ = permissions.gate("undo", True, mode="read-only")
    assert ok is False and "read-only" in msg
    # standard：白名单 + confirm 放行；未确认拒；白名单外永远拒
    assert permissions.gate("undo", True, mode="standard")[0] is True
    assert permissions.gate("undo", False, mode="standard")[0] is False
    assert permissions.gate("set_dimension", True, mode="full")[0] is False
    # 禁止自授权：请求体夹带提权字段一律拒绝
    for body in ({"mode": "full"}, {"permission_mode": "full"}, {"elevate": True}):
        ok, msg, _ = permissions.gate("undo", True, mode="standard", body=body)
        assert ok is False and "SELF_APPROVAL_PROHIBITED" in msg
    assert permissions.set_mode("full", actor="ai")["ok"] is False
    d = permissions.describe()
    assert d["default"] == "read-only" and d["self_approval_prohibited"] is True
    assert set(d["modes"]) == {"read-only", "standard", "full"}
    print("搬运2 三级权限：OK（只读默认/白名单+确认/禁止自授权）")


def test_verification():
    p = verification.run_proof({})
    assert len(p["items"]) == 6 and p["overall"] == "partial"
    assert all(i["status"] == "skip" for i in p["items"])
    p2 = verification.run_proof({"V-01": {"ok": True, "evidence": "x"},
                                 "V-02": {"ok": False, "evidence": "y"}})
    assert p2["overall"] == "fail" and p2["count"]["pass"] == 1 and p2["count"]["fail"] == 1
    col = verification.collect_live(srv)
    assert set(col) == {"V-01", "V-02", "V-03", "V-04", "V-05", "V-06"}
    assert col["V-02"]["ok"] and col["V-05"]["ok"] and col["V-06"]["ok"]
    md = verification.render_md(p)
    assert "live-proof" in md and "未采集" in md
    print("搬运3 验收集规：OK（spec 6 项，collect_live 全键，未采集不冒充通过）")


def test_gdt_and_dfm():
    cat = dfm.gdt_catalog()
    assert len(cat["symbols"]) >= 8 and "GB/T 1182" in (cat["note"] + cat["standard"])
    names = {s["name"] for s in cat["symbols"]}
    assert {"平面度", "垂直度", "位置度"} <= names
    # 工程图建议卡引用 D-07/D-08
    st = {"doc": {"name": "图纸1.SLDDRW", "type": "drawing"}, "features": []}
    c = re_.make_card(st)
    txt = " ".join(r["text"] for r in c["rows"])
    assert "D-07" in txt and "GB/T 1182" in txt
    assert any(r.get("id") == "D-07/D-08" for r in c.get("refs", []))
    # 防 NG
    assert dfm.check_params({"wall_mm": 2, "edge_dist_mm": 10, "hole_pitch_mm": 20,
                             "fillet_r_mm": 1, "hole_d_mm": 6})["overall"] == "pass"
    bad = dfm.check_params({"wall_mm": 1.0, "edge_dist_mm": 5, "hole_pitch_mm": 8,
                            "fillet_r_mm": 0.2, "hole_d_mm": 6})
    assert bad["overall"] == "ng" and bad["count"]["ng"] >= 4
    partial = dfm.check_params({"wall_mm": 2})
    assert partial["overall"] == "partial" and partial["count"]["skip"] >= 4
    assert "参数错误" in dfm.render_md({"error": "params 必须是对象"})
    print("搬运4/5 GD&T + 防 NG：OK（8 符号/6 条 DFM/缺参标 skip）")


def test_endpoints():
    c = srv.app.test_client()
    r = c.get("/api/permission")
    assert r.status_code == 200 and r.get_json()["self_approval_prohibited"] is True
    r = c.post("/api/delivery_gates", json={"state": {"features": []}})
    assert r.status_code == 200 and r.get_json()["total"] == 8
    r = c.get("/api/gdt")
    assert r.status_code == 200 and len(r.get_json()["symbols"]) >= 8
    r = c.post("/api/dfm_check", json={"params": {"wall_mm": 0.8}})
    assert r.status_code == 200 and r.get_json()["overall"] == "ng"
    assert c.post("/api/dfm_check", json={}).status_code == 400
    # 权限门禁进 /api/apply：夹带提权字段被拒
    r = c.post("/api/apply", json={"confirm": True, "mode": "full",
                                   "action": {"type": "undo"}})
    assert r.status_code == 400 and "SELF_APPROVAL_PROHIBITED" in r.get_json()["msg"]
    # read-only 下白名单也被拒
    srv.MOCK = True
    try:
        old = permissions.get_mode
        permissions.get_mode = lambda: "read-only"
        r = c.post("/api/apply", json={"confirm": True, "action": {"type": "undo"}})
        assert r.status_code == 400 and "read-only" in r.get_json()["msg"]
        permissions.get_mode = old
        # /api/verification 在 mock 模式下全键采集
        r = c.get("/api/verification")
        assert r.status_code == 200
        d = r.get_json()
        assert len(d["items"]) == 6 and len(d["spec"]) == 6
    finally:
        srv.MOCK = False
    print("搬运五项 HTTP 端点：OK（permission/gates/gdt/dfm/verification + apply 门禁）")


if __name__ == "__main__":
    test_delivery_gates()
    test_permissions()
    test_verification()
    test_gdt_and_dfm()
    test_endpoints()
    print("ALL PASS (五项搬运)")
