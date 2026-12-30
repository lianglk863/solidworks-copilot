# -*- coding: utf-8 -*-
"""V4.0 本地 VLM 视觉复核（差距③补齐）：数值门前置 → 本地多模态模型 → 结构化 findings + 差异热图。

默认后端为本地 ollama（无需 API key、数据不出本机），模型 moondream（约 1.7 GB，8 GB 显存可跑）。
绝不把 VLM 输出当作工程放行依据：数值门（solid_metrics）未通过直接 blocked；
VLM 不可用时返回 needs_backend，不伪造视觉结论；所有 findings 仅作辅助复核，最终放行仍需人工确认。
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
try:
    from . import solid_metrics, visual_judge
except ImportError:
    import solid_metrics
    import visual_judge

DEFAULT_HOST = os.environ.get("SW_VLM_HOST", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.environ.get("SW_VLM_MODEL", "qwen2.5vl:3b")
PROMPT = ('Inspect this orthographic mechanical part render. Only report visible geometry '
          'mismatches. Allowed defect types: missing_hole, wrong_hole_count, broken_edge, '
          'wrong_hole_position. Do NOT report cracks, material flaws, welds, internal or hidden '
          'parts: these cannot be verified from a render. If nothing is visibly wrong, use '
          '"defects":[] and confidence 1.0. Return ONLY compact JSON: '
          '{"visible_features":[...],"defects":[{"type":"allowed_type",'
          '"severity":"low|medium|high","confidence":0.0-1.0,"description":"..."}],'
          '"confidence":0.0-1.0}.')

ALLOWED_DEFECT_TYPES = frozenset(("missing_hole", "wrong_hole_count", "broken_edge",
                                  "wrong_hole_position"))
UNVERIFIABLE_KEYWORDS = ("crack", "weld", "material", "internal", "hidden", "missing component",
                         "missing_component", "疲劳", "裂纹", "材质")
MIN_DEFECT_CONFIDENCE = 0.6


def _post(url, payload, timeout=180):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def runtime_info(host=None, model=None):
    host = host or DEFAULT_HOST
    model = model or DEFAULT_MODEL
    out = {"host": host, "model": model, "backend": "ollama", "reachable": False,
           "model_installed": False, "models": []}
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=3) as r:
            tags = json.loads(r.read().decode("utf-8", "replace"))
        out["reachable"] = True
        names = [m.get("name", "") for m in tags.get("models", [])]
        out["models"] = names
        out["model_installed"] = any(n == model or n.startswith(model + ":") for n in names)
    except Exception as e:
        out["error"] = repr(e)[:200]
    return out


def _extract_json(text):
    if not isinstance(text, str):
        return None
    s = text.strip()
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(s[i:j + 1])
    except Exception:
        return None


def _filter_findings(defects):
    """V4.1 误报过滤：剔除渲染图不可证实的缺陷类型与低置信度高严重度 findings。"""
    kept, filtered = [], []
    for d in defects:
        typ = str(d.get("type", "")).strip()
        low = typ.lower()
        if typ not in ALLOWED_DEFECT_TYPES or any(k in low for k in UNVERIFIABLE_KEYWORDS):
            filtered.append({"type": typ, "severity": d.get("severity"),
                             "code": "VLM_UNVERIFIABLE_FILTERED",
                             "reason": "该类缺陷无法由单张正交渲染图证实"})
            continue
        try:
            dc = float(d.get("confidence"))
            if not (0.0 <= dc <= 1.0):
                raise ValueError()
        except Exception:
            dc = None
        if dc is None or dc < MIN_DEFECT_CONFIDENCE:
            if d.get("severity") == "high":
                filtered.append({"type": typ, "severity": "high", "confidence": dc,
                                 "code": "VLM_LOW_CONFIDENCE_HIGH_DOWNGRADED",
                                 "reason": "高严重度缺陷置信度<%.1f，降为 needs_input 不阻断" % MIN_DEFECT_CONFIDENCE})
                d = dict(d, severity="low", confidence=dc)
            else:
                filtered.append({"type": typ, "severity": d.get("severity"), "confidence": dc,
                                 "code": "VLM_LOW_CONFIDENCE_FILTERED",
                                 "reason": "置信度不足 %.1f" % MIN_DEFECT_CONFIDENCE})
                continue
        kept.append(dict(d, confidence=dc))
    return kept, filtered


def _normalize(parsed):
    """确定性归一化 VLM 输出：只认 defect 对象数组；模糊表达降级为 needs_input，不放行。"""
    warns = []
    if not isinstance(parsed, dict):
        return None, ["NOT_OBJECT"]
    feats = parsed.get("visible_features") or []
    if not isinstance(feats, list):
        warns.append("FEATURES_NOT_LIST"); feats = []
    raw_defects = parsed.get("defects")
    if raw_defects is None:
        warns.append("DEFECTS_MISSING"); raw_defects = []
    if not isinstance(raw_defects, list):
        warns.append("DEFECTS_NOT_LIST"); return None, warns
    defects = []
    for d in raw_defects:
        if isinstance(d, dict):
            sev = str(d.get("severity", "low")).lower()
            if sev not in ("low", "medium", "high"):
                warns.append("SEVERITY_UNKNOWN"); sev = "low"
            defects.append({"type": str(d.get("type", "未分类")), "severity": sev,
                            "confidence": d.get("confidence"),
                            "description": str(d.get("description", ""))})
        elif isinstance(d, str) and d.strip().lower() not in ("no_defects", "none", "null", "无"):
            warns.append("DEFECT_STRING_NORMALIZED")
            defects.append({"type": "未分类", "severity": "low", "confidence": None,
                            "description": d.strip()})
    defects, filtered = _filter_findings(defects)
    conf = parsed.get("confidence")
    try:
        conf = float(conf)
        if not (0.0 <= conf <= 1.0):
            warns.append("CONFIDENCE_OUT_OF_RANGE"); conf = None
    except Exception:
        warns.append("CONFIDENCE_INVALID"); conf = None
    return {"visible_features": [str(x) for x in feats], "defects": defects,
            "confidence": conf, "schema_warnings": warns, "filtered_findings": filtered}, warns


def ask_vlm(image_path, question="", host=None, model=None, timeout=180):
    """单图调用本地 ollama /api/generate（images 传 base64）。"""
    if not image_path or not os.path.isfile(image_path):
        return {"ok": False, "status": "needs_input", "code": "IMAGE_MISSING",
                "detail": "图片不存在：%s" % image_path}
    info = runtime_info(host, model)
    if not info["reachable"]:
        return {"ok": False, "status": "needs_backend", "code": "VLM_BACKEND_UNAVAILABLE",
                "detail": "本地 VLM 服务未启动：%s" % info.get("error")}
    if not info["model_installed"]:
        return {"ok": False, "status": "needs_backend", "code": "VLM_MODEL_MISSING",
                "detail": "本地未安装模型 %s（已装：%s）" % (info["model"], info["models"])}
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    prompt = (PROMPT + ("\n复核重点：%s" % question)) if question else PROMPT
    t0 = time.time()
    try:
        resp = _post((host or DEFAULT_HOST) + "/api/generate",
                     {"model": model or DEFAULT_MODEL, "prompt": prompt, "images": [b64],
                      "stream": False, "options": {"num_ctx": 2048, "num_predict": 256}}, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        return {"ok": False, "status": "failed", "code": "VLM_CALL_FAILED",
                "detail": "%s: %s" % (repr(e)[:180], body)}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "VLM_CALL_FAILED", "detail": repr(e)[:300]}
    parsed = _extract_json(resp.get("response", ""))
    norm, warns = _normalize(parsed)
    if norm is None:
        return {"ok": False, "status": "needs_input", "code": "VLM_UNPARSEABLE",
                "detail": (resp.get("response") or "")[:300], "schema_warnings": warns}
    strict = not warns
    return {"ok": strict, "status": "ok" if strict else "needs_input",
            "code": None if strict else "VLM_SCHEMA_DEGRADED",
            "model": model or DEFAULT_MODEL, "image": os.path.abspath(image_path),
            "visible_features": norm["visible_features"], "defects": norm["defects"],
            "filtered_findings": norm["filtered_findings"],
            "confidence": norm["confidence"], "schema_warnings": warns,
            "elapsed_s": round(time.time() - t0, 3),
            "note": "辅助视觉复核结果，不构成工程放行；数值门与人工确认独立生效"}


def review(step_path=None, image_paths=None, expect=None, reference_image=None,
           question="", out_dir=None, host=None, model=None, python=None):
    """完整复核入口：数值门前置 → 逐图 VLM → 差异热图 → 结构化汇总。"""
    odir = os.path.abspath(out_dir or os.path.join(ROOT, "_v40_verify", "vlm"))
    os.makedirs(odir, exist_ok=True)
    images = list(image_paths or [])
    if step_path:
        sm = solid_metrics.check(step_path, expect=expect, python=python)
        if not sm.get("ok"):
            return {"ok": False, "status": "blocked", "code": "NUMERIC_GATE_FAILED",
                    "allowed": False, "detail": sm.get("detail") or sm.get("code"),
                    "numeric_gate": {k: sm.get(k) for k in ("ok", "code", "failed")},
                    "visual_layer": {"allowed": False, "status": "blocked"}}
        if not images:
            for v in ("front", "side", "iso"):
                try:
                    p = os.path.join(odir, "view_%s.png" % v)
                    visual_judge.project_step(step_path, view=v, out_png=p)
                    if os.path.isfile(p): images.append(p)
                except Exception:
                    pass
    info = runtime_info(host, model)
    items = []
    for p in images:
        items.append(ask_vlm(p, question=question, host=host, model=model))
    heatmap = None
    if reference_image and images:
        try:
            heatmap = visual_judge.heatmap_bgr(reference_image, images[0],
                                               out_png=os.path.join(odir, "diff_heatmap.png"))
        except Exception as e:
            heatmap = None
    all_ok = bool(items) and all(x.get("ok") for x in items)
    any_backend = any(x.get("status") not in ("needs_backend",) for x in items)
    defects = [d for it in items for d in (it.get("defects") or [])]
    # 多视图共识：高严重度须至少 2 个视图报告同一类型，否则降为 medium 并标 needs_consensus
    view_types = [set(d.get("type") for d in (it.get("defects") or [])) for it in items]
    for d in defects:
        if d.get("severity") == "high":
            consensus_views = sum(1 for vt in view_types if d.get("type") in vt)
            if consensus_views < 2:
                d["severity"] = "medium"
                d["consensus"] = "needs_consensus"
    high = [d for d in defects if d.get("severity") == "high"]
    filtered = [f for it in items for f in (it.get("filtered_findings") or [])]
    ok_final = all_ok and not high
    status = "ok" if ok_final else ("needs_input" if any_backend else "needs_backend")
    code = None if ok_final else ("VLM_HIGH_SEVERITY_DEFECT" if high else
                                  ("VLM_SCHEMA_DEGRADED" if any_backend else "VLM_BACKEND_UNAVAILABLE"))
    return {"ok": ok_final, "status": status, "code": code,
            "allowed": ok_final, "runtime": info,
            "numeric_gate": "passed" if step_path else "not_provided",
            "items": items, "defects": defects, "filtered_findings": filtered,
            "high_severity_count": len(high),
            "diff_heatmap": heatmap, "auto_release_allowed": False,
            "note": "VLM 仅辅助复核；高严重度缺陷或数值门失败均阻断交付，最终放行需人工确认"}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="")
    ap.add_argument("--step", default="")
    ap.add_argument("--model", default="")
    ap.add_argument("--host", default="")
    ap.add_argument("--question", default="")
    a = ap.parse_args()
    if a.image and not a.step:
        out = ask_vlm(a.image, a.question, host=a.host or None, model=a.model or None)
    else:
        out = review(step_path=a.step or None, image_paths=[a.image] if a.image else None,
                     host=a.host or None, model=a.model or None, question=a.question)
    print(json.dumps(out, ensure_ascii=False, indent=2))
