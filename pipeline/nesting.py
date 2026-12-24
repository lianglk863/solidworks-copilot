# -*- coding: utf-8 -*-
"""2D 下料套料（搬运自 MIT 项目 skulitom/Nestbolt v0.5.0）。

把 cutlist 拆出的板件按板厚分组，导出组合 DXF（OUTLINE + HOLES，单位 mm），
调用随项目附带的 Nestbolt 官方 Windows 二进制做真实排样，回读报告与布局，
输出每张板的 1:1 套料 DXF（sheet-N.dxf）+ 利用率/验证/逐件放置表。

设计要点：
- 只调用本地二进制，不联网、不上传图纸；子进程固定超时、参数列表传参。
- 不同板厚不能混排，按 t_mm 分组分别排样。
- 找不到二进制或排样失败时如实返回 error，绝不编造成功结果。
- 孔必须和轮廓一起作为切割层（--layers OUTLINE,HOLES）才能被 Nestbolt 识别为内孔。
"""
import hashlib
import json
import os
import shutil
import subprocess

import ezdxf

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_BUNDLED = os.path.join(_ROOT, "tools", "nestbolt", "bin", "nestbolt.exe")


def nestbolt_exe():
    """定位 Nestbolt 可执行文件：项目附带 > 环境变量 NESTBOLT_EXE > PATH。"""
    env = os.environ.get("NESTBOLT_EXE")
    if env and os.path.isfile(env):
        return os.path.abspath(env)
    if os.path.isfile(_BUNDLED):
        return _BUNDLED
    found = shutil.which("nestbolt")
    return os.path.abspath(found) if found else None


def version(exe=None):
    exe = exe or nestbolt_exe()
    if not exe:
        return None
    try:
        p = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
        if p.returncode != 0:
            return None
        last = (p.stdout or p.stderr).strip().splitlines()[-1]
        return last.replace("nestbolt", "").strip()
    except Exception:
        return None


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _expand_instances(items):
    """按 qty 展开板件实例，返回 [(item, idx), ...]。"""
    out = []
    for it in items:
        try:
            qty = max(1, int(it.get("qty") or 1))
        except (TypeError, ValueError):
            qty = 1
        for i in range(qty):
            out.append((it, i))
    return out


def _bbox_of(outline):
    xs = [float(p[0]) for p in outline]
    ys = [float(p[1]) for p in outline]
    return min(xs), min(ys), max(xs), max(ys)


def compose_dxf(instances, path, gap=100.0, id_prefix="combined"):
    """把同一组板件实例横向排开写成一个组合 DXF（仅 OUTLINE/HOLES 两层，mm）。

    返回元数据列表，顺序与 Nestbolt library.json 的 part_id（combined-1..N）一一对应。
    实例之间留 gap 间隙，避免组合图纸里外轮廓互相包含而被误判为孔。
    """
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # 4 = millimeters
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)
    msp = doc.modelspace()
    meta = []
    cursor_x = 0.0
    for it, idx in instances:
        x0, y0, x1, y1 = _bbox_of(it["outline"])
        dx, dy = cursor_x - x0, -y0
        pts = [(float(p[0]) + dx, float(p[1]) + dy) for p in it["outline"]]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "OUTLINE"})
        for h in it.get("holes") or []:
            msp.add_circle((float(h["x"]) + dx, float(h["y"]) + dy),
                           float(h["d"]) / 2.0, dxfattribs={"layer": "HOLES"})
        meta.append({
            "part_id": "%s-%d" % (id_prefix, len(meta) + 1),
            "code": it.get("code"), "name": it.get("name"),
            "instance": idx, "t_mm": it.get("t_mm"),
            "offset": [round(dx, 4), round(dy, 4)],
            "bbox_mm": [round(x1 - x0, 4), round(y1 - y0, 4)],
            "area_mm2": it.get("area_mm2"),
        })
        cursor_x += (x1 - x0) + gap
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    doc.saveas(path)
    return meta


def _nest_group(instances, board_mm, out_dir, exe, seconds=6, margin=5.0,
                spacing=1.0, tag="group"):
    """对一个板厚分组调用 Nestbolt 排样，返回该组结果。"""
    os.makedirs(out_dir, exist_ok=True)
    combo = os.path.join(out_dir, "%s_parts.dxf" % tag)
    meta = compose_dxf(instances, combo, id_prefix="%s_parts" % tag)
    # Nestbolt 的 part_id 前缀跟随输入 DXF 文件名（如 T01_parts-1），
    # 真实映射以 library.json 的 parts 顺序为准，与 compose_dxf 写入顺序一致。
    by_id = {}
    run_dir = os.path.join(out_dir, "%s_run" % tag)
    cmd = [
        exe, "nest", combo,
        "--sheet", "%gx%g" % (float(board_mm[0]), float(board_mm[1])),
        "--layers", "OUTLINE,HOLES",
        "--margin", "%g" % float(margin),
        "--spacing", "%g" % float(spacing),
        "--seconds", "%g" % float(seconds),
        "--out-dir", run_dir,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=max(60, float(seconds) * 4 + 30))
    if p.returncode != 0 or not os.path.isfile(os.path.join(run_dir, "report.json")):
        return {"ok": False, "error": "Nestbolt 排样失败：%s" % ((p.stderr or p.stdout or "")[-400:]),
                "cmd": cmd, "tag": tag}

    with open(os.path.join(run_dir, "report.json"), encoding="utf-8") as f:
        report = json.load(f)
    with open(os.path.join(run_dir, "layout.json"), encoding="utf-8") as f:
        layout = json.load(f)
    lib_path = os.path.join(run_dir, "library.json")
    if os.path.isfile(lib_path):
        with open(lib_path, encoding="utf-8") as f:
            lib = json.load(f)
        # 用库里的面积/包围盒顺序校准 part_id 映射，防止组合图顺序被重排
        lib_parts = lib.get("parts") or []
        for i, m in enumerate(meta):
            if i < len(lib_parts):
                m["nest_part_id"] = lib_parts[i].get("id")
                m["nest_area_mm2"] = round(float(lib_parts[i].get("area_mm2") or 0.0), 3)
                m["nest_holes"] = len(lib_parts[i].get("holes") or [])
                by_id[m["nest_part_id"]] = m
    if not by_id:  # 无 library.json 时按默认前缀兜底
        prefix = "%s_parts" % tag
        for i, m in enumerate(meta):
            by_id["%s-%d" % (prefix, i + 1)] = m

    val = report.get("validation") or {}
    met = val.get("metrics") or {}
    files = report.get("files") or []

    # 逐件放置表
    placements = []
    for pl in layout.get("placements") or []:
        pid = pl.get("part_id")
        m = dict(by_id.get(pid) or {"part_id": pid})
        m["sheet_id"] = pl.get("sheet_id")
        tr = pl.get("transform") or {}
        m["translation"] = [round(float(v), 3) for v in (tr.get("translation") or [0, 0])]
        m["rotation_deg"] = round(float(tr.get("rotation_radians") or 0.0) * 180.0 / 3.141592653589793, 2)
        placements.append(m)

    # 复制套料后的 1:1 切割 DXF 到组目录，命名带板厚与板号
    t_mm = instances[0][0].get("t_mm") if instances else None
    t_tag = ("%g" % t_mm).replace(".", "p") if t_mm is not None else "t"
    sheet_dxfs = []
    for fn in files:
        if str(fn).lower().endswith(".dxf"):
            src = os.path.join(run_dir, fn)
            if os.path.isfile(src):
                dst = os.path.join(out_dir, "NEST_%smm_%s" % (t_tag, fn))
                shutil.copyfile(src, dst)
                sheet_dxfs.append(os.path.basename(dst))

    return {
        "ok": True, "tag": tag, "t_mm": t_mm,
        "instances": len(instances),
        "sheets": int(met.get("sheets_used") or len(layout.get("sheets") or [])),
        "placed_parts": int(met.get("placed_parts") or 0),
        "requested_parts": int(met.get("requested_parts") or len(instances)),
        "placed_area_mm2": round(float(met.get("placed_area") or 0.0), 2),
        "material_area_mm2": round(float(met.get("material_area") or 0.0), 2),
        "full_stock_area_mm2": round(float(met.get("full_stock_area") or 0.0), 2),
        "utilization_pct": round(100.0 * float(met.get("utilization") or 0.0), 2),
        "material_utilization_pct": round(100.0 * float(met.get("normalized_material") or 0.0), 2),
        "trailing_offcut_mm2": round(float(met.get("trailing_offcut_area") or 0.0), 2),
        "valid": bool(val.get("valid")),
        "violations": int(val.get("violation_count") or 0),
        "maximum_overlap_ratio": float(val.get("maximum_overlap_ratio") or 0.0),
        "maximum_outside_ratio": float(val.get("maximum_outside_ratio") or 0.0),
        "elapsed_s": round(float(report.get("elapsed_s") or 0.0), 3),
        "seed": report.get("seed"), "algorithm": report.get("algorithm"),
        "combo_dxf": os.path.basename(combo),
        "sheet_dxfs": sheet_dxfs,
        "placements": placements,
        "run_dir": os.path.basename(run_dir),
    }


def nest_cutlist(cl, out_dir, board_mm=(1000, 2000), seconds=6, margin=5.0,
                 spacing=1.0, exe=None):
    """对切割清单按板厚分组套料；写 nesting.json / nesting.md，返回汇总 dict。"""
    exe = exe or nestbolt_exe()
    result = {
        "ok": False, "tool": "Nestbolt", "exe": exe,
        "version": version(exe), "sha256": _sha256(exe) if exe and os.path.isfile(exe) else None,
        "board_mm": list(board_mm), "groups": [], "errors": [],
        "total_sheets": 0, "total_utilization_pct": 0.0,
        "nesting_note": "",
    }
    if not exe:
        result["nesting_note"] = "未找到 Nestbolt 二进制（tools/nestbolt/bin/nestbolt.exe），未做套料。"
        return result

    os.makedirs(out_dir, exist_ok=True)
    items = (cl or {}).get("items") or []
    groups = {}
    for it in items:
        key = it.get("t_mm")
        groups.setdefault(key, []).extend(_expand_instances([it]))

    # 按板厚升序，稳定分组
    def _sort_key(k):
        try:
            return (0, float(k))
        except (TypeError, ValueError):
            return (1, 0.0)

    for gi, t_mm in enumerate(sorted(groups.keys(), key=_sort_key)):
        insts = groups[t_mm]
        tag = "T%02d" % (gi + 1)
        try:
            g = _nest_group(insts, board_mm, out_dir, exe, seconds=seconds,
                            margin=margin, spacing=spacing, tag=tag)
        except Exception as e:
            g = {"ok": False, "tag": tag, "t_mm": t_mm, "error": "排样异常：%s" % e}
        result["groups"].append(g)
        if not g.get("ok"):
            result["errors"].append("%s: %s" % (tag, g.get("error")))

    ok_groups = [g for g in result["groups"] if g.get("ok")]
    result["ok"] = bool(ok_groups) and not result["errors"]
    result["total_sheets"] = sum(int(g.get("sheets") or 0) for g in ok_groups)
    all_placed = sum(int(g.get("placed_parts") or 0) for g in ok_groups)
    all_req = sum(int(g.get("requested_parts") or 0) for g in ok_groups)
    result["placed_parts"] = all_placed
    result["requested_parts"] = all_req
    # 用料加权利用率（相对实际裁切用料）
    mat = sum(float(g.get("material_area_mm2") or 0.0) for g in ok_groups)
    placed = sum(float(g.get("placed_area_mm2") or 0.0) for g in ok_groups)
    result["total_utilization_pct"] = round(100.0 * placed / mat, 2) if mat else 0.0
    result["nesting_note"] = (
        "已用 Nestbolt %s 按板厚分 %d 组套料，共 %d 张板（%d/%d 件），用料利用率 %.1f%%；"
        "每组 1:1 套料 DXF 见 sheet_dxfs。" % (
            result["version"] or "?", len(ok_groups), result["total_sheets"],
            all_placed, all_req, result["total_utilization_pct"])
        if result["ok"] else
        "套料未全部完成：%s" % ("；".join(result["errors"]) or "无可用结果")
    )
    dump(result, out_dir)
    return result


def render_md(nest):
    lines = ["## 下料套料（Nestbolt）", ""]
    lines.append("- 工具：Nestbolt v%s（MIT，本地二进制，不联网）" % (nest.get("version") or "未找到"))
    lines.append("- 结论：%s" % nest.get("nesting_note"))
    if nest.get("errors"):
        for e in nest["errors"]:
            lines.append("- 错误：%s" % e)
    if nest.get("groups"):
        lines += ["", "| 组 | 板厚(mm) | 件数 | 张数 | 已放/应放 | 用料利用率 | 重叠 | 套料 DXF |",
                  "|---|---|---:|---:|---:|---:|---:|---|"]
        for g in nest["groups"]:
            if not g.get("ok"):
                lines.append("| %s | %s | — | — | — | — | — | %s |" % (
                    g.get("tag"), g.get("t_mm"), g.get("error")))
                continue
            lines.append("| %s | %g | %d | %d | %d/%d | %.1f%% | %.4f | %s |" % (
                g["tag"], float(g.get("t_mm") or 0), g["instances"], g["sheets"],
                g["placed_parts"], g["requested_parts"], g["utilization_pct"],
                g["maximum_overlap_ratio"], "、".join(g.get("sheet_dxfs") or [])))
    lines.append("")
    return "\n".join(lines)


def dump(nest, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    j = os.path.join(out_dir, "nesting.json")
    m = os.path.join(out_dir, "nesting.md")
    with open(j, "w", encoding="utf-8") as f:
        json.dump(nest, f, ensure_ascii=False, indent=1)
    with open(m, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(nest))
    return j, m
