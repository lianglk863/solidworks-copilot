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
    r = approve_batch(x.ids, x.by, x.note)
    print(json.dumps(r, ensure_ascii=False, indent=1)); return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
