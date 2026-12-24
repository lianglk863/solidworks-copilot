# -*- coding: utf-8 -*-
"""LLM 桥：自然语言需求 -> 设计单 JSON，再交给 spec.validate 校验。

只认 OpenAI 兼容的 /chat/completions 端点（本机 Ollama/vLLM、自建智能体、
豆包或 WorkBuddy 提供的兼容网关都行）。LLM 只产 JSON，不直接碰 SolidWorks；
校验不过就拒绝，绝不带着错参数去建模。

配置（环境变量，缺一不可用）：
    SW_AI_BASE_URL   例 http://127.0.0.1:11434/v1
    SW_AI_MODEL      例 qwen2.5:14b
    SW_AI_API_KEY    本地端点可随便填，云端填真 key
"""
import argparse
import json
import os
import re
import urllib.error
import urllib.request

import spec as spec_mod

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


def _env():
    return (os.environ.get("SW_AI_BASE_URL", "").strip(),
            os.environ.get("SW_AI_MODEL", "").strip(),
            os.environ.get("SW_AI_API_KEY", "").strip())


def _extract_json(text):
    """从回复里抠出第一个 JSON 对象（容忍 ```json 围栏和前后废话）。"""
    if not isinstance(text, str):
        raise ValueError("回复不是文本")
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    cand = m.group(1) if m else None
    if cand is None:
        i, j = text.find("{"), text.rfind("}")
        if i < 0 or j <= i:
            raise ValueError("回复中找不到 JSON 对象")
        cand = text[i:j + 1]
    return json.loads(cand)


def draft(text, base_url=None, model=None, key=None, timeout=90):
    """调 LLM 出设计单草稿；返回 dict（ok/spec/warnings 或 ok=False + reason）。"""
    base_url = (base_url or _env()[0]).rstrip("/")
    model = model or _env()[1]
    key = key or _env()[2]
    if not base_url or not model:
        return {
            "ok": False,
            "reason": "未配置本地 LLM 端点：请设置 SW_AI_BASE_URL / SW_AI_MODEL / SW_AI_API_KEY",
            "example": {
                "SW_AI_BASE_URL": "http://127.0.0.1:11434/v1",
                "SW_AI_MODEL": "qwen2.5:14b",
                "SW_AI_API_KEY": "ollama",
            },
            "note": "没有 LLM 也能用：照 pipeline/specs/bracket_100x80.json 手填设计单。",
        }
    url = base_url + "/chat/completions"
    body = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
    }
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
        content = data["choices"][0]["message"]["content"]
    except Exception:
        return {"ok": False, "reason": "LLM 响应结构不符（缺 choices[0].message.content）", "detail": str(data)[:300]}

    try:
        raw = _extract_json(content)
    except Exception as e:
        return {"ok": False, "reason": "LLM 回复不是合法 JSON：%s" % e, "detail": str(content)[:400]}

    try:
        sp, warns = spec_mod.validate(raw)
    except spec_mod.SpecError as e:
        return {"ok": False, "reason": "设计单校验不通过（未进入建模）", "errors": e.errors, "raw": raw}

    return {"ok": True, "spec": sp, "warnings": warns, "raw": raw, "model": model, "endpoint": base_url}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default=None)
    ap.add_argument("--file", default=None)
    ap.add_argument("--out", default="pipeline/specs/draft.json")
    a = ap.parse_args()
    text = a.text or (open(a.file, "r", encoding="utf-8").read() if a.file else "")
    if not text.strip():
        print("需要 --text 或 --file")
        return
    r = draft(text)
    if not r["ok"]:
        print(json.dumps({k: v for k, v in r.items() if k != "raw"}, ensure_ascii=False, indent=1))
        return
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(r["spec"], f, ensure_ascii=False, indent=1)
    print("OK -> %s" % a.out)
    print("warnings:", r["warnings"])


if __name__ == "__main__":
    main()
