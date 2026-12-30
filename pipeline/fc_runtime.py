# -*- coding: utf-8 -*-
"""跨平台 FreeCAD 无头运行时适配层（V3.6，直接搬运 FreeCAD 1.1 / LGPL-2.1+）。

第一梯队硬门槛 1：主建模/特征树/工程图路径脱离 Windows + SolidWorks COM，
由 FreeCAD 自带 Python 无头执行 Sketcher / Spreadsheet / Part / TechDraw。

跨平台发现顺序：
  1) 环境变量 FREECAD_PYTHON（直接给解释器）或 FREECAD_HOME（给安装根目录）
  2) 本机持久便携目录 D:/tools/FreeCAD-1.1.0
  3) Windows / Linux / macOS 标准安装位置
所有 worker 通过 JSON 文件交换数据，宿主 Python 3.10+ 与 FreeCAD Python 3.11 解耦。
"""
import glob
import json
import os
import platform
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

REQUIRED_MODULES = ("FreeCAD", "Part", "Sketcher", "Spreadsheet", "TechDraw")
_PROBE_CODE = (
    "import json,sys;"
    "import FreeCAD,Part,Sketcher,Spreadsheet,TechDraw;"
    "print('FC_PROBE='+json.dumps({'version':'.'.join(FreeCAD.Version()[:3]),"
    "'platform':sys.platform,'modules':['FreeCAD','Part','Sketcher','Spreadsheet','TechDraw']}))"
)


def _home_of(py):
    """由解释器路径反推 FreeCAD 安装根（<home>/bin/python* 布局）；推导不出返回 None。"""
    try:
        bindir = os.path.dirname(os.path.abspath(py))
        if os.path.basename(bindir).lower() != "bin":
            return None
        home = os.path.dirname(bindir)
        if os.path.isdir(os.path.join(home, "lib")) or os.path.isdir(os.path.join(home, "Mod")):
            return home
    except Exception:
        pass
    return None


def _python_env(py, home):
    """给 FreeCAD 自带 Python 派生无头运行环境（V4.1.1 修复 CI 三平台失败）。

    Linux AppImage 解压后的 usr/bin/python、macOS FreeCAD.app 的 Resources/bin/python
    都是可重定位包内解释器，必须把 <home>/lib、<home>/Mod 注入 PYTHONPATH 并把
    <home>/lib 注入动态库搜索路径（LD_LIBRARY_PATH / DYLD_LIBRARY_PATH）才能 import FreeCAD；
    只设 FREECAD_HOME 而不派生这些变量时探测必然失败（此前 tier1 CI 三平台全红的原因）。
    Windows 便携版 bin/python.exe 自带 site 配置，不注入，保持原行为。
    返回 None 表示沿用当前进程环境。
    """
    if not home or os.name == "nt":
        return None
    env = dict(os.environ)
    parts = [os.path.join(home, s) for s in ("lib", "Mod", "bin")]
    parts = [p for p in parts if os.path.isdir(p)]
    if parts:
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(parts + ([old] if old else []))
    libdir = os.path.join(home, "lib")
    if os.path.isdir(libdir):
        key = "DYLD_LIBRARY_PATH" if platform.system() == "Darwin" else "LD_LIBRARY_PATH"
        old = env.get(key, "")
        env[key] = libdir + (os.pathsep + old if old else "")
    return env


def _candidate_pythons():
    """返回 [(解释器, 安装根或 None)] 候选列表。"""
    cands = []
    env_py = os.environ.get("FREECAD_PYTHON", "").strip()
    if env_py:
        cands.append((env_py, _home_of(env_py)))
    env_home = os.environ.get("FREECAD_HOME", "").strip()
    if env_home:
        cands.extend([(os.path.join(env_home, "bin", "python.exe"), env_home),
                      (os.path.join(env_home, "bin", "python"), env_home),
                      (os.path.join(env_home, "bin", "python3"), env_home)])
    sysname = platform.system()
    if sysname == "Windows":
        cands.append((r"D:\tools\FreeCAD-1.1.0\bin\python.exe", None))
        cands.extend((p, None) for p in sorted(glob.glob(r"C:\Program Files\FreeCAD*\bin\python.exe"), reverse=True))
        cands.extend((p, None) for p in sorted(glob.glob(r"C:\Program Files (x86)\FreeCAD*\bin\python.exe"), reverse=True))
        cands.extend((p, None) for p in sorted(glob.glob(os.path.join(tempfile.gettempdir(), "fcport",
                                                                      "FreeCAD_*", "bin", "python.exe")), reverse=True))
    elif sysname == "Linux":
        for p in ("/usr/lib/freecad/lib", "/usr/lib/freecad-python3/lib",
                  "/opt/freecad/bin/python", "/opt/freecad-1.1/bin/python",
                  "/usr/local/bin/freecadcmd"):
            cands.append((p, None))          # 前两个是库目录，探测会失败但无害，保留兼容
    elif sysname == "Darwin":
        for p in ("/Applications/FreeCAD.app/Contents/Resources/bin/python",
                  "/opt/homebrew/bin/freecadcmd"):
            cands.append((p, None))
    # 去重且只保留存在的文件；home 为 None 时按路径反推
    seen = set()
    out = []
    for py, home in cands:
        key = os.path.normcase(os.path.abspath(py))
        if key not in seen and os.path.isfile(py):
            seen.add(key)
            out.append((py, home if home else _home_of(py)))
    return out


def discover():
    """返回 FreeCAD 无头探测结果；不抛异常，失败给明确错误码。"""
    errs = []
    for py, home in _candidate_pythons():
        try:
            cp = subprocess.run([py, "-c", _PROBE_CODE], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30,
                                env=_python_env(py, home))
            line = next((ln for ln in cp.stdout.splitlines() if ln.startswith("FC_PROBE=")), "")
            if line:
                info = json.loads(line[len("FC_PROBE="):])
                info.update({"ok": True, "python": py, "source": "discovered",
                             "home": home,
                             "required_modules": list(REQUIRED_MODULES),
                             "solidworks_dependent": False})
                return info
            errs.append("%s: %s" % (py, (cp.stderr or cp.stdout).strip()[:200]))
        except Exception as e:
            errs.append("%s: %r" % (py, e))
    return {"ok": False, "code": "FREECAD_RUNTIME_MISSING",
            "text": "未找到可用的 FreeCAD 无头运行时（需 %s）；请设置 FREECAD_PYTHON 或安装 FreeCAD 1.1+"
                    % ", ".join(REQUIRED_MODULES),
            "details": errs[:5]}


def subprocess_env(info=None):
    """直接调用 FreeCAD 解释器的调用方（测试/工具）取子进程环境；None 表示沿用当前环境。"""
    info = info or discover()
    if not info.get("ok"):
        return None
    return _python_env(info["python"], info.get("home"))


def runtime_info():
    """能力矩阵与门禁用：明确当前后端是否为无 SW 依赖的跨平台内核。"""
    d = discover()
    if not d["ok"]:
        return d
    return {
        "ok": True, "backend": "FreeCAD %s / OCCT headless" % d["version"],
        "version": d["version"], "host_platform": platform.system(),
        "fc_platform": d["platform"], "python": d["python"],
        "modules": d["modules"], "solidworks_dependent": False,
        "supports": ["parametric_feature_tree", "sketcher_constraints",
                     "spreadsheet_expressions", "undo_redo", "techdraw", "fcstd"],
    }


def run_worker(worker_name, payload, timeout=300):
    """无头执行 pipeline/_fc_<worker_name>_worker.py，以 JSON 交换输入/输出。"""
    info = discover()
    if not info["ok"]:
        return info
    worker = os.path.join(HERE, "_fc_%s_worker.py" % worker_name)
    if not os.path.isfile(worker):
        return {"ok": False, "code": "FREECAD_WORKER_MISSING", "text": "缺少 worker: %s" % worker}
    fd_in, in_path = tempfile.mkstemp(prefix="fc_in_", suffix=".json")
    fd_out, out_path = tempfile.mkstemp(prefix="fc_out_", suffix=".json")
    try:
        with os.fdopen(fd_in, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, default=str)
        os.close(fd_out)
        cp = subprocess.run([info["python"], worker, in_path, out_path],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout,
                            env=_python_env(info["python"], info.get("home")))
        result = None
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 2:
            with open(out_path, "r", encoding="utf-8") as f:
                result = json.load(f)
        if result is not None:
            result.setdefault("runtime", {"backend": "FreeCAD %s headless" % info["version"],
                                          "version": info["version"],
                                          "solidworks_dependent": False})
            return result
        return {"ok": False, "code": "FREECAD_WORKER_ERROR",
                "text": "FreeCAD worker 未产出 JSON 结果（exit=%s）" % cp.returncode,
                "stderr": (cp.stderr or "")[-1500:], "stdout": (cp.stdout or "")[-800:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "FREECAD_WORKER_TIMEOUT",
                "text": "FreeCAD worker 超时（%ss）" % timeout}
    except Exception as e:
        return {"ok": False, "code": "FREECAD_WORKER_EXCEPTION", "text": repr(e)}
    finally:
        for p in (in_path, out_path):
            try:
                os.remove(p)
            except OSError:
                pass


if __name__ == "__main__":
    _info = runtime_info()
    print(json.dumps(_info, ensure_ascii=False, indent=2))
    # V4.1.1：探测失败时以非零码退出，避免 CI/脚本把「探测失败但打印了 JSON」当绿灯
    raise SystemExit(0 if _info.get("ok") else 1)
