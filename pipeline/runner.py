# -*- coding: utf-8 -*-
"""V2 设计流水线：设计单 -> 参数校验 -> 建模 -> 装配 -> 工程图 -> 下料 -> 报告。

用法：
    python pipeline/runner.py --spec pipeline/specs/bracket_100x80.json
    python pipeline/runner.py --spec <设计单.json> --out <输出目录>
"""
import argparse
import datetime
import json
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import dfm  # noqa: E402
import spec as spec_mod  # noqa: E402
import cutlist  # noqa: E402
import drafting  # noqa: E402
import modeler  # noqa: E402

DEFAULT_OUT_ROOT = r"D:\deliverables\接收项目\2026-12-23\pipeline_out"
LOG_PATH = os.path.join(ROOT, "logs", "pipeline.log")


def _log(msg):
    line = "%s %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _clash(spec, xs):
    """筋板占位（X:gx..gx+T, Z:T_u..T_u+B）与底板孔是否干涉。返回冲突列表。"""
    b, u, g = spec["base"], spec["upright"], spec["gusset"]
    h = b["holes"]
    if not h["n"] or not g["n"] or not xs:
        return []
    e, d = h["edge"], h["d"]
    pts = [(e, e), (b["L"] - e, e), (b["L"] - e, b["W"] - e), (e, b["W"] - e)] if h["n"] == 4 \
        else [(e, b["W"] / 2.0), (b["L"] - e, b["W"] / 2.0)]
    out = []
    for gx in xs:
        x0, x1, z0, z1 = gx, gx + g["T"], u["T"], u["T"] + g["B"]
        for hx, hy in pts:
            wz = b["W"] - hy  # 草图 y -> 世界 Z（装配平移后）
            nx = min(max(hx, x0), x1)
            nz = min(max(wz, z0), z1)
            if math.hypot(hx - nx, wz - nz) < d / 2.0:
                out.append({"gusset_x_mm": gx, "hole_xy_mm": [hx, wz], "hole_d_mm": d})
    return out


def run(spec_path, out_dir=None, do_drawings=True):
    t0 = time.time()
    spec_raw = json.load(open(spec_path, "r", encoding="utf-8"))
    spec, warns = spec_mod.validate(spec_raw)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = out_dir or os.path.join(DEFAULT_OUT_ROOT, "%s_%s" % (spec["name"], ts))
    dirs = {k: os.path.join(out_dir, k) for k in ("parts", "assembly", "drawings", "cutlist")}
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)

    report = {
        "spec": spec, "spec_path": os.path.abspath(spec_path), "warnings": warns,
        "out_dir": out_dir, "started": ts, "steps": [], "verify": {}, "drawings": [],
        "errors": [],
    }

    def step(name):
        report["steps"].append({"name": name, "at": datetime.datetime.now().strftime("%H:%M:%S")})
        _log("[step] " + name)

    # 1) DFM 参数体检（纯本地规则，先于建模）
    step("DFM 参数体检")
    try:
        rep = dfm.check_params(spec_mod.dfm_params(spec))
        report["dfm"] = rep
        _log("  DFM overall=%s count=%s" % (rep["overall"], rep["count"]))
    except Exception as e:
        report["dfm"] = {"error": str(e)}

    # 2) 建模
    from sw_conn import connect
    sw = connect(mock=False)
    m = modeler.Modeler(sw)
    parts = {}

    for key, fn in (("base", m.build_base), ("upright", m.build_upright), ("gusset", m.build_gusset)):
        step("建模零件 %s" % key)
        try:
            r = fn(spec, dirs["parts"])
            parts[key] = r
            _log("  %s bbox=%s bbox_ok=%s vol_ok=%s size=%s" % (
                key, r["bbox_mm"], r["bbox_ok"], r["volume_ok"], r["bytes"]))
            if not (r["bbox_ok"] and r["volume_ok"]):
                report["errors"].append("%s 回读校验不通过：bbox=%s vol=%s(期望 %s)" % (
                    key, r["bbox_mm"], r["volume_m3"], r["expected_volume_m3"]))
        except Exception as e:
            report["errors"].append("建模 %s 失败：%s" % (key, e))
            _log("  FAIL %s: %r" % (key, e))
            traceback.print_exc()

    report["parts"] = parts
    xs = m.gusset_xs(spec)
    report["verify"]["gusset_xs_mm"] = xs
    clash = _clash(spec, xs)
    report["verify"]["gusset_hole_clash"] = clash
    if clash:
        report["warnings"].append("筋板与底板孔位干涉：%s" % clash)

    # 3) 装配
    asm = None
    if all(k in parts for k in ("base", "upright", "gusset")):
        step("装配")
        try:
            asm = m.build_assembly(spec, dirs["assembly"], parts)
            _log("  asm placed=%s vol_ok=%s" % (len(asm["placed"]), asm["volume_ok"]))
            if not asm["volume_ok"]:
                report["errors"].append("装配体体积校验不通过：%s vs %s %s" % (
                    asm["volume_m3"], asm["expected_volume_m3"], asm.get("volume_err") or ""))
        except Exception as e:
            report["errors"].append("装配失败：%s" % e)
            _log("  FAIL asm: %r" % e)
            traceback.print_exc()
    report["assembly"] = asm

    # 4) 工程图
    if do_drawings:
        jobs = []
        if "base" in parts:
            jobs.append((parts["base"]["path"], "base", "底板"))
        if "upright" in parts:
            jobs.append((parts["upright"]["path"], "upright", "立板"))
        if "gusset" in parts:
            jobs.append((parts["gusset"]["path"], "gusset", "筋板"))
        if asm:
            jobs.append((asm["path"], "bracket", "装配体"))
        for mpath, tag, label in jobs:
            step("工程图 %s" % tag)
            try:
                r = drafting.make_drawing(sw, mpath, os.path.join(dirs["drawings"], tag),
                                          spec["notes"], label)
                report["drawings"].append(r)
                _log("  %s views=%s scale=%s bbox=%s pdf=%s note=%s" % (tag, (r.get("layout") or {}).get("views"), (r.get("layout") or {}).get("scale"), (r.get("layout") or {}).get("bbox_mm"), r["pdf_bytes"], r["pdf_has_note"]))
            except Exception as e:
                report["drawings"].append({"label": label, "error": str(e)})
                report["errors"].append("工程图 %s 失败：%s" % (tag, e))
                _log("  FAIL drw %s: %r" % (tag, e))

    # 5) 下料图 + 切割清单
    step("下料 DXF 与切割清单")
    try:
        cl = cutlist.build(spec, dirs["cutlist"])
        j, md = cutlist.dump(cl, dirs["cutlist"])
        report["cutlist"] = cl
        report["cutlist_files"] = {"json": j, "md": md}
        _log("  cutlist items=%d total_kg=%.4f sheets=%d ok=%s" % (
            len(cl["items"]), cl["total_kg"], cl["sheets_by_area"],
            all(i["dxf_ok"] for i in cl["items"])))
    except Exception as e:
        report["errors"].append("下料失败：%s" % e)
        _log("  FAIL cutlist: %r" % e)

    # 6) 清理：关闭本轮打开的文档，避免 SW 积累过多文档而崩溃
    step("关闭本轮文档")
    try:
        closed = _close_created(sw, out_dir)
        report["docs_closed"] = closed
        _log("  closed %d pipeline docs" % closed)
    except Exception as e:
        report["docs_closed"] = None
        _log("  close docs WARN: %r" % (e,))

    report["elapsed_s"] = round(time.time() - t0, 2)
    _write_report(report, out_dir)
    return report


def _close_created(sw, out_dir):
    """关闭本轮输出目录下保存过的文档（只关这些，不动用户自己开的文档）。"""
    import win32com.client
    base = os.path.abspath(out_dir).lower()
    n = 0
    try:
        docs = list(sw.GetDocuments() or [])
    except Exception:
        return 0
    cand = []
    for x in docs:
        try:
            dd = win32com.client.Dispatch(x)
            pn = dd.GetPathName or ""
            if not pn:
                continue
            if os.path.abspath(pn).lower().startswith(base):
                cand.append((3 if dd.GetType == 3 else (2 if dd.GetType == 2 else 1),
                             os.path.basename(pn), dd.GetTitle))
        except Exception:
            pass
    # 先关工程图、再装配、最后零件（图纸引用零件，反了关不掉）
    for tp, fname, title in sorted(cand, key=lambda c: -c[0]):
        for nm in (fname, title):
            try:
                sw.CloseDoc(nm)
            except Exception:
                pass
            time.sleep(0.2)
        n += 1
    return n


def _write_report(report, out_dir):
    lines = []
    s = report["spec"]
    b, u, g = s["base"], s["upright"], s["gusset"]
    lines.append("# 设计流水线报告 — %s %s" % (s["name"], s["title"]))
    lines.append("")
    lines.append("- 生成时间：%s；耗时 %.1f s；输出目录：`%s`" % (report["started"], report["elapsed_s"], out_dir))
    lines.append("- 状态：%s" % ("全部步骤通过" if not report["errors"] else "有 %d 个错误（见下）" % len(report["errors"])))
    lines.append("")
    lines.append("## 1. 设计单")
    lines.append("")
    lines.append("- 材料：%s，密度 %g kg/m³，表面处理：%s" % (s["material"], s["density_kg_m3"], s["surface"] or "未指定"))
    lines.append("- 底板：%g×%g×%g，%d×φ%g 孔，边距 %g" % (b["L"], b["W"], b["T"], b["holes"]["n"], b["holes"]["d"], b["holes"]["edge"]))
    lines.append("- 立板：%g×%g×%g；筋板：%g×%g×%g ×%d" % (u["W"], u["H"], u["T"], g["B"], g["H"], g["T"], g["n"]))
    if report["warnings"]:
        lines.append("- 提醒：" + "；".join(report["warnings"]))
    lines.append("")
    lines.append("## 2. 建模与回读校验")
    lines.append("")
    lines.append("| 零件 | 文件 | 字节 | 实测包围盒(mm) | 期望包围盒(mm) | 体积 m³ | 期望体积 m³ | 校验 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for k in ("base", "upright", "gusset"):
        p = report["parts"].get(k)
        if not p:
            lines.append("| %s | 缺失 | | | | | | ✗ |" % k)
            continue
        lines.append("| %s | %s | %d | %s | %s | %.6e | %.6e | %s |" % (
            k, os.path.basename(p["path"]), p["bytes"], p["bbox_mm"], p["expected_bbox_mm"],
            p["volume_m3"], p["expected_volume_m3"],
            "通过" if (p["bbox_ok"] and p["volume_ok"]) else "不通过"))
    asm = report.get("assembly")
    if asm:
        lines.append("")
        lines.append("- 装配体：`%s`（%d 字节），体积 %.6e m³（期望 %.6e），校验：%s" % (
            asm["path"], asm["bytes"], asm["volume_m3"] if asm["volume_m3"] is not None else float("nan"),
            asm["expected_volume_m3"], "通过" if asm["volume_ok"] else "不通过"))
        lines.append("- 定位（mm）：" + "；".join("%s (%.0f, %.0f, %.0f)" % (
            q["tag"], q["x_mm"], q["y_mm"], q["z_mm"]) for q in asm["placed"]))
        lines.append("- %s" % asm["note"])
    lines.append("")
    lines.append("## 3. 工程图")
    lines.append("")
    lines.append("| 图 | 视图数 | 缩放 | 排版区(mm) | SLDDRW | PDF | DXF | 技术要求进 PDF | 备注 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for d in report["drawings"]:
        if d.get("error"):
            lines.append("| %s | - | - | - | - | - | - | - | 失败：%s |" % (d.get("label", "?"), d["error"]))
            continue
        lay = d.get("layout") or {}
        lines.append("| %s | %s | %s | %s | %d B | %d B | %d B | %s | %s |" % (
            d["label"], lay.get("views", "?"), lay.get("scale", "?"),
            ",".join(str(x) for x in lay.get("bbox_mm", [])),
            d["slddrw_bytes"], d["pdf_bytes"], d["dxf_bytes"],
            "有" if d["pdf_has_note"] else "无", d["dims_auto_note"]))
    lines.append("")
    if report.get("dfm"):
        d = report["dfm"]
        if "items" in d:
            lines.append("## 4. DFM 参数体检（阈值提示，须按工艺复核）")
            lines.append("")
            lines.append("- 总体：%s；通过 %d / NG %d / 跳过 %d" % (d["overall"], d["count"]["pass"], d["count"]["ng"], d["count"]["skip"]))
            for it in d["items"]:
                lines.append("  - [%s] %s %s — %s" % (it["status"], it["id"], it["name"], it["msg"]))
            lines.append("")
    if report.get("cutlist"):
        lines.append("## 5. 拆解下料")
        lines.append("")
        lines.append(cutlist.render_md(report["cutlist"]))
        lines.append("")
    if report["errors"]:
        lines.append("## 错误")
        lines.append("")
        for e in report["errors"]:
            lines.append("- %s" % e)
        lines.append("")
    lines.append("## 已知边界")
    lines.append("")
    lines.append("- 工程图：三视图 + 标题栏 + 技术要求文字已出并完成缩放/居中排版（A3 模板，图放不下时自动缩比例）；**尺寸标注未自动化**（SW AutoDimension / InsertModelAnnotations 实测不生成尺寸），需在 SW 里人工标。")
    lines.append("- 标题栏：材质显示「未指定」、质量按 SW 默认密度 1000 kg/m³ 计（不是 Q235B 真值）；本轮未自动写入材质属性，下料清单重量按 Q235B/7850 计。")
    lines.append("- 装配体工程图：标准三视图（不显示隐藏线），筋板投影呈三角轮廓；自动缩到 1:2 但标题栏「比例」仍是模板默认 1:1（仅装配图有此不一致）。")
    lines.append("- 装配体：按坐标定位，未加配合约束（改参数后位置由公式重算）。")
    lines.append("- 下料：只出每件的平面轮廓 DXF 与清单，未做自动套料。")
    lines.append("- DFM 阈值仅作入门提示，须按实际工艺与标准原文复核。")
    md = "\n".join(lines) + "\n"
    p_md = os.path.join(out_dir, "report.md")
    p_json = os.path.join(out_dir, "report.json")
    with open(p_md, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    with open(p_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return p_md, p_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-drawings", action="store_true")
    a = ap.parse_args()
    rep = run(a.spec, a.out, do_drawings=not a.no_drawings)
    print("REPORT:", os.path.join(rep["out_dir"], "report.md"))
    print("ERRORS:", len(rep["errors"]))
    for e in rep["errors"]:
        print(" -", e)


if __name__ == "__main__":
    main()
