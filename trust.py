# -*- coding: utf-8 -*-
"""统一状态词表 + 结构化 Trace（V3.1）。

借鉴：
- almightyshui/Mechanical-AI-Skill 的统一状态词表 ok / needs_input / deck_only / failed
  （绝不编造数据：没有 SolidWorks 就降级 deck_only，不伪造「全部通过」）；
- wzyn20051216/solidworks-automation-skill 的结构化 Trace 与 CAPABILITY_GAP。

本模块只做纯函数与内存对象，不依赖 SolidWorks。
状态语义：
    ok         全部判定通过，可交付
    needs_input 有警示/待人工复核/缺参数，需补信息或人工确认后才算完成
    deck_only  降级模式：只给出文档/手动步骤（如 SW 不可用），没有真实建模产物
    failed     有阻断性错误（校验失败/门禁不通过/产物过期/工具异常）
"""
import datetime
import hashlib
import json
import time

STATUSES = ("ok", "needs_input", "deck_only", "failed")
STATUS_CN = {"ok": "通过", "needs_input": "需补充/人工复核", "deck_only": "降级仅文档", "failed": "失败"}
CODE_CAPABILITY_GAP = "CAPABILITY_GAP"


def from_bool(ok):
    return "ok" if ok else "failed"


def from_overall(overall):
    """把 pass/warn/fail/manual/ng/partial 类旧字段映射到统一状态词表。"""
    o = str(overall or "").lower()
    if o in ("pass", "ok", "all_passed"):
        return "ok"
    if o in ("fail", "failed", "ng"):
        return "failed"
    if o in ("warn", "manual", "partial", "needs_input"):
        return "needs_input"
    return "needs_input"


def from_legacy(result):
    """根据工具返回 dict 的旧字段推导 status（不改原 dict）。"""
    if not isinstance(result, dict):
        return "failed"
    if result.get("status") in STATUSES:
        return result["status"]
    if result.get("need_confirm"):
        return "needs_input"
    return "ok" if result.get("ok") else "failed"


def normalize(status):
    s = str(status or "").lower()
    if s in STATUSES:
        return s
    return from_overall(s)


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def sha256_obj(obj):
    """对任意可 JSON 化对象算稳定指纹（键排序、无空格）。"""
    try:
        s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        s = str(obj)
    return sha256_text(s)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_sw_unavailable(exc):
    """判断异常是否属于「连不上 SolidWorks」→ 可降级 deck_only 而非 failed。"""
    t = str(exc).lower()
    keys = ("solidworks", "sldworks", "rpc", "win32com", "com 只能", "coinitialize",
            "没有检测到正在运行", "连不上", "activeobject")
    return any(k in t for k in keys)


class Trace:
    """轻量结构化执行轨迹：每一步记 name / status / 耗时 / 输入指纹 / 说明。

    适用于任何 pipeline / 工具链；to_dict() 可 JSON 落盘，供事后追责与复盘。
    """

    def __init__(self, run_id=None, producer="runner"):
        self.run_id = run_id or ("run_%s" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        self.producer = producer
        self.started_at = datetime.datetime.now().isoformat(timespec="seconds")
        self.t0 = time.time()
        self.steps = []

    def add(self, name, status="ok", elapsed_s=None, detail=None, inputs=None):
        st = normalize(status)
        self.steps.append({
            "seq": len(self.steps) + 1, "name": name, "status": st,
            "elapsed_ms": int(round((elapsed_s or 0.0) * 1000)),
            "inputs_sha256": sha256_obj(inputs) if inputs is not None else None,
            "detail": detail,
        })
        return st

    class _Span(object):
        def __init__(self, trace, name, inputs):
            self.trace, self.name, self.inputs = trace, name, inputs
            self.status, self.detail, self.t = "ok", None, time.time()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            if exc is not None:
                self.status, self.detail = "failed", repr(exc)[:500]
            self.trace.add(self.name, self.status, time.time() - self.t, self.detail, self.inputs)
            return False  # 不吞异常，由调用方决定是否降级

    def span(self, name, inputs=None):
        return Trace._Span(self, name, inputs)

    def to_dict(self):
        failed = [s for s in self.steps if s["status"] == "failed"]
        return {
            "run_id": self.run_id, "producer": self.producer, "started_at": self.started_at,
            "total_ms": int(round((time.time() - self.t0) * 1000)),
            "total_steps": len(self.steps), "failed_steps": len(failed),
            "status": "failed" if failed else "ok",
            "steps": list(self.steps),
        }

    def write(self, path):
        d = self.to_dict()
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        return d

    def summary(self):
        d = self.to_dict()
        return "trace %s：%d 步，失败 %d，总耗时 %.2f s" % (
            d["run_id"], d["total_steps"], d["failed_steps"], d["total_ms"] / 1000.0)
