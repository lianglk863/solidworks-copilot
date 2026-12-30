# -*- coding: utf-8 -*-
"""独立进程 STEP 只读探针（V3.2，用隔离 venv 里的 SimpleCADAPI/OCP 读 STEP，不依赖 SolidWorks）。

由 pipeline/step_verify.py 以子进程调用：
    <隔离 venv python> pipeline/_step_worker.py <step 路径>
只读：不修改文件、不导出、不联网。stdout 只输出一行：__STEP_PROBE__ {json}
（OCP 读 STEP 时自己往 stdout 打的日志全部重定向进缓冲区，不混进结果。）
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import traceback

SENTINEL = "__STEP_PROBE__ "


def _emit(obj):
    sys.stdout.write(SENTINEL + json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def _enum_name(t):
    """OCP 枚举转短名：GeomAbs_Plane / Line / ...（兼容 str 与 .name 两种绑定形态）。"""
    s = str(getattr(t, "name", None) or t)
    s = s.split(".")[-1].split(":")[0].strip()
    for pref in ("GeomAbs_", "SurfaceType_", "CurveType_"):
        if s.startswith(pref):
            s = s[len(pref):]
    return s or "Unknown"


def _inspect_ocp(path):
    """V4.1.1：不依赖 SimpleCADAPI 的 OCP 直连 STEP 检查（字段与 simplecadapi 输出对齐）。

    干净 CI runner 只装了 cadquery-ocp、没有隔离 simplecadapi venv 时走这里；
    仍是真读磁盘 STEP、由 OCP/OpenCASCADE 独立测量，不是降级成「通过」。
    """
    from collections import Counter
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.Bnd import Bnd_Box
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import (TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID,
                            TopAbs_VERTEX)
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def _cast(kind, s):
        """OCP 7.x: TopoDS.Face_s(s)；OCP 8.x: TopoDS.Face(s)。"""
        fn = getattr(TopoDS, kind + "_s", None) or getattr(TopoDS, kind)
        return fn(s)

    def _new_indexed_map():
        """OCP 7.x: TopTools_IndexedMapOfShape；OCP 8.x: collections.IndexedMap_TopoDS_Shape_*。"""
        for modname, clsname in (
            ("OCP.TopTools", "TopTools_IndexedMapOfShape"),
            ("OCP.collections", "IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher"),
            ("OCP.collections", "IndexedMap_TopoDS_Shape"),
        ):
            try:
                mod = __import__(modname, fromlist=[clsname])
                return getattr(mod, clsname)()
            except Exception:
                continue
        return None

    reader = STEPControl_Reader()
    status = reader.ReadFile(path)
    if status != IFSelect_RetDone:
        raise IOError("STEPControl_Reader.ReadFile 失败：%r" % (status,))
    reader.TransferRoots()
    shape = reader.OneShape()
    if shape is None or shape.IsNull():
        raise IOError("STEP 无几何：TransferRoots 后 OneShape 为空")

    box = Bnd_Box()
    try:
        BRepBndLib.AddOptimal_s(shape, box)
    except Exception:
        BRepBndLib.Add_s(shape, box)
    try:
        cmin, cmax = box.CornerMin(), box.CornerMax()
        bb = [float(cmin.X()), float(cmin.Y()), float(cmin.Z()),
              float(cmax.X()), float(cmax.Y()), float(cmax.Z())]
    except Exception:
        bb = [float(v) for v in box.Get()]

    def _mass(kind):
        prop = GProp_GProps()
        if kind == "volume":
            BRepGProp.VolumeProperties_s(shape, prop)
        else:
            BRepGProp.SurfaceProperties_s(shape, prop)
        c = prop.CentreOfMass()
        return float(prop.Mass()), [float(c.X()), float(c.Y()), float(c.Z())]

    volume, com = _mass("volume")
    area, _ = _mass("area")

    def _count(kind):
        ex = TopExp_Explorer(shape, kind)
        n = 0
        while ex.More():
            n += 1
            ex.Next()
        return n

    fmap = _new_indexed_map()
    emap = _new_indexed_map()
    vmap = _new_indexed_map()
    if fmap is None:
        raise ImportError("OCP 缺少 TopTools IndexedMap 绑定，无法统计唯一面/边/顶点")
    TopExp.MapShapes_s(shape, TopAbs_FACE, fmap)
    TopExp.MapShapes_s(shape, TopAbs_EDGE, emap)
    TopExp.MapShapes_s(shape, TopAbs_VERTEX, vmap)

    stypes = Counter()
    for i in range(1, fmap.Extent() + 1):
        face = _cast("Face", fmap.FindKey(i))
        stypes[_enum_name(BRepAdaptor_Surface(face, True).GetType())] += 1
    etypes = Counter()
    for i in range(1, emap.Extent() + 1):
        edge = _cast("Edge", emap.FindKey(i))
        try:
            etypes[_enum_name(BRepAdaptor_Curve(edge).GetType())] += 1
        except Exception:
            etypes["Unknown"] += 1

    closed = []
    ex = TopExp_Explorer(shape, TopAbs_SHELL)
    while ex.More():
        closed.append(bool(BRep_Tool.IsClosed_s(_cast("Shell", ex.Current()))))
        ex.Next()

    counts = {
        "solid": _count(TopAbs_SOLID),
        "shell": _count(TopAbs_SHELL),
        "face_occurrences": _count(TopAbs_FACE),
        "edge_occurrences": _count(TopAbs_EDGE),
        "vertex_occurrences": _count(TopAbs_VERTEX),
        "unique_faces": fmap.Extent(),
        "unique_edges": emap.Extent(),
        "unique_vertices": vmap.Extent(),
        "open_shell": sum(1 for c in closed if not c),
        "closed_shell": sum(closed),
    }
    insp = {
        "valid": bool(BRepCheck_Analyzer(shape).IsValid()),
        "counts": counts,
        "bounding_box": bb,
        "bbox_min": bb[:3] if len(bb) == 6 else None,
        "bbox_max": bb[3:] if len(bb) == 6 else None,
        "bbox_size_mm": [round(bb[i + 3] - bb[i], 6) for i in range(3)] if len(bb) == 6 else None,
        "volume_mm3": volume,
        "surface_area_mm2": area,
        "center_of_mass": com,
        "surface_type_counts": dict(stypes),
        "edge_type_counts": dict(etypes),
    }
    try:
        import OCP as _ocp
        ver = getattr(_ocp, "__version__", None) or "unknown"
    except Exception:
        ver = "unknown"
    return insp, "OCP/OpenCASCADE %s direct" % ver


def main(argv):
    if len(argv) != 2:
        _emit({"ok": False, "code": "BAD_ARGS", "error": "用法：_step_worker.py <step 路径>"})
        return 2
    path = os.path.abspath(argv[1])
    if not os.path.isfile(path):
        _emit({"ok": False, "code": "FILE_NOT_FOUND", "error": "STEP 文件不存在：%s" % path})
        return 2
    try:
        with open(path, "rb") as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                from simplecadapi.inspect.brep import inspect_step_rbrepinspection
            except Exception:
                inspect_step_rbrepinspection = None
            if inspect_step_rbrepinspection is not None:
                d = inspect_step_rbrepinspection(path).to_dict()
                try:
                    import simplecadapi as _sc
                    ver = getattr(_sc, "__version__", None) or "unknown"
                except Exception:
                    ver = "unknown"
                counts = d.get("counts") or {}
                bb = [float(x) for x in (d.get("bounding_box") or [])]
                insp = {
                    "valid": bool(d.get("valid")),
                    "counts": counts,
                    "bounding_box": bb,
                    "bbox_min": bb[:3] if len(bb) == 6 else None,
                    "bbox_max": bb[3:] if len(bb) == 6 else None,
                    "bbox_size_mm": [round(bb[i + 3] - bb[i], 6) for i in range(3)] if len(bb) == 6 else None,
                    "volume_mm3": float(d.get("volume") or 0.0),
                    "surface_area_mm2": float(d.get("surface_area") or 0.0),
                    "center_of_mass": [float(x) for x in (d.get("center_of_mass") or [])],
                    "surface_type_counts": d.get("surface_type_counts") or {},
                    "edge_type_counts": d.get("edge_type_counts") or {},
                }
                backend = "SimpleCADAPI %s (OCP/OpenCASCADE)" % ver
                backend_version = ver
            else:
                insp, backend = _inspect_ocp(path)
                backend_version = backend.split(" ", 1)[1] if " " in backend else "unknown"
        noise = [ln.strip() for ln in buf.getvalue().splitlines() if ("Error" in ln or "FAIL" in ln or "Warning" in ln)]
        _emit({"ok": True, "code": None, "path": path, "bytes": len(raw), "sha256": sha,
               "backend": backend, "backend_version": backend_version,
               "inspection": insp, "backend_noise": noise[:5]})
        return 0
    except Exception as e:
        _emit({"ok": False, "code": "STEP_READ_FAILED", "error": "%s: %s" % (type(e).__name__, e),
               "trace": traceback.format_exc()[-600:]})
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
