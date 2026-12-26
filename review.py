# -*- coding: utf-8 -*-
"""T4 复盘沉淀：logs/apply.log 错因统计周表 + 改前/改后命中率对比 + 迭代建议。

原则：
- 只读 apply.log，绝不编造真实执行数据；日志为空时如实标注「暂无真实数据」。
- 命中率对比用真实存档的「改前」规则（T0 前备份）与当前规则，在同一组确定性测试输入上计算。
- 迭代规则/L1 模板遵循「只增不改、向后兼容」。
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import risk as risk_mod  # noqa: E402  V3.1 统一状态词表 + 0–100 风险分（与 dfm/runner 同一套权重）
PROJECT = os.path.dirname(ROOT)          # .../2026-12-23/project
DELIVER_ROOT = os.path.dirname(PROJECT)  # .../2026-12-23
APPLY_LOG = os.path.join(ROOT, "logs", "apply.log")
RULES_PATH = os.path.join(ROOT, "rules", "sop_rules.json")
BEFORE_RULES = os.path.join(
    DELIVER_ROOT, "backup", "20261223_T0前", "project", "solidworks-copilot",
    "rules", "sop_rules.json")
L1_TEMPLATE = os.path.join(PROJECT, "SolidWorks-L1建议卡模板.md")


def _load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def _iso_week(ts):
    """从 ISO 时间串取 ISO 周键，如 2026-W52；取不到返回 None。"""
    try:
        d = datetime.date.fromisoformat(str(ts)[:10])
        y, w, _ = d.isocalendar()
        return "%04d-W%02d" % (y, w)
    except Exception:
        return None


def classify_cause(rec):
    """把一条 apply.log 记录归到错因类别，返回 (类别, 关联规则/门禁)。"""
    result = rec.get("result") or {}
    action = rec.get("action") or {}
    if result.get("ok") is True:
        return ("成功", action.get("type", ""))
    msg = str(result.get("msg") or "")
    if "confirm" in msg or "确认" in msg:
        return ("未确认（L3 门禁）", "L3")
    if any(k in msg for k in ("白名单", "不允许", "不支持", "禁止")):
        return ("越权动作（白名单外）", "安全红线")
    if any(k in msg for k in ("缺少", "name", "new_name", "参数")):
        return ("参数缺失", "L3")
    if any(k in msg for k in ("未连接", "连接", "SolidWorks")):
        return ("未连接 SolidWorks", "T0/T5")
    if "action" in msg:
        return ("请求格式错误", "L3")
    return ("执行失败", "T0")


def weekly_stats(log_path=None, week=None):
    """统计 apply.log 的周错因表。week=None 取日志中最新一周；week='ALL' 汇总全部。"""
    path = log_path or APPLY_LOG
    recs = []
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except Exception:
                    continue
    weeks = sorted(set(w for r in recs if (w := _iso_week(r.get("time")))))
    if not weeks:
        rk = risk_mod.score()
        rk["status"] = "needs_input"   # 无真实数据 = 缺信息，不等于「复盘通过」
        return {"week": week or "无数据", "total": 0, "ok": 0, "fail": 0,
                "ok_rate": 0.0, "by_cause": {}, "by_action": {}, "by_day": {},
                "weeks_available": [], "has_data": False,
                "status": "needs_input", "risk": rk,
                "note": "logs/apply.log 暂无真实记录；周表留空，不编造数据。"}
    target = week if week else weeks[-1]
    sel = recs if target == "ALL" else [r for r in recs if _iso_week(r.get("time")) == target]
    by_cause, by_action, by_day = {}, {}, {}
    ok_n = fail_n = 0
    for r in sel:
        cause, rule = classify_cause(r)
        atype = (r.get("action") or {}).get("type") or "unknown"
        day = str(r.get("time") or "")[:10] or "未知日期"
        if cause == "成功":
            ok_n += 1
        else:
            fail_n += 1
        c = by_cause.setdefault(cause, {"count": 0, "rules": []})
        c["count"] += 1
        if rule and rule not in c["rules"]:
            c["rules"].append(rule)
        by_action[atype] = by_action.get(atype, 0) + 1
        d = by_day.setdefault(day, {"ok": 0, "fail": 0})
        d["ok" if cause == "成功" else "fail"] += 1
    total = len(sel)
    top = sorted([(k, v["count"]) for k, v in by_cause.items() if k != "成功"],
                 key=lambda x: -x[1])
    # V3.1 统一状态词表 + 风险分：失败记录按错因计警示（每类 +2 分，最多 10 类）；无失败=ok
    warns = ["采纳失败/拒绝 %d 次（%s）" % (n, k) for k, n in top[:10]]
    rk = risk_mod.score(warnings=warns)
    return {
        "week": target, "weeks_available": weeks, "has_data": True,
        "total": total, "ok": ok_n, "fail": fail_n,
        "ok_rate": round(ok_n / total, 4) if total else 0.0,
        "by_cause": by_cause, "by_action": by_action, "by_day": by_day,
        "top_causes": [{"cause": k, "count": n} for k, n in top],
        "status": rk["status"], "risk": rk,
        "note": "来源：logs/apply.log（真实采纳/拒绝审计，只读统计）。",
    }


# ---------- 改前/改后命中率对比（确定性测试输入） ----------

# 1) 草图约束状态映射：raw → 实测期望（T0 实机校准结论）
STATUS_CASES = [("1", "unknown"), ("2", "under"), ("3", "fully"), ("4", "over"), ("5", "unknown")]
# 2) L1 §6 十条报错速查：关键词 → 应命中条目
ERROR_CASES = [
    ("欠定义", "E-01"), ("过定义", "E-02"), ("重建", "E-03"), ("拉伸", "E-04"),
    ("孔向导", "E-05"), ("螺纹", "E-06"), ("装配过定义", "E-07"), ("自由度", "E-08"),
    ("投影", "E-09"), ("忽大忽小", "E-10"),
]
# 3) GB 孔规格推荐：规格 → 应给出推荐
GB_CASES = ["M6", "M8", "M10"]


def _eval_rules(doc):
    """在同一组测试输入上评估一份规则文档的命中数，返回分项与合计。"""
    status_map = (doc.get("constrained_status") or {}).get("map") or {}
    s_hit = sum(1 for raw, exp in STATUS_CASES if status_map.get(raw) == exp)
    eq = doc.get("error_quick") or []
    eq_ids = {e.get("id") for e in eq}
    e_hit = sum(1 for kw, eid in ERROR_CASES if eid in eq_ids and any(
        e.get("keyword") == kw for e in eq if e.get("id") == eid))
    common = (doc.get("gb_hole_recommend") or {}).get("common") or {}
    g_hit = sum(1 for spec in GB_CASES if spec in common and common[spec].get("tap_drill_mm") is not None)
    groups = {
        "约束状态映射": {"hit": s_hit, "total": len(STATUS_CASES)},
        "报错速查十条": {"hit": e_hit, "total": len(ERROR_CASES)},
        "GB 孔规格推荐": {"hit": g_hit, "total": len(GB_CASES)},
    }
    hit = s_hit + e_hit + g_hit
    total = len(STATUS_CASES) + len(ERROR_CASES) + len(GB_CASES)
    return {"groups": groups, "hit": hit, "total": total,
            "rate": round(hit / total, 4) if total else 0.0}


def hit_rate_compare(before_path=None, after_path=None):
    """对比改前（T0 前规则）与改后（当前规则）的命中率。"""
    before_doc = _load_json(before_path or BEFORE_RULES, {})
    after_doc = _load_json(after_path or RULES_PATH, {})
    b = _eval_rules(before_doc)
    a = _eval_rules(after_doc)
    # V3.1 统一状态词表 + 风险分：改后命中率倒退或仍有未命中 → 警示 → needs_input；全命中=ok
    warns = []
    if a["rate"] < b["rate"]:
        warns.append("改后规则命中率低于改前 %.1f 个百分点" % ((b["rate"] - a["rate"]) * 100))
    if a["hit"] < a["total"]:
        warns.append("改后规则仍有 %d/%d 项未命中" % (a["total"] - a["hit"], a["total"]))
    rk = risk_mod.score(warnings=warns)
    return {
        "before_source": os.path.relpath(before_path or BEFORE_RULES, PROJECT).replace("\\", "/"),
        "after_source": os.path.relpath(after_path or RULES_PATH, PROJECT).replace("\\", "/"),
        "before": b, "after": a,
        "delta_rate": round(a["rate"] - b["rate"], 4),
        "delta_hit": a["hit"] - b["hit"],
        "status": rk["status"], "risk": rk,
        "note": "同一组确定性测试输入（5 约束状态 + 10 报错症状 + 3 GB 孔规格 = 18 项）；改前为 T0 前存档规则，改后为当前生效规则。",
    }


def render_weekly_md(st):
    lines = ["# apply.log 错因统计周表（%s）" % st["week"], ""]
    lines.append("> %s" % st.get("note", ""))
    lines.append("")
    if not st.get("has_data"):
        lines += ["本周暂无真实采纳/拒绝记录，统计留空。", "",
                  "交付状态：%s（无真实数据，不编造复盘结论）" % st.get("status", "needs_input"), ""]
        return "\n".join(lines)
    lines += [
        "- 记录总数：%d（成功 %d / 失败 %d，成功率 %.1f%%）" % (
            st["total"], st["ok"], st["fail"], st["ok_rate"] * 100),
        "- 可用周：%s" % ", ".join(st.get("weeks_available", [])),
        "", "## 错因分布", "",
        "| 错因类别 | 次数 | 关联规则/门禁 |", "|---|---:|---|",
    ]
    for k, v in sorted(st["by_cause"].items(), key=lambda x: -x[1]["count"]):
        lines.append("| %s | %d | %s |" % (k, v["count"], "/".join(v.get("rules") or [])))
    lines += ["", "## 动作分布", "", "| 动作 | 次数 |", "|---|---:|"]
    for k, n in sorted(st["by_action"].items(), key=lambda x: -x[1]):
        lines.append("| %s | %d |" % (k, n))
    lines += ["", "## 迭代建议", ""]
    if st["top_causes"]:
        for c in st["top_causes"][:3]:
            lines.append("- 高频错因「%s」%d 次：优先在 L1 §6 / 建议卡「一个坑」补对应提示。" % (
                c["cause"], c["count"]))
    else:
        lines.append("- 暂无失败错因，保持现有白名单与门禁。")
    rk = st.get("risk")
    if rk:
        lines += ["", "---", "交付状态：%s　|　风险分：%d/100（%s）" % (
            st.get("status", rk.get("status", "-")), rk.get("score", 0),
            risk_mod.LEVEL_CN.get(rk.get("level"), rk.get("level") or "-"))]
    lines.append("")
    return "\n".join(lines)


def render_compare_md(cmp):
    lines = ["# 改前 / 改后规则命中率对比", "", "> %s" % cmp["note"], "",
             "- 改前：`%s` → **%d/%d（%.1f%%）**" % (
                 cmp["before_source"], cmp["before"]["hit"], cmp["before"]["total"], cmp["before"]["rate"] * 100),
             "- 改后：`%s` → **%d/%d（%.1f%%）**" % (
                 cmp["after_source"], cmp["after"]["hit"], cmp["after"]["total"], cmp["after"]["rate"] * 100),
             "- 提升：**+%d 项（+%.1f 个百分点）**" % (cmp["delta_hit"], cmp["delta_rate"] * 100),
             "", "| 测试组 | 改前 | 改后 |", "|---|---:|---:|"]
    for k, g in cmp["after"]["groups"].items():
        bg = cmp["before"]["groups"].get(k, {"hit": 0, "total": g["total"]})
        lines.append("| %s | %d/%d | %d/%d |" % (k, bg["hit"], bg["total"], g["hit"], g["total"]))
    rk = cmp.get("risk")
    if rk:
        lines += ["", "---", "交付状态：%s　|　风险分：%d/100（%s）" % (
            cmp.get("status", rk.get("status", "-")), rk.get("score", 0),
            risk_mod.LEVEL_CN.get(rk.get("level"), rk.get("level") or "-"))]
    lines.append("")
    return "\n".join(lines)


def _combine(st, cmp):
    """把周表与命中率对比的 status/risk 合并成复盘总状态（任一 failed→failed；任一 needs_input→needs_input）。"""
    factors = []
    for name, x in (("weekly", st), ("compare", cmp)):
        for f in ((x.get("risk") or {}).get("factors") or []):
            factors.append(dict(f, source=name))
    score_total = min(100, sum(f["points"] for f in factors))
    blocking = any(f["code"] in risk_mod.BLOCKING for f in factors)
    statuses = [st.get("status"), cmp.get("status")]
    if blocking or "failed" in statuses:
        status = "failed"
    elif "needs_input" in statuses:
        status = "needs_input"
    else:
        status = "ok"
    return {"score": score_total, "level": risk_mod.level_of(score_total), "status": status,
            "blocking": blocking, "factors": factors, "max": 100}


def build_report(out_dir=None, log_path=None, week=None):
    """产出周表与命中率对比（json + md）+ review_status.json，返回汇总对象（含 status/risk）。"""
    out = out_dir or os.path.join(DELIVER_ROOT, "review")
    os.makedirs(out, exist_ok=True)
    st = weekly_stats(log_path=log_path, week=week)
    cmp = hit_rate_compare()
    rk = _combine(st, cmp)
    with open(os.path.join(out, "weekly_report.json"), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "weekly_report.md"), "w", encoding="utf-8") as f:
        f.write(render_weekly_md(st))
    with open(os.path.join(out, "hit_rate_compare.json"), "w", encoding="utf-8") as f:
        json.dump(cmp, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "hit_rate_compare.md"), "w", encoding="utf-8") as f:
        f.write(render_compare_md(cmp))
    with open(os.path.join(out, "review_status.json"), "w", encoding="utf-8") as f:
        json.dump({"status": rk["status"], "risk": rk,
                   "weekly_status": st.get("status"), "compare_status": cmp.get("status"),
                   "note": "V3.1 统一状态词表（ok/needs_input/failed）+ 0–100 风险分；只读 apply.log 与存档规则，不改任何数据。"},
                  f, ensure_ascii=False, indent=2)
    return {"weekly": st, "compare": cmp, "out_dir": out, "status": rk["status"], "risk": rk}


def api_summary(log_path=None):
    """供 /api/review 返回：周表 + 改前改后命中率对比 + 统一 status/risk（只读）。"""
    st = weekly_stats(log_path=log_path)
    cmp = hit_rate_compare()
    rk = _combine(st, cmp)
    return {"weekly": st, "compare": cmp, "status": rk["status"], "risk": rk}


if __name__ == "__main__":
    import sys
    out = None
    log = None
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    if "--log" in sys.argv:
        log = sys.argv[sys.argv.index("--log") + 1]
    rep = build_report(out_dir=out, log_path=log)
    print(rep["weekly"]["week"], "total=", rep["weekly"]["total"], "has_data=", rep["weekly"]["has_data"])
    print("命中率 改前 %.1f%% → 改后 %.1f%%（+%d 项）" % (
        rep["compare"]["before"]["rate"] * 100, rep["compare"]["after"]["rate"] * 100,
        rep["compare"]["delta_hit"]))
    print("OUT=", rep["out_dir"])
