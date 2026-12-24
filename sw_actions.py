# -*- coding: utf-8 -*-
"""L3 白名单动作：只执行低风险、可由人撤销的写操作。

原则：
- 不在白名单里的动作一律拒绝（例如改尺寸、改特征参数、删配合：只提示，不代做）。
- 每次执行都由面板先弹确认框，并由 server.py 记审计日志。
- 出问题用「撤销」按钮 = EditUndo2(1)。
- 注意（SW 2023 实测）：重命名特征不进入 SolidWorks 撤销栈，EditUndo2 不能把它改回来。

写前影子备份 / 写后回读校验（借鉴 governed write tools 的做法，本地化为只读采集）：
- 写前：用 sw_state.collect_state 只读采集一份「影子快照」（文档身份、草图状态、特征名清单）。
- 写后：再只读采集一次，按动作类型回读比对：
    rename_feature  → 旧名应消失、新名应恰好 1 个、特征数不变；不符则自动改回原名并如实报错
    sketch_relation → 草图仍在编辑 + 文档由未修改变已修改 / 草图约束状态变化；无变化只标 uncertain，不冒充成功
    undo            → 特征清单 / 草图状态 / 修改标志应有变化；无变化标 uncertain
- 每次真实执行都落盘 logs/shadow/<shadow_id>.json（写前+写后+校验结论），并给出失败回滚指引。
"""
import datetime
import json
import os
import re

from sw_conn import typed
from sw_state import collect_state

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SHADOW_DIR = os.path.join(ROOT, "logs", "shadow")

RELATION_CODES = {
    "horizontal": "sgHORIZONTAL2D",
    "vertical": "sgVERTICAL2D",
    "equal": "sgEQUAL",
    "symmetric": "sgSYMMETRIC",
    "coincident": "sgCOINCIDENT",
    "perpendicular": "sgPERPENDICULAR",
    "parallel": "sgPARALLEL",
    "tangent": "sgTANGENT",
}

ALLOWED = {"sketch_relation", "rename_feature", "undo"}


def _v(obj, name, *args):
    x = getattr(obj, name)
    return x(*args) if callable(x) else x


# ---------- 影子快照（只读摘要） ----------

def summarize_state(state):
    """把 collect_state 的完整状态压成影子快照摘要，只保留校验需要的只读字段。"""
    state = state or {}
    doc = state.get("doc") or {}
    sk = state.get("active_sketch")
    feats = state.get("features") or []
    names = [f.get("name") for f in feats if isinstance(f, dict) and f.get("name") is not None]
    return {
        "doc": {
            "name": doc.get("name", ""), "path": doc.get("path", ""),
            "type": doc.get("type", ""), "modified": bool(doc.get("modified")),
        },
        "active_sketch": ({
            "name": sk.get("name"), "status": sk.get("status"), "status_raw": sk.get("status_raw"),
        } if isinstance(sk, dict) else None),
        "selection_count": int((state.get("selection") or {}).get("count") or 0),
        "selection_kinds": list((state.get("selection") or {}).get("kinds") or []),
        "active_command": state.get("active_command") or None,
        "feature_count": len(names),
        "feature_names": names,
        "module": state.get("module") or "",
    }


def _same_doc(before, after):
    return (before.get("doc") or {}).get("name") == (after.get("doc") or {}).get("name")


def verify_readback(typ, action, before, after):
    """按动作类型回读校验：返回 {status, detail, evidence}。

    status：
      verified  — 写了且回读证据与意图一致
      uncertain — 执行没报错，但只读证据不足，不能判定生效（不冒充成功）
      mismatch  — 回读与意图不符
    """
    b, a = before or {}, after or {}
    b_names = list(b.get("feature_names") or [])
    a_names = list(a.get("feature_names") or [])
    evidence = {
        "doc_before": (b.get("doc") or {}).get("name"), "doc_after": (a.get("doc") or {}).get("name"),
        "features_before": len(b_names), "features_after": len(a_names),
        "sketch_before": (b.get("active_sketch") or {}).get("status") if b.get("active_sketch") else None,
        "sketch_after": (a.get("active_sketch") or {}).get("status") if a.get("active_sketch") else None,
        "modified_before": (b.get("doc") or {}).get("modified"),
        "modified_after": (a.get("doc") or {}).get("modified"),
    }

    if typ == "rename_feature":
        old = action.get("name")
        new = (action.get("new_name") or "").strip()
        old_gone = old not in a_names
        new_cnt = a_names.count(new)
        same_cnt = len(a_names) == len(b_names)
        same_doc = _same_doc(b, a)
        evidence.update({"old_still_exists": not old_gone, "new_name_count": new_cnt})
        if same_doc and old_gone and new_cnt == 1 and same_cnt:
            return {"status": "verified",
                    "detail": "回读确认：「%s」已消失、「%s」恰好 1 个、特征数 %d 不变" % (old, new, len(a_names)),
                    "evidence": evidence}
        bad = []
        if not same_doc:
            bad.append("活动文档变了")
        if not old_gone:
            bad.append("旧名「%s」仍存在" % old)
        if new_cnt != 1:
            bad.append("新名「%s」出现 %d 次" % (new, new_cnt))
        if not same_cnt:
            bad.append("特征数 %d→%d" % (len(b_names), len(a_names)))
        return {"status": "mismatch", "detail": "回读不符：" + "；".join(bad), "evidence": evidence}

    if typ == "sketch_relation":
        sk_after = a.get("active_sketch")
        evidence["selection_before"] = b.get("selection_count")
        if not _same_doc(b, a) or sk_after is None:
            return {"status": "mismatch",
                    "detail": "回读不符：执行后已不在原草图中或文档已切换", "evidence": evidence}
        mod_changed = (b.get("doc") or {}).get("modified") is False and (a.get("doc") or {}).get("modified") is True
        status_changed = evidence["sketch_before"] != evidence["sketch_after"]
        if mod_changed or status_changed:
            why = []
            if mod_changed:
                why.append("文档由未修改变已修改")
            if status_changed:
                why.append("草图状态 %s→%s" % (evidence["sketch_before"], evidence["sketch_after"]))
            return {"status": "verified",
                    "detail": "回读确认：草图仍在编辑，" + "、".join(why), "evidence": evidence}
        return {"status": "uncertain",
                "detail": "回读证据不足：草图仍在编辑，但修改标志与约束状态均无变化（可能未选中可约束实体，或文档此前已是已修改状态）；请肉眼确认关系是否出现",
                "evidence": evidence}

    if typ == "undo":
        changed = []
        if b_names != a_names:
            changed.append("特征清单变化")
        if evidence["sketch_before"] != evidence["sketch_after"]:
            changed.append("草图状态变化")
        if evidence["modified_before"] != evidence["modified_after"]:
            changed.append("修改标志变化")
        if changed:
            return {"status": "verified", "detail": "回读确认：" + "、".join(changed), "evidence": evidence}
        return {"status": "uncertain",
                "detail": "回读未见变化：可能已无可撤销步骤（重命名不进撤销栈，撤销改不回来）",
                "evidence": evidence}

    return {"status": "uncertain", "detail": "未知动作类型，无法回读校验", "evidence": evidence}


def rollback_guide(typ, action, shadow_id=""):
    """失败/误操作回滚指引（如实说明哪些撤销栈能救、哪些不能）。"""
    old = (action or {}).get("name") or ""
    new = ((action or {}).get("new_name") or "").strip()
    if typ == "rename_feature":
        return ("重命名不进 SolidWorks 撤销栈（Ctrl+Z 无效）。改回办法：① 再次采纳重命名把「%s」改回「%s」；"
                "② 或特征树选中该特征按 F2 手工改回「%s」；③ 写前原貌见影子备份 logs/shadow/%s.json"
                % (new, old, old, shadow_id or "<shadow_id>"))
    if typ == "sketch_relation":
        return ("回滚：点「撤销上一步」/ Ctrl+Z；若撤销无效，草图工具栏打开「显示/删除几何关系」删除刚加的关系；"
                "写前原貌见 logs/shadow/%s.json" % (shadow_id or "<shadow_id>"))
    if typ == "undo":
        return ("回滚：已撤销的步骤请用 Ctrl+Y 重做（EditUndo2 不能反向重做）；"
                "写前原貌见 logs/shadow/%s.json，可对照手工恢复" % (shadow_id or "<shadow_id>"))
    return ""


# ---------- 执行 ----------

def _precheck(typ, action, before):
    """写前只读预检：不满足条件直接拒绝，避免空写/冲突写。"""
    if typ == "sketch_relation":
        ac = before.get("active_command") or {}
        if ac:
            nm = ac.get("pmp") or ac.get("title") or ("命令ID %s" % ac.get("cmd_id"))
            return ("当前有属性页/命令正在进行（%s）：先点 ✓ 确认或 ✕ 取消命令，再采纳几何关系"
                    "（命令里的临时选区不能当草图实体加关系）" % nm)
        if before.get("active_sketch") is None:
            return "当前不在草图中，先进入草图并选中要约束的实体"
        if int(before.get("selection_count") or 0) <= 0:
            return "当前没有选中对象：先在草图里选中要加关系的点/线，再采纳"
        kinds = before.get("selection_kinds") or []
        code = action.get("code")
        if kinds:
            segs = [k for k in kinds if k in ("line", "arc", "sketch_segment")]
            if code in ("sgHORIZONTAL2D", "sgVERTICAL2D") and "line" not in kinds:
                return "选中的不是直线（%s）：水平/竖直关系只能加在直线上，先重选线段再采纳" % "、".join(kinds)
            if code in ("sgEQUAL", "sgPERPENDICULAR", "sgPARALLEL", "sgTANGENT") and len(segs) < 2:
                return "这个关系至少要选中 2 条线段/圆弧（当前选中：%s）" % "、".join(kinds)
            if code == "sgSYMMETRIC" and not ("line" in kinds and len(kinds) >= 3):
                return "对称关系需要 2 个对称对象 + 1 条中心线（当前选中：%s）" % "、".join(kinds)
    if typ == "rename_feature":
        old = action.get("name")
        new = (action.get("new_name") or "").strip()
        names = before.get("feature_names") or []
        if old == new:
            return "新旧名称相同，无需重命名"
        if old not in names:
            return "没找到特征：%s" % old
        if new in names:
            return "目标名称已存在：%s（重命名会冲突，已拒绝执行）" % new
    return None


def _execute(sw, typ, action):
    doc_raw = getattr(sw, "ActiveDoc", None)
    if doc_raw is None:
        return False, "没有打开的文档，先在 SolidWorks 里新建或打开一个"
    doc = typed("IModelDoc2", doc_raw)
    try:
        if typ == "undo":
            doc.EditUndo2(1)
            return True, "已撤销上一步"

        if typ == "sketch_relation":
            code = action.get("code")
            if doc.GetActiveSketch2() is None:
                return False, "当前不在草图中，先进入草图并选中要约束的实体"
            try:
                ext = typed("IModelDocExtension", doc.Extension)
                pmp = ext.GetActivePropertyManagerPage() or ""
            except Exception:
                pmp = ""
            if pmp:
                return False, "当前属性页「%s」进行中：先点 ✓ 确认或 ✕ 取消命令，再加几何关系" % pmp
            doc.SketchAddConstraints(code)
            return True, "已添加几何关系 %s（可点撤销）" % code

        if typ == "rename_feature":
            old = action.get("name")
            new = (action.get("new_name") or "").strip()
            feat = doc.FirstFeature()
            while feat is not None:
                ft = typed("IFeature", feat)
                if _v(ft, "Name") == old:
                    ft.Name = new
                    return True, "已重命名：%s → %s" % (old, new)
                feat = _v(ft, "GetNextFeature")
            return False, "没找到特征：%s" % old
    except Exception as e:
        return False, "执行失败：%s" % e
    return False, "未处理的动作：%s" % typ


def _rollback_rename(sw, action):
    """改名回读不符时自动改回原名，并再次回读确认。"""
    old = action.get("name")
    new = (action.get("new_name") or "").strip()
    try:
        doc_raw = getattr(sw, "ActiveDoc", None)
        if doc_raw is None:
            return {"attempted": True, "ok": False, "detail": "没有活动文档"}
        doc = typed("IModelDoc2", doc_raw)
        feat = doc.FirstFeature()
        while feat is not None:
            ft = typed("IFeature", feat)
            if _v(ft, "Name") == new:
                ft.Name = old
                st = summarize_state(collect_state(sw, mock=False))
                ok = (old in st["feature_names"]) and (new not in st["feature_names"])
                return {"attempted": True, "ok": ok,
                        "detail": "已改回「%s」并回读确认" % old if ok else "已尝试改回「%s」，但回读仍未见旧名" % old}
            feat = _v(ft, "GetNextFeature")
        return {"attempted": True, "ok": False, "detail": "未找到新名「%s」，无法自动改回" % new}
    except Exception as e:
        return {"attempted": True, "ok": False, "detail": "自动改回异常：%s" % e}


def _shadow_dir(shadow_dir=None):
    return shadow_dir or os.environ.get("SW_SHADOW_DIR") or DEFAULT_SHADOW_DIR


def _new_shadow_id(typ):
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", str(typ or "action"))
    return "%s_%s" % (ts, safe)


def _write_shadow(dirpath, shadow_id, record):
    try:
        os.makedirs(dirpath, exist_ok=True)
        path = os.path.join(dirpath, shadow_id + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        return path
    except Exception:
        return None


# ---------- mock 影子推演（单测用，不连 SolidWorks） ----------

def _mock_before(action):
    typ = action.get("type")
    names = ["前视基准面", "上视基准面", "右视基准面", "原点", "草图1", "凸台-拉伸1"]
    return {
        "doc": {"name": "mock_part.SLDPRT", "path": "", "type": "part", "modified": False},
        "active_sketch": ({"name": "草图1", "status": "under", "status_raw": 2} if typ == "sketch_relation" else None),
        "selection_count": 1 if typ == "sketch_relation" else 0,
        "feature_count": len(names), "feature_names": names,
    }


def _mock_after(action, before):
    typ = action.get("type")
    after = json.loads(json.dumps(before, ensure_ascii=False))
    if typ == "rename_feature":
        old, new = action.get("name"), (action.get("new_name") or "").strip()
        after["feature_names"] = [new if n == old else n for n in after["feature_names"]]
        after["doc"]["modified"] = True
    elif typ == "sketch_relation":
        after["doc"]["modified"] = True
        after["active_sketch"]["status"] = "fully"
        after["active_sketch"]["status_raw"] = 3
    elif typ == "undo":
        after["doc"]["modified"] = False
        after["feature_names"] = after["feature_names"][:-1]
        after["feature_count"] = len(after["feature_names"])
    return after


def apply_action(sw, action, mock=False, shadow_dir=None):
    if not isinstance(action, dict):
        return {"ok": False, "msg": "动作格式不对"}
    typ = action.get("type")
    if typ not in ALLOWED:
        return {"ok": False, "msg": "不在白名单：%s（高风险动作只提示，不代做）" % typ}

    # 参数校验放在 mock 之前：mock 单测也要能测出非法参数
    if typ == "sketch_relation":
        code = action.get("code")
        if code not in RELATION_CODES.values():
            return {"ok": False, "msg": "不支持的几何关系：%s" % code}
    if typ == "rename_feature":
        old = action.get("name")
        new = (action.get("new_name") or "").strip()
        if not old or not new:
            return {"ok": False, "msg": "缺少 name / new_name"}

    shadow_id = _new_shadow_id(typ)
    now = datetime.datetime.now().isoformat(timespec="seconds")

    if mock:
        before = _mock_before(action)
        after = _mock_after(action, before)
        verify = verify_readback(typ, action, before, after)
        rec = {"shadow_id": shadow_id, "time": now, "mock": True, "action": action,
               "before": before, "execute": {"ok": True, "msg": "[mock] 已模拟执行：%s" % typ},
               "after": after, "verify": verify, "rollback": rollback_guide(typ, action, shadow_id)}
        if shadow_dir:
            _write_shadow(shadow_dir, shadow_id, rec)
        return {"ok": True, "msg": "[mock] 已模拟执行：%s（回读校验 %s）" % (typ, verify["status"]),
                "shadow_id": shadow_id if shadow_dir else None, "verify": verify,
                "rollback": rec["rollback"]}

    if sw is None:
        return {"ok": False, "msg": "未连接 SolidWorks"}

    # 1) 写前：只读采集影子快照
    try:
        before = summarize_state(collect_state(sw, mock=False))
    except Exception as e:
        return {"ok": False, "msg": "写前影子快照采集失败：%s（未执行任何写操作）" % e}
    guide = rollback_guide(typ, action, shadow_id)
    if not (before.get("doc") or {}).get("name"):
        return {"ok": False, "msg": "没有打开的文档，先在 SolidWorks 里新建或打开一个"}

    # 2) 写前只读预检：不满足条件不写
    err = _precheck(typ, action, before)
    if err:
        return {"ok": False, "msg": err,
                "verify": {"status": "skipped_precheck", "detail": err, "evidence": before},
                "rollback": "", "shadow_id": None}

    # 3) 执行写操作
    ok, msg = _execute(sw, typ, action)

    # 4) 写后：只读回读 + 校验
    rollback_info = None
    try:
        after = summarize_state(collect_state(sw, mock=False))
        verify = verify_readback(typ, action, before, after)
    except Exception as e:
        after = None
        verify = {"status": "uncertain", "detail": "写后回读失败：%s" % e, "evidence": {}}

    if ok and verify["status"] == "mismatch" and typ == "rename_feature":
        rollback_info = _rollback_rename(sw, action)
        if rollback_info.get("ok"):
            ok = False
            verify["status"] = "mismatch_rolled_back"
            msg = "写后校验未通过（%s）；已自动改回原名「%s」并回读确认，文档已恢复" % (
                verify["detail"], action.get("name"))
        else:
            ok = False
            verify["status"] = "mismatch_rollback_failed"
            msg = "写后校验未通过（%s）；自动改回原名失败（%s），请按回滚指引手工处理" % (
                verify["detail"], rollback_info.get("detail"))

    # 5) 落盘影子备份（写前 + 写后 + 校验结论）
    rec = {"shadow_id": shadow_id, "time": now, "mock": False, "action": action,
           "before": before, "execute": {"ok": ok, "msg": msg}, "after": after,
           "verify": verify, "rollback_result": rollback_info, "rollback": guide}
    path = _write_shadow(_shadow_dir(shadow_dir), shadow_id, rec)

    res = {"ok": ok, "msg": msg, "shadow_id": shadow_id, "shadow_path": path,
           "verify": verify, "rollback": guide}
    if rollback_info is not None:
        res["rollback_result"] = rollback_info
    return res
