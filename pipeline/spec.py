# -*- coding: utf-8 -*-
"""设计单（design spec）schema 与校验：面向板式支架类结构件，单位 mm。

只做校验、不改模型。设计单可以人工写，也可以由 ai_bridge 从自然语言草拟后
再贴进这里校验：校验不过就不许进入建模。
"""
import json

STEEL_THICKNESS = (2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20)


class SpecError(ValueError):
    def __init__(self, errors):
        self.errors = [str(e) for e in errors]
        super().__init__("; ".join(self.errors))


def _num(v, label, lo, hi, errs):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errs.append("%s 必须是数字，当前 %r" % (label, v))
        return None
    v = float(v)
    if not (lo <= v <= hi):
        errs.append("%s=%s 超出允许范围 [%s, %s] mm" % (label, v, lo, hi))
        return None
    return v


def validate(raw):
    """返回 (规范化设计单, 警告列表)；不合法抛 SpecError。"""
    if not isinstance(raw, dict):
        raise SpecError(["设计单必须是 JSON 对象"])

    errs = []
    warns = []
    name = str(raw.get("name") or "part").strip() or "part"
    title = str(raw.get("title") or name).strip()
    material = str(raw.get("material") or "Q235B").strip()
    surface = str(raw.get("surface") or "").strip()
    density = _num(raw.get("density_kg_m3", 7850), "density_kg_m3", 1000, 20000, errs)

    base = raw.get("base") if isinstance(raw.get("base"), dict) else {}
    L = _num(base.get("L"), "base.L", 20, 2000, errs)
    W = _num(base.get("W"), "base.W", 20, 2000, errs)
    T = _num(base.get("T"), "base.T", 1, 60, errs)

    bh = base.get("holes") if isinstance(base.get("holes"), dict) else {}
    hn = bh.get("n", 0)
    if hn not in (0, 2, 4):
        errs.append("base.holes.n 只支持 0 / 2 / 4，当前 %r" % hn)
        hn = 0
    hd = _num(bh.get("d", 0), "base.holes.d", 0, 40, errs) if hn else 0.0
    he = _num(bh.get("edge", 0), "base.holes.edge", 0, 500, errs) if hn else 0.0
    if hn and L and W and hd and he is not None and hd:
        if he < hd:
            errs.append("base.holes.edge(%s) 不能小于孔径(%s)" % (he, hd))
        if 2 * he + hd >= min(L, W):
            errs.append("孔位越界：2*edge+d=%s 必须小于 min(L,W)=%s" % (2 * he + hd, min(L, W)))
        if he < 1.2 * hd:
            warns.append("孔边距 %.1f < 1.2×孔径 %.1f，DFM-R1 会报 NG" % (he, 1.2 * hd))

    up = raw.get("upright") if isinstance(raw.get("upright"), dict) else {}
    UW = _num(up.get("W"), "upright.W", 10, 2000, errs)
    UH = _num(up.get("H"), "upright.H", 10, 1000, errs)
    UT = _num(up.get("T"), "upright.T", 1, 60, errs)
    if UW and L and UW > L:
        errs.append("upright.W(%s) 不能大于 base.L(%s)" % (UW, L))

    gu = raw.get("gusset") if isinstance(raw.get("gusset"), dict) else {}
    gn = gu.get("n", 0)
    if gn not in (0, 1, 2):
        errs.append("gusset.n 只支持 0 / 1 / 2，当前 %r" % gn)
        gn = 0
    GB = _num(gu.get("B", 0), "gusset.B", 0, 500, errs) if gn else 0.0
    GH = _num(gu.get("H", 0), "gusset.H", 0, 500, errs) if gn else 0.0
    GT = _num(gu.get("T", 0), "gusset.T", 0, 60, errs) if gn else 0.0
    if gn:
        if GB and W and GB >= W:
            errs.append("筋板 B(%s) 必须小于底板宽 W(%s)" % (GB, W))
        if GH and UH and GH > UH:
            errs.append("筋板 H(%s) 不能大于立板高 H(%s)" % (GH, UH))
        if GB and GH and GB >= 0.8 * W:
            warns.append("筋板 B=%.0f 偏大（底板宽 %.0f 的 %.0f%%）" % (GB, W, 100.0 * GB / W))

    for label, t in (("base.T", T), ("upright.T", UT), ("gusset.T", GT)):
        if t and t not in STEEL_THICKNESS:
            warns.append("%s=%s 不是常用热轧板厚系列 %s" % (label, t, STEEL_THICKNESS))

    notes = raw.get("notes")
    if notes is None:
        notes = ["未注倒角 C1", "去毛刺、锐边倒钝", "未注尺寸公差按 GB/T 1804-m"]
    if not isinstance(notes, list):
        errs.append("notes 必须是字符串数组")

    if errs:
        raise SpecError(errs)

    spec = {
        "name": name, "title": title, "material": material, "surface": surface,
        "density_kg_m3": density,
        "base": {"L": L, "W": W, "T": T, "holes": {"n": hn, "d": hd, "edge": he}},
        "upright": {"W": UW, "H": UH, "T": UT},
        "gusset": {"B": GB, "H": GH, "T": GT, "n": gn},
        "notes": [str(x) for x in notes],
    }
    return spec, warns


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return validate(json.load(f))


def dfm_params(spec):
    """从设计单折算 DFM 参数（mm），用于调用 dfm.check_params。"""
    b = spec["base"]
    u = spec["upright"]
    g = spec["gusset"]
    walls = [b["T"], u["T"]] + ([g["T"]] if g["n"] else [])
    p = {"wall_mm": min(walls)}
    h = b["holes"]
    if h["n"]:
        p["hole_d_mm"] = h["d"]
        p["edge_dist_mm"] = h["edge"]
        p["hole_pitch_mm"] = min(b["L"] - 2 * h["edge"], b["W"] - 2 * h["edge"]) if h["n"] == 4 else min(b["L"] - 2 * h["edge"], b["W"])
    return p
