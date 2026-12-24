# -*- coding: utf-8 -*-
"""LLM 桥（V2 闭环）：口语需求 → 设计单 → 人确认 → 跑设计流水线 → 报告回传给 AI。

只认 OpenAI 兼容的 /chat/completions 端点（本机 Ollama/vLLM、自建智能体、
豆包或 WorkBuddy 提供的兼容网关都行）。LLM 只产 JSON 和读报告写人话，
不直接碰 SolidWorks；设计单必须过 spec.validate，且必须经人确认才进建模。

配置（环境变量；都在时命令行参数可覆盖）：
    SW_AI_BASE_URL   例 http://127.0.0.1:11434/v1 （DeepSeek: https://api.deepseek.com/v1）
    SW_AI_MODEL      例 qwen3:8b / deepseek-chat
    SW_AI_API_KEY    本地端点可随便填，云端填真 key

用法：
    python pipeline/ai_bridge.py --text "要一个 100x80 的 L 型支架..." --yes
    python pipeline/ai_bridge.py --file 需求.txt --out spec.json --dir out目录
（--yes 跳过交互确认，仅用于演示/自动化；正式用默认交互确认）
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import spec as spec_mod  # noqa: E402

DEFAULT_SPEC_OUT = os.path.join(HERE, "specs", "draft.json")

SYSTEM_PROMPT = """你是机械设计助理。把用户的一句话需求翻成"板式支架设计单"JSON。
只输出 JSON，不要解释、不要 markdown 围栏。字段（单位全部 mm）：
{
 "name": "英文小写下划线名",
 "title": "中文名",
 "material": "Q235B",
 "surface": "热镀锌 或 空串",
 "base": {"L": 长, "W": 宽, "T": 厚, "holes": {"n": 0|2|4, "d": 孔径, "edge": 边距}},
 "upright": {"W": 宽, "H": 高, "T": 厚},
 "gusset": {"B": 水平边, "H": 竖边, "T": 厚, "n": 0|1|2},
 "notes": ["技术要求条目"]
}
约束：L、W 至少 20；upright.W <= base.L；gusset.B < base.W；
gusset.H <= upright.H；孔只允许放底板。缺省值由校验器报错，不许编造未给的数值。"""

REPORT_SYSTEM_PROMPT = """你是机械设计助理。下面给你一份 SolidWorks 参数化设计流水线的执行结果摘要（JSON）。
请用中文向用户汇报，要求：
1. 先一句结论：是否全部通过；2. 逐项列出摘要里的具体数值，不许用"达标/合格"之类空话替代数字：
   底板/立板/筋板的尺寸与质量(kg)与材质、装配配合条数与是否全部生效、干涉检查几处、
   每张工程图带出的自动尺寸数量、下料件数与合计重量(kg)；
3. 如 errors/warnings 非空，逐条说明影响与要人做的动作；4. 最后给 1~3 条下一步建议；
5. 摘要字段说明：parts.*.bbox_mm 是零件外形包围盒(实测=期望)，material/density/mass_kg 是材质密度与质量，
   auto_dims_count 是该零件自动带出的尺寸个数；assembly.mates_total/mates_ok/interference_count 是配合条数/是否全生效/干涉处数；
   dfm.skip 是"未给参数没评估"不是不合格，只有 dfm.ng 才是不合格；
6. 只能引用摘要里的数字，不许编造；字数 300 字以内，分点短句。"""


def _env():
    return (os.environ.get("SW_AI_BASE_URL", "").strip(),
            os.environ.get("SW_AI_MODEL", "").strip(),
            os.environ.get("SW_AI_API_KEY", "").strip())


def _resolve_cfg(base_url=None, model=None, key=None):
    e = _env()
    return (base_url or e[0]).rstrip("/"), model or e[1], key or e[2]


def _strip_think(text):
    """去掉推理模型（qwen3/deepseek-r 段。"""
    if not isinstance(text, str):
        return ""
    s = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    # 只有开头 <think> 没有闭合（被截断）时，整体丢弃
    if "<think>" in s and "</think>" not in s:
        s = s.split("<think>", 1)[0]
    return s.strip()


def _extract_json(text):
    """从回复里抠出第一个 JSON 对象（容忍 ```json 围栏、推理段和前后废话）。"""
    if not isinstance(text, str):
        raise ValueError("回复不是文本")
    t = _strip_think(text)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", t, re.S)
    cand = m.group(1) if m else None
    if cand is None:
        i, j = t.find("{"), t.rfind("}")
        if i < 0 or j <= i:
            raise ValueError("回复中找不到 JSON 对象")
        cand = t[i:j + 1]
    return json.loads(cand)


def _chat(messages, base_url, model, key, timeout=120, temperature=0.1):
    url = base_url + "/chat/completions"
    body = {"model": model, "temperature": temperature, "messages": messages}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + (key or "none")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "reason": "LLM 端点返回 HTTP %s" % e.code,
                "detail": (e.read() or b"")[:300].decode("utf-8", "replace")}
    except Exception as e:
        return {"ok": False, "reason": "调 LLM 失败：%s" % e}
    try:
        msg = data["choices"][0]["message"]
        content = msg.get("content") or ""
        if not content and msg.get("reasoning_content"):
            content = msg["reasoning_content"]
    except Exception:
        return {"ok": False, "reason": "LLM 响应结构不符（缺 choices[0].message.content）", "detail": str(data)[:300]}
    return {"ok": True, "content": content}


def draft(text, base_url=None, model=None, key=None, timeout=180):
    """调 LLM 出设计单草稿；返回 dict（ok/spec/warnings 或 ok=False + reason）。"""
    base_url, model, key = _resolve_cfg(base_url, model, key)
    if not base_url or not model:
        return {
            "ok": False,
            "reason": "未配置本地 LLM 端点：请设置 SW_AI_BASE_URL / SW_AI_MODEL / SW_AI_API_KEY",
            "example": {
                "SW_AI_BASE_URL": "http://127.0.0.1:11434/v1",
                "SW_AI_MODEL": "qwen3:8b",
                "SW_AI_API_KEY": "ollama",
            },
            "note": "没有 LLM 也能用：照 pipeline/specs/bracket_100x80.json 手填设计单。",
        }
    r = _chat([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
              base_url, model, key, timeout=timeout)
    if not r["ok"]:
        return r
    content = r["content"]
    try:
        raw = _extract_json(content)
    except Exception as e:
        return {"ok": False, "reason": "LLM 回复不是合法 JSON：%s" % e, "detail": str(content)[:400]}
    try:
        sp, warns = spec_mod.validate(raw)
    except spec_mod.SpecError as e:
        return {"ok": False, "reason": "设计单校验不通过（未进入建模）", "errors": e.errors, "raw": raw}
    return {"ok": True, "spec": sp, "warnings": warns, "raw": raw, "model": model, "endpoint": base_url}


def release_llm(base_url=None, model=None, key=None):
    """本机 Ollama：让模型先退出内存（keep_alive=0），把内存让给 SolidWorks 建模出图；
    非本机端点（DeepSeek 等云端）静默跳过。返回是否执行成功。"""
    base_url, model, _ = _resolve_cfg(base_url, model, key)
    if not base_url or not model:
        return False
    root = base_url[:-3] if base_url.endswith("/v1") else base_url
    if "127.0.0.1" not in root and "localhost" not in root:
        return False
    try:
        req = urllib.request.Request(
            root.rstrip("/") + "/api/generate",
            data=json.dumps({"model": model, "prompt": "", "keep_alive": 0}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True
    except Exception:
        return False


def spec_summary(spec):
    """把设计单排成给用户确认的短文本（中文）。"""
    b, u, g = spec["base"], spec["upright"], spec["gusset"]
    holes = b["holes"]
    return "\n".join([
        "设计单草稿：%s（%s）" % (spec["title"], spec["name"]),
        "- 材料：%s，表面：%s" % (spec["material"], spec["surface"] or "未指定"),
        "- 底板：%g×%g×%g，%d×φ%g 孔，边距 %g" % (b["L"], b["W"], b["T"], holes["n"], holes["d"], holes["edge"]),
        "- 立板：%g×%g×%g；筋板：%g×%g×%g ×%d 片" % (u["W"], u["H"], u["T"], g["B"], g["H"], g["T"], g["n"]),
        "- 技术要求：%s" % ("；".join(spec["notes"]) if spec["notes"] else "无"),
    ])


def _digest(report):
    """把 runner 报告压成给 LLM 看的摘要（数字与结论，不带长路径/表格原文）。"""
    s = report.get("spec") or {}
    parts = {}
    for k, p in (report.get("parts") or {}).items():
        mat = p.get("material_applied") or {}
        parts[k] = {"bbox_mm": p.get("bbox_mm"), "volume_ok": p.get("volume_ok"),
                    "material": mat.get("name"), "density": mat.get("density"),
                    "mass_kg": round(mat.get("mass_kg"), 4) if mat.get("mass_kg") else None,
                    "auto_dims_count": len(p.get("dims") or [])}
    asm = report.get("assembly") or {}
    inter = asm.get("interference") or {}
    drws = []
    for d in report.get("drawings") or []:
        if d.get("error"):
            drws.append({"label": d.get("label"), "error": d.get("error")})
            continue
        lay = d.get("layout") or {}
        drws.append({"label": d.get("label"), "views": lay.get("views"), "scale": lay.get("scale"),
                     "dims_total": d.get("dims_total"), "dims_per_view": d.get("dims_per_view"),
                     "pdf_has_note": d.get("pdf_has_note"), "pdf_bytes": d.get("pdf_bytes"),
                     "layout_ok": lay.get("ok")})
    cl = report.get("cutlist") or {}
    dfm = report.get("dfm") or {}
    return {
        "title": s.get("title"), "material": s.get("material"),
        "status": "all_passed" if not report.get("errors") else "has_errors",
        "elapsed_s": report.get("elapsed_s"),
        "errors": report.get("errors") or [],
        "warnings": report.get("warnings") or [],
        "parts": parts,
        "assembly": {
            "components": len(asm.get("added") or []),
            "components_added": sum(1 for a in (asm.get("added") or []) if a.get("added")),
            "mates_total": len(asm.get("mates") or []),
            "mates_ok": asm.get("mates_ok"),
            "origins_ok": asm.get("origins_ok"),
            "interference_checked": inter.get("checked"),
            "interference_count": inter.get("count"),
            "volume_ok": asm.get("volume_ok"),
        } if asm else None,
        "drawings": drws,
        "dfm": {"overall": dfm.get("overall"), "pass": (dfm.get("count") or {}).get("pass"),
                "ng": (dfm.get("count") or {}).get("ng"), "skip": (dfm.get("count") or {}).get("skip")}
        if "count" in dfm else dfm,
        "cutlist": {"items": len(cl.get("items") or []), "total_kg": cl.get("total_kg"),
                    "dxf_all_ok": all(i.get("dxf_ok") for i in (cl.get("items") or [])) if cl else None} if cl else None,
    }


def summarize(report, base_url=None, model=None, key=None, timeout=120):
    """把流水线报告摘要回传给 LLM，让它用中文向用户汇报。返回 {ok, reply} 或 {ok: False, reason}。"""
    base_url, model, key = _resolve_cfg(base_url, model, key)
    if not base_url or not model:
        return {"ok": False, "reason": "未配置 LLM 端点，跳过报告回传"}
    digest = _digest(report)
    r = _chat([{"role": "system", "content": REPORT_SYSTEM_PROMPT},
               {"role": "user", "content": json.dumps(digest, ensure_ascii=False)}],
              base_url, model, key, timeout=timeout, temperature=0.2)
    if not r["ok"]:
        return r
    return {"ok": True, "reply": _strip_think(r["content"]), "digest": digest}


def _default_confirm(plan):
    """交互确认：打印设计单，问 y/N。非交互环境（无 stdin）一律拒绝。"""
    print(plan["summary"])
    if plan.get("warnings"):
        print("校验提醒：" + "；".join(plan["warnings"]))
    try:
        ans = input("确认按此设计单建模出图？[y/N] ").strip().lower()
    except EOFError:
        return False
    return ans in ("y", "yes", "是")


def run_loop(text, out_dir=None, spec_out=None, confirm=None, do_drawings=True,
             base_url=None, model=None, key=None, runner_fn=None, auto_confirm=False):
    """闭环：口语需求 → 设计单 → 人确认 → 跑流水线 → 报告回传给 AI。
    confirm: 可调用 confirm(plan)->bool；默认交互 input()。
    auto_confirm=True 跳过确认（仅演示/自动化）；runner_fn 可注入（测试用）。"""
    t0 = time.time()
    res = {"ok": False, "stage": "draft", "text": text}
    d = draft(text, base_url=base_url, model=model, key=key)
    if not d.get("ok"):
        res.update({"reason": d.get("reason"), "draft": d})
        return res
    sp = d["spec"]
    plan = {"summary": spec_summary(sp), "warnings": d.get("warnings") or [], "spec": sp}
    res.update({"spec": sp, "spec_summary": plan["summary"], "draft_warnings": plan["warnings"],
                "llm": {"endpoint": d.get("endpoint"), "model": d.get("model")}})

    # 人确认（硬门禁：不确认绝不进建模）
    res["stage"] = "confirm"
    if auto_confirm:
        confirmed = True
        res["confirmed_by"] = "auto(--yes)"
    else:
        fn = confirm or _default_confirm
        try:
            confirmed = bool(fn(plan))
        except Exception as e:
            res.update({"reason": "确认环节异常：%r" % (e,)})
            return res
        res["confirmed_by"] = "human"
    res["confirmed"] = confirmed
    if not confirmed:
        res.update({"reason": "未确认设计单，未进入建模"})
        return res

    # 落盘设计单
    res["stage"] = "run"
    spec_path = os.path.abspath(spec_out or DEFAULT_SPEC_OUT)
    os.makedirs(os.path.dirname(spec_path), exist_ok=True)
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(sp, f, ensure_ascii=False, indent=1)
    res["spec_path"] = spec_path

    # 本机 Ollama 先卸载模型腾内存（SolidWorks 在内存吃紧时会弹「内存极低」模态框卡住自动化）
    res["llm_released"] = release_llm(base_url=base_url, model=model, key=key)

    if runner_fn is None:
        import runner as runner_mod
        runner_fn = runner_mod.run
    try:
        report = runner_fn(spec_path, out_dir, do_drawings=do_drawings)
    except Exception as e:
        res.update({"reason": "流水线执行异常：%r" % (e,)})
        return res
    res.update({"report": report, "out_dir": report.get("out_dir"),
                "report_md": os.path.join(report.get("out_dir") or "", "report.md"),
                "errors": report.get("errors") or [], "warnings": report.get("warnings") or [],
                "digest": _digest(report)})

    # 报告回传 AI
    res["stage"] = "summarize"
    sm = summarize(report, base_url=base_url, model=model, key=key)
    res["llm_reply_ok"] = bool(sm.get("ok"))
    res["llm_reply"] = sm.get("reply") if sm.get("ok") else None
    res["llm_reply_reason"] = None if sm.get("ok") else sm.get("reason")
    res["ok"] = not res["errors"]
    res["stage"] = "done"
    res["elapsed_s"] = round(time.time() - t0, 1)
    return res


def main():
    ap = argparse.ArgumentParser(description="LLM 闭环：口语需求 -> 设计单 -> 确认 -> 跑流水线 -> 报告回传")
    ap.add_argument("--text", default=None, help="口语需求原文")
    ap.add_argument("--file", default=None, help="需求文本文件")
    ap.add_argument("--out", default=DEFAULT_SPEC_OUT, help="设计单落盘路径")
    ap.add_argument("--dir", default=None, help="流水线输出目录（默认按时间戳）")
    ap.add_argument("--yes", action="store_true", help="跳过人工确认（仅演示/自动化）")
    ap.add_argument("--no-drawings", action="store_true", help="跳过工程图")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--api-key", default=None)
    a = ap.parse_args()
    text = a.text or (open(a.file, "r", encoding="utf-8").read() if a.file else "")
    if not text.strip():
        print("需要 --text 或 --file（非空）")
        return 2

    def confirm(plan):
        print(plan["summary"])
        if plan.get("warnings"):
            print("校验提醒：" + "；".join(plan["warnings"]))
        ans = input("确认按此设计单建模出图？[y/N] ").strip().lower()
        return ans in ("y", "yes", "是")

    r = run_loop(text, out_dir=a.dir, spec_out=a.out, confirm=confirm,
                 do_drawings=not a.no_drawings, base_url=a.base_url, model=a.model,
                 key=a.api_key, auto_confirm=a.yes)
    if r["stage"] == "draft" and not r.get("spec"):
        print(json.dumps({k: v for k, v in r.items() if k not in ("report",)}, ensure_ascii=False, indent=1)[:1500])
        return 1
    print("-" * 60)
    if not r.get("confirmed"):
        print("已取消：%s" % r.get("reason"))
        return 3
    print("设计单：%s" % r.get("spec_path"))
    print("输出目录：%s" % r.get("out_dir"))
    print("流水线错误 %d 条；提醒 %d 条" % (len(r.get("errors") or []), len(r.get("warnings") or [])))
    for e in r.get("errors") or []:
        print("  - " + e)
    for w in r.get("warnings") or []:
        print("  ! " + w)
    print("-" * 60)
    if r.get("llm_reply"):
        print("AI 汇报：\n" + r["llm_reply"])
    else:
        print("AI 汇报不可用：%s" % r.get("llm_reply_reason"))
    print("耗时 %.1f s" % (r.get("elapsed_s") or 0))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
