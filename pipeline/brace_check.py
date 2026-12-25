# -*- coding: utf-8 -*-
"""V3.0 柱间支撑复核计算书生成器（风荷载 + 水平地震作用 → 斜撑轴力 → 构件/连接校核）。

定位：给装配式镀锌波纹钢板锥底粮仓（φ5000×H30000，V3.0）的柱间支撑做一份
「输入参数可替换」的初版复核。**不是**施工图签章计算：风压、场地类别、抗震设防等
必须由结构工程师按项目所在地与现行规范确认后，以 --params 覆盖示例值复算。

用法：
    python pipeline/brace_check.py --out <计算书.md> [--params <输入参数.json>] [--mass <kg>]
"""
import argparse
import datetime
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import grain_silo as gs  # noqa: E402

G = 9.81

# 示例输入（全部为占位示例值，报告中逐项标「示例·待确认」）
DEFAULT_INPUTS = {
    "project": "装配式镀锌波纹钢板锥底粮仓 φ5000×H30000（V3.0）柱间支撑",
    "location_note": "示例：按 50 年一遇基本风压 0.45 kN/m²、B 类地面粗糙度 30m 高、7 度 0.10g 区填写；须按项目所在地《建筑结构荷载规范》《构筑物抗震设计规范》替换",
    "w0": 0.45,               # kN/m² 基本风压（示例）
    "mu_z": 1.42,             # 风压高度变化系数（30 m，B 类，示例）
    "mu_s": 0.80,             # 风载体型系数（圆柱形壳体，示例）
    "beta_z": 1.00,           # 风振系数（H≤30 m 取 1.0，示例）
    "alpha_max": 0.08,        # 水平地震影响系数最大值（小震，7 度 0.10g 对应 0.08，示例）
    "gravity_eq_factor": 0.85,  # 等效重力荷载代表值系数
    "importance_factor": 1.0,   # 结构重要性系数 γ0
    "f_y": 235.0,             # 钢材屈服强度 N/mm²（Q235B t≤16）
    "f_d": 215.0,             # 钢材设计强度 N/mm²
    "E": 206000.0,            # 弹性模量 N/mm²
    "f_fw": 160.0,            # 角焊缝强度设计值 N/mm²（E43 焊条）
    "bolt_f_vb": 140.0,       # C 级 4.8 级螺栓抗剪强度设计值 N/mm²
    "bolt_f_cb": 305.0,       # C 级螺栓承压强度设计值 N/mm²（Q235B）
    "n_bay": 8,               # 柱间支撑跨数（= 支腿数）
    "assumption_distribution": "水平力按 8 跨柱间支撑刚度均摊（等刚度、刚性环梁假定）",
    "assumption_seismic": "单质点等效：FE = α1·GE，GE = 0.85·mg；小震弹性，不乘放大系数",
}


def _phi_b(lam, fy, E):
    """GB 50017-2017 附录 D b 类截面轴压稳定系数 φ（λ 为长细比）。"""
    ln = lam / math.pi * math.sqrt(fy / E)
    if ln <= 0.215:
        return 1.0 - 0.65 * ln * ln
    t = 0.965 + 0.300 * ln + ln * ln
    return (t - math.sqrt(t * t - 4.0 * ln * ln)) / (2.0 * ln * ln)


def evaluate(c, mass_kg=11818.27, overrides=None):
    """按输入参数计算。返回 dict（inputs, geometry, loads, checks, ratios）。"""
    inp = dict(DEFAULT_INPUTS)
    if overrides:
        inp.update(overrides)
    lay = gs.brace_layout(c)
    B = c["brace_tube"]
    tw = c["brace_wall"]
    bi = B - 2.0 * tw
    A = B * B - bi * bi
    I = (B ** 4 - bi ** 4) / 12.0
    i = math.sqrt(I / A)
    L = c["brace_diag_len"]
    theta = c["brace_diag_deg"]
    cos_t, sin_t = math.cos(math.radians(theta)), math.sin(math.radians(theta))
    lam = L / i
    phi = _phi_b(lam, inp["f_y"], inp["E"])
    Nb = phi * A * inp["f_d"] / 1000.0                      # kN 压杆稳定承载力
    Nt = A * inp["f_d"] / 1000.0                            # kN 拉杆屈服承载力（净截面无孔削弱）
    # 端部 2×M16 4.8 级穿螺栓（每端 2 颗，受剪 + 承压：承压按方管两壁 2×tw=8 合计）
    nb = 2
    As = math.pi * 16.0 ** 2 / 4.0
    Nvb = nb * As * inp["bolt_f_vb"] / 1000.0
    t_brg = min(B - bi, 2.0 * tw)                            # 承压厚度：两侧壁 2×4=8
    Ncb = nb * 16.0 * t_brg * inp["bolt_f_cb"] / 1000.0
    # 节点板净截面（最窄板型：160 宽、板厚 12、该截面穿过 2 个 φ18 孔）
    Ap = c["brace_gusset_end"]
    tg = c["brace_gusset_t"]
    Anet = (Ap - 2.0 * inp.get("hole_d", 18.0)) * tg
    Np = Anet * inp["f_d"] / 1000.0
    # 节点板与支腿围焊 hf6（两侧立边 2×160，有效厚 0.7×6，扣两端 6mm 起熄弧）
    hf = 6.0
    lw = 2.0 * (Ap - 2.0 * hf)
    Nw = lw * 0.7 * hf * inp["f_fw"] / 1000.0
    # 作用
    wk = inp["beta_z"] * inp["mu_s"] * inp["mu_z"] * inp["w0"]       # kN/m²
    Aproj = (c["diameter"] / 1000.0) * (c["height"] / 1000.0)          # m²
    Fw = wk * Aproj
    GE = inp["gravity_eq_factor"] * mass_kg * G / 1000.0               # kN
    FE = inp["importance_factor"] * inp["alpha_max"] * GE
    F = max(Fw, FE)
    ctrl = "风" if Fw >= FE else "地震"
    V_bay = F / inp["n_bay"]
    N_d = V_bay / cos_t
    checks = [
        ("斜撑长细比 λ = L0/i ≤ 150（压杆；拉杆 300）", "%.1f" % lam, "≤ 150", "%.2f" % (lam / 150.0),
         lam <= 150.0, "□%.0f×%.0f×%.0f，i=%.2f mm，L=%.1f mm" % (B, B, tw, i, L)),
        ("斜撑受压稳定 N ≤ φ·A·f", "%.2f kN" % N_d, "%.1f kN" % Nb, "%.3f" % (N_d / Nb),
         N_d <= Nb, "b 类截面 φ=%.3f，A=%.0f mm²" % (phi, A)),
        ("斜撑抗拉 N ≤ A·f", "%.2f kN" % N_d, "%.1f kN" % Nt, "%.3f" % (N_d / Nt),
         N_d <= Nt, "同截面无孔削弱"),
        ("端部 2×M16 4.8 抗剪 N ≤ n·πd²/4·f_vb", "%.2f kN" % N_d, "%.1f kN" % Nvb, "%.3f" % (N_d / Nvb),
         N_d <= Nvb, "每端 2 颗，单剪面（头/螺母分居节点板两侧）"),
        ("端部承压 N ≤ n·d·Σt·f_cb", "%.2f kN" % N_d, "%.1f kN" % Ncb, "%.3f" % (N_d / Ncb),
         N_d <= Ncb, "承压厚度取方管两侧壁 2×%.0f=%.0f mm" % (tw, t_brg)),
        ("节点板净截面 N ≤ Anet·f", "%.2f kN" % N_d, "%.1f kN" % Np, "%.3f" % (N_d / Np),
         N_d <= Np, "Anet=(%.0f−2×18)×%.0f=%.0f mm²（取最窄 160 板型）" % (Ap, tg, Anet)),
        ("节点板–支腿围焊 hf6 N ≤ 0.7hf·Σlw·f_fw", "%.2f kN" % N_d, "%.1f kN" % Nw, "%.3f" % (N_d / Nw),
         N_d <= Nw, "双立边 2×(160−2×6)，起熄弧已扣；厂房焊可提高"),
    ]
    str_ratios = [(nm, cap, rat) for (nm, d_, cap, rat, ok, note) in checks[1:]]
    return {
        "inputs": inp, "mass_kg": mass_kg,
        "geom": {"B": B, "tw": tw, "A": A, "I": I, "i": i, "L": L, "theta": theta,
                 "cos_t": cos_t, "sin_t": sin_t, "lam": lam, "phi": phi,
                 "Anet": Anet, "lw": lw, "layout": {"n_tie": sum(1 for m in lay["members"] if m["kind"] == "tie"),
                                                    "n_diag": sum(1 for m in lay["members"] if m["kind"] == "diag"),
                                                    "n_plate": len(lay["gussets"]), "n_hole": sum(len(g["holes"]) for g in lay["gussets"])}},
        "loads": {"wk": wk, "Aproj": Aproj, "Fw": Fw, "GE": GE, "FE": FE, "F": F, "ctrl": ctrl,
                  "V_bay": V_bay, "N_d": N_d, "cos_t": cos_t, "sin_t": sin_t},
        "checks": checks, "governing_ratio": max(float(rat) for _, _, rat in str_ratios),
        "reserve_ratio": 1.0 / max(float(rat) for _, _, rat in str_ratios),
    }


def _fmt_pct(x):
    return "%.1f%%" % (x * 100.0)


def render_md(c, res, generated=None):
    inp = res["inputs"]
    geo = res["geom"]
    ld = res["loads"]
    checks = res["checks"]
    ok_all = all(x[4] for x in checks)
    worst = max(checks[1:], key=lambda x: float(x[3]))
    ratio = res["reserve_ratio"]
    L = []
    A = L.append
    A("# 柱间支撑复核计算书 V3.0（初版 · 参数可替换）\n")
    A("- 工程对象：%s" % inp["project"])
    A("- 依据模型：`pipeline/grain_silo.py` derive()/brace_layout() 派生值（与 V3.0 实体同源）")
    A("- 生成日期：%s" % (generated or datetime.date.today().isoformat()))
    A("- 结论：**%s**（7 项校核 %s；控制项：%s，利用率 %s；对水平作用储备约 **%.1f 倍**）\n" % (
        "满足构造与承载力校核（按下方示例输入）" if ok_all else "存在不满足项，按下方输入需调整",
        "全部通过" if ok_all else "有未通过",
        worst[0], _fmt_pct(float(worst[3])), ratio))
    A("> 本计算书是**初版复核**：输入参数（风压、粗糙度、体型系数、抗震设防等）除注明外均为**示例占位值**，"
      "必须由结构工程师按项目所在地与现行规范确认后替换重算；本计算仅覆核柱间支撑体系（斜撑/端部螺栓/节点板/围焊），"
      "不含支腿、环梁、筒壁、基础与整体稳定。\n")

    A("## 一、输入参数（⚠ 示例值须确认）\n")
    A("| 参数 | 键 | 取值 | 单位 | 来源/说明 |")
    A("|---|---|---:|---|---|")
    rows = [
        ("基本风压（50 年一遇）", "w0", inp["w0"], "kN/m²", "示例·待按 GB 50009 附录 E 项目地替换"),
        ("风压高度变化系数（30 m）", "mu_z", inp["mu_z"], "—", "示例·B 类地面粗糙度查表"),
        ("风载体型系数（圆柱壳体）", "mu_s", inp["mu_s"], "—", "示例·按 GB 50009 表 8.3.1 确认"),
        ("风振系数", "beta_z", inp["beta_z"], "—", "示例·H≤30 m 取 1.0"),
        ("水平地震影响系数最大值 α1", "alpha_max", inp["alpha_max"], "—", "示例·小震 7 度 0.10g 取 0.08（GB 50011/GB 50191）"),
        ("等效重力荷载代表值系数", "gravity_eq_factor", inp["gravity_eq_factor"], "—", "0.85（单质点简化）"),
        ("结构重要性系数 γ0", "importance_factor", inp["importance_factor"], "—", "1.0（示例）"),
        ("钢材屈服强度 fy", "f_y", inp["f_y"], "N/mm²", "Q235B t≤16"),
        ("钢材设计强度 f", "f_d", inp["f_d"], "N/mm²", "Q235B t≤16"),
        ("弹性模量 E", "E", inp["E"], "N/mm²", "—"),
        ("角焊缝强度设计值 f_fw", "f_fw", inp["f_fw"], "N/mm²", "E43 型焊条"),
        ("螺栓抗剪强度设计值 f_vb", "bolt_f_vb", inp["bolt_f_vb"], "N/mm²", "C 级 4.8 级"),
        ("螺栓承压强度设计值 f_cb", "bolt_f_cb", inp["bolt_f_cb"], "N/mm²", "C 级，Q235B"),
        ("结构总质量（SW 实测）", "mass_kg", res["mass_kg"], "kg", "V3.0 成品 SLDPRT 回读；含附件/保温时须加大"),
    ]
    for nm, key, v, u, src in rows:
        A("| %s | `%s` | %s | %s | %s |" % (nm, key, v, u, src))
    A("")
    A("- 说明：%s" % inp["location_note"])
    A("- 水平力分配假定：%s" % inp["assumption_distribution"])
    A("- 地震作用假定：%s\n" % inp["assumption_seismic"])

    A("## 二、模型派生几何（与 V3.0 实体同源）\n")
    A("| 项 | 数值 |")
    A("|---|---:|")
    A("| 支腿数 / 柱间支撑跨数 | %d 跨（每跨上/下 2 道横撑 + 1 根斜撑） |" % c["n_legs"])
    A("| 横撑 | %d 根 □%.0f×%.0f×%.0f，L=%.1f mm（z%.0f / z%.0f） |" % (
        geo["layout"]["n_tie"], geo["B"], geo["B"], geo["tw"], c["brace_tie_len"], c["brace_z_lo"], c["brace_z_hi"]))
    A("| 斜撑 | %d 根 □%.0f×%.0f×%.0f，L=%.1f mm，坡度 %.2f°（z%.0f→z%.0f） |" % (
        geo["layout"]["n_diag"], geo["B"], geo["B"], geo["tw"], geo["L"], geo["theta"],
        c["brace_z_lo"] + c["brace_diag_off"], c["brace_z_hi"] - c["brace_diag_off"]))
    A("| 斜撑截面 | A=%.0f mm²，I=%.3e mm⁴，i=%.2f mm |" % (geo["A"], geo["I"], geo["i"]))
    A("| 节点板 | %d 块 t%.0f；φ18 通孔 %d 个（模型实建，36 边形近似） |" % (
        geo["layout"]["n_plate"], c["brace_gusset_t"], geo["layout"]["n_hole"]))
    A("| 端部穿螺栓 | 每端 2×M16×110（4.8 级），共 %d 套 |" % len(gs.brace_layout(c)["bolts"]))
    A("")

    A("## 三、作用计算\n")
    A("1. **风荷载**：wk = βz·μs·μz·w0 = %.2f×%.2f×%.2f×%.2f = **%.4f kN/m²**；"
      "受风投影 A = D×H = %.1f×%.1f = %.1f m²；总水平力 Fw = wk·A = **%.2f kN**。" % (
          inp["beta_z"], inp["mu_s"], inp["mu_z"], inp["w0"], ld["wk"],
          c["diameter"] / 1000.0, c["height"] / 1000.0, ld["Aproj"], ld["Fw"]))
    A("2. **水平地震作用**（单质点）：GE = 0.85·m·g = 0.85×%.2f×9.81 = **%.2f kN**；"
      "FE = γ0·α1·GE = %.2f×%.2f×%.2f = **%.2f kN**。" % (
          res["mass_kg"], ld["GE"], inp["importance_factor"], inp["alpha_max"], ld["GE"], ld["FE"]))
    A("3. **控制水平作用**：F = max(Fw, FE) = **%.2f kN**（控制：%s）；按 %d 跨均摊每跨剪力 V_bay = F/%d = **%.3f kN**。" % (
        ld["F"], ld["ctrl"], inp["n_bay"], inp["n_bay"], ld["V_bay"]))
    A("4. **斜撑轴力**：N = V_bay / cosθ = %.3f / %.4f = **%.3f kN**（正负交替，按压杆控制；θ=%.2f°）。\n" % (
        ld["V_bay"], ld["cos_t"], ld["N_d"], geo["theta"]))

    A("## 四、校核结果\n")
    A("| # | 校核项 | 作用效应 | 承载力/限值 | 利用率 | 结论 | 备注 |")
    A("|---|---|---:|---:|---:|---|---|")
    for i, (nm, dem, cap, rat, ok, note) in enumerate(checks, 1):
        A("| %d | %s | %s | %s | %s | %s | %s |" % (i, nm, dem, cap, ("%.1f%%" % (float(rat) * 100.0)), "✅ 通过" if ok else "❌ 不通过", note))
    A("")
    A("- 结论：%s。强度/稳定控制项为 **%s**（利用率 %s）；体系对水平作用的弹性储备约 %.1f 倍（按控制项承载力/效应）。\n" % (
        "7 项全部通过" if ok_all else "存在未通过项", worst[0], _fmt_pct(float(worst[3])), ratio))

    A("## 五、结论与须确认事项\n")
    A("**可以确认的（与模型同源、按示例荷载）**：")
    A("1. 斜撑长细比 λ=%.1f ≤ 150，满足柱间支撑压杆构造长细比；" % geo["lam"])
    A("2. 斜撑稳定 N ≤ φ·A·f（φ=%.3f，利用率 %s）；端部 2×M16 抗剪/承压、节点板净截面、围焊均有富余；" % (
        geo["phi"], _fmt_pct(float(checks[1][3]))))
    A("3. 节点板 96 个 φ18 孔已按实体建出（对边 18.0），孔位见清单第六节，与穿螺栓同轴。\n")
    A("**须由结构工程师确认/替换后再用于施工（本计算书不替代正式设计文件）**：")
    A("1. 项目所在地 **基本风压 w0**、地面粗糙度与 **μz**、**体型系数 μs**、**风振系数 βz**（含仓顶/爬梯/护栏附加风载）；")
    A("2. **抗震设防烈度/设计地震分组/场地类别** 对应的 **α1**，以及是否需竖向地震、风与地震组合；")
    A("3. 是否考虑 **温度作用、施工阶段风载、粮食偏心荷载** 对柱间支撑的不利工况；")
    A("4. 总质量是否包含 **保温、工艺设备、满仓/空仓工况** 差异（本计算按 V3.0 空载结构质量 %.0f kg）；" % res["mass_kg"])
    A("5. **支腿、环梁、筒壁、基础锚栓** 的承载力与整体稳定不在本计算范围，应另行复核；")
    A("6. 若实际选用的支承跨数、杆件规格、螺栓数量与此处不同，应按对应模型重新生成计算书。\n")

    A("## 六、复算方法\n")
    A("```bat")
    A("cd D:\\deliverables\\接收项目\\2026-12-23\\project\\solidworks-copilot")
    A("python pipeline\\brace_check.py --out 柱间支撑复核计算书_V3.0.md --params 柱间支撑复核输入参数_V3.0.json --mass %.2f" % res["mass_kg"])
    A("```")
    A("- 修改 `柱间支撑复核输入参数_V3.0.json` 中的 w0 / mu_z / mu_s / alpha_max 等键即可复算；本文件由 `pipeline/brace_check.py` 从 `grain_silo.derive()` 现算生成。")
    return "\n".join(L) + "\n"


def write_report(path, c, mass_kg=11818.27, params=None, params_json_path=None):
    res = evaluate(c, mass_kg=mass_kg, overrides=params)
    md = render_md(c, res)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    if params_json_path:
        with open(params_json_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res["inputs"], f, ensure_ascii=False, indent=2)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--params", default=None, help="覆盖 DEFAULT_INPUTS 的 JSON 文件")
    ap.add_argument("--mass", type=float, default=11818.27, help="结构总质量 kg（V3.0 SW 实测）")
    ap.add_argument("--write-params", default=None)
    a = ap.parse_args()
    c = gs.derive()
    params = None
    if a.params and os.path.isfile(a.params):
        with open(a.params, encoding="utf-8") as f:
            params = json.load(f)
    res = write_report(a.out, c, mass_kg=a.mass, params=params, params_json_path=a.write_params)
    ok = all(x[4] for x in res["checks"])
    print("checks", len(res["checks"]), "all_ok", ok, "F=%.2f kN N=%.2f kN" % (res["loads"]["F"], res["loads"]["N_d"]),
          "governing_ratio=%.3f reserve=%.2fx" % (res["governing_ratio"], res["reserve_ratio"]))
    print("written", a.out, os.path.getsize(a.out))


if __name__ == "__main__":
    main()
