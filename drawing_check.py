# -*- coding: utf-8 -*-
"""工程图「交图体检」（T1）：读回 PDF 文本层尺寸，与模型真值比对，输出 12 项清单。

纯 Python + pypdf，不依赖 SolidWorks，可在 Linux 下跑单测。
核心判定：
- 漏标：模型关键尺寸（包围盒 X/Y/Z、已知孔径）在 PDF 文本层找不到匹配值；
- 错标：PDF 里出现与真值接近但超出容差的尺寸，定位到页码与上下文。
只读：不修改 PDF、不写 SolidWorks；只在调用方指定路径时输出 report.json / report.md。
"""
import argparse
import io
import json
import math
import os
import re

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

try:
    import ezdxf
except ImportError:  # pragma: no cover
    ezdxf = None

# 与 L1 §5 C-01 12 项自检一一对应
CHECKLIST_TITLES = [
    (1, "所有草图完全定义", "C-01 / S-04"),
    (2, "无重建错误图标", "C-01"),
    (3, "特征树重命名清晰", "C-01 / F-03"),
    (4, "材料 + 密度设置", "C-01"),
    (5, "质量/重心核对过", "C-01"),
    (6, "干涉检查通过", "C-01 / A-04"),
    (7, "视图数与方向够用", "C-01 / D-01"),
    (8, "尺寸基准统一、无封闭尺寸链", "C-01 / D-03"),
    (9, "公差/形位/粗糙度齐全", "C-01 / D-05"),
    (10, "标题栏（图号、名称、材料、比例、设计/审核）", "C-01"),
    (11, "图框与比例正确", "C-01 / D-06"),
    (12, "导出 PDF 后标注值回读核对过一次", "C-01 / D-03"),
]

# 尺寸正则：直径 / 半径 / 螺纹 / 线性（可带 ±公差）
_PATTERNS = [
    ("diameter", re.compile(r"(?:[ØΦφ⌀]|DIA\s*)\s*(\d+(?:\.\d+)?)", re.I)),
    ("radius", re.compile(r"(?<![A-Za-z])R\s*(\d+(?:\.\d+)?)", re.I)),
    ("thread", re.compile(r"(?<![A-Za-z])M\s*(\d+(?:\.\d+)?)", re.I)),
    ("linear", re.compile(r"(?<![A-Za-z0-9.:\-])(\d+(?:\.\d+)?)(?:\s*±\s*\d+(?:\.\d+)?)?(?![A-Za-z0-9])")),
]


def _reader(pdf):
    if isinstance(pdf, (bytes, bytearray)):
        return PdfReader(io.BytesIO(pdf))
    if hasattr(pdf, "read"):
        return PdfReader(pdf)
    return PdfReader(pdf)


def extract_pdf(pdf):
    """pdf 可为文件路径、bytes 或 file-like；返回逐页文本。"""
    if PdfReader is None:
        return {"pages": [], "error": "缺少 pypdf，请先执行 python -m pip install pypdf"}
    try:
        reader = _reader(pdf)
        pages = [(p.extract_text() or "") for p in reader.pages]
        return {"pages": pages, "error": None}
    except Exception as e:
        return {"pages": [], "error": "PDF 读取失败：%s" % e}


def detect_format(src):
    """按字节头或扩展名识别工程图格式，返回 'pdf' / 'dxf' / 'unknown'。"""
    if isinstance(src, (bytes, bytearray)):
        head = bytes(src[:16]).lstrip()
        if head.startswith(b"%PDF"):
            return "pdf"
        if head.startswith((b"  0", b"  1", b"  2", b"  3", b"  9", b"999")) or b"SECTION" in bytes(src[:4096]):
            return "dxf"
        return "unknown"
    if hasattr(src, "read"):
        try:
            pos = src.tell()
            head = src.read(16)
            src.seek(pos)
            return detect_format(head)
        except Exception:
            return "unknown"
    name = str(src).lower()
    if name.endswith(".dxf"):
        return "dxf"
    if name.endswith(".pdf"):
        return "pdf"
    return "unknown"


def _dxf_doc(src):
    if isinstance(src, (bytes, bytearray)) or hasattr(src, "read"):
        import tempfile
        data = bytes(src) if isinstance(src, (bytes, bytearray)) else src.read()
        if not isinstance(data, bytes):
            data = str(data).encode("utf-8")
        fd, tmp = tempfile.mkstemp(suffix=".dxf")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return ezdxf.readfile(tmp)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return ezdxf.readfile(src)


def extract_dxf(dxf):
    """从 DXF 的 TEXT/MTEXT/DIMENSION/ATTRIB 实体读回标注文本，供尺寸比对。

    dxf 可为路径、bytes 或 file-like；返回逐页文本（DXF 模型空间+布局合并为 1 页）。
    """
    if ezdxf is None:
        return {"pages": [], "error": "缺少 ezdxf，请先执行 python -m pip install ezdxf"}
    try:
        doc = _dxf_doc(dxf)
        lines = []

        def walk(space):
            for e in space:
                t = e.dxftype()
                txt = None
                if t == "TEXT":
                    txt = e.dxf.get("text", "")
                elif t == "MTEXT":
                    txt = e.plain_text()
                elif t == "ATTRIB":
                    txt = e.dxf.get("text", "")
                elif t == "DIMENSION":
                    txt = e.dxf.get("text", "")
                    if not txt or txt == "<>":
                        try:
                            m = e.get_measurement()
                            txt = ("%g" % round(float(m), 4))
                            dt = int(e.dxf.get("dimtype", 0)) & 0x0F
                            if dt == 3:      # 直径标注
                                txt = "DIA " + txt
                            elif dt == 4:    # 半径标注
                                txt = "R " + txt
                        except Exception:
                            txt = ""
                elif t == "INSERT":
                    for a in e.attribs:
                        lines.append(str(a.dxf.get("text", "")))
                if txt:
                    s = str(txt).replace("\\P", " ").replace("\n", " ").strip()
                    if s:
                        lines.append(s)

        walk(doc.modelspace())
        for layout in doc.layouts:
            if layout.name != "Model":
                walk(layout)
        return {"pages": ["\n".join(lines)], "error": None}
    except Exception as e:
        return {"pages": [], "error": "DXF 读取失败：%s" % e}


def _dxf_entity_geometry(ents):
    """统计 DXF 几何实体：闭合轮廓、开放线、重复段、零长段、圆/弧、专业层。"""
    layers, types = {}, {}
    contours = {"total": 0, "closed": 0, "open": 0, "open_refs": []}
    circles = arcs = zero_len = dup_seg = 0
    bend_layers, cut_layers = [], []
    line_pts = []  # 归一化线段端点，用于查重与端点度数
    geom_ents = []

    def _note_layer(name):
        layers[name] = layers.get(name, 0) + 1

    for e in ents:
        t = e.dxftype()
        lay = e.dxf.get("layer", "0")
        types[t] = types.get(t, 0) + 1
        _note_layer(lay)
        low = (lay or "").lower()
        if any(k in low for k in ("bend", "折弯", "score")) and lay not in bend_layers:
            bend_layers.append(lay)
        if any(k in low for k in ("outline", "cut", "profile", "轮廓", "外轮廓", "holes", "孔")) and lay not in cut_layers:
            cut_layers.append(lay)
        if t in ("TEXT", "MTEXT", "ATTRIB", "INSERT", "DIMENSION", "LEADER", "MLEADER", "TOLERANCE"):
            continue
        geom_ents.append(e)
        if t == "LWPOLYLINE":
            contours["total"] += 1
            if e.closed:
                contours["closed"] += 1
            else:
                contours["open"] += 1
                contours["open_refs"].append("%s:LWPOLYLINE" % lay)
            pts = [(float(p[0]), float(p[1])) for p in e.get_points("xy")]
            for a, b in zip(pts, pts[1:] + ([pts[0]] if e.closed else [])):
                line_pts.append((a, b))
        elif t == "POLYLINE":
            contours["total"] += 1
            if e.is_closed:
                contours["closed"] += 1
            else:
                contours["open"] += 1
                contours["open_refs"].append("%s:POLYLINE" % lay)
            pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
            for a, b in zip(pts, pts[1:] + ([pts[0]] if e.is_closed else [])):
                line_pts.append((a, b))
        elif t == "LINE":
            a = (float(e.dxf.start.x), float(e.dxf.start.y))
            b = (float(e.dxf.end.x), float(e.dxf.end.y))
            line_pts.append((a, b))
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-6:
                zero_len += 1
        elif t == "CIRCLE":
            circles += 1
            contours["total"] += 1
            contours["closed"] += 1
        elif t == "ARC":
            arcs += 1
        elif t in ("SPLINE", "ELLIPSE", "HATCH"):
            contours["total"] += 1

    # 线段查重（忽略方向，0.01 mm 容差）
    seen = set()
    for a, b in line_pts:
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-6:
            continue
        ka = (round(a[0], 2), round(a[1], 2))
        kb = (round(b[0], 2), round(b[1], 2))
        key = (ka, kb) if ka <= kb else (kb, ka)
        if key in seen:
            dup_seg += 1
        seen.add(key)

    return {
        "layers": layers, "entity_types": types,
        "contours": contours, "circles": circles, "arcs": arcs,
        "zero_length": zero_len, "duplicate_segments": dup_seg,
        "bend_layers": bend_layers, "cut_layers": cut_layers,
        "geometry_entity_count": len(geom_ents),
    }


def dxf_geometry_check(src, truth=None):
    """用 ezdxf 做 DXF 几何层只读体检：单位、封闭性、重复/零长线、折弯线层、1:1 比例。

    与文本层尺寸比对（extract_dxf/check）互补；纯文字 DXF 无几何实体时判 manual，
    不改变既有文本层体检结论。
    """
    if ezdxf is None:
        return {"status": "manual", "error": "缺少 ezdxf"}
    try:
        doc = _dxf_doc(src)
    except Exception as e:
        return {"status": "manual", "error": "DXF 读取失败：%s" % e}
    ents = list(doc.modelspace())
    g = _dxf_entity_geometry(ents)
    units_code = doc.header.get("$INSUNITS")
    measurement = doc.header.get("$MEASUREMENT")
    units = "mm" if units_code == 4 else ("unitless" if units_code in (None, 0) else "other")
    issues = []

    def add(level, code, msg):
        issues.append({"level": level, "code": code, "msg": msg})

    has_geom = g["geometry_entity_count"] > 0
    if not has_geom:
        add("info", "DXF-NOGEOM", "模型空间未检出几何轮廓（仅文本/标注），跳过几何检查")
    else:
        if units == "unitless":
            add("warn", "DXF-UNIT", "$INSUNITS 未设为 4(mm)：部分 CAM 会误判单位，建议显式设毫米")
        elif units == "other":
            add("warn", "DXF-UNIT", "$INSUNITS=%s 非毫米：下料 DXF 应设为 4(mm)，否则 CAM 会误判尺寸" % units_code)
        if g["contours"]["open"]:
            add("fail", "DXF-OPEN", "存在 %d 条未闭合轮廓（%s），切割会断线" % (
                g["contours"]["open"], "、".join(g["contours"]["open_refs"][:5])))
        if g["zero_length"]:
            add("warn", "DXF-ZERO", "存在 %d 条零长度线段，建议清理" % g["zero_length"])
        if g["duplicate_segments"]:
            add("warn", "DXF-DUP", "存在 %d 段重复/重叠线，激光切割可能二次过烧" % g["duplicate_segments"])
        # 1:1 比例核对：仅对几何实体（排除文本/标注/图框注释）求包围盒 ↔ 模型真值 X/Y
        try:
            from ezdxf import bbox as _bbox
            skip_types = {"TEXT", "MTEXT", "ATTRIB", "INSERT", "DIMENSION",
                          "LEADER", "MLEADER", "TOLERANCE", "ATTDEF"}
            geom_only = [e for e in ents if e.dxftype() not in skip_types
                         and (e.dxf.get("layer") or "").upper() not in ("NOTE", "TITLE", "TITLEBLOCK", "FRAME", "图框", "标题栏")]
            ext = _bbox.extents(geom_only) if geom_only else None
            if ext is not None and ext.has_data:
                w = round(float(ext.extmax.x - ext.extmin.x), 3)
                h = round(float(ext.extmax.y - ext.extmin.y), 3)
                g["bbox_mm"] = [round(float(ext.extmin.x), 3), round(float(ext.extmin.y), 3),
                                round(float(ext.extmax.x), 3), round(float(ext.extmax.y), 3)]
                g["size_mm"] = [w, h]
                tbox = ((truth or {}).get("bbox") or {}).get("size_mm") or {}
                tx, ty = tbox.get("x"), tbox.get("y")
                if tx or ty:
                    pairs = [(w, tx), (h, ty)] if (tx and ty) else ([(w, tx)] if tx else [(h, ty)])
                    ratios = [abs(a / float(b) - 1.0) for a, b in pairs if b]
                    if ratios:
                        g["scale_max_dev"] = round(max(ratios), 4)
                        if max(ratios) > 0.02:
                            add("fail", "DXF-SCALE", "DXF 外形 %.3g×%.3g mm 与模型真值 %.3g×%.3g mm 不符（非 1:1 或单位错）" % (
                                w, h, float(tx or 0), float(ty or 0)))
        except Exception:
            pass

    has_fail = any(i["level"] == "fail" for i in issues)
    has_warn = any(i["level"] == "warn" for i in issues)
    status = "fail" if has_fail else ("warn" if has_warn else ("manual" if not has_geom else "pass"))
    g.update({"status": status, "units_code": units_code, "units": units,
              "measurement": measurement, "issues": issues})
    return g


def is_cn_titleblock(pages):
    """识别带中文标题栏的国标工程图（启用坐标噪声区过滤）。"""
    text = "\n".join(pages)
    return ("质量" in text and "比例" in text) or ("图样代号" in text) or ("图样名称" in text)


def _in_frame_noise(xp, yp):
    """国标图框四边分区号 + 右下角标题栏区（相对坐标 0..1）。"""
    if yp < 0.06 or yp > 0.95 or xp < 0.03 or xp > 0.97:
        return True
    if xp > 0.55 and yp < 0.25:
        return True
    return False


def extract_pdf_positions(pdf):
    """采集每页文本片段的相对坐标，供真实国标工程图过滤标题栏/图框噪声。"""
    if PdfReader is None:
        return {"pages": [], "error": "缺少 pypdf"}
    try:
        reader = _reader(pdf)
        out = []
        for p in reader.pages:
            w = float(p.mediabox.width) or 1.0
            h = float(p.mediabox.height) or 1.0
            toks = []
            def visit(text, cm, tm, font, size):
                t = text.strip()
                if not t:
                    return
                x = cm[4] + tm[4]
                y = cm[5] + tm[5]
                toks.append({"text": t, "xp": x / w, "yp": y / h})
            try:
                p.extract_text(visitor_text=visit)
            except Exception:
                toks = []
            out.append(toks)
        return {"pages": out, "error": None}
    except Exception as e:
        return {"pages": [], "error": "坐标提取失败：%s" % e}


# 标题栏、比例、粗糙度、图号等非尺寸文本行：整行跳过，避免误当标注尺寸
_NOISE_LINE = re.compile(
    r"(?:scale|比例|drawing\s*no|图号|designer|checker|设计|审核|material|材料|title\s*block|标题栏"
    r"|ra\s*\d|粗糙度|日期|date|weight|重量|page|页码|\d+\s*:\s*\d+)", re.I)


def _emit_dims(line, pno, dims, pos=None):
    if not line.strip() or _NOISE_LINE.search(line):
        return
    for kind, pat in _PATTERNS:
        for m in pat.finditer(line):
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            # 排除明显的年份/图号数字（4 位整数且非直径/半径/螺纹）
            if kind == "linear" and val >= 1000 and val == int(val) and 1900 <= val <= 2100:
                continue
            a = max(0, m.start() - 28)
            b = min(len(line), m.end() + 28)
            ctx = re.sub(r"\s+", " ", line[a:b]).strip()
            d = {"value": val, "kind": kind, "raw": m.group(0), "page": pno, "context": ctx}
            if pos is not None:
                d["xp"], d["yp"] = pos[0], pos[1]
            dims.append(d)


def extract_dimensions(pages, positions=None):
    """从逐页文本提取尺寸值，保留页码与上下文以便定位。
    positions 提供时（国标工程图），按坐标跳过图框分区号与标题栏噪声区。
    """
    dims = []
    for pno, text in enumerate(pages, 1):
        if positions is not None and pno - 1 < len(positions):
            for tok in positions[pno - 1]:
                if _in_frame_noise(tok["xp"], tok["yp"]):
                    continue
                _emit_dims(tok["text"], pno, dims, pos=(tok["xp"], tok["yp"]))
        else:
            for line in text.splitlines():
                _emit_dims(line, pno, dims)
    return dims


def truth_specs(truth):
    """把模型真值转成待核对的关键尺寸清单。"""
    specs = []
    if not isinstance(truth, dict):
        return specs
    bbox = (truth.get("bbox") or {}).get("size_mm") or {}
    view_hint = {"x": "主视图/俯视图", "y": "俯视图/左视图", "z": "主视图/左视图"}
    axis_cn = {"x": "X 向总长", "y": "Y 向总宽", "z": "Z 向总高"}
    for axis in ("x", "y", "z"):
        if bbox.get(axis) is not None:
            try:
                v = float(bbox[axis])
                if v > 0:
                    specs.append({
                        "label": axis_cn[axis], "value": v, "kind": "linear",
                        "source": "模型包围盒", "view_hint": view_hint[axis],
                    })
            except (TypeError, ValueError):
                pass
    for h in truth.get("holes") or []:
        if h.get("diameter_mm") is not None:
            try:
                v = float(h["diameter_mm"])
                if v > 0:
                    specs.append({
                        "label": "孔径（%s）" % (h.get("feature") or "孔"),
                        "value": v, "kind": "diameter",
                        "source": "孔特征定义", "view_hint": "主视图/剖视图",
                    })
            except (TypeError, ValueError):
                pass
    for d in truth.get("expected_dimensions") or []:
        if d.get("value") is not None:
            try:
                specs.append({
                    "label": d.get("label") or "自定义尺寸", "value": float(d["value"]),
                    "kind": d.get("kind") or "linear", "source": "用户指定",
                    "view_hint": d.get("view_hint") or "",
                })
            except (TypeError, ValueError):
                pass
    return specs


def _kind_match(dim_kind, spec_kind):
    if spec_kind == "linear":
        return dim_kind in ("linear", "radius")
    return dim_kind == spec_kind


def compare(specs, dims, tol=0.05):
    """漏标 / 错标判定（错标优先于漏标，避免同一处既报漏标又报错标）。
    - 精确匹配：spec 在 tol 内找到同类型尺寸 → 通过；
    - 错标：spec 无精确匹配，但在 (tol, 25%] 窗口内找到同类型尺寸 → 判错标并消费该尺寸；
    - 漏标：spec 既无精确匹配也无窗口内候选 → 判漏标。
    """
    missing, mismatch = [], []
    exact_dim_idx, used_dim_idx, resolved_spec = set(), set(), set()

    for si, sp in enumerate(specs):
        hits = [i for i, d in enumerate(dims)
                if i not in used_dim_idx and _kind_match(d["kind"], sp["kind"])
                and abs(d["value"] - sp["value"]) <= tol]
        if hits:
            exact_dim_idx.update(hits)
            resolved_spec.add(si)

    for si, sp in enumerate(specs):
        if si in resolved_spec or sp["value"] <= 0:
            continue
        best = None
        for i, d in enumerate(dims):
            if i in exact_dim_idx or i in used_dim_idx:
                continue
            if not _kind_match(d["kind"], sp["kind"]):
                continue
            delta = abs(d["value"] - sp["value"])
            if tol < delta <= max(2.0, sp["value"] * 0.25):
                if best is None or delta < best[1]:
                    best = (i, d, delta)
        if best is not None:
            i, d, delta = best
            used_dim_idx.add(i)
            resolved_spec.add(si)
            mismatch.append({
                "label": sp["label"], "expected_mm": sp["value"],
                "pdf_value_mm": d["value"], "delta_mm": round(delta, 4),
                "kind": d["kind"], "raw": d["raw"],
                "page": d["page"], "context": d["context"],
                "msg": "错标：第 %d 页「%s」= %g，应为模型%s %g（差 %g mm）" % (
                    d["page"], d["raw"], d["value"], sp["label"], sp["value"], round(delta, 4)),
            })
        else:
            missing.append({
                "label": sp["label"], "expected_mm": sp["value"],
                "kind": sp["kind"], "source": sp["source"],
                "view_hint": sp["view_hint"],
                "msg": "漏标：模型%s %.4g mm 在图纸文本层未找到" % (sp["label"], sp["value"]),
            })
    return missing, mismatch


def _checklist(truth, dims, missing, mismatch, full_text, tol):
    """按 C-01 12 项给出 通过/警示/不通过/需人工。"""
    rows = {}
    has_truth = isinstance(truth, dict) and truth.get("doc") is not None

    # 1 草图完全定义
    if has_truth and "under_sketches" in truth:
        u = truth.get("under_sketches") or []
        rows[1] = ("fail" if u else "pass",
                   ("仍有 %d 个欠定义草图：%s" % (len(u), "、".join(x.get("name", "") for x in u))) if u else "遍历特征树，无欠定义草图")
    else:
        rows[1] = ("manual", "需提供模型测量真值或在 SW 中确认状态栏")

    # 2 重建错误图标
    rows[2] = ("manual", "重建错误图标需在 SolidWorks 特征树人工确认")

    # 3 特征重命名清晰
    if has_truth:
        defaults = [f.get("name", "") for f in (truth.get("features") or [])
                    if re.match(r"^(草图\d+|凸台-拉伸\d+|切除-拉伸\d+|Boss-Extrude\d+|Sketch\d+)$", f.get("name", ""))]
        rows[3] = ("warn" if defaults else "pass",
                   ("默认名未改：%s" % "、".join(defaults[:6])) if defaults else "未见明显默认命名")
    else:
        rows[3] = ("manual", "需提供模型特征清单")

    # 4 材料 + 密度
    if has_truth:
        mat = str(truth.get("material") or "").strip()
        rows[4] = ("pass" if mat else "warn",
                   ("材料：%s" % mat) if mat else "未读到材料设置")
    else:
        rows[4] = ("manual", "需提供模型材料信息")

    # 5 质量/重心
    if has_truth and (truth.get("mass") or {}).get("mass_kg") is not None:
        rows[5] = ("pass", "质量 %.5f kg" % truth["mass"]["mass_kg"])
    else:
        rows[5] = ("manual", "需提供模型质量/重心")

    # 6 干涉检查
    rows[6] = ("manual", "干涉检查需人工在装配体执行")

    # 7 视图数与方向
    rows[7] = ("manual", "视图方向与数量需人工对照图形判断")

    # 8 尺寸基准 / 封闭尺寸链
    if missing or mismatch:
        rows[8] = ("fail", "存在 %d 处漏标、%d 处错标，先核对基准与尺寸链" % (len(missing), len(mismatch)))
    elif truth_specs(truth):
        rows[8] = ("pass", "关键尺寸与模型真值一致（容差 ±%g mm）" % tol)
    else:
        rows[8] = ("manual", "未提供模型真值，无法核对尺寸链")

    # 9 公差/形位/粗糙度
    marks = [k for k in ("±", "Ra", "平面度", "垂直度", "同轴度", "位置度") if k in full_text]
    rows[9] = ("pass" if marks else "warn",
               ("检出公差/表面质量标记：%s" % "、".join(marks)) if marks else "文本层未检出公差/粗糙度，需人工核对图纸")

    # 10 标题栏
    keys = ["图号", "名称", "材料", "比例", "设计", "审核"]
    hit = [k for k in keys if k in full_text]
    if len(hit) >= 4:
        rows[10] = ("pass", "标题栏字段：%s" % "、".join(hit))
    elif hit:
        rows[10] = ("warn", "标题栏仅检出 %d/6 项：%s" % (len(hit), "、".join(hit)))
    else:
        rows[10] = ("manual", "文本层未检出标题栏字段（可能是图片/矢量文字），需人工核对")

    # 11 图框与比例
    scales = re.findall(r"\b\d+\s*:\s*\d+\b", full_text)
    rows[11] = ("pass" if scales else "warn",
                ("检出比例：%s" % "、".join(scales[:4])) if scales else "文本层未检出比例，需人工核对图框")

    # 12 PDF 标注回读核对
    if truth_specs(truth):
        rows[12] = ("fail" if (missing or mismatch) else "pass",
                    ("发现 %d 处标注问题，不得直接交付" % (len(missing) + len(mismatch))) if (missing or mismatch)
                    else "已回读图纸文本层并与模型真值逐项比对通过")
    else:
        rows[12] = ("warn", "已回读图纸文本层，但缺少模型真值，仅完成格式检查")

    out = []
    for no, title, rule in CHECKLIST_TITLES:
        st, ev = rows[no]
        out.append({"no": no, "title": title, "rule": rule, "status": st, "evidence": ev})
    return out


# ======================================================================
# V3.1 图纸追加检查（借鉴 Haruhi764/OmniSolidWorks-Skill 的 OmniGB Core 思路）
#   1) BOM—气泡序号一致      X-BOM-BALLOON
#   2) 重复标注/重复跨度提示  X-DUP-DIM
#   3) 标注不得越出纸面/图框  X-FRAME-BOUNDS
#   4) 尺寸链闭合判定         X-CHAIN
# 纯确定性函数，不连 SW；数据缺什么就标 manual（需人工），不臆断通过。
# ======================================================================

def _as_no(x):
    """BOM 序号 / 气泡号归一成 int；无法识别返回 None。"""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return int(x) if float(x).is_integer() else None
    if isinstance(x, str) and x.strip().lstrip("#").isdigit():
        return int(x.strip().lstrip("#"))
    if isinstance(x, dict):
        for k in ("no", "num", "number", "item", "id"):
            if k in x:
                return _as_no(x[k])
    return None


def _extra_bom_balloon(extra):
    bom, balloons = extra.get("bom"), extra.get("balloons")
    if not isinstance(bom, list) or not bom or not isinstance(balloons, list):
        return {"id": "X-BOM-BALLOON", "name": "BOM 与气泡序号一致", "status": "manual",
                "detail": "未提供 BOM 或气泡数据（extra.bom / extra.balloons），需人工核对"}
    bom_nos, bad = [], []
    for i, it in enumerate(bom):
        n = _as_no(it) if not isinstance(it, dict) else _as_no(it.get("no") if "no" in it else it)
        if n is None:
            bad.append("BOM 第 %d 项缺序号" % (i + 1))
        else:
            bom_nos.append(n)
    if bad:
        return {"id": "X-BOM-BALLOON", "name": "BOM 与气泡序号一致", "status": "fail", "detail": "；".join(bad[:5])}
    bal_nos = [n for n in (_as_no(b) for b in balloons) if n is not None]
    if len(bal_nos) != len(balloons):
        return {"id": "X-BOM-BALLOON", "name": "BOM 与气泡序号一致", "status": "fail",
                "detail": "有 %d 个气泡无法识别序号" % (len(balloons) - len(bal_nos))}
    sb, sbal = set(bom_nos), set(bal_nos)
    missing = sorted(sb - sbal)   # BOM 有、图上没有气泡
    orphan = sorted(sbal - sb)    # 图上有气泡、BOM 没这项
    if missing or orphan:
        parts = []
        if missing:
            parts.append("BOM 有但缺气泡：%s" % missing)
        if orphan:
            parts.append("气泡无对应 BOM 项：%s" % orphan)
        return {"id": "X-BOM-BALLOON", "name": "BOM 与气泡序号一致", "status": "fail", "detail": "；".join(parts)}
    return {"id": "X-BOM-BALLOON", "name": "BOM 与气泡序号一致", "status": "pass",
            "detail": "BOM %d 项与 %d 个气泡序号一一对应" % (len(sb), len(bal_nos))}


def _extra_dup_dims(dims):
    groups = {}
    for d in dims:
        try:
            key = (d.get("kind"), d.get("page"), round(float(d.get("value")), 3))
        except (TypeError, ValueError):
            continue
        groups.setdefault(key, []).append(d)
    dup = []
    for key, items in groups.items():
        if len(items) < 2:
            continue
        ctxs = [(d.get("context") or "").strip() for d in items]
        same_ctx = len(set(ctxs)) < len(ctxs)
        same_pos = any("xp" in a and "xp" in b and abs(a["xp"] - b["xp"]) < 0.01 and abs(a["yp"] - b["yp"]) < 0.01
                       for i, a in enumerate(items) for b in items[i + 1:])
        if same_ctx or same_pos:
            dup.append("%s=%g（出现 %d 次）" % (key[0], key[1], len(items)))
    if not dims:
        return {"id": "X-DUP-DIM", "name": "无重复标注/重复跨度", "status": "manual",
                "detail": "未检出任何尺寸标注，无法判断重复"}
    if dup:
        return {"id": "X-DUP-DIM", "name": "无重复标注/重复跨度", "status": "warn",
                "detail": "疑似重复标注 %d 组：%s（请核对是否同一处标了两遍或链式重复跨度）" % (len(dup), "、".join(dup[:5]))}
    return {"id": "X-DUP-DIM", "name": "无重复标注/重复跨度", "status": "pass",
            "detail": "%d 个标注未发现同位置/同上下文重复" % len(dims)}


def _extra_frame_bounds(dims):
    pos = [d for d in dims if "xp" in d and "yp" in d]
    if not pos:
        return {"id": "X-FRAME-BOUNDS", "name": "标注不越出纸面/图框", "status": "manual",
                "detail": "未采集到标注坐标（仅中文标题栏 PDF 提供坐标），需人工核对纸面边界"}
    out = [d for d in pos if d["xp"] < 0.02 or d["xp"] > 0.98 or d["yp"] < 0.02 or d["yp"] > 0.98]
    if out:
        ex = ["%s@(%.2f,%.2f)" % (d.get("raw") or d.get("value"), d["xp"], d["yp"]) for d in out[:3]]
        return {"id": "X-FRAME-BOUNDS", "name": "标注不越出纸面/图框", "status": "fail",
                "detail": "发现 %d 个标注超出纸面边界：%s" % (len(out), "、".join(ex))}
    return {"id": "X-FRAME-BOUNDS", "name": "标注不越出纸面/图框", "status": "pass",
            "detail": "%d 个带坐标标注均在纸面/图框内" % len(pos)}


def _extra_chains(extra, tol=0.05):
    chains = extra.get("chains")
    if not isinstance(chains, list) or not chains:
        return {"id": "X-CHAIN", "name": "尺寸链合规（无封闭/不闭合链）", "status": "manual",
                "detail": "未提供尺寸链数据（extra.chains），封闭尺寸链需人工核对"}
    fails, warns, passes = [], [], []
    for i, ch in enumerate(chains):
        if not isinstance(ch, dict) or not isinstance(ch.get("links"), list) or not ch["links"]:
            fails.append("第 %d 条尺寸链数据非法（缺 links）" % (i + 1))
            continue
        nm = ch.get("name") or "链%d" % (i + 1)
        ctol = ch.get("tol")
        try:
            ctol = float(ctol) if ctol is not None else tol
        except (TypeError, ValueError):
            ctol = tol
        total = 0.0
        bad = False
        for ln in ch["links"]:
            if isinstance(ln, dict):
                v = ln.get("value", ln.get("nominal"))
                d = ln.get("dir", 1)
            else:
                v, d = ln, 1
            try:
                total += float(d) * float(v)
            except (TypeError, ValueError):
                bad = True
                break
        if bad:
            fails.append("尺寸链「%s」含非数值段" % nm)
            continue
        if ch.get("total") is None:
            passes.append("「%s」各段之和 = %g（未给总尺寸，未做闭合判定）" % (nm, total))
            continue
        try:
            tv = float(ch["total"])
        except (TypeError, ValueError):
            fails.append("尺寸链「%s」总尺寸非数值" % nm)
            continue
        diff = total - tv
        if abs(diff) > ctol:
            fails.append("「%s」各段之和 %g ≠ 总尺寸 %g（差 %+g，超容差 ±%g）" % (nm, total, tv, diff, ctol))
        else:
            warns.append("「%s」总尺寸 = 各段之和（封闭尺寸链，建议取消一个次要尺寸改开口环）" % nm)
    allp = fails + warns + passes
    if fails:
        st = "fail"
    elif warns:
        st = "warn"
    else:
        st = "pass"
    return {"id": "X-CHAIN", "name": "尺寸链合规（无封闭/不闭合链）", "status": st, "detail": "；".join(allp[:5])}


def drawing_extra(dims, extra=None, tol=0.05):
    """图纸追加 4 项确定性检查（汇总）。status: fail > warn > pass > manual。"""
    extra = extra if isinstance(extra, dict) else {}
    items = [
        _extra_bom_balloon(extra),
        _extra_dup_dims(dims or []),
        _extra_frame_bounds(dims or []),
        _extra_chains(extra, tol=tol),
    ]
    sts = [it["status"] for it in items]
    overall = "fail" if "fail" in sts else ("warn" if "warn" in sts else ("pass" if "pass" in sts else "manual"))
    return {"items": items, "status": overall}


def render_md(report):
    s = report["summary"]
    label = {"pass": "通过", "warn": "警示", "fail": "不通过"}
    fmt = report.get("source_format", "pdf").upper()
    lines = [
        "# 交图体检报告（C-01）",
        "",
        "结论：**%s**　|　通过 %d · 警示 %d · 不通过 %d · 需人工 %d" % (
            label[s["status"]], s["pass"], s["warn"], s["fail"], s["manual"]),
        "",
        "%s 页数：%d　|　检出尺寸：%d　|　核对容差：±%g mm" % (
            fmt, report["pdf_pages"], len(report["dimensions"]), report["tolerance_mm"]),
        "",
    ]
    if report.get("error"):
        lines += ["> 错误：%s" % report["error"], ""]
    dg = report.get("dxf_geometry")
    if dg:
        st_cn2 = {"pass": "通过", "warn": "警示", "fail": "不通过", "manual": "需人工"}
        lines += ["## DXF 几何体检（ezdxf）", "",
                  "- 单位：$INSUNITS=%s（%s）；图层 %d 个；几何实体 %d 个；闭合轮廓 %d / 未闭合 %d；圆 %d、弧 %d" % (
                      dg.get("units_code"), dg.get("units"), len(dg.get("layers") or {}),
                      dg.get("geometry_entity_count", 0),
                      (dg.get("contours") or {}).get("closed", 0),
                      (dg.get("contours") or {}).get("open", 0),
                      dg.get("circles", 0), dg.get("arcs", 0))]
        if dg.get("size_mm"):
            lines.append("- 几何包围盒：%.3g × %.3g mm%s" % (
                dg["size_mm"][0], dg["size_mm"][1],
                ("；与真值最大偏差 %.2f%%" % (100 * dg["scale_max_dev"])) if dg.get("scale_max_dev") is not None else ""))
        if dg.get("bend_layers"):
            lines.append("- 折弯线层：%s" % "、".join(dg["bend_layers"]))
        if dg.get("issues"):
            for iss in dg["issues"]:
                lines.append("- [%s] %s：%s" % (st_cn2.get(iss["level"], iss["level"]), iss["code"], iss["msg"]))
        lines.append("")
    if report["missing"] or report["mismatch"]:
        lines += ["## 标注问题（需先修）", ""]
        for m in report["missing"]:
            lines.append("- [漏标] %s（建议标注位置：%s）" % (m["msg"], m["view_hint"] or "待定"))
        for m in report["mismatch"]:
            lines.append("- [错标] %s（上下文：%s）" % (m["msg"], m["context"]))
        lines.append("")
    lines += ["## 12 项自检清单", "", "| # | 项目 | 判定 | 依据 |", "|---|---|---|---|"]
    st_cn = {"pass": "通过", "warn": "警示", "fail": "不通过", "manual": "需人工"}
    for r in report["checklist"]:
        lines.append("| %d | %s | %s | %s |" % (r["no"], r["title"], st_cn[r["status"]], r["evidence"]))
    ex = report.get("extra_checks")
    if ex and ex.get("items"):
        lines += ["", "## 图纸追加检查（V3.1）", "",
                  "| 编号 | 检查项 | 判定 | 说明 |", "|---|---|---|---|"]
        for it in ex["items"]:
            lines.append("| %s | %s | %s | %s |" % (
                it["id"], it["name"], st_cn[it["status"]], it["detail"].replace("|", "／")))
    lines.append("")
    return "\n".join(lines)


def check(pdf, truth=None, tol=0.05, extra=None):
    """主入口：pdf 为 PDF 或 DXF 的路径/bytes/流；truth 为 dict 或 JSON 文件路径。

    按字节头或扩展名自动分派 PDF / DXF 提取，其余比对与 12 项清单逻辑完全一致。
    extra（V3.1）：{bom, balloons, chains, frame} 供图纸追加 4 项检查；也可写在 truth 里。
    """
    if isinstance(truth, str) and os.path.isfile(truth):
        with open(truth, "r", encoding="utf-8") as f:
            truth = json.load(f)
    ext = dict(extra) if isinstance(extra, dict) else {}
    if isinstance(truth, dict):
        for k in ("bom", "balloons", "chains", "frame"):
            if k in truth and k not in ext:
                ext[k] = truth[k]
    fmt = detect_format(pdf)
    dxf_geom = None
    if fmt == "dxf":
        extracted = extract_dxf(pdf)
        pages = extracted["pages"]
        positions = None
        dxf_geom = dxf_geometry_check(pdf, truth=truth)
        if dxf_geom.get("error"):
            extracted["error"] = (extracted.get("error") or "") + ("；" if extracted.get("error") else "") + dxf_geom["error"]
    elif fmt == "pdf" or fmt == "unknown":
        extracted = extract_pdf(pdf)
        pages = extracted["pages"]
        positions = None
        if pages and is_cn_titleblock(pages):
            pos = extract_pdf_positions(pdf)
            if not pos["error"]:
                positions = pos["pages"]
        if extracted.get("error") and fmt == "unknown" and ezdxf is not None:
            # 兜底：PDF 解析失败时再试 DXF
            dxf_try = extract_dxf(pdf)
            if not dxf_try["error"]:
                extracted, fmt, positions = dxf_try, "dxf", None
                pages = dxf_try["pages"]
                dxf_geom = dxf_geometry_check(pdf, truth=truth)
    else:
        extracted = {"pages": [], "error": "无法识别图纸格式（仅支持 PDF / DXF）"}
        pages = []
        positions = None
    dims = extract_dimensions(pages, positions=positions)
    specs = truth_specs(truth)
    missing, mismatch = compare(specs, dims, tol=tol)
    full_text = "\n".join(pages)
    checklist = _checklist(truth, dims, missing, mismatch, full_text, tol)
    cnt = {"pass": 0, "warn": 0, "fail": 0, "manual": 0}
    for r in checklist:
        cnt[r["status"]] += 1
    # 总体结论：有不通过→不通过；有警示或标注问题→警示；仅人工项且标注全对→通过
    geom_fail = bool(dxf_geom and dxf_geom.get("status") == "fail")
    geom_warn = bool(dxf_geom and dxf_geom.get("status") == "warn")
    extra_rep = drawing_extra(dims, ext, tol=tol)
    extra_fail = extra_rep["status"] == "fail"
    extra_warn = extra_rep["status"] == "warn"
    unknown_fail = fmt == "unknown" and bool(extracted.get("error"))
    if cnt["fail"] or missing or mismatch or geom_fail or extra_fail or unknown_fail:
        overall = "fail" if (cnt["fail"] or geom_fail or extra_fail or unknown_fail) else "warn"
    elif cnt["warn"] or geom_warn or extra_warn:
        overall = "warn"
    else:
        overall = "pass"
    report = {
        "summary": {"status": overall, **cnt},
        "status": "ok" if overall == "pass" else ("failed" if overall == "fail" else "needs_input"),
        "source_format": fmt,
        "pdf_pages": len(pages),
        "dimensions": dims,
        "specs": specs,
        "missing": missing,
        "mismatch": mismatch,
        "checklist": checklist,
        "dxf_geometry": dxf_geom,
        "extra_checks": extra_rep,
        "tolerance_mm": tol,
        "error": extracted["error"],
    }
    report["report_md"] = render_md(report)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="工程图交图体检（PDF/DXF 文本层 ↔ 模型真值）")
    ap.add_argument("pdf", help="工程图 PDF 或 DXF 路径")
    ap.add_argument("--truth", help="模型真值 JSON 路径（sw_measure.py 导出）")
    ap.add_argument("--tol", type=float, default=0.05, help="尺寸比对容差 mm，默认 0.05")
    ap.add_argument("--extra", default="", help="追加检查 JSON 路径（bom/balloons/chains）")
    ap.add_argument("--json", help="输出 report.json 路径")
    ap.add_argument("--md", help="输出 report.md 路径")
    a = ap.parse_args()
    extra = json.load(open(a.extra, "r", encoding="utf-8")) if a.extra else None
    rep = check(a.pdf, truth=a.truth, tol=a.tol, extra=extra)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write(rep["report_md"])
    print(rep["report_md"])
