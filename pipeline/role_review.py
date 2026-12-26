# -*- coding: utf-8 -*-
"""五角色评审链（V3.3，借鉴 Multi-Agent-CAD 的「规划 / 几何 / 编码 / 修复 / 独立评判者」
分工与可审计中间产物、修复历史，代码为自写，未拷贝上游）。

定位：对**已生成**的流水线输出目录做一次可审计的交付评审，五个角色各写各的中间产物：

    planner  规划   → 01_planner.json     按设计单契约列出本次要验收的项目与期望值
    geometry 几何   → 02_geometry.json    独立子进程重开下料 DXF 实测（复用 contract_verify）；给 STEP 则加实体数值门
    executor 实现   → 03_executor.json    清点应交付产物（report.json + 3 件 DXF）的存在/字节/SHA256，记录产物指纹
    repairer 修复   → 04_repair_history.json  问题单 + 修复尝试历史（默认只诊断不改产物；给 repair_hook 才调用并复测）
    judge    评判   → 05_judge.json       独立评判者：不收其它角色的结果，自己重新起子进程重测、重算指纹，给出 pass/reject

- 所有中间产物落在 `<out_dir>/role_review/`，每个文件带 SHA256 清单（audit_manifest），可事后审计、可追修复历史。
- 独立评判者的结论为最终结论；与前面角色结论不一致时记入 `disagreements` 并以评判者为准（judge 优先）。
- 只读审计：除 `role_review/` 目录外不写、不改、不删任何文件；repair_hook 由调用方提供，是否改产物由调用方负责。
- 视觉评审（review.visual_llm）仍是 blocked：本链只做确定性规则与数值，不调用视觉模型。

CLI:
    python pipeline/role_review.py <out_dir> [--spec 设计单.json] [--step 实体.step] [--max-rounds 2] [--json]
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import contract_verify as cv  # noqa: E402
import solid_metrics as sm  # noqa: E402

AUDIT_DIRNAME = "role_review"
DEFAULT_MAX_ROUNDS = 2
MAX_REPAIR_ROUNDS = 3
ROLE_FILES = {
    "planner": "01_planner.json",
    "geometry": "02_geometry.json",
    "executor": "03_executor.json",
    "repairer": "04_repair_history.json",
    "judge": "05_judge.json",
}
REPORT_FILE = "audit_report.md"
SUMMARY_FILE = "summary.json"


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, default=str).encode("utf-8")


def _write_json(audit_dir, fname, obj):
    p = os.path.join(audit_dir, fname)
    raw = _json_bytes(obj)
    with open(p, "wb") as f:
        f.write(raw)
    return {"file": fname, "bytes": len(raw), "sha256": _sha_bytes(raw)}


def _hint(issue_id):
    """按问题 id 给确定性的修复建议（只给方向，不假装自动修好）。"""
    rules = [
        (".hole_d_mm", "核对下料 DXF 的 HOLES 层圆半径与设计单孔径，改回后重新导出该件 DXF"),
        (".holes_count", "核对下料 DXF 的 HOLES 层圆数量与设计单孔数"),
        (".holes_inside_outline", "孔径/孔位超出板件轮廓，检查孔位坐标与板宽"),
        (".bbox_mm", "核对板件轮廓包围盒与设计单长宽，必要时重出该件 DXF"),
        (".outline_area_mm2", "核对闭合轮廓面积（是否漏画/多画轮廓段）"),
        (".label_text", "核对 NOTE 层标注：厚度 t=、数量 x、材质是否齐全"),
        ("ALL.total_kg", "实测总重与设计单不符，先修单件尺寸/孔径再重算"),
        ("ALL.cutlist_total_kg", "cutlist.json 总重与设计单不一致，重新生成下料单"),
        ("STEP.", "实体数值不合格：修正模型后重新导出 STEP 再测"),
        ("artifact.", "补齐缺失或空的产物文件"),
    ]
    for key, txt in rules:
        if key in issue_id:
            return txt
    return "人工复核该问题项"


# ---------------------------------------------------------------- 角色 1：规划
def _role_planner(contract):
    """按契约把「这次要验什么、期望多少」写成计划（不接触实测结果）。"""
    items = []
    for p in contract["plates"]:
        c = p["code"]
        items.append({"id": "%s.dxf_readable" % c, "kind": "geometry", "expected": True})
        items.append({"id": "%s.outline_closed" % c, "kind": "geometry", "expected": 1})
        items.append({"id": "%s.bbox_mm" % c, "kind": "geometry", "expected": sorted([float(x) for x in p["bbox_mm"]], reverse=True)})
        items.append({"id": "%s.outline_area_mm2" % c, "kind": "geometry", "expected": p["outline_area_mm2"]})
        items.append({"id": "%s.holes_count" % c, "kind": "geometry", "expected": p["holes_n"]})
        if p["holes_n"]:
            items.append({"id": "%s.hole_d_mm" % c, "kind": "geometry", "expected": p["hole_d_mm"]})
            items.append({"id": "%s.holes_inside_outline" % c, "kind": "geometry", "expected": True})
        items.append({"id": "%s.label_text" % c, "kind": "geometry", "expected": ["t=%g" % p["t_mm"], "x%d" % p["qty"]] + ([contract["material"]] if contract.get("material") else [])})
        items.append({"id": "artifact.cutlist/%s" % p["dxf"], "kind": "deliverable", "expected": True})
    items.append({"id": "ALL.total_kg", "kind": "geometry", "expected": contract["total_kg"]})
    items.append({"id": "ALL.cutlist_total_kg", "kind": "geometry", "expected": contract["total_kg"]})
    items.append({"id": "artifact.report.json", "kind": "deliverable", "expected": True})
    return {"items": items, "item_count": len(items), "plate_count": len(contract["plates"]),
            "contract_sha256": _sha_bytes(_json_bytes(contract))}


# ---------------------------------------------------------------- 角色 2：几何
def _role_geometry(out_dir, spec, step_path=None, timeout=120):
    """独立子进程重开 DXF 实测（contract_verify），有 STEP 再加实体数值门。"""
    t0 = time.time()
    issues = []
    r = cv.verify_dir(out_dir, spec=spec, timeout=timeout)
    checks = r.get("checks") or []
    if not r.get("ok"):
        if checks:
            for c in checks:
                if not c["ok"]:
                    issues.append({"id": c["id"], "source": "geometry",
                                   "detail": "期望 %s，实测 %s" % (c["expected"], c["actual"])})
        else:
            issues.append({"id": "geometry.measure", "source": "geometry",
                           "detail": r.get("detail") or r.get("code") or "契约量测失败"})
    solid = None
    if step_path:
        solid = sm.check(step_path)
        if not solid.get("ok"):
            if solid.get("checks"):
                for c in solid["checks"]:
                    if not c["ok"]:
                        issues.append({"id": "STEP.%s" % c["name"], "source": "geometry",
                                       "detail": "期望 %s，实测 %s" % (c["expected"], c["actual"])})
            else:
                issues.append({"id": "STEP.measure", "source": "geometry",
                               "detail": solid.get("detail") or solid.get("code")})
    return {"ok": not issues, "issues": issues, "measures_ok": len(checks) - sum(1 for c in checks if not c["ok"]),
            "measures_total": len(checks), "contract_code": r.get("code"), "contract_detail": r.get("detail"),
            "checks": [{"id": c["id"], "ok": c["ok"], "expected": c["expected"], "actual": c["actual"]} for c in checks],
            "solid_metrics": solid, "via": r.get("via"), "elapsed_s": round(time.time() - t0, 2)}


# ---------------------------------------------------------------- 角色 3：实现（产物清点）
def _role_executor(out_dir, contract):
    """清点应交付产物：存在、非空、SHA256；并核对 report.json 可解析。"""
    issues = []
    expected = ["report.json"] + ["cutlist/%s" % p["dxf"] for p in contract["plates"]]
    optional = ["cutlist/cutlist.json", "report.md"]
    artifacts = []
    for rel in expected:
        p = os.path.join(out_dir, *rel.split("/"))
        exists = os.path.isfile(p)
        size = os.path.getsize(p) if exists else 0
        artifacts.append({"rel": rel, "required": True, "exists": exists, "bytes": size,
                          "sha256": _sha_file(p) if exists else None, "ok": bool(exists and size > 0)})
        if not (exists and size > 0):
            issues.append({"id": "artifact.%s" % rel, "source": "executor",
                           "detail": "缺文件或空文件：%s" % rel})
    opt = []
    for rel in optional:
        p = os.path.join(out_dir, *rel.split("/"))
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            opt.append({"rel": rel, "bytes": os.path.getsize(p), "sha256": _sha_file(p)})
    rp = os.path.join(out_dir, "report.json")
    if os.path.isfile(rp):
        try:
            with open(rp, "r", encoding="utf-8") as f:
                json.load(f)
        except Exception as e:
            issues.append({"id": "artifact.report.json", "source": "executor",
                           "detail": "report.json 不是合法 JSON：%s" % e})
    return {"ok": not issues, "issues": issues, "artifacts": artifacts, "optional_present": opt,
            "artifact_count": len(artifacts)}


# ---------------------------------------------------------------- 角色 4：修复（问题单 + 修复历史）
def _collect_issues(out_dir, spec, contract, step_path=None, timeout=120):
    g = _role_geometry(out_dir, spec, step_path=step_path, timeout=timeout)
    e = _role_executor(out_dir, contract)
    seen = {}
    for it in g["issues"] + e["issues"]:
        if it["id"] not in seen:
            seen[it["id"]] = it
    return list(seen.values())


def _role_repair(out_dir, spec, contract, issues, step_path=None, repair_hook=None,
                 max_rounds=DEFAULT_MAX_ROUNDS, timeout=120):
    """修复角色：把问题列成单子，逐轮尝试修复并复测；每轮都进修复历史。"""
    initial = [it["id"] for it in issues]
    remaining = [dict(it) for it in issues]
    rounds = []
    if not remaining:
        return {"ok": True, "rounds": [], "initial_issues": [], "remaining_issues": [], "resolved": True,
                "note": "无问题，无需修复"}
    if max_rounds <= 0:
        return {"ok": False, "rounds": [], "initial_issues": initial,
                "remaining_issues": initial, "resolved": False,
                "note": "max_rounds=0：只记录问题单，不尝试修复"}
    for rnd in range(1, max_rounds + 1):
        if not remaining:
            break
        entry = {"round": rnd, "at": _now(), "issues_before": [it["id"] for it in remaining], "actions": []}
        if repair_hook is None:
            for it in remaining:
                entry["actions"].append({"issue": it["id"], "action": "none", "ok": False, "detail": _hint(it["id"])})
            entry["issues_after"] = [it["id"] for it in remaining]
            entry["resolved"] = False
            entry["note"] = "未提供修复钩子：只记录问题单与修复建议，不改产物"
            rounds.append(entry)
            break
        try:
            acts = repair_hook(rnd, [dict(it) for it in remaining], out_dir) or []
        except Exception as e:  # 修复钩子自己崩了也要留痕
            acts = [{"issue": "*", "action": "hook_error", "ok": False, "detail": repr(e)}]
        entry["actions"] = [dict(a) for a in acts if isinstance(a, dict)]
        remaining = _collect_issues(out_dir, spec, contract, step_path=step_path, timeout=timeout)
        entry["issues_after"] = [it["id"] for it in remaining]
        entry["resolved"] = not remaining
        rounds.append(entry)
    return {"ok": not remaining, "rounds": rounds, "initial_issues": initial,
            "remaining_issues": [it["id"] for it in remaining], "resolved": not remaining,
            "note": "已解决" if not remaining else "仍有 %d 项未解决" % len(remaining)}


# ---------------------------------------------------------------- 角色 5：独立评判者
def _role_judge(out_dir, spec, step_path=None, timeout=120):
    """独立评判者：只吃 (out_dir, spec, step_path)，不接收任何其它角色的结论；
    自己重新起子进程重测 DXF、重算产物指纹，独立给 verdict。"""
    t0 = time.time()
    issues = []
    contract = cv.contract_from_spec(spec)
    if not contract.get("ok"):
        return {"independent": True, "received_only": ["out_dir", "spec", "step_path"],
                "verdict": "reject", "issues": [{"id": "judge.contract", "detail": contract.get("detail") or "设计单契约不完整"}],
                "basis": {}, "elapsed_s": round(time.time() - t0, 2)}
    r = cv.verify_dir(out_dir, spec=spec, timeout=timeout)
    checks = r.get("checks") or []
    if not r.get("ok"):
        if checks:
            for c in checks:
                if not c["ok"]:
                    issues.append({"id": c["id"], "detail": "期望 %s，实测 %s" % (c["expected"], c["actual"])})
        else:
            issues.append({"id": "judge.measure", "detail": r.get("detail") or r.get("code")})
    # 独立复算产物指纹（不信任 executor 的清单）
    fp = {}
    for rel in ["report.json"] + ["cutlist/%s" % p["dxf"] for p in contract["plates"]]:
        p = os.path.join(out_dir, *rel.split("/"))
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            issues.append({"id": "artifact.%s" % rel, "detail": "评判者复核：缺文件或空文件"})
            fp[rel] = None
        else:
            fp[rel] = {"bytes": os.path.getsize(p), "sha256": _sha_file(p)}
    solid = None
    if step_path:
        solid = sm.check(step_path)
        if not solid.get("ok"):
            if solid.get("checks"):
                for c in solid["checks"]:
                    if not c["ok"]:
                        issues.append({"id": "STEP.%s" % c["name"], "detail": "期望 %s，实测 %s" % (c["expected"], c["actual"])})
            else:
                issues.append({"id": "STEP.measure", "detail": solid.get("detail") or solid.get("code")})
    # 去重
    seen = {}
    for it in issues:
        seen.setdefault(it["id"], it)
    issues = list(seen.values())
    verdict = "pass" if not issues else "reject"
    return {"independent": True, "received_only": ["out_dir", "spec", "step_path"],
            "note": "独立评判者：不复用几何/实现角色的测量结果，自己重新起子进程重测并重算产物指纹",
            "verdict": verdict, "issues": issues, "artifact_fingerprints": fp,
            "basis": {"contract": {"ok": r.get("ok"), "passed": r.get("passed"), "total": len(checks), "code": r.get("code")},
                      "solid_metrics": ({"ok": solid.get("ok"), "failed": solid.get("failed")} if solid else None),
                      "via": r.get("via")},
            "elapsed_s": round(time.time() - t0, 2)}


# ---------------------------------------------------------------- 编排
def review(out_dir, spec=None, step_path=None, repair_hook=None, max_rounds=DEFAULT_MAX_ROUNDS, timeout=120):
    """跑完整五角色评审链：规划 → 几何 → 实现 → 修复 → 独立评判；中间产物与修复历史落盘可审计。"""
    t0 = time.time()
    if not out_dir or not os.path.isdir(out_dir):
        return {"ok": False, "status": "needs_input", "code": "NO_OUTPUT_DIR", "verdict": None,
                "detail": "输出目录不存在：%s" % out_dir}
    if not isinstance(max_rounds, int) or isinstance(max_rounds, bool) or max_rounds < 0 or max_rounds > MAX_REPAIR_ROUNDS:
        return {"ok": False, "status": "needs_input", "code": "BAD_ROUNDS", "verdict": None,
                "detail": "max_rounds 须为 0~%d 的整数" % MAX_REPAIR_ROUNDS}
    if spec is None:
        rp = os.path.join(out_dir, "report.json")
        if not os.path.isfile(rp):
            return {"ok": False, "status": "needs_input", "code": "NO_SPEC", "verdict": None,
                    "detail": "未给设计单且目录里没有 report.json：%s" % out_dir}
        try:
            with open(rp, "r", encoding="utf-8") as f:
                spec = json.load(f).get("spec")
        except Exception as e:
            return {"ok": False, "status": "needs_input", "code": "NO_SPEC", "verdict": None,
                    "detail": "report.json 读取失败：%s" % e}
    contract = cv.contract_from_spec(spec)
    if not contract.get("ok"):
        return {"ok": False, "status": "needs_input", "code": "CONTRACT_INCOMPLETE", "verdict": None,
                "detail": contract.get("detail") or "设计单缺少契约所需字段"}
    out_dir = os.path.abspath(out_dir)
    audit_dir = os.path.join(out_dir, AUDIT_DIRNAME)
    os.makedirs(audit_dir, exist_ok=True)
    spec_sha = _sha_bytes(_json_bytes(spec))
    artifacts = []
    roles = []

    def record(role, actor, payload, elapsed):
        payload = dict(payload)
        payload.update({"role": role, "actor": actor, "at": _now(), "elapsed_s": round(elapsed, 2),
                        "inputs_sha256": {"spec": spec_sha},
                        "step_path": os.path.abspath(step_path) if step_path else None})
        m = _write_json(audit_dir, ROLE_FILES[role], payload)
        artifacts.append(m)
        roles.append({"role": role, "actor": actor, "ok": bool(payload.get("ok", payload.get("verdict") == "pass")),
                      "file": m["file"], "sha256": m["sha256"], "elapsed_s": payload["elapsed_s"]})

    # 1) 规划
    t = time.time()
    plan = _role_planner(contract)
    plan.update({"ok": True})
    record("planner", "planner/rule-based", plan, time.time() - t)

    # 2) 几何
    t = time.time()
    geo = _role_geometry(out_dir, spec, step_path=step_path, timeout=timeout)
    record("geometry", "geometry/contract_verify+solid_metrics", geo, time.time() - t)

    # 3) 实现（产物清点）
    t = time.time()
    exe = _role_executor(out_dir, contract)
    exe.update({"ok": exe["ok"]})
    record("executor", "executor/artifact-inventory", exe, time.time() - t)

    # 4) 修复：问题单来自几何 + 实现；每轮尝试都写历史
    t = time.time()
    issues0 = []
    seen = set()
    for it in geo["issues"] + exe["issues"]:
        if it["id"] not in seen:
            seen.add(it["id"])
            issues0.append(it)
    rep = _role_repair(out_dir, spec, contract, issues0, step_path=step_path, repair_hook=repair_hook,
                       max_rounds=max_rounds, timeout=timeout)
    record("repairer", "repairer/bounded-loop", rep, time.time() - t)

    # 5) 独立评判者：只有 (out_dir, spec, step_path)，不吃前面任何角色的输出
    t = time.time()
    judge = _role_judge(out_dir, spec, step_path=step_path, timeout=timeout)
    judge["ok"] = judge["verdict"] == "pass"
    record("judge", "judge/independent", judge, time.time() - t)

    # 结论：评判者为准；同时记录与前面角色的分歧（可审计）
    producers_ok = bool(geo["ok"] and exe["ok"])
    judge_ok = judge["verdict"] == "pass"
    disagreements = []
    if producers_ok and not judge_ok:
        disagreements.append({"type": "producers_pass_judge_reject",
                              "detail": "几何/实现角色认为通过，但独立评判者驳回：%s" % "、".join(i["id"] for i in judge["issues"])[:240]})
    if (not producers_ok) and judge_ok:
        disagreements.append({"type": "producers_issue_judge_pass",
                              "detail": "几何/实现角色报了问题，但独立评判者复核通过（问题可能已在修复轮解决或属误报）"})
    remaining = rep["remaining_issues"]
    if judge_ok and remaining:
        disagreements.append({"type": "open_issues_but_judge_pass",
                              "detail": "修复历史仍有未解决项：%s" % "、".join(remaining)[:240]})
    final_ok = judge_ok and not remaining
    verdict = "pass" if final_ok else "reject"
    if final_ok:
        status, code = "ok", None
        failed = []
    elif judge_ok and remaining:
        status, code, failed = "failed", "AUDIT_UNRESOLVED", list(remaining)
    else:
        status, code = "failed", "JUDGE_REJECTED"
        failed = [i["id"] for i in judge["issues"]]

    manifest = {m["file"]: {"bytes": m["bytes"], "sha256": m["sha256"]} for m in artifacts}
    rounds_used = len(rep.get("rounds") or [])
    result = {
        "ok": final_ok, "status": status, "verdict": verdict, "code": code, "failed": failed,
        "out_dir": out_dir, "audit_dir": audit_dir,
        "roles": roles, "role_ok": {"planner": True, "geometry": geo["ok"], "executor": exe["ok"],
                                     "repairer": rep["ok"], "judge": judge_ok},
        "measures": {"geometry_passed": geo["measures_ok"], "geometry_total": geo["measures_total"]},
        "issues": {"initial": [i["id"] for i in issues0], "remaining": remaining},
        "repair": {"rounds_used": rounds_used, "resolved": rep["resolved"],
                   "initial_count": len(rep.get("initial_issues") or []), "remaining_count": len(remaining)},
        "disagreements": disagreements,
        "judge": {"verdict": judge["verdict"], "independent": True, "issues": [i["id"] for i in judge["issues"]],
                  "basis": judge.get("basis")},
        "audit_manifest": manifest,
        "elapsed_s": round(time.time() - t0, 2),
    }
    # 审计报告（人读，Markdown）
    md = render_report(result, plan, geo, exe, rep, judge)
    raw_md = md.encode("utf-8")
    with open(os.path.join(audit_dir, REPORT_FILE), "wb") as f:
        f.write(raw_md)
    manifest[REPORT_FILE] = {"bytes": len(raw_md), "sha256": _sha_bytes(raw_md)}
    result["audit_manifest"] = manifest
    result["audit_files"] = [REPORT_FILE] + [m["file"] for m in artifacts]
    with open(os.path.join(audit_dir, SUMMARY_FILE), "wb") as f:
        f.write(_json_bytes(result))
    result["summary"] = "五角色评审：%s（verdict=%s；初始问题 %d，修复 %d 轮，剩余 %d；分歧 %d）" % (
        "通过" if final_ok else "驳回", verdict, len(issues0), rounds_used, len(remaining), len(disagreements))
    return result


def render_report(result, plan, geo, exe, rep, judge):
    L = ["# 五角色评审审计报告", "",
         "- 输出目录：`%s`" % result["out_dir"],
         "- 结论：**%s**（verdict=%s，status=%s，code=%s）" % (
             "通过" if result["ok"] else "驳回", result["verdict"], result["status"], result["code"]),
         "- 时间：%s；耗时 %.2f s" % (_now(), result["elapsed_s"]), "",
         "## 角色结论", "",
         "| 角色 | 中间产物 | 结果 | 用时 s |", "|---|---|---|---|"]
    for r in result["roles"]:
        L.append("| %s | `%s` | %s | %s |" % (r["role"], r["file"], "ok" if r["ok"] else "有异议", r["elapsed_s"]))
    L += ["", "## 1) 规划 planner（%d 项验收点）" % plan["item_count"],
          "- 契约指纹：`%s`" % plan["contract_sha256"][:16], ""]
    L += ["## 2) 几何 geometry（契约量测 %d/%d 项通过%s）" % (
        geo["measures_ok"], geo["measures_total"],
        "；含 STEP 实体数值门" if geo.get("solid_metrics") else ""), ""]
    for it in geo["issues"]:
        L.append("- 问题 `%s`：%s" % (it["id"], it["detail"]))
    L += ["", "## 3) 实现 executor（应交付 %d 件）" % exe["artifact_count"], "",
          "| 产物 | 字节 | SHA256 | 存在 |", "|---|---|---|---|"]
    for a in exe["artifacts"]:
        L.append("| `%s` | %s | `%s` | %s |" % (a["rel"], a["bytes"], (a["sha256"] or "")[:16], "是" if a["ok"] else "否"))
    L += ["", "## 4) 修复 repairer（初始问题 %d，剩余 %d）" % (len(rep.get("initial_issues") or []), len(rep.get("remaining_issues") or [])), ""]
    if not rep.get("rounds"):
        L.append("- 无修复轮次：%s" % (rep.get("note") or ""))
    for rd in rep.get("rounds") or []:
        L.append("- 第 %d 轮：修前 %s → 修后 %s" % (rd["round"], "、".join(rd["issues_before"]) or "无", "、".join(rd["issues_after"]) or "无"))
        for a in rd.get("actions") or []:
            L.append("  - 动作 `%s`（%s）：%s %s" % (a.get("action"), a.get("issue"), "成功" if a.get("ok") else "未成功", a.get("detail") or ""))
    L += ["", "## 5) 独立评判者 judge（verdict=%s，独立=%s）" % (judge["verdict"], judge.get("independent")), ""]
    for it in judge.get("issues") or []:
        L.append("- 驳回项 `%s`：%s" % (it["id"], it.get("detail")))
    if not judge.get("issues"):
        L.append("- 独立重测与重算指纹全部一致，无驳回项")
    L += ["", "## 分歧（以评判者为准）", ""]
    if result["disagreements"]:
        for d in result["disagreements"]:
            L.append("- `%s`：%s" % (d["type"], d["detail"]))
    else:
        L.append("- 无")
    L += ["", "## 审计文件指纹（SHA256）", "", "| 文件 | 字节 | SHA256 |", "|---|---|---|"]
    for fn, meta in result["audit_manifest"].items():
        L.append("| `%s` | %s | `%s` |" % (fn, meta["bytes"], meta["sha256"]))
    L.append("")
    return "\n".join(L)


def render_text(r):
    if r.get("verdict") is None:
        return "五角色评审未执行（%s / %s）：%s" % (r.get("status"), r.get("code"), r.get("detail") or "")
    lines = [r.get("summary") or "", "- 输出目录：%s" % r.get("out_dir"),
             "- 角色：%s" % "、".join("%s=%s" % (k, "ok" if v else "有异议") for k, v in (r.get("role_ok") or {}).items()),
             "- 契约量测：%s/%s 项通过；修复：初始 %s 项，%s 轮，剩余 %s 项" % (
                 (r.get("measures") or {}).get("geometry_passed"), (r.get("measures") or {}).get("geometry_total"),
                 (r.get("issues") or {}).get("initial") and len(r["issues"]["initial"]) or 0,
                 (r.get("repair") or {}).get("rounds_used"), (r.get("repair") or {}).get("remaining_count"))]
    if r.get("disagreements"):
        for d in r["disagreements"]:
            lines.append("- 分歧 %s：%s" % (d["type"], d["detail"]))
    if r.get("failed"):
        lines.append("- 未通过项：%s" % "、".join(r["failed"][:12]))
    if r.get("audit_dir"):
        lines.append("- 审计目录：%s（%d 个文件，附 SHA256 清单）" % (r["audit_dir"], len(r.get("audit_files") or [])))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="五角色评审链（规划/几何/实现/修复/独立评判，可审计中间产物+修复历史）")
    ap.add_argument("out_dir", help="流水线输出目录（含 cutlist/ 与 report.json）")
    ap.add_argument("--spec", default="", help="设计单 JSON（不给则读 out_dir/report.json 里的 spec）")
    ap.add_argument("--step", default="", help="可选：实体 STEP，几何角色加实体数值门")
    ap.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS, help="最多修复轮次 0~%d，默认 %d" % (MAX_REPAIR_ROUNDS, DEFAULT_MAX_ROUNDS))
    ap.add_argument("--json", action="store_true", help="输出完整 JSON（不含 text）")
    a = ap.parse_args(argv)
    spec = None
    if a.spec:
        with open(a.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
    r = review(a.out_dir, spec=spec, step_path=a.step or None, max_rounds=a.max_rounds)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    else:
        print(render_text(r))
        rep = os.path.join(r.get("audit_dir") or "", REPORT_FILE)
        if r.get("audit_dir") and os.path.isfile(rep):
            print("审计报告：%s" % rep)
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
