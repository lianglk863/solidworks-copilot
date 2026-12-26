# -*- coding: utf-8 -*-
"""独立进程 DXF 量测探针（V3.2，只读）：用 ezdxf 重新打开下料 DXF，量轮廓/孔/标注文本。

由 pipeline/contract_verify.py 以子进程调用：
    python pipeline/_dxf_measure_worker.py <dxf 路径> [<dxf 路径> ...]
只读：不修改文件、不写盘。stdout 只输出一行：__DXF_MEASURE__ {json}
"""
import hashlib
import json
import math
import os
import sys
import traceback

SENTINEL = "__DXF_MEASURE__ "


def _shoelace(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def measure_file(path):
    import ezdxf
    with open(path, "rb") as f:
        raw = f.read()
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    out = {"path": os.path.abspath(path), "file": os.path.basename(path), "sha256": hashlib.sha256(raw).hexdigest(),
           "bytes": len(raw), "entity_count": 0, "by_layer": {}, "by_type": {},
           "outline": None, "outlines": [], "circles": [], "texts": [],
           "layers": [str(l.dxf.name) for l in doc.layers]}
    for e in msp:
        t = e.dxftype()
        layer = str(e.dxf.layer)
        out["entity_count"] += 1
        out["by_layer"][layer] = out["by_layer"].get(layer, 0) + 1
        out["by_type"][t] = out["by_type"].get(t, 0) + 1
        if t == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1])) for p in e.get_points("xy")]
            closed = bool(e.closed)
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            out["outlines"].append({
                "layer": layer, "closed": closed, "points": len(pts),
                "area_mm2": round(_shoelace(pts), 4) if (closed and len(pts) >= 3) else None,
                "bbox_min": [min(xs), min(ys)] if pts else None,
                "bbox_max": [max(xs), max(ys)] if pts else None,
                "bbox_size_mm": [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4)] if pts else None,
            })
        elif t == "CIRCLE":
            c = e.dxf.center
            r = float(e.dxf.radius)
            out["circles"].append({"x": float(c[0]), "y": float(c[1]), "r_mm": r, "d_mm": round(2.0 * r, 4),
                                   "area_mm2": round(math.pi * r * r, 4), "layer": layer})
        elif t in ("TEXT", "MTEXT"):
            text = e.dxf.text if t == "TEXT" else e.plain_text()
            out["texts"].append({"text": str(text), "layer": layer})
    # 只有恰好一条闭合轮廓才作为主轮廓，多/零条一律留 None（调用方 fail-closed）
    closed = [o for o in out["outlines"] if o["closed"]]
    out["outline"] = closed[0] if len(closed) == 1 and len(out["outlines"]) == 1 else None
    return out


def main(argv):
    if len(argv) < 2:
        sys.stdout.write(SENTINEL + json.dumps({"ok": False, "code": "BAD_ARGS", "error": "用法：_dxf_measure_worker.py <dxf...>"}) + "\n")
        return 2
    files, errors = [], []
    for p in argv[1:]:
        try:
            files.append(measure_file(os.path.abspath(p)))
        except Exception as e:
            errors.append({"path": os.path.abspath(p), "file": os.path.basename(p), "error": "%s: %s" % (type(e).__name__, e),
                           "trace": traceback.format_exc()[-400:]})
    sys.stdout.write(SENTINEL + json.dumps({"ok": True, "files": files, "errors": errors}, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
