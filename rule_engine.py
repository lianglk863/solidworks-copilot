# -*- coding: utf-8 -*-
"""本地规则引擎：state → 建议卡（6 栏 + 可采纳动作）。

不依赖大模型，离线可用；每条卡引用 sop_rules.json 里的规则编号。
T2 补全：欠定义草图细分、孔向导 GB 推荐（带标准出处）、装配自由度/干涉、
L1 十条报错速查接入。卡片字段结构（stage/rule/rule_title/rows/actions/ask）保持兼容；
新增字段 refs / subcase 为附加项，面板可忽略。
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))


def _rules_doc():
    try:
        with open(os.path.join(ROOT, "rules", "sop_rules.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _rules():
    return _rules_doc().get("rules", {})


def _card(stage, rule, rows, actions=None, ask="", refs=None, subcase=None):
    c = {
        "stage": stage,
        "rule": rule,
        "rule_title": _rules().get(rule, {}).get("title", ""),
        "rows": rows,
        "actions": actions or [],
        "ask": ask,
    }
    if refs:
        c["refs"] = refs
    if subcase:
        c["subcase"] = subcase
    return c


def _row(label, text):
    return {"label": label, "text": text}


_KIND_CN = {"line": "直线", "arc": "圆弧", "sketch_segment": "草图线段",
            "sketch_point": "草图点", "origin": "原点", "sketch": "草图"}


def _kind_cn(kinds):
    cnt = {}
    for k in kinds or []:
        name = _KIND_CN.get(k, k)
        cnt[name] = cnt.get(name, 0) + 1
    return "、".join("%s×%d" % (k, v) for k, v in cnt.items()) or "未知类型"


def _active_cmd_text(ac):
    ac = ac or {}
    parts = []
    for k in ("pmp", "title"):
        v = ac.get(k)
        v = v.strip() if isinstance(v, str) else v
        if v:
            parts.append(str(v))
    if not parts:
        cid = ac.get("cmd_id")
        parts.append("命令 ID %s" % cid if cid not in (None, -3, 0) else "进行中")
    out = []
    for p in parts:
        if p not in out:
            out.append(p)
    return " / ".join(out)


# ---------- T2 公共数据接口 ----------

def gb_hole_recommend(spec=None):
    """返回 GB 孔推荐（含标准出处）；spec 如 M6 / M8 / M10，缺省给常用表摘要。"""
    gb = _rules_doc().get("gb_hole_recommend") or {}
    common = gb.get("common") or {}
    stds = gb.get("standards") or {}
    spacing = gb.get("spacing") or {}
    if spec and spec.upper() in common:
        k = spec.upper()
        d = common[k]
        return {
            "spec": k,
            "tap_drill_mm": d.get("tap_drill_mm"),
            "clearance_mm": d.get("clearance_mm"),
            "countersink_mm": d.get("countersink_mm"),
            "source": d.get("source", ""),
            "spacing": spacing,
            "note": gb.get("note", ""),
        }
    return {
        "specs": sorted(common.keys()),
        "common": common,
        "standards": stds,
        "spacing": spacing,
        "note": gb.get("note", ""),
    }


def list_error_topics():
    """返回 L1 §6 十条报错速查目录，供面板下拉/检索。"""
    return [dict(e) for e in (_rules_doc().get("error_quick") or [])]


def error_card(query):
    """按报错编号（E-01）、关键词或症状片段匹配，返回标准 6 栏建议卡；未命中返回 None。"""
    q = (query or "").strip()
    if not q:
        return None
    q_up = q.upper()
    entries = _rules_doc().get("error_quick") or []
    hit = None
    # 1) 精确编号
    for e in entries:
        if e.get("id", "").upper() == q_up:
            hit = e
            break
    # 2) 精确关键词（避免「过定义」抢先命中「装配过定义」）
    if hit is None:
        for e in entries:
            if (e.get("keyword") or "") == q:
                hit = e
                break
    # 3) 最长关键词包含于查询（更具体的词优先）
    if hit is None:
        cands = [e for e in entries if (e.get("keyword") or "") and (e["keyword"] in q or q in e["keyword"])]
        if cands:
            hit = max(cands, key=lambda e: len(e.get("keyword") or ""))
    # 4) 查询片段命中症状
    if hit is None and len(q) >= 2:
        for e in entries:
            if q in (e.get("symptom") or ""):
                hit = e
                break
    if hit is None:
        return None
    rule = hit.get("rule", "S-03")
    return _card("报错速查", rule, [
        _row("当前状态", "%s · 报错「%s」" % (hit["id"], hit["symptom"])),
        _row("老手判断", "大概率原因：%s（见 L1 §6 / %s）" % (hit["cause"], rule)),
        _row("下一步", hit["fix"]),
        _row("一个坑", "先按这一条改一处，别同时改尺寸、关系和配合；改完重建一次"),
        _row("验收", "红/黄标记消失，状态栏恢复正常；仍报错就截「什么错」对话框再查"),
    ], refs=[{"source": "L1 §6 常见报错速查", "id": hit["id"]}],
       subcase="error_quick")


def make_card(state, error=None):
    # 报错速查优先：传 error 时直接出对应建议卡，复用同一卡片结构
    if error:
        ec = error_card(error)
        if ec is not None:
            return ec

    doc = state.get("doc")
    if not doc:
        return _card("准备", "S-00", [
            _row("当前状态", "还没有打开任何文档"),
            _row("老手判断", "先有画布再谈步骤（S-00）"),
            _row("下一步", "Ctrl+N 新建零件，或 Ctrl+O 打开已有文件"),
            _row("一个坑", "新建后先确认右下角单位是 mm，再画第一笔"),
            _row("验收", "特征树出现 前视/上视/右视 三个基准面"),
        ])

    name = doc.get("name") or "未命名"
    dtype = doc.get("type")
    sk = state.get("active_sketch")
    nsel = int((state.get("selection") or {}).get("count") or 0)

    # ---------- 属性页/命令进行中优先（只读，不出采纳按钮） ----------
    # V2.1.2：绘制圆角等属性页打开时，SelectionManager 里的 4 个对象是命令收集的角点/预览，
    # 不是草图里选来加关系的线段；此时给「加水平/竖直」建议是错的。
    ac = state.get("active_command")
    if ac:
        label = _active_cmd_text(ac)
        low = label.lower()
        if any(k in low for k in ("圆角", "fillet", "倒角", "chamfer")):
            word = "圆角" if ("圆角" in low or "fillet" in low) else "倒角"
            cnt_txt = ("属性页列表里 %d 项" % nsel) if nsel else "属性页已打开"
            return _card("草图" if sk else "特征", "S-07", [
                _row("当前状态", "SolidWorks 属性页「%s」进行中（%s）：这些是待确认的%s对象，不是草图上选来加关系的线段" % (label, cnt_txt, word)),
                _row("老手判断", "命令还没确认：此刻采纳「水平/竖直/等长/对称」关系，作用的是命令里的%s角点/预览，不是直线——要么无效、要么把草图弄乱（S-07）" % word),
                _row("下一步", "① 核对半径 → ② 勾选「标注每个%s的尺寸」→ ③ 点属性页左上角 ✓ 确认 → ④ 再看面板按草图状态给的下一步" % word),
                _row("一个坑", "不勾「标注每个%s的尺寸」：%s圆弧没有半径尺寸约束，确认后草图仍欠定义；「保持拐角处约束条件」保持勾选，圆弧与两边自动相切" % (word, word)),
                _row("验收", "属性页关闭；草图里出现%s圆弧并带 R 尺寸；还蓝就按下一张卡补定位/半径" % word),
            ], actions=[],
               ask="只是预览、还没确认：点属性页左上角 ✕（或按 Esc）取消，面板会回到圆角前的建议",
               subcase="fillet_command_active")
        return _card("草图" if sk else "特征", "S-07", [
            _row("当前状态", "SolidWorks 正有属性页/命令进行中：%s（面板只读，不改你正在进行的操作）" % label),
            _row("老手判断", "命令没结束前，当前选中对象属于这个命令，不能当草图实体来加几何关系（S-07）"),
            _row("下一步", "先把当前属性页点 ✓ 确认或 ✕ 取消；回到普通草图/零件状态后再看面板的新建议"),
            _row("一个坑", "命令进行中采纳按钮已收起：面板读到的是命令的临时选区，照旧建议加关系会加错对象"),
            _row("验收", "属性页关闭，图形区回到普通编辑状态，面板重新出现对应阶段的建议卡"),
        ], actions=[],
           ask="不确定当前在哪个命令里：看图形区左上角属性页标题，或截一张左侧属性页发我",
           subcase="command_active")

    # ---------- 草图优先 ----------
    if sk:
        st = sk.get("status")
        raw = sk.get("status_raw")
        sel_note = "；已选中 %d 个对象" % nsel if nsel else "；还没有选中对象"

        if st == "under":
            actions = []
            feats = state.get("features", [])
            ftypes = " ".join((f.get("type") or "").lower() for f in feats)
            has_solid = any(k in ftypes for k in ("extrusion", "revolution", "boss"))
            sk_name = sk.get("name", "") or ""
            geo = sk.get("geometry") or {}
            g_lines = int(geo.get("lines") or 0)
            g_arcs = int(geo.get("arcs") or 0)
            axis_ok = bool(geo.get("axis_aligned")) and g_lines > 0
            kinds = [str(k) for k in ((state.get("selection") or {}).get("kinds") or [])]

            # T2 欠定义细分：首特征贴原点 → 对称/中心线 → 补几何关系 → 先选实体
            # V2.1.2：带圆弧（圆角后）不再建议水平/竖直；有几何摘要时按事实写判断
            if not has_solid and nsel == 0 and g_arcs > 0:
                sub, rule = "under_has_arcs", "S-07"
                judgement = "有圆弧的欠定义草图：先补圆弧半径 R，再补相对原点的定位；圆弧靠相切 + 半径定形，不靠水平/竖直（S-07）"
                nxt = "①「智能尺寸」点圆弧标 R（刚做过圆角：回退到圆角属性页勾「标注每个圆角的尺寸」）→ ② 选圆弧圆心/端点 + 原点 加「重合」，或标定位尺寸 → ③ 还蓝的线再补关系"
                pit = "别对圆弧加水平/竖直/等长；也别给每段圆弧各标一堆位置尺寸，先保证半径一致"
                acc = "直线 + 圆弧全黑、状态栏「完全定义」"
            elif not has_solid and nsel == 0:
                sub, rule = "first_sketch_origin", "S-01"
                judgement = "第一张草图还没贴原点：先定唯一基准，别先堆尺寸（S-01 / S-03）"
                nxt = "把轮廓的一个角点或中心点与「原点」加重合；选中顶点 + 原点 → 点「重合」"
                pit = "原点不定位，草图会随拖动整体浮动，后面加尺寸也容易过定义"
                acc = "轮廓锚定在原点、不能再整体平移；再按 S-03 补其余几何关系"
                if axis_ok:
                    judgement = "轮廓方向已定（%d 条直线已水平/竖直），欠定义多半是缺相对原点的定位（S-01 / S-03）" % g_lines
                    nxt = "选中一个角点 + 原点 → 点左侧「重合」；或点「智能尺寸」标角点到原点的水平/竖直定位尺寸 → 变黑即完全定义"
                    pit = "别对已经水平/竖直的边再加水平/竖直关系（重复定义会过定义）；也别左右都堆尺寸"
                    acc = "线条全黑、状态栏「完全定义」"
            elif ("对称" in sk_name or "中心" in sk_name) and nsel >= 2:
                sub, rule = "symmetry", "S-02"
                judgement = "对称件草图：用中心线 + 对称关系，别左右各标一个尺寸（S-02）"
                nxt = "画一条过对称中心的构造线（中心线）→ 选左右两实体 + 中心线 → 点「对称」"
                actions = [
                    {"label": "加「对称」关系", "type": "sketch_relation", "code": "sgSYMMETRIC"},
                ]
                pit = "中心线必须是构造线，实线会变成轮廓多出一段；左右尺寸分开标改一边另一边不动"
                acc = "左右对称联动，线条全黑、状态栏「完全定义」"
            elif nsel >= 2:
                seg_kinds = [k for k in kinds if k in ("line", "arc", "sketch_segment")]
                if kinds and not seg_kinds:
                    # 选中的是点/原点等，不是线段或圆弧：水平/竖直/等长加不上
                    sub, rule = "select_entities", "S-03"
                    judgement = "选中的是 %s，不是线段/圆弧：水平·竖直·等长关系加不上（S-03）" % _kind_cn(kinds)
                    if nsel == 2 and all(k in ("sketch_point", "origin") for k in kinds):
                        actions = [{"label": "加「重合」关系", "type": "sketch_relation", "code": "sgCOINCIDENT"}]
                        nxt = "选的是 2 个点：若其中一个是原点/基准点，可直接采纳「重合」；想用水平/竖直/等长，先改选线段或圆弧"
                    else:
                        nxt = "想加水平/竖直/等长：先点选直线或圆弧（按住 Ctrl 多选）；想定位角点：选 角点 + 原点 加重合"
                    pit = "对点硬加水平/等长要么没反应、要么报错；一次只做一组关系"
                    acc = "状态往完全定义走（线条由蓝变黑），或状态栏明确提示还缺什么"
                else:
                    sub, rule = "add_relations", "S-03"
                    judgement = "大形可能对，缺定位。先补几何关系，不要先堆尺寸（S-03 / S-04）"
                    nxt = "看蓝色线段：与已有线 / 中心线 / 原点补 水平·竖直·对称·等长；选中 2 个实体后点左侧「添加几何关系」"
                    has_line = (not kinds) or ("line" in kinds) or ("sketch_segment" in kinds)
                    n_seg = len(seg_kinds) if kinds else nsel
                    if has_line and "arc" not in kinds:
                        actions.append({"label": "加「水平」关系", "type": "sketch_relation", "code": "sgHORIZONTAL2D"})
                        actions.append({"label": "加「竖直」关系", "type": "sketch_relation", "code": "sgVERTICAL2D"})
                    if n_seg >= 2:
                        actions.append({"label": "加「等长」关系", "type": "sketch_relation", "code": "sgEQUAL"})
                    if nsel >= 3 and (not kinds or (("line" in kinds) and "arc" not in kinds)):
                        actions.append({"label": "加「对称」关系", "type": "sketch_relation", "code": "sgSYMMETRIC"})
                    if kinds and "arc" in kinds:
                        if "line" not in kinds:
                            judgement = "选的是圆弧：圆弧靠相切 + 半径定形，别先堆水平/竖直；先标 R 或补相切（S-03 / S-07）"
                            nxt = "选 2 段圆弧 → 可加「等长」；要定半径用「智能尺寸」点圆弧标 R；要定位选圆心 + 原点 加重合"
                            pit = "别给每段圆弧各标一堆位置尺寸，先保证半径一致；圆弧不加水平/竖直"
                        else:
                            judgement = "选的是直线 + 圆弧：水平/竖直只对直线加，圆弧靠相切 + 半径定形（S-03 / S-07）"
                            nxt = "只点选要约束的直线再加水平/竖直；圆弧单独标 R，或与相邻直线补相切"
                            pit = "别把直线和圆弧混在一起加水平/竖直/等长；圆弧靠半径和相切定位"
                    else:
                        pit = "先标尺寸会把两侧锁成独立尺寸，改一个另一边不跟着变"
                    acc = "线条全黑、状态栏显示「完全定义」；还蓝就继续补"
            else:
                sub, rule = "select_entities", "S-03"
                if nsel == 1:
                    judgement = "只选中 1 个对象：加水平/竖直/等长还差 1 个（对称还要中心线）（S-03）"
                    nxt = "按住 Ctrl 再点选 1 条线段/圆弧；要定位角点就再选「原点」，看面板是否给出「重合」建议"
                    pit = "只选 1 个对象加关系会报错或无从下手；一次只处理一组关系"
                else:
                    judgement = "还没选中要约束的实体：先选出蓝色线段/端点，再决定补关系还是尺寸（S-03）"
                    nxt = "点选一条蓝色线段（按住 Ctrl 可多选）→ 再看本卡给出的「采纳」按钮"
                    pit = "不选实体就加关系会报错或无从下手；一次只处理一组关系"
                acc = "已选中 2 个及以上实体，面板出现可采纳的几何关系按钮"

            return _card("草图", rule, [
                _row("当前状态", "草图「%s」为蓝色（欠定义，raw=%s）%s" % (sk_name or "当前草图", raw, sel_note)),
                _row("老手判断", judgement),
                _row("下一步", nxt),
                _row("一个坑", pit),
                _row("验收", acc),
            ], actions=actions, ask="看不出哪条线还蓝：把绘图区放大截一张，并告诉我选中的实体类型",
               subcase=sub)

        if st == "over":
            return _card("草图", "S-04", [
                _row("当前状态", "草图处于过定义/报错状态（raw=%s）%s" % (raw, sel_note)),
                _row("老手判断", "有重复的尺寸或几何关系（红/黄标记）"),
                _row("下一步", "看红色标注 → 删掉多余的尺寸或关系，每种约束只留一组（S-04）"),
                _row("一个坑", "别整张重画：先删掉红色那一个，通常就恢复了"),
                _row("验收", "红色消失，状态栏回到「完全定义」或「欠定义」"),
            ])

        if st == "fully":
            return _card("草图", "F-02", [
                _row("当前状态", "草图「%s」线条全黑 = 完全定义" % sk.get("name", "当前草图")),
                _row("老手判断", "草图合格，可退出草图做特征（F-02）"),
                _row("下一步", "点右上「退出草图」→「特征」→「拉伸凸台/基体」→ 填深度和方向 → 确定"),
                _row("一个坑", "先确认单位是 mm；方向反了点反向箭头，别删了重画"),
                _row("验收", "特征树出现「凸台-拉伸1」，草图被吸收，图形区出现实体"),
            ])

        return _card("草图", "S-04", [
            _row("当前状态", "草图状态读不出来（raw=%s）" % raw),
            _row("老手判断", "状态未知，先不猜"),
            _row("下一步", "看 SolidWorks 底部状态栏：显示「完全定义」还是「欠定义」？"),
            _row("一个坑", "别在不清楚约束状态时直接拉伸/切除，容易改崩"),
            _row("验收", "状态栏文字明确后，再回到草图表"),
        ], ask="请把底部状态栏截进来")

    # ---------- 零件 ----------
    if dtype == "part":
        ftypes = " | ".join((f.get("type") or "").lower() for f in state.get("features", []))
        has_solid = any(k in ftypes for k in ("extrusion", "revolution", "boss"))
        has_hole = any(k in ftypes for k in ("holewizard", "hole wizard", "hole"))

        if not has_solid:
            return _card("特征", "F-02", [
                _row("当前状态", "%s · 零件，无激活草图；%d 个特征（目前只有基准面/草图）" % (name, len(state.get("features", [])))),
                _row("老手判断", "草图已画好 → 下一步做第一个实体特征"),
                _row("下一步", "在特征树选第一个草图 →「拉伸凸台/基体」→ 给定深度 → 确定"),
                _row("一个坑", "第一个特征用「拉伸凸台/基体」，别用切除；切除需要先有实体"),
                _row("验收", "树里多出「凸台-拉伸1」，图形区出现实体"),
            ])

        if not has_hole:
            # T2 孔向导 GB 推荐（带标准出处）
            spec = (state.get("hole_spec") or "M6").upper()
            rec = gb_hole_recommend(spec)
            gb_line = ""
            refs = []
            if "tap_drill_mm" in rec:
                gb_line = ("%s 常用推荐：攻丝底孔 Ø%g、中系列通孔 Ø%g、沉头孔 %s；"
                           "孔距 ≥ 1.5d、边距 ≥ 1.2d（%s）" % (
                               spec, rec["tap_drill_mm"], rec["clearance_mm"],
                               rec["countersink_mm"], rec["source"]))
                refs = [{"spec": spec, "source": rec["source"]},
                        {"spacing": rec.get("spacing", {})}]
            else:
                stds = rec.get("standards", {})
                gb_line = "常用 GB 标准：" + "、".join("%s（%s）" % (k, v) for k, v in list(stds.items())[:4])
                refs = [{"standards": stds}]
            refs.append({"note": rec.get("note", "")})
            return _card("孔", "H-01", [
                _row("当前状态", "%s · 零件已有实体特征，尚未见孔特征" % name),
                _row("老手判断", "按老手顺序下一步做孔：用异型孔向导（H-01），规格按 GB 选，不手改孔径（H-02）"),
                _row("下一步", "特征页点「异型孔向导」→ 标准 GB → 类型（沉头/螺纹/通孔）→ 选面定位 → 确定；" + gb_line),
                _row("一个坑", "别用「草图 + 拉伸切除」画标准孔，规格没法自动带、图纸也不好标"),
                _row("验收", "树里出现「孔1」，孔的规格和位置能在孔向导里再编辑"),
            ], refs=refs, subcase="hole_gb_recommend")

        return _card("特征", "F-01", [
            _row("当前状态", "%s · 零件已有实体 + 孔；共 %d 个特征" % (name, len(state.get("features", [])))),
            _row("老手判断", "进入收尾：圆角 → 倒角 → 阵列（F-01 / F-04）"),
            _row("下一步", "先做阵列单元内的圆角，再做阵列；全局边角圆角放最后"),
            _row("一个坑", "圆角报错先查薄壁和相邻面：先加小圆角试，再改大"),
            _row("验收", "特征顺序为 大形→孔→圆角→倒角→阵列，重命名清晰（F-03）"),
        ])

    # ---------- 装配 ----------
    if dtype == "assembly":
        feats = state.get("features", [])
        ncomp = sum(1 for f in feats if (f.get("type") or "").lower() in ("reference", "component", "assembly"))
        chk = state.get("assembly_check") or {}
        if ncomp <= 1 and not chk:
            return _card("装配", "A-01", [
                _row("当前状态", "%s · 装配体（%d 个条目）" % (name, len(feats))),
                _row("老手判断", "第一步先定基准：第一个零件必须固定 + 原点对齐（A-01）"),
                _row("下一步", "右键第一个零件 →「固定」；再插入下一个零件 → 加「同心」+「重合」"),
                _row("一个坑", "同一对圆柱面别重复加重合，会过定义变红/黄（A-03）"),
                _row("验收", "拖动零件只能绕配合允许的轴转；干涉检查没有红色"),
            ], subcase="assembly_first_fix")
        # T2 装配自由度 / 干涉分支
        interference = chk.get("interference")
        dof = chk.get("free_components")
        if interference:
            judge = "干涉检查发现 %s：先定位干涉零件，改配合/位置再复查（A-04）" % interference
            nxt = "评估 →「干涉检查」→ 看干涉体积与高亮面 → 调整冲突零件的配合或尺寸"
            sub = "assembly_interference"
        elif dof:
            judge = "仍有 %s 个自由度未约束：补配合，别重复加同一约束（A-02 / A-04）" % dof
            nxt = "拖动该零件看能往哪动 → 缺平移加「重合/距离」，缺转动加「同心/平行」"
            sub = "assembly_dof"
        else:
            judge = "已插入多个组件：按 重合→同心→距离/角度 顺序配合，最后查自由度与干涉（A-02 / A-04）"
            nxt = "逐个加配合后拖动每个零件验证剩余自由度；再「评估 → 干涉检查」确认无红色"
            sub = "assembly_mates_dof_interference"
        return _card("装配", "A-04", [
            _row("当前状态", "%s · 装配体（%d 个条目，其中约 %d 个组件）" % (name, len(feats), ncomp)),
            _row("老手判断", judge),
            _row("下一步", nxt),
            _row("一个坑", "同一对零件只用「同轴 + 重合」，重复加会过定义（A-03）；成组零件做子装配体（A-05）"),
            _row("验收", "拖动无意外自由度、干涉检查无红色；配合树无红/黄图标"),
        ], refs=[{"source": "L1 §5 A-02/A-03/A-04"}], subcase=sub)

    # ---------- 工程图 ----------
    if dtype == "drawing":
        gdt = _rules_doc().get("gdt_checks") or {}
        n_sym = len(gdt.get("symbols") or [])
        return _card("工程图", "D-01", [
            _row("当前状态", "%s · 工程图" % name),
            _row("老手判断", "先定主视图方向和投影法：国内默认第一角投影（D-01 / D-06）"),
            _row("下一步", "插入 → 工程视图 → 模型视图，选前视；内部结构用剖视，剖切面过孔/轴线（D-02）；"
                           "形位公差按 GB/T 1182 标全（D-07），基准按 A→B→C 建（D-08）"),
            _row("一个坑", "不要六面视图全摆；基准别压在尺寸线上；形位公差框格须含 符号｜公差值｜基准"),
            _row("验收", "视图 ≤ 3 个能表达形状；比例与图框一致（1:1 / 1:2 / 2:1）；"
                         "形位公差/基准/粗糙度齐全（可用 /api/gdt 查 %d 种公差符号提示）" % n_sym),
        ], refs=[{"source": "GB/T 1182（几何公差）", "id": "D-07/D-08", "symbols": n_sym}],
           subcase="drawing_gdt")

    return _card("准备", "S-00", [
        _row("当前状态", "文档类型未知：%s" % name),
        _row("老手判断", "先确认是 零件 / 装配 / 工程图"),
        _row("下一步", "看特征树顶部图标和窗口标题；或 Ctrl+N 新建正确类型"),
        _row("一个坑", "在装配体里画草图会变成装配体特征，别混模板"),
        _row("验收", "面板显示的文档类型与实际一致"),
    ])
