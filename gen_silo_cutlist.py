# -*- coding: utf-8 -*-
"""生成粮仓下料清单（Markdown）与下料展开图（DXF，1:1 mm）。

用法: python gen_silo_cutlist.py --outdir D:/deliverables/粮仓/2026-12-24
可选参数同 build_grain_silo.py 的主参数（--diameter/--height/--leg-height 等）。
"""
import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "pipeline"))
import grain_silo as gs


def _arc_pts(cx, cy, R, a0, a1, step_deg=2.0):
    n = max(6, int(abs(a1 - a0) / step_deg) + 1)
    pts = []
    for i in range(n):
        a = math.radians(a0 + (a1 - a0) * i / (n - 1))
        pts.append((cx + R * math.cos(a), cy + R * math.sin(a)))
    return pts


def _sector_poly(cx, cy, R_out, R_in, ang_deg, step_deg=2.0):
    """扇形环闭合轮廓：外弧 0→ang，内弧 ang→0。"""
    outer = _arc_pts(cx, cy, R_out, 0.0, ang_deg, step_deg)
    inner = _arc_pts(cx, cy, R_in, ang_deg, 0.0, step_deg)
    return outer + inner


def _rect_poly(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def write_dxf(c, path):
    import ezdxf
    from ezdxf import units
    doc = ezdxf.new("R2010")
    doc.units = units.MM
    msp = doc.modelspace()
    doc.layers.add("CUT", color=7)
    doc.layers.add("LABEL", color=3)

    def add(poly, layer="CUT"):
        msp.add_lwpolyline(poly, close=True, dxfattribs={"layer": layer})

    def label(x, y, txt, h=120.0):
        msp.add_text(txt, dxfattribs={"layer": "LABEL", "height": h}).set_placement((x, y))

    # 1 下锥斗板扇形环
    r_top, r_bot = c["hopper_top_r"], c["hopper_outlet_r"]
    slant = math.hypot(c["hop_h"], r_top - r_bot)
    R_out, R_in, ang = gs._sector_blank(slant, r_top, r_bot)
    sy = -7000.0
    add(_sector_poly(0.0, sy, R_out, R_in, ang))
    label(-R_out * 0.55, sy + R_out + 260.0,
          "No.1 HOPPER SECTOR  R%.1f r%.1f ang%.1f deg  t%s" % (R_out, R_in, ang, c["hopper_t"]))

    # 2 伞形仓顶板（主锥台）
    rs1, rs2 = c["r_crest"], c["cap_radius"]
    slant1 = math.hypot(c["roof_height"], rs1 - rs2)
    R1, r1, a1 = gs._sector_blank(slant1, rs1, rs2)
    ox = 9000.0
    add(_sector_poly(ox, sy, R1, r1, a1))
    label(ox - R1 * 0.55, sy + R1 + 260.0,
          "No.2 ROOF SECTOR  R%.0f r%.0f ang%.1f deg  t%s" % (R1, r1, a1, c["sheet_t"]))

    # 3 顶帽
    slant2 = math.hypot(c["cap_height"], rs2 - 25.0)
    R2, r2, a2 = gs._sector_blank(slant2, rs2, 25.0)
    ox2 = 17500.0
    add(_sector_poly(ox2, sy, R2, r2, a2))
    label(ox2 - R2 * 0.6, sy + R2 + 200.0,
          "No.3 CAP SECTOR  R%.1f r%.1f ang%.1f deg  t%s" % (R2, r2, a2, c["sheet_t"]))

    # 4 波纹筒身板条带（中性层展开）
    r_neutral = c["r_base"] + c["corr_amp"] - c["sheet_t"] / 2.0
    seg = (2 * math.pi * r_neutral) / (c["corr_waves"] * 2)
    wave_len = 2 * math.sqrt(seg ** 2 + (2 * c["corr_amp"]) ** 2) * c["corr_waves"]
    add(_rect_poly(0.0, 0.0, wave_len, c["cyl_h"]))
    label(0.0, c["cyl_h"] + 260.0,
          "No.4 CORRUGATED WALL BLANK  L%.0f x H%.0f  t%s (1 set, bolted lap)" % (
              wave_len, c["cyl_h"], c["sheet_t"]))

    # 5 环向加强箍展开条（6 道取 1 道示样）
    hoop_len = 2 * math.pi * (c["r_hoop_in"] + c["hoop_t"] / 2.0)
    bx = wave_len + 2000.0
    for k in range(c["hoop_count"]):
        y0 = k * 400.0
        add(_rect_poly(bx, y0, bx + hoop_len, y0 + c["hoop_h"]))
    label(bx, c["hoop_count"] * 400.0 + 260.0,
          "No.5 HOOPS  L%.0f x H%.0f  t%s  x%d" % (hoop_len, c["hoop_h"], c["hoop_t"], c["hoop_count"]))

    # 6 顶部护栏环展开条
    guard_len = 2 * math.pi * c["guard_r"]
    gx = 0.0
    gy = -1200.0
    add(_rect_poly(gx, gy, gx + guard_len, gy + c["guard_section"]))
    label(gx, gy - 260.0,
          "No.6 GUARD RING  L%.0f  sq%s  x1" % (guard_len, c["guard_section"]))

    # 7 出料口短管展开条
    outlet_len = math.pi * (2 * c["hopper_outlet_r"] - c["hopper_t"])
    outlet_h = c["z_out1"] - c["z_out0"]
    ux = 0.0
    uy = -2000.0
    add(_rect_poly(ux, uy, ux + outlet_len, uy + outlet_h))
    label(ux, uy - 260.0,
          "No.7 OUTLET PIPE BLANK  L%.0f x H%.0f  t%s" % (outlet_len, outlet_h, c["hopper_t"]))

    doc.saveas(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--diameter", type=float, default=5000.0)
    ap.add_argument("--height", type=float, default=30000.0)
    ap.add_argument("--leg-height", type=float, default=2000.0)
    ap.add_argument("--n-legs", type=int, default=8)
    ap.add_argument("--leg-tube", type=float, default=150.0)
    ap.add_argument("--leg-wall", type=float, default=6.0)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    c = gs.derive({"diameter": args.diameter, "height": args.height,
                   "leg_height": args.leg_height, "n_legs": args.n_legs,
                   "leg_tube": args.leg_tube, "leg_wall": args.leg_wall})
    os.makedirs(args.outdir, exist_ok=True)
    md = []
    md.append("# 装配式镀锌波纹钢板锥底粮仓 下料清单（理论净尺寸）")
    md.append("")
    md.append("## 主参数")
    md.append("")
    md.append("| 项目 | 数值 |")
    md.append("|---|---|")
    md.append("| 筒身外径（含环箍） | φ%.0f mm |" % (2 * c["R"]))
    md.append("| 整仓总高（地面至顶帽顶） | %.0f mm |" % c["height"])
    md.append("| 支腿高 | %.0f mm（地脚板 z=0，筒身下缘 z=%.0f） |" % (c["leg_height"], c["z_cyl0"]))
    md.append("| 支腿形式 | 方管 %.0f×%.0f×%.0f，%d 根，中心圆 φ%.0f 均布 |" % (
        c["leg_tube"], c["leg_tube"], c["leg_wall"], c["n_legs"], 2 * c["leg_circle_r"]))
    md.append("| 波纹筒身段 | z=%.0f..%.0f，高 %.0f mm，%d 波，峰谷差 %.0f mm |" % (
        c["z_cyl0"], c["z_cyl1"], c["cyl_h"], c["corr_waves"], 2 * c["corr_amp"]))
    md.append("| 下锥斗 | z=%.0f..%.0f，上口 φ%.0f → 出料口 φ%.0f，锥角 %.1f° |" % (
        c["z_hop0"], c["z_hop1"], 2 * c["hopper_top_r"], 2 * c["hopper_outlet_r"], c["hop_angle_deg"]))
    md.append("| 伞形仓顶 + 顶帽 | 底口 φ%.0f，顶帽底 φ%.0f / 顶 φ50，高 %.0f + %.0f mm |" % (
        2 * c["r_crest"], 2 * c["cap_radius"], c["roof_height"], c["cap_height"]))
    md.append("| 材质 | Q235B（表面热镀锌，镀锌层 275 g/m²） |")
    md.append("| 仓容（筒身+锥斗几何容积） | %.1f m³ |" % c["capacity_m3"])
    md.append("")
    md.append("## 构件下料表（单位 mm）")
    md.append("")
    md.append(gs.cut_list_markdown(c))
    md.append("")
    md.append("## 下料说明")
    md.append("")
    md.append("1. 表中展开尺寸为**理论净尺寸**（中性层展平/素线法计算），未含螺栓搭接、咬口、卷圆回弹与切割余量；正式下料按工艺单边加放搭接量。")
    md.append("2. 波纹筒身板为压型前板料展开长（按中性层逐半波斜长求和），实际压型波高/波距以选定板型机组为准。")
    md.append("3. 锥斗板、仓顶板、顶帽为整圈 1 张扇形料（展开角均 < 360°），沿素线卷制对接；带 * 的扇形数为理论下料外形。")
    md.append("4. 同规格可套裁：环箍 6 道、斜撑 16 根、底脚板 8 块、支腿 8 根、踏棍 88 根可批量套切。")
    md.append("5. 配套 DXF《下料展开图.dxf》为 1:1 mm 闭合轮廓（图层 CUT），含 7 种代表件展开：下锥斗扇形、仓顶扇形、顶帽扇形、波纹板条带、环箍展开条、护栏环展开条、出料口短管展开条。")
    md.append("")
    md_path = os.path.join(args.outdir, "下料清单.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    dxf_path = os.path.join(args.outdir, "下料展开图.dxf")
    write_dxf(c, dxf_path)
    print("written:", md_path, os.path.getsize(md_path))
    print("written:", dxf_path, os.path.getsize(dxf_path))


if __name__ == "__main__":
    main()
