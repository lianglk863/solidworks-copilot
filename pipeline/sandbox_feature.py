# -*- coding: utf-8 -*-
"""沙箱产物 → 可编辑特征树（V3.11，补 B/C 矛盾 1「沙箱支线可编辑性回退」的回退路径）。

背景：C 路线（真实 CAD-Recode）的 CadQuery 源码只有两条路进系统——
  L0 翻译支线：cadquery_translator 纯 AST 白名单 → cadcmd/1 generic_csg → candidate_delivery
     → 原生 Part::Box/Cylinder/Cut/MultiFuse 可编辑特征树（可改、可 undo/redo）。
  L1 沙箱支线（V3.10）：翻译器拒了才走 sandbox_execute 子进程执行 → 只回 STEP、program=None，
     进不了 candidate_delivery（它只吃 program）→ 可编辑性回退。
本模块补的正是 L1 的回退阶梯：

  沙箱子进程在 OCP 垫片执行时，逐条记录实际生效的 CSG 图元（trace）：
    ADD_BOX / ADD_CYL / CUT_BOX / CUT_CYL（中心、尺寸全部用垫片计算几何时的同一套坐标，
    见 `_cq_shim.Workplane._profile_items` / `_ops_from_items`）。
  宿主侧（本模块）：
    1) `program_from_trace(trace)`：trace → cadcmd/1 generic_csg 程序，走既有
       `cad_candidate.validate_program` 严格校验（范围/顺序/CUT_BEFORE_BASE/NO_SOLID）；
    2) `rebuild(sandbox)`：用主环境 build123d/OCP 重新编译该程序，体积必须与沙箱 STEP
       体积相对差 ≤0.005（交叉校验：把垫片几何与主内核几何对齐，防 trace 与实体不一致）；
    3) 通过 → 返回 `program`（`program_source="sandbox_trace_rebuilt"`），可直接交
       `candidate_delivery` / `candidate_fc.to_fcstd` 出原生可编辑特征树、图纸、BOM；
    4) 任何一步不成立（trace 缺失：`.val()` 原始形 / `cutThruAll`（无界）/ `sphere`、
       或校验不过、编译失败、体积对不上）→ 一律 fail-closed 返回 `fallback_step`：

回退路径（逐级降级，不冒充）：
  L1 沙箱 trace 重建 → 可编辑交付（candidate_delivery）
      ├─ 不可表达/校验失败/体积不一致 → L2 仍按 STEP 候选（可进 assembly_delivery），program=None
      └─ 翻译支线（L0）不变：先翻译器，翻译拒绝且 allow_sandbox=True 才进 L1
"""
import os

try:
    from . import cad_candidate
except ImportError:
    import cad_candidate

VOLUME_REL_TOL = 0.005
ALLOWED_TRACE_OPS = ("ADD_BOX", "ADD_CYL", "CUT_BOX", "CUT_CYL")


def _norm_op(t):
    """把一条 trace 规整成 cadcmd/1 命令；非法返回 (None, 原因)。"""
    if not isinstance(t, dict):
        return None, "trace 条目不是对象"
    op = t.get("op")
    if op not in ALLOWED_TRACE_OPS:
        return None, "trace op=%r 不在可重建集合 %s" % (op, list(ALLOWED_TRACE_OPS))
    out = {"op": op}
    if op in ("ADD_BOX", "CUT_BOX"):
        size = t.get("size")
        if not isinstance(size, (list, tuple)) or len(size) != 3:
            return None, "%s 缺少 size[3]" % op
        try:
            out["size"] = [float(v) for v in size]
        except (TypeError, ValueError):
            return None, "%s size 非数值" % op
    else:
        try:
            out["radius"] = float(t.get("radius"))
            out["height"] = float(t.get("height"))
        except (TypeError, ValueError):
            return None, "%s radius/height 非数值" % op
    ctr = t.get("center")
    if ctr is not None:
        if not isinstance(ctr, (list, tuple)) or len(ctr) != 3:
            return None, "%s center 必须三元" % op
        try:
            out["center"] = [float(v) for v in ctr]
        except (TypeError, ValueError):
            return None, "%s center 非数值" % op
    return out, ""


def program_from_trace(trace):
    """trace（沙箱垫片记录的 CSG 图元序列）→ cadcmd/1 程序；不可重建 fail-closed。"""
    if trace is None:
        return {"ok": False, "status": "fallback_step", "code": "SANDBOX_TRACE_MISSING",
                "text": "沙箱结果没有结构 trace（模型输出取了原始形或用了不可表达构造如 cutThruAll/sphere），"
                        "不可重建特征树，降级为 STEP 候选（L2）"}
    if not isinstance(trace, list) or not trace:
        return {"ok": False, "status": "fallback_step",
                "code": "SANDBOX_TRACE_NOT_REPRESENTABLE",
                "text": "trace 为空或格式非法：%r" % (type(trace).__name__)}
    ops, bad = [], None
    for i, t in enumerate(trace):
        o, why = _norm_op(t)
        if o is None:
            bad = {"index": i, "reason": why}
            break
        ops.append(o)
    if bad:
        return {"ok": False, "status": "fallback_step",
                "code": "SANDBOX_TRACE_NOT_REPRESENTABLE", "detail": bad,
                "text": "trace 第 %d 项不可表达：%s；降级为 STEP 候选（L2）" % (bad["index"], bad["reason"])}
    program = {"schema": "cadcmd/1", "template": "generic_csg",
               "commands": [{"op": "BUILD_TEMPLATE"}] + ops}
    v = cad_candidate.validate_program(program)
    if not v.get("ok"):
        e0 = (v.get("errors") or [{}])[0]
        return {"ok": False, "status": "fallback_step",
                "code": "SANDBOX_TRACE_NOT_REPRESENTABLE",
                "violation": e0, "validation": v,
                "text": "trace 重建的 cadcmd/1 未过校验（%s：%s）；降级为 STEP 候选（L2）"
                        % (e0.get("code"), e0.get("message"))}
    return {"ok": True, "status": "ok", "program": program, "op_count": len(ops),
            "text": "trace 重建 cadcmd/1 generic_csg 程序通过校验（%d 条图元命令）" % len(ops)}


def rebuild(sandbox, out_dir=None, name="sandbox_feature", compile_check=True,
            to_fcstd=False, timeout=600):
    """沙箱结果 → （可重建时）cadcmd/1 程序 + 体积交叉校验；不可重建 fail-closed 回退 STEP 候选。

    返回字段：ok / status（ok|fallback_step|failed）/ code / text / step /
              program（成功时）/ program_source（sandbox_trace_rebuilt|sandbox_step）/
              volume_check{compile_mm3, sandbox_mm3, relative_diff, ok, tol} /
              fcstd（to_fcstd=True 时 candidate_fc.to_fcstd 的结果摘要）
    始终 auto_release_allowed=False（仍需视觉判官与人工确认）。
    """
    res = {"ok": False, "status": "fallback_step", "code": None, "text": "",
           "step": (sandbox or {}).get("step"), "program": None,
           "program_source": "sandbox_step", "auto_release_allowed": False,
           "isolation": (sandbox or {}).get("isolation")}
    if not isinstance(sandbox, dict) or not sandbox.get("ok") or not sandbox.get("step"):
        res.update(status="failed", code="SANDBOX_RESULT_REQUIRED",
                   text="rebuild 需要成功的 sandbox_execute 结果（含 ok=True 与 step）")
        return res
    pr = program_from_trace(sandbox.get("trace"))
    if not pr.get("ok"):
        res.update(code=pr["code"], text=pr["text"])
        if pr.get("violation"):
            res["violation"] = pr["violation"]
        return res
    program, ops = pr["program"], [c for c in pr["program"]["commands"] if c["op"] != "BUILD_TEMPLATE"]
    res["program"] = program
    res["program_source"] = "sandbox_trace_rebuilt"
    res["trace_ops"] = ops
    if compile_check:
        comp = cad_candidate.compile_program(program, export=False)
        if not comp.get("ok"):
            res.update(program=None, program_source="sandbox_step",
                       code="SANDBOX_REBUILD_COMPILE_FAILED",
                       text="trace 重建程序未通过主内核编译（%s：%s）；降级为 STEP 候选（L2）"
                            % (comp.get("failure_code"), comp.get("text")))
            return res
        v_compile = float((comp.get("kernel") or {}).get("volume_mm3") or 0.0)
        v_sb = float((sandbox.get("stats") or {}).get("volume_mm3")
                     or (sandbox.get("kernel") or {}).get("volume_mm3") or 0.0)
        if v_sb <= 0.0 or v_compile <= 0.0:
            res.update(program=None, program_source="sandbox_step",
                       code="SANDBOX_VOLUME_UNKNOWN",
                       text="体积缺失，无法交叉校验（compile=%r sandbox=%r）；降级为 STEP 候选（L2）"
                            % (v_compile, v_sb))
            return res
        rel = abs(v_compile - v_sb) / abs(v_sb)
        vc = {"ok": rel <= VOLUME_REL_TOL, "compile_mm3": round(v_compile, 3),
              "sandbox_mm3": round(v_sb, 3), "relative_diff": rel, "tol": VOLUME_REL_TOL}
        res["volume_check"] = vc
        if not vc["ok"]:
            res.update(program=None, program_source="sandbox_step",
                       code="SANDBOX_VOLUME_MISMATCH",
                       text="trace 重建体积 %.1f mm³ 与沙箱 STEP %.1f mm³ 相对差 %.4f > %.3f，"
                            "不可信，降级为 STEP 候选（L2）" % (v_compile, v_sb, rel, VOLUME_REL_TOL))
            return res
        res["compile_engine"] = "build123d/OCP(主环境) 与 ocp_cq_shim_v1 交叉校验"
    res.update(ok=True, status="ok", code=None,
               text="沙箱 trace 重建可编辑程序成功：%s；重编译体积 %s mm³ 与沙箱 STEP %s mm³ 相对差 %.2e ≤ %.3f；"
                    "可直接交 candidate_delivery(program=...) 出原生 Part::Box/Cylinder/Cut/MultiFuse 特征树；"
                    "仍须视觉判官与人工确认"
                    % (pr["text"], (res.get("volume_check") or {}).get("compile_mm3", "n/a"),
                       (res.get("volume_check") or {}).get("sandbox_mm3", "n/a"),
                       (res.get("volume_check") or {}).get("relative_diff", float("nan")),
                       VOLUME_REL_TOL))
    if to_fcstd:
        try:
            try:
                from . import candidate_fc
            except ImportError:
                import candidate_fc
            out_dir = os.path.abspath(out_dir or os.getcwd())
            fr = candidate_fc.to_fcstd(program, out_dir=os.path.join(out_dir, name + "_fc"),
                                       name=name, timeout=timeout)
            res["fcstd"] = {"ok": bool(fr.get("ok")), "code": fr.get("code"),
                            "fcstd": fr.get("fcstd"),
                            "step_verify": fr.get("step_verify"),
                            "parametric": {k: (fr.get("parametric") or {}).get(k) for k in
                                           ("ok", "native_feature_count", "object_count",
                                            "cell_count", "expression_count", "undo_mode")}
                            if fr.get("parametric") else None,
                            "text": fr.get("text")}
        except Exception as e:  # noqa: BLE001  fcstd 失败不回滚 trace 重建结论，如实附在结果里
            res["fcstd"] = {"ok": False, "error": repr(e)}
    return res
