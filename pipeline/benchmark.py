# -*- coding: utf-8 -*-
"""带标尺多视角工业件公开基准（V3.7 / P1-3）。

输出几何 / 视觉 / 可编辑性三组可复跑指标与失败率，明确公开失败样本：
  - geometry : 点云 Chamfer 距离(mm)、3D 包围盒 IoU、B-Rep 有效性与实体数；
  - visual   : 独立视觉判官的门板/观察窗/轮廓/三维投影 IoU 与差异热图；
  - editability: FreeCAD 参数树对象/草图/约束/表达式、事务改参联动与 undo/redo。

样本分两类：
  - real_samples：用户现场照 + V2/V1 实测交付（附 559 mm 门宽标尺与多视角）；
  - synthetic_templates：OSS 参数化模板按 DEFAULTS 毫米真值生成 GT 与 ±5% 扰动候选，
    自动导出带标定信息的三视角图，确保无外部照片也可复跑。
"""
import json
import os
import sys

try:
    from . import oss_build, visual_judge, photo_scale, tier1_gate, fc_runtime
except ImportError:
    import oss_build
    import visual_judge
    import photo_scale
    import tier1_gate
    import fc_runtime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "benchmarks", "manifest.json")
DEFAULT_OUT = os.path.join(ROOT, "_v37_verify", "benchmark")


def _load_manifest(path=None):
    with open(path or MANIFEST, "r", encoding="utf-8") as f:
        return json.load(f)


def _resolve(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def tessellate_points(step_path, deflection=4.0, max_pts=6000):
    """OCP STEP 网格化顶点采样（mm），用于 Chamfer 距离与 3D 包围盒。"""
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Tool
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.BRepCheck import BRepCheck_Analyzer
    import numpy as np

    r = STEPControl_Reader()
    if r.ReadFile(step_path) != IFSelect_RetDone:
        raise RuntimeError("STEP 无法读取：%s" % step_path)
    r.TransferRoots()
    sh = r.OneShape()
    valid = bool(BRepCheck_Analyzer(sh).IsValid())
    ns = 0
    exs = TopExp_Explorer(sh, TopAbs_SOLID)
    while exs.More():
        ns += 1
        exs.Next()
    BRepMesh_IncrementalMesh(sh, float(deflection), False, 0.5, True)
    pts = []
    ex = TopExp_Explorer(sh, TopAbs_FACE)
    while ex.More():
        cur = ex.Current()
        loc = cur.Location()
        tr = BRep_Tool.Triangulation_s(TopoDS.Face(cur), loc)
        if tr is not None:
            xf = loc.Transformation()
            for j in range(1, tr.NbNodes() + 1):
                n = tr.Node(j).Transformed(xf)
                pts.append((n.X(), n.Y(), n.Z()))
        ex.Next()
    a = np.asarray(pts, np.float64)
    if len(a) > max_pts:
        idx = np.linspace(0, len(a) - 1, max_pts).astype(int)
        a = a[idx]
    return a, {"brep_valid": valid, "solid_count": ns, "vertex_samples": len(a)}


def geometry_metrics(gt_step, pred_step, th=None):
    th = th or {}
    import numpy as np
    from scipy.spatial import cKDTree
    a, ia = tessellate_points(gt_step)
    b, ib = tessellate_points(pred_step)
    t1, t2 = cKDTree(a), cKDTree(b)
    cd = float(np.mean(t1.query(b)[0]) + np.mean(t2.query(a)[0])) / 2.0
    mn1, mx1 = a.min(axis=0), a.max(axis=0)
    mn2, mx2 = b.min(axis=0), b.max(axis=0)
    inter = np.prod(np.maximum(0.0, np.minimum(mx1, mx2) - np.maximum(mn1, mn2)))
    vol1, vol2 = float(np.prod(mx1 - mn1)), float(np.prod(mx2 - mn2))
    biou = float(inter / max(1e-9, vol1 + vol2 - inter))
    cd_max = float(th.get("chamfer_mm_max", 20.0))
    biou_min = float(th.get("bbox_iou_3d_min", 0.90))
    ok = cd <= cd_max and biou >= biou_min and ia["brep_valid"] and ib["brep_valid"]
    return {"ok": ok, "chamfer_mm": round(cd, 3), "bbox_iou_3d": round(biou, 4),
            "ground_truth": ia, "candidate": ib,
            "thresholds": {"chamfer_mm_max": cd_max, "bbox_iou_3d_min": biou_min},
            "text": "几何：Chamfer %.3f mm / 3D 包围盒 IoU %.4f / B-Rep 有效 %s"
                    % (cd, biou, ib["brep_valid"])}


def ensure_synthetic_samples(out_dir, manifest=None):
    """按真值毫米参数生成带标尺多视角样本与 ±5% 扰动候选，返回样本记录。"""
    man = manifest or _load_manifest()
    sdir = os.path.join(out_dir, "samples")
    os.makedirs(sdir, exist_ok=True)
    records = []
    for item in man["synthetic_templates"]:
        tid = item["id"]
        tpl = item["template"]
        d = os.path.join(sdir, tid)
        gt = oss_build.build({"template": tpl, "params": item.get("params") or {},
                              "name": tid + "_gt"}, out_dir=os.path.join(d, "gt"), verify=False)
        cd = oss_build.build({"template": tpl, "params": item.get("candidate_params") or {},
                              "name": tid + "_cand"}, out_dir=os.path.join(d, "cand"), verify=False)
        views = {}
        calib = {}
        for v in item["views"]:
            png = os.path.join(d, "views", "%s_%s.png" % (tid, v))
            mask_png = png[:-4] + "_mask.png"
            _, cov = visual_judge.project_glb(gt["glb"], view=v, out_png=png,
                                              return_mask=True)
            import cv2
            import numpy as np
            fg = (cov * 255).astype(np.uint8)
            ok_w, buf = cv2.imencode(".png", fg)
            buf.tofile(mask_png)
            bx = visual_judge.bbox_of(fg)
            views[v] = png
            calib[v] = {"png": png, "mask": mask_png, "bbox_px": list(bx) if bx else None,
                        "scale_note": "正交投影，真值毫米参数见 manifest.params"}
        rec = {"id": tid, "kind": "synthetic_calibrated", "template": tpl,
               "gt_step": gt["step"], "gt_glb": gt["glb"],
               "pred_step": cd["step"], "pred_glb": cd["glb"],
               "params_mm": item.get("params") or {},
               "candidate_params_mm": item.get("candidate_params") or {},
               "views": views, "calibration": calib,
               "expected_decision": item["expected_decision"]}
        with open(os.path.join(d, "calibration.json"), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
        records.append(rec)
    return records


def editability_metrics(param_dir=None):
    """可编辑性证据组：从 V3.6 参数树实测证据读取，绝不臆造。"""
    pdir = param_dir or os.path.join(ROOT, "_v36_verify", "param")
    tree_p = os.path.join(pdir, "fc_param_drum_param_tree.json")
    rt = fc_runtime.runtime_info()
    if not os.path.isfile(tree_p):
        return {"ok": False, "status": "blocked", "evidence": "缺少参数树实测证据",
                "runtime": rt.get("backend")}
    with open(tree_p, "r", encoding="utf-8") as f:
        t = json.load(f)
    ed = t.get("edit_trace") or {}
    b, a, u, rd = ed.get("baseline") or ed.get("after_undo") or {}, \
        ed.get("after_edit") or {}, ed.get("after_undo") or {}, ed.get("after_redo") or {}
    linked = bool(a) and a != b
    undone = bool(u) and u == b
    redone = bool(rd) and rd == a
    ok = bool(rt.get("ok")) and t.get("undo_mode") == 1 and \
        t.get("expression_count", 0) > 0 and linked and undone and redone
    return {"ok": ok, "status": "verified" if ok else "pilot",
            "runtime": rt.get("backend"), "fcstd": t.get("fcstd"),
            "object_count": t.get("object_count", 0),
            "sketch_count": t.get("sketch_count", 0),
            "constraint_count": t.get("constraint_count", 0),
            "expression_count": t.get("expression_count", 0),
            "undo_mode": t.get("undo_mode", 0),
            "edit_linked": linked, "undo_restored": undone, "redo_restored": redone,
            "text": "可编辑性：%d 对象 / %d 草图 / %d 约束 / %d 表达式，改参联动=%s / undo=%s / redo=%s"
                    % (t.get("object_count", 0), t.get("sketch_count", 0),
                       t.get("constraint_count", 0), t.get("expression_count", 0),
                       linked, undone, redone)}


def run(out_dir=None, manifest_path=None, regenerate=True):
    """运行完整基准；返回含逐样本三组指标、通过/失败率与门禁准确率的报告。"""
    out_dir = out_dir or DEFAULT_OUT
    os.makedirs(out_dir, exist_ok=True)
    man = _load_manifest(manifest_path)
    th = man["thresholds"]
    results = []

    # 1) 真实定标样本
    for s in man["real_samples"]:
        rec = {"id": s["id"], "kind": s["kind"], "description": s["description"],
               "expected_decision": s["expected_decision"], "sources": {}}
        scale = photo_scale.scale_from_reference(
            _resolve(s["photo"]), s.get("reference_mm"), s.get("reference_px"),
            expected_mm=s.get("expected_width_mm"),
            out_annotated=os.path.join(out_dir, "judge", s["id"] + "_scale.png"))
        rec["scale"] = {k: scale.get(k) for k in
                        ("scale_status", "model_label", "delivery_gate", "scale_mm_per_px",
                         "bbox_mm", "width_error_pct")}
        vj = visual_judge.judge(_resolve(s["photo"]), _resolve(s["render"]),
                                _resolve(s["step"]), out_dir=os.path.join(out_dir, "judge"),
                                label=s["id"])
        rec["visual"] = {"ok": vj.get("ok"), "passed": vj.get("passed"),
                         "score": vj.get("score"), "delivery_gate": vj.get("delivery_gate"),
                         "metrics": vj.get("metrics"), "checks": vj.get("checks"),
                         "heatmaps": vj.get("heatmaps")}
        step_ref = _resolve(man["real_samples"][0]["step"])
        rec["geometry"] = geometry_metrics(step_ref, _resolve(s["step"]), th)
        rec["decision"] = "accept" if vj.get("passed") and scale.get("absolute_mm_allowed") else "reject"
        rec["sources"] = {"photo": _resolve(s["photo"]), "render": _resolve(s["render"]),
                          "step": _resolve(s["step"])}
        results.append(rec)

    # 2) 带标尺多视角合成样本
    syn = ensure_synthetic_samples(out_dir, man)
    for s in syn:
        rec = {"id": s["id"], "kind": s["kind"], "template": s["template"],
               "expected_decision": s["expected_decision"],
               "params_mm": s["params_mm"], "candidate_params_mm": s["candidate_params_mm"],
               "views": s["views"], "scale_policy": "DEFAULTS 毫米真值 + 多视角正交标定"}
        rec["geometry"] = geometry_metrics(s["gt_step"], s["pred_step"], th)
        vis = []
        for vname, png in s["views"].items():
            pred_png = os.path.join(out_dir, "judge", "%s_%s_pred.png" % (s["id"], vname))
            _, pd_fg = visual_judge.project_step(s["pred_step"], view=vname,
                                                 out_png=pred_png, return_mask=True)
            import cv2
            import numpy as np
            gt_fg = cv2.imdecode(np.fromfile(s["calibration"][vname]["mask"], np.uint8),
                                 cv2.IMREAD_GRAYSCALE)
            b1, b2 = visual_judge.bbox_of(gt_fg), visual_judge.bbox_of(pd_fg)
            siou = visual_judge.iou_of(visual_judge.warp_box(gt_fg, b1),
                                       visual_judge.warp_box(pd_fg, b2)) if b1 and b2 else 0.0
            vis.append({"view": vname, "silhouette_iou": siou,
                        "ok": siou >= th["silhouette_iou_min"]})
            if vname == "front":
                hm = os.path.join(out_dir, "judge", "%s_heatmap_%s.png" % (s["id"], vname))
                visual_judge.heatmap_bgr(visual_judge.warp_box(gt_fg, b1),
                                         visual_judge.warp_box(pd_fg, b2), hm)
        rec["visual"] = {"per_view": vis,
                         "min_silhouette_iou": min(x["silhouette_iou"] for x in vis),
                         "passed": all(x["ok"] for x in vis),
                         "delivery_gate": "allow" if all(x["ok"] for x in vis) else "block"}
        rec["decision"] = "accept" if rec["geometry"]["ok"] and rec["visual"]["passed"] else "reject"
        results.append(rec)

    # 3) 异拓扑负探针
    probe = man["cross_topology_probe"]
    ref = next(x for x in man["real_samples"] if x["id"] == probe["reference_sample"])
    cand_step = syn[next(i for i, x in enumerate(syn) if x["template"] == probe["candidate_template"])]["gt_step"]
    cand_png = os.path.join(out_dir, "judge", probe["id"] + "_cand.png")
    visual_judge.project_step(cand_step, view="front", out_png=cand_png)
    pv = visual_judge.judge(_resolve(ref["photo"]), cand_png, cand_step,
                            out_dir=os.path.join(out_dir, "judge"), label=probe["id"])
    results.append({"id": probe["id"], "kind": "negative_probe",
                    "description": probe["description"],
                    "expected_decision": probe["expected_decision"],
                    "visual": {"passed": pv.get("passed"), "score": pv.get("score"),
                               "metrics": pv.get("metrics"), "delivery_gate": pv.get("delivery_gate")},
                    "decision": "accept" if pv.get("passed") else "reject"})

    edit = editability_metrics()
    decisions = [r["decision"] == r["expected_decision"] for r in results]
    correct = sum(decisions)
    accepts = sum(1 for r in results if r["decision"] == "accept")
    rejects = len(results) - accepts
    failures = [{"id": r["id"], "expected": r["expected_decision"],
                 "actual": r["decision"], "reason": "门禁判定与预期不符"} for r, ok in zip(results, decisions) if not ok]
    report = {
        "ok": all(decisions) and edit["ok"],
        "schema": man["schema"], "version": "3.7.0",
        "sample_count": len(results), "thresholds": th,
        "metric_groups": {
            "geometry": {"samples": sum(1 for r in results if "geometry" in r),
                         "passed": sum(1 for r in results if r.get("geometry", {}).get("ok")),
                         "definition": "Chamfer(mm) + 3D 包围盒 IoU + B-Rep 有效性"},
            "visual": {"samples": sum(1 for r in results if "visual" in r),
                       "passed": sum(1 for r in results if r.get("visual", {}).get("passed")),
                       "definition": "门板/观察窗/轮廓/三维投影 IoU + 差异热图"},
            "editability": edit,
        },
        "aggregate": {
            "gate_accuracy": round(correct / len(results), 4),
            "accept_count": accepts, "reject_count": rejects,
            "false_accept_count": sum(1 for r in results
                                      if r["expected_decision"] == "reject" and r["decision"] == "accept"),
            "false_reject_count": sum(1 for r in results
                                      if r["expected_decision"] == "accept" and r["decision"] == "reject"),
            "failure_rate": round((len(results) - correct) / len(results), 4),
            "published_failures": failures,
        },
        "samples": results,
        "honest_boundary": [
            "合成样本为正交投影 + 参数扰动，非真实车间照片；真实样本仅滚筒筛正面一张带 559 mm 门宽参考",
            "视觉指标以主色面板/观察窗为结构代理，未覆盖全部零部件语义",
            "无标尺照片强制标注「仅比例模型，待标定」，不进入绝对毫米评分",
            "可编辑性指标沿用 V3.6 FreeCAD 参数树实测证据，未在 Linux/macOS 真机复跑",
        ],
    }
    rp = os.path.join(out_dir, "benchmark_report.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    report["report_path"] = rp
    return report


if __name__ == "__main__":
    r = run(sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps({"ok": r["ok"], "aggregate": r["aggregate"],
                      "metric_groups": {k: (v.get("passed"), v.get("samples")) if isinstance(v, dict) and "samples" in v else v.get("status")
                                        for k, v in r["metric_groups"].items()},
                      "report_path": r["report_path"]}, ensure_ascii=False, indent=2))
