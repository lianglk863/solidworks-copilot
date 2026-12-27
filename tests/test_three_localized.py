# -*- coding: utf-8 -*-
"""二类三项本地化单测：文档身份变更重置 / 写前影子备份+写后校验 / 错题→规则号薄弱项。
不依赖 SolidWorks；临时文件都放系统临时目录，不污染生产日志。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from drills import drill_engine
import permissions
import server as srv
import sw_actions


def _state(path, name, dtype="part"):
    return {"doc": {"name": name, "path": path, "type": dtype, "modified": False},
            "active_sketch": None, "features": [], "selection": {"count": 0}, "mass": None}


def test_doc_identity_switch():
    old_logdir = srv.LOG_DIR
    srv.LOG_DIR = tempfile.mkdtemp(prefix="sw_doclog_")  # 切换日志写临时目录，不污染生产 logs
    srv._reset_doc_track()
    a = _state(r"D:\work\gear.SLDPRT", "gear.SLDPRT")
    b = _state(r"D:\work\bracket.SLDPRT", "bracket.SLDPRT")
    # 首次观察不算切换
    assert srv.track_doc_state(a) is False
    assert srv.doc_identity_payload()["session"] == 0
    # 同一文档：不切换、状态缓存保留
    srv._STATE_CACHE["t"] = 12345.0
    assert srv.track_doc_state(_state(r"d:/work/GEAR.SLDPRT", "gear.SLDPRT")) is False
    assert srv._STATE_CACHE["t"] == 12345.0
    # 换文档：立刻清缓存 + 会话号 +1 + 记录切换
    assert srv.track_doc_state(b) is True
    assert srv._STATE_CACHE["t"] == 0.0
    p = srv.doc_identity_payload()
    assert p["session"] == 1 and p["changed"] is True and p["previous_key"] != p["key"]
    # 再采集同一文档：changed 回落，不再重复计数
    assert srv.track_doc_state(b) is False and srv.doc_identity_payload()["changed"] is False
    # 未保存的新文档没有 path，用 名称 区分
    assert srv.track_doc_state(_state("", "零件1.SLDPRT")) is True
    assert srv.track_doc_state(_state("", "零件2.SLDPRT")) is True
    # 关闭文档（无文档）也算切换
    assert srv.track_doc_state(None) is True
    assert srv.doc_identity_payload()["session"] == 4
    log = os.path.join(srv.LOG_DIR, "doc_switch.log")
    assert os.path.isfile(log) and "doc_identity_changed" in open(log, encoding="utf-8").read()
    srv._reset_doc_track()
    srv.LOG_DIR = old_logdir
    srv.MOCK = True
    try:
        j = srv.app.test_client().get("/api/snapshot").get_json()
        assert "doc_identity" in j and "session" in j["doc_identity"]
    finally:
        srv.MOCK = False
    print("本地化1 文档身份变更：OK（切换清状态缓存 + 会话号 +1 + 日志 + snapshot 字段）")


def test_shadow_and_verify():
    tmp = tempfile.mkdtemp(prefix="sw_shadow_")
    # mock 执行 rename：写前/写后影子落盘 + verified
    act = {"type": "rename_feature", "name": "凸台-拉伸1", "new_name": "底板"}
    r = sw_actions.apply_action(None, act, mock=True, shadow_dir=tmp)
    assert r["ok"] and r["verify"]["status"] == "verified" and r["shadow_id"]
    sp = os.path.join(tmp, r["shadow_id"] + ".json")
    assert os.path.isfile(sp)
    rec = json.load(open(sp, encoding="utf-8"))
    assert rec["before"]["feature_names"] != rec["after"]["feature_names"]
    assert rec["action"]["new_name"] == "底板" and rec["verify"]["status"] == "verified"
    # mock 其余两个白名单动作
    r2 = sw_actions.apply_action(None, {"type": "sketch_relation", "code": "sgHORIZONTAL2D"},
                                 mock=True, shadow_dir=tmp)
    assert r2["ok"] and r2["verify"]["status"] == "verified"
    r3 = sw_actions.apply_action(None, {"type": "undo"}, mock=True, shadow_dir=tmp)
    assert r3["ok"] and r3["verify"]["status"] == "verified"

    # 回读判定：rename 不符 → mismatch
    before = sw_actions.summarize_state(
        {"doc": {"name": "p", "type": "part"}, "features": [{"name": "A"}, {"name": "B"}]})
    after_bad = sw_actions.summarize_state(
        {"doc": {"name": "p", "type": "part"}, "features": [{"name": "A"}, {"name": "B"}]})
    v = sw_actions.verify_readback("rename_feature", {"name": "A", "new_name": "C"}, before, after_bad)
    assert v["status"] == "mismatch" and "旧名" in v["detail"]
    # sketch_relation：无任何可观测变化 → uncertain，不冒充成功
    s_b = sw_actions.summarize_state({"doc": {"name": "p", "type": "part", "modified": True},
                                      "active_sketch": {"status": "under", "status_raw": 2},
                                      "features": [{"name": "A"}]})
    s_a = sw_actions.summarize_state({"doc": {"name": "p", "type": "part", "modified": True},
                                      "active_sketch": {"status": "under", "status_raw": 2},
                                      "features": [{"name": "A"}]})
    v2 = sw_actions.verify_readback("sketch_relation", {"code": "sgHORIZONTAL2D"}, s_b, s_a)
    assert v2["status"] == "uncertain"
    # undo：状态没变 → uncertain，并提示重命名不进撤销栈
    v3 = sw_actions.verify_readback("undo", {}, s_b, s_a)
    assert v3["status"] == "uncertain" and "撤销栈" in v3["detail"]
    # 写前预检：没选中 / 同名冲突 / 无此特征 / 同名同新名
    pb = {"active_sketch": {"name": "草图1"}, "selection_count": 0,
          "feature_names": ["A", "B"]}
    assert "没有选中" in sw_actions._precheck("sketch_relation", {"code": "sgEQUAL"}, pb)
    assert "已存在" in sw_actions._precheck("rename_feature", {"name": "A", "new_name": "B"}, pb)
    assert "没找到" in sw_actions._precheck("rename_feature", {"name": "X", "new_name": "Y"}, pb)
    assert "相同" in sw_actions._precheck("rename_feature", {"name": "A", "new_name": "A"}, pb)
    # 回滚指引：rename 明确说明不进撤销栈 + 带旧名 + 影子备份 id
    g = sw_actions.rollback_guide("rename_feature", {"name": "凸台-拉伸1", "new_name": "底板"}, "sid1")
    assert "撤销栈" in g and "凸台-拉伸1" in g and "sid1" in g
    # HTTP：mock 下 /api/apply 返回 verify + rollback
    old_mode = permissions.get_mode
    srv.MOCK = True
    permissions.get_mode = lambda: "standard"
    try:
        j = srv.app.test_client().post("/api/apply", json={
            "confirm": True, "action": {"type": "rename_feature", "name": "凸台-拉伸1", "new_name": "底板"}}).get_json()
        assert j["ok"] is True and j["verify"]["status"] == "verified" and "rollback" in j
    finally:
        permissions.get_mode = old_mode
        srv.MOCK = False
    print("本地化2 写前影子备份/写后校验：OK（3 类动作 verified/uncertain 判定 + 影子落盘 + 回滚指引）")


def test_wrong_to_rule_weak_profile():
    # 错题 → 规则号映射（带规则名/阶段/失分）
    g = drill_engine.grade("D-CSWA-01", {"dims": {"L": 100, "W": 80, "T": 7.5}, "sketch_status": "under"})
    assert not g["passed"] and g["wrong_rules"]
    by = {d["rule"]: d for d in g["wrong_rule_details"]}
    assert "F-02" in by and "拉伸" in by["F-02"]["title"] and by["F-02"]["known"] is True
    assert "S-01" in by and "S-04" in by and by["S-01"]["lost_weight"] > 0
    assert all(i["rule_titles"] for i in g["items"] if i["rule"])
    # 空历史：如实无数据
    empty = os.path.join(tempfile.mkdtemp(prefix="sw_weak_"), "none.jsonl")
    p0 = drill_engine.weak_profile(history_path=empty)
    assert p0["has_data"] is False and p0["weak_rules"] == []
    # 临时历史：两次真实批改记录 → 聚合、排序、优先级、推荐练习
    hist = empty
    g2 = drill_engine.grade("D-CSWA-01", {"dims": {"L": 100, "W": 80, "T": 8}, "sketch_status": "under",
                                          "features": ["Extrusion"], "holes": {"spec": "M6", "count": 4},
                                          "material": "Plain Carbon Steel"})
    r1 = drill_engine.record_attempt(g, source="panel", history_path=hist)
    r2 = drill_engine.record_attempt(g2, source="panel", history_path=hist)
    assert r1 and r2 and os.path.isfile(hist)
    assert "submission" not in r1 and "dims" not in r1  # 不存原始作答
    p = drill_engine.weak_profile(history_path=hist)
    assert p["has_data"] and p["attempts"] == 2 and p["passed"] == 1  # g2 只丢草图定义 20 分，仍过 70 线
    top = p["weak_rules"][0]
    assert top["miss_count"] == 2 and top["priority"] == "高" and top["rule"] in ("S-01", "S-04")
    s04 = [w for w in p["weak_rules"] if w["rule"] == "S-04"][0]
    assert s04["miss_count"] == 2 and s04["lost_weight"] == 40 and s04["title"]
    assert any(x["id"] == "D-CSWA-01" for x in s04["practice"])
    md = drill_engine.render_weak_md(p)
    assert "个性化薄弱项清单" in md and "S-04" in md and "推荐练习" in md
    # HTTP：record=true 才入库；/api/weak_profile 输出
    old_env = os.environ.get("SW_DRILL_HISTORY")
    os.environ["SW_DRILL_HISTORY"] = hist
    try:
        c = srv.app.test_client()
        sub = {"dims": {"L": 100, "W": 80, "T": 8}, "sketch_status": "fully",
               "features": ["Extrusion", "HoleWizard"], "holes": {"spec": "M6", "count": 4},
               "material": "Plain Carbon Steel"}
        j = c.post("/api/drill_grade", json={"drill_id": "D-CSWA-01", "submission": sub}).get_json()
        assert j["passed"] and "recorded" not in j
        assert drill_engine.weak_profile(history_path=hist)["attempts"] == 2  # 未带 record 不写
        j2 = c.post("/api/drill_grade", json={"drill_id": "D-CSWA-01", "submission": sub,
                                              "record": True, "source": "test"}).get_json()
        assert j2["recorded"] is True
        wp = c.get("/api/weak_profile").get_json()
        assert wp["attempts"] == 3 and wp["passed"] == 2
        assert wp["by_source"].get("test") == 1
    finally:
        if old_env is None:
            os.environ.pop("SW_DRILL_HISTORY", None)
        else:
            os.environ["SW_DRILL_HISTORY"] = old_env
    print("本地化3 错题→规则号薄弱项：OK（规则名/失分映射 + 真实历史聚合 + 优先级 + 推荐练习）")


def test_sw_connection_self_heal():
    """SolidWorks 重启后缓存的 COM 连接失效：get_sw 丢弃重连、_state_safe 自动重采，不再卡在「没有打开文档」。"""
    class Dead:
        def RevisionNumber(self):
            raise RuntimeError("RPC server unavailable")

    class Fresh:
        def __init__(self, tag):
            self.tag = tag

        def RevisionNumber(self):
            return "33.1.0"

        def GetDocuments(self):
            return ()

    class Dying:
        """探活那一下还活着（通过 get_sw 复用），采集回来时已断：走 _collect_with_retry 内部重连分支。"""
        def __init__(self):
            self.calls = 0

        def RevisionNumber(self):
            self.calls += 1
            if self.calls > 1:
                raise RuntimeError("RPC server unavailable")
            return "33.1.0"

        def GetDocuments(self):
            return ()

    LIVE = {"doc": {"name": "零件6", "path": "", "type": "part", "modified": True},
            "active_sketch": {"status_raw": 2, "status": "under", "name": "草图1"},
            "features": [{"name": "草图1", "type": "ProfileFeature"}],
            "selection": {"count": 4, "raw_types": [10, 10, 10, 10]}, "mass": None}
    EMPTY = {"doc": None, "active_sketch": None, "features": [],
             "selection": {"count": 0, "raw_types": []}, "mass": None}

    old = (srv.MOCK, srv._sw, srv._sw_error, srv._sw_last_try, srv.connect,
           srv.collect_state, srv.LOG_DIR, srv._STATE_CACHE["t"], srv.USE_WORKER)
    made = []

    def fake_connect(mock=False):
        made.append(Fresh("sw%d" % (len(made) + 1)))
        return made[-1]

    def fake_collect(sw, mock=False):
        if isinstance(sw, Dead) or isinstance(sw, Dying):
            raise RuntimeError("RPC server unavailable")
        return json.loads(json.dumps(LIVE))

    try:
        srv.LOG_DIR = tempfile.mkdtemp(prefix="sw_heal_")
        srv.MOCK = False
        srv.USE_WORKER = False  # 本用例验证直连模式的 get_sw/_collect_with_retry 自愈分支
        srv.connect = fake_connect
        srv.collect_state = fake_collect
        srv._reset_doc_track()

        # 1) 缓存的连接已死（SW 重启过）→ get_sw 丢弃并重连
        srv._sw = Dead()
        srv._STATE_CACHE.update({"t": 0.0, "state": None, "err": None})
        sw = srv.get_sw()
        assert sw is made[0] and len(made) == 1
        # 2) 活连接复用，不重复连
        assert srv.get_sw() is sw and len(made) == 1
        # 3) 写入凭据路径：采集抛错的连接被丢弃，下一次请求自动重连拿到真实状态
        srv._sw = Dead()
        srv._STATE_CACHE.update({"t": 0.0, "state": None, "err": None})
        st, err = srv._state_safe()
        assert err is None and st["doc"]["name"] == "零件6" and len(made) == 2
        # 4) 探活通过但采集时已断（doc 为空且连接死）→ _collect_with_retry 内部重连重采一次
        srv.collect_state = lambda sw, mock=False: (
            json.loads(json.dumps(EMPTY)) if isinstance(sw, Dying) else json.loads(json.dumps(LIVE)))
        srv._sw = Dying()
        srv._STATE_CACHE.update({"t": 0.0, "state": None, "err": None})
        st, err = srv._state_safe()
        assert err is None and st["doc"]["name"] == "零件6" and st["active_sketch"]["status"] == "under"
        assert len(made) == 3
        # 5) 真的没打开文档：不误判断线、不重连
        srv.collect_state = lambda sw, mock=False: json.loads(json.dumps(EMPTY))
        srv._STATE_CACHE.update({"t": 0.0, "state": None, "err": None})
        n_before = len(made)
        st, err = srv._state_safe()
        assert st["doc"] is None and err is None and len(made) == n_before and srv._sw is made[-1]
    finally:
        (srv.MOCK, srv._sw, srv._sw_error, srv._sw_last_try, srv.connect,
         srv.collect_state, srv.LOG_DIR, _t, srv.USE_WORKER) = old
        srv._STATE_CACHE["t"] = _t
        srv._reset_doc_track()
    print("本地化4 COM 连接自愈：OK（SW 重启后 get_sw 丢弃重连 + 空文档不误判 + 采集中途断线重采）")


if __name__ == "__main__":
    test_doc_identity_switch()
    test_shadow_and_verify()
    test_wrong_to_rule_weak_profile()
    test_sw_connection_self_heal()
    print("ALL PASS (二类三项本地化)")
