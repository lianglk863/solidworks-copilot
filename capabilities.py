# -*- coding: utf-8 -*-
"""能力矩阵（capabilities.yaml，capabilities.json 为同内容机器镜像）的确定性读写与门禁。

借鉴 wzyn20051216/solidworks-automation-skill 的 capabilities.yaml 四级标签：
    verified / stable / pilot / blocked
原则（Tool success != Task success）：
- 每个对外工具必须在本文件登记，未登记 = 能力缺口（CAPABILITY_GAP），不谎报成功；
- blocked 能力一律拒绝，返回替代路径，不假装能做；
- 四级标签只是登记，不代替实测证据（evidence 字段写清依据）。
- 源文件为 capabilities.yaml（人读/评审）；capabilities.json 由 `python capabilities.py export` 同步为镜像，
  两者内容一致（tests/test_v31_trust.py 有同步断言）。
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH_YAML = os.path.join(ROOT, "capabilities.yaml")
PATH = os.path.join(ROOT, "capabilities.json")   # 兼容旧引用：JSON 镜像路径
LEVELS = ("verified", "stable", "pilot", "blocked")
LEVEL_CN = {"verified": "已验证", "stable": "稳定", "pilot": "试点", "blocked": "不支持"}


def _load_yaml(path):
    try:
        import yaml
    except Exception as e:  # pragma: no cover - 依赖缺失时的明确报错
        raise RuntimeError("读取 %s 需要 PyYAML（pip install pyyaml）：%s" % (path, e))
    with open(path, "r", encoding="utf-8") as f:
        reg = yaml.safe_load(f) or {}
    if not isinstance(reg, dict):
        raise ValueError("能力矩阵 YAML 顶层必须是映射：%s" % path)
    return reg


def _load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load(path=None):
    """加载能力矩阵。path 指定时按扩展名读 yaml/json；否则优先 capabilities.yaml，缺失回落 capabilities.json。"""
    if path:
        reg = _load_yaml(path) if str(path).lower().endswith((".yaml", ".yml")) else _load_json(path)
    elif os.path.isfile(PATH_YAML):
        reg = _load_yaml(PATH_YAML)
    else:
        reg = _load_json(PATH)
    reg.setdefault("entries", [])
    return reg


def export(yaml_path=None, json_path=None):
    """把当前能力矩阵同时写成 capabilities.yaml（源）与 capabilities.json（镜像），返回两路径与条数。"""
    reg = load()
    yp = yaml_path or PATH_YAML
    jp = json_path or PATH
    try:
        import yaml
    except Exception as e:  # pragma: no cover
        raise RuntimeError("写 %s 需要 PyYAML（pip install pyyaml）：%s" % (yp, e))
    with open(yp, "w", encoding="utf-8", newline="\n") as f:
        f.write(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000))
    with open(jp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {"yaml": yp, "json": jp, "entries": len(reg.get("entries") or [])}


def entries(reg=None):
    return (reg or load()).get("entries") or []


def get(cid, reg=None):
    for e in entries(reg):
        if e.get("id") == cid:
            return e
    return None


def tool_level(name, reg=None):
    """工具的能力等级；未登记返回 None。"""
    e = get(name, reg)
    if e and e.get("kind") == "tool":
        return e.get("level")
    return None


def gate(cid, reg=None):
    """能力门禁：返回 {allowed, level, code, reason, alternative}。"""
    e = get(cid, reg)
    if not e:
        return {"allowed": False, "level": None, "code": "CAPABILITY_GAP",
                "reason": "未登记的能力：%s" % cid,
                "alternative": "看 capability_matrix 列出的已登记能力，或走 manual_guide/manual_plan 手动路径"}
    lvl = e.get("level")
    if lvl == "blocked":
        return {"allowed": False, "level": lvl, "code": "CAPABILITY_GAP",
                "reason": e.get("limitation") or e.get("title"),
                "alternative": "见 limitation；可走 manual_plan 手动步骤或 check_drawing/dfm_check 体检"}
    return {"allowed": True, "level": lvl, "code": None, "reason": None, "alternative": None}


def matrix(reg=None):
    reg = reg or load()
    ents = entries(reg)
    tools = {e["id"]: e.get("level") for e in ents if e.get("kind") == "tool"}
    blocked = [{"id": e["id"], "title": e.get("title"), "limitation": e.get("limitation")}
               for e in ents if e.get("level") == "blocked"]
    counts = {"total": len(ents)}
    for lv in LEVELS:
        counts[lv] = sum(1 for e in ents if e.get("level") == lv)
    return {"version": reg.get("version"), "updated": reg.get("updated"),
            "counts": counts, "tools": tools, "blocked": blocked, "entries": ents}


def validate(tool_names=None, reg=None):
    """自校验：等级合法、id 唯一、kind 合法；给了 tool_names 则核对双向覆盖。"""
    reg = reg or load()
    issues = []
    seen = set()
    for e in entries(reg):
        cid = e.get("id")
        if not cid:
            issues.append("条目缺 id")
            continue
        if cid in seen:
            issues.append("id 重复：%s" % cid)
        seen.add(cid)
        if e.get("level") not in LEVELS:
            issues.append("%s 等级非法：%s" % (cid, e.get("level")))
        if e.get("kind") not in ("tool", "capability"):
            issues.append("%s kind 非法：%s" % (cid, e.get("kind")))
        if not e.get("evidence"):
            issues.append("%s 缺 evidence" % cid)
    missing_tools = sorted(set(tool_names or []) - seen)
    unknown_tools = []
    if tool_names is not None:
        reg_tools = {e["id"] for e in entries(reg) if e.get("kind") == "tool"}
        unknown_tools = sorted(reg_tools - set(tool_names))
        for x in unknown_tools:
            issues.append("登记了不存在的工具：%s" % x)
        for x in missing_tools:
            issues.append("工具未登记：%s" % x)
    return {"ok": not issues, "issues": issues, "missing_tools": missing_tools,
            "unknown_tools": unknown_tools}


def verify_contract(reg=None):
    """三层验证边界契约（V4.0 移植自 wzyn20051216/solidworks-automation-skill）。

    L1 离线确定性单测 → L2 真机/实跑回读 → L3 人工审核；
    verified 必须给出含真机/实跑/实测/回归字样的 evidence；blocked 必须给出 limitation 与替代路径。
    返回确定性结构化报告，不做运行时推断。
    """
    reg = reg or load()
    issues = []
    top = reg.get("schema_version"), reg.get("verified_versions"), reg.get("backend_catalog"), reg.get("three_layer_validation")
    if not all(x is not None for x in top):
        issues.append("顶层缺 schema_version/verified_versions/backend_catalog/three_layer_validation")
    verified_with_evidence = 0
    for e in entries(reg):
        cid = e.get("id")
        ev = str(e.get("evidence") or "")
        if e.get("level") == "verified":
            if not any(k in ev for k in ("真机", "实跑", "实测", "回归", "pytest")):
                issues.append("%s 标 verified 但 evidence 缺真机/实跑证据" % cid)
            else:
                verified_with_evidence += 1
        if e.get("level") == "blocked" and not str(e.get("limitation") or "").strip():
            issues.append("%s 标 blocked 但缺 limitation" % cid)
    return {"ok": not issues, "issues": issues,
            "three_layers": ["L1 离线确定性单测", "L2 真机/实跑回读", "L3 人工审核"],
            "verified_with_evidence": verified_with_evidence}


def render_text(m=None, query=""):
    m = m or matrix()
    q = (query or "").strip().lower()
    lines = ["# 能力矩阵 v%s（更新 %s）" % (m["version"], m["updated"]),
             "统计：共 %d 项｜verified %d · stable %d · pilot %d · blocked %d" % (
                 m["counts"]["total"], m["counts"]["verified"], m["counts"]["stable"],
                 m["counts"]["pilot"], m["counts"]["blocked"]),
             "说明：Tool success != Task success；blocked 能力调用会返回 CAPABILITY_GAP，不谎报成功。",
             "源文件：capabilities.yaml（capabilities.json 为同内容镜像）。",
             "", "## 工具"]
    for e in m["entries"]:
        if e["kind"] != "tool":
            continue
        hay = ("%s %s %s" % (e["id"], e.get("title", ""), e.get("level", ""))).lower()
        if q and q not in hay:
            continue
        lines.append("- [%s] %s — %s" % (e["level"], e["id"], e.get("title", "")))
        lines.append("    证据：%s；限制：%s" % (e.get("evidence", "-"), e.get("limitation", "-")))
    caps = [e for e in m["entries"] if e["kind"] != "tool" and e.get("level") != "blocked"]
    if caps:
        lines.append("")
        lines.append("## 能力条目（非独立工具，已验证/稳定能力）")
        for e in caps:
            hay = ("%s %s %s" % (e["id"], e.get("title", ""), e.get("level", ""))).lower()
            if q and q not in hay:
                continue
            lines.append("- [%s] %s — %s" % (e.get("level"), e["id"], e.get("title", "")))
            lines.append("    证据：%s；限制：%s" % (e.get("evidence", "-"), e.get("limitation", "-")))
    blocked = [e for e in m["entries"] if e.get("level") == "blocked"]
    if blocked:
        lines.append("")
        lines.append("## 明确不支持（blocked，CAPABILITY_GAP）")
        for e in blocked:
            hay = ("%s %s" % (e["id"], e.get("title", ""))).lower()
            if q and q not in hay:
                continue
            lines.append("- [blocked] %s %s — %s" % (e["id"], e.get("title", ""), e.get("limitation", "")))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args and args[0] == "export":
        print("exported:", export())
    elif args and args[0] == "check":
        import json as _json
        print(_json.dumps(validate(), ensure_ascii=False))
    else:
        print(render_text(query=" ".join(args)))
