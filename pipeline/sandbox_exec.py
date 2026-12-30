# -*- coding: utf-8 -*-
"""隔离沙箱执行模型输出的 CadQuery 源码（V3.10 子进程 → V3.13 可选 Docker 容器强隔离）。

合规链路（不跳门禁）：
  AST 白名单预检（宿主，纯静态）→ 隔离执行（二选一）：
    - process（默认）：独立子进程 `-I` 隔离模式 + 临时 cwd + 最小环境变量 + 超时强杀；
    - docker（V3.13）：容器 `--network=none --read-only --memory=1g --pids-limit=64
      --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534` 运行同一 worker；
  → 沙箱子进程内再复查一遍 AST、受限 builtins/导入（仅 cadquery、math）
  → 执行 → 导出 STEP → 回交宿主 OCP 内核复检（cad_candidate.kernel_check_step）
  → 仍须视觉判官与人工确认（auto_release_allowed=False）。

诚实边界（写进返回值 isolation 字段）：
  - process 模式：level="process_guarded"，container=False，network_isolated=False，
    filesystem_isolated=False —— 只是进程隔离 + 静态检查 + 受限运行环境；
  - docker 模式（需 PATH 有 docker 且镜像在位，默认 sw-sandbox:py312-ocp801，可用环境变量
    SW_SANDBOX_DOCKER_IMAGE 覆盖）：level="container"，container=True，
    network_isolated=True，filesystem_isolated=True；显式要求 docker 但不可用时 fail-closed
    返回 SANDBOX_DOCKER_UNAVAILABLE / SANDBOX_DOCKER_IMAGE_MISSING，不静默降级；
    isolation="auto" 才在 docker 不可用时回退 process 并在 isolation 字段如实标注；
  - 本机 CadQuery 与 OCP 8.0.1 不兼容，执行引擎为 OCP 直连垫片 `_cq_shim`（支持
    box/cylinder/sphere/circle/rect/extrude/cutBlind/cutThruAll/cut/union/faces(>Z/<Z)/
    workplane/translate/val），其它构造如实返回 CQ_SHIM_UNSUPPORTED。
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "_sandbox_exec_worker.py")
MAX_CODE_CHARS = 20000
MAX_AST_NODES = 4000
DEFAULT_TIMEOUT = 30

DOCKER_IMAGE_ENV = "SW_SANDBOX_DOCKER_IMAGE"
DEFAULT_DOCKER_IMAGE = "sw-sandbox:py312-ocp801"
CONTAINER_PIPELINE = "/app/pipeline"
CONTAINER_WORKDIR = "/work"
CONTAINER_FLAGS = (
    "--rm",
    "--network=none",
    "--read-only",
    "--memory=1g",
    "--memory-swap=1g",
    "--pids-limit=64",
    "--cpus=1",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--user", "65534:65534",
    "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
)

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


def docker_image():
    """当前配置的沙箱镜像（环境变量 SW_SANDBOX_DOCKER_IMAGE 可覆盖）。"""
    return os.environ.get(DOCKER_IMAGE_ENV) or DEFAULT_DOCKER_IMAGE


def _docker_cli():
    """返回 (cli_argv, wsl_distro)；Windows PATH 无 docker 时自动探测 WSL2 内 docker。"""
    exe = shutil.which("docker")
    if exe:
        return [exe], None
    if os.name == "nt":
        wsl = shutil.which("wsl")
        if wsl:
            distro = os.environ.get("SW_SANDBOX_WSL_DISTRO", "Ubuntu")
            return [wsl, "-d", distro, "--", "docker"], distro
    return None, None


def _win_to_wsl(path):
    """把 Windows 挂载路径转成 WSL 路径（C:/... → /mnt/c/...）。"""
    p = str(path).replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:]
    return p


def docker_status(image=None):
    """探测 docker CLI 与镜像可用性；不做任何修改性操作。"""
    image = image or docker_image()
    cli_argv, distro = _docker_cli()
    if not cli_argv:
        return {"available": False, "cli": None, "cli_argv": None, "wsl_distro": None,
                "image": image, "image_present": False,
                "reason": "未找到 docker 命令（PATH 与 WSL 均无 docker）"}
    cli = " ".join(cli_argv)
    try:
        cp = subprocess.run([*cli_argv, "image", "inspect", image, "--format", "{{.Id}}"],
                            capture_output=True, text=True, timeout=20)
    except Exception as e:
        return {"available": False, "cli": cli, "cli_argv": cli_argv, "wsl_distro": distro,
                "image": image, "image_present": False,
                "reason": "docker 探测失败：%r" % e}
    ok = cp.returncode == 0 and bool((cp.stdout or "").strip())
    return {"available": ok, "cli": cli, "cli_argv": cli_argv, "wsl_distro": distro,
            "image": image, "image_present": ok,
            "image_id": (cp.stdout or "").strip()[:19] if ok else None,
            "reason": None if ok else ("镜像 %s 不存在或 docker 守护进程不可达：%s"
                                       % (image, ((cp.stderr or "").strip().splitlines() or [""])[-1][:200]))}


def process_isolation():
    """进程级隔离自述（如实标注未隔离项）。"""
    return {
        "level": "process_guarded",
        "container": False,
        "network_isolated": False,
        "filesystem_isolated": False,
        "mechanisms": ["独立子进程 + python -I 隔离模式", "临时工作目录 cwd",
                       "最小环境变量（无代理/无 PYTHONPATH）", "超时强杀",
                       "宿主+子进程双重 AST 白名单", "受限 builtins 与导入白名单",
                       "执行后回交宿主 OCP 内核复检 STEP"],
    }


def container_isolation(image=None):
    """Docker 容器隔离自述（仅在实际由容器执行成功时使用）。"""
    return {
        "level": "container",
        "container": True,
        "network_isolated": True,
        "filesystem_isolated": True,
        "docker_image": image or docker_image(),
        "docker_args": list(CONTAINER_FLAGS),
        "mechanisms": ["Docker 容器 --network=none（独立空网络命名空间，无外网/无回环服务）",
                       "--read-only 根文件系统 + --tmpfs /tmp(noexec,nosuid,size=16m)",
                       "--memory=1g --memory-swap=1g --pids-limit=64 --cpus=1 资源上限",
                       "--cap-drop=ALL + --security-opt=no-new-privileges",
                       "--user 65534:65534 非 root 运行",
                       "仓库 pipeline 以 :ro 只读挂载，仅 /work 临时目录可写",
                       "宿主+子进程双重 AST 白名单 + 受限 builtins 与导入白名单",
                       "执行后回交宿主 OCP 内核复检 STEP"],
    }


def build_docker_argv(image, pipeline_dir=None, work_dir=None):
    """构造 docker run 参数（纯函数，便于测试核对每一项隔离参数）。"""
    pipeline_dir = pipeline_dir or HERE
    return [
        "docker", "run", *CONTAINER_FLAGS,
        "-v", "%s:%s:ro" % (pipeline_dir, CONTAINER_PIPELINE),
        "-v", "%s:%s:rw" % (work_dir, CONTAINER_WORKDIR),
        "-w", CONTAINER_WORKDIR,
        "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONIOENCODING=utf-8",
        image, "python", "-I", "-B",
        CONTAINER_PIPELINE + "/_sandbox_exec_worker.py",
        CONTAINER_WORKDIR + "/in.json", CONTAINER_WORKDIR + "/out.json",
    ]


def sandbox_info():
    """沙箱能力自述（诚实标注隔离级别与当前机器 docker 可用性）。"""
    st = docker_status()
    return {
        "ok": True,
        "engine": "ocp_cq_shim_v1（本机 CadQuery 与 OCP 8.0.1 不兼容，改用 OCP 直连垫片）",
        "isolation": process_isolation(),
        "docker": {"available": st["available"], "image": st["image"],
                   "image_present": st["image_present"], "env": DOCKER_IMAGE_ENV,
                   "reason": st.get("reason")},
        "limits": [
            "默认 process 模式非容器级隔离：无网络命名空间，无法保证子进程不发起网络连接（静态白名单已禁止导入 os/socket/urllib）",
            "需要容器级强隔离时用 execute_cadquery(..., isolation='docker')（镜像需含 python3.12 + cadquery-ocp 8.0.1 + numpy，默认 %s）" % DEFAULT_DOCKER_IMAGE,
            "执行引擎为 OCP 垫片子集，未实现 fillet/chamfer/rotate/holes/非 XY 平面，遇到返回 CQ_SHIM_UNSUPPORTED",
        ],
    }


def _child_env(tmpdir):
    env = {"TEMP": tmpdir, "TMP": tmpdir, "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
           "WINDIR": os.environ.get("WINDIR", ""), "PATH": os.environ.get("PATH", ""),
           "PYTHONIOENCODING": "utf-8"}
    return {k: v for k, v in env.items() if v != ""}


def _fail(code, text, iso, t0, **extra):
    r = {"ok": False, "status": "failed", "code": code, "text": text,
         "auto_release_allowed": False, "isolation": iso,
         "elapsed_ms": int((time.time() - t0) * 1000)}
    r.update(extra)
    return r


def execute_cadquery(code, out_dir=None, name="sandbox", timeout=DEFAULT_TIMEOUT,
                     isolation="process"):
    """在受限环境执行 CadQuery 源码 → STEP；返回结构化结果（含隔离自述与内核复检）。

    isolation: "process"（默认，进程级隔离）| "docker"（容器强隔离，不可用 fail-closed）|
               "auto"（docker 可用则容器，否则回退 process 并在 isolation 字段标注）。
    """
    t0 = time.time()
    if isolation not in ("process", "docker", "auto"):
        return _fail("SANDBOX_BAD_ISOLATION", "未知 isolation=%r（可选 process/docker/auto）" % (isolation,),
                     process_isolation(), t0)
    out_dir = os.path.abspath(out_dir or os.path.join(os.getcwd(), "_sandbox_out"))
    os.makedirs(out_dir, exist_ok=True)
    rv = review_code(code)
    if not rv["ok"]:
        v = rv["violations"][0]
        return {"ok": False, "status": "rejected", "code": "SANDBOX_CODE_REJECTED",
                "violation": v, "review": rv, "auto_release_allowed": False,
                "isolation": process_isolation(),
                "text": "沙箱静态预检拒绝（%s）：%s" % (v["code"], v["message"])}
    if not os.path.isfile(WORKER):
        return {"ok": False, "status": "failed", "code": "SANDBOX_WORKER_MISSING",
                "text": "缺少沙箱 worker：%s" % WORKER, "auto_release_allowed": False}

    use_docker = False
    iso = process_isolation()
    if isolation in ("docker", "auto"):
        st = docker_status()
        if st["available"]:
            use_docker = True
            iso = container_isolation(st["image"])
        elif isolation == "docker":
            code_ = "SANDBOX_DOCKER_UNAVAILABLE" if not st["cli"] else "SANDBOX_DOCKER_IMAGE_MISSING"
            unavail = {"level": "container_unavailable", "container": False,
                       "network_isolated": False, "filesystem_isolated": False,
                       "docker_image": st["image"], "reason": st.get("reason")}
            return _fail(code_, "要求容器隔离但不可用（%s）；未降级执行" % st.get("reason"),
                         unavail, t0, docker=st)
        # auto 且 docker 不可用：回退 process（iso 保持 process_guarded，调用方可从 isolation 看出）

    step_path = os.path.join(out_dir, name + ".step")
    tmpdir = tempfile.mkdtemp(prefix="sbx_")
    in_path = os.path.join(tmpdir, "in.json")
    out_path = os.path.join(tmpdir, "out.json")
    child_step = os.path.join(tmpdir, "out.step")
    payload = {"code": code, "timeout_s": timeout,
               "out_step": (CONTAINER_WORKDIR + "/out.step") if use_docker else step_path}
    try:
        with open(in_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        if use_docker:
            os.chmod(tmpdir, 0o777)
            st = docker_status()
            argv = build_docker_argv(iso["docker_image"], HERE, tmpdir)
            cname = "sw-sbx-%s" % uuid.uuid4().hex[:12]
            argv[2:2] = ["--name", cname]
            if st.get("wsl_distro"):
                # WSL 路径转换：-v Windows路径:容器路径[:ro|rw]
                argv = [(_win_to_wsl(x) if (i > 0 and argv[i - 1] == "-v") else x)
                        for i, x in enumerate(argv)]
                argv = [*st["cli_argv"], *argv[1:]]
            else:
                argv[0] = st["cli_argv"][0]
            run_timeout = timeout + 20
            try:
                cp = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=run_timeout)
            except subprocess.TimeoutExpired:
                try:
                    subprocess.run([*st["cli_argv"], "rm", "-f", cname],
                                   capture_output=True, timeout=20)
                except Exception:
                    pass
                return _fail("SANDBOX_TIMEOUT", "沙箱执行超时（%ss）已强杀" % timeout, iso, t0,
                             timeout_s=timeout)
            except Exception as e:
                return _fail("SANDBOX_DOCKER_RUN_FAILED", "docker run 启动失败：%r" % e, iso, t0)
        else:
            try:
                cp = subprocess.run([sys.executable, "-I", WORKER, in_path, out_path],
                                    cwd=tmpdir, env=_child_env(tmpdir), capture_output=True,
                                    text=True, encoding="utf-8", errors="replace",
                                    timeout=timeout)
            except subprocess.TimeoutExpired:
                return _fail("SANDBOX_TIMEOUT", "沙箱执行超时（%ss）已强杀" % timeout, iso, t0,
                             timeout_s=timeout)
        child = None
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 2:
            try:
                with open(out_path, "r", encoding="utf-8") as f:
                    child = json.load(f)
            except Exception as e:
                child = {"ok": False, "code": "SANDBOX_BAD_OUTPUT", "text": repr(e)}
        if child is None:
            return _fail("SANDBOX_CRASHED",
                         "沙箱子进程异常退出（exit=%s）未产出结果" % cp.returncode, iso, t0,
                         returncode=cp.returncode, stderr=(cp.stderr or "")[-600:])
        if not child.get("ok"):
            return {"ok": False, "status": "rejected", "code": child.get("code") or "SANDBOX_EXEC_FAILED",
                    "error": child.get("error"), "engine": child.get("engine"),
                    "elapsed_ms": child.get("elapsed_ms"), "auto_release_allowed": False,
                    "isolation": iso,
                    "text": "沙箱执行失败：%s %s" % (child.get("code"), child.get("error") or "")}
        if use_docker:
            if not os.path.isfile(child_step) or os.path.getsize(child_step) < 200:
                return {"ok": False, "status": "rejected", "code": "SANDBOX_STEP_MISSING",
                        "auto_release_allowed": False, "isolation": iso,
                        "text": "容器报告成功但 STEP 不存在或过小"}
            shutil.copyfile(child_step, step_path)
        if not os.path.isfile(step_path) or os.path.getsize(step_path) < 200:
            return {"ok": False, "status": "rejected", "code": "SANDBOX_STEP_MISSING",
                    "auto_release_allowed": False, "isolation": iso,
                    "text": "沙箱报告成功但 STEP 不存在或过小"}
        try:
            from . import cad_candidate
        except ImportError:
            import cad_candidate
        kc = cad_candidate.kernel_check_step(step_path)
        ok = bool(kc.get("ok"))
        scope_txt = ("容器级隔离（--network=none --read-only --memory=1g --pids-limit=64）"
                     if use_docker else "进程级隔离，非容器")
        return {"ok": ok, "status": "ok" if ok else "rejected",
                "code": None if ok else "SANDBOX_STEP_INVALID",
                "step": step_path, "engine": child.get("engine"), "stats": child.get("stats"),
                "trace": child.get("trace"), "trace_ok": bool(child.get("trace_ok")),
                "kernel": kc, "review": {"nodes": rv["nodes"]},
                "isolation": iso,
                "elapsed_ms": int((time.time() - t0) * 1000),
                "auto_release_allowed": False,
                "text": ("沙箱执行成功：STEP %.1f mm³ 经 OCP 内核复检有效（%s；"
                         "仍须视觉判官与人工确认）"
                         % (float(kc.get("volume_mm3") or (child.get("stats") or {}).get("volume_mm3") or 0.0),
                            scope_txt))
                        if ok else ("沙箱产出 STEP 未过内核复检：%s" % kc.get("code"))}
    finally:
        for p in (in_path, out_path, child_step):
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
