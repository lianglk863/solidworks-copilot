# -*- coding: utf-8 -*-
"""出图前合规预检（确定性纯函数，把知识库规则变成可调用门禁）。

依据：knowledge/01_机械制图国标.md、03_出图规范与自查清单.md。
不依赖 SolidWorks，可对任意机械出图任务参数做静态校验。

用法：
    python knowledge/preflight.py --json '{"sheet":"A1","scale":"1:10","hole_d":18,"hole_edge_clear":35.5,"weld_k":6,"thin_plate_t":12}'
    python knowledge/preflight.py --demo        # 用 V3.0 实测参数跑一遍
"""
import argparse
import json
import math
import re

# v2.0.0 深化：GB/T 1800 / 1804 / 131 / 1182 / 50017 / 13912 参数表
IT_GRADES = {"IT01", "IT0"} | {"IT%d" % i for i in range(1, 19)}
GENERAL_TOLS = {"f", "m", "c", "v"}
RA_PRIOR = (0.012, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 6.3, 12.5, 25, 50, 100)
GDT_FEATURES = {
    "直线度", "平面度", "圆度", "圆柱度", "线轮廓度", "面轮廓度",
    "平行度", "垂直度", "倾斜度", "位置度", "同轴度", "同心度",
    "对称度", "圆跳动", "全跳动",
    "straightness", "flatness", "circularity", "cylindricity",
    "profile of a line", "profile of a surface", "parallelism",
    "perpendicularity", "angularity", "position", "coaxiality",
    "concentricity", "symmetry", "circular runout", "total runout",
}
SLENDER_LIMIT = {"压件": 150, "柱": 150, "受压": 150, "压杆": 150,
                 "支撑": 200, "柱间支撑": 200, "缀条": 200,
                 "受拉构件": 400, "受拉支撑": 400, "受拉": 400}
WELD_ELECTRODES = {"E43", "E50", "E55", "E60"}
STEEL_ELECTRODE = {"Q235": "E43", "Q235B": "E43", "Q345": "E50",
                   "Q355": "E50", "Q390": "E50", "Q420": "E55", "Q460": "E55"}
NDT_MIN_PCT = {"一级": 100.0, "二级": 20.0, "三级": 0.0, "1": 100.0, "2": 20.0, "3": 0.0}
FIT_RE = re.compile(r"^(A|B|C|D|E|F|G|H|J|K|L|M|N|P|R|S|T|U|V|X|Y|Z|CD|EF|FG|ZA|ZB|ZC)(01|0|[1-9]|1[0-8])$", re.I)
# v2.2.0 高强螺栓摩擦型连接参数表（GB 50017-2017 11.4.2/11.4.3/11.5、GB 50205-2020）
HOLE_TYPE_K = {"标准孔": 1.0, "大圆孔": 0.85, "槽孔垂直长向": 0.7, "槽孔平行长向": 0.6}

# GB/T 14689-2008 基本幅面 (宽, 高) mm
SHEETS = {
    "A0": (841, 1189), "A1": (594, 841), "A2": (420, 594),
    "A3": (297, 420), "A4": (210, 297),
}
# GB/T 14690-1993 常用比例（字符串归一）
SCALES = {
    "1:1", "5:1", "2:1", "1:2", "1:5", "1:10",
    "1:1.5", "1:3", "1:4", "1:6",
}
# GB/T 14691 字高公称系列
FONT_SIZES = (1.8, 2.5, 3.5, 5.0, 7.0, 10.0, 14.0, 20.0)
DENSITY_STEEL = 7850.0  # kg/m3
WELD_METHODS = {"111", "114", "121", "135", "136", "141", "72", "73", "781"}


def check(params):
    """输入参数 dict，返回 {'ok':bool, 'checks':[...], 'pass':int, 'fail':int}。"""
    checks = []

    def add(code, std, ok, detail):
        checks.append({"code": code, "std": std, "ok": bool(ok), "detail": detail})

    sheet = str(params.get("sheet", "")).upper()
    if sheet:
        add("P1 图幅", "GB/T 14689", sheet in SHEETS,
            "%s %s" % (sheet, SHEETS.get(sheet, "不在基本幅面系列")))

    scale = str(params.get("scale", "")).strip()
    if scale:
        add("P2 比例", "GB/T 14690", scale in SCALES,
            "%s %s" % (scale, "合规" if scale in SCALES else "不在标准比例系列"))

    fs = params.get("font_h")
    if fs is not None:
        add("P3 字高", "GB/T 14691", float(fs) in FONT_SIZES,
            "%s mm" % fs)

    hd = params.get("hole_d")
    ec = params.get("hole_edge_clear")
    if hd is not None and ec is not None:
        hd, ec = float(hd), float(ec)
        add("P4 孔边距", "出图规范/机械设计", ec >= 1.5 * hd,
            "净距 %.2f >= 1.5d=%.2f" % (ec, 1.5 * hd))

    wk = params.get("weld_k")
    t = params.get("thin_plate_t")
    if wk is not None and t is not None:
        wk, t = float(wk), float(t)
        lo, hi = max(3.0, 1.5 * math.sqrt(t)), 1.2 * t
        add("P5 角焊缝焊脚", "GB 50661", lo <= wk <= hi,
            "K=%.1f 在 [%.2f, %.2f]（1.5√t~1.2t）" % (wk, lo, hi))

    wm = params.get("weld_method")
    if wm is not None:
        wm = str(wm).strip()
        add("P6 焊接方法代号", "GB/T 5185", wm in WELD_METHODS,
            "%s %s" % (wm, "合规" if wm in WELD_METHODS else "不在标准代号表"))

    den = params.get("density")
    if den is not None:
        add("P7 钢材密度口径", "出图规范", abs(float(den) - DENSITY_STEEL) < 1e-6,
            "%s kg/m3（钢=7850）" % den)

    if params.get("first_angle") is not None:
        add("P8 投影法", "GB/T 14692", bool(params["first_angle"]),
            "第一角" if params["first_angle"] else "非第一角（中国默认第一角）")

    # ---- v2.0.0 深化门禁：P9~P16（只校验传入的参数，缺省跳过，向后兼容） ----
    itg = params.get("it_grade")
    if itg is not None:
        itg = str(itg).strip().upper()
        add("P9 标准公差等级", "GB/T 1800.1", itg in IT_GRADES,
            "%s %s" % (itg, "合规" if itg in IT_GRADES else "不在 IT01~IT18"))
    fit = params.get("fit_code")
    if fit is not None:
        parts = [p.strip() for p in str(fit).split("/")]
        ok = 1 <= len(parts) <= 2 and all(FIT_RE.match(p) for p in parts)
        add("P9b 配合代号", "GB/T 1800.1/.2", ok,
            "%s（字母=基本偏差，数字=IT 等级）" % fit)
    gtol = params.get("general_tol")
    if gtol is not None:
        gtol = str(gtol).strip().lower()
        add("P10 未注公差等级", "GB/T 1804", gtol in GENERAL_TOLS,
            "GB/T 1804-%s %s" % (gtol, "合规" if gtol in GENERAL_TOLS else "不在 f/m/c/v"))
    ra = params.get("ra")
    if ra is not None:
        ra = float(ra)
        add("P11 表面粗糙度 Ra", "GB/T 131", any(abs(ra - v) < 1e-9 for v in RA_PRIOR),
            "Ra %.3g μm %s" % (ra, "在优先值系列" if any(abs(ra - v) < 1e-9 for v in RA_PRIOR) else "非优先值"))
    gdt = params.get("gdt")
    if gdt is not None:
        g = str(gdt).strip().lower()
        add("P12 几何公差特征", "GB/T 1182", g in {x.lower() for x in GDT_FEATURES},
            "%s %s" % (gdt, "合规" if g in {x.lower() for x in GDT_FEATURES} else "不在 14 特征项目"))
    sl = params.get("slenderness")
    mem = params.get("member")
    if sl is not None and mem is not None:
        sl, mem = float(sl), str(mem).strip()
        lim = SLENDER_LIMIT.get(mem)
        tension = mem.startswith("受拉")
        std = "GB 50017 7.4.7" if tension else "GB 50017 7.4.6"
        add("P13 构件容许长细比", std, lim is not None and sl <= lim,
            "%s λ=%.1f ≤ %s" % (mem, sl, lim if lim is not None else "构件类型未知"))
    bd = params.get("bolt_d")
    hd = params.get("hole_d")
    if bd is not None and hd is not None:
        bd, hd = float(bd), float(hd)
        add("P14 普通螺栓孔径", "GB 50017 11.4", bd + 1.0 <= hd <= bd + 2.5,
            "螺栓 M%.0f 配孔 φ%.1f（应 d+1~d+2.5）" % (bd, hd))
    gum = params.get("galv_um")
    pt = params.get("plate_t")
    if gum is not None and pt is not None:
        gum, pt = float(gum), float(pt)
        lim = 85.0 if pt >= 6.0 else 70.0
        add("P15 热浸镀锌层", "GB/T 13912", gum >= lim,
            "t=%.1f mm 平均锌层 %.0f ≥ %.0f μm" % (pt, gum, lim))
    wl = params.get("weld_len")
    wk2 = params.get("weld_k")
    if wl is not None and wk2 is not None:
        wl, wk2 = float(wl), float(wk2)
        lim = max(8.0 * wk2, 40.0)
        add("P16 角焊缝计算长度", "GB 50017 11.3.5", wl >= lim,
            "lw=%.1f ≥ max(8hf,40)=%.1f mm" % (wl, lim))

    # ---- v2.1.0 钢结构/焊接增补门禁：P17~P21（只校验传入参数，缺省跳过） ----
    el = params.get("electrode")
    sg = params.get("steel_grade")
    if el is not None:
        el = str(el).strip().upper()
        exp = STEEL_ELECTRODE.get(str(sg).strip().upper()) if sg else None
        ok = el in WELD_ELECTRODES and (exp is None or el == exp)
        add("P17 焊条与母材匹配", "GB 50017 表4.4.5", ok,
            "%s%s%s" % (el, " 配 %s" % sg if sg else "",
                        "（应 %s）" % exp if exp and el != exp else " 合规"))
    bf = params.get("beta_f")
    dyn = params.get("dynamic_load")
    if bf is not None:
        bf = float(bf)
        ok = abs(bf - 1.0) < 1e-9 or (not dyn and abs(bf - 1.22) < 1e-9)
        add("P18 正面角焊缝 βf", "GB 50017 11.2.2", ok,
            "βf=%.2f %s" % (bf, "（直接动载应取 1.0）" if dyn and bf > 1.0 else
                            "（静力/间接动力 1.22，直接动力 1.0）"))
    wg = params.get("weld_grade")
    ndt = params.get("ndt_pct")
    if wg is not None and ndt is not None:
        wg, ndt = str(wg).strip(), float(ndt)
        lo = NDT_MIN_PCT.get(wg)
        add("P19 焊缝无损检测比例", "GB 50661 8.2.3", lo is not None and ndt >= lo,
            "%s焊缝探伤 %.0f%% ≥ %.0f%%" % (wg, ndt, lo) if lo is not None else
            "焊缝等级未知")
    mu = params.get("slip_coef")
    fs = str(params.get("friction_surface") or "").strip()
    if mu is not None:
        mu = float(mu)
        if "石英砂" in fs or "棱角砂" in fs:
            hi = 0.45
        elif "抛丸" in fs or "喷砂" in fs or "喷丸" in fs:
            hi = 0.40
        elif "钢丝刷" in fs or "轧制" in fs:
            hi = 0.30
        else:
            hi = 0.45  # 未指明工艺时仅按规范上限 ≤0.45
        add("P20 摩擦面抗滑移系数 μ", "GB 50017 11.4.2 表11.4.2-1",
            0.30 <= mu <= hi, "μ=%.2f ∈ [0.30, %.2f]（Q235%s，≤0.45）" %
            (mu, hi, "，" + fs if fs else ""))
    wle = params.get("weld_len_eff")
    wk3 = params.get("weld_k")
    if wle is not None and wk3 is not None:
        wle, wk3 = float(wle), float(wk3)
        add("P21 长角焊缝有效长度上限", "GB 50017 11.2.6", wle <= 180.0 * wk3,
            "lw,eff=%.1f ≤ 180hf=%.1f mm（>60hf=%.1f 须折减或超出不计）" %
            (wle, 180.0 * wk3, 60.0 * wk3))

    # ---- v2.2.0 高强螺栓摩擦型连接门禁：P22~P27（只校验传入参数，缺省跳过） ----
    hk = params.get("hb_hole_k")
    ht = params.get("hb_hole_type")
    if hk is not None and ht is not None:
        hk, ht = float(hk), str(ht).strip()
        exp = HOLE_TYPE_K.get(ht)
        add("P22 高强螺栓孔型系数 k", "GB 50017 11.4.2-1", exp is not None and abs(hk - exp) < 1e-9,
            "%s k=%.2f（应 %.2f：标准1.0/大圆0.85/槽孔⊥0.7/∥0.6）" %
            (ht, hk, exp) if exp is not None else "孔型未知")
    hbd = params.get("hb_bolt_d")
    hhd = params.get("hb_hole_d")
    hconn = str(params.get("hb_conn_type") or "摩擦型").strip()
    if hbd is not None and hhd is not None:
        hbd, hhd = float(hbd), float(hhd)
        if hconn == "承压型":
            lo, hi = 1.0, 1.5
        else:
            lo, hi = 1.5, 2.0
        add("P23 高强螺栓孔径", "GB 50017 8.3.2", lo <= hhd - hbd <= hi + 1e-9,
            "%s M%.0f 配孔 φ%.1f（应 d+%.1f~d+%.1f，钻成孔）" % (hconn, hbd, hhd, lo, hi))
    nv = params.get("hb_nv_ratio")
    nt = params.get("hb_nt_ratio")
    if nv is not None and nt is not None:
        nv, nt = float(nv), float(nt)
        add("P24 摩擦型拉剪直线相关", "GB 50017 11.4.2-3", nv + nt <= 1.0 + 1e-9,
            "Nv/Nvb+Nt/Ntb=%.3f ≤ 1.0（直线相关；承压型为平方和≤1.0）" % (nv + nt))
    hnt = params.get("hb_nt")
    hp = params.get("hb_P")
    if hnt is not None and hp is not None:
        hnt, hp = float(hnt), float(hp)
        add("P25 摩擦型单栓杆轴外拉力", "GB 50017 11.4.2-2", hnt <= 0.8 * hp + 1e-9,
            "Nt=%.1f ≤ 0.8P=%.1f kN（防螺栓松弛）" % (hnt, 0.8 * hp))
    tk = params.get("torque_coef")
    if tk is not None:
        tk = float(tk)
        add("P26 连接副扭矩系数", "GB 50205 附录B", 0.110 <= tk <= 0.150,
            "k=%.3f ∈ [0.110, 0.150]（同批标准差≤0.010，Tc=k·Pc·d）" % tk)
    dyn = params.get("dynamic_load")
    if dyn is not None and hconn in ("摩擦型", "承压型"):
        ok = not (bool(dyn) and hconn == "承压型")
        add("P27 承压型动力荷载禁用", "GB 50017 11.5.3/11.5.4", ok,
            "%s + %s：%s" % (hconn, "直接动载" if dyn else "静力",
                             "合规" if ok else "承压型不得用于直接承受动力荷载，须改摩擦型"))
    d0 = params.get("hb_hole_d")
    hb_pitch = params.get("hb_min_pitch")
    hb_edge = params.get("hb_min_edge")
    hb_end = params.get("hb_min_end")
    edge_kind = str(params.get("hb_edge_kind") or "剪切边").strip()
    if d0 is not None and any(v is not None for v in (hb_pitch, hb_edge, hb_end)):
        d0 = float(d0)
        parts, oks = [], []
        if hb_pitch is not None:
            oks.append(float(hb_pitch) >= 3.0 * d0)
            parts.append("中心距 %.1f≥3d0=%.1f" % (float(hb_pitch), 3.0 * d0))
        if hb_edge is not None:
            mul = 1.2 if "轧制" in edge_kind or "锯割" in edge_kind or "自动气割" in edge_kind else 1.5
            oks.append(float(hb_edge) >= mul * d0)
            parts.append("%s边距 %.1f≥%.1fd0=%.1f" % (edge_kind, float(hb_edge), mul, mul * d0))
        if hb_end is not None:
            oks.append(float(hb_end) >= 2.0 * d0)
            parts.append("端距 %.1f≥2d0=%.1f" % (float(hb_end), 2.0 * d0))
        add("P28 高强螺栓孔距边距端距", "GB 50017 表11.5.2", all(oks), "；".join(parts))

    npass = sum(1 for c in checks if c["ok"])
    return {"ok": npass == len(checks), "checks": checks, "pass": npass,
            "fail": len(checks) - npass}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    if a.demo:
        params = {"sheet": "A1", "scale": "1:10", "font_h": 3.5,
                  "hole_d": 18, "hole_edge_clear": 35.5,
                  "weld_k": 6, "thin_plate_t": 12,
                  "weld_method": "135", "density": 7850, "first_angle": True}
    elif a.json:
        params = json.loads(a.json)
    else:
        ap.error("需要 --json 或 --demo")
    r = check(params)
    for c in r["checks"]:
        print("%s %s [%s] %s" % ("PASS" if c["ok"] else "FAIL",
                                 c["code"], c["std"], c["detail"]))
    print("PREFLIGHT: %s  %d/%d pass, %d fail" %
          ("PASS" if r["ok"] else "FAIL", r["pass"], len(r["checks"]), r["fail"]))


if __name__ == "__main__":
    main()
