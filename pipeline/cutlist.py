# -*- coding: utf-8 -*-
"""拆解下料图：每块板件出一张 DXF 轮廓图 + 切割清单 + 理论重量 + 材料估算。

坐标：下料平面（mm），底板按俯视 X-Y；立板按主视；筋板按三角轮廓。
不依赖 SolidWorks，纯 ezdxf 输出，可被激光/等离子套料软件直接打开。
"""
import json
import math
import os

import ezdxf

import nesting


def _plate_items(spec):
    """从设计单拆出全部下料件（含数量、轮廓、孔、厚度、材质）。"""
    b, u, g = spec["base"], spec["upright"], spec["gusset"]
    items = []
    # C-01 底板（带孔）
    L, W, T = b["L"], b["W"], b["T"]
    h = b["holes"]
    holes = []
    if h["n"]:
        e = h["edge"]
        if h["n"] == 4:
            pts = [(e, e), (L - e, e), (L - e, W - e), (e, W - e)]
        else:
            pts = [(e, W / 2.0), (L - e, W / 2.0)]
        holes = [{"x": round(x, 2), "y": round(y, 2), "d": h["d"]} for x, y in pts]
    area = L * W - len(holes) * math.pi * (h["d"] / 2.0) ** 2
    items.append({
        "code": "C-01", "name": "底板", "qty": 1, "t_mm": T,
        "shape": "矩形 %g×%g" % (L, W), "outline": [[0, 0], [L, 0], [L, W], [0, W]],
        "holes": holes, "area_mm2": round(area, 2),
        "bbox_mm": [L, W],
    })
    # C-02 立板
    UW, UH, UT = u["W"], u["H"], u["T"]
    items.append({
        "code": "C-02", "name": "立板", "qty": 1, "t_mm": UT,
        "shape": "矩形 %g×%g" % (UW, UH), "outline": [[0, 0], [UW, 0], [UW, UH], [0, UH]],
        "holes": [], "area_mm2": round(UW * UH, 2), "bbox_mm": [UW, UH],
    })
    # C-03 筋板（直角三角形）
    if g["n"]:
        GB, GH, GT = g["B"], g["H"], g["T"]
        items.append({
            "code": "C-03", "name": "三角筋板", "qty": g["n"], "t_mm": GT,
            "shape": "直角三角形 %g×%g" % (GB, GH),
            "outline": [[0, 0], [GB, 0], [0, GH]],
            "holes": [], "area_mm2": round(0.5 * GB * GH, 2), "bbox_mm": [GB, GH],
        })
    return items


def _write_dxf(item, spec, path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # 毫米：ezdxf 默认 6(英寸)，下料 DXF 必须显式设 mm
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)
    doc.layers.add("NOTE", color=3)
    msp = doc.modelspace()
    msp.add_lwpolyline([(float(x), float(y)) for x, y in item["outline"]], close=True,
                       dxfattribs={"layer": "OUTLINE"})
    for hole in item["holes"]:
        msp.add_circle((hole["x"], hole["y"]), hole["d"] / 2.0, dxfattribs={"layer": "HOLES"})
    label = "%s %s  t=%g  x%d  %s" % (item["code"], item["name"], item["t_mm"], item["qty"], spec["material"])
    msp.add_text(label, dxfattribs={"layer": "NOTE", "height": 3.5}).set_placement((0, -8))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.saveas(path)
    return path


def build(spec, out_dir, board_mm=(1000, 2000), do_nest=True, nest_seconds=6):
    """生成下料 DXF + 切割清单；可选调用 Nestbolt 做真实 2D 套料；返回清单 dict（含校验）。"""
    items = _plate_items(spec)
    dens = spec["density_kg_m3"] / 1e9  # kg per mm3
    total_kg = 0.0
    total_area = 0.0
    for it in items:
        it["material"] = spec["material"]
        it["unit_kg"] = round(it["area_mm2"] * it["t_mm"] * dens, 4)
        it["subtotal_kg"] = round(it["unit_kg"] * it["qty"], 4)
        total_kg += it["subtotal_kg"]
        total_area += it["area_mm2"] * it["qty"]
        dxf_name = "%s_%s.dxf" % (it["code"], {"底板": "base", "立板": "upright", "三角筋板": "gusset"}[it["name"]])
        path = os.path.join(out_dir, dxf_name)
        _write_dxf(it, spec, path)
        # 回读校验：DXF 实体数 = 轮廓 1 + 孔数 + 文本 1
        chk = ezdxf.readfile(path)
        ents = list(chk.modelspace())
        lay = {}
        for e in ents:
            k = e.dxf.layer
            lay[k] = lay.get(k, 0) + 1
        expect = {"OUTLINE": 1, "HOLES": len(it["holes"]), "NOTE": 1}
        it["dxf"] = os.path.basename(path)
        it["dxf_bytes"] = os.path.getsize(path)
        it["dxf_readback"] = lay
        it["dxf_ok"] = all(lay.get(k, 0) == v for k, v in expect.items() if v > 0)

    board_area = board_mm[0] * board_mm[1]
    sheets_area = int(math.ceil(total_area / board_area)) if total_area else 0
    util = round(100.0 * total_area / (sheets_area * board_area), 1) if sheets_area else 0.0
    cl = {
        "material": spec["material"], "density_kg_m3": spec["density_kg_m3"],
        "items": items, "total_kg": round(total_kg, 4),
        "total_area_mm2": round(total_area, 1),
        "board_mm": list(board_mm), "sheets_by_area": sheets_area, "area_utilization_pct": util,
        "nesting_note": "未做自动套料；张数按展开面积/单张板面积估算，实际需套料软件排样。",
    }
    if do_nest:
        try:
            nest = nesting.nest_cutlist(cl, out_dir, board_mm=board_mm, seconds=nest_seconds)
            cl["nesting"] = nest
            cl["nesting_note"] = nest["nesting_note"]
        except Exception as e:
            cl["nesting"] = {"ok": False, "error": "套料执行异常：%s" % e}
            cl["nesting_note"] = "套料执行异常：%s" % e
    return cl


def render_md(cl):
    lines = []
    lines.append("| 件号 | 名称 | 数量 | 材质 | 厚(mm) | 下料形状 | 单重(kg) | 小计(kg) | 下料 DXF |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for it in cl["items"]:
        lines.append("| %s | %s | %d | %s | %g | %s | %.4f | %.4f | %s |" % (
            it["code"], it["name"], it["qty"], it["material"], it["t_mm"], it["shape"],
            it["unit_kg"], it["subtotal_kg"], it.get("dxf", "")))
    lines.append("")
    lines.append("- 合计重量（理论）：%.4f kg" % cl["total_kg"])
    lines.append("- 展开面积合计：%.1f mm²；按 %d×%d 板估算 %d 张，面积利用率约 %.1f%%" % (
        cl["total_area_mm2"], cl["board_mm"][0], cl["board_mm"][1], cl["sheets_by_area"], cl["area_utilization_pct"]))
    lines.append("- %s" % cl["nesting_note"])
    if cl.get("nesting"):
        lines.append("")
        lines.append(nesting.render_md(cl["nesting"]).rstrip())
    return "\n".join(lines)


def dump(cl, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    j = os.path.join(out_dir, "cutlist.json")
    m = os.path.join(out_dir, "cutlist.md")
    with open(j, "w", encoding="utf-8") as f:
        json.dump(cl, f, ensure_ascii=False, indent=1)
    with open(m, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 切割清单（下料）\n\n" + render_md(cl) + "\n")
    return j, m
