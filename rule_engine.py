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
            "sketch_point": "草图点", "origin": "原点", "sketch": "草图",
            "edge": "边线", "face": "面", "vertex": "顶点", "body": "实体",
            "surface_body": "曲面实体", "feature": "特征", "plane": "基准面",
            "dimension": "尺寸", "note": "注释", "curve": "曲线"}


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


def _num_txt(v, nd=2):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    s = ("%." + str(nd) + "f") % x
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def _sm_summary(minfo):
    """钣金状态一句话（只用读到的真实值，未读到就写未读到）。"""
    m = minfo or {}
    t, r, k = _num_txt(m.get("thickness_mm")), _num_txt(m.get("bend_radius_mm")), _num_txt(m.get("k_factor"), 3)
    parts = ["板厚 %s mm" % t if t else "板厚 未读到",
             "折弯半径 R%s" % r if r else "折弯半径 未读到"]
    if k:
        parts.append("K=%s" % k)
    parts.append("法兰 %d 条" % int(m.get("flanges") or 0))
    if int(m.get("bends") or 0):
        parts.append("折弯特征 %d 个" % int(m.get("bends") or 0))
    if int(m.get("other") or 0):
        parts.append("其它钣金特征 %d 个" % int(m.get("other") or 0))
    parts.append("平板型式 %s" % ("已建" if m.get("has_flat_pattern") else "未建"))
    return "、".join(parts)


def _wd_summary(minfo):
    m = minfo or {}
    parts = ["结构构件 %d 根" % int(m.get("members") or 0),
             "剪裁/延伸 %d 处" % int(m.get("trims") or 0),
             "角撑板 %d 个" % int(m.get("gussets") or 0),
             "端盖 %d 个" % int(m.get("end_caps") or 0),
             "焊缝 %d 条" % int(m.get("weld_beads") or 0),
             "切割清单 %s" % ("有" if m.get("cut_list") else "无")]
    if m.get("has_3d_sketch"):
        parts.append("3D 草图已建")
    return "、".join(parts)


# ---------- V2.2 钣金 / 焊件模块卡（只读指导，不出采纳按钮） ----------

def _sheet_metal_card(state, in_sketch=False):
    doc = state.get("doc") or {}
    name = doc.get("name") or "未命名"
    m = state.get("module_info") or {}
    t, r, k = m.get("thickness_mm"), m.get("bend_radius_mm"), m.get("k_factor")
    t_txt, r_txt = _num_txt(t), _num_txt(r)
    has_base = bool(m.get("base_flange"))
    flanges = int(m.get("flanges") or 0)
    other = int(m.get("other") or 0)
    flat = bool(m.get("has_flat_pattern"))
    facts = _sm_summary(m)

    if in_sketch or not has_base:
        return _card("钣金", "SM-01", [
            _row("当前状态", "%s · 钣金件（%s）%s" % (name, facts, "；草图已完全定义" if in_sketch else "")),
            _row("老手判断", "钣金第一步是「基体法兰/薄片」，不是「拉伸凸台」：拉伸出来的是普通实体，不能展开、没有折弯系数（SM-01）"),
            _row("下一步", "「钣金」选项卡 →「基体法兰/薄片」→ 选当前草图/轮廓 → 填板厚（看预览箭头朝哪边，可点反向）→ 填折弯半径（默认取 R=T 更稳）→ K 因子（冷轧钢 0.4~0.5，按厂内折弯表）→ ✓"),
            _row("一个坑", "别用「拉伸凸台/基体」做钣金件；板厚和折弯半径在基体法兰属性页里统一设，别在草图里画双线凑厚度"),
            _row("验收", "特征树出现「钣金」文件夹和「基体法兰1」，图形区为薄板实体；面板随后给边线法兰/展开的下一张卡"),
        ], actions=[], refs=[{"source": "SolidWorks 钣金模块", "id": "SM-01"}],
           subcase="sm_first_base_flange",
           ask="如果做的是普通支架不是钣金件，忽略本卡；若草图已经拉伸成实体了，要先删掉拉伸特征再做基体法兰")

    # 1) 折弯半径小于板厚 → 开裂风险（真值判定）
    if t is not None and r is not None and r + 1e-6 < t:
        return _card("钣金", "SM-02", [
            _row("当前状态", "%s · 钣金件：%s" % (name, facts)),
            _row("老手判断", "折弯半径 R%s 小于板厚 %s mm：折弯外侧拉伸变形过大，Q235/Q345 冷弯容易开裂、起皱（SM-02）" % (r_txt, t_txt)),
            _row("下一步", "右键特征树「基体法兰1」→「编辑特征」→ 把「折弯半径」改到 ≥ %s mm（常规取 R=T；厚板/高强钢/硬铝取 1.5~2T）→ ✓；或用「折弯系数表/K 因子」按厂内工艺统一设" % t_txt),
            _row("一个坑", "半径改完平板型式和折弯系数会重算，展开尺寸跟着变；别只改模型不刷新平板型式就出 DXF"),
            _row("验收", "基体法兰属性里折弯半径 ≥ 板厚；平板型式展开无报错、折弯区无撕裂线；再出 DXF/工程图"),
        ], actions=[], refs=[{"source": "SM-02 折弯半径", "thickness_mm": t, "bend_radius_mm": r}],
           subcase="sm_radius_lt_thickness",
           ask="材料是 Q235/Q345 还是铝/不锈钢？不同材料的最小折弯半径建议不同")

    # 2) 还没折边（真机实测：建基体法兰时 SW 会自动生成平板型式，所以先判有没有法兰）
    if flanges == 0 and other == 0:
        return _card("钣金", "SM-03", [
            _row("当前状态", "%s · 钣金件：%s" % (name, facts)),
            _row("老手判断", "基体法兰已建好，还没折边：要折边就用「边线法兰」或「绘制的折弯」；如果成品就是一块平板，跳过折边直接核对展开/出 DXF（SM-03）"),
            _row("下一步", "「钣金」→「边线法兰」→ 点选要折的边线 → 填法兰长度、角度（常用 90°）、法兰位置（材料内/外/折弯在外）→ 边角处理选「撕裂/斜接/折弯」→ 释放槽选矩形 → ✓；要按草图线折就用「绘制的折弯」。平板件：直接看平板型式并另存 DXF（1:1）"),
            _row("一个坑", "法兰长度太短会报错（直段至少留约 2×板厚 + 折弯半径）；相邻两边都折时先定边角处理，不然角部会打架；SW 建基体法兰时通常已自动生成平板型式（在特征树底部），改参数后会跟着刷新"),
            _row("验收", "树里出现边线法兰特征、折边方向与预览一致；折完在平板型式里核对展开尺寸（≈ 各边外尺寸之和 − 折弯扣除）后出 DXF"),
        ], actions=[], refs=[{"source": "SM-03 边线法兰", "flanges": flanges}],
           subcase="sm_add_flange")

    # 3) 有法兰但平板型式缺失/被压缩
    if not flat:
        return _card("钣金", "SM-04", [
            _row("当前状态", "%s · 钣金件：%s" % (name, facts)),
            _row("老手判断", "已有法兰/折弯，但平板型式没建或被压缩：固定面、K 因子/折弯扣除决定下料展开长度，不展开就出图容易漏标折弯（SM-04）"),
            _row("下一步", "树里找特征树底部的「平板型式」→ 被压缩就右键「解除压缩」；没有就「钣金」→「平板型式」→ 选固定面（选不参与折弯的大底板面）→ 可勾「简化折弯」→ ✓；核对展开后「文件 → 另存为」选 DXF，导出选项选平板型式、1:1 下料"),
            _row("一个坑", "固定面别选折弯圆角；改了板厚/折弯半径/K 因子后要右键平板型式「压缩/解除压缩」或重建，展开尺寸才会刷新"),
            _row("验收", "树里「平板型式」为解除压缩状态；展开外形 ≈ 各边外尺寸之和 − 折弯扣除；DXF 为 1:1 外轮廓 + 折弯线"),
        ], actions=[], refs=[{"source": "SM-04 平板型式", "thickness_mm": t, "bend_radius_mm": r, "k_factor": k}],
           subcase="sm_flat_pattern")

    # 3) 已有平板型式 → 展开后 DFM（孔到折弯线）
    min_clear = None
    if t is not None:
        min_clear = round(2.5 * t + (r or 0.0), 2)
    clear_txt = ("%s mm（2.5×%s%s）" % (_num_txt(min_clear), t_txt, (" + R" + r_txt) if r_txt else "")) \
        if min_clear is not None else "2.5×板厚 + 折弯半径"
    return _card("钣金", "SM-05", [
        _row("当前状态", "%s · 钣金件：%s" % (name, facts)),
        _row("老手判断", "平板型式已建（已展开）→ 出图/下料前查孔、槽到折弯线的距离：太近折弯时会被拉变形，圆孔变椭圆（SM-05）"),
        _row("下一步", "① 平板型式里用「智能尺寸」量孔边到折弯线，应 ≥ %s；不够就把孔挪出折弯区，或在折弯前先激光切好。②「从零件制作工程图」：主视图 + 平板视图，标板厚/折弯半径/折弯方向与角度。③ 平板型式另存 DXF（1:1）下料。" % clear_txt),
        _row("一个坑", "跨过折弯线的孔、长圆孔折弯后会拉歪（长槽建议 ≥ 4T + R）；可让智能体 dfm_check 传 thickness_mm / bend_r_mm / hole_to_bend_mm 直接算"),
        _row("验收", "孔边到折弯线 ≥ %s；DXF 与平板型式一致；工程图有板厚、折弯半径、折弯方向标注" % clear_txt),
    ], actions=[], refs=[{"source": "SM-05 孔到折弯线（经验值 2.5T+R）",
                           "min_clearance_mm": min_clear, "thickness_mm": t, "bend_radius_mm": r}],
       subcase="sm_flat_dfm")


def _weldment_card(state, in_sketch=False):
    doc = state.get("doc") or {}
    name = doc.get("name") or "未命名"
    m = state.get("module_info") or {}
    members = int(m.get("members") or 0)
    trims = int(m.get("trims") or 0)
    gussets = int(m.get("gussets") or 0)
    end_caps = int(m.get("end_caps") or 0)
    beads = int(m.get("weld_beads") or 0)
    has_3d = bool(m.get("has_3d_sketch"))
    facts = _wd_summary(m)

    if in_sketch or members == 0:
        if has_3d or in_sketch:
            return _card("焊件", "W-01", [
                _row("当前状态", "%s · 焊件（%s）%s" % (name, facts, "；草图已完全定义" if in_sketch else "；3D 草图骨架已画好")),
                _row("老手判断", "焊件骨架有了 → 下一步「结构构件」沿线段生成标准型材；不要用拉伸方管一个个拼（那样没有切割清单、也不能剪裁）（W-01）"),
                _row("下一步", "「焊件」选项卡 →「结构构件」→ 左侧选 标准（GB/T 6728 等）/ 类型（方管、矩形管、角钢、槽钢、工字钢）/ 规格 → 「组」里选骨架线段（同组要连续、共面）→ 调「找出基准点 / 角部处理」→ ✓"),
                _row("一个坑", "同组线段要连续，断开或不在同一平面会被分成多组；型材规格按标准库选，不要手改截面尺寸（W-02）"),
                _row("验收", "树里出现「结构构件1」、实体变成标准型材；多根相交的下一步做「剪裁/延伸」"),
            ], actions=[], refs=[{"source": "SolidWorks 焊件模块", "id": "W-01"}], subcase="weld_structural_member")
        return _card("焊件", "W-01", [
            _row("当前状态", "%s · 准备做焊件：%s" % (name, facts or "结构构件 0 根、尚无 3D 草图")),
            _row("老手判断", "焊件不是先画实体：先画「3D 草图 / 2D 骨架草图」定每根型材的中心线，再用「结构构件」生成型材，才能剪裁和出切割清单（W-01）"),
            _row("下一步", "「焊件」选项卡 →「3D 草图」→ 用直线按骨架把各根型材中心线画出来（同一平面内也可用普通草图）→ 标尺寸定位骨架 → 退出草图 →「结构构件」选标准与规格、点选线段 → ✓"),
            _row("一个坑", "别用「拉伸凸台」画一根根方管再拼装：那是普通实体，没有焊件切割清单、剪裁/延伸也用不了；3D 草图线段要共端点相接"),
            _row("验收", "树里出现「结构构件1」，切割清单文件夹随之生成；每根型材长短一致、位置对得上图纸"),
        ], actions=[], refs=[{"source": "SolidWorks 焊件模块", "id": "W-01"}], subcase="weld_first_3d_sketch")

    if trims == 0 and members >= 2:
        return _card("焊件", "W-03", [
            _row("当前状态", "%s · 焊件（%s）" % (name, facts)),
            _row("老手判断", "多根型材相交：先用「剪裁/延伸」定谁剪谁（主管留长不剪，次管剪到主管表面），否则端头穿插、下料长度也不对（W-03）"),
            _row("下一步", "「焊件」→「剪裁/延伸」→ 选「要剪裁的实体」（次管端头）与「剪裁边界」（主管表面/基准面）→ 按需勾「允许延伸」→ ✓；一个交点一个交点处理，或边角处理在结构构件属性里改斜接/斜切"),
            _row("一个坑", "剪裁顺序先定主管再剪次管；同一处别反复剪，剪错了删掉该剪裁特征重做，别硬拖实体"),
            _row("验收", "每个相交节点端头平齐贴合、无穿插；切割清单里每根长度与下料单一致"),
        ], actions=[], refs=[{"source": "W-03 剪裁/延伸", "members": members}], subcase="weld_trim")
    if members == 1:
        return _card("焊件", "W-03", [
            _row("当前状态", "%s · 焊件（%s）" % (name, facts)),
            _row("老手判断", "目前只有一根结构构件：如果是单根型材件，焊件流程已够；要做框架就继续加「结构构件」或 3D 草图，再做剪裁（W-03）"),
            _row("下一步", "「焊件」→「3D 草图」补骨架线段 →「结构构件」再加型材 → 相交处用「剪裁/延伸」；成型后加角撑板/端盖/焊缝"),
            _row("一个坑", "单根型材不需要剪裁；多根型材连接时先定主管，主管不剪"),
            _row("验收", "骨架闭合、节点贴合；清单长度正确，无多余实体"),
        ], actions=[], refs=[{"source": "W-03 剪裁/延伸", "members": members}], subcase="weld_single_member")

    if (gussets + end_caps + beads) == 0:
        return _card("焊件", "W-04", [
            _row("当前状态", "%s · 焊件（%s）" % (name, facts)),
            _row("老手判断", "框架已剪好，节点还没补强和标焊缝：受力节点加「角撑板/端盖」，焊缝用「焊缝」特征标注（不要拉伸画实体焊缝）（W-04）"),
            _row("下一步", "「焊件」→「角撑板」→ 选两根相交型材的面 → 填等距/厚度/宽度 → ✓；型材端口用「端盖」封板；「焊缝」→ 点两构件交接边 → 选焊缝类型与焊脚尺寸 → ✓（焊缝可带到工程图与焊缝清单）"),
            _row("一个坑", "角撑板别画成实体块（切割清单会重复统计）；焊脚按母材薄板厚取经验值 ≥ 0.7×薄板厚（具体按 GB 50661 与设计复核）"),
            _row("验收", "节点有角撑板/端盖、焊缝特征成组；干涉检查无重叠；切割清单含全部实体"),
        ], actions=[], refs=[{"source": "W-04 角撑板/端盖/焊缝"}], subcase="weld_gusset_bead")
    return _card("焊件", "W-05", [
        _row("当前状态", "%s · 焊件（%s）" % (name, facts)),
        _row("老手判断", "焊件收尾看「切割清单」：按型材规格/长度汇总数量才能下料；工程图要带焊件切割清单表和焊缝符号（W-05）"),
        _row("下一步", "① 特征树「切割清单」右键 →「更新」→ 核对每项规格/长度/数量（长圆管名称改成可读的规格如「方管 40×40×3」）；②「从零件制作工程图」→ 主视图/剖视图 → 插入 → 表格 →「焊件切割清单表」+ 标焊缝符号；③ 需要单件下料就右键清单项「孤立」后另存"),
        _row("一个坑", "切割清单不更新会漏件；同规格要合并；清单里的总重应与「质量属性」吻合，不吻合说明有实体没纳入清单"),
        _row("验收", "清单总重 ≈ 质量属性质量；每根长度/数量与下料单一致；图纸有焊缝符号和切割清单表"),
    ], actions=[], refs=[{"source": "W-05 焊件切割清单"}], subcase="weld_cut_list")


def _module_command_card(state, ac, module):
    """钣金/焊件选项卡里的属性页命令进行中：只给核对清单，不出采纳按钮。"""
    label = _active_cmd_text(ac)
    low = label.lower()
    nsel = int((state.get("selection") or {}).get("count") or 0)
    sel_txt = ("；属性页列表里已选 %d 项" % nsel) if nsel else ""
    if module == "sheet_metal":
        sm_m = state.get("module_info") or {}
        return _card("钣金", "SM-01" if any(k in low for k in ("基体法兰", "薄片", "base", "flange")) else "SM-03", [
            _row("当前状态", "钣金属性页「%s」进行中%s：面板只读，不干预你正在设的参数" % (label, sel_txt)),
            _row("老手判断", "钣金属性页里的参数直接决定折弯与展开：先核对再点 ✓；命令没结束前不出「采纳」按钮，免得误改（SM-01 / SM-02）"),
            _row("下一步", "核对：板厚 / 折弯半径（≥ 板厚）/ K 因子（0.4~0.5 冷轧钢）或 法兰长度/角度/边角处理/释放槽 → 看预览 → 点 ✓ 确认"),
            _row("一个坑", "边线法兰长度太短、释放槽没开、折弯半径小于板厚都会报错或折裂；预览方向不对先点反向再 ✓"),
            _row("验收", "属性页关闭，特征树出现对应钣金特征；面板随即给下一张卡（边线法兰/平板型式/孔到折弯线）"),
        ], actions=[], refs=[{"source": "SolidWorks 钣金属性页"}], subcase="sm_command_active")
    return _card("焊件", "W-01" if any(k in low for k in ("结构构件", "3d", "草图", "member")) else "W-03", [
        _row("当前状态", "焊件属性页「%s」进行中%s：面板只读，不干预你正在设的参数" % (label, sel_txt)),
        _row("老手判断", "焊件命令的参数（标准/规格/组/剪裁边界/焊脚）决定构件生成与清单统计，先确认再点 ✓；命令进行中不出采纳按钮"),
        _row("下一步", "核对：结构构件选 标准+类型+规格 与线段组（连续共面）→ 看预览 → ✓；剪裁/延伸选清 要剪裁的实体 与 剪裁边界 → ✓"),
        _row("一个坑", "同组线段不连续会被拆组；剪裁选反了会把主管剪掉；焊脚/角撑板别超过薄板厚允许范围"),
        _row("验收", "属性页关闭，树里出现对应焊件特征；面板给下一张卡（剪裁/角撑板/切割清单）"),
    ], actions=[], refs=[{"source": "SolidWorks 焊件属性页"}], subcase="weld_command_active")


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
    module = state.get("module") or "part"
    minfo = state.get("module_info") or {}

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
        # V2.2：钣金/焊件选项卡里的属性页命令（基体法兰/边线法兰/结构构件/剪裁/焊缝…）→ 模块专属核对卡
        if module in ("sheet_metal", "weldment"):
            return _module_command_card(state, ac, module)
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
            if module == "sheet_metal":  # V2.2：钣金件草图完全定义 → 基体法兰，而不是拉伸凸台
                return _sheet_metal_card(state, in_sketch=True)
            if module == "weldment" or (module == "part" and minfo.get("has_3d_sketch")):
                return _weldment_card(state, in_sketch=True)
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
        if module == "sheet_metal":  # V2.2：钣金件走钣金规则卡
            return _sheet_metal_card(state)
        if module == "weldment":     # V2.2：焊件走焊件规则卡
            return _weldment_card(state)
        ftypes = " | ".join((f.get("type") or "").lower() for f in state.get("features", []))
        has_solid = any(k in ftypes for k in ("extrusion", "revolution", "boss"))
        has_hole = any(k in ftypes for k in ("holewizard", "hole wizard", "hole"))

        if not has_solid and minfo.get("has_3d_sketch"):
            # 普通零件里画了 3D 草图：多半是要做焊件，给 W-01 骨架 → 结构构件
            return _weldment_card(state)

        if not has_solid:
            return _card("特征", "F-02", [
                _row("当前状态", "%s · 零件，无激活草图；%d 个特征（目前只有基准面/草图）" % (name, len(state.get("features", [])))),
                _row("老手判断", "草图已画好 → 下一步做第一个实体特征"),
                _row("下一步", "在特征树选第一个草图 →「拉伸凸台/基体」→ 给定深度 → 确定（要做钣金件：改用「钣金 → 基体法兰/薄片」SM-01；要做焊件：先「焊件 → 3D 草图」再「结构构件」W-01）"),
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
