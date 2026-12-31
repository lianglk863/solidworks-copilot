# -*- coding: utf-8 -*-
"""单源版本一致性检查（RELEASE.md 发布门禁）。

    python tools/version_check.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()


def check():
    v = _read("VERSION").strip()
    found = {"VERSION": v}
    m = re.search(r'^version\s*=\s*"([^"]+)"', _read("pyproject.toml"), re.M)
    found["pyproject.toml"] = m.group(1) if m else None
    m = re.search(r'^version:\s*([^\s]+)', _read("capabilities.yaml"), re.M)
    found["capabilities.yaml"] = m.group(1).strip().strip("'\"") if m else None
    try:
        found["capabilities.json"] = json.loads(_read("capabilities.json")).get("version")
    except Exception as e:
        found["capabilities.json"] = "ERR:%r" % (e,)
    m = re.search(r'SERVER_VERSION\s*=\s*"([^"]+)"', _read(os.path.join("pipeline", "agent_mcp.py")))
    found["pipeline/agent_mcp.py"] = m.group(1) if m else None
    m = re.search(r'"version"\s*:\s*"([^"]+)"', _read(os.path.join("pipeline", "gated_pipeline.py")))
    found["pipeline/gated_pipeline.py"] = m.group(1) if m else None
    # 镜像同步
    try:
        import yaml
        y = yaml.safe_load(_read("capabilities.yaml"))
        j = json.loads(_read("capabilities.json"))
        mirror = (y == j)
    except Exception as e:
        mirror = False
        found["_mirror_error"] = repr(e)
    bad = {k: x for k, x in found.items() if x != v}
    return {"ok": (not bad) and mirror, "version": v, "sources": found,
            "capabilities_mirror_synced": mirror, "mismatches": bad}


if __name__ == "__main__":
    r = check()
    print(("VERSION OK: %s | mirror synced=%s" % (r["version"], r["capabilities_mirror_synced"]))
          if r["ok"] else ("VERSION MISMATCH: %s" % json.dumps(r, ensure_ascii=False)))
    raise SystemExit(0 if r["ok"] else 1)
