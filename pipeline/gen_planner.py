# -*- coding: utf-8 -*-
"""可商用生成式计划器 + 人工放行证据链（V4.2）。

背景：GPU 生成式（CAD-Recode / Text2CAD 等）权重为 CC-BY-NC-4.0 属不可商用、且命中率不达工程可用，
`sw_license_gate.py` 在 commercial_use=True 下已 fail-closed。本模块给出一套**可商用**的生成路径：
  1) 确定性模板生成（无权重、无 AGPL/LGPL 代码，MIT 自有）：自然语言关键词/显式参数 → sw_build 特征计划；
  2) 可选外部 LLM 计划器：只走用户自带 API Key 的 OpenAI 兼容端点（不随包分发任何模型权重），
     输出必须过 `sw_build.validate_plan` 才进入执行；
  3) 门禁：生成 → （真机）原生特征树建模 → 数值证据（体积/包围盒/特征树）→ 视觉复核仅作辅助 →
     **必须人工签核**才 `released`（auto_release_allowed 恒为 False）。

放行证据包 release_evidence.json：
  {plan, backend, slprt, step, volume_mm3, bbox_mm, features, checks, status: pending_human_release|released|rejected,
   approvals: [{approver, decision, note, at, sha256_of_evidence_before}]}
"""
import hashlib
import json
import os
import re
import time

try:
    from . import sw_build
except Exception:
    import sw_build

TEMPLATES = {
    "flange": {
        "title": "圆法兰盘（外径 od × 厚 t + 中心孔 id + n×Φd 螺栓孔 节圆 pcd）",
        "required": ("od", "t", "id"),
        "defaults": {"n": 6, "d": 9.0, "pcd": None},
    },
    "bushing": {
        "title": "衬套/隔套（外径 od × 长 h + 内径 id）",
        "required": ("od", "h", "id"),
        "defaults": {},
    },
    "hex_nut": {
        "title": "六角凸台（对边外接圆 R + 厚 t + 中心孔 id）",
        "required": ("R", "t", "id"),
        "defaults": {},
    },
    "slot_plate": {
        "title": "带直槽板（长 L × 宽 W × 厚 t + 直槽宽 w 长 s）",
        "required": ("L", "W", "t", "w", "s"),
        "defaults": {},
    },
}

_KV = re.compile(r"(od|pcd|id|R|L|W|t|h|n|d|w|s)\s*[=＝:：]\s*(-?\d+(?:\.\d+)?)", re.I)


def parse_params(text):
    """从文本里抓 `od=120 t=12` 这种键值；也抓「6 个 Φ9 孔」这类描述。返回 dict。"""
    out = {}
    for k, v in _KV.findall(str(text or "")):
        key = k if k in ("od", "pcd", "id", "R", "L", "W", "t", "h", "n", "d", "w", "s") else k.lower()
        out[key] = float(v)
    m = re.search(r"(\d+)\s*[个件x×]?\s*[ΦφØ⌀]\s*(\d+(?:\.\d+)?)", str(text or ""))
    if m:
        out.setdefault("n", float(m.group(1)))
        out.setdefault("d", float(m.group(2)))
    return out


def plan_from_template(name, params):
    """模板 + 参数 → (plan, errors)。毫米；只产确定性、可验证的特征计划。"""
    name = str(name or "").strip().lower()
    if name not in TEMPLATES:
        return None, ["未知模板 %r（可用：%s）" % (name, "、".join(TEMPLATES))]
    tp = TEMPLATES[name]
    p = dict(tp.get("defaults") or {})
    for k, v in (params or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            p[k] = float(v)
    miss = [k for k in tp["required"] if k not in p]
    if miss:
        return None, ["模板 %s 缺参数：%s" % (name, "、".join(miss))]
    for k, v in list(p.items()):
        if v is None:
            continue
        if v <= 0:
            return None, ["参数 %s=%s 必须 > 0" % (k, v)]
    try:
        if name == "flange":
            r = p["od"] / 2.0
            rid = p["id"] / 2.0
            t = p["t"]
            n = int(p.get("n", 6))
            d = float(p.get("d", 9.0))
            pcd = float(p.get("pcd") or ((p["id"] + p["od"]) / 2.0))
            # 螺栓孔必须完整落在环形区：id + d < pcd < od - d（否则孔与中心孔/外圆相交，体积不按 6 倍叠加）
            if not (0 < rid < r) or not (p["id"] + d < pcd < p["od"] - d) or n < 2 or t <= 0:
                return None, ["法兰参数几何矛盾：需 0<id<od、id+d < pcd < od-d、n≥2、t>0"]
            feats = [
                {"type": "extrude", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": r}, "depth": t},
                {"type": "cut", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": rid}, "through": True},
                {"type": "cut", "plane": "top", "circle": {"cx": 0, "cy": pcd / 2.0, "r": d / 2.0}, "through": True},
                {"type": "circular_pattern", "feature": "切除-拉伸2", "n": n, "angle_deg": 360.0,
                 "axis_edge": [[r, t, 0], [r, t, 0]]},
            ]
            return {"features": feats}, []
        if name == "bushing":
            r = p["od"] / 2.0
            rid = p["id"] / 2.0
            if not (0 < rid < r):
                return None, ["衬套需 0<id<od"]
            return {"features": [
                {"type": "extrude", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": r}, "depth": p["h"]},
                {"type": "cut", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": rid}, "through": True},
            ]}, []
        if name == "hex_nut":
            if not (0 < p["id"] / 2.0 < p["R"]):
                return None, ["六角凸台需 0<id/2<R"]
            return {"features": [
                {"type": "polygon", "plane": "top", "sides": 6, "cx": 0, "cy": 0,
                 "circumradius": p["R"], "depth": p["t"]},
                {"type": "cut", "plane": "top", "circle": {"cx": 0, "cy": 0, "r": p["id"] / 2.0}, "through": True},
            ]}, []
        if name == "slot_plate":
            L, W, t, w, s = p["L"], p["W"], p["t"], p["w"], p["s"]
            if not (0 < w < W) or not (s < L - w) or not (0 < t):
                return None, ["带槽板需 0<w<W、s<L-w、t>0"]
            return {"features": [
                {"type": "extrude", "plane": "top", "rect": {"L": L, "W": W, "x0": 0, "y0": 0}, "depth": t},
                {"type": "slot", "plane": "top", "width": w, "x1": (L - s) / 2.0, "y1": W / 2.0,
                 "x2": (L + s) / 2.0, "y2": W / 2.0, "depth": t},
            ]}, []
    except Exception as e:
        return None, ["模板生成异常：%r" % (e,)]
    return None, ["模板 %s 未实现" % name]


def detect_template(text):
    t = str(text or "")
    if "法兰" in t or "flange" in t.lower():
        return "flange"
    if "衬套" in t or "隔套" in t or "bushing" in t.lower():
        return "bushing"
    if "六角" in t or "hex" in t.lower():
        return "hex_nut"
    if "槽" in t and ("板" in t or "plate" in t.lower()):
        return "slot_plate"
    return None


def plan_from_llm(text, api_key=None, base_url=None, model=None, timeout=60):
    """可选外部 LLM 计划器（OpenAI 兼容 /v1/chat/completions）。无 Key 如实返回 LLM_KEY_MISSING。"""
    import urllib.request
    key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("SWCOPILOT_LLM_KEY")
    if not key:
        return {"ok": False, "status": "needs_input", "code": "LLM_KEY_MISSING",
                "text": "未配置外部 LLM Key（OPENAI_API_KEY / SWCOPILOT_LLM_KEY）；确定性模板路线不受影响。"}
    base = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    mdl = model or os.environ.get("SWCOPILOT_LLM_MODEL") or "gpt-4o-mini"
    prompt = ("你是机械特征规划器。只输出 JSON：{\"features\":[...]}，特征 type 只允许 "
              "extrude/cut/polygon/slot/circular_pattern，尺寸单位 mm，坐标按 top 平面草图，"
              "键名与 sw_build.validate_plan 兼容。用户需求：" + str(text))
    body = json.dumps({"model": mdl, "temperature": 0, "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
    req = urllib.request.Request(base + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = json.loads(r.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        m = re.search(r"\{[\s\S]*\}", content or "")
        plan = json.loads(m.group(0)) if m else None
        if not isinstance(plan, dict):
            return {"ok": False, "status": "failed", "code": "LLM_BAD_OUTPUT", "text": "LLM 未返回 JSON 计划"}
        feats, errs = sw_build.validate_plan(plan)
        if errs:
            return {"ok": False, "status": "failed", "code": "LLM_PLAN_INVALID", "errors": errs,
                    "text": "LLM 计划未通过 validate_plan：" + "；".join(errs[:3])}
        return {"ok": True, "status": "ok", "plan": {"features": feats}, "model": mdl}
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "LLM_ERROR", "text": "LLM 调用失败：%r" % (e,)}


def _sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def build_evidence(plan, out_dir, name="gen_part", use_sw=True):
    """生成→（真机）建模→数值证据包。status 固定 pending_human_release（不得自动放行）。"""
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    prt = os.path.join(out_dir, name + ".SLDPRT")
    for suffix in (".SLDPRT",):
        p = os.path.join(out_dir, name + suffix)
        if os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass
    if use_sw:
        r = sw_build.build_part(plan, prt)
        if not r.get("ok"):
            return {"ok": False, "status": "failed", "code": r.get("code") or "BUILD_FAILED", "text": r.get("text"),
                    "steps": r.get("steps")}
        fin = r["final"]
        evidence = {
            "plan": plan, "backend": "sw_native", "slprt": prt, "bytes": fin.get("bytes"),
            "volume_mm3": fin.get("vol_mm3"), "bbox_mm": fin.get("bbox_mm"), "features": fin.get("features"),
            "checks": {"numeric": {"volume_mm3": fin.get("vol_mm3"), "bbox_mm": fin.get("bbox_mm"),
                                   "feature_count": len(fin.get("features") or [])},
                       "visual_review": {"role": "advisory_only", "auto_pass": False},
                       "human_release_required": True},
            "status": "pending_human_release", "auto_release_allowed": False,
            "approvals": [], "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    else:
        feats, errs = sw_build.validate_plan(plan)
        if errs:
            return {"ok": False, "status": "needs_input", "code": "PLAN_INVALID", "text": "；".join(errs)}
        evidence = {"plan": plan, "backend": "validate_only", "status": "pending_human_release",
                    "auto_release_allowed": False, "approvals": [],
                    "checks": {"numeric": None, "visual_review": {"role": "advisory_only", "auto_pass": False},
                               "human_release_required": True},
                    "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    ev_path = os.path.join(out_dir, name + "_release_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as f:
        json.dump(evidence, f, ensure_ascii=False, indent=1)
    return {"ok": True, "status": "pending_human_release", "evidence_path": ev_path,
            "evidence_sha256": _sha256_json(evidence), "volume_mm3": evidence.get("volume_mm3"),
            "bbox_mm": evidence.get("bbox_mm"), "slprt": evidence.get("slprt"),
            "text": "已生成证据包（待人工签核，不得自动放行）：%s" % ev_path}


def approve_release(evidence_path, approver, decision="approve", note=""):
    """人工签核：只追加审批记录并改 status；拒绝则 rejected。返回更新后的证据摘要。"""
    with open(evidence_path, "r", encoding="utf-8") as f:
        ev = json.load(f)
    if not str(approver or "").strip():
        return {"ok": False, "status": "needs_input", "code": "APPROVER_REQUIRED", "text": "必须给签核人"}
    dec = str(decision or "").lower()
    if dec not in ("approve", "reject"):
        return {"ok": False, "status": "needs_input", "code": "BAD_DECISION", "text": "decision 只能是 approve/reject"}
    before = _sha256_json({k: v for k, v in ev.items() if k != "approvals"} | {"n_approvals": len(ev.get("approvals") or [])})
    ev.setdefault("approvals", []).append({"approver": str(approver), "decision": dec, "note": str(note or ""),
                                           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "evidence_digest": before})
    ev["status"] = "released" if dec == "approve" else "rejected"
    ev["released_by"] = str(approver) if dec == "approve" else None
    with open(evidence_path, "w", encoding="utf-8") as f:
        json.dump(ev, f, ensure_ascii=False, indent=1)
    return {"ok": True, "status": ev["status"], "approver": approver, "evidence_path": evidence_path,
            "text": "人工签核%s（%s）→ 状态 %s" % ("通过" if dec == "approve" else "拒绝", approver, ev["status"])}


def generate(text=None, template=None, params=None, out_dir=None, name="gen_part", use_sw=True, allow_llm=False):
    """对外总入口：模板优先；模板未命中且允许才走外部 LLM；否则 needs_input。"""
    tpl = template or detect_template(text)
    p = dict(params or {})
    if text:
        for k, v in parse_params(text).items():
            p.setdefault(k, v)
    if tpl:
        plan, errs = plan_from_template(tpl, p)
        if errs:
            return {"ok": False, "status": "needs_input", "code": "TEMPLATE_PARAM", "errors": errs,
                    "text": "；".join(errs)}
        src = "template:" + tpl
    elif allow_llm and text:
        lr = plan_from_llm(text)
        if not lr.get("ok"):
            return lr
        plan, src = lr["plan"], "llm:" + lr.get("model", "")
    else:
        return {"ok": False, "status": "needs_input", "code": "NO_TEMPLATE_MATCH",
                "text": "文本未命中确定性模板（法兰/衬套/六角凸台/带槽板），可显式给 template+params；或 allow_llm=True 用外部 LLM Key。"}
    r = build_evidence(plan, out_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_v42_verify", "gen"),
                       name=name, use_sw=use_sw)
    r["source"] = src
    r["template"] = tpl
    return r
