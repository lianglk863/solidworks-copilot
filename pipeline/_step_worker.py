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
            from simplecadapi.inspect.brep import inspect_step_rbrepinspection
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
        noise = [ln.strip() for ln in buf.getvalue().splitlines() if ("Error" in ln or "FAIL" in ln or "Warning" in ln)]
        _emit({"ok": True, "code": None, "path": path, "bytes": len(raw), "sha256": sha,
               "backend": "SimpleCADAPI %s (OCP/OpenCASCADE)" % ver, "backend_version": ver,
               "inspection": insp, "backend_noise": noise[:5]})
        return 0
    except Exception as e:
        _emit({"ok": False, "code": "STEP_READ_FAILED", "error": "%s: %s" % (type(e).__name__, e),
               "trace": traceback.format_exc()[-600:]})
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
