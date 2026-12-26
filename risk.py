# -*- coding: utf-8 -*-
"""0–100 交付风险分（V3.1）。

借鉴 almightyshui/Mechanical-AI-Skill 的 0–100 风险分 + 统一状态词表：
把 DFM 体检、交付门禁、交图体检、装配干涉、交付新鲜度、知识审核汇总成一个确定性分数。
- 纯函数，无副作用；每个扣分因子都写进 factors，分数可解释、可复核；
- 任阻断因子（错误/门禁不通过/产物过期/漏标错标/干涉）→ status=failed（拒绝交付）；
- 无阻断但分数 > 0 → needs_input（需人工复核）；0 分 → ok。
阈值：0–19 低（low）、20–49 中（medium）、50–79 高（high）、80–100 极高（critical）。
"""
WEIGHTS = {
    "error": 25, "warning": 2, "gate_fail": 25, "gate_warn": 8, "gate_manual": 3,
    "dfm_ng": 10, "drawing_missing": 12, "drawing_mismatch": 12, "drawing_fail": 20,
    "extra_fail": 12, "extra_warn": 6, "interference": 20, "stale": 40,
    "contract_fail": 25, "contract_incomplete": 8,
    "unreviewed_kb": 2, "unreviewed_cap": 0,
}
BLOCKING = {"error", "gate_fail", "drawing_missing", "drawing_mismatch", "drawing_fail",
            "extra_fail", "interference", "stale", "contract_fail"}
LEVEL_BOUNDS = ((80, "critical"), (50, "high"), (20, "medium"), (0, "low"))
LEVEL_CN = {"low": "低", "medium": "中", "high": "高", "critical": "极高"}


def level_of(score):
    for lo, name in LEVEL_BOUNDS:
        if score >= lo:
            return name
    return "low"


def score(errors=None, warnings=None, gates=None, dfm=None, drawing=None,
          drawing_checks=None, interference=None, freshness=None, unreviewed_kb=0, contract=None):
    """汇总风险。各入参为对应模块的原样输出（可为 None）。返回 {score, level, status, blocking, factors}。

    V3.2：contract = contract_verify 的结果；status=failed → contract_fail（阻断，+25）；
    未完成（needs_input / 缺契约）→ contract_incomplete（+8，不阻断但需人工）。
    """
    factors = []

    def add(code, pts, detail=""):
        if pts <= 0:
            return
        factors.append({"code": code, "points": int(pts), "detail": detail})

    for e in (errors or []):
        add("error", WEIGHTS["error"], str(e)[:200])
    for w in (warnings or []):
        add("warning", WEIGHTS["warning"], str(w)[:200])
    g = gates or {}
    c = g.get("count") or {}
    if c.get("fail"):
        add("gate_fail", WEIGHTS["gate_fail"] * c["fail"], "交付门禁不通过 %d 道" % c["fail"])
    if c.get("warn"):
        add("gate_warn", WEIGHTS["gate_warn"] * c["warn"], "交付门禁警示 %d 道" % c["warn"])
    if c.get("manual"):
        add("gate_manual", WEIGHTS["gate_manual"] * c["manual"], "交付门禁需人工 %d 道" % c["manual"])
    d = dfm or {}
    dng = ((d.get("count") or {}).get("ng")) or 0
    if dng:
        add("dfm_ng", WEIGHTS["dfm_ng"] * dng, "DFM 参数 NG %d 条" % dng)
    dr = drawing or {}
    for m in (dr.get("missing") or []):
        add("drawing_missing", WEIGHTS["drawing_missing"], "交图体检漏标：%s" % (m.get("msg") if isinstance(m, dict) else m))
    for m in (dr.get("mismatch") or []):
        add("drawing_mismatch", WEIGHTS["drawing_mismatch"], "交图体检错标：%s" % (m.get("msg") if isinstance(m, dict) else m))
    if (dr.get("summary") or {}).get("status") == "fail" and not (dr.get("missing") or dr.get("mismatch")):
        add("drawing_fail", WEIGHTS["drawing_fail"], "交图体检结论不通过")
    ex = dr.get("extra_checks") or {}
    for it in ex.get("items") or []:
        if it.get("status") == "fail":
            add("extra_fail", WEIGHTS["extra_fail"], "图纸追加检查不通过：%s %s" % (it.get("id"), it.get("detail")))
        elif it.get("status") == "warn":
            add("extra_warn", WEIGHTS["extra_warn"], "图纸追加检查警示：%s %s" % (it.get("id"), it.get("detail")))
    for dc in (drawing_checks or []):
        if isinstance(dc, dict) and dc.get("overall") == "fail":
            add("drawing_fail", WEIGHTS["drawing_fail"], "工程图体检不通过：%s" % dc.get("label"))
    inter = interference or {}
    ic = int(inter.get("count") or 0) if inter.get("checked") else 0
    if ic:
        add("interference", WEIGHTS["interference"] * ic, "装配干涉 %d 处" % ic)
    fr = freshness or {}
    if fr and not fr.get("ok", True):
        add("stale", WEIGHTS["stale"], fr.get("detail") or fr.get("code") or "交付新鲜度门禁未通过")
    cv = contract or {}
    if cv and cv.get("status") == "failed":
        # 已作为 errors 计入的不重复扣分（error 本身已阻断）；单独调用时由 contract_fail 阻断
        if not (errors or []):
            add("contract_fail", WEIGHTS["contract_fail"],
                "交付契约复测未通过：%s" % (cv.get("detail") or cv.get("code") or "")[:160])
    elif cv and cv.get("status") == "needs_input":
        add("contract_incomplete", WEIGHTS["contract_incomplete"], "交付契约复测未完成：%s" % (cv.get("detail") or "")[:160])
    if unreviewed_kb:
        add("unreviewed_kb", WEIGHTS["unreviewed_kb"] * min(int(unreviewed_kb), 10), "引用未人工审核知识条目 %d 条" % unreviewed_kb)

    total = min(100, sum(f["points"] for f in factors))
    blocking = any(f["code"] in BLOCKING for f in factors)
    status = "failed" if blocking else ("needs_input" if total > 0 else "ok")
    return {"score": total, "level": level_of(total), "status": status,
            "blocking": blocking, "factors": factors, "max": 100}


def render_text(rk):
    lines = ["风险分：%d/100（%s）｜状态：%s%s" % (
        rk["score"], LEVEL_CN.get(rk["level"], rk["level"]), rk["status"],
        "｜阻断交付" if rk["blocking"] else "")]
    for f in rk["factors"]:
        lines.append("  - +%d [%s] %s" % (f["points"], f["code"], f["detail"]))
    if not rk["factors"]:
        lines.append("  - 无风险因子")
    return "\n".join(lines)
