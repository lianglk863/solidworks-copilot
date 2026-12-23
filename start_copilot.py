# -*- coding: utf-8 -*-
r"""一键拉起本地服务并挂载 TaskPane 插件（Windows，无需管理员）。

用法：python start_copilot.py
行为：
1. 检测 127.0.0.1:8765 是否已在跑；已跑则复用，不重复起进程。
2. 未跑则以独立后台进程启动 server.py（真实模式），日志写到 logs/server.out。
3. 若 SolidWorks 正在运行，顺带执行 addin_taskpane/load_addin.py 挂载插件。
4. 打印面板地址与一键诊断地址。
"""
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("SW_PORT", "8765"))
BASE = "http://127.0.0.1:%d" % PORT
LOG_DIR = os.path.join(HERE, "logs")


def alive():
    try:
        with urllib.request.urlopen(BASE + "/api/state", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start_server():
    os.makedirs(LOG_DIR, exist_ok=True)
    out = open(os.path.join(LOG_DIR, "server.out"), "ab")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    # 用当前 Python 解释器启动，cwd 锁定到项目目录
    subprocess.Popen(
        [sys.executable, os.path.join(HERE, "server.py")],
        cwd=HERE, stdout=out, stderr=subprocess.STDOUT,
        creationflags=flags if os.name == "nt" else 0,
        close_fds=True,
    )
    out.close()
    for _ in range(20):
        if alive():
            return True
        time.sleep(0.4)
    return False


def mount_addin():
    script = os.path.join(HERE, "addin_taskpane", "load_addin.py")
    if not os.path.isfile(script):
        return
    r = subprocess.run([sys.executable, script], cwd=os.path.dirname(script),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    line = (r.stdout or r.stderr or "").strip().splitlines()
    print("  插件挂载：" + (line[-1] if line else "已尝试"))


def main():
    print("=" * 56)
    print(" SolidWorks Copilot 一键启动")
    print("=" * 56)
    if alive():
        print("[OK] 本地服务已在运行，直接复用")
    else:
        print("[..] 启动本地服务…")
        if not start_server():
            print("[x] 服务启动超时，请查看 logs/server.out")
            return 1
        print("[OK] 服务已启动：%s" % BASE)
    mount_addin()
    print(" 面板：%s/" % BASE)
    print(" 诊断：%s/api/selftest" % BASE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
