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


def search(kb, query="", standard="", cat="", entry_id=""):
    """返回匹配条目列表；多条件取交集。query 匹配 title/keywords/summary/standard/id。"""
    q = (query or "").strip().lower()
    st = (standard or "").strip().lower()
    c = (cat or "").strip().lower()
    eid = (entry_id or "").strip().lower()
    out = []
    for e in kb["entries"]:
        if eid and e["id"].lower() != eid:
            continue
        if c and c != e["cat"].lower():
            continue
        if st and st not in e["standard"].lower():
            continue
        if q:
            hay = " ".join([
                e["id"], e["cat"], e["standard"], e["title"],
                e["summary"], " ".join(e["keywords"]),
            ]).lower()
            if q not in hay:
                continue
        out.append(e)
    return out


def format_entry(e):
    lines = ["[%s] %s" % (e["id"], e["title"])]
    if e["standard"]:
        lines.append("  标准: %s" % e["standard"])
    lines.append("  分类: %s" % e["cat"])
    lines.append("  要点: %s" % e["summary"])
    lines.append("  详见: %s" % e["file"])
    if e.get("source"):
        lines.append("  来源: %s" % e["source"])
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--standard", default="")
    ap.add_argument("--cat", default="")
    ap.add_argument("--id", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kb = load()
    if a.list:
        rows = kb["entries"]
    else:
        rows = search(kb, a.query, a.standard, a.cat, a.id)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print("知识库 v%s | 条目 %d/%d" % (kb["version"], len(rows), len(kb["entries"])))
        for e in rows:
            print(format_entry(e))
            print("-" * 60)


if __name__ == "__main__":
    main()
