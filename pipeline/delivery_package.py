# -*- coding: utf-8 -*-
"""候选交付包：cadcmd/1 → STEP + 原生可编辑 FCStd + 国标 2D 工程图/BOM/干涉 + 公差链（V3.9）。

把「工程交付面」从模块各自可用拼成一条可复跑链路：
  1) 几何内核编译：OCP B-Rep + 磁盘 STEP 复检（cad_candidate.compile_program）
  2) 可编辑特征树：Spreadsheet + 原生 Part 特征 + 表达式 + undo/redo（candidate_fc）
  3) 一致性核对：编译体积 vs FreeCAD 特征树体积 / STEP 复测（独立 venv）
  4) 二维工程图：TechDraw 三视图 + A-A 剖视 + 自动尺寸 + BOM + 干涉（fc_drawing）
  5) 公差链：仅当调用方提供链数据时计算（tolerance_chain.check）；未提供返回
     needs_input，不编造公差/材料验收值
  6) manifest.json：产物路径、大小、SHA256、各门结果与诚实边界
"""
import hashlib
import json
import os
import time

try:
    from . import cad_candidate, candidate_fc, fc_drawing, tolerance_chain, step_verify
except ImportError:
    import cad_candidate
    import candidate_fc
    import fc_drawing
    import tolerance_chain
    import step_verify


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _bom_and_view_names(program, fc_tree):
    """从 FC 对象表推导 BOM 组件（基体 + ADD 图元 + 门板组件；CUT 刀具不计入 BOM）。"""
    names = [o["name"] for o in fc_tree.get("objects", [])]
    bom = []
    if "BaseTemplate" in names:
        bom.append("BaseTemplate")
    for i, c in enumerate([x for x in program["commands"]
                           if x["op"] in ("ADD_BOX", "ADD_CYL", "CUT_BOX", "CUT_CYL",
                                          "ADD_SKETCH", "CUT_SKETCH")]):
        if c["op"].startswith("ADD_"):
            if c["op"] == "ADD_SKETCH":
                name = "Op%02d_Extrude" % i
            else:
                name = "Op%02d_Box" % i if c["op"] == "ADD_BOX" else "Op%02d_Cyl" % i
            if name in names:
                bom.append(name)
    for n in names:
        if n.startswith("Door") and n not in bom:
            bom.append(n)
    return bom, [fc_tree.get("name") or "CandidateFinal"]


def build_delivery(program, out_dir=None, name="candidate_delivery", title=None,
                   drawing_number=None, tolerance=None, edit=None, do_drawing=True,
                   timeout=900):
    """生成候选交付包；返回结构化结果与 manifest 路径。"""
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    title = title or "候选模型交付图（AI 候选，待人工确认）"
    drawing_number = drawing_number or "CAND-00-00"
    res = {"ok": False, "status": "failed", "out_dir": out_dir,
           "delivery_tier": "L1_editable",
           "architecture": "AI出候选 → 几何内核校验 → 视觉判官打分 → 人工确认",
           "auto_release_allowed": False,
           "stages": {}, "artifacts": {}}

    # 1) 几何内核编译
    comp = cad_candidate.compile_program(program, out_dir=os.path.join(out_dir, "compile"),
                                         name=name, export=True)
    res["stages"]["kernel_compile"] = {
        "ok": bool(comp.get("ok")), "code": comp.get("failure_code"),
        "volume_mm3": (comp.get("kernel") or {}).get("volume_mm3"),
        "solids": (comp.get("kernel") or {}).get("solids"),
        "bbox_mm": (comp.get("kernel") or {}).get("bbox_mm"),
        "step": comp.get("step"), "text": comp.get("text")}
    if not comp.get("ok"):
        res["code"] = comp.get("failure_code") or "COMPILE_FAILED"
        res["text"] = "内核编译未通过，交付包中止：%s" % comp.get("text")
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res

    # 2) 可编辑特征树
    fc = candidate_fc.to_fcstd(program, out_dir=os.path.join(out_dir, "fcstd"),
                               name=name, edit=edit, verify=True, timeout=timeout)
    res["stages"]["editable_fcstd"] = {
        "ok": bool(fc.get("ok")), "code": fc.get("code"),
        "fcstd": fc.get("fcstd"), "step": fc.get("step"),
        "parametric": fc.get("parametric"), "step_verify": fc.get("step_verify"),
        "reopen": (fc.get("tree") or {}).get("reopen"), "text": fc.get("text")}
    if not fc.get("ok"):
        res["code"] = fc.get("code") or "FCSTD_FAILED"
        res["text"] = "候选转可编辑特征树失败：%s" % fc.get("text")
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res
    tree = fc.get("tree") or {}
    v_k = float((comp.get("kernel") or {}).get("volume_mm3") or 0.0)
    v_f = float((tree.get("baseline") or {}).get("volume_mm3") or 0.0)
    rel = abs(v_k - v_f) / v_k if v_k > 0 else 1.0
    res["stages"]["volume_consistency"] = {
        "ok": rel <= 0.005, "compile_mm3": v_k, "fcstd_mm3": v_f,
        "relative_diff": round(rel, 6),
        "text": "编译体积 %.1f mm³ vs FCStd %.1f mm³（相对差 %.4f%%）" % (v_k, v_f, rel * 100)}

    # 3) 工程图 + BOM + 干涉
    bom_names, view_names = _bom_and_view_names(program, tree)
    if do_drawing:
        bb = (tree.get("baseline") or {}).get("bbox_mm") or [1000.0, 1000.0, 1000.0]
        max_dim = max(float(v) for v in bb) or 1000.0
        scale = max(0.02, min(0.25, 240.0 / max_dim))
        # V3.11：generic_csg 单件候选的 BOM 只有 ADD 组件（CUT 刀具不入表），阈值按组件数；
        # 模板候选仍按 ≥3（默认模板候选只有 1 行 BOM 时继续被拒，不迁就）
        bom_min = max(1, len(bom_names)) if program.get("template") == "generic_csg" else 3
        dr = fc_drawing.make_drawing({
            "fcstd": fc["fcstd"], "name": name + "_drawing", "title": title,
            "drawing_number": drawing_number, "scale": round(scale, 4),
            "interference": True, "view_objects": view_names, "bom_objects": bom_names,
            "bom_min": bom_min,
        }, out_dir=os.path.join(out_dir, "drawing"))
        res["stages"]["drawing"] = {
            "ok": bool(dr.get("ok")), "code": dr.get("code"), "gate": dr.get("gate"),
            "bom_count": len(dr.get("bom") or []),
            "bom_objects": [b.get("name") for b in (dr.get("bom") or [])],
            "dimensions": [d.get("name") for d in (dr.get("dimensions") or [])],
            "interference": dr.get("interference"),
            "dxf": dr.get("dxf"), "svg": dr.get("svg"), "pdf": dr.get("pdf"),
            "text": dr.get("text")}
        for k in ("dxf", "svg", "pdf"):
            if dr.get(k):
                res["artifacts"]["drawing_" + k] = dr[k]

    # 4) 公差链（只算不猜）
    if tolerance:
        tc = tolerance_chain.check(tolerance)
        res["stages"]["tolerance_chain"] = {
            "ok": bool(tc.get("ok")), "status": tc.get("status"),
            "code": tc.get("code"), "text": tc.get("text") or tc.get("summary"),
            "result": {k: tc[k] for k in ("worst_case", "rss", "mc", "summary")
                       if k in tc}}
    else:
        res["stages"]["tolerance_chain"] = {
            "ok": None, "status": "needs_input", "code": "TOLERANCE_CHAIN_NOT_PROVIDED",
            "text": "未提供公差链数据：不编造公差/材料验收值；投产前须由设计方补齐尺寸链"}

    for k, p in (("compile_step", comp.get("step")), ("compile_glb", comp.get("glb")),
                 ("fcstd", fc.get("fcstd")), ("fcstd_step", fc.get("step"))):
        if p and os.path.isfile(p):
            res["artifacts"][k] = p

    checks = [res["stages"]["kernel_compile"]["ok"], res["stages"]["editable_fcstd"]["ok"],
              res["stages"]["volume_consistency"]["ok"]]
    if do_drawing:
        checks.append(res["stages"]["drawing"]["ok"])
        # BOM 与干涉证据必须存在（干涉数不阻断，交由人工判定）
        ix = res["stages"]["drawing"].get("interference") or {}
        checks.append(bool(ix.get("checked")))
    res["ok"] = all(checks)
    res["status"] = "ok" if res["ok"] else "failed"
    if not res["ok"]:
        failed = [k for k, v in res["stages"].items()
                  if isinstance(v, dict) and v.get("ok") is False]
        res["code"] = "DELIVERY_STAGE_FAILED"
        res["text"] = "交付包未全过：失败阶段 %s" % ", ".join(failed)
    else:
        d = res["stages"].get("drawing") or {}
        res["text"] = ("交付包完成：STEP + 可编辑 FCStd（%s）+ 4 视图图纸（%s）+ BOM %d 条 + 干涉 %d 处；"
                       "公差链 %s；仍需视觉判官与人工确认后方可放行" % (
                           (res["stages"]["editable_fcstd"].get("parametric") or {}).get("text", ""),
                           d.get("text") or "未出图", d.get("bom_count") or 0,
                           ((d.get("interference") or {}).get("intersecting_pairs") or 0),
                           "已计算" if tolerance else "未提供（needs_input）"))
    for p in res["artifacts"].values():
        if os.path.isfile(p):
            res.setdefault("artifact_sha256", {})[os.path.basename(p)] = _sha256(p)
    res["manifest"] = _write_manifest(out_dir, name, res)
    return res


def build_delivery_from_step(step_path, out_dir=None, name="l2_step_candidate",
                             program_source=None, note=None):
    """L2 STEP 候选交付分档（V3.15，B/C 矛盾 1 的显式分档）。

    沙箱/外部 STEP 候选没有 cadcmd/1 program，进不了 build_delivery 的可编辑特征树；
    本函数只做磁盘 STEP 独立 B-Rep 复检 + 清单登记，明确标注：
      delivery_tier = L2_step_only、editable_fcstd = None、无图纸/BOM、
      auto_release_allowed = False。不得冒充 L1 可编辑交付。
    """
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    res = {"ok": False, "status": "failed", "out_dir": out_dir,
           "delivery_tier": "L2_step_only",
           "architecture": "AI出候选 → 隔离沙箱/外部 STEP → OCP 内核复检 → 视觉判官 → 人工确认",
           "auto_release_allowed": False,
           "program": None, "program_source": program_source or "sandbox_step",
           "stages": {}, "artifacts": {}}
    if not step_path or not os.path.isfile(step_path):
        res["code"] = "STEP_MISSING"
        res["text"] = "L2 STEP 候选文件不存在"
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res
    kc = cad_candidate.kernel_check_step(step_path)
    res["stages"]["kernel_step_check"] = {"ok": bool(kc.get("ok")), "code": kc.get("code"),
                                          "bytes": kc.get("bytes"), "solids": kc.get("solids"),
                                          "brep_valid": kc.get("brep_valid")}
    res["stages"]["editable_fcstd"] = {"ok": False, "code": "L2_NO_PROGRAM",
                                       "fcstd": None, "parametric": None,
                                       "text": "L2 STEP 候选没有 cadcmd/1 program，不生成可编辑特征树"}
    if not kc.get("ok"):
        res["code"] = "L2_STEP_INVALID"
        res["text"] = "L2 STEP 候选未过 OCP 内核复检：%s" % kc.get("code")
        res["manifest"] = _write_manifest(out_dir, name, res)
        return res
    import shutil
    dst = os.path.join(out_dir, name + ".step")
    if os.path.abspath(step_path) != os.path.abspath(dst):
        shutil.copyfile(step_path, dst)
    res["artifacts"]["step"] = dst
    res["artifact_sha256"] = {os.path.basename(dst): _sha256(dst)}
    res["ok"] = True
    res["status"] = "step_candidate_ok"
    res["text"] = ("L2 STEP 候选已登记（%d B，%d solid，B-Rep 有效）；"
                   "无特征树/图纸/BOM，不得作为可编辑交付，仍须视觉判官与人工确认%s" % (
                       kc.get("bytes") or os.path.getsize(dst), kc.get("solids") or 0,
                       ("；" + note) if note else ""))
    res["manifest"] = _write_manifest(out_dir, name, res)
    return res


def _write_manifest(out_dir, name, res):
    path = os.path.join(out_dir, name + "_manifest.json")
    data = dict(res)
    data["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    data["limits"] = [
        "AI 候选仅为初模，不得跳过视觉判官与人工确认直接投产",
        "模板基体为冻结 STEP（模板内部参数化由 fc_param_tree 管理）；ADD/CUT 图元为可编辑原生特征",
        "材料 Q235B 与未注公差 GB/T 1804-m 为占位参照，投产前须人工确认",
        "公差链未提供时返回 needs_input，不编造",
        "交付分档：L1_editable=有 cadcmd/1 program 且生成可编辑特征树；L2_step_only=仅 STEP 候选，无特征树/图纸/BOM，不可冒充可编辑交付",
    ]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    return path


if __name__ == "__main__":
    import sys
    prog = json.loads(sys.argv[1]) if len(sys.argv) > 1 else cad_candidate.default_program("drum_screen")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "_delivery_out")
    print(json.dumps(build_delivery(prog, out), ensure_ascii=False, indent=2, default=str))
