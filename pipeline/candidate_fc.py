# -*- coding: utf-8 -*-
"""候选程序 → FreeCAD 原生可编辑特征树（V3.9，补 P0「缺可编辑性」的候选路径）。

问题：V3.6 的 fc_param_tree 只覆盖滚筒筛模板；cadcmd/1 候选仍是一次性脚本产物
（build123d → STEP），车间/设计人员无法在特征树里手改。

本模块把任何 cadcmd/1 程序编译成原生 .FCStd：
  - Spreadsheet `Params`：模板参数 + 每条 ADD/CUT 命令的尺寸/位置都落成别名单元格；
  - 模板基体：按当前参数导出的 STEP 作为冻结 `BaseTemplate` 基体特征（诚实边界：
    模板内部细节仍由模板 + fc_param_tree 管理，不在此处展开）；
  - 每条 ADD_BOX/CUT_BOX/ADD_CYL/CUT_CYL：原生 Part::Box / Part::Cylinder，
    Length/Radius/Placement 全部用表达式绑定 Params 别名；
  - 布尔历史：Part::Cut / Part::MultiFuse 链；ADD_FRONT_DOOR 门板按实体冻结为
    Part::Feature 组件（保留 BOM 条目）；
  - UndoMode=1：改单元格 → 重算 → undo → redo 实测（证明是真特征树而非重跑脚本）。
"""
import json
import os

try:
    from . import cad_candidate, fc_runtime, oss_build
except ImportError:
    import cad_candidate
    import fc_runtime
    import oss_build

PRIMARY_ALIAS = {"ADD_BOX": "lx", "CUT_BOX": "lx", "ADD_CYL": "r", "CUT_CYL": "r"}


def _export_component(shape, path):
    if not oss_build.export_step_ocp(shape, path):
        raise RuntimeError("组件 STEP 导出失败：%s" % path)


def prepare_payload(program, out_dir, name):
    """宿主侧（有 build123d/OCP）：校验 + 导出模板基体与门板组件 STEP，返回 worker payload。"""
    v = cad_candidate.validate_program(program)
    if not v["ok"]:
        e0 = v["errors"][0]
        return None, {"ok": False, "status": "rejected", "code": e0["code"],
                      "validation": v, "text": "程序校验失败：%s" % e0["message"]}
    tpl = program["template"]
    csg = tpl == "generic_csg"
    params = {} if csg else dict(oss_build.DEFAULTS[tpl])
    asset_dir = os.path.join(out_dir, name + "_assets")
    os.makedirs(asset_dir, exist_ok=True)
    base_step = None
    frozen = []
    sketch_assets = []
    ops = []
    door_idx = 0
    for c in program["commands"]:
        op = c["op"]
        if op == "PARAM":
            params[c["name"]] = c["value"]
        elif op == "BUILD_TEMPLATE":
            if not csg:
                base_shape, _ = oss_build._BUILDERS[tpl](params)
                base_step = os.path.join(asset_dir, "base_template.step")
                _export_component(base_shape, base_step)
        elif op == "ADD_FRONT_DOOR":
            for sld, tag in cad_candidate._front_door_solids(c.get("params")):
                door_idx += 1
                fp = os.path.join(asset_dir, "door_%02d_%s.step" % (door_idx, tag))
                _export_component(sld, fp)
                frozen.append({"label": "Door%02d_%s" % (door_idx, tag), "step": fp})
        elif c["op"] in ("ADD_SKETCH", "CUT_SKETCH"):
            from . import sketch_kernel
            fr = sketch_kernel.frame(c["plane"], (0.0, 0.0, 0.0))
            regions = c.get("regions") if "regions" in c else [c["loops"]]
            comp = sketch_kernel._compound_of([sketch_kernel.make_face(lps, fr) for lps in regions])
            from build123d import Shape
            fp = os.path.join(asset_dir, "sketch_face_%02d.step" % len(ops))
            _export_component(Shape.cast(comp), fp)
            sketch_assets.append({"index": len(ops), "face_step": fp,
                                  "plane": c["plane"], "origin": list(c["origin"]),
                                  "distance": float(c["distance"])})
            item = dict(c)
            item["index"] = len(ops)
            ops.append(item)
        else:
            item = dict(c)
            item["index"] = len(ops)
            ops.append(item)
    return {"csg": csg, "template": tpl, "params": params, "base_step": base_step,
            "frozen": frozen, "sketch_assets": sketch_assets,
            "ops": ops, "name": name, "out_dir": out_dir}, None


def to_fcstd(program, out_dir=None, name="candidate_fc", edit=None, verify=True,
             timeout=600):
    """cadcmd/1 → 原生可编辑 .FCStd；返回特征树、编辑联动证据与 STEP 复测。"""
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    payload, err = prepare_payload(program, out_dir, name)
    if err:
        return err
    payload["edit"] = edit or {}
    r = fc_runtime.run_worker("candidate", payload, timeout=timeout)
    if not r.get("ok"):
        return r
    tree = r.get("tree") or {}
    native = [o for o in tree.get("objects", []) if o.get("type") in
              ("Part::Box", "Part::Cylinder", "Part::Cut", "Part::MultiFuse",
               "Part::Extrusion", "Sketcher::SketchObject")]
    para = tree.get("parametric") or {}
    r["parametric"] = {
        "ok": bool(para.get("ok")),
        "cell_count": len(tree.get("aliases") or {}),
        "expression_count": sum(len(v) for v in (tree.get("expressions") or {}).values()),
        "object_count": tree.get("object_count", 0),
        "native_feature_count": len(native),
        "undo_mode": tree.get("undo_mode"),
        "edit_trace": tree.get("edit_trace") or {},
        "text": "可编辑特征树：%d 对象、%d 别名单元格、%d 条表达式；%s" % (
            tree.get("object_count", 0), len(tree.get("aliases") or {}),
            len(tree.get("expressions") or {}), para.get("text") or ""),
    }
    if verify:
        try:
            try:
                from . import step_verify
            except ImportError:
                import step_verify
            sv = step_verify.verify(r["step"])
            r["step_verify"] = {"ok": bool(sv.get("ok")), "status": sv.get("status"),
                                "via": sv.get("via")}
        except Exception as e:
            r["step_verify"] = {"ok": False, "error": repr(e)}
    r["backend"] = "FreeCAD %s headless (Spreadsheet + Part::Box/Cylinder/Extrusion/Cut/MultiFuse)" % (
        r.get("runtime", {}).get("version") or "?")
    r["text"] = ("候选已转原生可编辑特征树：%s；FCStd %d B；%s" % (
        r["parametric"]["text"], os.path.getsize(r["fcstd"]) if os.path.isfile(r.get("fcstd", "")) else 0,
        "STEP 独立复测通过" if (r.get("step_verify") or {}).get("ok") else "STEP 复测未通过/未执行"))
    return r


if __name__ == "__main__":
    import sys
    prog = json.loads(sys.argv[1]) if len(sys.argv) > 1 else cad_candidate.default_program("drum_screen")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "_candidate_fc_out")
    print(json.dumps(to_fcstd(prog, out), ensure_ascii=False, indent=2, default=str))
