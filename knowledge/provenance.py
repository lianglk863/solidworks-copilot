# -*- coding: utf-8 -*-
"""知识库来源溯源与人工审核状态（V3.1）。

借鉴 vanyu0710/Varen-AI-CAD 的可追溯做法：
- 每条知识条目落盘「内容指纹 content_sha256」：篡改摘要/标题后校验立刻发现；
- 审核状态三态：pending_human_review（默认）→ reviewed（人工 approve 后）→ revoked；
- verifier 发现未打标/指纹不符/被篡改，一律如实报告，不假定可信；
- 任何写入前先备份 kb.json 到 knowledge/backups/。

用法：
    python knowledge/provenance.py verify
    python knowledge/provenance.py stamp
    python knowledge/provenance.py approve GB-T-324 --by 张工
    python knowledge/provenance.py revoke GB-T-324 --by 张工
"""
import argparse
import datetime
import io
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
KB = os.path.join(HERE, "kb.json")
BACKUPS = os.path.join(HERE, "backups")
DEFAULT_STATUS = "pending_human_review"
CONTENT_FIELDS = ("id", "cat", "standard", "title", "summary", "keywords", "file", "source")


def _sha256_text(s):
    import hashlib
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def content_hash(entry):
    """对条目核心内容算稳定指纹（键排序、UTF-8、无空格）。"""
    core = {k: entry.get(k) for k in CONTENT_FIELDS}
    s = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return _sha256_text(s)


def _load(path=None):
    with io.open(path or KB, encoding="utf-8") as f:
        return json.load(f)


def _save(kb, path=None):
    with io.open(path or KB, "w", encoding="utf-8", newline="\n") as f:
        json.dump(kb, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _backup(path=None):
    p = path or KB
    bdir = os.path.join(os.path.dirname(os.path.abspath(p)), "backups")
    os.makedirs(bdir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dst = os.path.join(bdir, "kb_%s.json" % ts)
    shutil.copy2(p, dst)
    return dst


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def stamp(path=None):
    """给所有条目打 content_sha256 与默认审核状态；已有审核状态保留。写前备份。"""
    p = path or KB
    backup = _backup(p) if os.path.isfile(p) else None
    kb = _load(p)
    n_new = n_keep = 0
    for e in kb.get("entries") or []:
        e["content_sha256"] = content_hash(e)
        if "review_status" not in e:
            e["review_status"] = DEFAULT_STATUS
            e["reviewed_by"] = None
            e["reviewed_at"] = None
            n_new += 1
        else:
            n_keep += 1
    kb["provenance"] = {
        "version": "1.0", "hash_algo": "sha256", "stamped_at": _now(),
        "fields": list(CONTENT_FIELDS), "default_status": DEFAULT_STATUS,
        "policy": "条目须经人工 approve 方为 reviewed；篡改内容会使 content_sha256 不符",
    }
    _save(kb, p)
    return {"ok": True, "total": len(kb.get("entries") or []), "stamped_new": n_new,
            "kept": n_keep, "backup": backup}


def verify(kb=None, path=None):
    """核验：未打标 / 指纹不符（篡改）/ 审核状态统计。"""
    kb = kb if kb is not None else _load(path or KB)
    ents = kb.get("entries") or []
    unstamped, mismatch = [], []
    reviewed = pending = revoked = 0
    for e in ents:
        eid = e.get("id")
        if not e.get("content_sha256"):
            unstamped.append(eid)
        elif e["content_sha256"] != content_hash(e):
            mismatch.append(eid)
        st = e.get("review_status")
        if st == "reviewed":
            reviewed += 1
        elif st == "revoked":
            revoked += 1
        else:
            pending += 1
    ok = not unstamped and not mismatch
    return {"ok": ok, "total": len(ents), "unstamped": unstamped, "mismatch": mismatch,
            "reviewed": reviewed, "pending": pending, "revoked": revoked,
            "provenance": kb.get("provenance"),
            "detail": ("%d 条：已审核 %d / 待人工复核 %d / 已撤销 %d；未打标 %d、指纹不符 %d" % (
                len(ents), reviewed, pending, revoked, len(unstamped), len(mismatch)))}


def approve(entry_id, by, path=None):
    """人工审核通过（须给出审核人）。审核不改内容，只改 review_status。"""
    if not by or not str(by).strip():
        return {"ok": False, "detail": "必须填写审核人 --by"}
    p = path or KB
    kb = _load(p)
    ent = next((e for e in kb.get("entries") or [] if e.get("id") == entry_id), None)
    if not ent:
        return {"ok": False, "detail": "无此条目：%s" % entry_id}
    if ent.get("content_sha256") != content_hash(ent):
        return {"ok": False, "detail": "内容指纹不符（先复核是否被改过）：%s" % entry_id}
    backup = _backup(p)
    ent["review_status"] = "reviewed"
    ent["reviewed_by"] = str(by).strip()
    ent["reviewed_at"] = _now()
    _save(kb, p)
    return {"ok": True, "id": entry_id, "reviewed_by": ent["reviewed_by"], "backup": backup}


def revoke(entry_id, by, path=None):
    if not by or not str(by).strip():
        return {"ok": False, "detail": "必须填写操作人 --by"}
    p = path or KB
    kb = _load(p)
    ent = next((e for e in kb.get("entries") or [] if e.get("id") == entry_id), None)
    if not ent:
        return {"ok": False, "detail": "无此条目：%s" % entry_id}
    backup = _backup(p)
    ent["review_status"] = "revoked"
    ent["reviewed_by"] = str(by).strip()
    ent["reviewed_at"] = _now()
    _save(kb, p)
    return {"ok": True, "id": entry_id, "review_status": "revoked", "backup": backup}


def main():
    ap = argparse.ArgumentParser(description="知识库来源溯源与审核状态")
    ap.add_argument("cmd", choices=["verify", "stamp", "approve", "revoke"])
    ap.add_argument("entry_id", nargs="?", default="")
    ap.add_argument("--by", default="")
    ap.add_argument("--path", default="", help="kb.json 路径（默认 knowledge/kb.json）")
    a = ap.parse_args()
    p = a.path or KB
    if a.cmd == "verify":
        r = verify(path=p)
    elif a.cmd == "stamp":
        r = stamp(path=p)
    elif a.cmd == "approve":
        r = approve(a.entry_id, a.by, path=p)
    else:
        r = revoke(a.entry_id, a.by, path=p)
    print(json.dumps(r, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
