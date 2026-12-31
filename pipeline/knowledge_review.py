# -*- coding: utf-8 -*-
"""知识库人工审核工作流（V4.2）：把 83 条 pending_human_review 变成可执行、可审计的待审工作单。

现状（2026-12-30）：`knowledge/kb.json` 83 条全部 `pending_human_review`；审核行动只能由**人**做
（`knowledge/provenance.py approve --by <审核人>` 才会改状态并自动备份）。本模块只做：
  - summary()：审核进度统计（total / pending / reviewed / revoked）；
  - todo()：待审工作单（每条的 id / 标准 / 标题 / 摘要前 120 字 / content_sha256 前 12 位 / 来源文件）；
  - sha_check()：逐条复核内容指纹（被改过的条目标出来，必须先 verify 再谈审核）；
  - approve_batch(ids, by, note)：逐条调用 provenance.approve（必须传真实审核人姓名，自动备份）；
  - report()：给 CLI/报告用的一页式文本。
不替用户做审核决定：无 `--by` 一律拒。
"""
import argparse
import csv
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
KB = os.path.join(ROOT, "knowledge", "kb.json")

try:
    from knowledge import provenance as pv
except Exception:
    import provenance as pv


def _load(kb_path=None):
    p = kb_path or KB
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f), p


def summary(kb_path=None):
    kb, p = _load(kb_path)
    es = kb.get("entries") or []
    c = {"total": len(es), "pending": 0, "reviewed": 0, "revoked": 0, "other": 0}
    for e in es:
        s = e.get("review_status") or "pending_human_review"
        if s == "pending_human_review":
            c["pending"] += 1
        elif s == "reviewed":
            c["reviewed"] += 1
        elif s == "revoked":
            c["revoked"] += 1
        else:
            c["other"] += 1
    c["kb_path"] = p
    c["all_reviewed"] = c["pending"] == 0 and c["revoked"] == 0 and c["total"] > 0
    return c


def sha_check(kb_path=None):
    """内容指纹复核：返回 (ok_list, mismatch_list)。"""
    kb, _ = _load(kb_path)
    good, bad = [], []
    for e in kb.get("entries") or []:
        try:
            cur = pv.content_hash(e)
            if e.get("content_sha256") == cur:
                good.append(e.get("id"))
            else:
                bad.append({"id": e.get("id"), "title": e.get("title"), "stored": e.get("content_sha256"),
                            "computed": cur})
        except Exception as ex:
            bad.append({"id": e.get("id"), "error": repr(ex)[:120]})
    return good, bad


def todo(kb_path=None, limit=0, category=""):
    kb, _ = _load(kb_path)
    out = []
    for e in kb.get("entries") or []:
        if (e.get("review_status") or "pending_human_review") != "pending_human_review":
            continue
        if category and str(e.get("cat") or "") != category:
            continue
        out.append({"id": e.get("id"), "cat": e.get("cat"), "standard": e.get("standard"),
                    "title": e.get("title"), "summary": (e.get("summary") or "")[:120],
                    "sha256_12": (e.get("content_sha256") or "")[:12], "file": e.get("file")})
    return out[:limit] if limit else out


def approve_batch(ids, by, note="", kb_path=None):
    """批量人工审核通过。必须给真实审核人；逐条走 provenance.approve（含自动备份 + 指纹校验）。"""
    if not str(by or "").strip():
        return {"ok": False, "detail": "必须填写审核人 by（不能替用户做审核决定）"}
    if not ids:
        return {"ok": False, "detail": "ids 为空"}
    res = []
    for i in ids:
        try:
            r = pv.approve(i, by, path=kb_path)
        except TypeError:
            r = pv.approve(i, by)
        res.append({"id": i, "ok": bool(r.get("ok")), "detail": r.get("detail") or ""})
    ok_n = sum(1 for x in res if x["ok"])
    return {"ok": ok_n == len(ids), "approved": ok_n, "total": len(ids), "by": str(by).strip(),
            "note": note, "results": res, "summary_after": summary(kb_path)}


def make_packet(out_dir, category="", kb_path=None):
    """导出离线人工审阅包（Markdown 工作单 + CSV 决策表），供外部领域工程师签核。

    系统不替人做决定：CSV 中 decision/reviewer 默认留空，必须由人填写并回传后
    通过 import_decisions 应用；应用时逐条校验内容指纹与审核人署名。
    """
    rows = todo(kb_path=kb_path, category=category)
    os.makedirs(out_dir, exist_ok=True)
    md = os.path.join(out_dir, "review_packet.md")
    csv_path = os.path.join(out_dir, "review_decisions.csv")
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    with open(md, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 知识库人工审阅工作单\n\n")
        f.write("生成时间：%s｜待审 %d 条｜筛选分类：%s\n\n" % (today, len(rows), category or "全部"))
        f.write("使用方法：逐条核对来源与标准条款，在 `review_decisions.csv` 填写 "
                "`decision`(approve/revoke/skip)、`reviewer`(真实姓名)、`note`，"
                "再执行 `python pipeline/knowledge_review.py import-decisions %s`。\n\n" % csv_path)
        f.write("| id | 分类 | 标准 | 标题 | 摘要 | sha256_12 | 来源 |\n|---|---|---|---|---|---|---|\n")
        for r in rows:
            cells = [str(r.get(k) or "").replace("|", "/").replace("\n", " ")
                     for k in ("id", "cat", "standard", "title", "summary", "sha256_12", "file")]
            f.write("| " + " | ".join(cells) + " |\n")
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "content_sha256_12", "decision", "reviewer", "note", "date"])
        for r in rows:
            w.writerow([r["id"], r["sha256_12"], "", "", "", today])
    return {"ok": True, "n_pending": len(rows), "packet_md": md, "decisions_csv": csv_path,
            "note": "审阅决定必须由具名人工填写；未填 reviewer 的行将被拒绝"}


def import_decisions(csv_path, kb_path=None):
    """导入人工签署的决策表；按内容指纹与审核人逐条校验，调用 provenance 落盘（含备份）。"""
    if not os.path.isfile(csv_path):
        return {"ok": False, "detail": "决策表不存在：%s" % csv_path}
    kb, _ = _load(kb_path)
    by_id = {e.get("id"): e for e in kb.get("entries") or []}
    applied, rejected = [], []
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            eid = (row.get("id") or "").strip()
            dec = (row.get("decision") or "").strip().lower()
            by = (row.get("reviewer") or "").strip()
            sha12 = (row.get("content_sha256_12") or "").strip()
            ent = by_id.get(eid)
            if not ent:
                rejected.append({"id": eid, "reason": "UNKNOWN_ID"}); continue
            if dec == "skip" or not dec:
                continue
            if dec not in ("approve", "revoke"):
                rejected.append({"id": eid, "reason": "BAD_DECISION"}); continue
            if not by:
                rejected.append({"id": eid, "reason": "REVIEWER_REQUIRED"}); continue
            if sha12 and sha12 != (ent.get("content_sha256") or "")[:12]:
                rejected.append({"id": eid, "reason": "STALE_SHA256"}); continue
            if (ent.get("review_status") or "pending_human_review") != "pending_human_review":
                rejected.append({"id": eid, "reason": "ALREADY_REVIEWED"}); continue
            try:
                r = pv.approve(eid, by, path=kb_path) if dec == "approve" else pv.revoke(eid, by, path=kb_path)
            except TypeError:
                r = pv.approve(eid, by) if dec == "approve" else pv.revoke(eid, by)
            if r.get("ok"):
                applied.append({"id": eid, "decision": dec, "reviewer": by})
            else:
                rejected.append({"id": eid, "reason": r.get("detail") or "APPLY_FAILED"})
    return {"ok": not rejected, "applied": applied, "rejected": rejected,
            "summary_after": summary(kb_path)}


def report(kb_path=None):
    s = summary(kb_path)
    good, bad = sha_check(kb_path)
    lines = ["知识库人工审核进度：总 %d｜待人工审核 %d｜已审核 %d｜已撤销 %d" % (
        s["total"], s["pending"], s["reviewed"], s["revoked"]),
        "内容指纹复核：一致 %d 条，不一致 %d 条%s" % (len(good), len(bad), ("（%s）" % [b.get("id") for b in bad[:5]]) if bad else ""),
        "审核动作只能由人执行：`python knowledge/provenance.py approve <id> --by <审核人>` 或 "
        "`python pipeline/knowledge_review.py approve <id...> --by <审核人>`（每次写前自动备份到 knowledge/backups/）。"]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="知识库人工审核工作流")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    t = sub.add_parser("todo"); t.add_argument("--limit", type=int, default=0); t.add_argument("--cat", default="")
    t.add_argument("--json", action="store_true")
    a = sub.add_parser("approve"); a.add_argument("ids", nargs="+"); a.add_argument("--by", required=True)
    a.add_argument("--note", default="")
    sub.add_parser("check")
    p = sub.add_parser("packet", help="导出离线人工审阅包（工作单 + 决策表）")
    p.add_argument("--out", required=True); p.add_argument("--cat", default="")
    d = sub.add_parser("import-decisions", help="导入人工签署的决策表")
    d.add_argument("csv_path")
    x = ap.parse_args(argv)
    if x.cmd == "summary":
        print(json.dumps(summary(), ensure_ascii=False, indent=1)); return 0
    if x.cmd == "todo":
        rows = todo(limit=x.limit, category=x.cat)
        if x.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        else:
            for r in rows:
                print("%s | %s | %s | %s" % (r["id"], r["standard"] or "", r["cat"] or "", r["title"]))
            print("待审 %d 条" % len(rows))
        return 0
    if x.cmd == "check":
        print(report()); return 0
    if x.cmd == "packet":
        print(json.dumps(make_packet(x.out, x.cat), ensure_ascii=False, indent=1)); return 0
    if x.cmd == "import-decisions":
        r = import_decisions(x.csv_path)
        print(json.dumps(r, ensure_ascii=False, indent=1)); return 0 if r.get("ok") else 2
    r = approve_batch(x.ids, x.by, x.note)
    print(json.dumps(r, ensure_ascii=False, indent=1)); return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
