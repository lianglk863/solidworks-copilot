# -*- coding: utf-8 -*-
"""STEP 独立复测（V3.2，pilot）：用隔离 venv 的 SimpleCADAPI（OCP/OpenCASCADE）子进程只读重开 STEP，
量出有效性、实体数、包围盒、体积、表面积；给了期望值就逐项比对，失败即拒绝，绝不编造成功。

借鉴 PhySpace/SimpleCADAPI（Apache-2.0）作第二几何内核：不经过 SolidWorks，不复用建模内存对象，
只认磁盘上的 STEP 文件。后端缺失/超时/输出异常 → status=failed（code=BACKEND_*），不降级成“通过”。

用法：
    python pipeline/step_verify.py part.step
    python pipeline/step_verify.py part.step --expect-bbox 100,80,10 --volume-mm3 80000
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WORKER = os.path.join(HERE, "_step_worker.py")
SENTINEL = "__STEP_PROBE__ "
STEP_EXT = (".step", ".stp")
DEFAULT_TIMEOUT = 300
EXPECT_KEYS = ("bbox_mm", "solids", "volume_mm3", "surface_area_mm2")


def backend_python(python=None):
    """隔离 venv 的 python：显式参数 > 环境变量 SWCOPILOT_STEP_PYTHON > 默认 venvs/simplecadapi。

    V4.1.1：默认隔离 venv 不在时（如 GitHub Actions 干净 runner），若当前解释器具备 OCP
    （cadquery-ocp 已装），则以当前解释器作为后端，_step_worker.py 自动走 OCP 直连分支。
    当前解释器也没有 OCP 时仍返回默认路径，让调用方得到 BACKEND_UNAVAILABLE（不降级成通过）。
    """
    if python:
        return python
    env = os.environ.get("SWCOPILOT_STEP_PYTHON")
    if env:
        return env
    # ROOT = <...>/project/solidworks-copilot；venvs 在 <...>/2026-12-23/venvs/simplecadapi
    base = os.path.dirname(os.path.dirname(ROOT))
    bindir = "Scripts" if os.name == "nt" else "bin"
    default = os.path.join(base, "venvs", "simplecadapi", bindir, "python.exe" if os.name == "nt" else "python")
    if os.path.isfile(default):
        return default
    try:
        import importlib.util
        if importlib.util.find_spec("OCP") is not None:
            return sys.executable
    except Exception:
        pass
    return default


def measure(path, python=None, timeout=DEFAULT_TIMEOUT):
    """子进程只读重开 STEP，返回实测 JSON（不比对）。"""
    if not path or not os.path.isfile(path):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND",
                "detail": "STEP 文件不存在：%s" % path}
    if not str(path).lower().endswith(STEP_EXT):
        return {"ok": False, "status": "needs_input", "code": "NOT_STEP",
                "detail": "只接受 .step / .stp：%s" % path}
    py = backend_python(python)
    if not os.path.isfile(py):
        return {"ok": False, "status": "failed", "code": "BACKEND_UNAVAILABLE",
                "detail": "STEP 复测后端不在：%s（隔离 venv 里装 SimpleCADAPI；可用环境变量 SWCOPILOT_STEP_PYTHON 指定）" % py}
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        p = subprocess.run([py, WORKER, os.path.abspath(path)], capture_output=True, timeout=timeout,
                           env=env, cwd=HERE)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": "failed", "code": "BACKEND_TIMEOUT",
                "detail": "STEP 后端超时（%ds）：%s" % (timeout, path)}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "BACKEND_ERROR", "detail": "启动 STEP 后端失败：%r" % (e,)}
    out = (p.stdout or b"").decode("utf-8", "replace")
    line = next((ln for ln in out.splitlines() if ln.startswith(SENTINEL)), None)
    if not line:
        err = (p.stderr or b"").decode("utf-8", "replace")[-400:]
        return {"ok": False, "status": "failed", "code": "BACKEND_BAD_OUTPUT",
                "detail": "STEP 后端没有返回结果（exit=%s）：%s" % (p.returncode, err or out[-400:])}
    try:
        r = json.loads(line[len(SENTINEL):])
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "BACKEND_BAD_OUTPUT", "detail": "结果 JSON 解析失败：%s" % e}
    if not r.get("ok"):
        code = r.get("code") or "STEP_READ_FAILED"
        return {"ok": False, "status": "needs_input" if code == "FILE_NOT_FOUND" else "failed",
                "code": code, "detail": r.get("error") or "STEP 读取失败", "trace": r.get("trace")}
    r.update({"status": "ok", "via": "subprocess:isolated-venv(SimpleCADAPI)", "python": py})
    return r


def verify(path, expect=None, tol_mm=0.05, tol_rel=0.005, python=None, timeout=DEFAULT_TIMEOUT):
    """实测 + 按期望契约比对（fail-closed：无效 BREP/缺实测/未知期望键都算失败）。"""
    m = measure(path, python=python, timeout=timeout)
    if not m.get("ok"):
        return m
    insp = m["inspection"]
    checks = []

    def add(name, ok, expected, actual, detail=""):
        checks.append({"name": name, "ok": bool(ok), "expected": expected, "actual": actual, "detail": detail})

    add("brep_valid", insp["valid"], True, insp["valid"],
        "BRepCheck_Analyzer 有效性（由 OCP 独立重开 STEP 判定）" if not insp["valid"] else "STEP 读回 BREP 有效")
    add("has_solid", (insp["counts"].get("solid") or 0) >= 1, ">=1", insp["counts"].get("solid") or 0, "实体数")
    if expect is not None:
        if not isinstance(expect, dict):
            return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "detail": "expect 必须是对象"}
        unknown = sorted(set(expect) - set(EXPECT_KEYS))
        if unknown:
            return {"ok": False, "status": "needs_input", "code": "UNKNOWN_EXPECT",
                    "detail": "不支持的期望键：%s（支持：%s）" % (unknown, list(EXPECT_KEYS))}
        if "bbox_mm" in expect:
            exp = sorted([float(x) for x in expect["bbox_mm"]], reverse=True)
            act = sorted(insp.get("bbox_size_mm") or [], reverse=True)
            ok = len(exp) == 3 and len(act) == 3 and all(abs(a - e) <= tol_mm for a, e in zip(act, exp))
            add("bbox_mm", ok, exp, act, "包围盒外形尺寸（降序比，允差 ±%g mm）" % tol_mm)
        if "solids" in expect:
            act = insp["counts"].get("solid") or 0
            add("solids", act == int(expect["solids"]), int(expect["solids"]), act, "实体数")
        for key, actual in (("volume_mm3", insp["volume_mm3"]), ("surface_area_mm2", insp["surface_area_mm2"])):
            if key in expect:
                e = float(expect[key])
                tol = max(abs(e) * tol_rel, 1e-6)
                add(key, abs(actual - e) <= tol, e, round(actual, 4), "相对允差 %.2f%%" % (tol_rel * 100))
    failed = [c["name"] for c in checks if not c["ok"]]
    r = dict(m)
    r.update({"ok": not failed, "status": "ok" if not failed else "failed",
              "code": None if not failed else "STEP_CHECK_FAILED", "checks": checks, "failed": failed})
    if failed:
        r["detail"] = "STEP 复测未通过：%s" % "、".join("%s（期望 %s，实测 %s）" % (c["name"], c["expected"], c["actual"])
                                                   for c in checks if not c["ok"])
    return r


def render_text(r):
    if not r.get("ok"):
        return "STEP 复测未通过（%s / %s）：%s" % (r.get("status"), r.get("code"), r.get("detail") or "")
    insp = r["inspection"]
    lines = ["STEP 复测通过：%s（%s）" % (os.path.basename(r.get("path") or ""), r.get("backend")),
             "- 有效 BREP：%s；实体 %s，唯一面 %s，唯一边 %s，唯一顶点 %s" % (
                 insp["valid"], insp["counts"].get("solid"), insp["counts"].get("unique_faces"),
                 insp["counts"].get("unique_edges"), insp["counts"].get("unique_vertices")),
             "- 包围盒外形 %s mm；体积 %.4f mm³；表面积 %.4f mm²" % (
                 insp.get("bbox_size_mm"), insp["volume_mm3"], insp["surface_area_mm2"]),
             "- 文件：%d 字节，SHA256 %s…" % (r.get("bytes") or 0, (r.get("sha256") or "")[:16])]
    for c in r.get("checks") or []:
        lines.append("- %s %s：期望 %s，实测 %s%s" % ("PASS" if c["ok"] else "FAIL", c["name"], c["expected"],
                                                    c["actual"], ("（%s）" % c["detail"]) if c["detail"] else ""))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="STEP 独立复测（隔离 venv + SimpleCADAPI/OCP，只读）")
    ap.add_argument("path", help="STEP 文件路径（.step/.stp）")
    ap.add_argument("--expect-bbox", default="", help="期望外形尺寸 mm，如 100,80,10")
    ap.add_argument("--volume-mm3", type=float, default=None, help="期望体积 mm³")
    ap.add_argument("--area-mm2", type=float, default=None, help="期望表面积 mm²")
    ap.add_argument("--solids", type=int, default=None, help="期望实体数")
    ap.add_argument("--tol-mm", type=float, default=0.05, help="包围盒允差 mm，默认 0.05")
    ap.add_argument("--tol-rel", type=float, default=0.005, help="体积/面积相对允差，默认 0.005")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    a = ap.parse_args(argv)
    expect = {}
    if a.expect_bbox:
        expect["bbox_mm"] = [float(x) for x in a.expect_bbox.replace("，", ",").split(",") if x.strip()]
    if a.volume_mm3 is not None:
        expect["volume_mm3"] = a.volume_mm3
    if a.area_mm2 is not None:
        expect["surface_area_mm2"] = a.area_mm2
    if a.solids is not None:
        expect["solids"] = a.solids
    r = verify(a.path, expect or None, tol_mm=a.tol_mm, tol_rel=a.tol_rel)
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else render_text(r))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
