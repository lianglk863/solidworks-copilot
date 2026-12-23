# -*- coding: utf-8 -*-
"""三级权限模式 + 禁止自授权：把写操作门禁显式化、可核验。

思路来源：tan000tan/dsh-solidworks 的 read-only / standard / full 三级权限 +
    SELF_APPROVAL_PROHIBITED（AI 不能给自己授权、模式由人显式切换）。
本地化原则：
- 默认 read-only：只发布只读分析，白名单写动作全部不下发；
- standard：放开 L3 白名单 3 类低风险动作（仍需 confirm=true + 人工确认）；
- full：在 standard 基础上允许连续白名单动作，但仍受 confirm 门禁与白名单限制；
- 任何模式下，白名单外动作（改尺寸/改特征参数/删配合等）永远拒绝，只提示不代做；
- 禁止自授权：模式只能由人通过环境变量或本地配置切换，服务端写死不接受「请求体里带 mode 自行提权」，
  也不提供任何让 AI 给自己提权的端点。
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(ROOT, "rules", "permission.json")

MODES = ("read-only", "standard", "full")
DEFAULT_MODE = "read-only"
SELF_APPROVAL_PROHIBITED = True

# 白名单动作（与 sw_actions.ALLOWED 一致）；三级权限下可放开的集合
WHITELIST = ("sketch_relation", "rename_feature", "undo")
MODE_ALLOWED = {
    "read-only": set(),
    "standard": set(WHITELIST),
    "full": set(WHITELIST),
}


def get_mode():
    """模式来源优先级：环境变量 SW_PERMISSION_MODE > 本地 permission.json > 默认只读。"""
    env = os.environ.get("SW_PERMISSION_MODE")
    if env in MODES:
        return env
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            m = json.load(f).get("mode")
        if m in MODES:
            return m
    except Exception:
        pass
    return DEFAULT_MODE


def set_mode(mode, actor="human"):
    """仅供人显式切换模式（供运维脚本/配置使用）；服务端 API 不暴露此能力给 AI。"""
    if mode not in MODES:
        return {"ok": False, "msg": "非法模式：%s（可选 %s）" % (mode, "/".join(MODES))}
    if actor != "human":
        return {"ok": False, "msg": "SELF_APPROVAL_PROHIBITED：模式只能由人切换，AI 不得自授权"}
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump({"mode": mode, "changed_by": actor}, f, ensure_ascii=False, indent=2)
    return {"ok": True, "mode": mode}


def gate(action_type, confirm, mode=None, body=None):
    """写动作前置门禁：返回 (ok, msg, mode)。不执行动作，只判定是否放行。"""
    mode = mode or get_mode()
    body = body or {}
    # 禁止自授权：请求体夹带提权字段一律拒绝并明确告知
    if body.get("mode") or body.get("permission_mode") or body.get("elevate"):
        return False, "SELF_APPROVAL_PROHIBITED：禁止在请求中自行切换/提升权限模式", mode
    if mode not in MODES:
        return False, "权限模式配置异常：%s" % mode, mode
    if action_type not in WHITELIST:
        return False, "不在白名单：%s（高风险动作只提示，不代做）" % action_type, mode
    if action_type not in MODE_ALLOWED[mode]:
        return False, "当前权限模式 %s 不发布写动作；需由人切到 standard/full 后再采纳" % mode, mode
    if confirm is not True:
        return False, "必须由人确认（confirm=true）才执行", mode
    return True, "放行", mode


def describe():
    mode = get_mode()
    return {
        "mode": mode, "modes": list(MODES), "default": DEFAULT_MODE,
        "self_approval_prohibited": SELF_APPROVAL_PROHIBITED,
        "whitelist": list(WHITELIST),
        "allowed_in_mode": sorted(MODE_ALLOWED[mode]),
        "note": "模式由人通过 SW_PERMISSION_MODE 环境变量或 python permissions.py --set 切换；API 不接受提权请求。",
    }


if __name__ == "__main__":
    import sys
    if "--set" in sys.argv:
        i = sys.argv.index("--set")
        print(json.dumps(set_mode(sys.argv[i + 1], actor="human"), ensure_ascii=False))
    else:
        print(json.dumps(describe(), ensure_ascii=False, indent=2))
