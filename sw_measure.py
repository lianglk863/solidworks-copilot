# -*- coding: utf-8 -*-
"""只读测量导出：把 SolidWorks 当前文档的模型真值导成 JSON，供交图体检比对。

原则：全程只读，绝不调用任何写方法（不修改特征、不保存文档、不改选区）。
用法：
    python sw_measure.py                # 打印 JSON 到 stdout
    python sw_measure.py --out truth.json
"""
import datetime
import json
import os
import sys

from sw_conn import typed

DOC_TYPES = {1: "part", 2: "assembly", 3: "drawing"}
_PSEUDO_FOLDERS = {
    "FavoriteFolder", "HistoryFolder", "SelectionSetFolder", "SensorFolder",
    "DocsFolder", "DetailCabinet", "InkMarkupFolder", "EnvFolder",
    "SolidBodyFolder", "SurfaceBodyFolder", "CommentsFolder", "EqnFolder",
    "MaterialFolder", "ConfigTableFolder",
}


def _v(obj, name, *args):
    x = getattr(obj, name)
    return x(*args) if callable(x) else x


def _safe(fn, default=None):
    try:
        v = fn()
        return default if v is None else v
    except Exception:
        return default


def _walk_features(doc, mod, limit=200):
    out = []
    f = doc.FirstFeature()
    while f is not None and len(out) < limit:
        ft = typed("IFeature", f)
        name = _safe(lambda: _v(ft, "Name"), "")
        ftype = _safe(lambda: _v(ft, "GetTypeName2"), "")
        if ftype not in _PSEUDO_FOLDERS:
            out.append((ft, {"name": name, "type": ftype}))
        f = _v(ft, "GetNextFeature")
    return out


def _bbox_mm(doc):
    """IPartDoc.GetPartBox(True) 返回米制 [xmin,ymin,zmin,xmax,ymax,zmax]。"""
    part = typed("IPartDoc", doc)
    box = _safe(lambda: _v(part, "GetPartBox", True))
    if not box or len(box) < 6:
        return None
    try:
        vals = [float(x) for x in box]
    except Exception:
        return None
    x0, y0, z0, x1, y1, z1 = vals[:6]
    dims = {
        "x": round((x1 - x0) * 1000.0, 4),
        "y": round((y1 - y0) * 1000.0, 4),
        "z": round((z1 - z0) * 1000.0, 4),
    }
    return {
        "min_m": [x0, y0, z0], "max_m": [x1, y1, z1],
        "size_mm": dims,
    }


def _mass(doc):
    ext = typed("IModelDocExtension", _safe(lambda: doc.Extension))
    mp = _safe(lambda: ext.CreateMassProperty2())
    if mp is None:
        return None
    mp = typed("IMassProperty", mp)
    mass = _safe(lambda: _v(mp, "Mass"))
    vol = _safe(lambda: _v(mp, "Volume"))
    com = _safe(lambda: _v(mp, "CenterOfMass"))
    out = {}
    if mass is not None:
        out["mass_kg"] = float(mass)
    if vol is not None:
        out["volume_m3"] = float(vol)
    if com and len(com) >= 3:
        try:
            out["center_of_mass_m"] = [float(x) for x in com[:3]]
        except Exception:
            pass
    return out or None


def _holes(feat_infos):
    """从特征树识别孔特征；孔径/孔位取不到就标 None（需人工核对），绝不瞎猜。"""
    holes = []
    for ft, info in feat_infos:
        t = (info["type"] or "").lower()
        n = info["name"] or ""
        if "hole" in t or "孔" in n:
            h = {"feature": n, "type": info["type"], "diameter_mm": None, "position_mm": None}
            try:
                defn = _safe(lambda: _v(ft, "GetDefinition"))
                if defn is not None:
                    d = typed("IHoleWizardFeatureData", defn)
                    dia = _safe(lambda: _v(d, "HoleDiameter"))
                    if dia is not None:
                        h["diameter_mm"] = round(float(dia) * 1000.0, 4)
            except Exception:
                pass
            holes.append(h)
    return holes


def _under_sketches(feat_infos, status_map):
    """遍历 ProfileFeature 的 GetSpecificFeature2，统计欠定义草图。"""
    under = []
    for ft, info in feat_infos:
        if info["type"] != "ProfileFeature":
            continue
        sk = _safe(lambda: _v(ft, "GetSpecificFeature2"))
        if sk is None:
            continue
        raw = _safe(lambda: int(_v(typed("ISketch", sk), "GetConstrainedStatus")))
        key = status_map.get(str(raw), "unknown")
        if key == "under":
            under.append({"name": info["name"], "status_raw": raw})
    return under


def measure(sw):
    """采集当前活动文档真值。sw 必须已连接；无文档时返回 doc=None。"""
    m = None
    try:
        from win32com.client import gencache
        m = gencache.EnsureModule("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 31, 0)
    except Exception:
        pass
    status_map = {"1": "unknown", "2": "under", "3": "fully", "4": "over", "5": "unknown"}
    try:
        root = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(root, "rules", "sop_rules.json"), "r", encoding="utf-8") as f:
            status_map = json.load(f).get("constrained_status", {}).get("map", status_map)
    except Exception:
        pass

    doc_raw = _safe(lambda: sw.ActiveDoc)
    if doc_raw is None:
        return {"source": "solidworks-live", "measured_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "doc": None, "note": "没有打开的文档"}

    doc = typed("IModelDoc2", doc_raw)
    dtype = DOC_TYPES.get(_safe(lambda: int(_v(doc, "GetType")), 0), "unknown")
    feat_infos = _walk_features(doc, m)
    result = {
        "source": "solidworks-live",
        "measured_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "doc": {
            "name": _safe(lambda: _v(doc, "GetTitle"), ""),
            "path": _safe(lambda: _v(doc, "GetPathName"), ""),
            "type": dtype,
        },
        "unit": "mm",
        "features": [info for _, info in feat_infos],
        "bbox": None,
        "mass": None,
        "holes": [],
        "under_sketches": [],
        "material": None,
    }
    if dtype == "part":
        result["bbox"] = _bbox_mm(doc)
        result["mass"] = _mass(doc)
        result["holes"] = _holes(feat_infos)
        result["under_sketches"] = _under_sketches(feat_infos, status_map)
        part = typed("IPartDoc", doc)
        mat = _safe(lambda: _v(part, "GetMaterialPropertyName2", "", ""))
        # GetMaterialPropertyName2 返回 (名称, 数据库路径) 二元组，只取名称
        if isinstance(mat, (list, tuple)):
            mat = next((x for x in mat if isinstance(x, str) and x.strip()), "")
        result["material"] = (str(mat).strip() if mat else None) or None
    elif dtype == "assembly":
        result["mass"] = _mass(doc)
    return result


if __name__ == "__main__":
    from sw_conn import connect
    data = measure(connect(mock=False))
    text = json.dumps(data, ensure_ascii=False, indent=2)
    out_path = None
    if "--out" in sys.argv:
        out_path = sys.argv[sys.argv.index("--out") + 1]
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        print("saved:", out_path)
    else:
        print(text)
