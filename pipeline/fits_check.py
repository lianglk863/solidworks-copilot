# -*- coding: utf-8 -*-
"""极限与配合查表（V3.2，确定性）：ISO 286-1:2010 已核对子集（GB/T 1800.1 等同采用）。

来源：RamunasSab/cad-design-review（MIT）的 references/iso-286-1-2010.json 与 scripts/iso286.py，
按其 MIT 许可保留许可文本于 standards/LICENSE.cad-design-review.txt；本模块为适配版（返回结构接入
统一状态词表 ok/needs_input/failed），数据文件只读、不联网、不推断适用性。

支持范围（超出即 fail closed，不外推、不猜）：
- 公称尺寸 0 < D ≤ 500 mm（ISO 286-1 标准尺寸段）；
- 公差等级 IT5–IT11；孔 A–S、JS；轴 a–s、js、j5/j6；
- 计算：孔/轴极限偏差（µm 与 mm）、最大/最小间隙或过盈、配合类型（clearance/transition/interference）；
- 推荐：基孔制(hole)/基轴制(shaft) × 配合类型 × 极限间隙/过盈（mm）筛选候选，首选框按 ISO 286-1 5.3.4 图 12–13。

不给适用性结论：能不能用要看载荷、转速、温度、涂层、装配力，表只给标准数值。

用法：
    python pipeline/fits_check.py H7/g6 --size 50
    python pipeline/fits_check.py --hole H7 --shaft g6 --size 50
    python pipeline/fits_check.py --recommend hole clearance --size 25 --min 0.01 --max 0.06
"""
import argparse
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DATA_PATH = os.path.join(ROOT, "standards", "iso286-1-2010.json")
KINDS = ("clearance", "transition", "interference")
KIND_CN = {"clearance": "间隙配合", "transition": "过渡配合", "interference": "过盈配合"}
BASES = ("hole", "shaft")
BASE_CN = {"hole": "基孔制", "shaft": "基轴制"}


def load(path=None):
    with open(path or DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _number(value, name="size"):
    if isinstance(value, bool) or value is None:
        raise ValueError("%s 必须是数值，不能是布尔/空值" % name)
    try:
        n = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("%s 不是合法数值：%r" % (name, value)) from exc
    if not n.is_finite():
        raise ValueError("%s 必须是有限数值" % name)
    return n


def _index(ends, size, what="size"):
    for i, hi in enumerate(ends):
        if size <= hi:
            return i
    raise ValueError("公称尺寸 %s mm 超出已验证子集范围（0 < D ≤ 500 mm）" % what)


def deviations(code, size, hole, data=None):
    """单侧基本偏差 + IT 等级 → (下偏差, 上偏差)，单位 µm（Decimal）。超出子集抛 ValueError。"""
    d = data or load()
    size = _number(size)
    if not Decimal(0) < size <= Decimal(500):
        raise ValueError("公称尺寸 %s mm 超出已验证子集范围（0 < D ≤ 500 mm）" % size)
    m = re.fullmatch(r"([A-Za-z]+)([0-9]+)", str(code or "").strip())
    if not m or (m.group(1).isupper() != bool(hole)):
        raise ValueError("孔代号用大写、轴代号用小写（如孔 H7 / 轴 g6）：%r" % (code,))
    letter, grade = m.group(1).lower(), int(m.group(2))
    if m.group(1) not in d["scope"]["letters"] or str(grade) not in d["it_um"]:
        raise ValueError("代号 %s 不在已验证子集（IT5–IT11，字母见 scope）" % code)
    i = _index(d["size_upper_mm"], size)
    it = Decimal(str(d["it_um"][str(grade)][i]))
    if letter in ["a", "c", "t", "u", "x"]:
        value = d["split_deviations_um"][letter][_index(d["split_upper_mm"], size)]
        if value is None or (letter == "a" and size <= 1):
            raise ValueError("代号 %s 在该公称尺寸段未定义" % code)
        base = Decimal(str(value))
        if letter in ["a", "c"]:
            return (-base, -base + it) if hole else (base - it, base)
        if not hole:
            return base, base + it
        if grade == 5 and size > 3:
            raise ValueError("IT5 孔在该尺寸段的修正量不在已验证子集")
        delta = it - Decimal(str(d["it_um"][str(grade - 1)][i])) if grade <= 7 and size > 3 else Decimal(0)
        es = -base + delta
        return es - it, es
    if letter == "j":
        if hole or grade not in (5, 6):
            raise ValueError("j 仅实现轴 j5/j6")
        base = Decimal(str(d["j56_lower_um"][i]))
        return base, base + it
    if letter == "js":
        return -it / 2, it / 2
    if letter == "h":
        return (Decimal(0), it) if hole else (-it, Decimal(0))
    if letter in ["d", "e", "f", "g"]:
        es = Decimal(str(d["fundamental_um"][letter][i]))
        return (-es, -es + it) if hole else (es - it, es)
    base = Decimal(str(d["rs_um"][letter][_index(d["rs_upper_mm"], size)] if letter in ("r", "s")
                       else d["fundamental_um"][letter][i]))
    if not hole:
        if letter == "k" and grade not in (5, 6, 7):
            base = Decimal(0)
        return base, base + it
    # 表 3 修正量 = ITn − IT(n−1)；首个尺寸段不修正
    corrected = (letter in ("k", "m", "n") and grade <= 8) or (letter in ("p", "r", "s") and grade <= 7)
    delta = Decimal(0)
    if corrected and size > 3:
        if grade == 5:
            raise ValueError("IT5 孔的修正量不在已验证子集")
        delta = it - Decimal(str(d["it_um"][str(grade - 1)][i]))
    if letter == "k" and grade > 8:
        es = Decimal(0)
    elif letter == "n" and grade > 8 and size > 3:
        es = Decimal(0)
    else:
        es = -base + delta
    if letter == "m" and grade == 6 and 250 < size <= 315:
        es = Decimal("-9")  # ISO 286-1 表 2 脚注 b
    return es - it, es


def calculate(designation, size, data=None):
    """按配合代号计算极限偏差与间隙/过盈（mm 与 µm）。失败返回 status=needs_input 的说明对象。"""
    d = data or load()
    parts = str(designation or "").replace(" ", "").split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "detail": "配合代号写成 孔/轴 两段，如 H7/g6（收到 %r）" % (designation,)}
    try:
        nominal = _number(size)
        loh, hih = deviations(parts[0], nominal, True, d)
        los, his = deviations(parts[1], nominal, False, d)
    except ValueError as e:
        return {"ok": False, "status": "needs_input", "code": "OUT_OF_SCOPE_OR_INVALID",
                "detail": str(e), "supported": {"size_mm": "0 < D <= 500", "grades": d["scope"]["grades"],
                                                 "letters": d["scope"]["letters"]}}
    minimum, maximum = loh - his, hih - los
    kind = "clearance" if minimum >= 0 else ("interference" if maximum <= 0 else "transition")
    q = lambda x, n=6: round(float(x), n)
    return {
        "ok": True, "status": "ok", "standard": d["standard"],
        "designation": "%s/%s" % (parts[0], parts[1]), "nominal_mm": q(nominal),
        "type": kind, "type_cn": KIND_CN[kind],
        "hole_deviations_um": [q(loh, 3), q(hih, 3)],
        "shaft_deviations_um": [q(los, 3), q(his, 3)],
        "hole_limits_mm": [q(nominal + loh / 1000), q(nominal + hih / 1000)],
        "shaft_limits_mm": [q(nominal + los / 1000), q(nominal + his / 1000)],
        "signed_difference_um": [q(minimum, 3), q(maximum, 3)],
        "signed_difference_mm": [q(minimum / 1000), q(maximum / 1000)],
        "formula": ["C_min = hole_min - shaft_max", "C_max = hole_max - shaft_min"],
        "source": "ISO 286-1:2010 Tables 1–5; Annex B.2（经 cad-design-review MIT 整理子集）",
        "scope": "只给标准数值；形状、镀层、温度、装配力不评估。",
    }


def recommend(basis, kind, size, minimum=None, maximum=None, data=None):
    """按 基孔制/基轴制 × 配合类型 × 间隙/过盈范围（mm）筛选候选配合。"""
    d = data or load()
    basis = str(basis or "").strip().lower()
    kind = str(kind or "").strip().lower()
    if basis not in d["candidates"] or basis not in BASES:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "detail": "basis 只能是 hole（基孔制）或 shaft（基轴制），收到 %r" % (basis,)}
    if kind not in KINDS:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "detail": "type 只能是 clearance / transition / interference，收到 %r" % (kind,)}
    if size is None or size == "":
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "missing": ["size"],
                "detail": "缺少公称尺寸 size（mm）"}
    try:
        deviations("H7", size, True, d)  # 先校验尺寸合法
    except ValueError as e:
        return {"ok": False, "status": "needs_input", "code": "OUT_OF_SCOPE_OR_INVALID", "detail": str(e)}
    try:
        low = _number(minimum, "min_mm") * 1000 if minimum is not None else None
        high = _number(maximum, "max_mm") * 1000 if maximum is not None else None
    except ValueError as e:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "detail": str(e)}
    if low is not None and high is not None and low > high:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "detail": "下限 %s mm 不能大于上限 %s mm" % (minimum, maximum)}
    out = []
    for cand in d["candidates"][basis]:
        r = calculate(cand["code"], size, d)
        if not r.get("ok"):
            continue
        c0, c1 = r["signed_difference_um"]
        if r["type"] == kind and (low is None or c0 >= float(low)) and (high is None or c1 <= float(high)):
            out.append({"code": cand["code"], "type": r["type"], "first_choice": bool(cand.get("first_choice")),
                        "signed_difference_um": [c0, c1], "signed_difference_mm": r["signed_difference_mm"],
                        "hole_deviations_um": r["hole_deviations_um"], "shaft_deviations_um": r["shaft_deviations_um"]})
    base = {"standard": d["standard"], "basis": basis, "basis_cn": BASE_CN[basis], "type": kind,
            "type_cn": KIND_CN[kind], "nominal_mm": round(float(_number(size)), 6),
            "requirement_mm": [round(float(low) / 1000, 6) if low is not None else None,
                               round(float(high) / 1000, 6) if high is not None else None],
            "candidates": out,
            "source": "ISO 286-1:2010 5.3.4 Figures 12–13；筛选按 5.3.5 / Annex B.4",
            "note": "first_choice 指标准首选框，不代表适用性结论；具体选用仍须按载荷/转速/温度复核。"}
    if out:
        return dict(base, ok=True, status="ok")
    return dict(base, ok=False, status="needs_input", code="NO_MATCH_IN_VERIFIED_SUBSET",
                detail="已验证子集内没有满足条件的配合（可放宽范围或直接按代号计算）")


def check(payload=None):
    """统一入口：{designation|hole+shaft, size} 计算；{base/basis, type, size, min_mm, max_mm} 推荐。"""
    if not isinstance(payload, dict):
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "detail": "需要对象：{\"designation\":\"H7/g6\",\"size\":50} 或 {\"basis\":\"hole\",\"type\":\"clearance\",\"size\":25,\"min_mm\":0.01,\"max_mm\":0.06}"}
    designation = payload.get("designation") or payload.get("fit")
    hole, shaft, size = payload.get("hole"), payload.get("shaft"), payload.get("size", payload.get("nominal_mm"))
    if not designation and hole and shaft:
        designation = "%s/%s" % (hole, shaft)
    basis = payload.get("basis") or payload.get("base")
    kind = payload.get("type") or payload.get("kind") or payload.get("fit_type")
    if designation:
        if size is None:
            return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "missing": ["size"],
                    "detail": "缺少公称尺寸 size（mm）"}
        return calculate(designation, size)
    if basis or kind:
        if size is None:
            return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "missing": ["size"],
                    "detail": "缺少公称尺寸 size（mm）"}
        return recommend(basis, kind, size, minimum=payload.get("min_mm", payload.get("min")),
                         maximum=payload.get("max_mm", payload.get("max")))
    return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
            "detail": "给 designation（如 H7/g6）+ size，或给 basis + type + size [+ min_mm/max_mm]",
            "example": {"designation": "H7/g6", "size": 50}}


def render_text(r):
    if r.get("ok") and r.get("designation"):
        return ("配合 %s @ φ%g mm：%s（%s）\n- 孔：下偏差 %+g µm / 上偏差 %+g µm → 极限尺寸 [%g, %g] mm\n- 轴：下偏差 %+g µm / 上偏差 %+g µm → 极限尺寸 [%g, %g] mm\n"
                "- 间隙/过盈：%+g ~ %+g µm（%+g ~ %+g mm）\n- 依据：%s；%s") % (
            r["designation"], r["nominal_mm"], r["type"], r["type_cn"],
            r["hole_deviations_um"][0], r["hole_deviations_um"][1], r["hole_limits_mm"][0], r["hole_limits_mm"][1],
            r["shaft_deviations_um"][0], r["shaft_deviations_um"][1], r["shaft_limits_mm"][0], r["shaft_limits_mm"][1],
            r["signed_difference_um"][0], r["signed_difference_um"][1],
            r["signed_difference_mm"][0], r["signed_difference_mm"][1], r["source"], r["scope"])
    if r.get("candidates") is not None and r.get("basis"):
        lines = ["%s %s @ φ%g mm：候选 %d 组%s" % (
            r["basis_cn"], r["type_cn"], r["nominal_mm"], len(r["candidates"]),
            ("（要求 %s ~ %s mm）" % tuple(r["requirement_mm"])) if any(x is not None for x in r["requirement_mm"]) else "")]
        for c in r["candidates"]:
            lines.append("- %s%s：%+g ~ %+g µm（%+g ~ %+g mm）" % (
                c["code"], " ★首选" if c["first_choice"] else "",
                c["signed_difference_um"][0], c["signed_difference_um"][1],
                c["signed_difference_mm"][0], c["signed_difference_mm"][1]))
        lines.append("- " + r["note"])
        lines.append("- 依据：" + r["source"])
        return "\n".join(lines)
    return "配合查表未完成（%s）：%s" % (r.get("status"), r.get("detail") or "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="ISO 286 / GB/T 1800 极限配合查表（已验证子集）")
    ap.add_argument("designation", nargs="?", default="", help="配合代号，如 H7/g6")
    ap.add_argument("--hole", default="", help="孔代号，如 H7")
    ap.add_argument("--shaft", default="", help="轴代号，如 g6")
    ap.add_argument("--size", type=float, default=None, help="公称尺寸 mm")
    ap.add_argument("--recommend", nargs=2, metavar=("BASIS", "TYPE"), help="推荐：hole|shaft clearance|transition|interference")
    ap.add_argument("--min", dest="min_mm", type=float, default=None, help="最小间隙/过盈 mm（可负）")
    ap.add_argument("--max", dest="max_mm", type=float, default=None, help="最大间隙/过盈 mm（可负）")
    a = ap.parse_args(argv)
    if a.recommend:
        payload = {"basis": a.recommend[0], "type": a.recommend[1], "size": a.size,
                   "min_mm": a.min_mm, "max_mm": a.max_mm}
    elif a.designation or (a.hole and a.shaft):
        payload = {"designation": a.designation, "hole": a.hole, "shaft": a.shaft, "size": a.size}
    else:
        payload = {"designation": "H7/g6", "size": 50}  # 内置样例
    r = check(payload)
    print(render_text(r))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
