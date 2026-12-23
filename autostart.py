# -*- coding: utf-8 -*-
r"""SolidWorks Copilot 用户级自启守护（无需管理员，不写 HKLM）。

解决：开机/登录后自动拉起本地服务 8765，并在 SolidWorks 运行时自动挂载 TaskPane 插件；
      绕开「需管理员执行 register.ps1 写 HKLM」的限制（HKCU Run + 用户级 CLSID/AddInsStartup）。

用法：
  python autostart.py --install    写入 HKCU Run 自启项并启动后台守护（pythonw，无黑框）
  python autostart.py --uninstall  删除自启项并停止守护
  python autostart.py --status     查看服务 / SW / 插件 / 自启项 / 守护状态
  python autostart.py --once       单次检查（拉起服务 + 挂载插件），不常驻
  python autostart.py              常驻守护循环（由 --install 启动）
"""
import argparse
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("SW_PORT", "8765"))
BASE = "http://127.0.0.1:%d" % PORT
LOG_DIR = os.path.join(HERE, "logs")
PID_FILE = os.path.join(LOG_DIR, "autostart.pid")
RUN_NAME = "SolidWorksCopilot"
GUID = "{B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45}"
INTERVAL = float(os.environ.get("SW_COPILOT_WATCH_INTERVAL", "6"))


def _pythonw():
    exe = sys.executable
    cand = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return cand if os.path.isfile(cand) else exe


def _python():
    """显式返回控制台 python.exe（即使在 pythonw.exe 守护进程内）。"""
    exe = sys.executable
    cand = os.path.join(os.path.dirname(exe), "python.exe")
    return cand if os.path.isfile(cand) else exe


def _run_key():
    import winreg
    return winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run")


def write_run_key():
    import winreg
    os.makedirs(LOG_DIR, exist_ok=True)
    cmd = '"%s" "%s"' % (_pythonw(), os.path.join(HERE, "autostart.py"))
    k = _run_key()
    winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
    k.Close()
    print("[OK] 已写入 HKCU Run 自启项：%s" % RUN_NAME)
    print("     开机登录后自动拉起服务并挂载插件（无需管理员）")


def install():
    write_run_key()
    _start_daemon()
    return 0


def uninstall():
    import winreg
    try:
        k = _run_key()
        winreg.DeleteValue(k, RUN_NAME)
        k.Close()
        print("[OK] 已删除 HKCU Run 自启项")
    except FileNotFoundError:
        print("[i] 自启项本就不存在")
    _stop_daemon()
    return 0


def _start_daemon():
    if _daemon_alive():
        print("[i] 守护已在运行，无需重复启动")
        return
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    out = open(os.path.join(LOG_DIR, "autostart.out"), "ab")
    p = subprocess.Popen([_pythonw(), os.path.join(HERE, "autostart.py")],
                         cwd=HERE, stdout=out, stderr=subprocess.STDOUT,
                         creationflags=flags if os.name == "nt" else 0, close_fds=True)
    out.close()
    with open(PID_FILE, "w", encoding="ascii") as f:
        f.write(str(p.pid))
    print("[OK] 后台守护已启动 PID=%d" % p.pid)


def _daemon_alive():
    if not os.path.isfile(PID_FILE):
        return False
    try:
        pid = int(open(PID_FILE, encoding="ascii").read().strip())
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:
        return False


def _stop_daemon():
    if not _daemon_alive():
        print("[i] 守护未在运行")
        return
    pid = int(open(PID_FILE, encoding="ascii").read().strip())
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
        if h:
            ctypes.windll.kernel32.TerminateProcess(h, 0)
            ctypes.windll.kernel32.CloseHandle(h)
        print("[OK] 已停止守护 PID=%d" % pid)
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass


def server_alive():
    """TCP 端口探测（不触发 HTTP/COM），快速且不排队，避免误判。"""
    import socket
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=0.8)
        s.close()
        return True
    except Exception:
        return False


def start_server():
    os.makedirs(LOG_DIR, exist_ok=True)
    out = open(os.path.join(LOG_DIR, "server.out"), "ab")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([_python(), os.path.join(HERE, "server.py")],
                     cwd=HERE, stdin=subprocess.DEVNULL,
                     stdout=out, stderr=subprocess.STDOUT,
                     creationflags=flags if os.name == "nt" else 0, close_fds=True)
    out.close()
    for _ in range(30):
        if server_alive():
            time.sleep(0.3)  # 等 Flask 完成监听就绪
            return True
        time.sleep(0.3)
    return False


def sw_pid():
    """返回正在运行的 SLDWORKS.exe PID；未运行返回 None。"""
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq SLDWORKS.exe", "/FO", "CSV", "/NH"],
            text=True, encoding="utf-8", errors="replace", timeout=5)
        for line in out.splitlines():
            parts = [x.strip('"') for x in line.split('","')]
            if parts and parts[0].upper() == "SLDWORKS.EXE" and len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1])
    except Exception:
        pass
    return None


def mount_addin():
    script = os.path.join(HERE, "addin_taskpane", "load_addin.py")
    if not os.path.isfile(script):
        return False
    try:
        r = subprocess.run([_python(), script], cwd=os.path.dirname(script),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def _log(msg):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "autostart.out"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
    except Exception:
        pass


def ensure_once(mounted_pid=None):
    """单次闭环：先拉起服务（优先），再在 SW 在跑且未挂载时挂载插件。"""
    if not server_alive():
        _log("server down -> starting")
        ok = start_server()
        _log("server start=%s" % ok)
    pid = sw_pid()
    if pid is not None and pid != mounted_pid:
        ok = mount_addin()
        _log("mount addin sw_pid=%s ok=%s" % (pid, ok))
        if ok:
            mounted_pid = pid
    return mounted_pid


def status():
    import winreg
    svc = "运行中" if server_alive() else "未运行"
    pid = sw_pid()
    sw = "运行中 PID=%s" % pid if pid else "未运行"
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
        cmd, _ = winreg.QueryValueEx(k, RUN_NAME)
        k.Close()
        run = "已启用：" + cmd
    except FileNotFoundError:
        run = "未启用"
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SolidWorks\AddInsStartup")
        val, _ = winreg.QueryValueEx(
            winreg.OpenKey(k, GUID), "")
        addin = "已注册（启动值=%s）" % val
    except Exception:
        addin = "未注册"
    daemon = "运行中" if _daemon_alive() else "未运行"
    print("服务  ：%s (%s)" % (svc, BASE))
    print("SW    ：%s" % sw)
    print("插件  ：%s" % addin)
    print("Run键 ：%s" % run)
    print("守护  ：%s" % daemon)
    return 0


def loop():
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(PID_FILE, "w", encoding="ascii") as f:
        f.write(str(os.getpid()))
    mounted_pid = None
    _log("daemon start pid=%s interval=%s" % (os.getpid(), INTERVAL))
    while True:
        try:
            mounted_pid = ensure_once(mounted_pid)
        except Exception as e:
            _log("loop err: %s" % e)
        time.sleep(INTERVAL)


def main():
    ap = argparse.ArgumentParser(description="SolidWorks Copilot 用户级自启守护")
    ap.add_argument("--install", action="store_true", help="写 Run 键并启动后台守护")
    ap.add_argument("--enable-run", action="store_true", help="仅写 HKCU Run 自启项（不启守护）")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    if a.enable_run:
        write_run_key()
        return 0
    if a.install:
        return install()
    if a.uninstall:
        return uninstall()
    if a.status:
        return status()
    if a.once:
        mp = ensure_once()
        print("[OK] 单次检查完成，SW 挂载 PID=%s" % mp)
        return 0
    loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
