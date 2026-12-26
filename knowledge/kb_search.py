# -*- coding: utf-8 -*-
"""机械制图与 SOLIDWORKS 自动化知识库检索（纯本地、确定性）。

用法：
    python knowledge/kb_search.py 焊缝
    python knowledge/kb_search.py --standard "GB/T 324"
    python knowledge/kb_search.py --cat 国标
    python knowledge/kb_search.py --list
    python knowledge/kb_search.py --id GB-T-324
    python knowledge/kb_search.py 孔 --json
"""
import argparse
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
KB = os.path.join(HERE, "kb.json")


def load():
    with io.open(KB, encoding="utf-8") as f:
        return json.load(f)


def search(kb, query="", standard="", cat="", entry_id="", file_name=""):
    """返回匹配条目列表；多条件取交集。query 支持空格分词 AND，按命中词数降序。

    v2.0.0：新增 file_name 过滤与相关度排序；旧四参调用完全兼容。
    """
    tokens = [t for t in (query or "").strip().lower().split() if t]
    st = (standard or "").strip().lower()
    c = (cat or "").strip().lower()
    eid = (entry_id or "").strip().lower()
    fn = (file_name or "").strip().lower()
    out = []
    for e in kb["entries"]:
        if eid and e["id"].lower() != eid:
            continue
        if c and c != e["cat"].lower():
            continue
        if st and st not in e["standard"].lower():
            continue
        if fn and fn not in e["file"].lower():
            continue
        score = 0
        if tokens:
            hay = " ".join([
                e["id"], e["cat"], e["standard"], e["title"],
                e["summary"], " ".join(e["keywords"]), e["file"],
            ]).lower()
            if not all(t in hay for t in tokens):
                continue
            score = sum(hay.count(t) for t in tokens)
        out.append((score, e))
    out.sort(key=lambda x: (-x[0], x[1]["id"]))
    return [e for _, e in out]


def stats(kb):
    """按分类统计条目数。"""
    from collections import Counter
    return {"version": kb["version"], "total": len(kb["entries"]),
            "files": kb.get("files", []),
            "by_cat": dict(Counter(e["cat"] for e in kb["entries"]))}


def format_entry(e):
    lines = ["[%s] %s" % (e["id"], e["title"])]
    if e["standard"]:
        lines.append("  标准: %s" % e["standard"])
    lines.append("  分类: %s" % e["cat"])
    lines.append("  要点: %s" % e["summary"])
    lines.append("  详见: %s" % e["file"])
    if e.get("source"):
        lines.append("  来源: %s" % e["source"])
    # V3.1：来源溯源与人工审核状态（不谎称已审核）
    rs = e.get("review_status")
    if rs:
        label = {"reviewed": "已人工审核（%s %s）" % (e.get("reviewed_by") or "-", e.get("reviewed_at") or ""),
                 "revoked": "审核已撤销", "pending_human_review": "待人工复核"}.get(rs, rs)
        lines.append("  审核: %s｜内容指纹: %s" % (label, (e.get("content_sha256") or "-")[:16]))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--standard", default="")
    ap.add_argument("--cat", default="")
    ap.add_argument("--id", default="")
    ap.add_argument("--file", default="", help="按来源文件名过滤")
    ap.add_argument("--stats", action="store_true", help="显示知识库统计")
    ap.add_argument("--verify", action="store_true", help="V3.1 来源指纹与审核状态核验")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kb = load()
    if a.verify:
        import provenance
        print(json.dumps(provenance.verify(kb), ensure_ascii=False, indent=2))
        return
    if a.stats:
        print(json.dumps(stats(kb), ensure_ascii=False, indent=2))
        return
    if a.list:
        rows = search(kb, "", a.standard, a.cat, a.id, a.file)
    else:
        rows = search(kb, a.query, a.standard, a.cat, a.id, a.file)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print("知识库 v%s | 条目 %d/%d" % (kb["version"], len(rows), len(kb["entries"])))
        for e in rows:
            print(format_entry(e))
            print("-" * 60)


if __name__ == "__main__":
    main()
