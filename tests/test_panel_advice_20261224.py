# -*- coding: utf-8 -*-
"""V2.1.2 面板误建议修复单测。

覆盖三件事：
1) 属性页进行中（绘制圆角等）→ 不出任何「加几何关系」采纳按钮，改出「先确认命令/标半径」卡；
2) 欠定义建议按几何事实说话：轴对齐矩形只缺定位、带圆弧先标 R，选中的是点时不给水平/竖直；
3) 写前预检拦下：属性页进行中、或选中对象与关系不匹配时，拒绝执行 sketch_relation。
"""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rule_engine as re_
import sw_actions
import sw_state

BASE = json.load(open(os.path.join(re_.ROOT, "sample_state.json"), encoding="utf-8"))
LABELS = ["当前状态", "老手判断", "下一步", "一个坑", "验收"]
PLANES_ONLY = [{"name": "前视基准面", "type": "RefPlane"}, {"name": "上视基准面", "type": "RefPlane"},
               {"name": "右视基准面", "type": "RefPlane"}, {"name": "原点", "type": "OriginProfileFeature"},
               {"name": "草图1", "type": "ProfileFeature"}]
WITH_SOLID = [{"name": "凸台-拉伸1", "type": "Extrusion"}]
RECT_GEO = {"segments": 4, "lines": 4, "arcs": 0, "construction": 0, "axis_aligned": True,
            "bbox_mm": [-19.81, -3.15, 80.19, 46.85]}
ROUND_GEO = {"segments": 8, "lines": 4, "arcs": 4, "construction": 0, "axis_aligned": True,
             "bbox_mm": [-19.81, -3.15, 80.19, 46.85]}


def mk(**kw):
    s = copy.deepcopy(BASE)
    s.update(kw)
    return s


def _txt(c):
    return " ".join(r["text"] for r in c["rows"])


def _labels_ok(c):
    assert [r["label"] for r in c["rows"]] == LABELS, [r["label"] for r in c["rows"]]
    for k in ("stage", "rule", "rule_title", "rows", "actions", "ask"):
        assert k in c, "缺字段 " + k


def test_fillet_command_active():
    st = mk(active_sketch={"name": "草图1", "status": "under", "status_raw": 2, "geometry": RECT_GEO},
            features=PLANES_ONLY,
            selection={"count": 4, "raw_types": [11, 11, 11, 11], "kinds": ["sketch_point"] * 4},
            active_command={"pmp": "圆角", "cmd_id": 123, "title": "圆角", "ui_active": True})
    c = re_.make_card(st)
    _labels_ok(c)
    assert c["rule"] == "S-07" and c["subcase"] == "fillet_command_active", c
    assert c["actions"] == [], "属性页进行中不得给采纳按钮"
    assert c["rule_title"], "S-07 规则标题应从 sop_rules.json 取到"
    t = _txt(c)
    for token in ("圆角", "标注每个圆角的尺寸", "✓", "不是", "欠定义"):
        assert token in t, "缺关键提示：" + token
    assert "采纳：加「水平」" not in t
    # 英文标题 / 倒角同样走该分支
    for label, sub in (("Fillet", "fillet_command_active"), ("倒角", "fillet_command_active")):
        c2 = re_.make_card(dict(st, active_command={"pmp": "", "cmd_id": 9, "title": label, "ui_active": True}))
        assert c2["subcase"] == sub and c2["actions"] == [], (label, c2.get("subcase"))
    # 其它命令（拉伸等）→ 通用「命令进行中」卡，同样不出采纳
    c3 = re_.make_card(dict(st, active_command={"pmp": "", "cmd_id": 77, "title": "拉伸", "ui_active": True}))
    _labels_ok(c3)
    assert c3["subcase"] == "command_active" and c3["actions"] == [] and "属性页/命令进行中" in _txt(c3)
    print("属性页进行中：OK（圆角/倒角/通用命令 均不出关系采纳按钮）")


def test_axis_aligned_rect_advice():
    st = mk(active_sketch={"name": "草图1", "status": "under", "status_raw": 2, "geometry": RECT_GEO},
            features=PLANES_ONLY, selection={"count": 0, "raw_types": [], "kinds": []}, active_command=None)
    c = re_.make_card(st)
    _labels_ok(c)
    assert c["subcase"] == "first_sketch_origin" and c["rule"] == "S-01" and c["actions"] == []
    t = _txt(c)
    assert "已水平/竖直" in t and "定位" in t and "重合" in t
    assert "别对已经水平/竖直的边再加水平/竖直关系" in t
    # 圆角确认后（4 直线 + 4 圆弧，仍欠定义）→ 先标 R，不再说贴原点角点
    st2 = mk(active_sketch={"name": "草图1", "status": "under", "status_raw": 2, "geometry": ROUND_GEO},
             features=PLANES_ONLY, selection={"count": 0, "raw_types": [], "kinds": []}, active_command=None)
    c2 = re_.make_card(st2)
    _labels_ok(c2)
    assert c2["subcase"] == "under_has_arcs" and c2["rule"] == "S-07" and c2["actions"] == []
    t2 = _txt(c2)
    assert "半径" in t2 and "R" in t2 and "标注每个圆角的尺寸" in t2 and "水平/竖直" in t2
    print("欠定义按几何事实：OK（轴对齐矩形→定位；带圆弧→先标 R）")


def test_selection_kind_aware_actions():
    base = dict(features=WITH_SOLID, active_command=None,
                active_sketch={"name": "草图2", "status": "under", "status_raw": 2, "geometry": RECT_GEO})
    # 选中 4 个草图点：水平/竖直/等长都加不上 → 无动作
    c = re_.make_card(mk(**dict(base, selection={"count": 4, "raw_types": [11] * 4, "kinds": ["sketch_point"] * 4})))
    assert c["subcase"] == "select_entities" and c["actions"] == [], c
    assert "不是线段/圆弧" in _txt(c)
    # 选中 角点 + 原点 → 只给「重合」
    c2 = re_.make_card(mk(**dict(base, selection={"count": 2, "raw_types": [11, 71], "kinds": ["sketch_point", "origin"]})))
    assert c2["subcase"] == "select_entities"
    assert [a["code"] for a in c2["actions"]] == ["sgCOINCIDENT"], c2["actions"]
    # 选中 2 条直线 → 水平/竖直/等长，无对称
    c3 = re_.make_card(mk(**dict(base, selection={"count": 2, "raw_types": [10, 10], "kinds": ["line", "line"]})))
    assert c3["subcase"] == "add_relations"
    assert [a["code"] for a in c3["actions"]] == ["sgHORIZONTAL2D", "sgVERTICAL2D", "sgEQUAL"], c3["actions"]
    # 选中 直线 + 圆弧 → 不给水平/竖直，只给等长，且判断改成圆弧口径
    c4 = re_.make_card(mk(**dict(base, selection={"count": 2, "raw_types": [10, 10], "kinds": ["line", "arc"]})))
    assert [a["code"] for a in c4["actions"]] == ["sgEQUAL"], c4["actions"]
    assert "圆弧" in _txt(c4)
    # 选中 3 条直线 → 加「对称」
    c5 = re_.make_card(mk(**dict(base, selection={"count": 3, "raw_types": [10, 10, 10], "kinds": ["line"] * 3})))
    assert [a["code"] for a in c5["actions"]] == ["sgHORIZONTAL2D", "sgVERTICAL2D", "sgEQUAL", "sgSYMMETRIC"]
    # 只选 1 个 → 提示还差 1 个，无动作
    c6 = re_.make_card(mk(**dict(base, selection={"count": 1, "raw_types": [10], "kinds": ["line"]})))
    assert c6["actions"] == [] and "只选中 1 个对象" in _txt(c6)
    # 旧状态没有 kinds → 保持原行为（向后兼容）
    c7 = re_.make_card(mk(**dict(base, selection={"count": 2, "raw_types": []})))
    assert c7["subcase"] == "add_relations"
    assert [a["code"] for a in c7["actions"]] == ["sgHORIZONTAL2D", "sgVERTICAL2D", "sgEQUAL"]
    print("选区类型感知：OK（点/原点/直线/圆弧/单对象/旧数据兼容）")


def test_precheck_guards():
    act = {"type": "sketch_relation", "code": "sgHORIZONTAL2D"}
    sk = {"name": "草图1", "status": "under", "status_raw": 2}
    # 属性页进行中 → 拒绝
    before = {"active_sketch": sk, "selection_count": 4, "selection_kinds": ["sketch_point"] * 4,
              "active_command": {"pmp": "圆角", "cmd_id": 1, "title": "圆角", "ui_active": True}}
    err = sw_actions._precheck("sketch_relation", act, before)
    assert err and "属性页" in err and "圆角" in err, err
    # 选中草图点 + 无命令 → 拒绝水平
    err2 = sw_actions._precheck("sketch_relation", act,
                                {"active_sketch": sk, "selection_count": 4, "selection_kinds": ["sketch_point"] * 4})
    assert err2 and "不是直线" in err2, err2
    # 选中 2 条直线 → 放行
    assert sw_actions._precheck("sketch_relation", act,
                                {"active_sketch": sk, "selection_count": 2, "selection_kinds": ["line", "line"]}) is None
    # 等长要 2 条；对称要含中心线（>=3 项）
    eq = {"type": "sketch_relation", "code": "sgEQUAL"}
    assert sw_actions._precheck("sketch_relation", eq,
                                {"active_sketch": sk, "selection_count": 1, "selection_kinds": ["line"]})
    sym = {"type": "sketch_relation", "code": "sgSYMMETRIC"}
    assert sw_actions._precheck("sketch_relation", sym,
                                {"active_sketch": sk, "selection_count": 2, "selection_kinds": ["line", "line"]})
    assert sw_actions._precheck("sketch_relation", sym,
                                {"active_sketch": sk, "selection_count": 3, "selection_kinds": ["line", "line", "line"]}) is None
    # 点+原点 加重合 → 放行
    assert sw_actions._precheck("sketch_relation", {"type": "sketch_relation", "code": "sgCOINCIDENT"},
                                {"active_sketch": sk, "selection_count": 2, "selection_kinds": ["sketch_point", "origin"]}) is None
    print("写前预检：OK（属性页进行中/关系与选区不匹配 均拦截）")


# ---------- 只读采集：假对象验证 _sketch_geometry / _selection / _active_command ----------

class _P(object):
    def __init__(self, x, y):
        self.X = x / 1000.0
        self.Y = y / 1000.0


class _Line(object):
    def __init__(self, p1, p2):
        self._p1, self._p2 = _P(*p1), _P(*p2)
        self.ConstructionGeometry = False

    def GetType(self):
        return 0

    def GetStartPoint2(self):
        return self._p1

    def GetEndPoint2(self):
        return self._p2


class _Arc(object):
    def __init__(self, c, r):
        self._c, self._r = _P(*c), float(r) / 1000.0
        self.ConstructionGeometry = False

    def GetType(self):
        return 1

    def GetCenterPoint2(self):
        return self._c

    def GetRadius(self):
        return self._r


class _Sk(object):
    def __init__(self, segs):
        self._segs = segs

    def GetSketchSegments(self):
        return tuple(self._segs)


@pytest.mark.skipif(sys.platform != "win32", reason="依赖 win32com 假 SolidWorks 对象")
def test_sketch_geometry_fake():
    rect = _Sk([_Line((-19.81, 46.85), (80.19, 46.85)), _Line((-19.81, 46.85), (-19.81, -3.15)),
                _Line((-19.81, -3.15), (80.19, -3.15)), _Line((80.19, 46.85), (80.19, -3.15))])
    g = sw_state._sketch_geometry(rect)
    assert g["segments"] == 4 and g["lines"] == 4 and g["arcs"] == 0
    assert g["axis_aligned"] is True and g["bbox_mm"] == [-19.81, -3.15, 80.19, 46.85], g
    rounded = _Sk(list(rect._segs) + [_Arc((80.19, 46.85), 10), _Arc((-19.81, 46.85), 10)])
    g2 = sw_state._sketch_geometry(rounded)
    assert g2["arcs"] == 2 and g2["lines"] == 4
    assert g2["axis_aligned"] is True
    diag = _Sk([_Line((0, 0), (10, 10))])
    assert sw_state._sketch_geometry(diag)["axis_aligned"] is False
    print("草图几何摘要（假对象）：OK（直线/圆弧计数、轴对齐、包围盒）")


class _Sm(object):
    def __init__(self, types, objs=None):
        self._t, self._o = list(types), list(objs or [])

    def GetSelectedObjectCount2(self, _any):
        return len(self._t)

    def GetSelectedObjectType3(self, i, _any):
        return self._t[i - 1]

    def GetSelectedObject6(self, i, _any):
        return self._o[i - 1] if i - 1 < len(self._o) else None


class _Doc(object):
    def __init__(self, sm):
        self.SelectionManager = sm


@pytest.mark.skipif(sys.platform != "win32", reason="依赖 win32com 假 SolidWorks 对象")
def test_selection_kinds_fake():
    sm = _Sm([10, 10, 11, 71], [_Line((0, 0), (1, 0)), _Arc((0, 0), 5), None, None])
    sel = sw_state._selection(_Doc(sm))
    assert sel["count"] == 4 and sel["raw_types"] == [10, 10, 11, 71], sel
    assert sel["kinds"] == ["line", "arc", "sketch_point", "origin"], sel["kinds"]
    print("选区类型细化（假对象）：OK（直线/圆弧/草图点/原点）")


class _Ext(object):
    def __init__(self, pmp, rci):
        self._pmp, self._rci = pmp, rci

    def GetActivePropertyManagerPage(self):
        return self._pmp

    def GetRunningCommandInfo(self):
        return self._rci


class _Sw(object):
    def __init__(self, rci):
        self._rci = rci

    def GetRunningCommandInfo(self):
        return self._rci


class _DocExt(object):
    def __init__(self, ext):
        self.Extension = ext


@pytest.mark.skipif(sys.platform != "win32", reason="依赖 win32com 假 SolidWorks 对象")
def test_active_command_fake():
    doc = _DocExt(_Ext("圆角", (0, "", False)))
    sw = _Sw((55, "圆角", True))
    ac = sw_state._active_command(sw, doc)
    assert ac and ac["pmp"] == "圆角" and ac["title"] == "圆角" and ac["ui_active"] is True, ac
    # 空闲：ActivePMP=''、RunningCommandInfo=(-3,'',False) → None
    doc2 = _DocExt(_Ext("", (0, "", False)))
    sw2 = _Sw((-3, "", False))
    assert sw_state._active_command(sw2, doc2) is None
    print("属性页/命令探测（假对象）：OK（进行中返回 pmp/title，空闲返回 None）")


if __name__ == "__main__":
    test_fillet_command_active()
    test_axis_aligned_rect_advice()
    test_selection_kind_aware_actions()
    test_precheck_guards()
    test_sketch_geometry_fake()
    test_selection_kinds_fake()
    test_active_command_fake()
    print("ALL PASS (V2.1.2 panel advice fix)")
