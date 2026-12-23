# -*- coding: utf-8 -*-
"""T2 规则引擎补全单测：新增分支全覆盖 + 卡片结构兼容 + GB 出处校验。"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rule_engine as re_
import server as srv

BASE = json.load(open(os.path.join(re_.ROOT, "sample_state.json"), encoding="utf-8"))
LABELS = ["当前状态", "老手判断", "下一步", "一个坑", "验收"]


def mk(**kw):
    s = copy.deepcopy(BASE)
    s.update(kw)
    return s


def check_struct(c):
    assert isinstance(c, dict)
    for k in ("stage", "rule", "rule_title", "rows", "actions", "ask"):
        assert k in c, "缺少字段 " + k
    assert [r["label"] for r in c["rows"]] == LABELS, [r["label"] for r in c["rows"]]
    assert isinstance(c["actions"], list)


def test_under_subcases():
    feats_only_plane = [{"name": "前视基准面", "type": "RefPlane"}, {"name": "草图1", "type": "ProfileFeature"}]
    feats_with_solid = [{"name": "凸台-拉伸1", "type": "Extrusion"}]
    cases = {
        "first_sketch_origin": mk(active_sketch={"name": "草图1", "status": "under", "status_raw": 2},
                                  features=feats_only_plane, selection={"count": 0, "raw_types": []}),
        "symmetry": mk(active_sketch={"name": "对称草图", "status": "under", "status_raw": 2},
                       features=feats_with_solid, selection={"count": 3, "raw_types": []}),
        "add_relations": mk(active_sketch={"name": "草图2", "status": "under", "status_raw": 2},
                            features=feats_with_solid, selection={"count": 2, "raw_types": []}),
        "select_entities": mk(active_sketch={"name": "草图2", "status": "under", "status_raw": 2},
                              features=feats_with_solid, selection={"count": 0, "raw_types": []}),
    }
    expect = {"first_sketch_origin": "S-01", "symmetry": "S-02",
              "add_relations": "S-03", "select_entities": "S-03"}
    for name, st in cases.items():
        c = re_.make_card(st)
        check_struct(c)
        assert c["subcase"] == name, (name, c.get("subcase"))
        assert c["rule"] == expect[name], (name, c["rule"])
    # 几何关系动作只在选中后给出
    assert len(cases["symmetry"] and re_.make_card(cases["symmetry"])["actions"]) == 1
    assert len(re_.make_card(cases["add_relations"])["actions"]) == 3
    assert len(re_.make_card(cases["select_entities"])["actions"]) == 0
    print("欠定义四细分：OK（S-01/S-02/S-03，动作随选集变化）")


def test_gb_hole():
    st = mk(active_sketch=None,
            features=[{"name": "凸台-拉伸1", "type": "Extrusion"}],
            hole_spec="M6")
    c = re_.make_card(st)
    check_struct(c)
    assert c["rule"] == "H-01" and c["subcase"] == "hole_gb_recommend"
    txt = " ".join(r["text"] for r in c["rows"])
    for token in ("GB/T 196", "GB/T 5277", "GB/T 152.2", "1.5d", "1.2d"):
        assert token in txt, "GB 出处/推荐缺失：" + token
    assert any("source" in r for r in c.get("refs", [])), "refs 未标注出处"
    rec = re_.gb_hole_recommend("M6")
    assert rec["tap_drill_mm"] == 5.0 and rec["clearance_mm"] == 6.6
    assert "GB/T" in rec["source"]
    assert "需" in rec["note"] or "复核" in rec["note"], "未声明标准复核边界"
    allrec = re_.gb_hole_recommend()
    assert set(allrec["specs"]) == {"M6", "M8", "M10"}
    print("孔向导 GB 推荐：OK（M6/M8/M10 + 标准出处与复核提示）")


def test_assembly_subcases():
    two = mk(doc={"name": "装配体1.SLDASM", "path": "", "type": "assembly", "modified": False},
             active_sketch=None,
             features=[{"name": "底板", "type": "Reference"}, {"name": "螺栓", "type": "Reference"}])
    c = re_.make_card(two)
    check_struct(c)
    assert c["rule"] == "A-04" and c["subcase"] == "assembly_mates_dof_interference"
    c2 = re_.make_card(mk(**dict(two, assembly_check={"interference": "2 处"})))
    assert c2["subcase"] == "assembly_interference" and "干涉" in c2["rows"][1]["text"]
    c3 = re_.make_card(mk(**dict(two, assembly_check={"free_components": 1})))
    assert c3["subcase"] == "assembly_dof" and "自由度" in c3["rows"][1]["text"]
    one = mk(doc=two["doc"], active_sketch=None, features=[{"name": "底板", "type": "Reference"}])
    c4 = re_.make_card(one)
    assert c4["rule"] == "A-01" and c4["subcase"] == "assembly_first_fix"
    print("装配自由度/干涉：OK（首件固定 + 配合 + 自由度 + 干涉四分支）")


def test_error_quick():
    topics = re_.list_error_topics()
    assert len(topics) == 10, len(topics)
    assert [t["id"] for t in topics] == ["E-%02d" % i for i in range(1, 11)]
    for t in topics:
        by_id = re_.error_card(t["id"])
        by_kw = re_.error_card(t["keyword"])
        by_sym = re_.error_card(t["symptom"][:4])
        assert by_id is not None and by_id["rule"] == t["rule"]
        assert by_kw is not None and by_kw["rule"] == t["rule"]
        assert by_sym is not None and by_sym["rule"] == t["rule"]
        check_struct(by_id)
        assert by_id["subcase"] == "error_quick"
    assert re_.error_card("完全不存在的报错XYZ") is None
    # make_card 可选 error 参数复用报错卡
    ec = re_.make_card(BASE, error="E-04")
    check_struct(ec) and ec["rule"] == "S-05"
    print("L1 十条报错速查：OK（编号/关键词/症状片段三路命中，结构兼容）")


def test_http():
    c = srv.app.test_client()
    r = c.get("/api/error_quick")
    assert r.status_code == 200 and len(r.get_json()["topics"]) == 10
    r2 = c.get("/api/error_quick?q=E-05")
    assert r2.status_code == 200 and r2.get_json()["card"]["rule"] == "H-01"
    assert c.get("/api/error_quick?q=NOPE").status_code == 404
    assert c.get("/api/selftest").status_code == 200
    assert c.get("/api/snapshot").status_code == 200
    print("HTTP 端点：OK（/api/error_quick、/api/selftest、/api/snapshot）")


if __name__ == "__main__":
    test_under_subcases()
    test_gb_hole()
    test_assembly_subcases()
    test_error_quick()
    test_http()
    print("ALL PASS (T2)")
