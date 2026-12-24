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

# V2.2 钣金 / 焊件特征类型名（IFeature.GetTypeName2 的返回值，官方特征类型表）
SM_BASE_TYPES = {"SheetMetal", "SMBaseFlange"}
SM_FLANGE_TYPES = {"EdgeFlange", "MiterFlange", "SweptFlange", "LoftedFlange"}
SM_BEND_TYPES = {"OneBend", "SketchBend", "SM3dBend", "FlattenBends", "ProcessBends", "Jog"}
SM_OTHER_TYPES = {"Hem", "BreakCorner", "CornerTrim", "CrossBreak", "FormToolInstance"}
SM_ALL_TYPES = SM_BASE_TYPES | SM_FLANGE_TYPES | SM_BEND_TYPES | SM_OTHER_TYPES | {"FlatPattern"}

WELD_MEMBER_TYPES = {"WeldMemberFeat", "StructuralMember"}
WELD_TRIM_TYPES = {"WeldmentTrimFeature", "TrimExtend", "WeldmentTrim"}
WELD_GUSSET_TYPES = {"Gusset", "WeldGusset", "WeldmentGusset", "GussetFeature"}
WELD_ENDCAP_TYPES = {"EndCap", "EndCapFeature"}
WELD_BEAD_TYPES = {"WeldCornerFeat", "WeldBead", "WeldBeadFeat", "CosmeticWeldBead", "WeldBeadFeature"}
# 真机实测：点焊件命令时 SW 会先建「焊件」文件夹特征，类型名 WeldmentFeature
WELD_SIGNAL_TYPES = {"WeldmentFeature"}
WELD_ALL_TYPES = WELD_MEMBER_TYPES | WELD_TRIM_TYPES | WELD_GUSSET_TYPES | WELD_ENDCAP_TYPES | WELD_BEAD_TYPES | WELD_SIGNAL_TYPES

# 3D 草图特征类型（焊件骨架第一步）
_SKETCH3D_TYPES = {"3DProfileFeature", "3DSketch", "3DSketchFeature"}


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


def _sheet_metal_params(ft):
    """从钣金特征只读读取板厚/折弯半径/K 因子（GetDefinition 拿 ISheetMetalFeatureData）。"""
    out = {}
    for getter in ("GetDefinition", "GetSpecificFeature2"):
        d = _safe(lambda: _v(ft, getter))
        if d is None:
            continue
        sm = typed("ISheetMetalFeatureData", d)
        if sm is None:
            continue
        th = _safe(lambda: _v(sm, "Thickness"))
        br = _safe(lambda: _v(sm, "BendRadius"))
        kf = _safe(lambda: _v(sm, "KFactor"))
        if th is not None:
            out["thickness_mm"] = round(float(th) * 1000.0, 4)
        if br is not None:
            out["bend_radius_mm"] = round(float(br) * 1000.0, 4)
        if kf is not None:
            out["k_factor"] = round(float(kf), 4)
        if out:
            break
    return out


def _scan_features(doc, limit=80, want_sketch=None):
    """一趟遍历特征树：收集非占位特征 + 找当前草图的 ProfileFeature 名 + 钣金/焊件模块信号。
    合并只为减少 COM 往返（一趟约 1.4 s，占采集总耗时 85%）。"""
    out, sk_name = [], ""
    meta = {"sm": {}, "cut_list": False, "has_3d_sketch": False}
    try:
        f = doc.FirstFeature()
        while f is not None:
            ft = typed("IFeature", f)
            name = _safe(lambda: _v(ft, "Name"), "")
            ftype = _safe(lambda: _v(ft, "GetTypeName2"), "")
            if ftype in ("CutListFolder", "SubWeldFolder"):
                meta["cut_list"] = True
            if ftype in _SKETCH3D_TYPES or (str(name).replace(" ", "").lower().startswith("3d")):
                meta["has_3d_sketch"] = True
            if not meta["sm"] and (ftype in SM_BASE_TYPES or ftype == "SheetMetalFolder"):
                got = _safe(lambda: _sheet_metal_params(ft), {})
                if got:
                    meta["sm"] = got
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
    return out, sk_name, meta


def summarize_module(feats, meta=None):
    """纯函数：由特征类型列表判定所属模块（part / sheet_metal / weldment）并汇总关键参数。
    不用连 SolidWorks，便于单测；未知字段留空，不臆造数值。"""
    meta = meta or {}
    types = [str((f or {}).get("type") or "") for f in (feats or []) if isinstance(f, dict)]
    tset = set(types)
    sm_base = bool(tset & SM_BASE_TYPES)
    sm_any = bool(tset & SM_ALL_TYPES)
    wm_any = bool(tset & WELD_ALL_TYPES)
    has_3d = bool(meta.get("has_3d_sketch") or (tset & _SKETCH3D_TYPES))
    cut_list = bool(meta.get("cut_list") or ("CutListFolder" in tset) or ("SubWeldFolder" in tset))
    if wm_any:
        return "weldment", {
            "kind": "weldment",
            "members": sum(1 for t in types if t in WELD_MEMBER_TYPES),
            "trims": sum(1 for t in types if t in WELD_TRIM_TYPES),
            "gussets": sum(1 for t in types if t in WELD_GUSSET_TYPES),
            "end_caps": sum(1 for t in types if t in WELD_ENDCAP_TYPES),
            "weld_beads": sum(1 for t in types if t in WELD_BEAD_TYPES),
            "cut_list": cut_list,
            "has_3d_sketch": has_3d,
        }
    if sm_any:
        smp = dict(meta.get("sm") or {})
        return "sheet_metal", {
            "kind": "sheet_metal",
            "base_flange": sm_base,
            "flanges": sum(1 for t in types if t in SM_FLANGE_TYPES),
            "bends": sum(1 for t in types if t in SM_BEND_TYPES),
            "other": sum(1 for t in types if t in SM_OTHER_TYPES),
            "has_flat_pattern": "FlatPattern" in tset,
            "thickness_mm": smp.get("thickness_mm"),
            "bend_radius_mm": smp.get("bend_radius_mm"),
            "k_factor": smp.get("k_factor"),
        }
    return "part", {"kind": "part", "has_3d_sketch": has_3d, "cut_list": cut_list}


def _sketch_name(doc, sk):
    """ISketch 没有 Name 属性：遍历特征树，找 GetSpecificFeature2 指向当前草图的 ProfileFeature。"""
    return _scan_features(doc, limit=0, want_sketch=sk)[1]


def _features(doc, limit=80):
    return _scan_features(doc, limit=limit)[0]


_SEL_KIND_MAP = {1: "edge", 2: "face", 3: "vertex", 4: "plane", 9: "sketch",
                 14: "dimension", 15: "note", 22: "feature", 23: "curve",
                 61: "coordsys", 71: "origin", 75: "surface_body", 76: "body"}


def _sel_kind(sm, idx, t):
    """把选中对象类型细化成可判别类：直线/圆弧/草图点/面/边线/实体等；细分失败退回粗类。"""
    if t == 10:  # swSelSKETCHSEGS
        obj = _safe(lambda: _v(sm, "GetSelectedObject6", idx, -1))
        if obj is not None:
            st = _safe(lambda: int(typed("ISketchSegment", obj).GetType()), -1)
            if st == 0:
                return "line"
            if st == 1:
                return "arc"
        return "sketch_segment"
    if t == 11:
        return "sketch_point"
    if t in _SEL_KIND_MAP:
        return _SEL_KIND_MAP[t]
    return "type_%s" % t


def _selection(doc):
    sm = typed("ISelectionMgr", _safe(lambda: doc.SelectionManager))
    if sm is None:
        return {"count": 0, "raw_types": [], "kinds": []}
    n = _safe(lambda: _v(sm, "GetSelectedObjectCount2", -1), 0) or 0
    types, kinds = [], []
    for i in range(1, int(n) + 1):
        t = _safe(lambda k=i: _v(sm, "GetSelectedObjectType3", k, -1))
        if t is not None:
            t = int(t)
            types.append(t)
            kinds.append(_sel_kind(sm, i, t))
    return {"count": int(n), "raw_types": types, "kinds": kinds}


def _active_command(sw, doc):
    """当前是否有属性页/命令进行中（只读）：绘制圆角等命令打开时，选区属于该命令而非普通草图选择。"""
    ext = typed("IModelDocExtension", _safe(lambda: doc.Extension))
    pmp = _safe(lambda: ext.GetActivePropertyManagerPage(), "") if ext is not None else ""
    pmp = (pmp if isinstance(pmp, str) else str(pmp or "")).strip()
    rci = _safe(lambda: sw.GetRunningCommandInfo(), None)
    cmd_id, title, ui_active = None, "", False
    if isinstance(rci, (tuple, list)) and len(rci) >= 3:
        cmd_id, title, ui_active = rci[0], (rci[1] or ""), bool(rci[2])
    elif rci is not None:
        cmd_id = _safe(lambda: int(rci))
    title = (title if isinstance(title, str) else str(title or "")).strip()
    active = bool(pmp or title or ui_active or (isinstance(cmd_id, int) and cmd_id > 0))
    if not active:
        return None
    return {"pmp": pmp, "cmd_id": cmd_id, "title": title, "ui_active": ui_active}


def _sketch_geometry(sk, limit=40):
    """只读汇总当前草图几何：直线/圆弧段数、直线是否已轴对齐、包围盒(mm)。给建议卡提供事实依据。"""
    out = {"segments": 0, "lines": 0, "arcs": 0, "construction": 0,
           "axis_aligned": True, "bbox_mm": None}
    segs = _safe(lambda: sk.GetSketchSegments(), None)
    if not segs:
        return out
    xs, ys = [], []
    for s in list(segs)[:limit]:
        seg = typed("ISketchSegment", s)
        t = _safe(lambda: int(seg.GetType()), -1)
        cg = bool(_safe(lambda: seg.ConstructionGeometry, False))
        out["segments"] += 1
        if cg:
            out["construction"] += 1
        if t == 0:
            ln = typed("ISketchLine", s)
            p1 = _safe(lambda: ln.GetStartPoint2())
            p2 = _safe(lambda: ln.GetEndPoint2())
            if p1 is not None and p2 is not None:
                x1, y1, x2, y2 = p1.X * 1000.0, p1.Y * 1000.0, p2.X * 1000.0, p2.Y * 1000.0
                xs += [x1, x2]
                ys += [y1, y2]
                if not cg:
                    out["lines"] += 1
                    if abs(x1 - x2) > 0.01 and abs(y1 - y2) > 0.01:
                        out["axis_aligned"] = False
        elif t == 1:
            arc = typed("ISketchArc", s)
            c = _safe(lambda: arc.GetCenterPoint2())
            r = _safe(lambda: arc.GetRadius())
            if c is not None and r is not None:
                xs += [(c.X - r) * 1000.0, (c.X + r) * 1000.0]
                ys += [(c.Y - r) * 1000.0, (c.Y + r) * 1000.0]
            if not cg:
                out["arcs"] += 1
    if xs and ys:
        out["bbox_mm"] = [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]
    return out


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
                "selection": {"count": 0, "raw_types": [], "kinds": []},
                "active_command": None, "mass": None, "module": None, "module_info": None}
    doc = typed("IModelDoc2", doc_raw)

    dtype = DOC_TYPES.get(_safe(lambda: int(_v(doc, "GetType")), 0), "unknown")
    sk = _active_sketch(doc)
    feats, sk_name, meta = _scan_features(doc, limit=80, want_sketch=sk)  # 一趟遍历同时取特征、草图名与模块信号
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
        "active_command": _active_command(sw, doc),
        "mass": None,
        "module": None,
        "module_info": None,
    }
    if dtype == "part":
        mod, minfo = summarize_module(feats, meta)
        state["module"] = mod
        state["module_info"] = minfo

    if sk is not None:
        info = _sketch_info(sk)
        info["name"] = sk_name or "当前草图"
        # 几何摘要只给「欠定义」建议卡用：已完全定义时省掉 GetSketchSegments/端点读数（省约 0.3 s）
        if info.get("status") == "under":
            info["geometry"] = _sketch_geometry(sk)
        state["active_sketch"] = info

    if dtype in ("part", "assembly"):
        state["mass"] = _mass(doc)

    return state
