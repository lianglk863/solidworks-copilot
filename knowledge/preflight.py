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
