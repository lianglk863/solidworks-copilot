# -*- coding: utf-8 -*-
"""DWG 改图门禁（V4.2）：DWG 不直接读改，走「ODA File Converter 转换 → DXF 守卫 → 转回 DWG」。

事实边界：
- ezdxf 本身只读写 DXF，DWG 必须借 ODA File Converter（免费第三方工具，需本机安装）经
  `ezdxf.addons.odafc` 中转；本模块不附带该转换器。
- 本机未安装转换器时必须 fail-closed：返回 DWG_CONVERTER_MISSING，并给出安装指引，
  绝不把「DWG 支持」说成可用。
- 有转换器时：DWG → 临时 DXF → drawing_edit.apply_plan（同一套受保护图层/受保护实体
  两级强制 + 只写副本 + 结果复核）→ 转回 DWG 副本；原 DWG SHA256 前后必须一致。
"""
import hashlib
import os
import shutil
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
import sys
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def converter_status():
    """探测 ODA File Converter 是否可用。返回 {available, converter, env, detail}。"""
    env = str(os.environ.get("ODA_FILE_CONVERTER", "") or "").strip()
    try:
        import ezdxf.addons.odafc as odafc
    except Exception as e:
        return {"available": False, "converter": None, "env": env or None,
                "detail": "ezdxf.addons.odafc 不可用：%r" % (e,)}
    inst = False
    try:
        inst = bool(odafc.is_installed())
    except Exception:
        inst = False
    conv = None
    if inst:
        try:
            conv = odafc.exec_path
        except Exception:
            conv = None
    return {"available": bool(inst), "converter": conv or (env or None), "env": env or None,
            "detail": "ODA File Converter 可用" if inst else "未检测到 ODA File Converter（本机没有安装）"}


_INSTALL_HINT = ("DWG 支持需要本机安装 ODA File Converter（免费工具，非随包附带）："
                 "从 ODA 官网下载安装后，把可执行文件路径写进环境变量 ODA_FILE_CONVERTER="
                 "C:\\Program Files\\ODA\\ODAFileConverter ...\\ODAFileConverter.exe，或加入 PATH。"
                 "未安装前请把 DWG 在 SolidWorks/CAD 里另存为 DXF 再走 drawing_edit（DXF 白名单 12 类操作）。")


def edit_dwg(src_dwg, plan, out_path=None):
    """对 DWG 副本执行改图计划。无转换器时 fail-closed；有转换器时转 DXF 复用 DXF 守卫。"""
    import drawing_edit
    src = os.path.abspath(str(src_dwg or ""))
    if not src or not os.path.isfile(src):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND", "detail": "DWG 不存在：%s" % src}
    if os.path.splitext(src)[1].lower() != ".dwg":
        return {"ok": False, "status": "needs_input", "code": "BAD_SOURCE",
                "detail": "edit_dwg 只接 .dwg 源文件：%s" % src}
    st = converter_status()
    if not st["available"]:
        return {"ok": False, "status": "needs_input", "code": "DWG_CONVERTER_MISSING",
                "detail": _INSTALL_HINT, "converter": st}
    out = os.path.abspath(out_path) if out_path else os.path.splitext(src)[0] + "_rev.dwg"
    if os.path.normcase(out) == os.path.normcase(src):
        return {"ok": False, "status": "failed", "code": "OVERWRITE_REFUSED", "detail": "输出不能等于原图：%s" % out}
    if os.path.exists(out):
        return {"ok": False, "status": "failed", "code": "OUTPUT_EXISTS", "detail": "输出已存在：%s" % out}
    sha0 = _sha(src)
    tmp = tempfile.mkdtemp(prefix="dwg_guard_")
    try:
        import ezdxf.addons.odafc as odafc
        doc = odafc.readfile(src)
        mid_dxf = os.path.join(tmp, "in.dxf")
        doc.saveas(mid_dxf)
        r = drawing_edit.apply_plan(mid_dxf, plan, os.path.join(tmp, "out.dxf"))
        if not r.get("ok"):
            return {"ok": False, "status": r.get("status"), "code": r.get("code"),
                    "detail": "DXF 守卫拒绝/失败：%s" % (r.get("detail") or r.get("code")), "inner": r}
        import ezdxf
        ezdxf_doc = ezdxf.readfile(r["output"])
        odafc.export_dwg(ezdxf_doc, out, version="R2010")
        if not (os.path.isfile(out) and os.path.getsize(out) > 0):
            return {"ok": False, "status": "failed", "code": "DWG_WRITE_FAILED", "detail": "回写 DWG 失败：%s" % out}
        if _sha(src) != sha0:
            try:
                os.remove(out)
            except OSError:
                pass
            return {"ok": False, "status": "failed", "code": "SOURCE_CHANGED", "detail": "原 DWG 在执行期间变化，已删除副本"}
        return {"ok": True, "status": "ok", "source": src, "output": out, "output_bytes": os.path.getsize(out),
                "dxf_diff": r.get("diff"), "protected": r.get("protected"),
                "source_sha256": sha0, "output_sha256": _sha(out),
                "note": "DWG→DXF→守卫改副本→DWG；受保护图层/实体两级强制通过"}
    except Exception as e:
        if os.path.isfile(out) and os.path.normcase(out) != os.path.normcase(src):
            try:
                os.remove(out)
            except OSError:
                pass
        return {"ok": False, "status": "failed", "code": "DWG_EDIT_ERROR", "detail": "DWG 改图异常：%r" % (e,)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
