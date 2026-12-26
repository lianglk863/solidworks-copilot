# -*- coding: utf-8 -*-
"""工程图标注补全（V3.4.0）：在工程图 **副本** 上追加原生标注/表格，不覆盖原图。

安全边界：
- 只操作 `file_path` 的副本（默认 <stem>_annotated.SLDDRW，同目录）；out_path 与源相同/已存在一律拒绝；
- 保存后读回文件大小并核对源文件 SHA256 未变。

支持的 op（SolidWorks 原生，真机 2023 验证过的标注类型）：
    note           技术要求/说明文字（InsertNote）
    prpsheet_note  标题栏字段联动：插入 $PRPSHEET:"字段" 注释并读回解析值（模型无该属性→needs_input）
    gtol           形位公差框（IGtol.SetFrameValues2 + SetPosition）
    surface_finish 表面粗糙度符号（InsertSurfaceFinishSymbol3，Ra 上限）
    weld_symbol    焊接符号（InsertWeldSymbol3）
    bom            材料明细表（IView.InsertBomTable3，装配图默认 gb-bom-material 模板）
    balloons       零件序号自动球标（CreateAutoBalloonOptions + AutoBalloon5）
    hole_table     孔表（InsertHoleTable3；只对异型孔向导/可识别孔有效，草图圆孔会如实返回 needs_input）

未接入（如实返回 UNSUPPORTED_OP，不谎报）：剖视图/局部放大/向视图/中心线/中心符号/基准符号/DimXpert。
"""
import hashlib
import os
import shutil

LANG_DIR = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\chinese-simplified"
ALLOWED_OPS = ("note", "prpsheet_note", "gtol", "surface_finish", "weld_symbol", "bom", "balloons", "hole_table")
UNSUPPORTED_OPS = ("section_view", "detail_view", "auxiliary_view", "centerline", "center_mark", "datum", "dimxpert")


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
    if len(ops) > 60:
        return [], ["ops 最多 60 项"]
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
        r = {"type": t}
        if t == "note":
            if not isinstance(op.get("text"), str) or not op["text"].strip():
                errs.append(p + ".text 必须是非空字符串")
            else:
                r["text"] = op["text"][:500]
            for k in ("x", "y"):
                if k in op:
                    if not isinstance(op[k], (int, float)) or isinstance(op[k], bool):
                        errs.append("%s.%s 必须是数字（图纸坐标 m）" % (p, k))
                    else:
                        r[k] = float(op[k])
        elif t == "prpsheet_note":
            fld = op.get("field")
            if not isinstance(fld, str) or not fld.strip() or '"' in fld:
                errs.append(p + ".field 必须是字段名（不含双引号），如 图号/名称/材料/质量")
            else:
                r["field"] = fld.strip()
            if isinstance(op.get("x"), (int, float)) and isinstance(op.get("y"), (int, float)):
                r["x"], r["y"] = float(op["x"]), float(op["y"])
        elif t == "gtol":
            r["view"] = str(op.get("view") or "工程图视图1")
            r["frame"] = int(op.get("frame") or 1)
            r["tol1"] = str(op.get("tol1") or "")
            r["tol2"] = str(op.get("tol2") or "")
            r["datum1"] = str(op.get("datum1") or "")
            r["datum2"] = str(op.get("datum2") or "")
            r["datum3"] = str(op.get("datum3") or "")
            if not (r["tol1"] or r["tol2"]):
                errs.append(p + " 至少给 tol1 或 tol2（如 '0.05'）")
            for k in ("x", "y"):
                if isinstance(op.get(k), (int, float)) and not isinstance(op.get(k), bool):
                    r[k] = float(op[k])
        elif t == "surface_finish":
            r["view"] = str(op.get("view") or "工程图视图1")
            for k, d in (("x", 0.2), ("y", 0.1), ("max_roughness", 3.2)):
                v = op.get(k, d)
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    errs.append("%s.%s 必须是数字" % (p, k))
                else:
                    r[k] = float(v)
        elif t == "weld_symbol":
            r["view"] = str(op.get("view") or "工程图视图1")
        elif t == "bom":
            r["view"] = str(op.get("view") or "工程图视图1")
            r["x"] = float(op.get("x", 0.02))
            r["y"] = float(op.get("y", 0.04))
            r["template"] = str(op.get("template") or "gb-bom-material.sldbomtbt")
            r["bom_type"] = int(op.get("bom_type") or 1)
        elif t == "balloons":
            r["view"] = str(op.get("view") or "工程图视图1")
            r["layout"] = int(op.get("layout") or 2)
            r["style"] = int(op.get("style") or 1)
            r["size"] = int(op.get("size") or 2)
        elif t == "hole_table":
            r["view"] = str(op.get("view") or "工程图视图1")
            r["x"] = float(op.get("x", 0.03))
            r["y"] = float(op.get("y", 0.04))
            r["template"] = str(op.get("template") or "standard hole table--letters.sldholtbt")
            r["start_value"] = str(op.get("start_value") or "1")
        out.append(r)
    return out, errs


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def _tpl_path(name):
    if os.path.isabs(name):
        return name if os.path.isfile(name) else None
    p = os.path.join(LANG_DIR, name)
    return p if os.path.isfile(p) else None


def annotate_drawing(file_path, ops, out_path=None, mock=False):
    """在工程图副本上追加标注/表格。返回 {ok, status, out_path, steps, text}。"""
    norm, errs = validate_ops(ops)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "OPS_INVALID", "errors": errs,
                "text": "标注清单不合法，未执行：" + "；".join(errs)}
    src = os.path.abspath(str(file_path or ""))
    if not os.path.isfile(src) or not src.lower().endswith(".slddrw"):
        return {"ok": False, "status": "needs_input", "code": "BAD_SOURCE", "text": "需要存在的 .SLDDRW 工程图：%s" % src}
    if out_path is None:
        out_path = os.path.splitext(src)[0] + "_annotated.SLDDRW"
    out_path = os.path.abspath(str(out_path))
    if not out_path.lower().endswith(".slddrw"):
        return {"ok": False, "status": "needs_input", "code": "BAD_OUT_PATH", "text": "out_path 必须是 .SLDDRW：%s" % out_path}
    if os.path.normcase(out_path) == os.path.normcase(src):
        return {"ok": False, "status": "needs_input", "code": "OVERWRITE_REFUSED", "text": "out_path 不能等于源图（不覆盖原图）"}
    if os.path.exists(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUTPUT_EXISTS", "text": "out_path 已存在，拒绝覆盖：%s" % out_path}

    if mock:
        steps = [{"i": i, "type": o["type"], "ok": True, "mock": True} for i, o in enumerate(norm)]
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path, "steps": steps,
                "text": "演练模式（mock）：清单合法共 %d 项标注，未连接 SolidWorks，未生成副本。" % len(norm)}

    import trust
    try:
        import sw_conn
        from sw_conn import typed
        sw = sw_conn.connect()
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "code": "SW_UNAVAILABLE" if st == "deck_only" else "OPEN_FAILED",
                "text": "SolidWorks 不可用，未标注：%s" % e}
    sha0 = _sha(src)
    try:
        shutil.copyfile(src, out_path)
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "COPY_FAILED", "text": "复制工程图失败：%r" % (e,)}
    raw = None
    try:
        raw = sw.OpenDoc(out_path, 3)
        if raw is None:
            return {"ok": False, "status": "failed", "code": "OPEN_FAILED", "text": "SolidWorks 打不开工程图副本：%s" % out_path}
        d = typed("IModelDoc2", raw)
        dr = typed("IDrawingDoc", raw)
        ext = typed("IModelDocExtension", d.Extension)

        def _views():
            out = []
            fv = _call(dr, "GetFirstView")
            v = typed("IView", fv) if fv is not None else None
            while v is not None:
                out.append(v)
                nx = _call(v, "GetNextView")
                v = typed("IView", nx) if nx is not None else None
            return out

        def _select_view(name):
            for v in _views():
                if str(_call(v, "GetName2")) == name:
                    pos = v.Position
                    try:
                        x, y = float(pos[0]), float(pos[1])
                    except Exception:
                        x, y = 0.0, 0.0
                    return bool(ext.SelectByID2(name, "DRAWINGVIEW", x, y, 0.0, False, 0, None, 0)), v
            return False, None

        steps = []
        any_needs = False
        for i, op in enumerate(norm):
            st = {"i": i, "type": op["type"], "ok": False}
            try:
                if op["type"] == "note":
                    nt = d.InsertNote(op["text"])
                    if nt is None:
                        raise RuntimeError("InsertNote 返回 None")
                    n = typed("INote", nt)
                    got = str(_call(n, "GetText") or "")
                    st["text_value"] = got
                    st["ok"] = bool(got)
                elif op["type"] == "prpsheet_note":
                    token = '$PRPSHEET:"%s"' % op["field"]
                    nt = d.InsertNote(token)
                    if nt is None:
                        raise RuntimeError("InsertNote 返回 None")
                    n = typed("INote", nt)
                    got = str(_call(n, "GetText") or "")
                    st["token"] = token
                    st["resolved"] = got
                    if got and got != token:
                        st["ok"] = True
                    else:
                        st["needs_input"] = "模型没有自定义属性「%s」或值为空，$PRPSHEET 链接未解析出内容" % op["field"]
                        any_needs = True
                elif op["type"] == "gtol":
                    d.ClearSelection2(True)
                    okv, _v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    gt = d.InsertGtol()
                    if gt is None:
                        raise RuntimeError("InsertGtol 返回 None")
                    g = typed("IGtol", gt)
                    g.SetFrameValues2(int(op["frame"]), op["tol1"], op["tol2"], op["datum1"], op["datum2"], op.get("datum3", ""))
                    try:
                        g.SetPosition(float(op.get("x", 0.2)), float(op.get("y", 0.15)), 0.0)
                    except Exception:
                        pass
                    st["ok"] = True
                elif op["type"] == "surface_finish":
                    d.ClearSelection2(True)
                    okv, _v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    sf = ext.InsertSurfaceFinishSymbol3(0, 0, op["x"], op["y"], 0.0, 0, 0, 0.0, "", 0, 0.0,
                                                        op["max_roughness"], 0.0, 0.0)
                    st["ok"] = sf is not None
                    if not st["ok"]:
                        st["error"] = "InsertSurfaceFinishSymbol3 返回 None"
                elif op["type"] == "weld_symbol":
                    d.ClearSelection2(True)
                    okv, _v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    w = d.InsertWeldSymbol3()
                    st["ok"] = w is not None
                    if not st["ok"]:
                        st["error"] = "InsertWeldSymbol3 返回 None"
                elif op["type"] == "bom":
                    d.ClearSelection2(True)
                    okv, v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    tpl = _tpl_path(op["template"])
                    if not tpl:
                        raise RuntimeError("BOM 模板不存在：%s" % op["template"])
                    r = v.InsertBomTable3(True, op["x"], op["y"], 1, op["bom_type"], "", tpl, False)
                    st["ok"] = r is not None
                    if not st["ok"]:
                        st["error"] = "InsertBomTable3 返回 None（视图需是装配体视图）"
                elif op["type"] == "balloons":
                    d.ClearSelection2(True)
                    okv, v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    try:
                        before = int(_call(v, "GetAnnotationCount") or 0)
                    except Exception:
                        before = None
                    opts = dr.CreateAutoBalloonOptions()
                    if opts is None:
                        raise RuntimeError("CreateAutoBalloonOptions 返回 None")
                    opts.Layout = op["layout"]
                    opts.Style = op["style"]
                    opts.Size = op["size"]
                    opts.UpperTextContent = 1
                    r = dr.AutoBalloon5(opts)
                    try:
                        after = int(_call(v, "GetAnnotationCount") or 0)
                    except Exception:
                        after = None
                    st["annotations_before"] = before
                    st["annotations_after"] = after
                    st["ok"] = r is not None
                    if not st["ok"]:
                        st["error"] = "AutoBalloon5 返回 None"
                elif op["type"] == "hole_table":
                    d.ClearSelection2(True)
                    okv, v = _select_view(op["view"])
                    if not okv:
                        raise RuntimeError("选不中视图：%s" % op["view"])
                    tpl = _tpl_path(op["template"])
                    if not tpl:
                        raise RuntimeError("孔表模板不存在：%s" % op["template"])
                    r = v.InsertHoleTable3(True, op["x"], op["y"], 1, op["start_value"], tpl, 0, 0, "")
                    st["ok"] = r is not None
                    if not st["ok"]:
                        st["needs_input"] = ("SolidWorks 未生成孔表（返回 None）：当前视图里的孔是草图圆/拉伸切除，"
                                             "不是异型孔向导孔，SolidWorks 孔表识别不到；需先用异型孔向导建孔特征")
                        any_needs = True
            except Exception as e:
                st["error"] = "%r" % (e,)
            if not st["ok"] and st.get("needs_input"):
                any_needs = True
            steps.append(st)

        ok_ops = [s for s in steps if s["ok"]]
        any_failed = [s for s in steps if not s["ok"] and not s.get("needs_input")]
        saved = False
        size = 0
        if ok_ops:
            try:
                saved = bool(d.SaveAs(out_path)) and os.path.isfile(out_path)
                size = os.path.getsize(out_path) if saved else 0
            except Exception as e:
                any_failed.append({"type": "save", "error": "%r" % (e,)})
        sha1 = _sha(src)
        if not ok_ops:
            status = "needs_input" if any_needs else "failed"
        elif any_failed:
            status = "failed"
        elif any_needs:
            status = "needs_input"
        else:
            status = "ok" if saved else "failed"
        done = len(ok_ops)
        text = "工程图标注%s：%d/%d 项成功%s；源图%s" % (
            {"ok": "完成", "needs_input": "部分完成（有待补输入）", "failed": "失败"}.get(status, status),
            done, len(steps), ("，已保存副本 " + out_path) if saved else "，未保存",
            "未改动" if sha0 == sha1 else "SHA 变了！")
        gaps = [s for s in steps if s.get("needs_input")]
        if gaps:
            text += " 待补：" + "；".join(str(g.get("needs_input")) for g in gaps)
        fails = [s for s in steps if s.get("error")]
        if fails:
            text += " 失败：" + "；".join("%s:%s" % (s.get("type"), s.get("error")) for s in fails)
        return {"ok": status in ("ok", "needs_input") and saved, "status": status, "out_path": out_path,
                "saved": saved, "bytes": size, "source_unchanged": sha0 == sha1, "steps": steps, "text": text}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "ANNOTATE_ERROR", "out_path": out_path,
                "text": "工程图标注异常：%r" % (e,)}
    finally:
        try:
            if raw is not None:
                sw.CloseDoc(out_path)
        except Exception:
            pass
