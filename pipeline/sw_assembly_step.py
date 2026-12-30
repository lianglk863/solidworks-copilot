# -*- coding: utf-8 -*-
"""装配体 STEP 受控导出（V4.2）：逐零件 STEP + 变换矩阵装配合并，绕开 SW2023 装配直导崩溃。

背景（真机实测 2026-12-26，SW2023 SP1.0）：对 .SLDASM 直接 `SaveAs3(STEP)` 会让 SolidWorks 进程崩溃
（RPC 不可用），所以 V3.4 起 `sw_export` 对装配体一律拒绝。本模块给出一条受控替代路径：
  1) 只读打开装配，取顶层组件的 零件路径 + 变换矩阵（Transform2.ArrayData：前 3 列=零件 X/Y/Z 轴在
     装配中的像，第 10~12 项=平移(m)，第 13 项=缩放）；
  2) 每个去重零件单独 `OpenDoc(part) → SaveAs3(STEP) → CloseDoc`（逐零件导出历史上不崩）；
  3) OCP 读每个零件 STEP，按变换矩阵（平移 m→mm）变换后放入 compound，写 AP214 STEP；
  4) 读回校验：实体数、总体积与装配体 `GetMassProperties()[3]` 比对（相对误差 ≤1% 才 ok）。

诚实边界：产物是**扁平几何装配**（无组件名/层级/配合/PMI），用于下游查看/测量/CAE 前处理；
不冒充 SW 原生装配 STEP（带装配结构）。缩放 ≠1 的组件拒绝（不静默算错）。
"""
import os
import shutil
import tempfile


def _comps_out(asm_doc):
    """读顶层组件与变换。只读，不改装配。"""
    from sw_conn import typed
    a = typed("IAssemblyDoc", asm_doc)
    comps = a.GetComponents(True) or []
    out = []
    for c in comps:
        c2 = typed("IComponent2", c)
        # 注：SW2023 COM 上 IsSuppressed() 对正常组件实测返回 True（不可信），改用路径有效性过滤
        name = ""
        path = ""
        try:
            name = str(c2.Name2)
        except Exception:
            pass
        try:
            path = str(c2.GetPathName() or "")
        except Exception:
            pass
        try:
            arr = [float(x) for x in typed("IMathTransform", c2.Transform2).ArrayData]
        except Exception:
            arr = []
        out.append({"name": name, "path": os.path.abspath(path) if path else "", "xform": arr})
    return out


def _check_xform(arr):
    if len(arr) < 13:
        return False, "变换数组长度不足（%d）" % len(arr)
    scale = arr[12] if len(arr) > 12 else 1.0
    if abs(scale - 1.0) > 1e-6:
        return False, "组件缩放 %.6f != 1（不支持缩放组件）" % scale


    return True, None


def _export_part(sw, part_path, out_step, tmp_dir):
    """单个零件导 STEP：打开→SaveAs3→关闭。失败返回 (False, reason)。"""
    from sw_conn import typed
    if os.path.exists(out_step):
        try:
            os.remove(out_step)
        except OSError:
            pass
    raw = None
    try:
        raw = sw.OpenDoc(part_path, 1)
    except Exception:
        raw = None
    if raw is None:
        try:
            raw = sw.GetOpenDocumentByName(part_path)
        except Exception:
            raw = None
    if raw is None:
        return False, "OpenDoc 失败：%s" % part_path
    d = typed("IModelDoc2", raw)
    title = None
    try:
        title = str(d.GetTitle())
        d.SaveAs3(out_step, 0, 1)
    except Exception as e:
        try:
            if title:
                sw.CloseDoc(title)
        except Exception:
            pass
        return False, "SaveAs3 异常：%r" % (e,)
    try:
        if title:
            sw.CloseDoc(title)
    except Exception:
        pass
    if not (os.path.isfile(out_step) and os.path.getsize(out_step) > 0):
        return False, "STEP 未生成或为空：%s" % out_step
    return True, None


def _ocp_merge(jobs, out_step):
    """jobs: [(step_path, xform16)] → 写合并 STEP。返回 (ok, detail, n_solids)。"""
    from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRep import BRep_Builder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    b = BRep_Builder()
    comp = TopoDS_Compound()
    b.MakeCompound(comp)
    for step_path, m in jobs:
        r = STEPControl_Reader()
        st = r.ReadFile(step_path)
        if st != IFSelect_RetDone:
            return False, "读取零件 STEP 失败：%s (%r)" % (step_path, st), 0
        r.TransferRoots()
        sh = r.OneShape()
        trsf = gp_Trsf()
        # ArrayData: [0:3]=R*ex, [3:6]=R*ey, [6:9]=R*ez, [9:12]=t(m) ⇒ R 行主序 = [0,3,6; 1,4,7; 2,5,8]
        trsf.SetValues(m[0], m[3], m[6], m[9] * 1000.0,
                       m[1], m[4], m[7], m[10] * 1000.0,
                       m[2], m[5], m[8], m[11] * 1000.0)
        sh2 = BRepBuilderAPI_Transform(sh, trsf, True).Shape()
        b.Add(comp, sh2)
    w = STEPControl_Writer()
    w.Transfer(comp, STEPControl_AsIs)
    if os.path.exists(out_step):
        try:
            os.remove(out_step)
        except OSError:
            pass
    st = w.Write(out_step)
    if st != IFSelect_RetDone or not (os.path.isfile(out_step) and os.path.getsize(out_step) > 0):
        return False, "写 STEP 失败：%r" % (st,), 0
    exp = TopExp_Explorer(comp, TopAbs_SOLID)
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return True, None, n


def _ocp_volume(step_path):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    from OCP.IFSelect import IFSelect_RetDone
    r = STEPControl_Reader()
    if r.ReadFile(step_path) != IFSelect_RetDone:
        return None, None
    r.TransferRoots()
    sh = r.OneShape()
    p = GProp_GProps()
    try:
        BRepGProp.VolumeProperties_s(sh, p)
    except Exception:
        return None, None
    return abs(float(p.Mass())), sh


def export_assembly_step(asm_path, out_step=None, max_parts=200, mock=False):
    """装配体受控导 STEP。返回 {ok,status,code,...}。"""
    asm = os.path.abspath(str(asm_path or ""))
    if not asm or not os.path.isfile(asm):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND", "text": "装配体不存在：%s" % asm}
    if not asm.lower().endswith(".sldasm"):
        return {"ok": False, "status": "needs_input", "code": "BAD_SOURCE", "text": "只接 .SLDASM：%s" % asm}
    if out_step is None:
        out_step = os.path.splitext(asm)[0] + ".step"
    out_step = os.path.abspath(out_step)
    if os.path.normcase(out_step) == os.path.normcase(asm):
        return {"ok": False, "status": "needs_input", "code": "BAD_OUT_PATH", "text": "输出不能等于源文件"}
    if os.path.exists(out_step):
        return {"ok": False, "status": "needs_input", "code": "OUTPUT_EXISTS", "text": "输出已存在，不覆盖：%s" % out_step}
    if mock:
        return {"ok": True, "status": "deck_only", "mock": True,
                "text": "演练模式（mock）：未连接 SolidWorks，未导出任何文件。"}

    import trust
    tmp = tempfile.mkdtemp(prefix="asm_step_")
    sw = None
    opened_here = False
    doc = None
    try:
        import sw_conn
        from sw_conn import typed
        sw = sw_conn.connect()
        raw = None
        try:
            raw = sw.GetOpenDocumentByName(asm) or sw.GetOpenDocumentByName(asm.replace("\\", "/"))
        except Exception:
            raw = None
        if raw is None:
            raw = sw.OpenDoc(asm, 2)
            opened_here = True
        if raw is None:
            return {"ok": False, "status": "failed", "code": "OPEN_FAILED", "text": "SolidWorks 打不开装配体：%s" % asm}
        doc = typed("IModelDoc2", raw)
        comps = _comps_out(doc)
        if not comps:
            # 刚 OpenDoc 完组件可能还在异步解析：最多等 8 秒重读
            import time
            for _ in range(16):
                time.sleep(0.5)
                comps = _comps_out(doc)
                if comps:
                    break
        if not comps:
            return {"ok": False, "status": "failed", "code": "NO_COMPONENTS", "text": "装配体顶层没有组件：%s" % asm}
        if len(comps) > max_parts:
            return {"ok": False, "status": "needs_input", "code": "TOO_MANY_COMPONENTS",
                    "text": "顶层组件 %d 个，超过 max_parts=%d（逐件导出耗时；调大 max_parts 重试）" % (len(comps), max_parts)}
        sw_vol = None
        try:
            mp = doc.GetMassProperties()
            sw_vol = abs(float(mp[3])) * 1e9   # m^3 → mm^3
        except Exception:
            sw_vol = None
        # 去重零件路径
        uniq = []
        seen = {}
        for c in comps:
            p = c["path"]
            if not p:
                continue
            k = os.path.normcase(p)
            if k not in seen:
                seen[k] = None
                uniq.append(p)
            okx, why = _check_xform(c["xform"])
            if not okx and "缩放" in (why or ""):
                return {"ok": False, "status": "needs_input", "code": "SCALED_COMPONENT_UNSUPPORTED",
                        "text": "组件 %s：%s" % (c["name"], why)}
        # 逐件导 STEP
        step_of = {}
        failed = []
        for i, p in enumerate(uniq):
            sp = os.path.join(tmp, "p%03d.step" % i)
            ok, why = _export_part(sw, p, sp, tmp)
            if ok:
                step_of[os.path.normcase(p)] = sp
            else:
                failed.append({"part": p, "why": why})
        jobs = []
        skipped = []
        for c in comps:
            sp = step_of.get(os.path.normcase(c["path"]))
            if sp is None:
                skipped.append(c["name"])
                continue
            if not _check_xform(c["xform"])[0]:
                skipped.append(c["name"])
                continue
            jobs.append((sp, c["xform"]))
        if failed or skipped:
            return {"ok": False, "status": "failed", "code": "PART_EXPORT_FAILED",
                    "text": "有零件导出失败或变换不支持，未写装配 STEP：失败 %d 件，跳过 %d 个实例" % (len(failed), len(skipped)),
                    "failed_parts": failed[:10], "skipped_instances": skipped[:10]}
        ok, why, n_solids = _ocp_merge(jobs, out_step)
        if not ok:
            return {"ok": False, "status": "failed", "code": "MERGE_FAILED", "text": why}
        vol_ocp, _ = _ocp_volume(out_step)
        rel = None
        if sw_vol and vol_ocp is not None and sw_vol > 0:
            rel = abs(vol_ocp - sw_vol) / sw_vol
        vol_ok = rel is not None and rel <= 0.01
        res = {"ok": bool(vol_ok), "status": "ok" if vol_ok else "needs_review",
               "code": None if vol_ok else "VOLUME_MISMATCH",
               "asm": asm, "out": out_step, "bytes": os.path.getsize(out_step),
               "components": len(comps), "unique_parts": len(uniq), "instances_merged": len(jobs),
               "ocp_solids": n_solids, "sw_volume_mm3": round(sw_vol, 1) if sw_vol else None,
               "ocp_volume_mm3": round(vol_ocp, 1) if vol_ocp is not None else None,
               "rel_err": round(rel, 6) if rel is not None else None,
               "note": "扁平几何装配（逐零件 STEP + Transform2 变换合并，OCP 写 AP214）；无组件名层级/配合/PMI",
               "auto_release_allowed": False}
        if not vol_ok:
            res["text"] = "合并 STEP 已写出但体积校验未通过：SW %s mm³ vs OCP %s mm³（rel=%s）" % (
                res["sw_volume_mm3"], res["ocp_volume_mm3"], rel)
        else:
            res["text"] = "装配 STEP 导出完成：%d 个实例（%d 种零件）→ %s，%d 字节；体积 SW %s = OCP %s mm³（相对误差 %.4f%%）" % (
                len(jobs), len(uniq), out_step, res["bytes"], res["sw_volume_mm3"], res["ocp_volume_mm3"], rel * 100)
        return res
    except Exception as e:
        st = "deck_only" if (sw is None and trust.is_sw_unavailable(e)) else "failed"
        return {"ok": False, "status": st, "code": "SW_UNAVAILABLE" if st == "deck_only" else "ASSEMBLY_EXPORT_ERROR",
                "text": ("SolidWorks 不可用：%s" % e) if st == "deck_only" else ("装配 STEP 导出异常：%r" % (e,))}
    finally:
        try:
            if opened_here and doc is not None and sw is not None:
                sw.CloseDoc(str(doc.GetTitle()))
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)
