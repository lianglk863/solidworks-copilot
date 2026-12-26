# -*- coding: utf-8 -*-
"""实体数值硬校验（V3.3，借鉴 CADSmith「实体生成后先量数值」的做法，代码自写）。

思路来源：CADSmith 在把产物交给视觉评判之前，先用 CAD 内核测量值做一层硬校验
（包围盒、体积、面数、实体有效性）。本模块把这层做成确定性门禁：

    数值门（本模块）→ 通过才允许进入后续评审/出图；不通过直接 failed，不许往下走。

- 只读：用隔离 venv 的 SimpleCADAPI/OCP 子进程重开 STEP（复用 step_verify.measure），不改文件。
- 无需期望也能判的底线（任何实体都应满足）：
    brep_valid / has_solid / volume_positive / area_positive / bbox_positive / faces_ge_4
- 可选期望（expect，全部可选项）：
    bbox_mm / solids / faces / volume_mm3 / surface_area_mm2
  未知期望键 → needs_input（UNKNOWN_METRIC，fail-closed，不忽略）。
- 视觉评判层（review.visual_llm）仍是 blocked：本模块只输出挂点状态，不调用任何视觉模型。

CLI:
    python pipeline/solid_metrics.py 文件.step [--expect-bbox 100,80,10] [--volume-mm3 80000] [--faces 6] [--json]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import step_verify as sv  # noqa: E402

TOL_MM = 0.05
TOL_REL = 0.005
MIN_FACES = 4                      # 闭合实体最少 4 个面（四面体）
EXPECT_KEYS = ("bbox_mm", "solids", "faces", "volume_mm3", "surface_area_mm2")
VISUAL_LAYER = {"status": "blocked", "allowed": False, "capability": "review.visual_llm",
                "reason": "视觉评审需视觉模型 API key 与调用预算（V3.3 未接入）；数值门通过也不等于视觉评审通过"}


def _num_list(v):
    if not isinstance(v, (list, tuple)) or not v:
        return None
    try:
        out = [float(x) for x in v]
    except Exception:
        return None
    return out


def _check(name, ok, expected, actual, detail=""):
    return {"name": name, "ok": bool(ok), "expected": expected, "actual": actual, "detail": detail}


def check(file_path="", expect=None, tol_mm=TOL_MM, tol_rel=TOL_REL, python=None):
    """STEP 实体数值硬校验：先量数值（底线规则），再按可选期望比对。"""
    tol_mm = float(tol_mm)
    tol_rel = float(tol_rel)
    if expect is not None and not isinstance(expect, dict):
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "detail": "expect 必须是对象"}
    exp = dict(expect or {})
    unknown = sorted(set(exp) - set(EXPECT_KEYS))
    if unknown:
        return {"ok": False, "status": "needs_input", "code": "UNKNOWN_METRIC",
                "detail": "不支持的期望键：%s（支持：%s）" % (unknown, list(EXPECT_KEYS))}
    # 先校验期望格式（不合法直接 needs_input，不浪费子进程）
    if "bbox_mm" in exp:
        bb = _num_list(exp["bbox_mm"])
        if bb is None or len(bb) != 3:
            return {"ok": False, "status": "needs_input", "code": "BAD_EXPECT", "detail": "bbox_mm 需要 3 个数字 [长,宽,高]"}
        exp["bbox_mm"] = bb
    for k in ("solids", "faces"):
        if k in exp:
            try:
                exp[k] = int(exp[k])
            except Exception:
                return {"ok": False, "status": "needs_input", "code": "BAD_EXPECT", "detail": "%s 需要整数" % k}
    for k in ("volume_mm3", "surface_area_mm2"):
        if k in exp:
            try:
                exp[k] = float(exp[k])
            except Exception:
                return {"ok": False, "status": "needs_input", "code": "BAD_EXPECT", "detail": "%s 需要数字" % k}

    m = sv.measure(file_path, python=python)
    if not m.get("ok"):
        # 原样透传 fail-closed 原因（文件不存在/非 STEP → needs_input；后端缺失/读失败 → failed）
        return {"ok": False, "status": m.get("status") or "failed", "code": m.get("code") or "STEP_READ_FAILED",
                "detail": m.get("detail") or "STEP 量测失败", "file_path": file_path,
                "visual_layer": dict(VISUAL_LAYER)}

    insp = m["inspection"]
    counts = insp.get("counts") or {}
    st = insp.get("surface_type_counts") or {}
    et = insp.get("edge_type_counts") or {}
    faces = int(sum(st.values())) if st else int(counts.get("unique_faces") or 0)
    edges = int(sum(et.values())) if et else int(counts.get("unique_edges") or 0)
    bbox = insp.get("bbox_size_mm") or []
    metrics = {
        "brep_valid": bool(insp.get("valid")),
        "solids": int(counts.get("solid") or 0),
        "faces": faces,
        "edges": edges,
        "vertices": int(counts.get("unique_vertices") or 0),
        "bbox_size_mm": [round(float(x), 6) for x in bbox],
        "volume_mm3": round(float(insp.get("volume_mm3") or 0.0), 4),
        "surface_area_mm2": round(float(insp.get("surface_area_mm2") or 0.0), 4),
        "surface_type_counts": st,
        "edge_type_counts": et,
        "center_of_mass": insp.get("center_of_mass") or [],
    }

    checks = [
        _check("brep_valid", metrics["brep_valid"], True, metrics["brep_valid"],
               "BRepCheck_Analyzer 判定实体拓扑/几何是否有效"),
        _check("has_solid", metrics["solids"] >= 1, ">=1", metrics["solids"], "至少 1 个实体"),
        _check("volume_positive", metrics["volume_mm3"] > 0, ">0", metrics["volume_mm3"], "实体体积须为正"),
        _check("area_positive", metrics["surface_area_mm2"] > 0, ">0", metrics["surface_area_mm2"], "表面积须为正"),
        _check("bbox_positive", len(metrics["bbox_size_mm"]) == 3 and all(x > 0 for x in metrics["bbox_size_mm"]),
               "三向 >0", metrics["bbox_size_mm"], "包围盒外形尺寸"),
        _check("faces_ge_%d" % MIN_FACES, metrics["faces"] >= MIN_FACES, ">=%d" % MIN_FACES, metrics["faces"],
               "闭合实体最少 %d 个面" % MIN_FACES),
    ]
    if "bbox_mm" in exp:
        e = sorted(exp["bbox_mm"], reverse=True)
        a = sorted(metrics["bbox_size_mm"], reverse=True)
        ok = len(a) == 3 and all(abs(x - y) <= tol_mm for x, y in zip(a, e))
        checks.append(_check("bbox_mm", ok, e, a, "包围盒外形尺寸（降序比，允差 ±%g mm）" % tol_mm))
    if "solids" in exp:
        checks.append(_check("solids", metrics["solids"] == exp["solids"], exp["solids"], metrics["solids"], "实体数"))
    if "faces" in exp:
        checks.append(_check("faces", metrics["faces"] == exp["faces"], exp["faces"], metrics["faces"], "面数（精确）"))
    for k in ("volume_mm3", "surface_area_mm2"):
        if k in exp:
            e = exp[k]
            tol = max(abs(e) * tol_rel, 1e-6)
            checks.append(_check(k, abs(metrics[k] - e) <= tol, e, metrics[k],
                                 "相对允差 %.2f%%" % (tol_rel * 100)))

    failed = [c["name"] for c in checks if not c["ok"]]
    ok = not failed
    out = {
        "ok": ok, "status": "ok" if ok else "failed", "code": None if ok else "SOLID_METRICS_FAILED",
        "file_path": os.path.abspath(file_path) if file_path else "",
        "sha256": m.get("sha256"), "bytes": m.get("bytes"),
        "measured_by": m.get("backend") or "SimpleCADAPI/OCP", "via": m.get("via") or "subprocess:isolated-venv",
        "metrics": metrics, "checks": checks, "passed": len(checks) - len(failed), "failed": failed,
        "visual_layer": dict(VISUAL_LAYER),
        "next_step": ("数值校验通过：可作为后续评审/交付的实体依据；视觉评审挂点 review.visual_llm 仍为 blocked"
                      if ok else "数值校验未通过：禁止进入视觉评审或交付，先修模型后重新导出 STEP 再测"),
    }
    if not ok:
        out["detail"] = "实体数值校验未通过：%s" % "；".join(
            "%s（期望 %s，实测 %s）" % (c["name"], c["expected"], c["actual"]) for c in checks if not c["ok"])
    return out


def render_text(r):
    if not r.get("ok"):
        return "实体数值校验未通过（%s / %s）：%s" % (r.get("status"), r.get("code"), r.get("detail") or "")
    m = r["metrics"]
    lines = [
        "实体数值校验通过：%s（%s）" % (os.path.basename(r.get("file_path") or ""), r.get("measured_by")),
        "- 实体 %d，面 %d，边 %d，顶点 %d；BREP 有效：%s" % (
            m["solids"], m["faces"], m["edges"], m["vertices"], m["brep_valid"]),
        "- 包围盒外形 %s mm；体积 %s mm³；表面积 %s mm²" % (m["bbox_size_mm"], m["volume_mm3"], m["surface_area_mm2"]),
        "- 文件：%s 字节，SHA256 %s…" % (r.get("bytes") or 0, (r.get("sha256") or "")[:16]),
    ]
    for c in r.get("checks") or []:
        mark = "PASS" if c["ok"] else "FAIL"
        if c["name"] in ("bbox_mm", "solids", "faces", "volume_mm3", "surface_area_mm2") or not c["ok"]:
            lines.append("- %s %s：期望 %s，实测 %s%s" % (mark, c["name"], c["expected"], c["actual"],
                                                       ("（%s）" % c["detail"]) if c.get("detail") else ""))
    vl = r.get("visual_layer") or {}
    lines.append("- 视觉评审层：%s（%s）" % (vl.get("status"), vl.get("capability")))
    lines.append("- 下一步：%s" % r.get("next_step"))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="实体数值硬校验（STEP，只读；数值门在视觉评判之前）")
    ap.add_argument("path", help="STEP 文件路径（.step/.stp）")
    ap.add_argument("--expect-bbox", default="", help="期望外形尺寸 mm，如 100,80,10")
    ap.add_argument("--volume-mm3", type=float, default=None, help="期望体积 mm³")
    ap.add_argument("--area-mm2", type=float, default=None, help="期望表面积 mm²")
    ap.add_argument("--solids", type=int, default=None, help="期望实体数")
    ap.add_argument("--faces", type=int, default=None, help="期望面数（精确）")
    ap.add_argument("--tol-mm", type=float, default=TOL_MM, help="包围盒允差 mm，默认 0.05")
    ap.add_argument("--tol-rel", type=float, default=TOL_REL, help="体积/面积相对允差，默认 0.005")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    a = ap.parse_args(argv)
    expect = {}
    if a.expect_bbox:
        expect["bbox_mm"] = [float(x) for x in a.expect_bbox.replace("，", ",").split(",") if x.strip()]
    if a.volume_mm3 is not None:
        expect["volume_mm3"] = a.volume_mm3
    if a.area_mm2 is not None:
        expect["surface_area_mm2"] = a.area_mm2
    if a.solids is not None:
        expect["solids"] = a.solids
    if a.faces is not None:
        expect["faces"] = a.faces
    r = check(a.path, expect or None, tol_mm=a.tol_mm, tol_rel=a.tol_rel)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str) if a.json else render_text(r))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
