# -*- coding: utf-8 -*-
"""T3 陪练引擎：CSWA/CSWP 考点 + 轴/板/支架/箱体题库，出题 → 画 → 按评分点批改。

纯标准库、离线可跑，不依赖 SolidWorks / 大模型。
批改只对照 bank.json 的评分点（rubric）逐条判定，结果与评分点一一对应；
涉及 GB 标准数值的题面只作题目设定值，提示须回标准原文复核（L1 硬性约束第 3 条）。
"""
import datetime
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(ROOT)
BANK_PATH = os.path.join(ROOT, "bank.json")
RULES_PATH = os.path.join(PROJECT_DIR, "rules", "sop_rules.json")
DEFAULT_HISTORY = os.path.join(PROJECT_DIR, "logs", "drill_attempts.jsonl")


def _history_path(path=None):
    """真实错题历史路径：参数 > 环境变量 SW_DRILL_HISTORY > logs/drill_attempts.jsonl。"""
    return path or os.environ.get("SW_DRILL_HISTORY") or DEFAULT_HISTORY


def rule_catalog():
    """SOP 规则号目录：{id: {id, title, stage}}，来自 rules/sop_rules.json（单一事实源）。"""
    try:
        with open(RULES_PATH, "r", encoding="utf-8") as f:
            rules = (json.load(f) or {}).get("rules") or {}
    except Exception:
        rules = {}
    out = {}
    for rid, v in rules.items():
        v = v if isinstance(v, dict) else {}
        out[rid] = {"id": rid, "title": v.get("title", ""), "stage": v.get("stage", "")}
    return out


def split_rules(rule):
    return [x.strip() for x in str(rule or "").split("/") if x.strip()]


def explain_rules(rule_ids):
    """把规则号翻译成 {id, title, stage, known}，未知规则号如实标 known=False。"""
    cat = rule_catalog()
    out = []
    for rid in rule_ids:
        c = cat.get(rid)
        out.append({"id": rid, "title": (c or {}).get("title", ""),
                    "stage": (c or {}).get("stage", ""), "known": c is not None})
    return out


def _bank():
    with open(BANK_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _drills():
    return _bank().get("drills", [])


def list_drills(cert=None, category=None):
    """返回题库目录（可做 cert / category 过滤），不含评分点机器判定细节。"""
    out = []
    for d in _drills():
        if cert and d.get("cert") != cert:
            continue
        if category and d.get("category") != category:
            continue
        out.append({
            "id": d["id"], "cert": d.get("cert"), "category": d.get("category"),
            "title": d.get("title"), "difficulty": d.get("difficulty"),
            "minutes": d.get("minutes"), "exam_points": d.get("exam_points", []),
            "rubric_count": len(d.get("rubric", [])),
        })
    return out


def get_drill(drill_id):
    """返回完整题目（含题面 spec / 考点 / 评分点）；未找到返回 None。"""
    for d in _drills():
        if d.get("id") == drill_id:
            return json.loads(json.dumps(d, ensure_ascii=False))
    return None


def issue(drill_id=None, cert=None, category=None):
    """出题：返回学员可见的题目卡（含评分点 label/weight/rule，不含机器 check 期望值，避免泄答案）。"""
    doc = _bank()
    selected = None
    if drill_id:
        selected = get_drill(drill_id)
    else:
        pool = [d for d in doc.get("drills", [])
                if (not cert or d.get("cert") == cert) and (not category or d.get("category") == category)]
        if pool:
            selected = pool[0]
    if selected is None:
        return None
    return {
        "id": selected["id"], "cert": selected.get("cert"), "category": selected.get("category"),
        "title": selected.get("title"), "difficulty": selected.get("difficulty"),
        "minutes": selected.get("minutes"), "brief": selected.get("brief"),
        "exam_points": selected.get("exam_points", []),
        "spec": selected.get("spec", {}),
        "pass_score": selected.get("pass_score", doc.get("meta", {}).get("default_pass_score", 70)),
        "rubric": [{"id": r["id"], "label": r["label"], "weight": r["weight"], "rule": r.get("rule", "")}
                   for r in selected.get("rubric", [])],
        "note": doc.get("meta", {}).get("note", ""),
    }


def normalize_submission(sub):
    """把学员自报答案或真机 /api/state 快照归一为批改输入。

    支持：
      - 学员自报：{dims:{}, sketch_status, features:[str], holes:{spec,count}, material, mass_kg, answers:{}}
      - 真机 state：{doc, active_sketch:{status}, features:[{name,type}], mass:{mass_kg}, ...}
    不臆造未提供的字段，缺的留空并在结果里标「未作答」。
    """
    s = sub if isinstance(sub, dict) else {}
    out = {
        "dims": {}, "sketch_status": None, "features": [],
        "holes": {}, "material": None, "mass_kg": None, "answers": {},
    }
    dims = s.get("dims")
    if isinstance(dims, dict):
        out["dims"].update({k: v for k, v in dims.items() if v is not None})
    for k in ("sketch_status", "material", "mass_kg"):
        if s.get(k) is not None:
            out[k] = s[k]
    if isinstance(s.get("answers"), dict):
        out["answers"].update(s["answers"])

    feats = s.get("features") or []
    if isinstance(feats, list):
        for f in feats:
            if isinstance(f, str):
                out["features"].append(f.lower())
            elif isinstance(f, dict):
                for key in ("type", "name"):
                    if f.get(key):
                        out["features"].append(str(f[key]).lower())

    holes = s.get("holes")
    if isinstance(holes, dict):
        out["holes"].update(holes)
    elif isinstance(holes, list):
        # 真机 measure() 的 holes 列表
        out["holes"]["count"] = len(holes)
        specs = [str(h.get("diameter_mm") or "") for h in holes if isinstance(h, dict)]
        out["holes"]["spec_list"] = specs

    # 真机 /api/state 兼容映射
    sk = s.get("active_sketch")
    if isinstance(sk, dict) and sk.get("status"):
        out["sketch_status"] = out["sketch_status"] or sk["status"]
    mass = s.get("mass")
    if isinstance(mass, dict) and mass.get("mass_kg") is not None and out["mass_kg"] is None:
        out["mass_kg"] = mass["mass_kg"]
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _contains(got, expect):
    g = str(got or "").strip().lower()
    e = str(expect or "").strip().lower()
    return bool(g and e and (e in g or g in e))


def _check(item, sub):
    """按评分点 check 类型判定，返回 (earned_float, expected_str, got_str, detail_str)。"""
    c = item.get("check") or {}
    typ = c.get("type") or ""

    if typ == "dims":
        fields = c.get("fields") or {}
        tol = float(c.get("tol", 0.1))
        hits, total, got_parts, exp_parts = 0, len(fields), [], []
        for k, exp in fields.items():
            got = _num(sub["dims"].get(k))
            exp_parts.append("%s=%s" % (k, exp))
            if got is None:
                got_parts.append("%s=未作答" % k)
            else:
                got_parts.append("%s=%g" % (k, got))
                if abs(got - float(exp)) <= tol:
                    hits += 1
        ratio = (hits / total) if total else 0.0
        return ratio, ", ".join(exp_parts), ", ".join(got_parts), "尺寸命中 %d/%d（容差 ±%gmm）" % (hits, total, tol)

    if typ == "sketch_status":
        exp = c.get("expect", "fully")
        got = sub["sketch_status"]
        ok = (str(got).lower() == str(exp).lower())
        return (1.0 if ok else 0.0), exp, (got or "未作答"), (
            "草图状态符合" if ok else "草图须完全定义（状态栏显示「完全定义」）")

    if typ == "feature":
        any_of = [str(x).lower() for x in (c.get("any_of") or [])]
        hits = [f for f in sub["features"] if any(k in f for k in any_of)]
        ok = bool(hits)
        return (1.0 if ok else 0.0), " / ".join(any_of), (", ".join(hits[:3]) if hits else "未检出"), (
            "检出特征：" + ", ".join(hits[:3]) if ok else "特征树里未检出对应特征类型")

    if typ == "hole":
        spec = str(c.get("spec") or "")
        cnt = c.get("count")
        hs = sub["holes"]
        got_spec = hs.get("spec") or ""
        if not got_spec and hs.get("spec_list"):
            got_spec = ", ".join(x for x in hs["spec_list"] if x)
        got_cnt = hs.get("count")
        spec_ok = _contains(got_spec, spec) if spec else True
        cnt_ok = (got_cnt is not None and int(_num(got_cnt) or -1) == int(cnt)) if cnt is not None else True
        ok = spec_ok and cnt_ok
        exp_s = "%s × %s" % (cnt if cnt is not None else "?", spec)
        got_s = "%s × %s" % (got_cnt if got_cnt is not None else "未答", got_spec or "未答")
        detail = "孔的规格和数量均符合" if ok else (
            "规格/数量不符（用异型孔向导选对标准与规格，H-01/H-02）")
        return (1.0 if ok else 0.0), exp_s, got_s, detail

    if typ == "material":
        exp = str(c.get("expect") or "")
        got = str(sub["material"] or "")
        ok = _contains(got, exp)
        return (1.0 if ok else 0.0), exp, (got or "未作答"), ("材料已设置" if ok else "未设置或材料不符")

    if typ == "mass_range":
        lo, hi = float(c.get("min", 0)), float(c.get("max", 1e18))
        v = _num(sub["mass_kg"])
        ok = (v is not None and lo <= v <= hi)
        got_s = ("%.4f kg" % v) if v is not None else "未作答"
        return (1.0 if ok else 0.0), "%.3f–%.3f kg" % (lo, hi), got_s, (
            "质量在合理区间" if ok else "质量不在区间：复查尺寸/材料/是否漏切除")

    if typ == "answer":
        key = c.get("key", "")
        exp = c.get("expect")
        got = sub["answers"].get(key)
        if isinstance(exp, (int, float)) and not isinstance(exp, bool):
            v = _num(got)
            ok = (v is not None and abs(v - float(exp)) <= float(c.get("tol", 0.1)))
        else:
            ok = _contains(got, exp)
        return (1.0 if ok else 0.0), str(exp), (str(got) if got is not None else "未作答"), (
            "回答符合考点" if ok else "考点未达标")

    return 0.0, "（未知评分类型）", "—", "评分点类型无法判定，需人工复核"


def grade(drill_id, submission):
    """按评分点批改。返回每项得分与总分，items 与 rubric 一一对应。"""
    drill = get_drill(drill_id)
    if drill is None:
        return {"error": "题号不存在：%s" % drill_id}
    sub = normalize_submission(submission)
    rubric = drill.get("rubric", [])
    catalog = rule_catalog()
    items = []
    earned = 0.0
    total = 0.0
    wrong_rules = []
    by_rule = {}
    for r in rubric:
        w = float(r.get("weight", 0))
        ratio, exp_s, got_s, detail = _check(r, sub)
        score = round(w * ratio, 2)
        earned += score
        total += w
        passed = ratio >= 0.999
        rule = r.get("rule", "")
        rids = split_rules(rule)
        if not passed and rule:
            wrong_rules.extend(rids)
            # 错题 → 规则号映射：每个失分评分点挂到它引用的每条 SOP 规则上
            lost = round(w - score, 2)
            for rid in rids:
                d = by_rule.setdefault(rid, {
                    "rule": rid, "title": (catalog.get(rid) or {}).get("title", ""),
                    "stage": (catalog.get(rid) or {}).get("stage", ""),
                    "known": rid in catalog, "lost_weight": 0.0, "items": [],
                })
                d["lost_weight"] = round(d["lost_weight"] + lost, 2)
                d["items"].append({"id": r.get("id"), "label": r.get("label"), "lost": lost})
                if not d["title"] and r.get("hint"):
                    d["hint"] = r.get("hint", "")
        items.append({
            "id": r.get("id"), "label": r.get("label"), "weight": w,
            "earned": score, "passed": passed, "ratio": round(ratio, 3),
            "rule": rule,
            "rule_titles": ["%s %s" % (rid, (catalog.get(rid) or {}).get("title", "") or "（未收录规则号）")
                            for rid in rids],
            "hint": r.get("hint", ""),
            "expected": exp_s, "got": got_s, "detail": detail,
        })
    pass_score = float(drill.get("pass_score", 70))
    passed = earned >= pass_score
    uniq_rules = []
    for x in wrong_rules:
        if x not in uniq_rules:
            uniq_rules.append(x)
    wrong_rule_details = sorted(by_rule.values(), key=lambda d: (-d["lost_weight"], d["rule"]))
    return {
        "drill_id": drill_id, "cert": drill.get("cert"), "category": drill.get("category"),
        "title": drill.get("title"),
        "earned": round(earned, 2), "total": round(total, 2), "pass_score": pass_score,
        "passed": passed, "grade": "通过" if passed else "未通过",
        "items": items, "wrong_rules": uniq_rules,
        "wrong_rule_details": wrong_rule_details,
        "summary": ("%s：得分 %g/%g（通过线 %g），%d/%d 项达标%s" % (
            "通过" if passed else "未通过", earned, total, pass_score,
            sum(1 for i in items if i["passed"]), len(items),
            ("；待补规则 " + "/".join(uniq_rules)) if uniq_rules else "")) ,
        "note": "批改只对照评分点，不替学员建模；GB 标准数值须回原文复核。",
    }


# ---------- 错题 → 规则号 个性化薄弱项（纯统计，读真实历史，不编造） ----------

def record_attempt(result, source="panel", history_path=None):
    """把一次真实批改结果追加进 logs/drill_attempts.jsonl；只记录统计字段，不存原始作答。"""
    if not isinstance(result, dict) or "error" in result:
        return None
    rec = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "source": str(source or "panel")[:20],
        "drill_id": result.get("drill_id"), "cert": result.get("cert"),
        "category": result.get("category"), "title": result.get("title"),
        "earned": result.get("earned"), "total": result.get("total"),
        "passed": result.get("passed"),
        "wrong_rules": result.get("wrong_rules") or [],
        "wrong_rule_details": [
            {"rule": d.get("rule"), "title": d.get("title", ""),
             "lost_weight": d.get("lost_weight", 0), "items": [i.get("id") for i in (d.get("items") or [])]}
            for d in (result.get("wrong_rule_details") or [])
        ],
    }
    try:
        path = _history_path(history_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
    except Exception:
        return None


def load_history(history_path=None):
    path = _history_path(history_path)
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
    return recs


def _rule_practice_map():
    """规则号 → 题库里覆盖它的题目（用于薄弱项推荐下一步练哪道）。"""
    m = {}
    for d in _drills():
        for r in d.get("rubric", []):
            for rid in split_rules(r.get("rule")):
                arr = m.setdefault(rid, [])
                if d["id"] not in [x["id"] for x in arr]:
                    arr.append({"id": d["id"], "title": d.get("title"), "cert": d.get("cert"),
                                "category": d.get("category")})
    return m


def weak_profile(history_path=None, source=None):
    """按错题历史聚合个性化薄弱项清单：每条规则失分次数、失分权重、涉及题目、推荐练习。"""
    recs = load_history(history_path)
    if source:
        recs = [r for r in recs if r.get("source") == source]
    if not recs:
        return {
            "has_data": False, "attempts": 0, "passed": 0, "pass_rate": 0.0,
            "weak_rules": [], "by_source": {},
            "note": "logs/drill_attempts.jsonl 暂无真实批改记录；完成陪练批改（面板自动记录）后自动累计，不编造。",
        }
    catalog = rule_catalog()
    practice = _rule_practice_map()
    agg = {}
    by_source = {}
    passed_n = 0
    for r in recs:
        src = r.get("source") or "panel"
        by_source[src] = by_source.get(src, 0) + 1
        if r.get("passed"):
            passed_n += 1
        for d in r.get("wrong_rule_details") or []:
            rid = d.get("rule")
            if not rid:
                continue
            a = agg.setdefault(rid, {
                "rule": rid, "title": (catalog.get(rid) or {}).get("title") or d.get("title", ""),
                "stage": (catalog.get(rid) or {}).get("stage", ""), "known": rid in catalog,
                "miss_count": 0, "lost_weight": 0.0, "drills": [], "item_ids": [],
                "last_seen": None, "practice": practice.get(rid, []),
            })
            a["miss_count"] += 1
            a["lost_weight"] = round(a["lost_weight"] + float(d.get("lost_weight") or 0), 2)
            did = r.get("drill_id")
            if did and did not in a["drills"]:
                a["drills"].append(did)
            for iid in d.get("items") or []:
                if iid and iid not in a["item_ids"]:
                    a["item_ids"].append(iid)
            t = r.get("time")
            if t and (a["last_seen"] is None or t > a["last_seen"]):
                a["last_seen"] = t
    weak = sorted(agg.values(), key=lambda x: (-x["miss_count"], -x["lost_weight"], x["rule"]))
    for a in weak:
        a["priority"] = "高" if (a["miss_count"] >= 2 or a["lost_weight"] >= 20) else "中"
    total = len(recs)
    return {
        "has_data": True, "attempts": total, "passed": passed_n,
        "pass_rate": round(passed_n / total, 4) if total else 0.0,
        "weak_rules": weak, "by_source": by_source,
        "note": "来源：logs/drill_attempts.jsonl（真实批改记录）；规则号释义来自 rules/sop_rules.json，不编造。",
    }


def render_weak_md(profile):
    lines = ["# 个性化薄弱项清单（错题 → 规则号）", ""]
    lines.append("> %s" % profile.get("note", ""))
    lines.append("")
    if not profile.get("has_data"):
        lines += ["暂无真实批改记录，清单留空。", ""]
        return "\n".join(lines)
    lines += ["- 批改次数：%d（通过 %d，通过率 %.1f%%）" % (
        profile["attempts"], profile["passed"], profile["pass_rate"] * 100), ""]
    lines += ["| 优先级 | 规则号 | 规则名 | 失分次数 | 累计失分 | 涉及题目 | 推荐练习 |",
              "|---|---|---|---:|---:|---|---|"]
    for w in profile.get("weak_rules", []):
        prac = "、".join(p["id"] for p in w.get("practice", [])[:3]) or "—"
        lines.append("| %s | %s | %s | %d | %g | %s | %s |" % (
            w.get("priority", ""), w["rule"], w.get("title", ""), w["miss_count"],
            w["lost_weight"], "、".join(w.get("drills", [])), prac))
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    catalog = list_drills()
    print("题库：%d 道" % len(catalog))
    for d in catalog:
        print(" ", d["id"], d["cert"], d["category"], d["title"])
    # 样例：全对作答与缺项作答
    q = issue("D-CSWA-01")
    full = grade("D-CSWA-01", {
        "dims": {"L": 100, "W": 80, "T": 8}, "sketch_status": "fully",
        "features": ["ProfileFeature", "Extrusion", "HoleWizard"],
        "holes": {"spec": "M6", "count": 4}, "material": "Plain Carbon Steel",
    })
    print("\n样例全对：", full["summary"])
    assert full["passed"] and len(full["items"]) == len(q["rubric"])
    poor = grade("D-CSWA-01", {"dims": {"L": 100, "W": 80, "T": 7.5}, "sketch_status": "under"})
    print("样例缺项：", poor["summary"])
    assert not poor["passed"]
    print("DRILL_ENGINE_OK")
