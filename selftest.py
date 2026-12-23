# -*- coding: utf-8 -*-
"""一键诊断（只读）：逐项报告 COM 只读调用与本地依赖可用性，指出失败项。

设计：
- 每项检查独立 try/except，单项失败不影响其余项，记录耗时与可读原因。
- 只调用只读 API，绝不写模型、不改设置、不弹 SolidWorks 对话框。
- run_selftest() 是纯检查逻辑，可注入 sw / connect_fn，便于无 SW 环境单测。
"""
import time

from sw_conn import typed
from sw_state import _safe, _v


def _active_doc_typed(sw):
    """取活动文档并包成类型化 IModelDoc2（与 sw_state 采集一致）。"""
    return typed("IModelDoc2", _safe(lambda: sw.ActiveDoc))

# 依赖检查（不依赖 COM）
_EXTRA_DEPS = (
    ("pypdf（交图体检文本层）", "pypdf", "__version__"),
    ("reportlab（体检报告导出）", "reportlab", "Version"),
)


def _item(name, fn, skip=None):
    """执行单条检查，返回结构化结果；skip 非空表示跳过（如 MOCK 模式）。"""
    if skip is not None:
        return {"name": name, "status": "skip", "ok": None, "detail": skip, "ms": 0}
    t0 = time.perf_counter()
    try:
        detail = fn()
        detail = "未返回内容" if detail is None else str(detail)[:300]
        ok = True
    except Exception as e:
        detail = "%s: %s" % (type(e).__name__, e)
        ok = False
    return {
        "name": name, "status": "ok" if ok else "fail", "ok": ok,
        "detail": detail, "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _com_checks(sw):
    """返回 (name, fn) 有序列表；每项都基于已附着 sw 做只读调用。"""
    checks = []

    checks.append(("COM 附着 SldWorks", lambda: "已附着，Revision=%s" % (
        _v(sw, "RevisionNumber") if callable(getattr(sw, "RevisionNumber", None))
        else getattr(sw, "RevisionNumber", "?"))))

    def _active_doc():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "COM 可用；当前无活动文档（打开或新建一个文档即可）"
        return "活动文档：%s" % _safe(lambda: _v(doc, "GetTitle"), "?")

    checks.append(("活动文档 ActiveDoc", _active_doc))

    def _doc_props():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "跳过：无活动文档"
        return "类型=%s，标题=%s，路径=%s" % (
            _safe(lambda: _v(doc, "GetType"), "?"),
            _safe(lambda: _v(doc, "GetTitle"), "?"),
            _safe(lambda: _v(doc, "GetPathName"), "") or "(未保存)")

    checks.append(("文档属性 GetType/GetTitle/GetPathName", _doc_props))

    def _features():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "跳过：无活动文档"
        from sw_state import _features as collect_features
        feats = collect_features(doc, limit=20)
        return "读到 %d 个特征%s" % (
            len(feats),
            "，首个=%s(%s)" % (feats[0]["name"], feats[0]["type"]) if feats else "")

    checks.append(("特征树 FirstFeature/GetTypeName2", _features))

    def _sketch_status():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "跳过：无活动文档"
        from sw_state import _active_sketch, _sketch_info
        sk = _active_sketch(doc)
        if sk is None:
            return "未在草图编辑（正常）"
        info = _sketch_info(sk)
        return "草图约束状态=%s（raw=%s）" % (info["status"], info["status_raw"])

    checks.append(("草图状态 GetActiveSketch2/GetConstrainedStatus", _sketch_status))

    def _selection():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "跳过：无活动文档"
        from sw_state import _selection as collect_selection
        sel = collect_selection(doc)
        return "选集可用，选中 %d 个对象" % sel["count"]

    checks.append(("选集 SelectionManager", _selection))

    def _mass():
        doc = _active_doc_typed(sw)
        if doc is None:
            return "跳过：无活动文档"
        from sw_state import _mass as collect_mass
        m = collect_mass(doc)
        if m is None:
            return "质量属性接口可用；当前无实体（质量为空）"
        return "质量=%s kg，体积=%s m³" % (m.get("mass_kg"), m.get("volume_m3"))

    checks.append(("质量属性 CreateMassProperty2", _mass))

    return checks


def run_selftest(sw=None, mock=False, connect_fn=None):
    """逐项执行诊断并返回结构化报告。

    sw: 已附着的 SolidWorks COM 对象（真机由 server 传入，避免重复连接）
    mock: MOCK 预览模式，COM 项标 skip
    connect_fn: 无 sw 且非 mock 时用它获取 sw（可注入以便单测）
    """
    items = []
    skip_reason = "MOCK 预览模式，未连接 SolidWorks" if mock else None
    com_names = [
        "COM 附着 SldWorks",
        "活动文档 ActiveDoc",
        "文档属性 GetType/GetTitle/GetPathName",
        "特征树 FirstFeature/GetTypeName2",
        "草图状态 GetActiveSketch2/GetConstrainedStatus",
        "选集 SelectionManager",
        "质量属性 CreateMassProperty2",
    ]

    if mock:
        items.append(_item("运行模式", lambda: "MOCK 预览（sample_state.json）"))
        for name in com_names:
            items.append(_item(name, None, skip=skip_reason))
    else:
        if sw is None and connect_fn is not None:
            try:
                sw = connect_fn()
            except Exception as e:
                items.append(_item("COM 附着 SldWorks", lambda: (_ for _ in ()).throw(e)))
                sw = None
        if sw is None:
            for name in com_names:
                if name == "COM 附着 SldWorks" and items and items[0]["name"] == name:
                    continue
                items.append(_item(name, None, skip="未连接 SolidWorks"))
        else:
            for name, fn in _com_checks(sw):
                items.append(_item(name, fn))

    # 本地规则引擎与建议卡（不依赖 COM）
    def _rule_engine():
        import rule_engine
        with open(rule_engine.os.path.join(rule_engine.ROOT, "sample_state.json"),
                  "r", encoding="utf-8") as f:
            import json
            sample = json.load(f)
        card = rule_engine.make_card(sample)
        assert isinstance(card, dict) and card.get("rows"), "建议卡结构异常"
        return "规则引擎可用，样例卡 rule=%s，%d 栏" % (card.get("rule"), len(card["rows"]))

    items.append(_item("离线规则引擎 make_card", _rule_engine))

    # 依赖包
    for label, mod, attr in _EXTRA_DEPS:
        def _dep(m=mod, a=attr):
            obj = __import__(m)
            ver = getattr(obj, a, None)
            return "%s 可用%s" % (m, "（%s）" % ver if ver else "")
        items.append(_item(label, _dep))

    failed = [i for i in items if i["status"] == "fail"]
    passed = [i for i in items if i["status"] == "ok"]
    skipped = [i for i in items if i["status"] == "skip"]
    if failed:
        overall = "fail"
    elif skipped:
        overall = "mock" if mock else "partial"
    else:
        overall = "pass"

    return {
        "overall": overall,
        "total": len(items),
        "passed": len(passed),
        "failed": len(failed),
        "skipped": len(skipped),
        "mock": mock,
        "failed_names": [i["name"] for i in failed],
        "items": items,
    }
