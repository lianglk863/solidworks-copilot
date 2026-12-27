# -*- coding: utf-8 -*-
"""CAD-Recode 真实命中率测量工具（V3.10）。

流程：真实几何 STEP → 表面面积加权采样 → 归一化点云 256×3（[-1,1]³）
     → POST /infer，请求体与 server.py / gen_adapter 同一契约：
       {"model": "cad_recode", "observation": {"points": [[x,y,z], ... 256 个]}}
     → 拿回 CadQuery 源码 → 本机纯 AST 翻译器（cadquery_translator）
     → 统计 TRANSLATED（翻译成功）与各失败码（UNSUPPORTED_CADQUERY 等）比例。
可选 --with-sandbox：翻译失败样本再走隔离沙箱（sandbox_exec），单独统计
SANDBOX_OK，不混入"翻译命中率"。

用法：
  python tools/cadrecode/measure_hit_rate.py --endpoint http://127.0.0.1:8091/infer --out report.json
  python tools/cadrecode/measure_hit_rate.py --self-test      # 用本地桩服务验证统计口径
不编造命中率：响应里的 is_neural_inference 原样记录，桩服务会标 is_neural_inference=false。
"""
import argparse
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


# ----------------------------------------------------------------------------
# 样本：真实几何点云
# ----------------------------------------------------------------------------
def _read_shape(step_path):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    r = STEPControl_Reader()
    if r.ReadFile(step_path) != IFSelect_RetDone:
        raise RuntimeError("STEP 无法读取：%s" % step_path)
    r.TransferRoots()
    return r.OneShape()


def sample_surface_points(step_path, n=256, seed=20261227, deflection=0.5):
    """在 B-Rep 表面三角化后按面积加权采样，再按包围盒中心归一化到 [-1,1]³。"""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    import numpy as np

    sh = _read_shape(step_path)
    BRepMesh_IncrementalMesh(sh, float(deflection), False, 0.5, True)
    tris, areas = [], []
    ex = TopExp_Explorer(sh, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face(ex.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            xf = loc.Transformation()
            rev = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                t = tri.Triangle(i)
                i1, i2, i3 = t.Get()
                if rev:
                    i1, i2 = i2, i1
                p = [tri.Node(k).Transformed(xf) for k in (i1, i2, i3)]
                a, b, c = [(q.X(), q.Y(), q.Z()) for q in p]
                ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
                area = 0.5 * math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2
                                       + (ux * vy - uy * vx) ** 2)
                if area > 1e-12:
                    tris.append((a, b, c))
                    areas.append(area)
        ex.Next()
    if not tris:
        raise RuntimeError("STEP 无三角面可采样：%s" % step_path)
    rng = np.random.default_rng(seed)
    probs = np.asarray(areas, np.float64)
    probs = probs / probs.sum()
    idx = rng.choice(len(tris), size=n, p=probs)
    u = rng.random(n)
    v = rng.random(n)
    flip = u + v > 1.0
    u[flip] = 1.0 - u[flip]
    v[flip] = 1.0 - v[flip]
    pts = np.zeros((n, 3), np.float64)
    for k, ti in enumerate(idx):
        a, b, c = tris[ti]
        a, b, c = np.asarray(a), np.asarray(b), np.asarray(c)
        pts[k] = a + u[k] * (b - a) + v[k] * (c - a)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    center = (lo + hi) / 2.0
    half = float(np.max(hi - lo) / 2.0) or 1.0
    norm = (pts - center) / half
    return np.clip(norm, -1.0, 1.0).astype(float).tolist()


def default_sample_programs():
    """内置基准件：既有参数化模板 + generic_csg 变体，全部真实 OCP 编译导出 STEP。"""
    return [
        {"id": "drum_screen", "kind": "template", "program": None, "template": "drum_screen"},
        {"id": "bracket_plate", "kind": "template", "program": None, "template": "bracket_plate"},
        {"id": "box_flange", "kind": "template", "program": None, "template": "box_flange"},
        {"id": "csg_block_hole", "kind": "generic_csg", "program": {
            "schema": "cadcmd/1", "template": "generic_csg", "commands": [
                {"op": "BUILD_TEMPLATE"},
                {"op": "ADD_BOX", "size": [100, 60, 12], "center": [0, 0, 0]},
                {"op": "CUT_CYL", "radius": 12, "height": 20, "center": [25, 0, 0], "axis": "Z"}]}},
        {"id": "csg_plate_boss", "kind": "generic_csg", "program": {
            "schema": "cadcmd/1", "template": "generic_csg", "commands": [
                {"op": "BUILD_TEMPLATE"},
                {"op": "ADD_BOX", "size": [80, 50, 10], "center": [0, 0, 0]},
                {"op": "ADD_CYL", "radius": 15, "height": 20, "center": [0, 0, 12], "axis": "Z"}]}},
    ]


def make_samples(out_dir, n=256, seed=20261227):
    """编译基准件并采样点云；返回样本清单（含点云）。"""
    from pipeline import cad_candidate
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for sp in default_sample_programs():
        prog = sp["program"] or cad_candidate.default_program(sp["template"])
        comp = cad_candidate.compile_program(prog, out_dir=os.path.join(out_dir, "steps"),
                                             name=sp["id"], export=True)
        if not comp.get("ok"):
            out.append({"id": sp["id"], "ok": False, "code": comp.get("failure_code"),
                        "text": comp.get("text")})
            continue
        pts = sample_surface_points(comp["step"], n=n, seed=seed)
        out.append({"id": sp["id"], "ok": True, "kind": sp["kind"], "n_points": len(pts),
                    "step": comp["step"], "volume_mm3": (comp.get("kernel") or {}).get("volume_mm3"),
                    "points": pts})
    return out


# ----------------------------------------------------------------------------
# 调用 /infer + 统计
# ----------------------------------------------------------------------------
def _post(endpoint, payload, timeout):
    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def evaluate(samples, endpoint, timeout=180, with_sandbox=False, out_dir=None,
             max_new_tokens=None, codes_out=None, compile_check=False):
    """逐个样本调用 /infer 并分类；不编造：is_neural_inference 取服务端自报。"""
    try:
        from pipeline import cadquery_translator, sandbox_exec
    except ImportError:
        import cadquery_translator
        import sandbox_exec
    rows = []
    codes = {}
    t_all = time.time()
    for s in samples:
        if not s.get("ok"):
            rows.append({"id": s.get("id"), "outcome": "SAMPLE_BUILD_FAILED",
                         "code": s.get("code")})
            continue
        row = {"id": s["id"], "outcome": None, "code": None, "is_neural_inference": None,
               "elapsed_ms": None}
        t0 = time.time()
        try:
            obs = {"points": s["points"]}
            if max_new_tokens:
                obs["max_new_tokens"] = int(max_new_tokens)
            body = _post(endpoint, {"model": "cad_recode", "observation": obs}, timeout)
        except urllib.error.HTTPError as e:
            detail, err_body = "", {}
            try:
                detail = e.read().decode("utf-8", "replace")
                err_body = json.loads(detail)
            except Exception:
                pass
            row.update(outcome="HTTP_ERROR", code="HTTP_ERROR", http_status=int(e.code),
                       is_neural_inference=err_body.get("is_neural_inference"),
                       backend_kind=err_body.get("backend_kind"),
                       error=("%r %s" % (e, detail[:300])).strip()[:300],
                       elapsed_ms=int((time.time() - t0) * 1000))
            rows.append(row)
            continue
        except Exception as e:
            row.update(outcome="HTTP_ERROR", code="HTTP_ERROR", error=repr(e)[:200],
                       elapsed_ms=int((time.time() - t0) * 1000))
            rows.append(row)
            continue
        row["elapsed_ms"] = int((time.time() - t0) * 1000)
        row["is_neural_inference"] = body.get("is_neural_inference")
        row["backend_kind"] = body.get("backend_kind")
        if not body.get("ok"):
            row.update(outcome="SERVICE_ERROR", code=body.get("code") or "SERVICE_ERROR",
                       error=str(body.get("error"))[:200])
            rows.append(row)
            continue
        code_txt = body.get("cadquery_code")
        if not isinstance(code_txt, str) or not code_txt.strip():
            row.update(outcome="NO_CODE", code="NO_CODE")
            rows.append(row)
            continue
        codes[s["id"]] = {"code": code_txt, "new_tokens": body.get("new_tokens"),
                          "hit_limit": body.get("hit_limit"), "backend_kind": body.get("backend_kind")}
        tr = cadquery_translator.translate(code_txt)
        if tr.get("ok"):
            row.update(outcome="TRANSLATED", code=None, code_chars=len(code_txt),
                       op_count=tr.get("op_count"), translator=tr.get("translator") or "csg_ast_v1",
                       repaired=bool(tr.get("repaired")),
                       repair_actions=[a for rp in (tr.get("sketch_repairs") or [])
                                       for a in rp.get("actions", [])])
            if compile_check:
                try:
                    from pipeline import cad_candidate
                    cc = cad_candidate.compile_program(
                        tr["program"],
                        out_dir=os.path.join(out_dir or ".", "compiled", s["id"]),
                        name="hit_" + s["id"])
                    row["compile"] = {"ok": bool(cc.get("ok")),
                                      "volume_mm3": (cc.get("kernel") or {}).get("volume_mm3"),
                                      "code": cc.get("failure_code")}
                except Exception as e:
                    row["compile"] = {"ok": False, "error": repr(e)[:200]}
            rows.append(row)
            continue
        row.update(outcome="TRANSLATE_FAILED", code=tr.get("code"), code_chars=len(code_txt),
                   translate_text=str(tr.get("text"))[:200])
        if with_sandbox:
            sb = sandbox_exec.execute_cadquery(
                code_txt, out_dir=os.path.join(out_dir or ".", "sandbox", s["id"]),
                name="hit_" + s["id"])
            row["sandbox"] = {"ok": bool(sb.get("ok")), "code": sb.get("code"),
                              "kernel_ok": bool((sb.get("kernel") or {}).get("ok")),
                              "isolation_level": (sb.get("isolation") or {}).get("level")}
            if sb.get("ok"):
                row["outcome"] = "SANDBOX_OK"
        rows.append(row)
    n = len(rows)
    counts = {}
    for r in rows:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    n_http_ok = sum(1 for r in rows if r["outcome"] not in ("HTTP_ERROR", "SAMPLE_BUILD_FAILED"))
    answered = [r for r in rows if r.get("is_neural_inference") is not None]
    n_neural = sum(1 for r in answered if r["is_neural_inference"] is True)
    n_code = sum(1 for r in rows
                 if r["outcome"] in ("TRANSLATED", "TRANSLATE_FAILED", "SANDBOX_OK"))
    n_trans = counts.get("TRANSLATED", 0)
    n_sbx = counts.get("SANDBOX_OK", 0)
    n_raw = sum(1 for r in rows if r.get("outcome") == "TRANSLATED" and not r.get("repaired"))
    n_rep = sum(1 for r in rows if r.get("outcome") == "TRANSLATED" and r.get("repaired"))
    n_comp = sum(1 for r in rows if (r.get("compile") or {}).get("ok") is True)
    n_comp_try = sum(1 for r in rows if "compile" in r)
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "endpoint": endpoint, "samples": n, "http_ok": n_http_ok,
        "code_outputs": n_code,
        "server_flagged_rows": len(answered),
        "server_claims_neural": n_neural,
        "is_neural_inference": bool(answered) and n_neural == len(answered),
        "counts": counts,
        "translate_hit_rate": round(n_trans / n, 4) if n else None,
        "raw_translate_hits": n_raw,
        "repaired_translate_hits": n_rep,
        "raw_translate_hit_rate": round(n_raw / n, 4) if n else None,
        "repaired_only_rate": round(n_rep / n, 4) if n else None,
        "compile_checked": n_comp_try,
        "compile_hits": n_comp,
        "compile_hit_rate": round(n_comp / n, 4) if n and n_comp_try else None,
        "sandbox_rescue_rate": round(n_sbx / n, 4) if n else None,
        "combined_rate": round((n_trans + n_sbx) / n, 4) if n else None,
        "with_sandbox": with_sandbox,
        "elapsed_s": round(time.time() - t_all, 2),
        "rows": rows,
        "limits": [
            "命中率=翻译器接受的模型输出/样本总数；翻译通过≠几何正确，仍需内核/判官核对",
            "TRANSLATED 分两档：raw_translate_hits（原样通过，repaired=false）与 "
            "repaired_translate_hits（仅靠 V3.18 确定性草图修复层修过才通过，动作见 row.repair_actions），"
            "两率分列不混算；compile_hits 为 translate 后经 build123d 内核编译+STEP 复检有效的数量",
            "is_neural_inference 取服务端自报：所有带自报字段的回答都为 true 才为 true"
            "（含 502 EMPTY_OUTPUT 响应）；桩服务为 false",
            "样本为本项目基准件表面采样归一化点云（256 点），与官方 DeepCAD/Fusion360 评测分布不同，仅作迁移性参考",
        ],
    }
    if codes_out:
        os.makedirs(os.path.dirname(os.path.abspath(codes_out)), exist_ok=True)
        with open(codes_out, "w", encoding="utf-8") as f:
            json.dump(codes, f, ensure_ascii=False, indent=2)
    return report


# ----------------------------------------------------------------------------
# 自检：本地桩服务（非神经推理），验证统计口径
# ----------------------------------------------------------------------------
_STUB_CODES = {
    "0": ("import cadquery as cq\nresult = cq.Workplane('XY').box(100, 60, 10)\n", "cadquery"),
    "1": ("import cadquery as cq\na = cq.Workplane('XY').box(100, 60, 10)\n"
          "b = cq.Workplane('XY').cylinder(8, 30)\nresult = a.cut(b)\n", "cadquery"),
    "2": ("import cadquery as cq\nresult = cq.Workplane('XY').box(100, 60, 10).fillet(2)\n", "cadquery"),
    "3": ("import cadquery as cq\nresult = cq.Workplane('YZ').box(1, 1, 1)\n", "cadquery"),
    "4": ("not python at all ((", "cadquery"),
    "5": ("import cadquery as cq\nresult = cq.Workplane('XY').box(50, 50, 5)\n", "cadquery"),
}


def self_test(out_dir):
    """起本地桩 HTTP 服务对 6 个样本给出混合结果，验证统计口径（非真实神经推理）。"""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8"))
            obs = body.get("observation") or {}
            pts = obs.get("points") or []
            ok_pts = (len(pts) == 256 and all(len(p) == 3 for p in pts))
            # 与 tools/cadrecode/server.py 同契约：{model, observation:{points}}；契约不符按真实服务那样回 400
            if not ok_pts or body.get("model") != "cad_recode":
                data = json.dumps({"ok": False, "code": "BAD_POINTS",
                                   "error": "need {model, observation:{points:256x3}}"}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            idx = str(self.server.seq % 6)
            self.server.seq += 1
            code_txt, _ = _STUB_CODES.get(idx, ("", "x"))
            out = {"ok": True, "cadquery_code": code_txt, "is_neural_inference": False,
                   "backend_kind": "stub_selftest"}
            data = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.seq = 0
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        samples = make_samples(os.path.join(out_dir, "sample_build"), n=256)
        samples = [dict(s, ok=True, points=s.get("points") or [[0.0, 0.0, 0.0]] * 256) for s in samples]
        rep = evaluate(samples, "http://127.0.0.1:%d/infer" % port, out_dir=out_dir,
                       with_sandbox=False)
        rep["stub"] = True
        return rep
    finally:
        srv.shutdown()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="http://127.0.0.1:8091/infer")
    ap.add_argument("--out", default=None)
    ap.add_argument("--samples", default=None, help="已采样的 samples.json（缺省现场采样）")
    ap.add_argument("--samples-dir", default="_v310_tmp/hit_samples")
    ap.add_argument("--with-sandbox", action="store_true")
    ap.add_argument("--compile-check", action="store_true")
    ap.add_argument("--max-new-tokens", type=int, default=None)
    ap.add_argument("--codes-out", default=None, help="保存模型完整输出源码的 JSON 路径")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args(argv)
    out_dir = os.path.dirname(os.path.abspath(a.out)) if a.out else os.path.join(ROOT, "_v310_tmp")
    if a.self_test:
        rep = self_test(os.path.join(out_dir, "selftest"))
    else:
        if a.samples and os.path.isfile(a.samples):
            samples = json.load(open(a.samples, "r", encoding="utf-8"))
        else:
            samples = make_samples(os.path.join(ROOT, a.samples_dir), n=256)
        rep = evaluate(samples, a.endpoint, timeout=a.timeout, with_sandbox=a.with_sandbox,
                       out_dir=out_dir, max_new_tokens=a.max_new_tokens,
                       codes_out=a.codes_out, compile_check=a.compile_check)
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
