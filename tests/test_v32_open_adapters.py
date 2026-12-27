# -*- coding: utf-8 -*-
"""V3.2 开源项目接入单测（第二梯队 4 个项目）：
1) cad-design-review → 尺寸链蒙特卡洛 + 灵敏度、极限配合查表 fits_check（ISO 286-1:2010 子集）
2) SimpleCADAPI → 隔离 venv 的 STEP 独立复测 step_verify
3) datumguard → 交付契约复测 contract_verify（独立子进程重开 DXF，fail-closed）+ runner 门禁
4) cad-ai-agent → 图纸改图守卫 drawing_edit（白名单计划、受保护图层两级强制、副本 + 修订对比）
不连 SolidWorks、不连 LLM；STEP 用例需要隔离 venv（venvs/simplecadapi），缺失则 skip 并明示。
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "knowledge"))

import agent  # noqa: E402
import capabilities  # noqa: E402
import contract_verify as cv  # noqa: E402
import drawing_edit as de  # noqa: E402
import fits_check as fc  # noqa: E402
import risk  # noqa: E402
import runner  # noqa: E402
import step_verify as sv  # noqa: E402
import tolerance_chain as tc  # noqa: E402

SPEC_FILE = os.path.join(ROOT, "pipeline", "specs", "bracket_100x80.json")
BASE_CHAIN = {"name": "总长", "links": [
    {"name": "段1", "nominal": 40, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
    {"name": "段2", "nominal": 30, "tol_plus": 0.03, "tol_minus": 0.03, "dir": 1},
    {"name": "槽", "nominal": 4, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]}


def _spec():
    with open(SPEC_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 1) 尺寸链：蒙特卡洛 + 灵敏度
def test_tolerance_chain_monte_carlo_and_sensitivity():
    r = tc.check(BASE_CHAIN)
    assert r["ok"] and r["status"] == "ok"
    mc = r["mc"]
    assert mc["available"] and mc["samples"] == tc.DEFAULT_MC_SAMPLES and mc["seed"] == tc.DEFAULT_MC_SEED
    assert mc["dist"] == "uniform"
    assert abs(mc["mean"] - 66.0) < 0.002
    sigma_theory = math.sqrt((0.10 ** 2 + 0.06 ** 2 + 0.04 ** 2) / 12.0)   # 独立均匀分布
    assert abs(mc["sigma"] - sigma_theory) < 0.001
    assert mc["min"] >= 65.9 - 1e-9 and mc["max"] <= 66.1 + 1e-9
    assert mc["p0_135"] < mc["mean"] < mc["p99_865"]
    # 固定种子可复现
    assert tc.check(BASE_CHAIN)["mc"] == mc
    # 换种子会变（证明是真抽样，不是写死常数）
    r_other = tc.check(dict(BASE_CHAIN, mc={"seed": 7}))
    assert r_other["mc"]["seed"] == 7 and r_other["mc"]["mean"] != mc["mean"]
    s = r["sensitivity"]
    assert [x["name"] for x in s] == ["段1", "段2", "槽"]       # 按方差贡献降序
    assert abs(sum(x["variance_pct"] for x in s) - 100.0) < 0.3
    assert s[0]["variance_pct"] == 65.8 and s[0]["worst_case_pct"] == 50.0 and s[0]["corr"] > 0.7
    assert s[2]["corr"] > 0     # 减环系数在贡献量里已带符号：其抽样贡献与总偏差正相关
    txt = tc.render_text(r)
    assert "蒙特卡洛" in txt and "灵敏度排序" in txt and "σ" in txt


def test_tolerance_chain_normal_needs_cpk_and_spec():
    bad = tc.check({"links": [{"name": "A", "nominal": 10, "tol_plus": 0.1, "tol_minus": 0.1, "dir": 1, "dist": "normal"}]})
    assert bad["status"] == "needs_input" and "A.cpk" in bad["missing"][0]
    rn = tc.check({"links": [
        {"name": "A", "nominal": 10, "tol_plus": 0.1, "tol_minus": 0.1, "dir": 1, "dist": "normal", "cpk": 1.33},
        {"name": "B", "nominal": 3, "tol_plus": 0.05, "tol_minus": 0.05, "dir": -1, "dist": "normal", "cpk": 1.0}]})
    assert rn["ok"] and rn["links"][0]["sigma"] == round(0.2 / (6 * 1.33), 8)
    assert rn["sensitivity"][0]["name"] == "A" and rn["sensitivity"][0]["variance_pct"] == 69.3
    # 合格区间（spec）：极值法在区间内、蒙特卡洛超差 0、Cpk 建模值
    r = tc.check(dict(BASE_CHAIN, spec={"nominal": 66, "tol_plus": 0.12, "tol_minus": 0.12}))
    sp = r["mc"]["spec"]
    assert sp["lower"] == 65.88 and sp["upper"] == 66.12 and sp["worst_case_pass"] is True
    assert sp["out_of_spec_pct"] == 0.0 and sp["cpk"] > 1.0
    # 合格区间（requirement）收紧到极值法装不下：极值法 flagged、蒙特卡洛给出超差比例
    r2 = tc.check(dict(BASE_CHAIN, requirement={"min": 65.95, "max": 66.05}))
    sp2 = r2["mc"]["spec"]
    assert sp2["worst_case_pass"] is False and sp2["out_of_spec_pct"] > 1.0
    assert any("超出合格区间" in w for w in r2["warnings"])
    assert r2["status"] == "ok"           # 计算本身成功，超差写在 spec/warnings 里，不混为计算错误
    # 配置非法 → needs_input 列清楚
    r3 = tc.check(dict(BASE_CHAIN, mc={"samples": 0}))
    assert r3["status"] == "needs_input" and "samples" in r3["missing"][0]
    r4 = tc.check(dict(BASE_CHAIN, requirement={"min": 5, "max": 1}))
    assert r4["status"] == "needs_input"


# ---------------------------------------------------------------- 1b) 极限配合查表 fits_check
def test_fits_check_known_iso286_values():
    r = fc.check({"designation": "H7/g6", "size": 50})
    assert r["ok"] and r["status"] == "ok" and r["type"] == "clearance"
    assert r["hole_deviations_um"] == [0.0, 25.0] and r["shaft_deviations_um"] == [-25.0, -9.0]
    assert r["signed_difference_um"] == [9.0, 50.0]
    assert r["hole_limits_mm"] == [50.0, 50.025] and r["shaft_limits_mm"] == [49.975, 49.991]
    r = fc.check({"designation": "H7/k6", "size": 50})
    assert r["type"] == "transition" and r["signed_difference_um"] == [-18.0, 23.0]
    assert fc.check({"designation": "H7/p6", "size": 25})["signed_difference_um"] == [-35.0, -1.0]
    r = fc.check({"designation": "H7/s6", "size": 50})
    assert r["type"] == "interference" and r["signed_difference_um"] == [-59.0, -18.0]
    # 也可以用 hole/shaft 分开给
    r2 = fc.check({"hole": "H7", "shaft": "g6", "size": 50})
    assert r2["designation"] == "H7/g6" and r2["signed_difference_um"] == [9.0, 50.0]
    assert "间隙" in fc.render_text(r2) and "H7/g6" in fc.render_text(r2)


def test_fits_check_fail_closed_and_recommend():
    for payload in ({"designation": "H13/g6", "size": 50},       # 等级不在子集
                    {"designation": "H7/z9", "size": 50},        # 字母/等级不在子集
                    {"designation": "H7/g6", "size": 600},       # 超出 0<D≤500
                    {"designation": "H7/g6"},                    # 缺 size
                    {"designation": "h7/g6", "size": 50},        # 孔必须大写
                    {}, None):
        r = fc.check(payload)
        assert not r["ok"] and r["status"] == "needs_input", (payload, r)
    r = fc.check({"basis": "hole", "type": "clearance", "size": 25, "min_mm": 0.01, "max_mm": 0.06})
    assert r["ok"] and [c["code"] for c in r["candidates"]] == ["H7/f6"]
    r = fc.check({"basis": "hole", "type": "clearance", "size": 25, "min_mm": 0.02, "max_mm": 0.05})
    assert not r["ok"] and r["code"] == "NO_MATCH_IN_VERIFIED_SUBSET"
    assert fc.check({"basis": "hole", "type": "clearance", "size": 25, "min_mm": 0.05, "max_mm": 0.01})["status"] == "needs_input"
    assert fc.check({"basis": "triangle", "type": "clearance", "size": 25})["status"] == "needs_input"
    assert fc.check({"basis": "hole", "type": "clearance"})["status"] == "needs_input"
    r = fc.check({"basis": "shaft", "type": "transition", "size": 30})
    assert r["ok"] and r["candidates"] and all(c["type"] == "transition" for c in r["candidates"])
    assert "候选" in fc.render_text(r)


# ---------------------------------------------------------------- 能力矩阵登记（V3.2）
def test_capabilities_v32_registration():
    m = capabilities.matrix()
    assert m["counts"] == {"total": 61, "verified": 17, "stable": 5, "pilot": 33, "blocked": 6}   # V3.8 候选/门禁 +3
    assert capabilities.tool_level("fits_check") == "stable"
    assert capabilities.tool_level("step_verify") == "pilot"
    assert capabilities.tool_level("contract_verify") == "pilot"
    assert capabilities.tool_level("drawing_edit") == "pilot"
    v = capabilities.validate([t["name"] for t in agent.TOOL_SPECS])
    assert v["ok"] and len(agent.TOOL_SPECS) == 49       # V3.4 补全起 31 个，V3.5 +4，V3.6 +4，V3.7 +3，V3.8 +3
    assert capabilities.gate("step_verify")["allowed"] is True
    assert capabilities.gate("review.visual_llm")["allowed"] is False     # blocked 不变


# ---------------------------------------------------------------- 2) STEP 独立复测（隔离 venv）
@pytest.fixture(scope="module")
def step_box(tmp_path_factory):
    py = sv.backend_python()
    if not os.path.isfile(py):
        pytest.skip("SimpleCADAPI 隔离 venv 不在：%s（venvs/simplecadapi）" % py)
    d = tmp_path_factory.mktemp("step_v32")
    path = str(d / "box_100x80x10.step").replace("\\", "/")
    code = ("import simplecadapi as sc\n"
            "from simplecadapi.kernel.ocp_export import export_step_shapes\n"
            "b = sc.create_box(100.0, 80.0, 10.0)\n"
            "export_step_shapes([b.wrapped], %r)\n" % path)
    p = subprocess.run([py, "-c", code], capture_output=True, timeout=300)
    if not os.path.isfile(path):
        pytest.skip("SimpleCADAPI 生成样例 STEP 失败：%s" % (p.stderr or b"")[-300:])
    return path


def test_step_verify_pass_and_mismatch(step_box):
    r = sv.verify(step_box, {"bbox_mm": [100, 80, 10], "solids": 1, "volume_mm3": 80000, "surface_area_mm2": 19600})
    assert r["ok"] and r["status"] == "ok" and r["via"].startswith("subprocess")
    insp = r["inspection"]
    assert insp["valid"] is True and insp["counts"]["solid"] == 1 and insp["counts"]["unique_faces"] == 6
    assert insp["bbox_size_mm"] == [100.0, 80.0, 10.0]
    assert abs(insp["volume_mm3"] - 80000) < 1e-3 and abs(insp["surface_area_mm2"] - 19600) < 1e-3
    assert r["sha256"] and r["bytes"] > 0 and "SimpleCADAPI" in r["backend"]
    txt = sv.render_text(r)
    assert "PASS bbox_mm" in txt and "PASS volume_mm3" in txt and "STEP 复测通过" in txt
    # 期望不符 → failed，逐项列差
    r2 = sv.verify(step_box, {"bbox_mm": [100, 90, 10], "volume_mm3": 90000})
    assert not r2["ok"] and r2["status"] == "failed" and r2["code"] == "STEP_CHECK_FAILED"
    assert set(r2["failed"]) == {"bbox_mm", "volume_mm3"}
    assert "期望" in r2["detail"] and "实测" in r2["detail"] and "bbox_mm" in r2["detail"]
    # 未知期望键 → needs_input（fail-closed，不忽略）
    r3 = sv.verify(step_box, {"no_such_key": 1})
    assert r3["status"] == "needs_input" and r3["code"] == "UNKNOWN_EXPECT"


def test_step_verify_fail_closed(tmp_path, step_box):
    junk = tmp_path / "junk.step"
    junk.write_text("this is not a STEP file", encoding="utf-8")
    r = sv.verify(str(junk))
    assert r["status"] == "failed" and r["code"] == "STEP_READ_FAILED" and not r["ok"]
    r = sv.verify(str(tmp_path / "missing.step"))
    assert r["status"] == "needs_input" and r["code"] == "FILE_NOT_FOUND"
    other = tmp_path / "drawing.dxf"
    other.write_text("0\nSECTION\n", encoding="utf-8")
    r = sv.verify(str(other))
    assert r["status"] == "needs_input" and r["code"] == "NOT_STEP"
    # 后端不存在 → failed（不降级成通过）
    r = sv.verify(step_box, python=str(tmp_path / "no_such_python.exe"))
    assert r["status"] == "failed" and r["code"] == "BACKEND_UNAVAILABLE"


# ---------------------------------------------------------------- 3) 交付契约复测（datumguard 模式）
def _make_out(tmp_path, name="out"):
    import cutlist
    spec = _spec()
    out = tmp_path / name
    cut = out / "cutlist"
    cut.mkdir(parents=True)
    cl = cutlist.build(spec, str(cut), do_nest=False)
    cutlist.dump(cl, str(cut))
    (out / "report.json").write_text(json.dumps({"spec": spec}, ensure_ascii=False), encoding="utf-8")
    return str(out)


def test_contract_verify_pass_then_tamper(tmp_path):
    out = _make_out(tmp_path)
    r = cv.verify_dir(out)
    assert r["ok"] and r["status"] == "ok" and r["code"] is None
    assert r["via"].startswith("subprocess") and r["passed"] == len(r["checks"]) >= 20
    ids = {c["id"]: c for c in r["checks"]}
    assert ids["C-01.bbox_mm"]["actual"] == [100.0, 80.0] and ids["C-01.holes_count"]["actual"] == 4
    assert ids["C-01.hole_d_mm"]["expected"] == 9.0 and ids["C-01.label_text"]["ok"] is True
    assert ids["C-03.bbox_mm"]["actual"] == [40.0, 30.0] and ids["ALL.total_kg"]["ok"] is True
    assert "交付契约复测：通过" in cv.render_text(r)
    # 改孔径 4.5 → 5.0 mm：孔径对不上
    import ezdxf
    dxf = os.path.join(out, "cutlist", "C-01_base.dxf")
    doc = ezdxf.readfile(dxf)
    for e in doc.modelspace():
        if e.dxftype() == "CIRCLE":
            e.dxf.radius = 5.0
    doc.saveas(dxf)
    r2 = cv.verify_dir(out)
    assert not r2["ok"] and r2["status"] == "failed" and r2["code"] == "CONTRACT_FAILED"
    assert "C-01.hole_d_mm" in r2["failed"] and "FAIL C-01.hole_d_mm" in cv.render_text(r2)
    # 缺件 → CONTRACT_UNVERIFIED（fail-closed，不放行）
    os.remove(os.path.join(out, "cutlist", "C-02_upright.dxf"))
    r3 = cv.verify_dir(out)
    assert not r3["ok"] and r3["status"] == "failed" and r3["code"] == "CONTRACT_UNVERIFIED"
    assert "C-02_upright.dxf" in r3["detail"]


def test_contract_verify_bbox_label_and_inputs(tmp_path):
    import ezdxf
    out = _make_out(tmp_path)
    assert cv.verify_dir(out)["ok"]
    # 轮廓改小：底板宽度 80 → 76（面积 + 包围盒同时对不上，总重不计入）
    dxf = os.path.join(out, "cutlist", "C-01_base.dxf")
    doc = ezdxf.readfile(dxf)
    for e in doc.modelspace():
        if e.dxftype() == "LWPOLYLINE":
            pts = [(p[0], 76.0 if abs(p[1] - 80.0) < 1e-6 else p[1]) for p in e.get_points("xy")]
            e.set_points(pts, format="xy")
    doc.saveas(dxf)
    r = cv.verify_dir(out)
    assert r["status"] == "failed" and "C-01.bbox_mm" in r["failed"] and "C-01.outline_area_mm2" in r["failed"]
    assert "ALL.total_kg" in r["failed"]
    # 去掉标注文本 → label_text 失败
    out2 = _make_out(tmp_path, "out2")
    dxf2 = os.path.join(out2, "cutlist", "C-03_gusset.dxf")
    doc2 = ezdxf.readfile(dxf2)
    for e in list(doc2.modelspace()):
        if e.dxftype() == "TEXT":
            doc2.modelspace().delete_entity(e)
    doc2.saveas(dxf2)
    r2 = cv.verify_dir(out2)
    assert r2["status"] == "failed" and r2["failed"] == ["C-03.label_text"]
    # 输入不完整：目录不存在 / 无 spec / 设计单缺字段
    assert cv.verify_dir(str(tmp_path / "nope"))["code"] == "NO_OUTPUT_DIR"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cv.verify_dir(str(empty))["code"] == "NO_SPEC"
    assert cv.contract_from_spec({"base": {}})["status"] == "needs_input"


def test_contract_risk_and_runner_gate(tmp_path):
    rk = risk.score(contract={"status": "failed", "detail": "C-01.bbox_mm 不符"})
    assert rk["status"] == "failed" and rk["blocking"] and rk["score"] == 25
    assert rk["factors"][0]["code"] == "contract_fail"
    rk = risk.score(contract={"status": "needs_input", "detail": "缺契约"})
    assert rk["status"] == "needs_input" and not rk["blocking"] and rk["score"] == 8
    assert rk["factors"][0]["code"] == "contract_incomplete"
    # 已作为 errors 计入的不重复扣分
    rk = risk.score(errors=["交付契约复测未通过（CONTRACT_FAILED）：x"], contract={"status": "failed", "detail": "x"})
    assert [f["code"] for f in rk["factors"]] == ["error"] and rk["score"] == 25
    # runner：contract failed → errors + status failed + delivery_blocked(code=CONTRACT_FAILED)
    td = tmp_path / "run"
    td.mkdir()
    (td / "report.md").write_text("# x", encoding="utf-8")
    rep = {"errors": [], "warnings": [], "contract_verify": {"status": "failed", "code": "CONTRACT_FAILED",
                                                             "passed": 20, "failed": ["C-01.bbox_mm"], "detail": "C-01.bbox_mm 不符"}}
    rs = time.time()
    fr, rk = runner.compute_delivery(str(td), rep, rs)
    assert rep["status"] == "failed" and rk["blocking"] and any("交付契约复测未通过" in e for e in rep["errors"])
    sd = runner.write_delivery_files(str(td), rep, trace=None)
    assert sd["status"] == "failed" and sd["code"] == "CONTRACT_FAILED" and sd["contract"]["status"] == "failed"
    blocked = json.load(open(os.path.join(str(td), "delivery_blocked.json"), encoding="utf-8"))
    assert blocked["code"] == "CONTRACT_FAILED" and any("CONTRACT_FAILED" in a for a in blocked["next_actions"])
    # contract needs_input → warning，不阻断
    td2 = tmp_path / "run2"
    td2.mkdir()
    (td2 / "report.md").write_text("# y", encoding="utf-8")
    rep2 = {"errors": [], "warnings": [], "contract_verify": {"status": "needs_input", "detail": "缺设计单"}}
    runner.compute_delivery(str(td2), rep2, time.time())
    assert rep2["status"] == "needs_input" and not rep2["risk"]["blocking"]
    assert any("交付契约复测未完成" in w for w in rep2["warnings"])


# ---------------------------------------------------------------- 4) 图纸改图守卫（cad-ai-agent 模式）
def _make_dxf(tmp_path):
    import ezdxf
    td = tempfile_dir = str(tmp_path / "edit")
    os.makedirs(tempfile_dir, exist_ok=True)
    p = os.path.join(td, "plate.dxf")
    doc = ezdxf.new("R2010")
    for name, color in (("DIMS", 2), ("NOTES", 3), ("TITLE", 7), ("SEAL", 1), ("REVISION", 6)):
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "DIMS"})
    msp.add_circle((20, 20), 4.5, dxfattribs={"layer": "DIMS"})
    msp.add_text("TITLE BLOCK 图框", dxfattribs={"layer": "TITLE", "height": 5}).set_placement((0, 90))
    msp.add_text("SEAL 盖章", dxfattribs={"layer": "SEAL", "height": 5}).set_placement((80, 90))
    msp.add_text("REV A", dxfattribs={"layer": "REVISION", "height": 3.5}).set_placement((0, 80))
    doc.saveas(p)
    hs = [(e.dxf.handle, e.dxftype(), e.dxf.layer) for e in ezdxf.readfile(p).modelspace()]
    return p, hs


def test_drawing_edit_copies_and_diff(tmp_path):
    src, hs = _make_dxf(tmp_path)
    shutil.copy2(src, src + ".orig")
    line_h = [h for h, t, l in hs if t == "LINE"][0]
    circ_h = [h for h, t, l in hs if t == "CIRCLE"][0]
    plan = {"ops": [
        {"op": "add_text", "text": "改正：孔距 76", "at": [5, -8], "layer": "NOTES", "height": 3.5},
        {"op": "add_line", "start": [0, 0], "end": [0, 80], "layer": "NOTES"},
        {"op": "move_entity", "handle": circ_h, "dx": 2.0, "dy": 0.0},
        {"op": "delete_entity", "handle": line_h}]}
    # 干跑：不写文件
    dry = de.check_plan(src, plan)
    assert dry["ok"] and dry["n_ops"] == 4 and dry["protected_layers"] == ["REVISION", "SEAL", "TITLE"]
    assert not os.path.exists(os.path.splitext(src)[0] + "_rev1.dxf")
    r = de.apply_plan(src, plan)
    assert r["ok"] and r["status"] == "ok" and r["ops_applied"] == 4
    assert r["output"].endswith("plate_rev1.dxf") and os.path.isfile(r["output"])
    assert r["diff"]["added"] == 3 and r["diff"]["removed"] == 2       # 移动按几何签名计为 1 删 + 1 增
    assert r["diff"]["by_layer"]["NOTES"] == {"added": 2, "removed": 0}
    assert r["protected"]["unchanged"] is True and r["protected"]["layers"] == ["REVISION", "SEAL", "TITLE"]
    assert de._sha(src) == r["source_sha256"] == de._sha(src + ".orig")   # 原图一个字节没动
    assert r["output_sha256"] == de._sha(r["output"])
    # 副本可读且改动真的在
    import ezdxf
    doc = ezdxf.readfile(r["output"])
    texts = [e.dxf.text for e in doc.modelspace() if e.dxftype() == "TEXT"]
    assert "改正：孔距 76" in texts and len([e for e in doc.modelspace() if e.dxftype() == "LINE"]) == 1
    assert "改图完成" in de.render_text(r) and "受保护图层未变：是" in de.render_text(r)
    # 不覆盖原图 / 不覆盖已存在文件
    r2 = de.apply_plan(src, {"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "NOTES"}]}, out_path=src)
    assert r2["code"] == "OVERWRITE_REFUSED"
    r3 = de.apply_plan(src, {"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "NOTES"}]}, out_path=r["output"])
    assert r3["code"] == "OUTPUT_EXISTS"
    # 第二次执行自动落到 _rev2
    r4 = de.apply_plan(src, {"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "NOTES"}]})
    assert r4["ok"] and r4["output"].endswith("plate_rev2.dxf")


def test_drawing_edit_protected_layers_and_bad_plans(tmp_path):
    src, hs = _make_dxf(tmp_path)
    title_h = [h for h, t, l in hs if l == "TITLE"][0]
    seal_h = [h for h, t, l in hs if l == "SEAL"][0]
    rev_h = [h for h, t, l in hs if l == "REVISION"][0]
    cases = [
        ({"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "TITLE"}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "TITLE_图框"}]}, "PROTECTED_LAYER"),  # 图层不存在也先按受保护词拒绝
        ({"ops": [{"op": "add_line", "start": [0, 0], "end": [1, 1], "layer": "REVISION"}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "add_line", "start": [0, 0], "end": [1, 1], "layer": "签章区"}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "delete_entity", "handle": title_h}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "move_entity", "handle": seal_h, "dx": 1, "dy": 0}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "delete_entity", "handle": rev_h}]}, "PROTECTED_LAYER"),
        ({"ops": [{"op": "rotate_entity", "handle": title_h}]}, "UNSUPPORTED_OP"),
        ({"ops": [{"op": "add_text", "text": "x", "at": [0, 0], "layer": "NEW_LAYER"}]}, "UNKNOWN_LAYER"),
        ({"ops": [{"op": "add_text", "text": "", "at": [0, 0], "layer": "NOTES"}]}, "BAD_TEXT"),
        ({"ops": [{"op": "add_text", "text": "x", "at": "oops", "layer": "NOTES"}]}, "BAD_POINT"),
        ({"ops": [{"op": "delete_entity", "handle": "FFFF"}]}, "ENTITY_NOT_FOUND"),
        ({"ops": []}, "EMPTY_PLAN"),
        ("{bad json", "PLAN_NOT_JSON"),
    ]
    for plan, code in cases:
        r = de.apply_plan(src, plan)
        assert not r["ok"] and r["status"] == "failed" and r["code"] == code, (plan, r)
    # 受保护图层被拒时绝不产生任何副本
    left = sorted(os.listdir(os.path.dirname(src)))
    assert left == ["plate.dxf"]
    # 干跑同样拒绝
    r = de.check_plan(src, cases[0][0])
    assert not r["ok"] and r["code"] == "PROTECTED_LAYER"
    # 混合计划：一条非法 → 整单拒绝（全有或全无）
    plan = {"ops": [{"op": "add_text", "text": "ok", "at": [0, 0], "layer": "NOTES"},
                    {"op": "delete_entity", "handle": title_h}]}
    r = de.apply_plan(src, plan)
    assert r["code"] == "PROTECTED_LAYER" and r["errors"] and len(r["errors"]) == 1
    assert sorted(os.listdir(os.path.dirname(src))) == ["plate.dxf"]
    assert not de.check_plan(str(tmp_path / "nope.dxf"), plan)["ok"]

    # 真机校准补丁（2026-12-26）：SolidWorks 导出的工程图 DXF 全部在图层 0（无受保护图层名），
    # 标题栏/签章字段（含 \U+XXXX 转义）按文字内容识别为受保护实体，计划级 + 结果级同样强制。
    import ezdxf
    d0 = tmp_path / "layer0"
    d0.mkdir()
    p0 = str(d0 / "sw_base.dxf")
    doc0 = ezdxf.new("R2010")
    msp0 = doc0.modelspace()
    msp0.add_mtext("签\\U+540D", dxfattribs={"layer": "0", "char_height": 3.5}).set_location((10, 10))
    msp0.add_text("审核", dxfattribs={"layer": "0", "height": 3.5}).set_placement((10, 20))
    msp0.add_text("未注倒角 C1", dxfattribs={"layer": "0", "height": 3.5}).set_placement((10, 50))
    msp0.add_line((0, 0), (100, 0), dxfattribs={"layer": "0"})
    doc0.saveas(p0)
    ents = list(ezdxf.readfile(p0).modelspace())
    sign_h = [e.dxf.handle for e in ents if e.dxftype() == "MTEXT"][0]
    note_h = [e.dxf.handle for e in ents if e.dxftype() == "TEXT" and e.dxf.text == "未注倒角 C1"][0]
    line_h = [e.dxf.handle for e in ents if e.dxftype() == "LINE"][0]
    assert de.is_protected_entity(ezdxf.readfile(p0).entitydb[sign_h])       # \U+540D 解码为「签名」
    for bad_plan, code in (
            ({"ops": [{"op": "move_entity", "handle": sign_h, "dx": 999, "dy": 999}]}, "PROTECTED_ENTITY"),
            ({"ops": [{"op": "delete_entity", "handle": sign_h}]}, "PROTECTED_ENTITY"),
            ({"ops": [{"op": "add_text", "text": "批准", "at": [0, 0], "layer": "0"}]}, "PROTECTED_TEXT"),
            ({"ops": [{"op": "add_line", "start": [0, 0], "end": [1, 1], "layer": "0"},
                      {"op": "delete_entity", "handle": sign_h}]}, "PROTECTED_ENTITY")):
        rb = de.apply_plan(p0, bad_plan)
        assert not rb["ok"] and rb["status"] == "failed" and rb["code"] == code, (bad_plan, rb)
    assert sorted(os.listdir(str(d0))) == ["sw_base.dxf"]        # 被拒时不留任何副本
    assert de.check_plan(p0, {"ops": [{"op": "delete_entity", "handle": sign_h}]})["code"] == "PROTECTED_ENTITY"
    # 普通标注/线仍在图层 0，可按白名单改（只写副本；受保护实体指纹核对通过）
    r0 = de.apply_plan(p0, {"ops": [{"op": "move_entity", "handle": note_h, "dx": 1, "dy": 1},
                                    {"op": "delete_entity", "handle": line_h}]})
    assert r0["ok"] and r0["status"] == "ok" and r0["protected"]["entities"] == 2
    assert r0["protected"]["unchanged"] is True and r0["output"].endswith("sw_base_rev1.dxf")
    assert de._sha(p0) == r0["source_sha256"]


# ---------------------------------------------------------------- 智能体 dispatch 与 MCP 版本
def test_agent_dispatch_v32(step_box, tmp_path):
    r = agent.dispatch("fits_check", {"designation": "H7/g6", "size": 50})
    assert r["ok"] and r["status"] == "ok" and r["capability"] == {"id": "fits_check", "level": "stable"}
    assert "间隙" in r["text"] and "H7/g6" in r["text"]
    assert agent.dispatch("fits_check", {"designation": "H7/g6"})["status"] == "needs_input"
    r = agent.dispatch("tolerance_chain_check", {"chain": BASE_CHAIN})
    assert r["ok"] and r["status"] == "ok" and r["mc"]["available"] and "灵敏度" in r["text"]
    r = agent.dispatch("step_verify", {"file_path": step_box, "expect": {"bbox_mm": [100, 80, 10], "volume_mm3": 80000}})
    assert r["ok"] and r["status"] == "ok" and r["capability"]["level"] == "pilot" and "STEP 复测通过" in r["text"]
    r = agent.dispatch("step_verify", {"file_path": step_box, "expect": {"bbox_mm": [1, 1, 1]}})
    assert not r["ok"] and r["status"] == "failed"
    out = _make_out(tmp_path)
    r = agent.dispatch("contract_verify", {"out_dir": out})
    assert r["ok"] and r["status"] == "ok" and r["capability"]["level"] == "pilot" and "交付契约复测" in r["text"]
    src, hs = _make_dxf(tmp_path)
    r = agent.dispatch("drawing_edit", {"file_path": src, "plan": {"ops": [{"op": "add_text", "text": "注", "at": [1, 1], "layer": "NOTES"}]}, "dry_run": True})
    assert r["ok"] and r["status"] == "ok" and r["capability"]["level"] == "pilot"
    r = agent.dispatch("drawing_edit", {"file_path": src, "plan": {"ops": [{"op": "delete_entity", "handle": [h for h, t, l in hs if l == "TITLE"][0]}]}})
    assert not r["ok"] and r["status"] == "failed"


def test_mcp_version_bumped():
    import agent_mcp
    assert agent_mcp.SERVER_VERSION == "3.10.0"
    assert "fits_check" in agent_mcp.INSTRUCTIONS and "step_verify" in agent_mcp.INSTRUCTIONS
    assert "contract_verify" in agent_mcp.INSTRUCTIONS and "drawing_edit" in agent_mcp.INSTRUCTIONS
