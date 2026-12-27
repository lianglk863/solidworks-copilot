# -*- coding: utf-8 -*-
"""受控 CAD 候选初模生成器与命令序列修复（V3.8）。

学习移植自开源生成式/反求 CAD 工作的三项可落地机制，但不伪造神经推理：
  1) CAD-Recode / UniCAD-MLLM 的「可执行参数化 CAD 程序」思想 → 受控 cadcmd/1
     命令序列（PARAM / BUILD_TEMPLATE / ADD_BOX / ADD_CYL / CUT_BOX / CUT_CYL），
     严格语法与数值范围校验，绝不 eval 任意 Python 字符串；
  2) VGGT-CAD 的「几何感知视图选择 + 相机/几何先验多候选」思想 → OpenCV 清晰度/
     覆盖度/冗余度贪婪选帧 + 标尺定标后的参数假设族（无标尺则强制比例模型）；
  3) 针对论文实测的命令序列失效率（VGGT-CAD VideoCAD IR=0.3020）→ 结构化错误码、
     有界参数夹紧/坏命令丢弃修复，并给出可复跑的 raw vs repaired 失效率统计。

几何解码后端：build123d 0.13 + OCP/OpenCascade 8.0.1（无 SolidWorks 依赖）。
开源许可：build123d Apache-2.0、OCP/OpenCascade LGPL-2.1+、trimesh MIT、OpenCV Apache-2.0。
"""
import copy
import json
import math
import os
import random

try:
    from . import oss_build
except ImportError:
    import oss_build

SCHEMA = "cadcmd/1"
MAX_COMMANDS = 64
MAX_BODY_MM = 50000.0
MIN_BODY_MM = 0.1
MAX_DROPS = 8

COMMANDS = ("PARAM", "BUILD_TEMPLATE", "ADD_BOX", "ADD_CYL", "CUT_BOX", "CUT_CYL",
            "ADD_SKETCH", "CUT_SKETCH", "ADD_FRONT_DOOR")
# generic_csg：不依赖重模板的纯 CSG 命令流（V3.9，供 CadQuery→cadcmd/1 翻译器落地）。
VIRTUAL_TEMPLATES = ("generic_csg",)
ALL_TEMPLATES = tuple(oss_build.TEMPLATES) + VIRTUAL_TEMPLATES
AXES = ("X", "Y", "Z")
COUNT_KEYS = ("gusset_n", "hole_cols", "hole_rows", "hoop_n")
DOOR_DEFAULTS = {
    "door_w": 559.0, "door_h": 1060.0, "door_z0": 488.0,
    "win_w": 250.0, "win_h": 452.0, "win_cx": 267.0, "win_cz": 938.0,
    "y_front": -651.0, "door_t": 20.0,
}
SIGNED_DOOR_KEYS = ("y_front",)
BASE_PALETTE = [
    (0.91, 0.93, 0.92, 1.0), (0.58, 0.63, 0.66, 1.0),
    (0.40, 0.45, 0.48, 1.0), (0.40, 0.45, 0.48, 1.0),
    (0.40, 0.45, 0.48, 1.0), (0.40, 0.45, 0.48, 1.0),
    (0.91, 0.93, 0.92, 1.0), (0.91, 0.93, 0.92, 1.0),
    (0.91, 0.93, 0.92, 1.0), (0.91, 0.93, 0.92, 1.0),
    (0.76, 0.80, 0.81, 1.0), (0.91, 0.93, 0.92, 1.0),
    (0.91, 0.93, 0.92, 1.0),
]
COLOR_BY_TAG = {
    "teal": (0.18, 0.60, 0.59, 1.0),
    "dark": (0.14, 0.17, 0.19, 1.0),
    "steel": (0.58, 0.63, 0.66, 1.0),
    "white": (0.91, 0.93, 0.92, 1.0),
}


def _err(code, index, msg):
    return {"code": code, "index": index, "message": msg}


def validate_program(program):
    """严格命令语法/范围校验；返回 {ok, errors, warnings, command_count}。"""
    errors, warnings = [], []
    if not isinstance(program, dict):
        return {"ok": False, "errors": [_err("BAD_SCHEMA", -1, "程序必须是 JSON 对象")],
                "warnings": [], "command_count": 0}
    if program.get("schema") != SCHEMA:
        errors.append(_err("BAD_SCHEMA", -1, "schema 必须为 %r" % SCHEMA))
    tpl = program.get("template", "")
    if tpl not in ALL_TEMPLATES:
        errors.append(_err("UNKNOWN_TEMPLATE", -1, "未知模板 %r" % tpl))
    cmds = program.get("commands")
    if not isinstance(cmds, list) or not cmds:
        errors.append(_err("MISSING_COMMANDS", -1, "commands 必须是非空数组"))
        cmds = []
    if len(cmds) > MAX_COMMANDS:
        errors.append(_err("TOO_MANY_COMMANDS", -1, "命令数 %d > %d" % (len(cmds), MAX_COMMANDS)))
        cmds = cmds[:MAX_COMMANDS]
    defaults = oss_build.DEFAULTS.get(tpl, {})
    has_build = False
    csg = tpl == "generic_csg"
    has_solid = False
    for i, c in enumerate(cmds):
        if not isinstance(c, dict):
            errors.append(_err("BAD_TYPE", i, "命令必须是对象"))
            continue
        op = c.get("op")
        if op not in COMMANDS:
            errors.append(_err("UNKNOWN_OP", i, "非法命令 op=%r（禁止任意代码执行）" % op))
            continue
        if op == "PARAM":
            name, val = c.get("name"), c.get("value")
            if not isinstance(name, str) or name not in defaults:
                errors.append(_err("UNKNOWN_PARAM", i, "参数 %r 不属于模板 %s" % (name, tpl)))
                continue
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                errors.append(_err("BAD_TYPE", i, "参数 %s 必须是有限数值" % name))
                continue
            lo, hi = (0, 1000) if name in COUNT_KEYS else (MIN_BODY_MM, MAX_BODY_MM)
            if not (lo <= float(val) <= hi):
                errors.append(_err("PARAM_RANGE", i, "参数 %s=%s 越界 [%s,%s]" % (name, val, lo, hi)))
        elif op == "BUILD_TEMPLATE":
            has_build = True
        elif op in ("ADD_BOX", "CUT_BOX"):
            size = c.get("size")
            if not isinstance(size, list) or len(size) != 3:
                errors.append(_err("MISSING_ARG", i, "%s 需要 size=[x,y,z]" % op))
            elif any(isinstance(v, bool) or not isinstance(v, (int, float))
                     or not math.isfinite(float(v)) or not (MIN_BODY_MM <= float(v) <= MAX_BODY_MM)
                     for v in size):
                errors.append(_err("PARAM_RANGE", i, "%s size 越界或非有限值" % op))
            if "center" in c and (not isinstance(c["center"], list) or len(c["center"]) != 3):
                errors.append(_err("MISSING_ARG", i, "%s center 必须是三元数组" % op))
            if "center" in c and isinstance(c["center"], list) and len(c["center"]) == 3:
                if any(isinstance(v, bool) or not isinstance(v, (int, float))
                       or not math.isfinite(float(v)) or abs(float(v)) > MAX_BODY_MM
                       for v in c["center"]):
                    errors.append(_err("PARAM_RANGE", i, "%s center 越界或非有限值" % op))
            if op == "ADD_BOX":
                has_solid = True
            elif csg and not has_solid:
                errors.append(_err("CUT_BEFORE_BASE", i, "generic_csg 的 %s 之前没有 ADD_* 基础实体" % op))
        elif op in ("ADD_CYL", "CUT_CYL"):
            r, h = c.get("radius"), c.get("height")
            if isinstance(r, bool) or not isinstance(r, (int, float)) or not (MIN_BODY_MM <= float(r) <= MAX_BODY_MM):
                errors.append(_err("PARAM_RANGE", i, "%s radius 越界" % op))
            if isinstance(h, bool) or not isinstance(h, (int, float)) or not (MIN_BODY_MM <= float(h) <= MAX_BODY_MM):
                errors.append(_err("PARAM_RANGE", i, "%s height 越界" % op))
            if c.get("axis", "Z") not in AXES:
                errors.append(_err("BAD_AXIS", i, "axis 必须属于 X/Y/Z"))
            if "center" in c:
                if not isinstance(c["center"], list) or len(c["center"]) != 3:
                    errors.append(_err("MISSING_ARG", i, "%s center 必须是三元数组" % op))
                elif any(isinstance(v, bool) or not isinstance(v, (int, float))
                         or not math.isfinite(float(v)) or abs(float(v)) > MAX_BODY_MM
                         for v in c["center"]):
                    errors.append(_err("PARAM_RANGE", i, "%s center 越界或非有限值" % op))
            if op == "ADD_CYL":
                has_solid = True
            elif csg and not has_solid:
                errors.append(_err("CUT_BEFORE_BASE", i, "generic_csg 的 %s 之前没有 ADD_* 基础实体" % op))
        elif op in ("ADD_SKETCH", "CUT_SKETCH"):
            errors.extend(_validate_sketch_cmd(c, i, csg, has_solid))
            if op == "ADD_SKETCH" and not errors:
                has_solid = True
        elif op == "ADD_FRONT_DOOR":
            if csg:
                errors.append(_err("UNSUPPORTED_OP", i, "generic_csg 模板不支持模板专属命令 ADD_FRONT_DOOR"))
            opts = c.get("params") or {}
            if not isinstance(opts, dict):
                errors.append(_err("BAD_TYPE", i, "ADD_FRONT_DOOR.params 必须是对象"))
            else:
                for k, v in opts.items():
                    if k not in DOOR_DEFAULTS:
                        errors.append(_err("UNKNOWN_PARAM", i, "未知门参数 %r" % k))
                    elif isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                        errors.append(_err("BAD_TYPE", i, "门参数 %s 必须是有限数值" % k))
                    else:
                        lo = -MAX_BODY_MM if k in SIGNED_DOOR_KEYS else MIN_BODY_MM
                        if not (lo <= float(v) <= MAX_BODY_MM):
                            errors.append(_err("PARAM_RANGE", i, "门参数 %s 越界" % k))
    if tpl in ALL_TEMPLATES and not has_build:
        errors.append(_err("MISSING_BUILD", -1, "程序缺少 BUILD_TEMPLATE"))
    if csg and not has_solid:
        errors.append(_err("NO_SOLID", -1, "generic_csg 程序至少需要一条 ADD_BOX/ADD_CYL/ADD_SKETCH"))
    return {"ok": not errors, "errors": errors, "warnings": warnings, "command_count": len(cmds)}


def _validate_sketch_cmd(c, i, csg, has_solid):
    """ADD_SKETCH / CUT_SKETCH 命令结构与数值范围校验（不执行任何代码）。"""
    try:
        from . import sketch_kernel
    except ImportError:
        import sketch_kernel
    errors = []
    op = c.get("op")
    plane = c.get("plane")
    if plane not in sketch_kernel.PLANES:
        errors.append(_err("BAD_PLANE", i, "plane 必须属于 %s" % tuple(sketch_kernel.PLANES)))
    origin = c.get("origin")
    if (not isinstance(origin, list) or len(origin) != 3
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(float(v)) or abs(float(v)) > MAX_BODY_MM for v in origin)):
        errors.append(_err("MISSING_ARG", i, "%s origin 必须是三元有限数值" % op))
    d = c.get("distance")
    if (isinstance(d, bool) or not isinstance(d, (int, float))
            or not math.isfinite(float(d)) or abs(float(d)) < 1e-4 or abs(float(d)) > MAX_BODY_MM):
        errors.append(_err("PARAM_RANGE", i, "%s distance 越界" % op))
    regions = c.get("regions") if "regions" in c else [c.get("loops")]
    if not isinstance(regions, list) or not (1 <= len(regions) <= sketch_kernel.MAX_LOOPS):
        errors.append(_err("BAD_REGIONS", i, "regions 须为 1..%d 个面域" % sketch_kernel.MAX_LOOPS))
        regions = []
    for ri, loops in enumerate(regions):
        if not isinstance(loops, list) or not (1 <= len(loops) <= sketch_kernel.MAX_LOOPS):
            errors.append(_err("BAD_LOOPS", i, "面域 %d 的 loops 须为 1..%d 条轮廓" % (
                ri, sketch_kernel.MAX_LOOPS)))
            continue
        for li, lp in enumerate(loops):
            edges = lp.get("edges") if isinstance(lp, dict) else None
            if not isinstance(edges, list) or not (1 <= len(edges) <= sketch_kernel.MAX_EDGES):
                errors.append(_err("BAD_EDGES", i, "面域 %d 轮廓 %d 边数越界" % (ri, li)))
                continue
            for ei, ed in enumerate(edges):
                if not isinstance(ed, dict) or ed.get("type") not in ("line", "arc3", "circle"):
                    errors.append(_err("BAD_EDGE", i, "面域 %d 轮廓 %d 边 %d 类型非法" % (ri, li, ei)))
                    continue
                keys = (("a", "b") if ed["type"] == "line" else
                        ("a", "m", "b") if ed["type"] == "arc3" else ("center",))
                for k in keys + (("radius",) if ed["type"] == "circle" else ()):
                    v = ed.get(k)
                    if k == "radius":
                        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                                or not math.isfinite(float(v)) or not (1e-4 <= float(v) <= MAX_BODY_MM):
                            errors.append(_err("PARAM_RANGE", i, "圆半径越界"))
                    elif (not isinstance(v, list) or len(v) != 2
                          or any(isinstance(x, bool) or not isinstance(x, (int, float))
                                 or not math.isfinite(float(x)) or abs(float(x)) > MAX_BODY_MM for x in v)):
                        errors.append(_err("BAD_POINT", i, "二维点 %s 越界或非数值" % k))
    if op == "CUT_SKETCH" and csg and not has_solid:
        errors.append(_err("CUT_BEFORE_BASE", i, "generic_csg 的 %s 之前没有 ADD_* 基础实体" % op))
    return errors


def _place(shape, center):
    from build123d import Vector
    if center:
        return shape.translate(Vector(float(center[0]), float(center[1]), float(center[2])))
    return shape


def _orient_cyl(cyl, axis):
    from build123d import Axis
    if axis == "Y":
        return cyl.rotate(Axis((0, 0, 0), (1, 0, 0)), 90.0)
    if axis == "X":
        return cyl.rotate(Axis((0, 0, 0), (0, 1, 0)), 90.0)
    return cyl


def _front_door_solids(opts=None):
    """按 V2 实测八边形双扇门 + 竖长观察窗生成真实 B-Rep，返回 [(solid, tag), ...]。"""
    from build123d import Box
    d = dict(DOOR_DEFAULTS)
    d.update(opts or {})
    sx = float(d["door_w"]) / 559.0
    sz = float(d["door_h"]) / 1060.0
    z0 = float(d["door_z0"])
    t = float(d["door_t"])
    yf = float(d["y_front"])
    yc = yf + t / 2.0
    # V2 右扇八边形轮廓（相对 SEAM=4、基准底 488、宽 559、高 1060 归一）
    base_poly = [(4, 0), (228, 0), (563, 270), (563, 735), (238, 1060), (4, 1060)]
    poly_r = [(x * sx, z0 + z * sz) for x, z in base_poly]
    poly_l = [(-x, z) for x, z in poly_r]
    wx, wz = float(d["win_cx"]) * sx, z0 + (float(d["win_cz"]) - 488.0) * sz
    ww, wh = float(d["win_w"]) * sx, float(d["win_h"]) * sz
    win_r = [(wx - ww / 2, wz - wh / 2), (wx + ww / 2, wz - wh / 2),
             (wx + ww / 2, wz + wh / 2), (wx - ww / 2, wz + wh / 2)]
    win_l = [(-x, z) for x, z in win_r]
    out = []
    for poly, win in ((poly_r, win_r), (poly_l, win_l)):
        leaf = oss_build._xz_prism(poly, t, yc)
        hole = oss_build._xz_prism(win, t + 6.0, yc)
        leaf = leaf.cut(hole)
        glass = oss_build._xz_prism(win, 4.0, yf + t - 2.0)
        out.append((leaf, "teal"))
        out.append((glass, "dark"))
    return out


def _compile_shape(program):
    """按 cadcmd/1 顺序生成 build123d Compound；返回 (shape, meta)。"""
    from build123d import Box, Cylinder, Compound, Shape
    try:
        from . import sketch_kernel
    except ImportError:
        import sketch_kernel
    csg = program["template"] == "generic_csg"
    params = {} if csg else dict(oss_build.DEFAULTS[program["template"]])
    built = None
    extras = []
    tags = []
    executed = 0
    for c in program["commands"]:
        op = c["op"]
        if op == "PARAM":
            params[c["name"]] = c["value"]
        elif op == "BUILD_TEMPLATE":
            if not csg:
                built, _ = oss_build._BUILDERS[program["template"]](params)
        elif op in ("ADD_BOX", "CUT_BOX"):
            s = [float(v) for v in c["size"]]
            sld = _place(Box(*s), c.get("center"))
            if csg:
                if op == "ADD_BOX":
                    built = sld if built is None else built.fuse(sld)
                    tags.append("steel")
                elif built is not None:
                    built = built.cut(sld)
                else:
                    raise RuntimeError("CUT_BOX 在基础实体之前执行")
            elif op == "ADD_BOX":
                extras.append(sld)
                tags.append("steel")
            elif built is not None:
                built = built.cut(sld)
            else:
                raise RuntimeError("CUT_BOX 在 BUILD_TEMPLATE 之前执行")
        elif op in ("ADD_CYL", "CUT_CYL"):
            sld = _orient_cyl(Cylinder(float(c["radius"]), float(c["height"])),
                              c.get("axis", "Z"))
            sld = _place(sld, c.get("center"))
            if csg:
                if op == "ADD_CYL":
                    built = sld if built is None else built.fuse(sld)
                    tags.append("steel")
                elif built is not None:
                    built = built.cut(sld)
                else:
                    raise RuntimeError("CUT_CYL 在基础实体之前执行")
            elif op == "ADD_CYL":
                extras.append(sld)
                tags.append("steel")
            elif built is not None:
                built = built.cut(sld)
            else:
                raise RuntimeError("CUT_CYL 在 BUILD_TEMPLATE 之前执行")
        elif op in ("ADD_SKETCH", "CUT_SKETCH"):
            if "regions" in c:
                topods = sketch_kernel.extrude_regions(c["regions"], c["plane"],
                                                       c["origin"], c["distance"])
            else:
                topods = sketch_kernel.extrude_sketch(c["loops"], c["plane"],
                                                      c["origin"], c["distance"])
            sld = Shape.cast(topods)
            if csg:
                if op == "ADD_SKETCH":
                    built = sld if built is None else built.fuse(sld)
                    tags.append("steel")
                elif built is not None:
                    built = built.cut(sld)
                else:
                    raise RuntimeError("CUT_SKETCH 在基础实体之前执行")
            elif op == "ADD_SKETCH":
                extras.append(sld)
                tags.append("steel")
            elif built is not None:
                built = built.cut(sld)
            else:
                raise RuntimeError("CUT_SKETCH 在 BUILD_TEMPLATE 之前执行")
        elif op == "ADD_FRONT_DOOR":
            for sld, tag in _front_door_solids(c.get("params")):
                extras.append(sld)
                tags.append(tag)
        executed += 1
    if built is None:
        return None, {"executed": executed, "error": "NO_SOLID"}
    if extras:
        built = Compound([built] + extras)
    return built, {"executed": executed, "params": params, "tags": tags}


def kernel_check_shape(shape):
    """OCP B-Rep 有效性 + 数值合理性检查（第一道几何内核门）。"""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    try:
        valid = bool(BRepCheck_Analyzer(shape.wrapped).IsValid())
    except Exception as e:
        return {"ok": False, "code": "BREP_CHECK_ERROR", "error": repr(e)}
    solids = shape.solids()
    m = oss_build.measure(shape)
    ex = TopExp_Explorer(shape.wrapped, TopAbs_SOLID)
    ns = 0
    while ex.More():
        ns += 1
        ex.Next()
    finite = all(math.isfinite(float(v)) for v in m["bbox_mm"] + [m["volume_mm3"]])
    ok = valid and ns >= 1 and len(solids) >= 1 and m["volume_mm3"] > 0 and finite
    code = "ok" if ok else ("BREP_INVALID" if not valid else "EMPTY_OR_DEGENERATE_SOLID")
    return {"ok": ok, "code": code, "brep_valid": valid, "solids": ns,
            "volume_mm3": m["volume_mm3"], "bbox_mm": m["bbox_mm"],
            "faces": m["faces"], "finite": finite}


def kernel_check_step(step_path):
    """独立重开磁盘 STEP 做第二道 B-Rep 有效性检查（不复用内存对象）。"""
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    if not os.path.isfile(step_path):
        return {"ok": False, "code": "STEP_MISSING"}
    r = STEPControl_Reader()
    if r.ReadFile(step_path) != IFSelect_RetDone:
        return {"ok": False, "code": "STEP_READ_FAILED"}
    r.TransferRoots()
    sh = r.OneShape()
    valid = bool(BRepCheck_Analyzer(sh).IsValid())
    ex = TopExp_Explorer(sh, TopAbs_SOLID)
    ns = 0
    while ex.More():
        ns += 1
        ex.Next()
    ok = valid and ns >= 1
    return {"ok": ok, "code": "ok" if ok else "STEP_BREP_INVALID",
            "brep_valid": valid, "solids": ns, "bytes": os.path.getsize(step_path)}


def compile_program(program, out_dir=None, name="cand", export=True):
    """校验 + 几何内核编译 + STEP/GLB 导出 + 磁盘 STEP 复检。"""
    v = validate_program(program)
    if not v["ok"]:
        return {"ok": False, "status": "rejected", "stage": "validate",
                "failure_code": v["errors"][0]["code"], "validation": v,
                "text": "命令序列校验失败：%s" % v["errors"][0]["message"]}
    try:
        shape, meta = _compile_shape(program)
        if shape is None:
            return {"ok": False, "status": "rejected", "stage": "compile",
                    "failure_code": "NO_SOLID", "validation": v, "text": "命令序列未编译出实体"}
        k = kernel_check_shape(shape)
        if not k["ok"]:
            return {"ok": False, "status": "rejected", "stage": "kernel",
                    "failure_code": k["code"], "kernel": k, "validation": v,
                    "text": "几何内核校验失败：%s" % k["code"]}
        res = {"ok": True, "status": "ok", "failure_code": None,
               "validation": v, "kernel": k, "commands_executed": meta["executed"],
               "params": meta.get("params", {}), "template": program["template"]}
        if export:
            out_dir = out_dir or os.getcwd()
            os.makedirs(out_dir, exist_ok=True)
            step = os.path.join(out_dir, name + ".step")
            glb = os.path.join(out_dir, name + ".glb")
            if not oss_build.export_step_ocp(shape, step):
                return dict(res, ok=False, status="rejected", stage="export",
                            failure_code="STEP_EXPORT_FAILED", text="STEP 导出失败")
            palette = None
            if program["template"] == "drum_screen":
                palette = list(BASE_PALETTE) + [COLOR_BY_TAG.get(t, (0.58, 0.63, 0.66, 1.0))
                                                for t in meta.get("tags", [])]
            oss_build.export_glb_trimesh(shape, glb, palette=palette)
            ks = kernel_check_step(step)
            res["kernel"]["step_roundtrip"] = ks
            res["step"], res["glb"] = os.path.abspath(step), os.path.abspath(glb)
            res["status"] = "ok" if ks["ok"] else "rejected"
            res["ok"] = ks["ok"]
            if not ks["ok"]:
                res["failure_code"] = ks["code"]
                res["stage"] = "step_roundtrip"
                res["text"] = "磁盘 STEP 复检失败：%s" % ks["code"]
            else:
                res["text"] = "候选编译通过：%d 条命令、%d 实体、体积 %.1f mm³、STEP 复检有效" % (
                    meta["executed"], k["solids"], k["volume_mm3"])
        else:
            res["text"] = "候选编译通过（未导出）：%d 实体" % k["solids"]
        return res
    except Exception as e:
        return {"ok": False, "status": "rejected", "stage": "compile",
                "failure_code": "KERNEL_EXCEPTION", "error": repr(e),
                "text": "几何内核构建异常：%r" % e}


def repair_program(program, validation=None, max_drops=MAX_DROPS):
    """有界修复：夹紧越界数值、丢弃坏命令、补 BUILD_TEMPLATE；返回 (新程序, 修复日志)。"""
    v = validation or validate_program(program)
    if v["ok"]:
        return copy.deepcopy(program), []
    bad = {}
    for e in v["errors"]:
        if e["index"] >= 0:
            bad.setdefault(e["index"], []).append(e["code"])
    defaults = oss_build.DEFAULTS.get(program.get("template"), {})
    repaired = copy.deepcopy(program)
    out, log, drops = [], [], 0
    for i, c in enumerate(repaired.get("commands") or []):
        codes = bad.get(i, [])
        code = codes[0] if codes else None
        if any(x in ("UNKNOWN_OP", "MISSING_ARG", "BAD_TYPE") for x in codes):
            if drops < max_drops:
                drops += 1
                log.append({"index": i, "action": "drop_command", "code": code})
            continue
        if "UNKNOWN_PARAM" in codes and c.get("op") == "PARAM":
            log.append({"index": i, "action": "drop_param", "code": "UNKNOWN_PARAM"})
            continue
        cc = copy.deepcopy(c)
        if cc.get("op") == "PARAM" and "PARAM_RANGE" in codes:
            name = cc["name"]
            lo, hi = (0, 1000) if name in COUNT_KEYS else (MIN_BODY_MM, MAX_BODY_MM)
            old = cc["value"]
            cc["value"] = max(lo, min(hi, float(old)))
            if name in COUNT_KEYS:
                cc["value"] = int(round(cc["value"]))
            log.append({"index": i, "action": "clamp", "code": "PARAM_RANGE",
                        "from": old, "to": cc["value"]})
        elif cc.get("op") in ("ADD_BOX", "CUT_BOX") and "PARAM_RANGE" in codes:
            cc["size"] = [max(MIN_BODY_MM, min(MAX_BODY_MM, float(x))) for x in cc["size"]]
            log.append({"index": i, "action": "clamp_vec", "code": "PARAM_RANGE"})
        elif cc.get("op") in ("ADD_CYL", "CUT_CYL") and "PARAM_RANGE" in codes:
            cc["radius"] = max(MIN_BODY_MM, min(MAX_BODY_MM, float(cc["radius"])))
            cc["height"] = max(MIN_BODY_MM, min(MAX_BODY_MM, float(cc["height"])))
            log.append({"index": i, "action": "clamp_vec", "code": "PARAM_RANGE"})
        elif cc.get("op") in ("ADD_CYL", "CUT_CYL") and "BAD_AXIS" in codes:
            cc["axis"] = "Z"
            log.append({"index": i, "action": "default_axis", "code": "BAD_AXIS"})
        elif cc.get("op") == "ADD_FRONT_DOOR" and any(
                x in ("UNKNOWN_PARAM", "PARAM_RANGE", "BAD_TYPE") for x in codes):
            opts = cc.get("params") if isinstance(cc.get("params"), dict) else {}
            opts = {k: v for k, v in opts.items() if k in DOOR_DEFAULTS}
            for k in list(opts.keys()):
                v = opts[k]
                lo = -MAX_BODY_MM if k in SIGNED_DOOR_KEYS else MIN_BODY_MM
                if isinstance(v, bool) or not isinstance(v, (int, float)) or \
                        not math.isfinite(float(v)) or not (lo <= float(v) <= MAX_BODY_MM):
                    opts[k] = DOOR_DEFAULTS[k]
            for k in DOOR_DEFAULTS:
                opts.setdefault(k, DOOR_DEFAULTS[k])
            cc["params"] = opts
            log.append({"index": i, "action": "repair_door_params", "code": code})
        out.append(cc)
    if any(e["code"] == "MISSING_BUILD" for e in v["errors"]) and defaults:
        out.insert(0, {"op": "BUILD_TEMPLATE"})
        log.append({"index": -1, "action": "insert_build", "code": "MISSING_BUILD"})
    repaired["commands"] = out[:MAX_COMMANDS]
    # 若模板或 schema 本身坏，退回确定性默认程序
    if not validate_program(repaired)["ok"] and repaired.get("template") in oss_build.TEMPLATES:
        fixed = default_program(repaired["template"])
        log.append({"index": -1, "action": "fallback_default", "code": "BAD_SCHEMA"})
        return fixed, log
    return repaired, log


def execute_with_repair(program, out_dir=None, name="cand", export=True, max_repairs=2):
    """raw 判定 → 有界修复 → 重编译；返回可用于失效率统计的完整证据。"""
    raw = compile_program(program, out_dir=None, export=False)
    if raw["ok"]:
        final = raw if not export else compile_program(
            program, out_dir=out_dir, name=name, export=True)
        return {"ok": bool(final["ok"]), "raw_ok": True, "repaired": False, "repairs": [],
                "raw_code": None, "final_code": final.get("failure_code"),
                "raw": raw, "final": final, "attempts": 1, "program": program}
    v = raw.get("validation") or validate_program(program)
    cur, logs, final = copy.deepcopy(program), [], raw
    for attempt in range(max_repairs):
        if final["ok"]:
            break
        cur, step_log = repair_program(cur, final.get("validation") or validate_program(cur))
        logs.extend(step_log)
        if not step_log:
            break
        final = compile_program(cur, out_dir=out_dir, name=name, export=export)
    return {"ok": bool(final["ok"]), "raw_ok": bool(raw["ok"]),
            "repaired": bool(logs) and not raw["ok"], "repairs": logs,
            "raw_code": raw.get("failure_code"), "final_code": final.get("failure_code"),
            "raw": raw, "final": final, "attempts": 1 + max_repairs,
            "program": cur if final["ok"] else program}


def default_program(template="drum_screen", params=None):
    p = dict(oss_build.DEFAULTS[template])
    p.update(params or {})
    cmds = [{"op": "PARAM", "name": k, "value": v} for k, v in p.items()]
    cmds.append({"op": "BUILD_TEMPLATE"})
    return {"schema": SCHEMA, "template": template, "commands": cmds}


def fuzz_invalid_rate(seed=20261227, n=40, templates=("bracket_plate", "box_flange")):
    """确定性命令序列损坏实验，量化 raw / 修复后失效率（不依赖照片或 GPU）。"""
    rng = random.Random(seed)
    raw_fail = final_fail = repaired_cnt = 0
    codes = {}
    for i in range(n):
        tpl = templates[i % len(templates)]
        prog = default_program(tpl)
        mode = i % 6
        if mode == 5:  # 每 6 组留 1 组干净命令，模拟真实模型输出的混合成功率
            r = execute_with_repair(prog, export=False)
            raw_fail += 0 if r["raw_ok"] else 1
            if not r["ok"]:
                final_fail += 1
            continue
        for _ in range(1 + (i // (n // 2 or 1))):
            if mode == 0:
                idx = rng.randrange(1, len(prog["commands"]) - 1)
                prog["commands"][idx]["value"] = 999999.0 if i % 2 == 0 else -50.0
            elif mode == 1:
                prog["commands"].insert(rng.randrange(len(prog["commands"])),
                                        {"op": "EXEC_PY", "code": "import os"})
            elif mode == 2:
                prog["commands"].append({"op": "ADD_BOX", "size": [100, 80]})
            elif mode == 3:
                prog["commands"].append({"op": "ADD_BOX", "size": [-40, 80, 10],
                                         "center": [0, 0, 10]})
            else:
                prog["commands"].insert(0, {"op": "PARAM", "name": "nonexistent_dim", "value": 100})
        r = execute_with_repair(prog, export=False)
        if not r["raw_ok"]:
            raw_fail += 1
            codes[r["raw_code"]] = codes.get(r["raw_code"], 0) + 1
        if not r["ok"]:
            final_fail += 1
        if r["repaired"]:
            repaired_cnt += 1
    return {
        "ok": final_fail <= raw_fail, "sample_count": n, "seed": seed,
        "raw_invalid_rate": round(raw_fail / n, 4),
        "repaired_invalid_rate": round(final_fail / n, 4),
        "repair_triggered_count": repaired_cnt,
        "raw_failure_codes": codes,
        "reference": "VGGT-CAD 论文 VideoCAD 多视角 IR=0.3020 (arXiv:2609.21225)",
        "text": "命令序列 %d 组损坏样本：raw 失效率 %.1f%% → 有界修复后 %.1f%%（触发修复 %d 组）" % (
            n, 100.0 * raw_fail / n, 100.0 * final_fail / n, repaired_cnt),
    }


def geometry_aware_view_select(view_paths, max_views=4):
    """免训练几何感知选帧代理（VGGT-CAD 思路，OpenCV 实现）。"""
    import cv2
    import numpy as np
    from PIL import Image
    if not view_paths:
        return {"ok": False, "status": "needs_input", "text": "没有可选视图"}
    scores, masks, paths = [], [], []
    for p in view_paths:
        rgb = np.asarray(Image.open(p).convert("RGB"))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        bg = ((rgb[:, :, 0] > 232) & (rgb[:, :, 1] > 235) & (rgb[:, :, 2] > 220))
        fg = (~bg).astype(np.uint8)
        fg = (cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
        cover = float(fg.mean())
        edge = float((cv2.Canny(gray, 60, 160) > 0).mean())
        q = round(0.45 * min(1.0, sharp / 500.0) + 0.35 * min(1.0, cover / 0.45) +
                  0.20 * min(1.0, edge / 0.20), 4)
        small = cv2.resize(fg, (64, 64), interpolation=cv2.INTER_NEAREST)
        scores.append({"path": os.path.abspath(p), "sharpness": round(sharp, 2),
                       "foreground_coverage": round(cover, 4),
                       "edge_density": round(edge, 4), "quality": q})
        masks.append(small)
        paths.append(os.path.abspath(p))
    def _iou(a, b):
        inter = int(np.count_nonzero((a > 0) & (b > 0)))
        union = int(np.count_nonzero((a > 0) | (b > 0)))
        return inter / union if union else 0.0
    order = sorted(range(len(scores)), key=lambda i: -scores[i]["quality"])
    picked = [order[0]]
    for i in order[1:]:
        if len(picked) >= max_views:
            break
        red = max(_iou(masks[i], masks[j]) for j in picked)
        scores[i]["max_iou_selected"] = round(red, 4)
        scores[i]["gain"] = round(scores[i]["quality"] - 0.6 * red, 4)
        picked.append(i)
    return {"ok": True, "method": "training-free geometry-aware view selection (VGGT-CAD proxy)",
            "selected": [paths[i] for i in picked], "rejected": [paths[i] for i in order if i not in picked],
            "scores": scores,
            "text": "几何感知选帧：%d/%d 视图入选，按清晰度/覆盖率/边缘密度与视角冗余打分" % (
                len(picked), len(scores))}


def local_propose(photo_path=None, reference_mm=None, reference_px=None,
                  template="drum_screen", n_candidates=3, out_dir=None,
                  view_paths=None, extra_programs=None):
    """从照片先验生成受控多候选假设；无标尺时只给比例模型，绝不编造绝对毫米。"""
    if template not in oss_build.TEMPLATES:
        return {"ok": False, "status": "needs_input", "text": "未知模板：%r" % template}
    base = dict(oss_build.DEFAULTS[template])
    scale = None
    measured = None
    if photo_path and os.path.isfile(photo_path):
        try:
            from . import photo_scale, oss_photo
        except ImportError:
            import photo_scale
            import oss_photo
        scale = photo_scale.scale_from_reference(photo_path, reference_mm, reference_px)
        try:
            measured = oss_photo.measure_photo(photo_path, reference_mm=reference_mm,
                                               reference_px=reference_px)
        except Exception:
            measured = None
    scaled = bool(scale and scale.get("absolute_mm_allowed") and measured and
                  measured.get("bbox_mm") and measured["bbox_mm"][0] > 0)
    if scaled and template == "drum_screen":
        dw, dh = measured["bbox_mm"]
        # 由已定标门宽/门高按 V2 人工标定的比例反推机壳参数（仅作为候选假设初值）
        base["body_w"] = round(dw / 559.0 * base["body_w"], 1)
        base["body_z1"] = round(dh / 1057.0 * base["body_z1"], 1)
        base["drum_od"] = round(min(base["body_w"] * 0.79, 1004.0), 1)
        basis = "参考物定标门板 %.1f×%.1f mm 反推（候选假设，需视觉判官与人工确认）" % (dw, dh)
    else:
        basis = ("无标尺：使用模板 DEFAULTS 相对比例假设，标注「仅比例模型，待标定」"
                 if not scaled else "已定标但非滚筒筛模板：使用模板默认值")
    perturbations = [
        (0.0, "基准假设"),
        (0.04, "宽/高/筒径 +4% 上界假设"),
        (-0.04, "宽/高/筒径 -4% 下界假设"),
        (0.08, "+8% 大机壳假设"),
        (-0.08, "-8% 小机壳假设"),
    ]
    cands = []
    for k in range(max(1, min(5, int(n_candidates)))):
        pct, lab = perturbations[k]
        p = dict(base)
        if pct:
            for key in ("body_w", "body_z1", "drum_od"):
                if key in p:
                    p[key] = round(float(p[key]) * (1.0 + pct), 1)
            for key in ("w", "d", "h"):
                if key in p:
                    p[key] = round(float(p[key]) * (1.0 + pct), 1)
        prog = default_program(template, p)
        if template == "drum_screen":
            door_opts = dict(DOOR_DEFAULTS)
            if scaled:
                dw, dh = measured["bbox_mm"]
                door_opts["door_w"] = round(dw, 1)
                door_opts["door_h"] = round(dh, 1)
                door_opts["win_w"] = round(250.0 * dw / 559.0, 1)
                door_opts["win_h"] = round(452.0 * dh / 1060.0, 1)
            # 门宽随候选机壳宽度同比扰动，避免候选内部比例自相矛盾
            scale_w = float(p["body_w"]) / float(base["body_w"])
            door_opts["door_w"] = round(door_opts["door_w"] * scale_w, 1)
            prog["commands"].append({"op": "ADD_FRONT_DOOR", "params": door_opts})
        v = validate_program(prog)
        cands.append({"id": "cand_%02d" % k, "hypothesis": lab,
                      "uncertainty_pct": round(abs(pct) * 100 if pct else 4.0, 1),
                      "program": prog, "validation": v,
                      "source": "cadcmd/1 local proposer (CAD-Recode/UniCAD-MLLM architectural port)"})
    for j, ep in enumerate(extra_programs or []):
        cands.append({"id": "external_%02d" % j, "hypothesis": "外部生成式模型候选输入",
                      "uncertainty_pct": None, "program": ep,
                      "validation": validate_program(ep), "source": "injected_external_candidate"})
    vs = geometry_aware_view_select(view_paths) if view_paths else None
    return {
        "ok": True, "status": "ok", "template": template, "basis": basis,
        "scale": ({k: scale.get(k) for k in ("scale_status", "model_label",
                                             "delivery_gate", "absolute_mm_allowed",
                                             "scale_mm_per_px", "bbox_mm")}
                  if scale else None),
        "measured_bbox_px": measured.get("bbox_px") if measured else None,
        "measured_bbox_mm": measured.get("bbox_mm") if measured else None,
        "params_base": base, "candidates": cands, "view_selection": vs,
        "upstream_adapter": "pipeline/gen_adapter.propose_from_upstream (默认 needs_adapter，不伪造神经输出)",
        "auto_release_allowed": False,
        "text": "生成 %d 个 %s 受控候选（%s）" % (len(cands), template, basis),
    }


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if a and a[0] == "fuzz":
        print(json.dumps(fuzz_invalid_rate(int(a[1]) if len(a) > 1 else 20261227,
                                           int(a[2]) if len(a) > 2 else 40),
                         ensure_ascii=False, indent=2))
    else:
        print(json.dumps(local_propose(photo_path=a[0] if a else None,
                                       reference_mm=float(a[1]) if len(a) > 1 else None,
                                       reference_px=float(a[2]) if len(a) > 2 else None),
                         ensure_ascii=False, indent=2))
