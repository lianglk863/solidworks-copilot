# -*- coding: utf-8 -*-
"""V3.17 ③ 逐项校准底账审计：5 项 blocked + 35 项 pilot 的校准状态机读化。

规则（全部可复算，不写死结论）：
  1. 读 capabilities.json（version 2.5）取条目；
  2. 从 evidence 文本抽取引用的测试文件 tests/xxx.py；检查文件存在，并统计其中
     「assert 行数」（粗量级，只用于区分「只有 smoke」与「有数值断言」）；
  3. 在 evidence 文本里识别证据形态：
       real_machine  含「真机」
       recorded_run  含「实跑」或「pipeline_out/」
       offline_test  含「tests/test_」
       bench         含「benchmarks/」或「_verify」
  4. 对 pilot 给「校准缺口」分类：
       A_ready_review   : 有真机记录 + 有离线测试  → 材料齐，可评审升级（本轮不动等级）
       B_needs_real_sample : 有离线测试、无真机/实跑 → 缺真实项目样本
       C_record_only    : 只有实跑/真机记录、无测试引用 → 缺离线确定性测试
       D_doc_only       : 既无测试也无实跑记录 → 仅说明文字
  5. 对 blocked 读 limitation 给出「解锁需要什么」（人工维护的 NEED 表，脚本只输出不猜）。

用法：
  python benchmarks/audit_capability_calibration.py [--out <json>] [--md <md>]
退出码：存在「D_doc_only」的 pilot 或 blocked 缺 NEED 说明 → 2（提示底账不完整），否则 0。
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAP = os.path.join(ROOT, "capabilities.json")
TESTS = os.path.join(ROOT, "tests")

# blocked 5 项的解锁条件（人工核定，写死在底账里，评审可改；脚本不生成）
BLOCKED_NEED = {
    "model.sweep_loft_rib_draft": {
        "missing": "SolidWorks 2023 真机 COM 实跑（扫描/放样/筋/拔模四类特征各 1 例，几何体积与预期比对）",
        "blocker": "真机未验证：V3.4 仅确认类型库 API 在位，未成功建出这四类特征",
        "unlock_by": "真机一次成功特征 + 体积/面数断言 + 失败回滚测试 → 可升 pilot",
    },
    "model.hole_wizard": {
        "missing": "HoleWizard5 调用参数（标准/规格/终止条件）真机实跑",
        "blocker": "真机尝试 HoleWizard5 返回 None；drawing_annotate 的 hole_table 因此如实 needs_input",
        "unlock_by": "真机建出异型孔并读到 Feature 结果 + 孔表数据 → 可升 pilot",
    },
    "drawing.view_derived": {
        "missing": "派生视图 API 接入（剖面视图/局部放大/向视图/中心线/中心符号/DimXp）",
        "blocker": "未接入：drawing_annotate 对 section_view 等类型返回 OPS_INVALID",
        "unlock_by": "接入视图创建与尺寸引用 + 副本只读源图回归 → 可升 pilot",
    },
    "addin.licensed_modules": {
        "missing": "已安装专业模块（Simulation/Motion/Flow/Plastics 等）的许可激活与求解器调用",
        "blocker": "sw_addins 只盘点安装/加载状态（20261226 安装 20 个、进程加载 1 个），求解器调用未做未验证",
        "unlock_by": "有效许可 + 至少一个求解器跑通并回读结果 → 可升 pilot",
    },
    "review.visual_llm": {
        "missing": "视觉模型凭证（API key / 本地视觉模型）与视觉复核调用",
        "blocker": "无视觉模型凭证；现有数值门（solid_metrics）与五角色评审（role_review）只是挂点",
        "unlock_by": "提供视觉模型凭证 + 判对/判错样本各 ≥5 例的校准 → 可升 pilot",
    },
}

PILOT_GAP = {
    "A_ready_review": "有真机/实跑记录且有离线测试：材料齐，可评审升级（本轮不改等级，避免自我加冕）",
    "B_needs_real_sample": "有离线确定性测试，无真机/实跑记录：缺真实项目样本校准",
    "C_record_only": "只有实跑/真机记录，evidence 未引用离线测试：缺可复跑的确定性测试",
    "D_doc_only": "既无测试引用也无实跑记录：仅说明文字，校准未开始",
}


def _test_refs(ev):
    refs = sorted(set(re.findall(r"tests/test_[A-Za-z0-9_]+\.py", ev or "")))
    return refs


def _scan_tests_for(cid):
    """在 tests/*.py 源码里找含能力 id 字面量的文件（evidence 未写测试名时的兜底，避免把有测试的记成 C）。"""
    out = []
    if not os.path.isdir(TESTS):
        return out
    for fn in sorted(os.listdir(TESTS)):
        if not fn.endswith(".py"):
            continue
        p = os.path.join(TESTS, fn)
        try:
            with io.open(p, "r", encoding="utf-8", errors="replace") as f:
                if cid in f.read():
                    out.append("tests/" + fn)
        except OSError:
            continue
    return out


def _assert_count(path):
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as f:
            return sum(1 for ln in f if ln.lstrip().startswith("assert "))
    except OSError:
        return 0


def audit():
    with io.open(CAP, "r", encoding="utf-8") as f:
        d = json.load(f)
    entries = d["entries"]
    rows = []
    bad = 0
    for e in entries:
        if e["level"] not in ("blocked", "pilot"):
            continue
        ev = e.get("evidence") or ""
        refs_doc = _test_refs(ev)
        refs_scan = _scan_tests_for(e["id"])
        refs = sorted(set(refs_doc) | set(refs_scan))
        missing_files = [r for r in refs if not os.path.isfile(os.path.join(ROOT, r))]
        asserts = sum(_assert_count(os.path.join(ROOT, r)) for r in refs if r not in missing_files)
        sig = {
            "real_machine": "真机" in ev,
            "recorded_run": any(k in ev for k in ("实跑", "实测", "pipeline_out/")),
            "offline_test": bool(refs),
            "bench": ("benchmarks/" in ev) or ("_verify" in ev),
        }
        row = {
            "id": e["id"], "level": e["level"], "title": e.get("title", ""),
            "evidence_len": len(ev), "signals": sig,
            "test_refs": refs, "test_refs_in_evidence": refs_doc,
            "test_refs_missing": missing_files, "assert_lines": asserts,
        }
        if e["level"] == "pilot":
            if sig["offline_test"] and (sig["real_machine"] or sig["recorded_run"] or sig["bench"]):
                gap = "A_ready_review"
            elif sig["offline_test"]:
                gap = "B_needs_real_sample"
            elif sig["real_machine"] or sig["recorded_run"] or sig["bench"]:
                gap = "C_record_only"
            else:
                gap = "D_doc_only"
            row["gap_class"] = gap
            row["gap_text"] = PILOT_GAP[gap]
            if gap == "D_doc_only":
                bad += 1
        else:
            need = BLOCKED_NEED.get(e["id"])
            row["need"] = need
            row["limitation"] = e.get("limitation", "")
            if not need:
                bad += 1
        rows.append(row)
    return {"capabilities_version": d.get("version"), "rows": rows, "incomplete": bad}


def to_md(res):
    rows = res["rows"]
    L = []
    L.append("# 能力逐项校准底账（V3.17.0，能力矩阵 version %s）" % res["capabilities_version"])
    L.append("")
    L.append("生成：`benchmarks/audit_capability_calibration.py`；机器可读版同目录 JSON。等级定义见 capabilities.json `levels`。")
    L.append("")
    pl = [r for r in rows if r["level"] == "pilot"]
    bl = [r for r in rows if r["level"] == "blocked"]
    from collections import Counter
    c = Counter(r["gap_class"] for r in pl)
    L.append("## 1. 汇总")
    L.append("")
    L.append("- pilot %d 项：%s" % (len(pl), "、".join("%s %d" % (k, c.get(k, 0)) for k in sorted(PILOT_GAP))))
    L.append("- blocked %d 项：%s" % (len(bl), "、".join(r["id"] for r in bl)))
    L.append("- 底账不完整计数（D_doc_only 或缺 NEED）：%d" % res["incomplete"])
    L.append("")
    L.append("## 2. pilot 逐项")
    L.append("")
    L.append("| # | 能力 id | 测试文件 | assert 行 | 真机 | 实跑 | bench | 缺口分类 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(sorted(pl, key=lambda x: (x["gap_class"], x["id"])), 1):
        s = r["signals"]
        L.append("| %d | `%s` | %s | %d | %s | %s | %s | %s |" % (
            i, r["id"], ("<br>".join("`%s`" % t for t in r["test_refs"]) or "—"), r["assert_lines"],
            "√" if s["real_machine"] else "", "√" if s["recorded_run"] else "", "√" if s["bench"] else "",
            r["gap_class"]))
    L.append("")
    L.append("分类口径：")
    for k in sorted(PILOT_GAP):
        L.append("- **%s**：%s" % (k, PILOT_GAP[k]))
    L.append("")
    L.append("## 3. blocked 逐项（解锁条件）")
    L.append("")
    L.append("| 能力 id | 缺什么 | 当前卡点 | 解锁后可达 |")
    L.append("|---|---|---|---|")
    for r in sorted(bl, key=lambda x: x["id"]):
        n = r["need"]
        if n:
            L.append("| `%s` | %s | %s | %s |" % (r["id"], n["missing"], n["blocker"], n["unlock_by"]))
        else:
            L.append("| `%s` | （未登记） | %s | — |" % (r["id"], r.get("limitation", "")[:60]))
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "benchmarks", "capability_calibration_audit.json"))
    ap.add_argument("--md", default=None)
    a = ap.parse_args()
    res = audit()
    with io.open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
        f.write("\n")
    md = to_md(res)
    if a.md:
        with io.open(a.md, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
    print(md)
    return 2 if res["incomplete"] else 0


if __name__ == "__main__":
    sys.exit(main())
