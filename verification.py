# -*- coding: utf-8 -*-
"""验收集规化 verification_spec + live-proof：把验收口径统一为「输入→判据→实测证据」。

思路来源：tan000tan/dsh-solidworks 的 verification_spec 与 docs/live-proof 真机验收记录。
本地化原则：
- SPEC 统一描述 T1 交图体检、T3 陪练评分、T4 命中率对比、T5 一键诊断的判据；
- run_proof(collector) 用真实采集函数逐项取证；采集不到就标 skip/未采集，绝不编造通过；
- 产出 proof JSON + Markdown，可归档为真机 live-proof 记录。
"""
import datetime
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
DELIVER_ROOT = os.path.dirname(os.path.dirname(ROOT))

# 统一验收规格：每条 = 输入 + 判据 + 证据来源
SPEC = [
    {"id": "V-01", "name": "真机自检（T5）", "input": "COM 只读调用 7 类 + 本地依赖 3 项",
     "criterion": "failed == 0", "evidence": "/api/selftest", "source": "selftest.run_selftest"},
    {"id": "V-02", "name": "改前/改后命中率（T4）", "input": "同一组 18 项确定性输入（T0 前存档 vs 当前规则）",
     "criterion": "after.hit >= 18 且 before.hit < after.hit", "evidence": "review.hit_rate_compare",
     "source": "review.py"},
    {"id": "V-03", "name": "陪练评分点一一对应（T3）", "input": "题库 8 道（CSWA/CSWP × 轴/板/支架/箱体）",
     "criterion": "每题出题不泄露 check，批改项 id 与 rubric 一一对应",
     "evidence": "drill_engine.issue / grade", "source": "drills/drill_engine.py"},
    {"id": "V-04", "name": "交图体检 PDF/DXF 回读（T1/F2）", "input": "真实国标 PDF + 合成缺陷 DXF",
     "criterion": "检出漏标与错标，且真实校准样本无误判", "evidence": "drawing_check.check",
     "source": "drawing_check.py"},
    {"id": "V-05", "name": "权限门禁与禁止自授权", "input": "三级权限 + 请求夹带提权字段",
     "criterion": "默认只读；白名单外与自提权一律拒绝", "evidence": "permissions.gate / describe",
     "source": "permissions.py"},
    {"id": "V-06", "name": "交付门禁 8 道（G1–G8）", "input": "状态采集 + 交图体检报告",
     "criterion": "8 道逐门给判据与证据；无自动判据者标 manual，不自动放行",
     "evidence": "delivery_gates.evaluate", "source": "delivery_gates.py"},
]


def run_proof(collector=None):
    """逐项取证。collector 为 dict：{spec_id: {'ok': bool, 'evidence': str}}。
    未提供该 spec 的证据则标 skip（未采集），绝不假定通过。
    """
    col = collector or {}
    items = []
    for s in SPEC:
        got = col.get(s["id"])
        if not isinstance(got, dict) or "ok" not in got:
            status, note = "skip", "未采集（未提供该项真机证据）"
        elif got["ok"] is True:
            status, note = "pass", str(got.get("evidence") or "实测满足判据")
        else:
            status, note = "fail", str(got.get("evidence") or "实测未满足判据")
        items.append({
            "id": s["id"], "name": s["name"], "input": s["input"],
            "criterion": s["criterion"], "source": s["source"],
            "status": status, "evidence": note,
        })
    cnt = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "fail", "skip")}
    overall = "fail" if cnt["fail"] else ("partial" if cnt["skip"] else "pass")
    return {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "spec_version": "1.0", "overall": overall, "count": cnt, "items": items,
    }


def render_md(proof):
    label = {"pass": "通过", "fail": "不通过", "skip": "未采集"}
    c = proof["count"]
    lines = [
        "# 真机验收记录（live-proof）",
        "",
        "采集时间：%s　|　结论：**%s**　|　通过 %d · 不通过 %d · 未采集 %d" % (
            proof["time"], {"pass": "全部通过", "fail": "有不通过项", "partial": "部分采集"}[proof["overall"]],
            c["pass"], c["fail"], c["skip"]),
        "",
        "说明：「未采集」表示本次未取证，不代表通过；判据口径见下表，逐项对应真实脚本/端点。",
        "",
        "| 编号 | 验收项 | 输入 | 判据 | 结果 | 实测证据 |",
        "|---|---|---|---|---|---|",
    ]
    for i in proof["items"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            i["id"], i["name"], i["input"], i["criterion"],
            label[i["status"]], i["evidence"].replace("|", "／")))
    return "\n".join(lines) + "\n"


def collect_live(server_module=None):
    """用真实模块/端点采集可直接核验的证据（只读，不写 SW）。供服务 /api/verification 调用。"""
    import selftest
    import review
    from drills import drill_engine
    import delivery_gates
    import permissions
    import drawing_check

    col = {}
    # V-01 selftest
    try:
        sw = None if getattr(server_module, "MOCK", True) else server_module.get_sw()
        st = selftest.run_selftest(sw=sw, mock=getattr(server_module, "MOCK", True),
                                   connect_fn=lambda: server_module.connect(mock=False))
        col["V-01"] = {"ok": st.get("failed", 1) == 0,
                       "evidence": "failed=%d / %d 项" % (st.get("failed"), len(st.get("items", [])))}
    except Exception as e:
        col["V-01"] = {"ok": False, "evidence": "自检异常：%s" % e}
    # V-02 命中率
    try:
        cmp = review.hit_rate_compare()
        ok = cmp["after"]["hit"] >= 18 and cmp["before"]["hit"] < cmp["after"]["hit"]
        col["V-02"] = {"ok": ok, "evidence": "改前 %d/18 → 改后 %d/18" % (
            cmp["before"]["hit"], cmp["after"]["hit"])}
    except Exception as e:
        col["V-02"] = {"ok": False, "evidence": "命中率异常：%s" % e}
    # V-03 陪练
    try:
        ds = drill_engine.list_drills()
        ok = len(ds) >= 8 and all("check" not in r for q in [drill_engine.issue(drill_id=d["id"]) for d in ds]
                                  for r in q["rubric"])
        col["V-03"] = {"ok": ok, "evidence": "题库 %d 道，出题不泄露判分期望值" % len(ds)}
    except Exception as e:
        col["V-03"] = {"ok": False, "evidence": "题库异常：%s" % e}
    # V-04 体检：真实国标 PDF fixture（A 档校准基线：漏标 1 = Z 向总高、错标 0）+ 合成缺陷 DXF
    try:
        pdf = os.path.join(ROOT, "tests", "_sample_pdf", "real_gb_drawing.pdf")
        truth = os.path.join(ROOT, "tests", "_sample_pdf", "real_gb_truth.json")
        if os.path.isfile(pdf) and os.path.isfile(truth):
            rep = drawing_check.check(pdf, truth=truth)
            miss = rep.get("missing") or []
            ok = (not rep.get("error") and not rep.get("mismatch")
                  and len(miss) == 1 and miss[0].get("label") == "Z 向总高")
            col["V-04"] = {"ok": ok, "evidence": "真实国标 PDF 校准基线：漏标 %d（%s）/ 错标 %d / 错误 %s" % (
                len(miss), miss[0].get("label") if miss else "无",
                len(rep.get("mismatch", [])), rep.get("error"))}
        else:
            col["V-04"] = {"ok": False, "evidence": "真实国标 PDF fixture 缺失"}
    except Exception as e:
        col["V-04"] = {"ok": False, "evidence": "体检异常：%s" % e}
    # V-05 权限
    try:
        ok = (permissions.DEFAULT_MODE == "read-only" and permissions.SELF_APPROVAL_PROHIBITED
              and permissions.gate("set_dimension", True)[0] is False
              and permissions.gate("undo", True, body={"mode": "full"})[0] is False)
        col["V-05"] = {"ok": ok, "evidence": "默认只读 / 禁止自授权 / 白名单外与提权字段均拒绝"}
    except Exception as e:
        col["V-05"] = {"ok": False, "evidence": "权限异常：%s" % e}
    # V-06 交付门禁
    try:
        g = delivery_gates.evaluate()
        ok = g["total"] == 8 and all(i.get("criterion") and i.get("evidence") for i in g["gates"])
        col["V-06"] = {"ok": ok, "evidence": "8 道门禁逐门有判据与证据；结论 %s" % g["overall"]}
    except Exception as e:
        col["V-06"] = {"ok": False, "evidence": "门禁异常：%s" % e}
    return col


def save_proof(proof, out_dir=None):
    out = out_dir or os.path.join(DELIVER_ROOT, "verification")
    os.makedirs(out, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    jp = os.path.join(out, "live_proof_%s.json" % stamp)
    mp = os.path.join(out, "live_proof_%s.md" % stamp)
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(proof, f, ensure_ascii=False, indent=2)
    with open(mp, "w", encoding="utf-8") as f:
        f.write(render_md(proof))
    return {"json": jp, "md": mp}


if __name__ == "__main__":
    p = run_proof(collect_live())
    print(render_md(p))
    print("SAVED:", save_proof(p))
