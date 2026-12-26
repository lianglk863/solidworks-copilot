# -*- coding: utf-8 -*-
"""装配体操作（V3.4.0）：在装配体 **副本** 上建 SolidWorks 原生爆炸视图，不覆盖原装配。

- 已接入并真机验证：`explode`（IAssemblyDoc.AutoExplode → 原生「爆炸视图1」，读回
  GetExplodedViewCount≥1 且 IsExploded=True 才算成功）。
- 未接入（如实拒绝，返回 UNSUPPORTED_OP）：高级/机械配合（同轴心/宽度/齿轮/齿条/凸轮/槽/铰链）、
  子装配、柔性装配、运动算例（assembly.motion_simulation 仍 blocked）。
  常规配合（基准面重合/距离）仍在 runner 的 Modeler 里（AddMate5）。
"""
import hashlib
import os
import shutil

ALLOWED_OPS = ("explode",)
UNSUPPORTED_OPS = ("mate", "concentric_mate", "width_mate", "gear_mate", "subassembly", "motion_study", "motion")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_ops(ops):
    errs = []
    if not isinstance(ops, list) or not ops:
        return [], ["ops 必须是非空列表"]
    if len(ops) > 20:
        return [], ["ops 最多 20 项"]
    out = []
    for i, op in enumerate(ops):
        p = "op[%d]" % i
        if not isinstance(op, dict):
            errs.append(p + " 必须是对象")
            continue
        t = str(op.get("type") or "").strip().lower()
        if t in UNSUPPORTED_OPS:
            errs.append("%s 类型 %s 未接入（当前只支持：%s）" % (p, t, "、".join(ALLOWED_OPS)))
            continue
        if t not in ALLOWED_OPS:
            errs.append("%s 类型 %r 不支持（可用：%s）" % (p, op.get("type"), "、".join(ALLOWED_OPS)))
            continue
        out.append({"type": t})
    return out, errs


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def assembly_op(file_path, ops, out_path=None, mock=False):
    """在装配体副本上执行装配操作（当前：原生自动爆炸视图）。"""
    norm, errs = validate_ops(ops)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "OPS_INVALID", "errors": errs,
                "text": "装配操作清单不合法，未执行：" + "；".join(errs)}
    src = os.path.abspath(str(file_path or ""))
    if not os.path.isfile(src) or not src.lower().endswith(".sldasm"):
        return {"ok": False, "status": "needs_input", "code": "BAD_SOURCE", "text": "需要存在的 .SLDASM 装配体：%s" % src}
    if out_path is None:
        out_path = os.path.splitext(src)[0] + "_edited.SLDASM"
    out_path = os.path.abspath(str(out_path))
    if not out_path.lower().endswith(".sldasm"):
        return {"ok": False, "status": "needs_input", "code": "BAD_OUT_PATH", "text": "out_path 必须是 .SLDASM：%s" % out_path}
    if os.path.normcase(out_path) == os.path.normcase(src):
        return {"ok": False, "status": "needs_input", "code": "OVERWRITE_REFUSED", "text": "out_path 不能等于源装配体（不覆盖原文件）"}
    if os.path.exists(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUTPUT_EXISTS", "text": "out_path 已存在，拒绝覆盖：%s" % out_path}
    if mock:
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path,
                "steps": [{"i": i, "type": o["type"], "ok": True, "mock": True} for i, o in enumerate(norm)],
                "text": "演练模式（mock）：未连接 SolidWorks，未生成装配体副本。"}
    import trust
    try:
        import sw_conn
        from sw_conn import typed
        sw = sw_conn.connect()
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "code": "SW_UNAVAILABLE", "text": "SolidWorks 不可用，未执行：%s" % e}
    sha0 = _sha(src)
    try:
        shutil.copyfile(src, out_path)
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "COPY_FAILED", "text": "复制装配体失败：%r" % (e,)}
    raw = None
    try:
        raw = sw.OpenDoc(out_path, 2)
        if raw is None:
            return {"ok": False, "status": "failed", "code": "OPEN_FAILED", "text": "SolidWorks 打不开装配体副本：%s" % out_path}
        d = typed("IModelDoc2", raw)
        asm = typed("IAssemblyDoc", raw)
        try:
            comps = [str(_call(typed("IComponent2", c), "Name2")) for c in (asm.GetComponents(True) or [])]
        except Exception:
            comps = []
        steps = []
        for i, op in enumerate(norm):
            st = {"i": i, "type": op["type"], "ok": False}
            try:
                if op["type"] == "explode":
                    before = int(_call(asm, "GetExplodedViewCount") or 0)
                    r = asm.AutoExplode()
                    after = int(_call(asm, "GetExplodedViewCount") or 0)
                    try:
                        exploded = bool(d.IsExploded)
                    except Exception:
                        exploded = None
                    st["exploded_view_count_before"] = before
                    st["exploded_view_count_after"] = after
                    st["is_exploded"] = exploded
                    st["ok"] = bool(r) and after > before and exploded is not False
                    if not st["ok"]:
                        st["error"] = "AutoExplode 返回 %r，爆炸视图数 %s→%s，IsExploded=%r" % (r, before, after, exploded)
            except Exception as e:
                st["error"] = "%r" % (e,)
            steps.append(st)
        ok_all = all(s["ok"] for s in steps) and len(steps) == len(norm)
        saved = False
        size = 0
        if ok_all:
            try:
                saved = bool(d.SaveAs(out_path)) and os.path.isfile(out_path)
                size = os.path.getsize(out_path) if saved else 0
            except Exception as e:
                steps.append({"i": len(steps), "type": "save", "ok": False, "error": "%r" % (e,)})
                ok_all = False
        sha1 = _sha(src)
        status = "ok" if (ok_all and saved) else ("needs_input" if not ok_all else "failed")
        text = "装配体操作%s：%d/%d 项成功%s；零件 %d 个；源装配体%s" % (
            "完成" if status == "ok" else "未完成", sum(1 for s in steps if s.get("ok")), len(steps),
            ("，已保存副本 " + out_path) if saved else "，未保存", len(comps),
            "未改动" if sha0 == sha1 else "SHA 变了！")
        bad = [s for s in steps if not s.get("ok")]
        if bad:
            text += " 失败：" + "；".join("%s:%s" % (s.get("type"), s.get("error")) for s in bad)
        return {"ok": status == "ok", "status": status, "out_path": out_path, "saved": saved, "bytes": size,
                "source_unchanged": sha0 == sha1, "components": comps, "steps": steps, "text": text}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "ASSEMBLY_ERROR", "out_path": out_path,
                "text": "装配体操作异常：%r" % (e,)}
    finally:
        try:
            if raw is not None:
                sw.CloseDoc(out_path)
        except Exception:
            pass
