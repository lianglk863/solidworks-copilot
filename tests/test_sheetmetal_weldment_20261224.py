# -*- coding: utf-8 -*-
"""V2.2 钣金 / 焊件模块接入单测（不连 SolidWorks）。

覆盖：
1) sw_state.summarize_module: 特征类型 → 模块（钣金/焊件/普通零件）+ 关键参数汇总；
2) rule_engine: 钣金 SM-01~05、焊件 W-01~05 分支；属性页进行中不出采纳按钮；
3) dfm.check_params: 钣金/焊件工艺规则只在传了相关参数时评估，旧参数集结果不变；
4) agent: 钣金/焊件手动指导主题 + 离线路由 + dfm_check 工具；
5) 面板两个前端都带模块行与选择类型标签。
"""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import agent  # noqa: E402
import dfm  # noqa: E402
import rule_engine as re_  # noqa: E402
import sw_state  # noqa: E402

BASE = json.load(open(os.path.join(ROOT, "sample_state.json"), encoding="utf-8"))
LABELS = ["当前状态", "老手判断", "下一步", "一个坑", "验收"]
RULES = json.load(open(os.path.join(ROOT, "rules", "sop_rules.json"), encoding="utf-8"))["rules"]
PLANES = [{"name": "前视基准面", "type": "RefPlane"}, {"name": "上视基准面", "type": "RefPlane"},
          {"name": "右视基准面", "type": "RefPlane"}, {"name": "原点", "type": "OriginProfileFeature"}]


def mk(module, minfo, **kw):
    s = copy.deepcopy(BASE)
    s.update(active_sketch=None, features=[], selection={"count": 0, "raw_types": [], "kinds": []})
    s["doc"] = dict(s.get("doc") or {}, type="part", name="零件6")
    s["module"] = module
    s["module_info"] = minfo
    s.update(kw)
    return s


def check_card(c):
    assert [r["label"] for r in c["rows"]] == LABELS, [r["label"] for r in c["rows"]]
    for k in ("stage", "rule", "rule_title", "rows", "actions", "ask"):
        assert k in c, "缺字段 " + k
    assert c["rule"] in RULES, "规则号未收录:" + c["rule"]
    assert c["rule_title"] == RULES[c["rule"]]["title"]
    assert c["stage"] == RULES[c["rule"]]["stage"]


def txt(c):
    return " ".join(r["text"] for r in c["rows"])


# ---------------- 1) 模块归类 ----------------

def test_summarize_module():
    sm_feats = PLANES + [{"name": "钣金", "type": "SheetMetalFolder"}, {"name": "基体法兰1", "type": "SMBaseFlange"},
                         {"name": "边线法兰1", "type": "EdgeFlange"}, {"name": "平板型式1", "type": "FlatPattern"}]
    meta = {"sm": {"thickness_mm": 2.0, "bend_radius_mm": 2.0, "k_factor": 0.45}, "cut_list": False, "has_3d_sketch": False}
    mod, info = sw_state.summarize_module(sm_feats, meta)
    assert mod == "sheet_metal" and info["base_flange"] and info["flanges"] == 1 and info["has_flat_pattern"]
    assert info["thickness_mm"] == 2.0 and info["bend_radius_mm"] == 2.0 and info["k_factor"] == 0.45

    # 只有 SheetMetal 基体法兰（无 Folder）也能识别；缺参数不编数
    mod2, info2 = sw_state.summarize_module([{"name": "基体法兰1", "type": "SheetMetal"}], {})
    assert mod2 == "sheet_metal" and info2["base_flange"] and info2["thickness_mm"] is None and not info2["has_flat_pattern"]

    w_feats = [{"name": "3D草图1", "type": "3DProfileFeature"}, {"name": "结构构件1", "type": "WeldMemberFeat"},
               {"name": "结构构件2", "type": "WeldMemberFeat"}, {"name": "剪裁-延伸1", "type": "WeldmentTrimFeature"},
               {"name": "焊缝1", "type": "WeldCornerFeat"}, {"name": "角撑板1", "type": "Gusset"}, {"name": "顶端盖1", "type": "EndCap"}]
    mod3, info3 = sw_state.summarize_module(w_feats, {"cut_list": True})
    assert mod3 == "weldment" and info3["members"] == 2 and info3["trims"] == 1 and info3["weld_beads"] == 1
    assert info3["gussets"] == 1 and info3["end_caps"] == 1 and info3["cut_list"] and info3["has_3d_sketch"]

    # 焊件优先于钣金（带切割清单文件夹的钣金多实体不算焊件）
    mod4, info4 = sw_state.summarize_module(sm_feats + [{"name": "结构构件1", "type": "WeldMemberFeat"}], {"sm": meta["sm"]})
    assert mod4 == "weldment"

    mod5, info5 = sw_state.summarize_module(PLANES + [{"name": "3D草图1", "type": "3DProfileFeature"}], {})
    assert mod5 == "part" and info5["has_3d_sketch"]

    # 真机实测：刚点焊件命令、还没结构构件时，树上只有「焊件」文件夹特征 WeldmentFeature
    mod7, info7 = sw_state.summarize_module(PLANES + [{"name": "焊件", "type": "WeldmentFeature"},
                                                       {"name": "草图1", "type": "ProfileFeature"}], {})
    assert mod7 == "weldment" and info7["members"] == 0 and info7["trims"] == 0

    mod6, _ = sw_state.summarize_module(PLANES + [{"name": "草图1", "type": "ProfileFeature"}], {})
    assert mod6 == "part"
    print("模块归类：OK（钣金/焊件/普通零件 + 3D 草图信号，不编数）")


# ---------------- 2) 建议卡 ----------------

def _sm(t, r, k=0.45, flanges=0, bends=0, flat=False, base=True):
    return {"kind": "sheet_metal", "base_flange": base, "flanges": flanges, "bends": bends, "other": 0,
            "has_flat_pattern": flat, "thickness_mm": t, "bend_radius_mm": r, "k_factor": k}


def test_sheet_metal_cards():
    # R < T → SM-02 开裂
    c = re_.make_card(mk("sheet_metal", _sm(2.0, 1.0)))
    check_card(c)
    assert c["rule"] == "SM-02" and c["subcase"] == "sm_radius_lt_thickness" and c["actions"] == []
    assert "小于板厚" in txt(c) and "开裂" in txt(c) and "R1" in txt(c) and "2 mm" in txt(c)

    # 基体法兰完成，无法兰 → SM-03 边线法兰（真机：SW 会自动生成平板型式，所以 flat=True 也应给 SM-03）
    for fl in (False, True):
        c = re_.make_card(mk("sheet_metal", _sm(2.0, 2.0, flat=fl)))
        check_card(c)
        assert c["rule"] == "SM-03" and c["subcase"] == "sm_add_flange" and "边线法兰" in txt(c) and c["actions"] == []
        assert "平板" in txt(c)

    # 有法兰未展开 → SM-04 平板型式
    c = re_.make_card(mk("sheet_metal", _sm(2.0, 2.0, flanges=2)))
    check_card(c)
    assert c["rule"] == "SM-04" and c["subcase"] == "sm_flat_pattern" and "平板型式" in txt(c) and "DXF" in txt(c)

    # 已展开 → SM-05，孔到折弯线阈值 2.5T+R = 7 mm（t=2, R=2）
    c = re_.make_card(mk("sheet_metal", _sm(2.0, 2.0, flanges=2, flat=True)))
    check_card(c)
    assert c["rule"] == "SM-05" and c["subcase"] == "sm_flat_dfm" and c["actions"] == []
    assert "7 mm" in txt(c) and "2.5" in txt(c) and "折弯线" in txt(c)
    assert any(r.get("min_clearance_mm") == 7.0 for r in c.get("refs", []))

    # 没有基体法兰（只有钣金其它特征/草图）→ SM-01
    c = re_.make_card(mk("sheet_metal", _sm(None, None, base=False)))
    check_card(c)
    assert c["rule"] == "SM-01" and c["subcase"] == "sm_first_base_flange" and "基体法兰" in txt(c)

    # 钣金件里草图完全定义 → SM-01（不提示拉伸凸台做第一个特征）
    sk = {"name": "草图1", "status": "fully", "status_raw": 3}
    c = re_.make_card(mk("sheet_metal", _sm(None, None, base=False), active_sketch=sk))
    check_card(c)
    assert c["rule"] == "SM-01" and c["subcase"] == "sm_first_base_flange" and c["actions"] == []
    assert "基体法兰" in txt(c) and "不能展开" in txt(c)
    print("钣金卡：OK（SM-01 基体法兰 / SM-02 半径<板厚 / SM-03 边线法兰 / SM-04 平板型式 / SM-05 孔到折弯线 7mm）")


def _wd(members=0, trims=0, gussets=0, end_caps=0, beads=0, cut_list=False, has_3d=False):
    return {"kind": "weldment", "members": members, "trims": trims, "gussets": gussets, "end_caps": end_caps,
            "weld_beads": beads, "cut_list": cut_list, "has_3d_sketch": has_3d}


def test_weldment_cards():
    # 啥都没有 → W-01 先画 3D 草图
    c = re_.make_card(mk("weldment", _wd()))
    check_card(c)
    assert c["rule"] == "W-01" and c["subcase"] == "weld_first_3d_sketch" and "3D 草图" in txt(c) and "结构构件" in txt(c)

    # 真机：只有 WeldmentFeature 文件夹（点过焊件命令，还没 3D 草图/结构构件）→ W-01 先画 3D 草图（或 2D 骨架）
    c0 = re_.make_card(mk("weldment", _wd(), features=PLANES + [{"name": "焊件", "type": "WeldmentFeature"}]))
    check_card(c0)
    assert c0["rule"] == "W-01" and c0["subcase"] == "weld_first_3d_sketch" and "3D 草图" in txt(c0)

    # 3D 草图已建 → W-01 结构构件
    c = re_.make_card(mk("weldment", _wd(has_3d=True)))
    check_card(c)
    assert c["rule"] == "W-01" and c["subcase"] == "weld_structural_member" and "结构构件" in txt(c) and "GB/T 6728" in txt(c)

    # 普通零件里只有 3D 草图 + 无实体 → 也提示 W-01
    c = re_.make_card(mk("part", {"kind": "part", "has_3d_sketch": True}, features=PLANES + [{"name": "3D草图1", "type": "3DProfileFeature"}]))
    check_card(c)
    assert c["rule"] == "W-01" and c["subcase"] == "weld_structural_member"

    # 普通零件里草图完全定义 + 有 3D 草图 → W-01（不是拉伸）
    sk = {"name": "3D草图1", "status": "fully", "status_raw": 3}
    c = re_.make_card(mk("part", {"kind": "part", "has_3d_sketch": True}, active_sketch=sk))
    check_card(c)
    assert c["rule"] == "W-01" and c["subcase"] == "weld_structural_member" and c["actions"] == []

    # 多根构件未剪裁 → W-03
    c = re_.make_card(mk("weldment", _wd(members=3, has_3d=True, cut_list=True)))
    check_card(c)
    assert c["rule"] == "W-03" and c["subcase"] == "weld_trim" and "剪裁" in txt(c) and "主管" in txt(c)

    # 单根构件 → 单根提示
    c = re_.make_card(mk("weldment", _wd(members=1, has_3d=True, cut_list=True)))
    check_card(c)
    assert c["rule"] == "W-03" and c["subcase"] == "weld_single_member"

    # 剪裁完成但没角撑板/端盖/焊缝 → W-04
    c = re_.make_card(mk("weldment", _wd(members=3, trims=2, has_3d=True, cut_list=True)))
    check_card(c)
    assert c["rule"] == "W-04" and c["subcase"] == "weld_gusset_bead" and "角撑板" in txt(c) and "焊缝" in txt(c)

    # 都做完 → W-05 切割清单
    c = re_.make_card(mk("weldment", _wd(members=3, trims=2, gussets=1, end_caps=2, beads=2, has_3d=True, cut_list=True)))
    check_card(c)
    assert c["rule"] == "W-05" and c["subcase"] == "weld_cut_list" and "切割清单" in txt(c) and "孤立" in txt(c)
    print("焊件卡：OK（W-01 骨架/结构构件 · W-03 剪裁 · W-04 角撑板焊缝 · W-05 切割清单）")


def test_module_command_active_no_actions():
    # 钣金属性页进行中：边线法兰选了几条边 → 不出采纳按钮，走钣金核对卡
    sk = {"name": "草图2", "status": "under", "status_raw": 2}
    st = mk("sheet_metal", _sm(2.0, 2.0),
            active_sketch=sk,
            selection={"count": 3, "raw_types": [1, 1, 1], "kinds": ["edge", "edge", "edge"]},
            active_command={"pmp": "边线法兰", "cmd_id": 321, "title": "边线法兰", "ui_active": True})
    c = re_.make_card(st)
    check_card(c)
    assert c["stage"] == "钣金" and c["subcase"] == "sm_command_active" and c["actions"] == []
    assert "边线法兰" in txt(c) and "钣金" in txt(c)

    # 基体法兰属性页 → SM-01 核对卡
    st2 = dict(st, active_command={"pmp": "基体法兰", "cmd_id": 320, "title": "基体法兰", "ui_active": True})
    c2 = re_.make_card(st2)
    check_card(c2)
    assert c2["rule"] == "SM-01" and c2["actions"] == [] and "板厚" in txt(c2)

    # 焊件属性页进行中：结构构件 → W-01 核对卡
    st3 = mk("weldment", _wd(has_3d=True),
             selection={"count": 4, "raw_types": [23, 23, 23, 23], "kinds": ["curve"] * 4},
             active_command={"pmp": "结构构件", "cmd_id": 401, "title": "结构构件", "ui_active": True})
    c3 = re_.make_card(st3)
    check_card(c3)
    assert c3["stage"] == "焊件" and c3["rule"] == "W-01" and c3["subcase"] == "weld_command_active" and c3["actions"] == []
    assert "规格" in txt(c3) and "线段" in txt(c3)

    # 焊件里做圆角 → 仍走 S-07 圆角卡（不误判为焊件核对卡）
    st4 = mk("weldment", _wd(members=2), active_command={"pmp": "圆角", "cmd_id": 9, "title": "圆角", "ui_active": True})
    c4 = re_.make_card(st4)
    assert c4["rule"] == "S-07" and c4["subcase"] == "fillet_command_active" and c4["actions"] == []
    print("属性页进行中：OK（钣金/焊件核对卡 + 无采纳按钮；圆角仍走 S-07）")


# ---------------- 3) DFM 工艺规则 ----------------

def test_dfm_process_rules():
    # 旧参数集不受影响
    old = dfm.check_params({"wall_mm": 2, "edge_dist_mm": 10, "hole_pitch_mm": 20, "fillet_r_mm": 1, "hole_d_mm": 6})
    assert old["overall"] == "pass" and all(not i["id"].startswith(("SM-", "W-")) for i in old["items"])

    # 折弯半径 < 板厚 → SM-DFM-01 ng
    r1 = dfm.check_params({"thickness_mm": 2.0, "bend_r_mm": 1.0})
    st = {i["id"]: i["status"] for i in r1["items"]}
    assert st["SM-DFM-01"] == "ng" and st["SM-DFM-02"] == "skip" and r1["overall"] == "ng"

    # 孔边到折弯线：2.5T+R = 7；7 合格、4 不合格
    r2 = dfm.check_params({"thickness_mm": 2.0, "bend_r_mm": 2.0, "hole_to_bend_mm": 7.0})
    st2 = {i["id"]: i["status"] for i in r2["items"]}
    assert st2["SM-DFM-01"] == "pass" and st2["SM-DFM-02"] == "pass"
    r3 = dfm.check_params({"thickness_mm": 2.0, "bend_r_mm": 2.0, "hole_to_bend_mm": 4.0})
    assert {i["id"]: i["status"] for i in r3["items"]}["SM-DFM-02"] == "ng"
    assert any("7" in i["msg"] for i in r3["items"] if i["id"] == "SM-DFM-02")

    # 长槽 4T+R = 10
    r4 = dfm.check_params({"thickness_mm": 2.0, "bend_r_mm": 2.0, "slot_to_bend_mm": 6.0})
    assert {i["id"]: i["status"] for i in r4["items"]}["SM-DFM-03"] == "ng"

    # 焊脚 0.7×薄板厚
    r5 = dfm.check_params({"weld_leg_mm": 3.5, "thin_mm": 5.0})
    assert {i["id"]: i["status"] for i in r5["items"]}["W-DFM-01"] == "pass"
    r6 = dfm.check_params({"weld_leg_mm": 3.0, "thin_mm": 6.0})
    assert {i["id"]: i["status"] for i in r6["items"]}["W-DFM-01"] == "ng"
    print("DFM 工艺规则：OK（R≥T / 孔 2.5T+R / 槽 4T+R / 焊脚 0.7T，旧参数集不受影响）")


# ---------------- 4) 智能体 ----------------

def test_agent_sheetmetal_weldment():
    g = agent.manual_guide("钣金怎么展开")
    assert g["ok"] and "基体法兰" in g["text"] and "平板型式" in g["text"] and "DXF" in g["text"] and "2.5" in g["text"]
    g2 = agent.manual_guide("焊件结构构件怎么加")
    assert g2["ok"] and "结构构件" in g2["text"] and "3D 草图" in g2["text"] and "切割清单" in g2["text"]
    g3 = agent.manual_guide("折弯半径取多少")
    assert g3["ok"] and "折弯" in g3["text"]

    a = agent.Agent()
    r = a.ask("钣金件怎么展开出 DXF", backend="offline")
    assert r["intent"] == "guide" and "平板型式" in r["reply"]
    r2 = a.ask("焊件切割清单怎么出", backend="offline")
    assert r2["intent"] == "guide" and "切割清单" in r2["reply"]

    r3 = agent.dispatch("dfm_check", {"params": {"thickness_mm": 2, "bend_r_mm": 1, "hole_to_bend_mm": 3}})
    assert r3["ok"] and r3["report"]["overall"] == "ng" and "SM-DFM-01" in r3["text"] and "SM-DFM-02" in r3["text"]
    print("智能体：OK（钣金/焊件手动主题 + 离线路由 + dfm_check 工艺参数）")


# ---------------- 5) 面板 ----------------

def test_panels_have_module_rows():
    for name in ("index.html", "ie.html"):
        s = open(os.path.join(ROOT, "panel", name), encoding="utf-8").read()
        for token in ("moduleSummary", "钣金件", "焊件", "切割清单", "边线", "平板型式"):
            assert token in s, "%s 缺 %s" % (name, token)
        assert 'state.module' in s and 'state.module_info' in s
    print("面板：OK（index.html / ie.html 均带模块行与选择类型标签）")


if __name__ == "__main__":
    test_summarize_module()
    test_sheet_metal_cards()
    test_weldment_cards()
    test_module_command_active_no_actions()
    test_dfm_process_rules()
    test_agent_sheetmetal_weldment()
    test_panels_have_module_rows()
    print("ALL PASS")
