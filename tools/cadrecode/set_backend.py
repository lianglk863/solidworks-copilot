# -*- coding: utf-8 -*-
"""把 C 路线推理服务地址写入 config/neural_backends.json（写前备份，原子替换）。

用法：python tools/cadrecode/set_backend.py --endpoint https://xxx.trycloudflare.com/infer
      [--model cad_recode] [--config config/neural_backends.json] [--timeout 180]
      [--disable]
"""
import argparse
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def configure(config_path, endpoint, model="cad_recode", timeout_s=180, enabled=True,
              backend_kind="http_cadquery_v1.5"):
    config_path = os.path.abspath(config_path)
    backup = None
    data = {"backends": []}
    if os.path.isfile(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        os.makedirs(os.path.join(os.path.dirname(config_path), "backups"), exist_ok=True)
        backup = os.path.join(os.path.dirname(config_path), "backups",
                              "neural_backends_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
        shutil.copy2(config_path, backup)
    prev = [x for x in (data.get("backends") or []) if x.get("model") == model]
    if not endpoint and prev:
        endpoint = prev[0].get("endpoint", "")
    items = [x for x in (data.get("backends") or []) if x.get("model") != model]
    items.append({"model": model, "endpoint": endpoint, "enabled": bool(enabled),
                  "allow_upstream": True, "backend_kind": backend_kind,
                  "timeout_s": int(timeout_s),
                  "note": "C 路线 CAD-Recode GPU 推理服务（返回 cadquery_code，本机 AST 白名单翻译）"})
    data["backends"] = items
    tmp = config_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config_path)
    return {"ok": True, "config": config_path, "backup": backup,
            "backends": [{"model": x["model"], "endpoint": x["endpoint"],
                          "enabled": x.get("enabled", True)} for x in items]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", required=False, default="")
    ap.add_argument("--model", default="cad_recode")
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "neural_backends.json"))
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--disable", action="store_true")
    a = ap.parse_args()
    if not a.endpoint and not a.disable:
        raise SystemExit("需要 --endpoint，或使用 --disable 停用该后端")
    out = configure(a.config, a.endpoint, a.model, a.timeout, not a.disable)
    print(json.dumps(out, ensure_ascii=False, indent=2))
