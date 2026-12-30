# -*- coding: utf-8 -*-
"""开源 CAE 求解器替代（CalculiX / ccx，V4.2）：进程隔离调用 + .dat 结果解析 + 许可边界声明。

背景：`addin.licensed_modules`（SolidWorks Simulation 等商业求解器）在 `sw_license_gate.py` 中保持
blocked（无授权时不可用）。替代方案是开源有限元求解器 CalculiX（GPLv2+）：
  - 进程隔离：只通过子进程 `ccx -i job` 调用，绝不把 GPL 代码静态并入本仓库（MIT）；
  - 本机未安装 ccx 时 fail-closed：status available=False，调用返回 CCX_NOT_INSTALLED；
  - 只解析文本结果（.dat 位移块）；不声称"仿真通过"——求解收敛与否看 .sta/.dat 的实际输出。
"""
import os
import re
import shutil
import subprocess


def solver_status():
    """探测 CalculiX。CCX_BIN 环境变量优先，其次 PATH 上的 ccx / ccx_2.x。"""
    exe = str(os.environ.get("CCX_BIN", "") or "").strip()
    cand = None
    if exe and os.path.isfile(exe):
        cand = exe
    else:
        for name in ("ccx", "ccx_2.21", "ccx_2.20", "ccx_2.19", "ccx_2.18", "ccx_2.17"):
            p = shutil.which(name)
            if p:
                cand = p
                break
    if not cand:
        return {"available": False, "exe": None, "version": None,
                "detail": "未检测到 CalculiX（ccx）。安装后设 CCX_BIN 或加入 PATH；商业求解器替代才可用。"}
    ver = None
    try:
        r = subprocess.run([cand, "-v"], capture_output=True, text=True, timeout=10)
        m = re.search(r"Version\s+([0-9][^\s]*)", (r.stdout or "") + (r.stderr or ""))
        ver = m.group(1) if m else None
    except Exception:
        pass
    return {"available": True, "exe": cand, "version": ver, "detail": "CalculiX 可用（GPL，进程隔离调用）"}


def parse_dat(text):
    """解析 ccx .dat 的位移块。返回 {displacements: {node: [vx,vy,vz]}, max_disp: float|None}。"""
    disp = {}
    for m in re.finditer(
            r"displacements\s*\(vx,vy,vz\)\s*for\s*set\s*\S+\s*and\s*time\s+[0-9.eE+-]+\s*\n(.*?)(?:\n\s*\n|\Z)",
            text or "", re.S | re.I):
        for line in m.group(1).splitlines():
            p = line.split()
            if len(p) >= 4:
                try:
                    disp[int(p[0])] = [float(p[1]), float(p[2]), float(p[3])]
                except ValueError:
                    pass
    mx = None
    for v in disp.values():
        d = (v[0] ** 2 + v[1] ** 2 + v[2] ** 2) ** 0.5
        mx = d if mx is None else max(mx, d)
    return {"displacements": disp, "max_disp": mx}


def run_job(job_path, timeout=600):
    """在 job 所在目录以子进程跑 `ccx -i <job>`，解析 .dat。不修改 job 文件。"""
    st = solver_status()
    if not st["available"]:
        return {"ok": False, "status": "needs_input", "code": "CCX_NOT_INSTALLED", "detail": st["detail"]}
    p = os.path.abspath(str(job_path or ""))
    if not os.path.isfile(p):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND", "detail": "INP 不存在：%s" % p}
    wd, name = os.path.split(p)
    if name.lower().endswith(".inp"):
        name = name[:-4]
    try:
        r = subprocess.run([st["exe"], "-i", name], cwd=wd, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "CCX_RUN_ERROR", "detail": repr(e)[:300]}
    dat = os.path.join(wd, name + ".dat")
    sta = os.path.join(wd, name + ".sta")
    parsed = parse_dat(open(dat, "r", encoding="utf-8", errors="replace").read()) if os.path.isfile(dat) else None
    converged = None
    if os.path.isfile(sta):
        s = open(sta, "r", encoding="utf-8", errors="replace").read()
        converged = ("JOB FINISHED" in s) or ("converged" in s.lower() and "not converged" not in s.lower())
    ok = r.returncode == 0 and converged is not False
    return {"ok": bool(ok), "status": "ok" if ok else "failed", "code": None if ok else "CCX_FAILED",
            "returncode": r.returncode, "converged": converged, "max_disp": parsed["max_disp"] if parsed else None,
            "dat_exists": os.path.isfile(dat), "tail": (r.stdout or "")[-400:],
            "detail": "CalculiX 子进程完成" if ok else "ccx 返回 %s；见 .dat/.sta" % r.returncode}


def commercial_boundary():
    """许可边界声明：供 sw_license_gate / 报告引用。"""
    return {"solver": "CalculiX (ccx)", "license": "GPLv2+",
            "integration": "subprocess_only",
            "rule": "只以独立进程调用，不静态并入 MIT 代码树；对外分发须随附 GPL 文本与源码获取方式，商用前须法务确认边界。",
            "note": "本模块不随包分发 ccx 二进制。"}
