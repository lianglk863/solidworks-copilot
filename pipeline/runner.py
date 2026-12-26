# -*- coding: utf-8 -*-
"""V2 设计流水线：设计单 -> 参数校验 -> 建模 -> 装配 -> 工程图 -> 下料 -> 报告。

用法：
    python pipeline/runner.py --spec pipeline/specs/bracket_100x80.json
    python pipeline/runner.py --spec <设计单.json> --out <输出目录>
"""
import argparse
import datetime
import json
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
import freshness  # noqa: E402
import risk  # noqa: E402
import spec as spec_mod  # noqa: E402
import cutlist  # noqa: E402
import drafting  # noqa: E402
import modeler  # noqa: E402
import trust  # noqa: E402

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


def _origin_close(a_mm, b_mm, tol=0.5):
    if not a_mm or not b_mm or len(a_mm) != len(b_mm):
        return False
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a_mm, b_mm))


def compute_delivery(out_dir, report, run_start, before=None):
    """V3.1：交付新鲜度门禁 + 0–100 风险分 → 写回 report 的 status/risk/freshness。

    V3.2：交付契约复测（report["contract_verify"]）failed → 记入 errors（阻断交付）；needs_input → warnings。
    """
    fr = freshness.check(out_dir, before=before, run_start=run_start)
    if not fr["ok"]:
        report["errors"].append("交付新鲜度门禁未通过（%s）：%s" % (fr.get("code"), fr.get("detail")))
    cv = report.get("contract_verify")
    if isinstance(cv, dict):
        if cv.get("status") == "failed":
            msg = "交付契约复测未通过（%s）：%s" % (cv.get("code") or "CONTRACT_FAILED", cv.get("detail") or "")
            if msg not in report["errors"]:
                report["errors"].append(msg)
        elif cv.get("status") == "needs_input":
            msg = "交付契约复测未完成：%s" % (cv.get("detail") or "")
            if msg not in report["warnings"]:
                report["warnings"].append(msg)
    rk = risk.score(errors=report.get("errors"), warnings=report.get("warnings"), dfm=report.get("dfm"),
                    drawing_checks=report.get("drawing_checks"),
                    interference=(report.get("assembly") or {}).get("interference"), freshness=fr,
                    contract=report.get("contract_verify"))
    report["status"] = rk["status"]
    report["risk"] = rk
    report["freshness"] = {k: fr.get(k) for k in ("ok", "checked", "code", "detail")}
    return fr, rk


def write_delivery_files(out_dir, report, trace=None, extra_meta=None):
    """V3.1：落盘 trace.json / artifacts.json / delivery_status.json（失败时 delivery_blocked.json）。

    在 report.md / report.json 写完之后调用，保证清单覆盖全部交付物。
    """
    if trace is not None:
        trace.write(os.path.join(out_dir, "trace.json"))
    rk = report.get("risk") or {}
    fr = report.get("freshness") or {}
    meta = {"run_id": getattr(trace, "run_id", None) if trace is not None else None,
            "status": report.get("status")}
    if extra_meta:
        meta.update(extra_meta)
    man = freshness.write_manifest(out_dir, meta=meta)
    code = None
    if fr and fr.get("ok") is False:
        code = fr.get("code") or "STALE_ARTIFACT"
    elif (report.get("contract_verify") or {}).get("status") == "failed":
        code = "CONTRACT_FAILED"
    elif report.get("errors"):
        code = "HAS_ERRORS"
    failed_stage = None
    if trace is not None:
        bad = [s for s in trace.steps if s.get("status") == "failed"]
        failed_stage = bad[-1]["name"] if bad else None
    status_doc = {
        "status": report.get("status") or ("failed" if report.get("errors") else "ok"),
        "code": code, "errors": report.get("errors") or [], "warnings": report.get("warnings") or [],
        "risk": {"score": rk.get("score"), "level": rk.get("level"), "blocking": rk.get("blocking"),
                 "factors": rk.get("factors") or []},
        "freshness": fr, "artifacts": {"file": "artifacts.json", "count": man["count"]},
        "trace": "trace.json" if trace is not None else None, "approval": "approval.json",
        "elapsed_s": report.get("elapsed_s"),
        "finished_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    cv = report.get("contract_verify")
    if cv:
        status_doc["contract"] = {"status": cv.get("status"), "code": cv.get("code"), "passed": cv.get("passed"),
                                  "failed": cv.get("failed"), "detail": cv.get("detail"),
                                  "source": "contract_verify (独立子进程重开下料 DXF)"}
    with open(os.path.join(out_dir, "delivery_status.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(status_doc, f, ensure_ascii=False, indent=1)
    blocked_path = os.path.join(out_dir, "delivery_blocked.json")
    if status_doc["status"] == "failed":
        actions = ["按 report.md『错误』节逐条修复后，用全新输出目录重跑",
                   "若 code=STALE_ARTIFACT：不要复用旧输出目录，或先清掉旧文件再交付"]
        if (report.get("contract_verify") or {}).get("status") == "failed":
            actions.append("若 code=CONTRACT_FAILED：看 delivery_status.json 的 contract.detail，核对下料 DXF 与设计单后重跑")
        blocked = {"status": "failed", "code": code or "FAILED", "failed_stage": failed_stage,
                   "errors": status_doc["errors"], "blocked_at": status_doc["finished_at"],
                   "next_actions": actions}
        with open(blocked_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(blocked, f, ensure_ascii=False, indent=1)
    elif os.path.isfile(blocked_path):
        try:
            os.remove(blocked_path)
        except OSError:
            pass
    return status_doc


def run(spec_path, out_dir=None, do_drawings=True):
    t0 = time.time()
    run_start = time.time()
    spec_raw = json.load(open(spec_path, "r", encoding="utf-8"))
    spec, warns = spec_mod.validate(spec_raw)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.abspath(out_dir or os.path.join(DEFAULT_OUT_ROOT, "%s_%s" % (spec["name"], ts)))
    before = freshness.snapshot(out_dir)   # 新鲜度门禁：本轮开始前的旧文件快照
    dirs = {k: os.path.join(out_dir, k) for k in ("parts", "assembly", "drawings", "cutlist")}
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)

    trace = trust.Trace(run_id="run_%s" % ts, producer="pipeline.runner")
    trace.add("读取设计单与校验", "ok", time.time() - run_start, "warnings=%d" % len(warns),
              inputs=os.path.basename(spec_path))

    # 审批审计链：已有 approval.json（智能体确认时写入）则核验设计单指纹，没有则记为人工 CLI 直跑
    spec_sha = trust.sha256_obj(spec)
    appr_path = os.path.join(out_dir, "approval.json")
    approval = None
    if os.path.isfile(appr_path):
        try:
            with open(appr_path, "r", encoding="utf-8") as f:
                approval = json.load(f)
        except Exception as e:
            approval = {"error": "审批记录无法解析：%s" % e}
    else:
        approval = {"mode": "cli_direct", "confirmed": True, "confirmed_by": "human_cli",
                    "spec_sha256": spec_sha, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        with open(appr_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(approval, f, ensure_ascii=False, indent=1)

    report = {
        "run_id": trace.run_id,
        "spec": spec, "spec_path": os.path.abspath(spec_path), "warnings": warns,
        "out_dir": out_dir, "started": ts, "steps": [], "verify": {}, "drawings": [],
        "errors": [], "approval": approval,
    }
    if not isinstance(approval, dict) or approval.get("spec_sha256") != spec_sha:
        report["errors"].append("审批记录校验失败：approval.json 的设计单指纹与本次运行不一致或记录损坏（拒绝交付）")

    _st = {"name": None, "t0": 0.0, "err0": 0, "warn0": 0}

    def _close_step():
        if not _st["name"]:
            return
        errs = len(report["errors"]) - _st["err0"]
        wrns = len(report["warnings"]) - _st["warn0"]
        detail = ("+%d errors, +%d warnings" % (errs, wrns)) if (errs or wrns) else None
        trace.add(_st["name"], "failed" if errs else ("needs_input" if wrns else "ok"),
                  time.time() - _st["t0"], detail)
        _st["name"] = None

    def step(name):
        _close_step()
        _st.update(name=name, t0=time.time(), err0=len(report["errors"]), warn0=len(report["warnings"]))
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
            mat = r.get("material_applied") or {}
            _log("  %s bbox=%s bbox_ok=%s vol_ok=%s size=%s mat=%s(ok=%s dens=%s mass=%s) dims=%d" % (
                key, r["bbox_mm"], r["bbox_ok"], r["volume_ok"], r["bytes"],
                mat.get("name"), mat.get("ok"), mat.get("density"), mat.get("mass_kg"), len(r.get("dims") or [])))
            if not (r["bbox_ok"] and r["volume_ok"]):
                report["errors"].append("%s 回读校验不通过：bbox=%s vol=%s(期望 %s)" % (
                    key, r["bbox_mm"], r["volume_m3"], r["expected_volume_m3"]))
            if not mat.get("ok"):
                report["errors"].append("%s 材质写入未通过：%s（期望 %s）" % (
                    key, mat.get("error"), mat.get("requested")))
        except Exception as e:
            report["errors"].append("建模 %s 失败：%s" % (key, e))
            _log("  FAIL %s: %r" % (key, e))
            traceback.print_exc()

    report["parts"] = parts
    xs = m.gusset_xs(spec)
    report["verify"]["gusset_xs_mm"] = xs

    # 3) 装配（配合 + 真实干涉检查）
    asm = None
    if all(k in parts for k in ("base", "upright", "gusset")):
        step("装配")
        try:
            asm = m.build_assembly(spec, dirs["assembly"], parts)
            inter = asm.get("interference") or {}
            _log("  asm comps=%d mates=%d mates_ok=%s origins_ok=%s interference=%s vol_ok=%s" % (
                len(asm.get("added") or []), len(asm.get("mates") or []), asm.get("mates_ok"),
                asm.get("origins_ok"), inter.get("count"), asm.get("volume_ok")))
            if not asm["volume_ok"]:
                report["errors"].append("装配体体积校验不通过：%s vs %s %s" % (
                    asm["volume_m3"], asm["expected_volume_m3"], asm.get("volume_err") or ""))
            if not asm.get("origins_ok"):
                bad = [t for t, o in (asm.get("origins_mm") or {}).items()
                       if not _origin_close(o, (asm.get("expected_origins_mm") or {}).get(t))]
                report["errors"].append("装配实例原点与期望不符：%s" % (bad or asm.get("origins_mm")))
            if not asm.get("mates_ok"):
                badm = [mrec for mrec in (asm.get("mates") or []) if not mrec.get("ok")]
                report["errors"].append("装配配合未全部生效：%d 条失败 %s" % (len(badm), badm[:2]))
            if not inter.get("checked"):
                report["warnings"].append("装配干涉检查未成功执行：%s" % inter.get("error"))
            elif inter.get("count"):
                report["warnings"].append("装配干涉检查发现 %d 处干涉：%s" % (
                    inter["count"], ["×".join(i.get("components") or []) for i in inter.get("items") or []]))
        except Exception as e:
            report["errors"].append("装配失败：%s" % e)
            _log("  FAIL asm: %r" % e)
            traceback.print_exc()
    report["assembly"] = asm

    # 4) 工程图
    if do_drawings:
        jobs = []
        if "base" in parts:
            jobs.append((parts["base"]["path"], "base", "底板", True))
        if "upright" in parts:
            jobs.append((parts["upright"]["path"], "upright", "立板", True))
        if "gusset" in parts:
            jobs.append((parts["gusset"]["path"], "gusset", "筋板", True))
        if asm:
            jobs.append((asm["path"], "bracket", "装配体", False))  # 装配体图不带零件尺寸
        for mpath, tag, label, with_dims in jobs:
            step("工程图 %s" % tag)
            try:
                r = drafting.make_drawing(sw, mpath, os.path.join(dirs["drawings"], tag),
                                          spec["notes"], label, with_dims=with_dims)
                report["drawings"].append(r)
                lay = r.get("layout") or {}
                _log("  %s views=%s scale=%s bbox=%s dims=%s pdf=%s note=%s" % (
                    tag, lay.get("views"), lay.get("scale"), lay.get("bbox_mm"),
                    r.get("dims_per_view"), r["pdf_bytes"], r["pdf_has_note"]))
                if with_dims and not r.get("dims_auto"):
                    report["warnings"].append("工程图 %s 未带出自动尺寸" % tag)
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
        nst = cl.get("nesting") or {}
        _log("  nesting ok=%s sheets=%s placed=%s/%s util=%s%%" % (
            nst.get("ok"), nst.get("total_sheets"), nst.get("placed_parts"),
            nst.get("requested_parts"), nst.get("total_utilization_pct")))
    except Exception as e:
        report["errors"].append("下料失败：%s" % e)
        _log("  FAIL cutlist: %r" % e)

    # 5.1) 交图体检（V3.1）：对每张已生成 PDF 用同一套 drawing_check 回读文本层 + 追加 4 项检查
    chk = []
    if report["drawings"]:
        step("交图体检（PDF 文本层回读）")
        try:
            import drawing_check
            ddir = os.path.join(out_dir, "drawing_checks")
            for d in report["drawings"]:
                p = d.get("pdf")
                if d.get("error") or not p or not os.path.isfile(p):
                    continue
                os.makedirs(ddir, exist_ok=True)
                try:
                    crep = drawing_check.check(p)
                    jp = os.path.join(ddir, "%s.json" % (d.get("label") or "dwg"))
                    with open(jp, "w", encoding="utf-8", newline="\n") as f:
                        json.dump({k: v for k, v in crep.items() if k != "report_md"}, f,
                                  ensure_ascii=False, indent=1, default=str)
                    overall = (crep.get("summary") or {}).get("status")
                    chk.append({"label": d.get("label"), "overall": overall, "status": crep.get("status"),
                                "extra": (crep.get("extra_checks") or {}).get("status"), "report": jp})
                except Exception as e:
                    chk.append({"label": d.get("label"), "overall": "fail", "error": str(e)})
            _log("  drawing_checks %d 张：%s" % (len(chk), ["%s=%s" % (c.get("label"), c.get("overall")) for c in chk]))
        except Exception as e:
            report["warnings"].append("交图体检未执行：%s" % e)
            _log("  WARN drawing_check: %r" % (e,))
    report["drawing_checks"] = chk

    # 5.2) 交付契约复测（V3.2，借鉴 datumguard fail-closed）：独立子进程重开下料 DXF，按设计单契约实测比对
    if report.get("cutlist_files"):
        step("交付契约复测（独立进程重开 DXF）")
        try:
            import contract_verify
            cv = contract_verify.verify_dir(out_dir, spec=spec)
            report["contract_verify"] = cv
            _log("  contract_verify status=%s checks=%d failed=%s" % (
                cv.get("status"), len(cv.get("checks") or []),
                [c["id"] for c in cv.get("checks") or [] if not c["ok"]][:5]))
            # failed/needs_input 统一在 compute_delivery 里写入 errors/warnings（避免重复计分）
        except Exception as e:
            report["contract_verify"] = {"ok": False, "status": "failed", "code": "CONTRACT_ERROR",
                                         "detail": "契约复测异常：%r" % (e,)}
            report["errors"].append("交付契约复测异常：%s" % e)
            _log("  FAIL contract_verify: %r" % (e,))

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
    _close_step()
    # 7) 交付决策：新鲜度门禁 + 0–100 风险分 + 统一状态词表（旧产物/有错 → 拒绝交付并落结构化失败报告）
    compute_delivery(out_dir, report, run_start, before=before)
    _write_report(report, out_dir)
    sd = write_delivery_files(out_dir, report, trace=trace,
                              extra_meta={"approval": "approval.json", "spec_sha256": spec_sha})
    _log("  delivery status=%s code=%s risk=%s/100(%s) artifacts=%d" % (
        sd["status"], sd["code"], (report.get("risk") or {}).get("score"),
        (report.get("risk") or {}).get("level"), sd["artifacts"]["count"]))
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
    st = report.get("status")
    if st:
        st_cn = {"ok": "通过（ok）", "needs_input": "需补充/人工复核（needs_input）",
                 "failed": "未通过，拒绝交付（failed）", "deck_only": "降级仅文档（deck_only）"}.get(st, st)
        lines.append("- 交付状态：%s" % st_cn)
    else:
        lines.append("- 状态：%s" % ("全部步骤通过" if not report["errors"] else "有 %d 个错误（见下）" % len(report["errors"])))
    rk = report.get("risk")
    if rk:
        lines.append("- 风险分：**%d/100（%s）**；阻断交付：%s" % (rk["score"], rk["level"], "是" if rk.get("blocking") else "否"))
        for f in rk.get("factors") or []:
            lines.append("  - +%d [%s] %s" % (f["points"], f["code"], f["detail"]))
    fr = report.get("freshness")
    if fr:
        lines.append("- 交付新鲜度：%s（%s）" % ("通过" if fr.get("ok") else "未通过", fr.get("detail")))
    cv = report.get("contract_verify")
    if cv:
        lines.append("- 交付契约复测：%s（%s 项，通过 %s，未通过 %s）%s" % (
            {"ok": "通过", "failed": "未通过（拒绝交付）", "needs_input": "未完成"}.get(cv.get("status"), cv.get("status")),
            len(cv.get("checks") or []), cv.get("passed"), len(cv.get("failed") or []),
            ("：" + cv.get("detail")) if cv.get("status") != "ok" and cv.get("detail") else ""))
    lines.append("")
    lines.append("## 1. 设计单")
    lines.append("")
    lines.append("- 材料：%s，密度 %g kg/m³，表面处理：%s" % (s["material"], s["density_kg_m3"], s["surface"] or "未指定"))
    lines.append("- 底板：%g×%g×%g，%d×φ%g 孔，边距 %g" % (b["L"], b["W"], b["T"], b["holes"]["n"], b["holes"]["d"], b["holes"]["edge"]))
    lines.append("- 立板：%g×%g×%g；筋板：%g×%g×%g ×%d" % (u["W"], u["H"], u["T"], g["B"], g["H"], g["T"], g["n"]))
    if report["warnings"]:
        lines.append("- 提醒：" + "；".join(report["warnings"]))
    lines.append("")
    lines.append("## 2. 建模与回读校验（含材质写入）")
    lines.append("")
    lines.append("| 零件 | 文件 | 字节 | 实测包围盒(mm) | 期望包围盒(mm) | 体积 m³ | 期望体积 m³ | 材质(回读) | 密度 kg/m³ | 质量 kg | 校验 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for k in ("base", "upright", "gusset"):
        p = report["parts"].get(k)
        if not p:
            lines.append("| %s | 缺失 | | | | | | | | | ✗ |" % k)
            continue
        mat = p.get("material_applied") or {}
        mtxt = "%s [%s]" % (mat.get("name") or "未写入", mat.get("library") or "-")
        ok = p["bbox_ok"] and p["volume_ok"] and bool(mat.get("ok"))
        lines.append("| %s | %s | %d | %s | %s | %.6e | %.6e | %s | %s | %s | %s |" % (
            k, os.path.basename(p["path"]), p["bytes"], p["bbox_mm"], p["expected_bbox_mm"],
            p["volume_m3"], p["expected_volume_m3"], mtxt,
            ("%g" % mat["density"]) if mat.get("density") else "-",
            ("%.4f" % mat["mass_kg"]) if mat.get("mass_kg") else "-",
            "通过" if ok else "不通过"))
        if not mat.get("ok"):
            lines.append("| | 材质失败：%s | | | | | | | | | |" % (mat.get("error"),))
    asm = report.get("assembly")
    if asm:
        lines.append("")
        lines.append("### 2.1 装配体")
        lines.append("")
        lines.append("- 文件：`%s`（%d 字节），体积 %.6e m³（期望 %.6e），体积校验：%s；底板固定：%s" % (
            asm["path"], asm["bytes"],
            asm["volume_m3"] if asm.get("volume_m3") is not None else float("nan"),
            asm["expected_volume_m3"], "通过" if asm.get("volume_ok") else "不通过", asm.get("base_fixed")))
        lines.append("- 实例原点（mm，实测 vs 期望）：")
        om, em = asm.get("origins_mm") or {}, asm.get("expected_origins_mm") or {}
        for t in em:
            o, e = om.get(t) or [], em.get(t) or []
            lines.append("  - %s：%s vs %s %s" % (t, o, e, "一致" if _origin_close(o, e) else "不一致"))
        mates = asm.get("mates") or []
        nok = sum(1 for m in mates if m.get("ok"))
        lines.append("- 配合：%d 条，生效 %d 条（%s）" % (len(mates), nok, "全部生效" if asm.get("mates_ok") else "有失败"))
        lines.append("")
        lines.append("| # | 零件 | 类型 | 面1 | 面2 | 距离 mm | 生效 | 翻转 | 重试 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for i, m in enumerate(mates):
            lines.append("| %d | %s | %s | %s@%s | %s@%s | %g | %s | %s | %s |" % (
                i + 1, m.get("part"), "距离" if m.get("kind") == "dist" else "重合",
                m.get("plane1"), m.get("comp1"), m.get("plane2"), m.get("comp2"),
                float(m.get("dist_mm") or 0), "是" if m.get("ok") else "否",
                m.get("flip"), "是" if m.get("retried") else "否"))
            if not m.get("ok"):
                lines.append("| | 失败信息：%s / %s / bad=%s | | | | | | |" % (
                    m.get("first_err"), m.get("err"), m.get("bad_tag")))
        inter = asm.get("interference") or {}
        lines.append("")
        if inter.get("checked"):
            if inter.get("count"):
                lines.append("- 装配干涉检查（SW InterferenceDetectionMgr，真实几何）：发现 **%d 处**：%s" % (
                    inter["count"], "；".join("%s 体积 %.3e m³" % ("×".join(it.get("components") or []), it.get("volume_m3") or 0.0)
                                             for it in inter.get("items") or [])))
            else:
                lines.append("- 装配干涉检查（SW InterferenceDetectionMgr，真实几何，重合接触面不计）：0 处干涉。")
        else:
            lines.append("- 装配干涉检查未执行：%s" % inter.get("error"))
        if asm.get("note"):
            lines.append("- %s" % asm["note"])
    lines.append("")
    lines.append("## 3. 工程图")
    lines.append("")
    lines.append("| 图 | 视图数 | 缩放 | 排版区(mm) | SLDDRW | PDF | DXF | 技术要求进 PDF | 自动尺寸（视图分布 / 合计） | PDF 里读到的尺寸数字 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for d in report["drawings"]:
        if d.get("error"):
            lines.append("| %s | - | - | - | - | - | - | - | - | 失败：%s |" % (d.get("label", "?"), d["error"]))
            continue
        lay = d.get("layout") or {}
        lines.append("| %s | %s | %s | %s | %d B | %d B | %d B | %s | %s / %s | %s |" % (
            d["label"], lay.get("views", "?"), lay.get("scale", "?"),
            ",".join(str(x) for x in lay.get("bbox_mm", [])),
            d["slddrw_bytes"], d["pdf_bytes"], d["dxf_bytes"],
            "有" if d["pdf_has_note"] else "无",
            d.get("dims_per_view"), d.get("dims_total"),
            " ".join(d.get("pdf_dim_tokens") or [])))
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
    lines.append("- 工程图：三视图 + 标题栏 + 技术要求已出并自动缩放/居中排版（A3 模板，放不下自动缩比例）。尺寸走「草图驱动尺寸 → 标为工程图标注 → InsertModelAnnotations3 带入视图」：目前覆盖底板外形 L/W、孔径 φd×孔数、孔心距（X 向两孔；4 孔再加 Y 向两孔），立板外形 W/H，筋板 B/H，以及各件厚度；**尺寸摆放位置是 SW 自动定的**，个别可能贴线/偏远，出图后需人工过目微调；倒角/圆角、形位公差、表面粗糙度、公差配合、焊接符号尚未自动标注。")
    lines.append("- 标题栏：零件材质已写入（gb_steel 自定义材料库，如 Q235B 密度 7850），质量由 SW 按真实密度现算并与下料清单一致；前提是本机 SW「自定义材料」目录已安装 gb_steel.sldmat（`pipeline/materials.install_hint()`；缺失时建模步骤会直接报错列明）。装配体未写材质，其标题栏质量不做承诺。")
    lines.append("- 装配体：基准面配合（距离/重合）+ 底板固定，配合值取自设计单；配合方向由实跑原点校验，方向不符会自动撤销并翻转换边重试；改参数重跑流水线即重算。干涉检查用 SolidWorks InterferenceDetectionMgr 真实几何检查（当前装配 0 处干涉），只查静态重叠，不查运动/装配工艺。")
    lines.append("- 装配体工程图：标准三视图（不显示隐藏线），筋板投影呈三角轮廓；**装配体图不带零件尺寸**（各件尺寸全带进来会互相压叠），总体尺寸/装配尺寸需人工补标；若发生自动缩比例，标题栏「比例」仍是模板默认 1:1（仅装配图有此不一致，需人工改）。装配体图标题栏质量为各件按真实材质求和。")
    lines.append("- 下料：只出每件的平面轮廓 DXF 与清单（按密度算重），未做自动套料/排样。")
    lines.append("- 模型范围：当前只支持「底板 + 立板 + 1~2 片三角筋板」这一种板式支架拓扑，不支持其他构型。")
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
