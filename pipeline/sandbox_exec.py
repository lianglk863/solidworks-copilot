# -*- coding: utf-8 -*-
"""隔离沙箱执行模型输出的 CadQuery 源码（V3.10，承接翻译器覆盖不到的模型输出）。

合规链路（不跳门禁）：
  AST 白名单预检（宿主，纯静态）→ 独立子进程 `-I` 隔离模式 + 临时 cwd + 最小环境变量
  + 超时强杀 → 沙箱子进程内再复查一遍 AST、受限 builtins/导入（仅 cadquery、math）
  → 执行 → 导出 STEP → 回交宿主 OCP 内核复检（cad_candidate.kernel_check_step）
  → 仍须过视觉判官与人工确认（auto_release_allowed=False）。

诚实边界（写进返回值 isolation 字段）：
  - level="process_guarded"：进程隔离 + 静态检查 + 受限运行环境；**不是容器/VM 级隔离**；
  - network_isolated=False：本机无 Docker/无网络命名空间，无法保证子进程不能联网；
  - filesystem_isolated=False：子进程以当前用户运行，静态白名单已禁止 open/exec/import os，
    但非 OS 级文件系统隔离；需要强隔离时请部署 Docker 侧（--network=none）。
  - 本机 CadQuery 与 OCP 8.0.1 不兼容，执行引擎为 OCP 直连垫片 `_cq_shim`（支持
    box/cylinder/sphere/circle/rect/extrude/cutBlind/cutThruAll/cut/union/faces(>Z/<Z)/
    workplane/translate/val），其它构造如实返回 CQ_SHIM_UNSUPPORTED。
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "_sandbox_exec_worker.py")
MAX_CODE_CHARS = 20000
MAX_AST_NODES = 4000
DEFAULT_TIMEOUT = 30

ALLOWED_IMPORTS = ("cadquery", "math")
FORBIDDEN_NAMES = frozenset([
    "open", "exec", "eval", "compile", "__import__", "input", "globals", "locals",
    "vars", "getattr", "setattr", "delattr", "type", "object", "memoryview",
    "breakpoint", "exit", "quit", "help", "dir", "super", "classmethod", "staticmethod",
    "__builtins__", "__loader__", "__spec__", "__name__", "__doc__", "__file__",
])
FORBIDDEN_NODES = (ast.With, ast.AsyncWith, ast.AsyncFunctionDef, ast.AsyncFor,
                   ast.Global, ast.Nonlocal, ast.Try)


def _node_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def review_code(code, max_chars=MAX_CODE_CHARS):
    """纯静态 AST 白名单检查；不执行、不编译运行。返回 {ok, violations[], nodes}."""
    violations = []

    def bad(code_, msg, lineno=None):
        violations.append({"code": code_, "message": msg, "line": lineno})

    if not isinstance(code, str) or not code.strip():
        bad("EMPTY_CODE", "源码为空")
        return {"ok": False, "violations": violations, "nodes": 0}
    if len(code) > max_chars:
        bad("CODE_TOO_LONG", "源码长度 %d > %d" % (len(code), max_chars))
        return {"ok": False, "violations": violations, "nodes": 0}
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as e:
        bad("SYNTAX_ERROR", "语法错误：%s" % e.msg, e.lineno)
        return {"ok": False, "violations": violations, "nodes": 0}
    except (RecursionError, MemoryError):
        bad("AST_TOO_DEEP", "嵌套过深")
        return {"ok": False, "violations": violations, "nodes": 0}
    nodes = 0
    for node in ast.walk(tree):
        nodes += 1
        if nodes > MAX_AST_NODES:
            bad("AST_TOO_LARGE", "AST 节点数 > %d" % MAX_AST_NODES)
            return {"ok": False, "violations": violations, "nodes": nodes}
        if isinstance(node, FORBIDDEN_NODES):
            bad("FORBIDDEN_STATEMENT", "禁止的语句 %s" % type(node).__name__,
                getattr(node, "lineno", None))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    bad("FORBIDDEN_IMPORT", "禁止导入 %s" % a.name, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module or node.module.split(".")[0] not in ALLOWED_IMPORTS:
                bad("FORBIDDEN_IMPORT", "禁止 from %s import" % (node.module or "."), node.lineno)
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                bad("FORBIDDEN_ATTRIBUTE", "禁止访问下划线属性 .%s" % node.attr, node.lineno)
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES or node.id.startswith("__"):
                bad("FORBIDDEN_NAME", "禁止使用名称 %s" % node.id, node.lineno)
        elif isinstance(node, ast.FunctionDef):
            # 允许函数定义（纯计算辅助），但不允许装饰器
            if node.decorator_list:
                bad("FORBIDDEN_DECORATOR", "禁止装饰器", node.lineno)
    return {"ok": not violations, "violations": violations[:20], "nodes": nodes}


def sandbox_info():
    """沙箱能力自述（诚实标注隔离级别）。"""
    return {
        "ok": True,
        "engine": "ocp_cq_shim_v1（本机 CadQuery 与 OCP 8.0.1 不兼容，改用 OCP 直连垫片）",
        "isolation": {
            "level": "process_guarded",
            "container": False,
            "network_isolated": False,
            "filesystem_isolated": False,
            "mechanisms": ["独立子进程 + python -I 隔离模式", "临时工作目录 cwd",
                           "最小环境变量（无代理/无 PYTHONPATH）", "超时强杀",
                           "宿主+子进程双重 AST 白名单", "受限 builtins 与导入白名单",
                           "执行后回交宿主 OCP 内核复检 STEP"],
        },
        "limits": [
            "非容器级隔离：无网络命名空间，无法保证子进程不发起网络连接（静态白名单已禁止导入 os/socket/urllib）",
            "生产强隔离请用容器（--network=none --read-only --memory=1g --pids-limit=64）运行同一 worker",
            "执行引擎为 OCP 垫片子集，未实现 fillet/chamfer/rotate/holes/非 XY 平面，遇到返回 CQ_SHIM_UNSUPPORTED",
        ],
    }


def _child_env(tmpdir):
    env = {"TEMP": tmpdir, "TMP": tmpdir, "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
           "WINDIR": os.environ.get("WINDIR", ""), "PATH": os.environ.get("PATH", ""),
           "PYTHONIOENCODING": "utf-8"}
    return {k: v for k, v in env.items() if v != ""}


def execute_cadquery(code, out_dir=None, name="sandbox", timeout=DEFAULT_TIMEOUT):
    """在受限子进程执行 CadQuery 源码 → STEP；返回结构化结果（含隔离自述与内核复检）。"""
    t0 = time.time()
    out_dir = os.path.abspath(out_dir or os.path.join(os.getcwd(), "_sandbox_out"))
    os.makedirs(out_dir, exist_ok=True)
    rv = review_code(code)
    if not rv["ok"]:
        v = rv["violations"][0]
        return {"ok": False, "status": "rejected", "code": "SANDBOX_CODE_REJECTED",
                "violation": v, "review": rv, "auto_release_allowed": False,
                "isolation": sandbox_info()["isolation"],
                "text": "沙箱静态预检拒绝（%s）：%s" % (v["code"], v["message"])}
    if not os.path.isfile(WORKER):
        return {"ok": False, "status": "failed", "code": "SANDBOX_WORKER_MISSING",
                "text": "缺少沙箱 worker：%s" % WORKER, "auto_release_allowed": False}
    step_path = os.path.join(out_dir, name + ".step")
    tmpdir = tempfile.mkdtemp(prefix="sbx_")
    in_path = os.path.join(tmpdir, "in.json")
    out_path = os.path.join(tmpdir, "out.json")
    payload = {"code": code, "out_step": step_path, "timeout_s": timeout}
    try:
        with open(in_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        try:
            cp = subprocess.run([sys.executable, "-I", WORKER, in_path, out_path],
                                cwd=tmpdir, env=_child_env(tmpdir), capture_output=True,
                                text=True, encoding="utf-8", errors="replace",
                                timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"ok": False, "status": "failed", "code": "SANDBOX_TIMEOUT",
                    "timeout_s": timeout, "elapsed_ms": int((time.time() - t0) * 1000),
                    "auto_release_allowed": False, "isolation": sandbox_info()["isolation"],
                    "text": "沙箱执行超时（%ss）已强杀" % timeout}
        child = None
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 2:
            try:
                with open(out_path, "r", encoding="utf-8") as f:
                    child = json.load(f)
            except Exception as e:
                child = {"ok": False, "code": "SANDBOX_BAD_OUTPUT", "text": repr(e)}
        if child is None:
            return {"ok": False, "status": "failed", "code": "SANDBOX_CRASHED",
                    "returncode": cp.returncode,
                    "stderr": (cp.stderr or "")[-600:], "auto_release_allowed": False,
                    "isolation": sandbox_info()["isolation"],
                    "text": "沙箱子进程异常退出（exit=%s）未产出结果" % cp.returncode}
        if not child.get("ok"):
            return {"ok": False, "status": "rejected", "code": child.get("code") or "SANDBOX_EXEC_FAILED",
                    "error": child.get("error"), "engine": child.get("engine"),
                    "elapsed_ms": child.get("elapsed_ms"), "auto_release_allowed": False,
                    "isolation": sandbox_info()["isolation"],
                    "text": "沙箱执行失败：%s %s" % (child.get("code"), child.get("error") or "")}
        step = child.get("step") or step_path
        if not os.path.isfile(step) or os.path.getsize(step) < 200:
            return {"ok": False, "status": "rejected", "code": "SANDBOX_STEP_MISSING",
                    "auto_release_allowed": False, "isolation": sandbox_info()["isolation"],
                    "text": "沙箱报告成功但 STEP 不存在或过小"}
        try:
            from . import cad_candidate
        except ImportError:
            import cad_candidate
        kc = cad_candidate.kernel_check_step(step)
        ok = bool(kc.get("ok"))
        return {"ok": ok, "status": "ok" if ok else "rejected",
                "code": None if ok else "SANDBOX_STEP_INVALID",
                "step": step, "engine": child.get("engine"), "stats": child.get("stats"),
                "kernel": kc, "review": {"nodes": rv["nodes"]},
                "isolation": sandbox_info()["isolation"],
                "elapsed_ms": int((time.time() - t0) * 1000),
                "auto_release_allowed": False,
                "text": ("沙箱执行成功：STEP %.1f mm³ 经 OCP 内核复检有效（进程级隔离，非容器；"
                         "仍须视觉判官与人工确认）"
                         % float(kc.get("volume_mm3") or (child.get("stats") or {}).get("volume_mm3") or 0.0))
                        if ok else ("沙箱产出 STEP 未过内核复检：%s" % kc.get("code"))}
    finally:
        for p in (in_path, out_path):
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass


if __name__ == "__main__":
    print(json.dumps(sandbox_info(), ensure_ascii=False, indent=2))
