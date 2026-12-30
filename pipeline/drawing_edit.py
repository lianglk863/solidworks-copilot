# -*- coding: utf-8 -*-
"""图纸改图守卫（V3.2，pilot）：只按「已校验的编辑计划」动副本，受保护图层两级强制，出修订对比。

借鉴 jeremylongshore/cad-ai-agent 的做法（该仓库许可证页面未标注，仅借鉴架构、未引入其代码）：
- 模型/人只出「操作计划」（JSON 白名单操作），执行器不执行任何代码、不改原图；
- 受保护图层（TITLE / SEAL / REVISION / 图框 / 标题栏 / 会签 / 审核 …）两级强制：
  ① 计划级：任何操作的目标图层/实体所在图层命中受保护词 → 直接拒绝；
  ② 结果级：保存副本后重新读盘，比对受保护图层全部实体的几何指纹，变了就删副本并报错；
- 永远写副本（<原名>_rev<N>.dxf），输出路径与原图相同或已存在一律拒绝；原图 SHA256 前后必须一致；
- 返回修订对比：新增/删除实体数、按图层分布、变更样例。

白名单操作（ops，V4.2 从 4 类扩展到 12 类；全部同样受保护图层/受保护实体两级强制）：
  {"op": "add_text", "text": "...", "at": [x, y], "layer": "NOTES", "height": 3.5}
  {"op": "add_line", "start": [x1, y1], "end": [x2, y2], "layer": "NOTES"}
  {"op": "add_circle", "center": [x, y], "r": 10, "layer": "NOTES"}
  {"op": "add_arc", "center": [x, y], "r": 10, "start_angle": 0, "end_angle": 90, "layer": "NOTES"}
  {"op": "add_polyline", "points": [[x, y], ...], "closed": false, "layer": "NOTES"}
  {"op": "add_centerline", "start": [x1, y1], "end": [x2, y2], "layer": "NOTES"}      # 细点划线中心线
  {"op": "add_center_mark", "center": [x, y], "size": 2.5, "layer": "NOTES"}          # 十字中心符号
  {"op": "add_linear_dim", "p1": [x1, y1], "p2": [x2, y2], "offset": 8, "layer": "NOTES"}  # 线性标注
  {"op": "move_entity", "handle": "1A", "dx": 5, "dy": 0}
  {"op": "rotate_entity", "handle": "1A", "angle_deg": 90, "base": [x, y]}
  {"op": "copy_entity", "handle": "1A", "dx": 5, "dy": 0}
  {"op": "delete_entity", "handle": "1B"}

DWG（V4.2）：本函数只吃 DXF。DWG 走 `dwg_edit.edit_dwg()` 门禁——需本机装 ODA File Converter
（ezdxf.addons.odafc），没有转换器一律 fail-closed 返回 DWG_CONVERTER_MISSING，不谎报支持。

用法：
    python pipeline/drawing_edit.py plan.json <原图.dxf> [--out 副本.dxf] [--dry-run]
"""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PROTECTED_TOKENS = ("TITLE", "SEAL", "REVISION", "TITLEBLOCK", "STAMP", "BORDER", "FRAME", "SIGNATURE",
                    "标题栏", "图框", "会签", "盖章", "签章", "签署", "审核", "批准", "修订", "签名", "签字")
# 真机校准（2026-12-26，SolidWorks 2023 导出的工程图 DXF 所有实体都在 0 层）：
# 标题栏/签章字段没有独立图层，按「文字内容」再识别一道，两层强制与图层保护同样生效。
PROTECTED_TEXT_TOKENS = ("审核", "校对", "设计", "批准", "签名", "签字", "日期", "标记", "处数", "分区",
                         "更改文件号", "更改标记", "标准化", "工艺", "阶段标记", "图样代号", "图样名称",
                         "标题栏", "图框", "会签", "盖章", "签章", "签署", "比例", "材料", "重量")
OPS = ("add_text", "add_line", "add_circle", "add_arc", "add_polyline", "add_centerline",
       "add_center_mark", "add_linear_dim", "move_entity", "rotate_entity", "copy_entity", "delete_entity")
ADD_OPS = ("add_text", "add_line", "add_circle", "add_arc", "add_polyline", "add_centerline",
           "add_center_mark", "add_linear_dim")
ENTITY_OPS = ("move_entity", "rotate_entity", "copy_entity", "delete_entity")
MAX_OPS = 200
_UESC = re.compile(r"\\U\+([0-9A-Fa-f]{4})")


def is_protected_layer(name):
    up = str(name or "").strip().upper()
    return any(tok.upper() in up for tok in PROTECTED_TOKENS)


def _decode_text(s):
    """解码 SolidWorks DXF 里的 \\U+XXXX 转义（如 签\\U+540D → 签名）。"""
    return _UESC.sub(lambda m: chr(int(m.group(1), 16)), str(s or ""))


def _is_protected_text(s):
    t = _decode_text(s).upper()
    if not t:
        return False
    return any(tok in t for tok in PROTECTED_TEXT_TOKENS) or any(tok.upper() in t for tok in PROTECTED_TOKENS)


def _entity_text(e):
    """取实体上用于内容判定的文字：TEXT/MTEXT/ATTRIB/ATTDEF 的文字或 INSERT 的块名。"""
    t = e.dxftype()
    try:
        if t == "TEXT":
            raw = e.dxf.text
        elif t == "MTEXT":
            raw = e.text
        elif t in ("ATTRIB", "ATTDEF"):
            raw = e.dxf.text
        elif t == "INSERT":
            raw = e.dxf.name
        else:
            return ""
    except Exception:
        return ""
    return _decode_text(raw)


def is_protected_entity(e):
    """实体级保护：所在图层受保护，或文字/块名命中受保护字段词（真机 SW 导出图全在 0 层）。"""
    try:
        layer = str(e.dxf.layer)
    except Exception:
        layer = ""
    if is_protected_layer(layer):
        return True
    return _is_protected_text(_entity_text(e))


def _protected_entities_fp(msp):
    """受保护实体的内容指纹（结果级强制用）：数量 + 几何/文字签名集合 SHA256。"""
    sigs = sorted(_sig(e) for e in msp if is_protected_entity(e))
    return {"count": len(sigs),
            "sha256": hashlib.sha256("\n".join(sigs).encode("utf-8")).hexdigest()}


def _r(x, n=6):
    return round(float(x), n)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sig(e):
    """实体的几何签名（不含 handle/owner，跨保存稳定）。"""
    t = e.dxftype()
    layer = str(e.dxf.layer)
    d = None
    if t == "LINE":
        s, en = e.dxf.start, e.dxf.end
        d = {"s": [_r(s[0]), _r(s[1]), _r(s[2])], "e": [_r(en[0]), _r(en[1]), _r(en[2])]}
    elif t == "CIRCLE":
        c = e.dxf.center
        d = {"c": [_r(c[0]), _r(c[1]), _r(c[2])], "r": _r(e.dxf.radius)}
    elif t == "ARC":
        c = e.dxf.center
        d = {"c": [_r(c[0]), _r(c[1]), _r(c[2])], "r": _r(e.dxf.radius),
             "a": [_r(e.dxf.start_angle, 3), _r(e.dxf.end_angle, 3)]}
    elif t == "LWPOLYLINE":
        d = {"pts": [[_r(p[0]), _r(p[1])] for p in e.get_points("xy")], "closed": bool(e.closed)}
    elif t == "TEXT":
        ins = e.dxf.insert
        d = {"text": str(e.dxf.text), "ins": [_r(ins[0]), _r(ins[1])], "h": _r(e.dxf.height, 3)}
    elif t == "MTEXT":
        ins = e.dxf.insert
        d = {"text": e.plain_text(), "ins": [_r(ins[0]), _r(ins[1])], "h": _r(e.dxf.char_height, 3)}
    else:
        attrs = {k: v for k, v in e.dxfattribs().items() if k not in ("handle", "owner")}
        d = {"attrs": str(sorted((k, str(v)) for k, v in attrs.items()))[:400]}
    return json.dumps({"t": t, "layer": layer, "d": d}, sort_keys=True, ensure_ascii=False)


def _snapshot(msp):
    """返回 (Counter 全部签名, {图层: {count, sha256}})。"""
    sigs = Counter()
    by_layer = {}
    for e in msp:
        s = _sig(e)
        sigs[s] += 1
        by_layer.setdefault(str(e.dxf.layer), []).append(s)
    fp = {k: {"count": len(v), "sha256": hashlib.sha256("\n".join(sorted(v)).encode("utf-8")).hexdigest()}
          for k, v in by_layer.items()}
    return sigs, fp


def _protected_fp(fp):
    return {k: v for k, v in fp.items() if is_protected_layer(k)}


def _num_pair(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)


def _load_plan(plan):
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except Exception as e:
            return None, [{"code": "PLAN_NOT_JSON", "detail": "计划不是合法 JSON：%s" % e}]
    ops = plan.get("ops") if isinstance(plan, dict) else plan
    if not isinstance(ops, list) or not ops:
        return None, [{"code": "EMPTY_PLAN", "detail": "计划为空：需要 {\"ops\": [...]} 且至少 1 条操作"}]
    if len(ops) > MAX_OPS:
        return None, [{"code": "PLAN_TOO_LARGE", "detail": "一次最多 %d 条操作（收到 %d）" % (MAX_OPS, len(ops))}]
    return ops, []


def _validate(ops, doc):
    """逐条校验操作（计划级 + 实体所在图层级）。返回 (规范化 ops, errors)。"""
    layer_names = {str(l.dxf.name) for l in doc.layers}
    msp = doc.modelspace()
    msp_ids = {id(e) for e in msp}
    norm, errors = [], []
    for i, op in enumerate(ops):
        where = "ops[%d]" % i
        if not isinstance(op, dict):
            errors.append({"op_index": i, "code": "BAD_OP", "detail": "%s 不是对象" % where})
            continue
        kind = op.get("op")
        if kind not in OPS:
            errors.append({"op_index": i, "code": "UNSUPPORTED_OP",
                           "detail": "%s 不支持的操作 %r（白名单：%s）" % (where, kind, "、".join(OPS))})
            continue
        if kind in ADD_OPS:
            layer = op.get("layer")
            if not layer or not isinstance(layer, str):
                errors.append({"op_index": i, "code": "NEEDS_LAYER", "detail": "%s 必须给 layer" % where})
                continue
            if is_protected_layer(layer):
                errors.append({"op_index": i, "code": "PROTECTED_LAYER",
                               "detail": "%s 目标图层 %s 是受保护图层，拒绝写入" % (where, layer)})
                continue
            if layer not in layer_names:
                errors.append({"op_index": i, "code": "UNKNOWN_LAYER",
                               "detail": "%s 图层 %s 不存在（不自动新建图层）" % (where, layer)})
                continue
            if kind == "add_text":
                text = op.get("text")
                h = op.get("height", 3.5)
                if not isinstance(text, str) or not text.strip():
                    errors.append({"op_index": i, "code": "BAD_TEXT", "detail": "%s text 必须是非空字符串" % where})
                    continue
                if not _num_pair(op.get("at")):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s at 必须是 [x, y]" % where})
                    continue
                if isinstance(h, bool) or not isinstance(h, (int, float)) or h <= 0:
                    errors.append({"op_index": i, "code": "BAD_HEIGHT", "detail": "%s height 必须 > 0" % where})
                    continue
                if _is_protected_text(text):
                    errors.append({"op_index": i, "code": "PROTECTED_TEXT",
                                   "detail": "%s 新增文字命中受保护标题栏/签章字段词，拒绝写入" % where})
                    continue
                norm.append({"op": kind, "text": text, "at": [float(op["at"][0]), float(op["at"][1])],
                             "layer": layer, "height": float(h)})
            elif kind == "add_line":
                if not _num_pair(op.get("start")) or not _num_pair(op.get("end")):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s start/end 必须是 [x, y]" % where})
                    continue
                norm.append({"op": kind, "start": [float(x) for x in op["start"]],
                             "end": [float(x) for x in op["end"]], "layer": layer})
            elif kind == "add_circle":
                c, r = op.get("center"), op.get("r")
                if not _num_pair(c):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s center 必须是 [x, y]" % where})
                    continue
                if isinstance(r, bool) or not isinstance(r, (int, float)) or r <= 0:
                    errors.append({"op_index": i, "code": "BAD_RADIUS", "detail": "%s r 必须 > 0" % where})
                    continue
                norm.append({"op": kind, "center": [float(c[0]), float(c[1])], "r": float(r), "layer": layer})
            elif kind == "add_arc":
                c, r = op.get("center"), op.get("r")
                sa, ea = op.get("start_angle"), op.get("end_angle")
                if not _num_pair(c):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s center 必须是 [x, y]" % where})
                    continue
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (r, sa, ea)) or r <= 0:
                    errors.append({"op_index": i, "code": "BAD_ARC",
                                   "detail": "%s 需要 r>0 且 start_angle/end_angle 为数字（度）" % where})
                    continue
                norm.append({"op": kind, "center": [float(c[0]), float(c[1])], "r": float(r),
                             "start_angle": float(sa), "end_angle": float(ea), "layer": layer})
            elif kind == "add_polyline":
                pts = op.get("points")
                if (not isinstance(pts, list) or not (2 <= len(pts) <= 200)
                        or not all(_num_pair(p) for p in pts)):
                    errors.append({"op_index": i, "code": "BAD_POINTS",
                                   "detail": "%s points 必须是 2..200 个 [x, y]" % where})
                    continue
                norm.append({"op": kind, "points": [[float(p[0]), float(p[1])] for p in pts],
                             "closed": bool(op.get("closed", False)), "layer": layer})
            elif kind == "add_centerline":
                if not _num_pair(op.get("start")) or not _num_pair(op.get("end")):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s start/end 必须是 [x, y]" % where})
                    continue
                norm.append({"op": kind, "start": [float(x) for x in op["start"]],
                             "end": [float(x) for x in op["end"]], "layer": layer})
            elif kind == "add_center_mark":
                c, s = op.get("center"), op.get("size", 2.5)
                if not _num_pair(c):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s center 必须是 [x, y]" % where})
                    continue
                if isinstance(s, bool) or not isinstance(s, (int, float)) or s <= 0:
                    errors.append({"op_index": i, "code": "BAD_SIZE", "detail": "%s size 必须 > 0" % where})
                    continue
                norm.append({"op": kind, "center": [float(c[0]), float(c[1])], "size": float(s), "layer": layer})
            elif kind == "add_linear_dim":
                p1, p2, off = op.get("p1"), op.get("p2"), op.get("offset")
                if not _num_pair(p1) or not _num_pair(p2):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s p1/p2 必须是 [x, y]" % where})
                    continue
                if isinstance(off, bool) or not isinstance(off, (int, float)):
                    errors.append({"op_index": i, "code": "BAD_OFFSET", "detail": "%s offset 必须是数字" % where})
                    continue
                norm.append({"op": kind, "p1": [float(p1[0]), float(p1[1])], "p2": [float(p2[0]), float(p2[1])],
                             "offset": float(off), "layer": layer})
        else:
            handle = op.get("handle")
            e = doc.entitydb.get(str(handle)) if handle not in (None, "") else None
            if e is None:
                errors.append({"op_index": i, "code": "ENTITY_NOT_FOUND", "detail": "%s handle %r 不存在" % (where, handle)})
                continue
            if id(e) not in msp_ids:
                errors.append({"op_index": i, "code": "NOT_IN_MODELSPACE", "detail": "%s handle %s 不在模型空间" % (where, handle)})
                continue
            elayer = str(e.dxf.layer)
            if is_protected_layer(elayer):
                errors.append({"op_index": i, "code": "PROTECTED_LAYER",
                               "detail": "%s 实体 %s 位于受保护图层 %s，拒绝改动" % (where, handle, elayer)})
                continue
            if is_protected_entity(e):
                errors.append({"op_index": i, "code": "PROTECTED_ENTITY",
                               "detail": "%s 实体 %s 是受保护标题栏/签章内容（图层 %s，文字或块名命中受保护字段词），拒绝改动" % (
                                   where, handle, elayer)})
                continue
            if kind == "move_entity":
                dx, dy = op.get("dx"), op.get("dy")
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (dx, dy)):
                    errors.append({"op_index": i, "code": "BAD_OFFSET", "detail": "%s dx/dy 必须是数值" % where})
                    continue
                norm.append({"op": kind, "handle": str(handle), "dx": float(dx), "dy": float(dy), "entity_layer": elayer})
            elif kind == "rotate_entity":
                ang = op.get("angle_deg")
                base = op.get("base", [0.0, 0.0])
                if isinstance(ang, bool) or not isinstance(ang, (int, float)):
                    errors.append({"op_index": i, "code": "BAD_ANGLE", "detail": "%s angle_deg 必须是数字" % where})
                    continue
                if not _num_pair(base):
                    errors.append({"op_index": i, "code": "BAD_POINT", "detail": "%s base 必须是 [x, y]" % where})
                    continue
                norm.append({"op": kind, "handle": str(handle), "angle_deg": float(ang),
                             "base": [float(base[0]), float(base[1])], "entity_layer": elayer})
            elif kind == "copy_entity":
                dx, dy = op.get("dx"), op.get("dy")
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (dx, dy)):
                    errors.append({"op_index": i, "code": "BAD_OFFSET", "detail": "%s dx/dy 必须是数值" % where})
                    continue
                norm.append({"op": kind, "handle": str(handle), "dx": float(dx), "dy": float(dy), "entity_layer": elayer})
            else:
                norm.append({"op": kind, "handle": str(handle), "entity_layer": elayer})
    return norm, errors


def check_plan(src, plan):
    """干跑：只校验计划与图层，不写任何文件。"""
    if not src or not os.path.isfile(src):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND", "detail": "DXF 不存在：%s" % src}
    import ezdxf
    ops, errs = _load_plan(plan)
    if errs:
        return {"ok": False, "status": "failed", "code": errs[0]["code"], "errors": errs, "detail": errs[0]["detail"]}
    doc = ezdxf.readfile(src)
    norm, errors = _validate(ops, doc)
    if errors:
        return {"ok": False, "status": "failed", "code": errors[0]["code"], "errors": errors,
                "detail": "计划未通过校验（%d 条问题）：%s" % (len(errors), "；".join(x["detail"] for x in errors[:3]))}
    return {"ok": True, "status": "ok", "n_ops": len(norm), "ops": norm,
            "protected_layers": sorted({str(l.dxf.name) for l in doc.layers if is_protected_layer(l.dxf.name)}),
            "protected_entities": _protected_entities_fp(doc.modelspace())["count"],
            "detail": "计划可执行（干跑，未写文件）"}


def apply_plan(src, plan, out_path=None):
    """执行改图计划：只写副本；受保护图层前后指纹必须一致；返回修订对比。"""
    if not src or not os.path.isfile(src):
        return {"ok": False, "status": "needs_input", "code": "FILE_NOT_FOUND", "detail": "DXF 不存在：%s" % src}
    import ezdxf
    src = os.path.abspath(src)
    if out_path:
        out = os.path.abspath(out_path)
        if os.path.normcase(out) == os.path.normcase(src):
            return {"ok": False, "status": "failed", "code": "OVERWRITE_REFUSED",
                    "detail": "输出路径与原图相同：拒绝覆盖原图，请给副本路径或不给 out_path"}
        if os.path.exists(out):
            return {"ok": False, "status": "failed", "code": "OUTPUT_EXISTS",
                    "detail": "输出文件已存在：%s（不覆盖既有文件）" % out}
    else:
        stem, ext = os.path.splitext(src)
        n = 1
        while os.path.exists("%s_rev%d%s" % (stem, n, ext)):
            n += 1
        out = "%s_rev%d%s" % (stem, n, ext)
    ops, errs = _load_plan(plan)
    if errs:
        return {"ok": False, "status": "failed", "code": errs[0]["code"], "errors": errs, "detail": errs[0]["detail"]}
    try:
        doc = ezdxf.readfile(src)
        msp = doc.modelspace()
        pre_sigs, pre_fp = _snapshot(msp)
        pre_prot = _protected_fp(pre_fp)
        pre_prot_ent = _protected_entities_fp(msp)
        pre_src_sha = _sha(src)
        norm, errors = _validate(ops, doc)
        if errors:
            return {"ok": False, "status": "failed", "code": errors[0]["code"], "errors": errors,
                    "detail": "计划未通过校验（%d 条问题）：%s" % (len(errors), "；".join(x["detail"] for x in errors[:3]))}
        applied = []
        for i, op in enumerate(norm):
            k = op["op"]
            if k == "add_text":
                msp.add_text(op["text"], dxfattribs={"layer": op["layer"], "height": op["height"]}).set_placement(
                    (op["at"][0], op["at"][1]))
            elif k == "add_line":
                msp.add_line((op["start"][0], op["start"][1]), (op["end"][0], op["end"][1]),
                             dxfattribs={"layer": op["layer"]})
            elif k == "add_circle":
                msp.add_circle((op["center"][0], op["center"][1]), op["r"],
                               dxfattribs={"layer": op["layer"]})
            elif k == "add_arc":
                msp.add_arc((op["center"][0], op["center"][1]), op["r"], op["start_angle"], op["end_angle"],
                            dxfattribs={"layer": op["layer"]})
            elif k == "add_polyline":
                msp.add_lwpolyline([(p[0], p[1]) for p in op["points"]], close=bool(op.get("closed")),
                                   dxfattribs={"layer": op["layer"]})
            elif k == "add_centerline":
                lt = "CENTER" if "CENTER" in {str(lt.dxf.name).upper() for lt in doc.linetypes} else "CONTINUOUS"
                msp.add_line((op["start"][0], op["start"][1]), (op["end"][0], op["end"][1]),
                             dxfattribs={"layer": op["layer"], "linetype": lt})
            elif k == "add_center_mark":
                cx, cy = op["center"]
                sz = op["size"]
                msp.add_line((cx - sz, cy), (cx + sz, cy), dxfattribs={"layer": op["layer"]})
                msp.add_line((cx, cy - sz), (cx, cy + sz), dxfattribs={"layer": op["layer"]})
            elif k == "add_linear_dim":
                if "EZDXF" not in {str(ds.dxf.name) for ds in doc.dimstyles}:
                    doc.dimstyles.new("EZDXF", dxfattribs={"dimtxt": 2.5, "dimasz": 2.5, "dimexe": 1.25,
                                                           "dimexo": 0.625, "dimgap": 0.625})
                dim = msp.add_linear_dim(base=(op["p1"][0], op["p1"][1] + op["offset"]),
                                         p1=(op["p1"][0], op["p1"][1]), p2=(op["p2"][0], op["p2"][1]),
                                         dimstyle="EZDXF", dxfattribs={"layer": op["layer"]})
                dim.render()
            elif k == "move_entity":
                doc.entitydb[op["handle"]].translate(op["dx"], op["dy"], 0.0)
            elif k == "rotate_entity":
                import math as _m
                from ezdxf.math import Matrix44
                bx, by = op["base"]
                m = Matrix44.chain(Matrix44.translate(-bx, -by, 0.0),
                                   Matrix44.z_rotate(_m.radians(op["angle_deg"])),
                                   Matrix44.translate(bx, by, 0.0))
                doc.entitydb[op["handle"]].transform(m)
            elif k == "copy_entity":
                ent = doc.entitydb[op["handle"]]
                dup = ent.copy()
                dup.translate(op["dx"], op["dy"], 0.0)
                msp.add_entity(dup)
            elif k == "delete_entity":
                msp.delete_entity(doc.entitydb[op["handle"]])
            applied.append({"index": i, "op": k, "layer": op.get("layer") or op.get("entity_layer")})
        doc.saveas(out)
    except Exception as e:
        if os.path.exists(out) and os.path.normcase(out) != os.path.normcase(src):
            try:
                os.remove(out)   # 只删本次新建的副本
            except OSError:
                pass
        return {"ok": False, "status": "failed", "code": "APPLY_FAILED", "detail": "执行改图计划失败：%r" % (e,)}

    # 结果级强制：重新读盘，核对受保护图层指纹 + 原图未被改动
    try:
        post_doc = ezdxf.readfile(out)
        post_sigs, post_fp = _snapshot(post_doc.modelspace())
        post_prot = _protected_fp(post_fp)
        post_prot_ent = _protected_entities_fp(post_doc.modelspace())
        prot_layers = sorted(set(pre_prot) | set(post_prot))
        changed = [l for l in prot_layers if pre_prot.get(l) != post_prot.get(l)]
        ent_changed = pre_prot_ent != post_prot_ent
        if changed or ent_changed or _sha(src) != pre_src_sha:
            try:
                os.remove(out)
            except OSError:
                pass
            code = ("PROTECTED_LAYER_CHANGED" if changed else
                    "PROTECTED_ENTITY_CHANGED" if ent_changed else "SOURCE_CHANGED")
            if changed:
                detail = "受保护图层在保存后发生变化：%s；已删除本次副本，拒绝交付" % changed
            elif ent_changed:
                detail = "受保护标题栏/签章内容在保存后发生变化（前 %d 个/后 %d 个）；已删除本次副本，拒绝交付" % (
                    pre_prot_ent["count"], post_prot_ent["count"])
            else:
                detail = "原图 SHA256 在执行期间变化，已删除副本，拒绝交付"
            return {"ok": False, "status": "failed", "code": code, "detail": detail}
        added = post_sigs - pre_sigs
        removed = pre_sigs - post_sigs
        by_layer = {}
        for s in list(added) + list(removed):
            lay = json.loads(s)["layer"]
            rec = by_layer.setdefault(lay, {"added": 0, "removed": 0})
            rec["added" if s in added else "removed"] += 1
        samples = []
        for s in list(added)[:5]:
            j = json.loads(s)
            samples.append({"change": "added", "type": j["t"], "layer": j["layer"], "detail": j["d"]})
        for s in list(removed)[:5]:
            j = json.loads(s)
            samples.append({"change": "removed", "type": j["t"], "layer": j["layer"], "detail": j["d"]})
        return {"ok": True, "status": "ok", "source": src, "output": out, "ops_applied": len(applied),
                "applied": applied,
                "diff": {"added": sum(added.values()), "removed": sum(removed.values()),
                         "by_layer": by_layer, "samples": samples},
                "protected": {"layers": prot_layers, "unchanged": True,
                              "sha256": {l: post_prot.get(l, {}).get("sha256") for l in prot_layers},
                              "entities": post_prot_ent["count"], "entities_sha256": post_prot_ent["sha256"]},
                "source_sha256": pre_src_sha, "output_sha256": _sha(out), "output_bytes": os.path.getsize(out),
                "note": "只改副本；原图未动；受保护图层两级校验通过"}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "VERIFY_FAILED",
                "detail": "副本已写出但结果复核失败（未放行）：%r；副本：%s" % (e, out)}


def render_text(r):
    if not r.get("ok"):
        return "改图未执行（%s / %s）：%s" % (r.get("status"), r.get("code"), r.get("detail") or "")
    if r.get("n_ops") is not None and not r.get("output"):
        return "改图计划干跑通过：%d 条操作；受保护图层：%s（%s）" % (
            r["n_ops"], "、".join(r.get("protected_layers") or []) or "无", r.get("detail"))
    d = r.get("diff") or {}
    lines = ["改图完成（只改副本）：%s → %s" % (os.path.basename(r["source"]), os.path.basename(r["output"])),
             "- 已执行 %d 条操作；修订对比：新增 %d 个实体，删除 %d 个实体" % (r["ops_applied"], d.get("added", 0), d.get("removed", 0)),
             "- 按图层：%s" % ("；".join("%s +%d/-%d" % (k, v["added"], v["removed"]) for k, v in (d.get("by_layer") or {}).items()) or "无变化"),
             "- 受保护图层未变：%s（%s）；受保护标题栏/签章实体 %d 个未变" % (
                 "是" if (r.get("protected") or {}).get("unchanged") else "否",
                 "、".join((r.get("protected") or {}).get("layers") or []) or "无",
                 (r.get("protected") or {}).get("entities") or 0),
             "- 原图 SHA256 未变：%s…；副本 %d 字节 SHA256 %s…" % (r["source_sha256"][:16], r["output_bytes"], r["output_sha256"][:16])]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="图纸改图守卫：按白名单计划改 DXF 副本，受保护图层强制不动")
    ap.add_argument("plan", help="编辑计划 JSON 文件")
    ap.add_argument("src", help="原图 DXF 路径（只读，不会被改）")
    ap.add_argument("--out", default="", help="副本输出路径（不给则自动 <原名>_rev<N>.dxf）")
    ap.add_argument("--dry-run", action="store_true", help="只校验计划，不写文件")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    a = ap.parse_args(argv)
    with open(a.plan, "r", encoding="utf-8") as f:
        plan = json.load(f)
    r = check_plan(a.src, plan) if a.dry_run else apply_plan(a.src, plan, a.out or None)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str) if a.json else render_text(r))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
