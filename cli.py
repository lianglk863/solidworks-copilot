# -*- coding: utf-8 -*-
"""SolidWorks Copilot 统一命令行入口（V4.3）。

    swcopilot doctor          # 环境自检：如实报告可用/缺失，不伪造能力
    swcopilot version         # 版本与能力矩阵统计
    swcopilot panel [--mock]  # 启动本机面板（server.py）
    swcopilot mcp             # 启动 MCP stdio 服务
    swcopilot selftest        # 只读真机自检
"""
import argparse
import importlib.util
import json
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CORE_MODULES = ("yaml", "ezdxf", "numpy", "shapely", "flask", "reportlab", "pypdf")
CAD_MODULES = ("OCP", "build123d", "trimesh", "cv2", "svglib", "fitz")


def _has_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _sw_status():
    if sys.platform != "win32":
        return {"available": False, "reason": "non-windows"}
    if not _has_module("win32com"):
        return {"available": False, "reason": "pywin32_missing"}
    try:
        import win32com.client
        sw = win32com.client.GetActiveObject("SldWorks.Application")
        rev = str(sw.RevisionNumber())
        return {"available": True, "revision": rev}
    except Exception as e:
        return {"available": False, "reason": "solidworks_not_running_or_com_unavailable", "detail": repr(e)[:160]}


def _oda_status():
    try:
        import ezdxf.addons.odafc as odafc
        return {"available": bool(odafc.is_installed())}
    except Exception as e:
        return {"available": False, "reason": repr(e)[:120]}


def doctor():
    core = {m: _has_module(m) for m in CORE_MODULES}
    cad = {m: _has_module(m) for m in CAD_MODULES}
    version = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    caps = None
    try:
        import capabilities
        caps = {"version": capabilities.load().get("version"),
                "counts": capabilities.matrix()["counts"],
                "contract_ok": capabilities.verify_contract()["ok"]}
    except Exception as e:
        caps = {"error": repr(e)[:160]}
    try:
        sys.path.insert(0, os.path.join(ROOT, "pipeline"))
        import cae_open
        ccx = cae_open.solver_status()
    except Exception as e:
        ccx = {"available": False, "error": repr(e)[:120]}
    try:
        sys.path.insert(0, os.path.join(ROOT, "pipeline"))
        import fc_runtime
        _fc = fc_runtime.runtime_info()
        fc = {"available": bool(_fc.get("ok")), "backend": _fc.get("backend"),
              "version": _fc.get("version"), "error": _fc.get("error")}
    except Exception as e:
        fc = {"available": False, "error": repr(e)[:120]}
    core_ok = all(core.values())
    return {
        "ok": core_ok,
        "version": version,
        "install_mode": "editable-source-tree",
        "root": ROOT,
        "core_deps": core,
        "optional_cad_deps": cad,
        "solidworks": _sw_status(),
        "oda_converter": _oda_status(),
        "calculix": ccx,
        "freecad": fc,
        "capabilities": caps,
        "note": ("核心依赖齐备；SolidWorks/ODA/FreeCAD/CalculiX 为可选外部运行时，"
                 "未安装时相应能力按 fail-closed 返回明确错误码，不伪称可用。"),
    }


def doctor_main(argv=None):
    ap = argparse.ArgumentParser(prog="swcopilot-doctor")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = doctor()
    print(json.dumps(r, ensure_ascii=False, indent=2, default=str) if a.json
          else ("环境自检: %s\n版本: %s\n核心依赖: %s\n可选 CAD: %s\nSolidWorks: %s\nODA: %s\n"
                "CalculiX: %s\nFreeCAD: %s\n能力矩阵: %s\n" % (
                    "PASS" if r["ok"] else "FAIL", r["version"],
                    ", ".join("%s=%s" % (k, v) for k, v in r["core_deps"].items()),
                    ", ".join("%s=%s" % (k, v) for k, v in r["optional_cad_deps"].items()),
                    r["solidworks"], r["oda_converter"], r["calculix"],
                    r["freecad"].get("available"), r["capabilities"])))
    return 0 if r["ok"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="swcopilot", description="SolidWorks Copilot CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="环境自检（如实报告可用/缺失）")
    sub.add_parser("version", help="版本与能力统计")
    p = sub.add_parser("panel", help="启动本机面板")
    p.add_argument("--mock", action="store_true", help="MOCK 预览模式（不连接 SolidWorks）")
    sub.add_parser("mcp", help="启动 MCP stdio 服务")
    sub.add_parser("selftest", help="只读真机自检")
    a = ap.parse_args(argv)
    if a.cmd == "doctor":
        return doctor_main([])
    if a.cmd == "version":
        r = doctor()
        print("solidworks-copilot %s | capabilities %s" % (r["version"], r["capabilities"]))
        return 0
    if a.cmd == "panel":
        sys.argv = [os.path.join(ROOT, "server.py")] + (["--mock"] if a.mock else [])
        runpy.run_path(os.path.join(ROOT, "server.py"), run_name="__main__")
        return 0
    if a.cmd == "mcp":
        sys.argv = [os.path.join(ROOT, "pipeline", "agent_mcp.py")]
        runpy.run_path(os.path.join(ROOT, "pipeline", "agent_mcp.py"), run_name="__main__")
        return 0
    if a.cmd == "selftest":
        sys.argv = [os.path.join(ROOT, "selftest.py")]
        runpy.run_path(os.path.join(ROOT, "selftest.py"), run_name="__main__")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
