# -*- coding: utf-8 -*-
"""交付契约复测（V3.2，fail-closed）：把设计单锁成可核验契约 → 独立子进程重开下料 DXF 实测 → 全过才放行。

借鉴 tjwnsdhfz/datumguard（MIT）的「需求→契约→独立进程重开产物→按契约重测→失败即拦截」做法：
- 契约只取能从 DXF 独立量出来的量：轮廓包围盒、轮廓面积、孔数与孔径、孔在轮廓内、标注厚度/数量/材质、总重；
- 测量一律在独立子进程里用 ezdxf 重新读盘（不复用建模/出图内存对象）；
- 缺文件、DXF 读失败、量不到轮廓、任何一项不符 → status=failed（阻断交付），不降级成“大概对”；
- 设计单字段不足 → needs_input，说明缺什么。只读：不修改任何产物。

用法：
    python pipeline/contract_verify.py <输出目录> [--spec 设计单.json]
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WORKER = os.path.join(HERE, "_dxf_measure_worker.py")
SENTINEL = "__DXF_MEASURE__ "
DXF_NAME = {"C-01": "C-01_base.dxf", "C-02": "C-02_upright.dxf", "C-03": "C-03_gusset.dxf"}
TOL_MM = 0.05
TOL_D_MM = 0.01
TOL_REL = 0.005
TIMEOUT_S = 120


def contract_from_spec(spec):
    """把设计单锁成契约（只取能独立实测的量）。返回 {ok, status, plates[], total_kg, ...}。"""
    try:
        b, u, g = spec["base"], spec["upright"], spec["gusset"]
        dens = float(spec["density_kg_m3"])
        material = str(spec.get("material") or "")
        plates = []
        L, W, T = float(b["L"]), float(b["W"]), float(b["T"])
        hn, hd = int(b["holes"]["n"]), float(b["holes"]["d"])
        plates.append({"code": "C-01", "name": "底板", "dxf": DXF_NAME["C-01"], "bbox_mm": [L, W], "t_mm": T, "qty": 1,
                       "holes_n": hn, "hole_d_mm": hd, "outline_area_mm2": round(L * W, 4),
                       "net_area_mm2": round(L * W - hn * math.pi * (hd / 2.0) ** 2, 4)})
        UW, UH, UT = float(u["W"]), float(u["H"]), float(u["T"])
        plates.append({"code": "C-02", "name": "立板", "dxf": DXF_NAME["C-02"], "bbox_mm": [UW, UH], "t_mm": UT, "qty": 1,
                       "holes_n": 0, "hole_d_mm": None, "outline_area_mm2": round(UW * UH, 4),
                       "net_area_mm2": round(UW * UH, 4)})
        gn = int(g["n"])
        if gn > 0:
            GB, GH, GT = float(g["B"]), float(g["H"]), float(g["T"])
            plates.append({"code": "C-03", "name": "三角筋板", "dxf": DXF_NAME["C-03"], "bbox_mm": [GB, GH],
                           "t_mm": GT, "qty": gn, "holes_n": 0, "hole_d_mm": None,
                           "outline_area_mm2": round(0.5 * GB * GH, 4),
                           "net_area_mm2": round(0.5 * GB * GH, 4)})
    except Exception as e:
        return {"ok": False, "status": "needs_input", "code": "CONTRACT_INCOMPLETE",
                "detail": "设计单字段不足，无法生成交付契约：%r" % (e,)}
    total_kg = sum(p["net_area_mm2"] * p["t_mm"] * p["qty"] for p in plates) * dens / 1e9
    return {"ok": True, "status": "ok", "version": 1, "spec_name": spec.get("name"), "material": material,
            "density_kg_m3": dens, "plates": plates, "total_kg": round(total_kg, 4),
            "tolerances": {"mm": TOL_MM, "hole_d_mm": TOL_D_MM, "rel": TOL_REL},
            "rule": "契约由设计单推导；测量只认独立子进程重开 DXF 的量测值"}


def _measure_files(paths, timeout=TIMEOUT_S):
    """独立子进程重开 DXF 量测；任何异常返回 {ok: False}，由调用方 fail-closed。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        p = subprocess.run([sys.executable, WORKER, *paths], capture_output=True, timeout=timeout, env=env, cwd=HERE)
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "MEASURE_TIMEOUT", "detail": "DXF 量测子进程超时（%ds）" % timeout}
    except Exception as e:
        return {"ok": False, "code": "MEASURE_FAILED", "detail": "启动 DXF 量测子进程失败：%r" % (e,)}
    out = (p.stdout or b"").decode("utf-8", "replace")
    line = next((ln for ln in out.splitlines() if ln.startswith(SENTINEL)), None)
    if not line:
        return {"ok": False, "code": "MEASURE_FAILED",
                "detail": "DXF 量测子进程无输出（exit=%s）：%s" % (p.returncode, (p.stderr or b"").decode("utf-8", "replace")[-300:])}
    try:
        r = json.loads(line[len(SENTINEL):])
    except Exception as e:
        return {"ok": False, "code": "MEASURE_FAILED", "detail": "量测结果 JSON 解析失败：%s" % e}
    if not r.get("ok"):
        return {"ok": False, "code": r.get("code") or "MEASURE_FAILED", "detail": r.get("error") or "量测失败"}
    return r


def _check(cid, plate, kind, ok, expected, actual, detail=""):
    return {"id": "%s.%s" % (plate, kind), "plate": plate, "kind": kind, "ok": bool(ok),
            "expected": expected, "actual": actual, "detail": detail}


def evaluate(contract, measured, cutlist=None, tol_mm=TOL_MM, tol_rel=TOL_REL, tol_d=TOL_D_MM):
    """纯函数：契约 × 实测（worker 输出）→ 逐项检查 + 总状态。缺任何一项都算不通过。"""
    by_file = {f.get("file"): f for f in (measured.get("files") or []) if isinstance(f, dict)}
    err_by_file = {e.get("file"): e.get("error") for e in (measured.get("errors") or []) if isinstance(e, dict)}
    checks = []
    measured_total_kg = 0.0
    total_ok = True
    for p in contract["plates"]:
        code, fname = p["code"], p["dxf"]
        f = by_file.get(fname)
        if not f:
            why = err_by_file.get(fname) or "量测结果里没有该文件"
            for kind in ("dxf_readable", "outline_closed", "bbox_mm", "outline_area_mm2"):
                checks.append(_check(code, code, kind, False, True, None, "无法量测：%s" % why))
            total_ok = False
            continue
        checks.append(_check(code, code, "dxf_readable", True, True, True, "子进程已重新读盘（%d 实体）" % f.get("entity_count", 0)))
        o = f.get("outline")
        if not o:
            checks.append(_check(code, code, "outline_closed", False, 1, len(f.get("outlines") or []),
                                 "需要恰好 1 条闭合 LWPOLYLINE 轮廓作为下料轮廓，实测 %d 条" % len(f.get("outlines") or [])))
            total_ok = False
            continue
        checks.append(_check(code, code, "outline_closed", True, 1, 1, "闭合轮廓 %d 点" % o.get("points", 0)))
        exp_bb = sorted([float(x) for x in p["bbox_mm"]], reverse=True)
        act_bb = sorted([float(x) for x in (o.get("bbox_size_mm") or [])], reverse=True)
        ok_bb = len(act_bb) == len(exp_bb) and all(abs(a - e) <= tol_mm for a, e in zip(act_bb, exp_bb))
        checks.append(_check(code, code, "bbox_mm", ok_bb, exp_bb, act_bb, "轮廓包围盒，允差 ±%g mm" % tol_mm))
        ok_oa = o.get("area_mm2") is not None and abs(o["area_mm2"] - p["outline_area_mm2"]) <= max(1.0, tol_rel * p["outline_area_mm2"])
        checks.append(_check(code, code, "outline_area_mm2", ok_oa, p["outline_area_mm2"], o.get("area_mm2"),
                             "闭合轮廓面积（鞋带公式）"))
        circles = f.get("circles") or []
        ok_hn = len(circles) == int(p["holes_n"])
        checks.append(_check(code, code, "holes_count", ok_hn, int(p["holes_n"]), len(circles), "HOLES 图层圆数"))
        if p["holes_n"] and circles:
            exp_d = float(p["hole_d_mm"])
            act_d = sorted(round(float(c["d_mm"]), 4) for c in circles)
            ok_hd = all(abs(d - exp_d) <= tol_d for d in act_d)
            checks.append(_check(code, code, "hole_d_mm", ok_hd, exp_d, act_d, "孔径允差 ±%g mm" % tol_d))
            bx, by = o["bbox_size_mm"][0], o["bbox_size_mm"][1]
            mn = o.get("bbox_min") or [0.0, 0.0]
            inside = all(mn[0] - 1e-6 <= c["x"] <= mn[0] + bx + 1e-6 and mn[1] - 1e-6 <= c["y"] <= mn[1] + by + 1e-6 for c in circles)
            checks.append(_check(code, code, "holes_inside_outline", inside, "全部在轮廓内", "%d 个孔" % len(circles), "孔中心须落在轮廓包围盒内"))
        # 标注文本：厚度 / 数量 / 材质（下料图 NOTE 层）
        texts = " | ".join(t.get("text", "") for t in (f.get("texts") or []))
        need = ["t=%g" % p["t_mm"], "x%d" % p["qty"]]
        if contract.get("material"):
            need.append(contract["material"])
        miss = [s for s in need if s not in texts]
        checks.append(_check(code, code, "label_text", not miss, need, texts[:120], ("缺：" + "、".join(miss)) if miss else "厚度/数量/材质标注齐全"))
        # 实测净面积（轮廓 − 孔）→ 计入总重
        net = float(o.get("area_mm2") or 0.0) - sum(math.pi * (float(c["r_mm"]) ** 2) for c in circles)
        measured_total_kg += net * p["t_mm"] * p["qty"] * contract["density_kg_m3"] / 1e9
        if not (ok_bb and ok_oa and ok_hn):
            total_ok = False
    exp_kg = float(contract["total_kg"])
    tol_kg = max(0.002, tol_rel * exp_kg)
    if total_ok:
        checks.append(_check("ALL", "ALL", "total_kg", abs(measured_total_kg - exp_kg) <= tol_kg, exp_kg,
                             round(measured_total_kg, 4), "按实测轮廓/孔径重算理论总重，允差 ±%.4f kg" % tol_kg))
    else:
        checks.append(_check("ALL", "ALL", "total_kg", False, exp_kg, None, "有板件未通过，总重不计入通过"))
    if isinstance(cutlist, dict) and cutlist.get("total_kg") is not None:
        ck = float(cutlist["total_kg"])
        checks.append(_check("ALL", "ALL", "cutlist_total_kg", abs(ck - exp_kg) <= max(0.002, tol_rel * exp_kg), exp_kg, ck,
                             "切割清单 cutlist.json 的总重与契约重算值对账"))
    failed = [c for c in checks if not c["ok"]]
    detail = ("全部 %d 项通过" % len(checks)) if not failed else "未通过 %d/%d 项：%s" % (
        len(failed), len(checks), "；".join("%s 期望 %s 实测 %s" % (c["id"], c["expected"], c["actual"]) for c in failed[:4]))
    return {"ok": not failed, "status": "ok" if not failed else "failed",
            "code": None if not failed else "CONTRACT_FAILED", "checks": checks,
            "passed": len(checks) - len(failed), "failed": [c["id"] for c in failed],
            "measured_total_kg": round(measured_total_kg, 4), "expected_total_kg": exp_kg,
            "detail": detail}


def verify_dir(out_dir, spec=None, timeout=TIMEOUT_S):
    """对某个流水线输出目录执行契约复测（只读）。"""
    t0 = time.time()
    if not out_dir or not os.path.isdir(out_dir):
        return {"ok": False, "status": "needs_input", "code": "NO_OUTPUT_DIR", "detail": "输出目录不存在：%s" % out_dir}
    if spec is None:
        rp = os.path.join(out_dir, "report.json")
        if not os.path.isfile(rp):
            return {"ok": False, "status": "needs_input", "code": "NO_SPEC",
                    "detail": "未给 spec 且目录里没有 report.json：%s" % out_dir}
        try:
            with open(rp, "r", encoding="utf-8") as f:
                spec = json.load(f).get("spec")
        except Exception as e:
            return {"ok": False, "status": "needs_input", "code": "NO_SPEC", "detail": "report.json 读取失败：%s" % e}
    contract = contract_from_spec(spec)
    if not contract.get("ok"):
        return contract
    cut_dir = os.path.join(out_dir, "cutlist")
    paths = [os.path.join(cut_dir, p["dxf"]) for p in contract["plates"]]
    missing = [os.path.basename(x) for x in paths if not os.path.isfile(x)]
    if missing:
        r = evaluate(contract, {"files": [], "errors": [{"file": m, "error": "缺文件"} for m in missing]},
                     cutlist=None)
        r.update({"code": "CONTRACT_UNVERIFIED", "detail": "缺少下料 DXF：%s（fail-closed，拒绝放行）" % "、".join(missing)})
        return r
    measured = _measure_files(paths, timeout=timeout)
    if not measured.get("ok"):
        return {"ok": False, "status": "failed", "code": measured.get("code") or "MEASURE_FAILED",
                "detail": measured.get("detail") or "DXF 量测失败", "contract": contract}
    cut = None
    cj = os.path.join(cut_dir, "cutlist.json")
    if os.path.isfile(cj):
        try:
            with open(cj, "r", encoding="utf-8") as f:
                cut = json.load(f)
        except Exception:
            cut = None
    r = evaluate(contract, measured, cutlist=cut)
    r.update({"contract": contract, "measure": {"files": measured.get("files"), "errors": measured.get("errors")},
              "via": "subprocess:%s" % os.path.basename(sys.executable), "elapsed_s": round(time.time() - t0, 2),
              "out_dir": os.path.abspath(out_dir)})
    return r


def render_text(r):
    head = "交付契约复测：%s（%s）" % ("通过" if r.get("ok") else "未通过", r.get("status"))
    lines = [head, "- %s" % (r.get("detail") or "")]
    if r.get("via"):
        lines.append("- 量测方式：%s（独立子进程重开 DXF，只读）" % r["via"])
    for c in r.get("checks") or []:
        lines.append("- %s %s：期望 %s，实测 %s%s" % ("PASS" if c["ok"] else "FAIL", c["id"], c["expected"], c["actual"],
                                                    ("（%s）" % c["detail"]) if c.get("detail") else ""))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="交付契约复测（独立子进程重开下料 DXF，按设计单契约核对）")
    ap.add_argument("out_dir", help="流水线输出目录（含 cutlist/ 与 report.json）")
    ap.add_argument("--spec", default="", help="设计单 JSON（不给则用输出目录里的 report.json）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    a = ap.parse_args(argv)
    spec = None
    if a.spec:
        with open(a.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
    r = verify_dir(a.out_dir, spec=spec)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str) if a.json else render_text(r))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
