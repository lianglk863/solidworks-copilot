# -*- coding: utf-8 -*-
"""交付新鲜度门禁（V3.1）：旧文件拒绝交付。

借鉴 wzyn20051216/solidworks-automation-skill 的「交付新鲜度门禁」：
- 本轮运行开始时对输出目录做一次快照（文件 → 字节数 / mtime / sha256）；
- 结束时重扫：凡是「本轮运行前就存在、且本轮没被重写」的文件 → 判为过期产物（STALE_ARTIFACT），
  拒绝交付（blocking），不把上一轮/别人的旧文件当成本轮成果交出去；
- 同时生成 artifacts.json 落盘清单（路径、大小、mtime、sha256），交付物可逐一追溯；
- verify_manifest() 可事后回读清单，发现缺件/被篡改。
"""
import datetime
import json
import os

from trust import sha256_file

MANIFEST_NAME = "artifacts.json"
STATUS_NAMES = ("delivery_status.json", "delivery_blocked.json")
# 这些文件属于「本轮运行/门禁自身的过程记录」，不纳入交付清单比对
EXCLUDE_NAMES = {MANIFEST_NAME} | set(STATUS_NAMES)


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def snapshot(out_dir, exclude=None):
    """目录快照：{相对路径(posix): {bytes, mtime, sha256}}；目录不存在返回 {}。"""
    ex = EXCLUDE_NAMES if exclude is None else set(exclude)
    snap = {}
    if not out_dir or not os.path.isdir(out_dir):
        return snap
    for base, _dirs, files in os.walk(out_dir):
        for fn in sorted(files):
            p = os.path.join(base, fn)
            rel = os.path.relpath(p, out_dir).replace("\\", "/")
            if rel in ex or fn.startswith("~$"):
                continue
            try:
                st = os.stat(p)
                snap[rel] = {"bytes": st.st_size, "mtime": round(st.st_mtime, 3),
                             "sha256": sha256_file(p)}
            except OSError:
                continue
    return snap


def manifest(out_dir, exclude=None, meta=None):
    """生成本轮交付清单 dict（不落盘）。"""
    ex = EXCLUDE_NAMES if exclude is None else set(exclude)
    arts = []
    for rel, info in sorted(snapshot(out_dir, exclude=ex).items()):
        d = {"path": rel, "bytes": info["bytes"], "sha256": info["sha256"],
             "mtime": datetime.datetime.fromtimestamp(info["mtime"]).isoformat(timespec="seconds")}
        arts.append(d)
    out = {"generated_at": _now(), "count": len(arts), "artifacts": arts}
    if meta:
        out["meta"] = meta
    return out


def write_manifest(out_dir, meta=None):
    """把 artifacts.json 写到输出目录并返回 manifest dict。"""
    m = manifest(out_dir, meta=meta)
    with open(os.path.join(out_dir, MANIFEST_NAME), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    return m


def check(out_dir, before=None, run_start=None, slack_s=2.0):
    """新鲜度判定。

    before: 本轮开始前 snapshot(out_dir)；run_start: 本轮开始时间戳（time.time()）。
    判定过期（stale）两条同时成立才算：
      1) 文件在本轮开始前已存在（在 before 中）；
      2) 本轮结束时其内容 sha256 与开始前完全一致且 mtime 没有更新（没被本轮重写）。
    另外：mtime 早于 run_start - slack_s 的文件也记为旧时间戳（old_mtime），提示时钟/复制异常。
    """
    if not out_dir or not os.path.isdir(out_dir):
        return {"ok": False, "checked": 0, "stale": [], "old_mtime": [],
                "code": "NO_OUTPUT_DIR", "detail": "输出目录不存在：%s" % out_dir}
    before = before or {}
    after = snapshot(out_dir)
    if not after:
        return {"ok": False, "checked": 0, "stale": [], "old_mtime": [],
                "code": "NO_ARTIFACTS", "detail": "输出目录为空，没有任何可交付文件"}
    stale, old_mtime = [], []
    for rel, info in sorted(after.items()):
        b = before.get(rel)
        if b and b.get("sha256") == info["sha256"] and abs(info["mtime"] - b["mtime"]) < 0.01:
            stale.append(rel)  # 本轮未重写的旧文件
            continue
        if run_start is not None and info["mtime"] < run_start - slack_s:
            old_mtime.append(rel)
    if stale:
        return {"ok": False, "checked": len(after), "stale": stale, "old_mtime": old_mtime,
                "code": "STALE_ARTIFACT",
                "detail": "发现 %d 个本轮未重写的旧文件（拒绝交付）：%s" % (
                    len(stale), "、".join(stale[:8]) + (" …" if len(stale) > 8 else ""))}
    if old_mtime:
        return {"ok": False, "checked": len(after), "stale": [], "old_mtime": old_mtime,
                "code": "STALE_ARTIFACT",
                "detail": "发现 %d 个时间戳早于本轮运行的文件（拒绝交付）：%s" % (
                    len(old_mtime), "、".join(old_mtime[:8]) + (" …" if len(old_mtime) > 8 else ""))}
    return {"ok": True, "checked": len(after), "stale": [], "old_mtime": [],
            "code": None, "detail": "全部 %d 个产物均为本轮新写" % len(after)}


def verify_manifest(out_dir, manifest_rel=MANIFEST_NAME):
    """回读 artifacts.json 核对：缺件（missing）/ 字节或 sha256 不符（tampered）。"""
    mp = os.path.join(out_dir, manifest_rel)
    if not os.path.isfile(mp):
        return {"ok": False, "code": "NO_MANIFEST", "count": 0, "missing": [], "tampered": [],
                "detail": "缺少交付清单：%s" % manifest_rel}
    with open(mp, "r", encoding="utf-8") as f:
        m = json.load(f)
    arts = m.get("artifacts") or []
    missing, tampered = [], []
    for a in arts:
        rel = a.get("path")
        p = os.path.join(out_dir, rel.replace("/", os.sep)) if rel else ""
        if not rel or not os.path.isfile(p):
            missing.append(rel)
            continue
        try:
            if os.path.getsize(p) != a.get("bytes") or sha256_file(p) != a.get("sha256"):
                tampered.append(rel)
        except OSError:
            missing.append(rel)
    ok = not missing and not tampered
    return {"ok": ok, "code": None if ok else ("MANIFEST_MISSING" if missing else "MANIFEST_TAMPERED"),
            "count": len(arts), "missing": missing, "tampered": tampered,
            "detail": "清单 %d 项全部一致" % len(arts) if ok else "缺件 %d、被改 %d" % (len(missing), len(tampered))}


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "verify":
        print(json.dumps(verify_manifest(sys.argv[2]), ensure_ascii=False, indent=1))
    else:
        print("用法：python freshness.py verify <out_dir>")
