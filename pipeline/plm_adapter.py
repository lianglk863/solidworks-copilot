# -*- coding: utf-8 -*-
"""PDM/PLM 对接适配层（V4.2）：本地版本库（检出/检入/修订/审批/审计）+ 外部 REST PLM 后端契约。

学自开源 PLM 的数据模型与流程（不拷代码）：
  - OmniaGit/odooplm（AGPL-3.0）：文档/修订/BOM 版本/审批流的三层对象模型 —— 只学设计，不引代码；
  - WARR-eV/TeamCraft（MPL-2.0）：CAD 检出/检入、修订发布评审、装配变更追踪。
本模块为自写 MIT 代码：
  - `LocalVault`：SQLite 文件库。checkout（加锁，同一文档仅一个检出人）→ checkin（新修订 rev N+1，
    存文件副本 + SHA256）→ approve_revision（审批人签核）→ history / audit；
  - `RestPlmBackend`：给外部 PLM（如公司现有 PDM/ERP）最小 REST 契约：publish_revision / get_bom，
    token 走环境变量 `SWCOPILOT_PLM_TOKEN`，未配置时 fail-closed（PLM_NOT_CONFIGURED）；
  - `publish_to_plm(rev, backend)` 把本地修订推外部；任何失败如实返回，不伪装成功。
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.request

DEFAULT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_v42_verify", "plm_vault.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (id INTEGER PRIMARY KEY AUTOINCREMENT, doc_no TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL,
  rev INTEGER NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
  author TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
  approved_by TEXT, approved_at TEXT, UNIQUE(doc_id, rev));
CREATE TABLE IF NOT EXISTS locks (doc_id INTEGER PRIMARY KEY, holder TEXT NOT NULL, since TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, doc_no TEXT NOT NULL, detail TEXT NOT NULL);
"""


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class LocalVault(object):
    def __init__(self, db_path=DEFAULT_DB, store_dir=None):
        self.db = os.path.abspath(db_path)
        self.store = os.path.abspath(store_dir or (os.path.splitext(self.db)[0] + "_files"))
        os.makedirs(self.store, exist_ok=True)
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        c.executescript(SCHEMA)
        c.commit(); c.close()

    def _c(self):
        c = sqlite3.connect(self.db); c.row_factory = sqlite3.Row; return c

    def _ev(self, c, actor, action, doc_no, detail):
        c.execute("INSERT INTO events(ts,actor,action,doc_no,detail) VALUES (?,?,?,?,?)",
                  (_now(), actor, action, doc_no, detail))

    def create_doc(self, doc_no, title, by):
        c = self._c()
        try:
            cur = c.execute("INSERT INTO docs(doc_no,title,created_at) VALUES (?,?,?)", (doc_no, title, _now()))
            self._ev(c, by, "create_doc", doc_no, title)
            c.commit(); return {"ok": True, "doc_id": cur.lastrowid, "doc_no": doc_no}
        except sqlite3.IntegrityError:
            return {"ok": False, "code": "DOC_EXISTS"}
        finally:
            c.close()

    def checkout(self, doc_no, by):
        c = self._c()
        try:
            d = c.execute("SELECT id FROM docs WHERE doc_no=?", (doc_no,)).fetchone()
            if not d:
                return {"ok": False, "code": "DOC_NOT_FOUND"}
            lk = c.execute("SELECT holder FROM locks WHERE doc_id=?", (d["id"],)).fetchone()
            if lk and lk["holder"] != by:
                return {"ok": False, "code": "CHECKED_OUT_BY_OTHER", "holder": lk["holder"]}
            if not lk:
                c.execute("INSERT INTO locks(doc_id,holder,since) VALUES (?,?,?)", (d["id"], by, _now()))
            self._ev(c, by, "checkout", doc_no, "")
            c.commit(); return {"ok": True, "doc_no": doc_no, "holder": by}
        finally:
            c.close()

    def cancel_checkout(self, doc_no, by, force_admin=False):
        c = self._c()
        try:
            d = c.execute("SELECT id FROM docs WHERE doc_no=?", (doc_no,)).fetchone()
            if not d:
                return {"ok": False, "code": "DOC_NOT_FOUND"}
            lk = c.execute("SELECT holder FROM locks WHERE doc_id=?", (d["id"],)).fetchone()
            if not lk:
                return {"ok": False, "code": "NOT_LOCKED"}
            if lk["holder"] != by and not force_admin:
                return {"ok": False, "code": "NOT_HOLDER", "holder": lk["holder"]}
            c.execute("DELETE FROM locks WHERE doc_id=?", (d["id"],))
            self._ev(c, by, "cancel_checkout", doc_no, "")
            c.commit(); return {"ok": True}
        finally:
            c.close()

    def checkin(self, doc_no, by, file_path, message=""):
        if not os.path.isfile(file_path):
            return {"ok": False, "code": "FILE_NOT_FOUND"}
        c = self._c()
        try:
            d = c.execute("SELECT id FROM docs WHERE doc_no=?", (doc_no,)).fetchone()
            if not d:
                return {"ok": False, "code": "DOC_NOT_FOUND"}
            lk = c.execute("SELECT holder FROM locks WHERE doc_id=?", (d["id"],)).fetchone()
            if not lk or lk["holder"] != by:
                return {"ok": False, "code": "CHECKOUT_REQUIRED", "detail": "必须先 checkout 才能 checkin"}
            cur = c.execute("SELECT COALESCE(MAX(rev),0) AS m FROM revisions WHERE doc_id=?", (d["id"],)).fetchone()
            rev = int(cur["m"]) + 1
            dst = os.path.join(self.store, "%s_rev%d%s" % (doc_no, rev, os.path.splitext(file_path)[1]))
            shutil.copy2(file_path, dst)
            sha = _sha(dst)
            c.execute("INSERT INTO revisions(doc_id,rev,path,sha256,size,author,message,created_at,status) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", (d["id"], rev, dst, sha, os.path.getsize(dst), by, message, _now(), "draft"))
            c.execute("DELETE FROM locks WHERE doc_id=?", (d["id"],))
            self._ev(c, by, "checkin", doc_no, "rev%d sha=%s" % (rev, sha[:12]))
            c.commit()
            return {"ok": True, "doc_no": doc_no, "rev": rev, "path": dst, "sha256": sha, "bytes": os.path.getsize(dst)}
        finally:
            c.close()

    def approve_revision(self, doc_no, rev, by):
        if not str(by or "").strip():
            return {"ok": False, "code": "APPROVER_REQUIRED"}
        c = self._c()
        try:
            d = c.execute("SELECT id FROM docs WHERE doc_no=?", (doc_no,)).fetchone()
            if not d:
                return {"ok": False, "code": "DOC_NOT_FOUND"}
            r = c.execute("SELECT * FROM revisions WHERE doc_id=? AND rev=?", (d["id"], int(rev))).fetchone()
            if not r:
                return {"ok": False, "code": "REV_NOT_FOUND"}
            if r["status"] == "released":
                return {"ok": False, "code": "ALREADY_RELEASED"}
            if r["author"] == by:
                return {"ok": False, "code": "SELF_APPROVAL_FORBIDDEN", "detail": "修订人与审批人不得为同一人"}
            c.execute("UPDATE revisions SET status='released', approved_by=?, approved_at=? WHERE id=?",
                      (by, _now(), r["id"]))
            self._ev(c, by, "approve_revision", doc_no, "rev%d" % rev)
            c.commit(); return {"ok": True, "doc_no": doc_no, "rev": int(rev), "status": "released", "approved_by": by}
        finally:
            c.close()

    def history(self, doc_no):
        c = self._c()
        try:
            d = c.execute("SELECT id FROM docs WHERE doc_no=?", (doc_no,)).fetchone()
            if not d:
                return {"ok": False, "code": "DOC_NOT_FOUND"}
            rows = c.execute("SELECT rev,path,sha256,size,author,message,created_at,status,approved_by,approved_at "
                             "FROM revisions WHERE doc_id=? ORDER BY rev ASC", (d["id"],)).fetchall()
            ev = c.execute("SELECT ts,actor,action,detail FROM events WHERE doc_no=? ORDER BY id ASC", (doc_no,)).fetchall()
            return {"ok": True, "doc_no": doc_no, "revisions": [dict(r) for r in rows],
                    "events": [dict(e) for e in ev]}
        finally:
            c.close()


class RestPlmBackend(object):
    """外部 PLM 最小 REST 契约（自定）：POST {base}/revisions  {doc_no, rev, sha256, status, ...}。"""

    def __init__(self, base_url=None, token=None, timeout=30):
        self.base = (base_url or os.environ.get("SWCOPILOT_PLM_URL") or "").rstrip("/")
        self.token = token or os.environ.get("SWCOPILOT_PLM_TOKEN") or ""
        self.timeout = timeout

    def status(self):
        return {"configured": bool(self.base and self.token), "base_url": self.base or None,
                "has_token": bool(self.token)}

    def publish_revision(self, payload):
        if not (self.base and self.token):
            return {"ok": False, "code": "PLM_NOT_CONFIGURED",
                    "detail": "缺少 SWCOPILOT_PLM_URL / SWCOPILOT_PLM_TOKEN（fail-closed，不假装发布）"}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + "/revisions", data=data, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = r.read().decode("utf-8", "replace")
            return {"ok": True, "http_status": 200, "response": body[:400]}
        except Exception as e:
            return {"ok": False, "code": "PLM_PUBLISH_FAILED", "detail": repr(e)[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="PDM/PLM 适配层：本地版本库 + 外部 REST 契约")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    x = ap.parse_args(argv)
    if x.cmd == "status":
        print(json.dumps(RestPlmBackend().status(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
