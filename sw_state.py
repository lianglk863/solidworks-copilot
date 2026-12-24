# -*- coding: utf-8 -*-
"""只读采集 SolidWorks 当前状态。绝不调用任何写操作（除只读属性/查询方法）。"""
import json
import os

from sw_conn import typed

ROOT = os.path.dirname(os.path.abspath(__file__))
DOC_TYPES = {1: "part", 2: "assembly", 3: "drawing"}

# swConstrainedStatus_e（SolidWorks 2023 实机校准：2=欠定义，3=完全定义，4=过定义）
DEFAULT_STATUS_MAP = {
    "1": "unknown",   # swUnknownConstraint
    "2": "under",     # swUnderConstrained
    "3": "fully",     # swFullyConstrained
    "4": "over",      # swOverConstrained
    "5": "unknown",   # swNoSolution
}

# 特征树里的占位文件夹，不算建模特征
_PSEUDO_FOLDERS = {
    "FavoriteFolder", "HistoryFolder", "SelectionSetFolder", "SensorFolder",
    "DocsFolder", "DetailCabinet", "InkMarkupFolder", "EnvFolder",
    "SolidBodyFolder", "SurfaceBodyFolder", "CommentsFolder", "EqnFolder",
    "MaterialFolder", "ConfigTableFolder",
}


def _v(obj, name, *args):
    """兼容类型化接口与动态分发：无参方法在动态分发里可能表现为属性。"""
    x = getattr(obj, name)
    return x(*args) if callable(x) else x


def _safe(fn, default=None):
    try:
        v = fn()
        return default if v is None else v
    except Exception:
        return default


def _load_status_map():
    try:
        with open(os.path.join(ROOT, "rules", "sop_rules.json"), "r", encoding="utf-8") as f:
            m = json.load(f).get("constrained_status", {}).get("map", {})
            return m or DEFAULT_STATUS_MAP
    except Exception:
        return DEFAULT_STATUS_MAP


def _status_key(raw):
    if raw is None:
        return "unknown"
    return _load_status_map().get(str(raw), "unknown")


def _active_sketch(doc):
    sk = _safe(lambda: doc.GetActiveSketch2())
    if sk is not None:
        return typed("ISketch", sk)
    try:
        return typed("ISketch", doc.SketchManager.ActiveSketch)
    except Exception:
        return None


def _sketch_info(sk):
    raw = _safe(lambda: int(_v(sk, "GetConstrainedStatus")))
    return {
        "status_raw": raw,
        "status": _status_key(raw),
    }


def _scan_features(doc, limit=80, want_sketch=None):
    """一次遍历特征树同时做两件事：收集非占位特征；找与 want_sketch 同一草图的 ProfileFeature 名。
    合并只为一趟 COM 往返（实测一趟约 1.4 s，两趟占采集总耗时 85%）。"""
    out, sk_name = [], ""
    try:
        f = doc.FirstFeature()
        while f is not None:
            ft = typed("IFeature", f)
            name = _safe(lambda: _v(ft, "Name"), "")
            ftype = _safe(lambda: _v(ft, "GetTypeName2"), "")
            if ftype not in _PSEUDO_FOLDERS and len(out) < limit:
                out.append({"name": name, "type": ftype})
            if want_sketch is not None and not sk_name and ftype == "ProfileFeature":
                spec = _safe(lambda: _v(ft, "GetSpecificFeature2"))
                spec_sk = typed("ISketch", spec) if spec is not None else None
                if spec_sk is not None and getattr(spec_sk, "_oleobj_", None) == getattr(want_sketch, "_oleobj_", None):
                    sk_name = name
            f = _v(ft, "GetNextFeature")
    except Exception:
        pass
    return out, sk_name


def _sketch_name(doc, sk):
    """ISketch 没有 Name 属性：遍历特征树，找 GetSpecificFeature2 指向当前草图的 ProfileFeature。"""
    return _scan_features(doc, limit=0, want_sketch=sk)[1]


def _features(doc, limit=80):
    return _scan_features(doc, limit=limit)[0]


def _selection(doc):
    sm = typed("ISelectionMgr", _safe(lambda: doc.SelectionManager))
    if sm is None:
        return {"count": 0, "raw_types": []}
    n = _safe(lambda: _v(sm, "GetSelectedObjectCount2", -1), 0) or 0
    types = []
    for i in range(1, int(n) + 1):
        t = _safe(lambda k=i: _v(sm, "GetSelectedObjectType3", k, -1))
        if t is not None:
            types.append(int(t))
    return {"count": int(n), "raw_types": types}


def _mass(doc):
    ext = typed("IModelDocExtension", _safe(lambda: doc.Extension))
    mp = _safe(lambda: ext.CreateMassProperty2())
    if mp is None:
        return None
    mp = typed("IMassProperty", mp)
    mass = _safe(lambda: _v(mp, "Mass"))
    vol = _safe(lambda: _v(mp, "Volume"))
    if mass is None and vol is None:
        return None
    return {"mass_kg": mass, "volume_m3": vol}


def collect_state(sw, mock=False, sample=None):
    if mock:
        p = sample or os.path.join(ROOT, "sample_state.json")
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    doc_raw = _safe(lambda: sw.ActiveDoc)
    if doc_raw is None:
        return {"doc": None, "active_sketch": None, "features": [],
                "selection": {"count": 0, "raw_types": []}, "mass": None}
    doc = typed("IModelDoc2", doc_raw)

    dtype = DOC_TYPES.get(_safe(lambda: int(_v(doc, "GetType")), 0), "unknown")
    sk = _active_sketch(doc)
    feats, sk_name = _scan_features(doc, limit=80, want_sketch=sk)  # 一趟遍历同时取特征和草图名
    state = {
        "doc": {
            "name": _safe(lambda: _v(doc, "GetTitle"), ""),
            "path": _safe(lambda: _v(doc, "GetPathName"), ""),
            "type": dtype,
            "modified": bool(_safe(lambda: _v(doc, "GetSaveFlag"), False)),
        },
        "active_sketch": None,
        "features": feats,
        "selection": _selection(doc),
        "mass": None,
    }

    if sk is not None:
        info = _sketch_info(sk)
        info["name"] = sk_name or "当前草图"
        state["active_sketch"] = info

    if dtype in ("part", "assembly"):
        state["mass"] = _mass(doc)

    return state
