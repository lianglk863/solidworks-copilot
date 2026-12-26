# -*- coding: utf-8 -*-
"""尺寸链 / 公差累积计算（V3.1，确定性数学）。

借鉴 almightyshui/Mechanical-AI-Skill 的「公差链/GD&T 规则」与 OmniGB 的尺寸链校验：
- 封闭环（目标环）公称值 = Σ 增环 − Σ 减环；
- 极值法（完全互换）：ES0 = Σ增环 ES − Σ减环 EI，EI0 = Σ增环 EI − Σ减环 ES，T0 = ES0 − EI0；
- 均方根法（RSS，统计公差）：T0 = sqrt(Σ Ti²)，按 ±3σ、各组成环对称独立分布假设；
- 输出各环贡献比（Ti / ΣTi），并给出异常校验（缺字段/非数/负公差/公称≤0）；
- 只算不猜：缺信息返回 needs_input 列出缺什么，绝不补默认值。

用法：
    python pipeline/tolerance_chain.py chain.json
输入 chain（dict）：
    {"name": "轴孔配合",
     "links": [{"name": "A", "nominal": 120, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
               {"name": "B", "nominal": 10,  "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}],
     "method": "both"}
dir：+1 增环 / -1 减环（也接受 "+"/"-"/"增环"/"减环"）。
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_DIR_MAP = {1: 1, "+1": 1, "+": 1, "增环": 1, "inc": 1, -1: -1, "-1": -1, "-": -1, "减环": -1, "dec": -1}


def _num(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
        return v if v == v and abs(v) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _dir(x):
    if isinstance(x, str):
        return _DIR_MAP.get(x.strip().lower()) or _DIR_MAP.get(x.strip())
    return _DIR_MAP.get(x)


def check(chain):
    """计算尺寸链。返回 {ok, status, ...}；status ∈ trust 状态词表：ok / needs_input / failed。"""
    if not isinstance(chain, dict) or not isinstance(chain.get("links"), list) or not chain["links"]:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "missing": ["links（至少 1 个组成环）"], "detail": "尺寸链数据为空或缺少 links"}
    missing, bad = [], []
    links = []
    for i, it in enumerate(chain["links"]):
        if not isinstance(it, dict):
            bad.append("第 %d 环不是对象" % (i + 1))
            continue
        nm = str(it.get("name") or "环%d" % (i + 1))
        nom, tp, tm = _num(it.get("nominal")), _num(it.get("tol_plus")), _num(it.get("tol_minus"))
        d = _dir(it.get("dir", 1))
        for key, val in (("nominal", nom), ("tol_plus", tp), ("tol_minus", tm)):
            if val is None:
                missing.append("%s.%s" % (nm, key))
        if d is None:
            missing.append("%s.dir" % nm)
        if None in (nom, tp, tm, d):
            continue
        if tp < 0 or tm < 0:
            bad.append("%s：公差不能为负（上偏差 %g / 下偏差 %g）" % (nm, tp, tm))
            continue
        if nom <= 0:
            bad.append("%s：公称尺寸必须 > 0（当前 %g）" % (nm, nom))
            continue
        links.append({"name": nm, "nominal": nom, "tol_plus": tp, "tol_minus": tm, "dir": d})
    if missing:
        return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT",
                "missing": missing, "bad": bad, "detail": "缺少或非法字段：" + "、".join(missing[:10])}
    if bad:
        return {"ok": False, "status": "failed", "code": "INVALID_CHAIN",
                "bad": bad, "detail": "尺寸链数据非法：" + "；".join(bad[:5])}

    nominal = sum(l["dir"] * l["nominal"] for l in links)
    es = sum(l["tol_plus"] if l["dir"] == 1 else l["tol_minus"] for l in links)
    ei = sum(-l["tol_minus"] if l["dir"] == 1 else -l["tol_plus"] for l in links)
    t_worst = es - ei
    t_rss = math.sqrt(sum((l["tol_plus"] + l["tol_minus"]) ** 2 for l in links))
    sum_t = sum(l["tol_plus"] + l["tol_minus"] for l in links) or 1.0
    for l in links:
        l["tol_total"] = l["tol_plus"] + l["tol_minus"]
        l["contrib_pct"] = round(100.0 * l["tol_total"] / sum_t, 1)

    notes = ["极值法：完全互换，T0 = 各环公差之和（%d 环）" % len(links),
             "均方根法：按 ±3σ、各环对称独立分布假设，T0 = sqrt(ΣTi²)，未乘分布系数，量产后须用实测数据复核"]
    warnings = []
    if nominal <= 0:
        warnings.append("封闭环公称尺寸为 %g ≤ 0，请检查增环/减环方向或公称值" % nominal)
    max_link = max(links, key=lambda l: l["tol_total"])
    if max_link["contrib_pct"] >= 50 and len(links) > 1:
        notes.append("公差贡献最大：%s 占 %.1f%%，收紧它最有效" % (max_link["name"], max_link["contrib_pct"]))
    return {
        "ok": True, "status": "ok", "name": chain.get("name") or "封闭环",
        "method": chain.get("method") or "both",
        "nominal": round(nominal, 6),
        "worst": {"es": round(es, 6), "ei": round(ei, 6), "tolerance": round(t_worst, 6),
                  "upper": round(nominal + es, 6), "lower": round(nominal + ei, 6)},
        "rss": {"tolerance": round(t_rss, 6), "half": round(t_rss / 2.0, 6),
                "upper": round(nominal + t_rss / 2.0, 6), "lower": round(nominal - t_rss / 2.0, 6),
                "assumption": "±3σ 对称独立分布"},
        "links": links, "warnings": warnings, "notes": notes,
    }


def position_bonus(geo_tol, actual_size, mmc_size, internal_feature=False):
    """最大实体要求(MMC)位置度奖励公差：奖励量 = |实际尺寸 − MMC 尺寸|（不超尺寸合格时）。"""
    gt, a, m = _num(geo_tol), _num(actual_size), _num(mmc_size)
    if None in (gt, a, m) or gt < 0:
        return {"ok": False, "status": "needs_input", "detail": "需要 geo_tol / actual_size / mmc_size 三个数值"}
    if internal_feature:   # 孔：MMC = 最小孔径，实际 ≥ MMC 才合格
        if a < m - 1e-9:
            return {"ok": False, "status": "failed", "detail": "孔实际尺寸 %g < MMC %g（尺寸已不合格）" % (a, m)}
        bonus = a - m
    else:                  # 轴：MMC = 最大轴径，实际 ≤ MMC 才合格
        if a > m + 1e-9:
            return {"ok": False, "status": "failed", "detail": "轴实际尺寸 %g > MMC %g（尺寸已不合格）" % (a, m)}
        bonus = m - a
    return {"ok": True, "status": "ok", "geo_tol": gt, "bonus": round(bonus, 6),
            "total_tol": round(gt + bonus, 6),
            "detail": "位置度奖励公差 %g，总允许位置度 %g" % (bonus, gt + bonus)}


def render_text(r):
    if not r.get("ok"):
        return "尺寸链计算未完成（%s）：%s" % (r.get("status"), r.get("detail") or "")
    w, rs = r["worst"], r["rss"]
    lines = ["尺寸链「%s」：封闭环公称 %g" % (r["name"], r["nominal"]),
             "- 极值法：ES=%+g EI=%+g → 公差 %g，范围 [%g, %g]" % (w["es"], w["ei"], w["tolerance"], w["lower"], w["upper"]),
             "- 均方根法（±3σ 假设）：T0=%g，范围 [%g, %g]" % (rs["tolerance"], rs["lower"], rs["upper"]),
             "- 各环贡献：" + "；".join("%s(%s) T=%g 占 %.1f%%" % (
                 l["name"], "增" if l["dir"] == 1 else "减", l["tol_total"], l["contrib_pct"]) for l in r["links"])]
    for n in r["notes"]:
        lines.append("- 注：%s" % n)
    for w_ in r["warnings"]:
        lines.append("- 警：%s" % w_)
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="尺寸链/公差累积计算")
    ap.add_argument("path", nargs="?", default="", help="chain JSON 路径（不给则用内置样例）")
    a = ap.parse_args()
    if a.path:
        data = json.load(open(a.path, "r", encoding="utf-8"))
    else:
        data = {"name": "样例：两段台阶轴总长", "links": [
            {"name": "段1", "nominal": 40, "tol_plus": 0.05, "tol_minus": 0.05, "dir": 1},
            {"name": "段2", "nominal": 30, "tol_plus": 0.03, "tol_minus": 0.03, "dir": 1},
            {"name": "退刀槽宽", "nominal": 4, "tol_plus": 0.02, "tol_minus": 0.02, "dir": -1}]}
    r = check(data)
    print(render_text(r))
