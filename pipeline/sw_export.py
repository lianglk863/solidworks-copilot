# -*- coding: utf-8 -*-
"""SolidWorks 导出（V3.4.0）：零件另存 STEP / IGES / STL，源文件只读不改。

- 打开源文件（若未打开）后 `IModelDoc2.SaveAs3(目标, 0, 1)`，读回文件存在 + 字节数 + 源文件 SHA256 不变。
- 装配体（V4.2）：真机实测（2026-12-26，SOLIDWORKS Premium 2023 SP1.0）对 .SLDASM 直接
  `SaveAs3(STEP)` 会让 SolidWorks 进程崩溃（RPC 不可用），所以绝不对装配体调 SaveAs3。
  受控替代：`.SLDASM → step` 走 `sw_assembly_step.export_assembly_step()`（逐零件导 STEP +
  Transform2 变换合并，OCP 写 AP214，读回体积与 SW GetMassProperties 比对 ≤1% 才 ok）；
  `.SLDASM` 导 IGES/STL 仍拒绝（无受控路径）。
- 只支持扩展名白名单；目标已存在/与源同路径一律拒绝，不覆盖。
"""
import hashlib
import os

FORMATS = {
    "step": ".step", "stp": ".step",
    "iges": ".igs", "igs": ".igs",
    "stl": ".stl",
}


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_fmt(fmt):
    return str(fmt or "").strip().lower().lstrip(".")


def validate_export(file_path, fmt, out_path=None):
    """纯校验（可离线单测）。返回 (spec_or_None, errors, code)。"""
    errs = []
    f = normalize_fmt(fmt)
    if f not in FORMATS:
        return None, ["不支持的导出格式 %r（可用：step / iges / stl）" % (fmt,)], "BAD_FORMAT"
    src = os.path.abspath(str(file_path or ""))
    if not file_path or not os.path.isfile(src):
        return None, ["源文件不存在：%s" % src], "FILE_NOT_FOUND"
    ext = os.path.splitext(src)[1].lower()
    if ext not in (".sldprt", ".sldasm"):
        return None, ["源文件不是 .SLDPRT/.SLDASM：%s" % src], "BAD_SOURCE"
    if ext == ".sldasm":
        if f not in ("step", "stp"):
            return None, ["装配体只支持受控 STEP 合并导出（逐零件 STEP + 变换合并）；IGES/STL 不自动导出。"
                          "直接对装配体 SaveAs3(STEP) 在 SW2023 实测会让 SolidWorks 崩溃（RPC 不可用）。"], "ASSEMBLY_EXPORT_REFUSED"
        # 走装配 STEP 受控合并路径（见 export_file）
        out_path = out_path or os.path.splitext(src)[0] + ".step"
        out_path = os.path.abspath(str(out_path))
        if not out_path.lower().endswith(".step"):
            return None, ["out_path 扩展名应为 .step：%s" % out_path], "BAD_OUT_PATH"
        if os.path.normcase(out_path) == os.path.normcase(src):
            return None, ["out_path 不能等于源文件（不覆盖源文件）"], "BAD_OUT_PATH"
        if os.path.exists(out_path):
            return None, ["out_path 已存在，拒绝覆盖：%s" % out_path], "BAD_OUT_PATH"
        return {"format": "step", "src": src, "out": out_path, "assembly_merge": True}, [], None
    if out_path is None:
        out_path = os.path.splitext(src)[0] + FORMATS[f]
    out_path = os.path.abspath(str(out_path))
    if not out_path.lower().endswith(FORMATS[f]):
        errs.append("out_path 扩展名应为 %s：%s" % (FORMATS[f], out_path))
    if os.path.normcase(out_path) == os.path.normcase(src):
        errs.append("out_path 不能等于源文件（不覆盖源文件）")
    elif os.path.exists(out_path):
        errs.append("out_path 已存在，拒绝覆盖：%s" % out_path)
    if errs:
        return None, errs, "BAD_OUT_PATH"
    return {"format": f, "src": src, "out": out_path}, [], None


def export_file(file_path, fmt, out_path=None, mock=False):
    """把零件导出为 STEP/IGES/STL。返回 {ok, status, code, format, src, out, bytes, text}。"""
    spec, errs, code = validate_export(file_path, fmt, out_path)
    if errs:
        st = "failed" if code in ("FILE_NOT_FOUND", "BAD_SOURCE", "BAD_EXTENSION") else "needs_input"
        if code == "ASSEMBLY_EXPORT_REFUSED":
            st = "needs_input"
        r = {"ok": False, "status": st, "code": code, "errors": errs, "text": "；".join(errs)}
        if code == "ASSEMBLY_EXPORT_REFUSED":
            r["capability_gap"] = "CAPABILITY_GAP: 装配体 IGES/STL 自动导出未接入（仅支持 fmt=step 的受控合并导出）"
            r["alternatives"] = ["改导 STEP（fmt=step）：逐零件导出 + Transform2 变换合并，含体积比对",
                                 "手动：SolidWorks 里打开装配体 → 文件 → 另存为 IGES/STL（由人操作，不在自动化里）"]
        return r
    if mock:
        return {"ok": True, "status": "deck_only", "mock": True, "format": spec["format"], "src": spec["src"],
                "out": spec["out"], "bytes": 0, "text": "演练模式（mock）：未连接 SolidWorks，未导出文件。"}
    if spec.get("assembly_merge"):
        import sw_assembly_step
        r = sw_assembly_step.export_assembly_step(spec["src"], spec["out"])
        r.setdefault("format", "step")
        r.setdefault("src", spec["src"])
        return r
    import trust
    sha0 = _sha(spec["src"])
    d = None
    opened_here = False
    try:
        import sw_conn
        from sw_conn import typed
        sw = sw_conn.connect()
        raw = None
        try:
            raw = sw.GetOpenDocumentByName(spec["src"])
        except Exception:
            raw = None
        if raw is None:
            doc_type = 1
            raw = sw.OpenDoc(spec["src"], doc_type)
            opened_here = True
        if raw is None:
            return {"ok": False, "status": "failed", "code": "OPEN_FAILED", "format": spec["format"],
                    "src": spec["src"], "out": spec["out"], "text": "SolidWorks 打不开零件：%s" % spec["src"]}
        d = typed("IModelDoc2", raw)
        ret = d.SaveAs3(spec["out"], 0, 1)
        exists = os.path.isfile(spec["out"])
        size = os.path.getsize(spec["out"]) if exists else 0
        ok = exists and size > 0 and int(ret) == 0
        sha1 = _sha(spec["src"])
        res = {"ok": ok, "status": "ok" if ok else "failed", "format": spec["format"], "src": spec["src"],
               "out": spec["out"], "bytes": size, "saveas_ret": int(ret), "source_sha256": sha0,
               "source_unchanged": sha0 == sha1, "sha256": _sha(spec["out"]) if exists else None}
        res["text"] = ("已导出 %s → %s（%d 字节，%s）%s" % (
            os.path.basename(spec["src"]), spec["out"], size, spec["format"].upper(),
            "，源文件未改动" if sha0 == sha1 else "，警告：源文件 SHA 变了！"))
        if not ok:
            res["code"] = "EXPORT_FAILED"
            res["text"] = "导出失败：SaveAs3 返回 %s，文件%s" % (ret, "存在但为空" if exists else "不存在")
        return res
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "code": "SW_UNAVAILABLE" if st == "deck_only" else "EXPORT_ERROR",
                "format": spec["format"], "src": spec["src"], "out": spec["out"],
                "text": ("SolidWorks 不可用，未导出：%s" % e) if st == "deck_only" else ("导出异常：%r" % (e,))}
