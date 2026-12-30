# -*- coding: utf-8 -*-
"""企业化形态（V4.2）：多租户 + RBAC + 权限审计（哈希链）——单机零依赖 SQLite。

补齐的缺口：此前只有本机单用户。本模块给出「多租户隔离 + 4 角色 RBAC + 审计日志防篡改链」：
  - 租户（tenant）隔离：用户、审计全部按 tenant_id 过滤，跨租户访问一律拒绝；
  - 角色：viewer（只读）/ editor（建模·改图）/ approver（放行签核）/ admin（+管用户）；
  - 令牌：随机 32 字节 hex，仅存 SHA256 摘要（库泄不泄明文）；
  - 审计：每条记录带 prev_hash → hash = SHA256(prev_hash|tenant|user|action|object|detail|ts)，可 verify 查篡改。
  - 默认不启用任何网络监听；需要 HTTP 暴露时由上层网关（反代 + TLS）接入，本模块只提供鉴权/授权原语。
"""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
import time

ROLES = ("viewer", "editor", "approver", "admin")
PERMS = {
    "viewer": {"read"},
    "editor": {"read", "write"},
    "approver": {"read", "write", "approve"},
    "admin": {"read", "write", "approve", "manage"},
}
DEFAULT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_v42_verify", "enterprise.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id INTEGER NOT NULL, name TEXT NOT NULL,
  role TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL,
  UNIQUE(tenant_id, name));
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id INTEGER NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, object TEXT NOT NULL, detail TEXT NOT NULL, ts TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
"""


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _conn(db_path):
    c = sqlite3.connect(os.path.abspath(db_path))
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _h(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def create_tenant(db_path, name):
    c = _conn(db_path)
    try:
        cur = c.execute("INSERT INTO tenants(name, created_at) VALUES (?,?)", (str(name).strip(), _now()))
        c.commit()
        return {"ok": True, "tenant_id": cur.lastrowid, "name": str(name).strip()}
    except sqlite3.IntegrityError:
        row = c.execute("SELECT id FROM tenants WHERE name=?", (str(name).strip(),)).fetchone()
        return {"ok": False, "code": "TENANT_EXISTS", "tenant_id": row["id"] if row else None}
    finally:
        c.close()


def add_user(db_path, tenant_id, name, role):
    if role not in ROLES:
        return {"ok": False, "code": "BAD_ROLE", "detail": "角色只能是 %s" % "/".join(ROLES)}
    c = _conn(db_path)
    try:
        if not c.execute("SELECT 1 FROM tenants WHERE id=?", (int(tenant_id),)).fetchone():
            return {"ok": False, "code": "TENANT_NOT_FOUND"}
        tok = secrets.token_hex(32)
        try:
            cur = c.execute("INSERT INTO users(tenant_id,name,role,token_hash,created_at) VALUES (?,?,?,?,?)",
                            (int(tenant_id), str(name).strip(), role, _h(tok), _now()))
            c.commit()
        except sqlite3.IntegrityError:
            return {"ok": False, "code": "USER_EXISTS"}
        return {"ok": True, "user_id": cur.lastrowid, "tenant_id": int(tenant_id), "name": str(name).strip(),
                "role": role, "token": tok, "note": "token 只在这里返回一次，之后只存 SHA256"}
    finally:
        c.close()


def auth(db_path, token):
    """token → 用户（含 tenant_id / role）；无效返回 None。常量时间比较摘要。"""
    if not token:
        return None
    th = _h(token)
    c = _conn(db_path)
    try:
        for r in c.execute("SELECT id, tenant_id, name, role, token_hash FROM users"):
            if hmac.compare_digest(r["token_hash"], th):
                return {"user_id": r["id"], "tenant_id": r["tenant_id"], "name": r["name"], "role": r["role"]}
        return None
    finally:
        c.close()


def has_perm(user, perm):
    return bool(user) and perm in PERMS.get(user.get("role"), set())


def authorize(db_path, token, perm, action=None, obj="", detail="", tenant_id=None):
    """鉴权 + （通过时）写审计。返回 {ok, code?}；租户不匹配 → CROSS_TENANT_DENIED。"""
    u = auth(db_path, token)
    if not u:
        return {"ok": False, "code": "UNAUTHENTICATED", "detail": "无效令牌"}
    if tenant_id is not None and int(tenant_id) != int(u["tenant_id"]):
        _audit(db_path, u, "deny.cross_tenant", obj, (detail or "")[:500])
        return {"ok": False, "code": "CROSS_TENANT_DENIED", "detail": "租户 %s 的令牌无权访问租户 %s" % (
            u["tenant_id"], tenant_id)}
    if not has_perm(u, perm):
        _audit(db_path, u, "deny." + (action or perm), obj, (detail or "")[:500])
        return {"ok": False, "code": "FORBIDDEN", "detail": "角色 %s 无 %s 权限" % (u["role"], perm)}
    if action:
        _audit(db_path, u, action, obj, (detail or "")[:500])
    return {"ok": True, "user": u}


def _last_hash(c, tenant_id):
    r = c.execute("SELECT hash FROM audit WHERE tenant_id=? ORDER BY id DESC LIMIT 1", (int(tenant_id),)).fetchone()
    return r["hash"] if r else "GENESIS"


def _audit(db_path, u, action, obj, detail):
    c = _conn(db_path)
    try:
        prev = _last_hash(c, u["tenant_id"])
        ts = _now()
        raw = "|".join([prev, str(u["tenant_id"]), u["name"], action, str(obj), detail, ts])
        h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        c.execute("INSERT INTO audit(tenant_id,actor,action,object,detail,ts,prev_hash,hash) VALUES (?,?,?,?,?,?,?,?)",
                  (int(u["tenant_id"]), u["name"], action, str(obj), detail, ts, prev, h))
        c.commit()
    finally:
        c.close()


def get_audit(db_path, tenant_id, limit=100):
    c = _conn(db_path)
    try:
        rows = c.execute("SELECT id,tenant_id,actor,action,object,detail,ts,prev_hash,hash FROM audit "
                         "WHERE tenant_id=? ORDER BY id DESC LIMIT ?", (int(tenant_id), int(limit))).fetchall()
        return [dict(r) for r in rows]
    finally:
        c.close()


def verify_audit_chain(db_path, tenant_id):
    """重算哈希链：任一条被改/删/插 → ok=False 并给出 break_at。"""
    c = _conn(db_path)
    try:
        rows = c.execute("SELECT * FROM audit WHERE tenant_id=? ORDER BY id ASC", (int(tenant_id),)).fetchall()
        prev = "GENESIS"
        for r in rows:
            raw = "|".join([prev, str(r["tenant_id"]), r["actor"], r["action"], r["object"], r["detail"], r["ts"]])
            h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            if r["prev_hash"] != prev or r["hash"] != h:
                return {"ok": False, "n": len(rows), "break_at": r["id"]}
            prev = r["hash"]
        return {"ok": True, "n": len(rows), "head": prev}
    finally:
        c.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="企业形态：多租户 + RBAC + 审计哈希链")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-demo")
    v = sub.add_parser("verify"); v.add_argument("tenant_id", type=int); v.add_argument("--db", default=DEFAULT_DB)
    a = sub.add_parser("audit"); a.add_argument("tenant_id", type=int); a.add_argument("--db", default=DEFAULT_DB)
    x = ap.parse_args(argv)
    db = getattr(x, "db", DEFAULT_DB)
    if x.cmd == "verify":
        r = verify_audit_chain(db, x.tenant_id)
        print(json.dumps(r, ensure_ascii=False)); return 0 if r["ok"] else 2
    if x.cmd == "audit":
        print(json.dumps(get_audit(db, x.tenant_id), ensure_ascii=False, indent=1)); return 0
    if x.cmd == "init-demo":
        os.makedirs(os.path.dirname(db), exist_ok=True)
        t = create_tenant(db, "demo")
        admin = add_user(db, t["tenant_id"], "admin1", "admin")
        print(json.dumps({"tenant": t, "admin_token": admin.get("token")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
