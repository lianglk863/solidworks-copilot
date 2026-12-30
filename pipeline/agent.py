# -*- coding: utf-8 -*-
"""SolidWorks Copilot 自建智能体（V2.1）：会答、会带、会干。

定位：AI 设计辅助人工作图。
- 你有问题直接问：当前状态、某个操作怎么点、报错怎么修、参数是否合理；
- 需要指导：给出口语化、带具体数值的分步手动操作方案（在 SolidWorks 里自己画）；
- 需要自动化：把需求解析成设计单 -> 列出清单等你确认 -> 确认后跑流水线出零件/装配/工程图/下料；
- 未经确认绝不建模（硬门禁 confirmed=True 才执行）。

两种大脑接入方式（工具集与对话内核都在本文件）：
1) 自建智能体 MCP 服务 pipeline/agent_mcp.py：WorkBuddy/Claude 等直接调这里的工具，
   用户在工作台里问，智能体用工具查状态、给指导、跑流水线；不需要额外 API key。
2) 任意 OpenAI 兼容 /chat/completions 端点（带 function calling）：
   设置 SW_AI_BASE_URL / SW_AI_MODEL / SW_AI_API_KEY 后本文件自带工具调用循环。
3) 没有任何 LLM 时：--offline / 默认走规则路由（关键词 + 需求解析），
   常见问答、手动指导、需求解析、确认后自动跑流水线都能用。

用法：
    python pipeline/agent.py --ask "我现在的草图什么状态"
    python pipeline/agent.py --ask "拉伸凸台怎么手动做"
    python pipeline/agent.py --ask "要一个120x80的L型支架：底板10厚，四个直径11的孔离边15，立板120x70x10，一片40x50x8筋板，材料Q345B，热镀锌"
    python pipeline/agent.py -i            # 交互对话（回复「确认」即自动建模，回复「手动做」给手动步骤）
"""
import argparse
import contextlib
import datetime
import io
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import capabilities  # noqa: E402
import spec as spec_mod  # noqa: E402
import trust  # noqa: E402

# V3.5 开源无头补足层（build123d/OCP + OpenCV + three.js；与 SolidWorks COM 完全解耦）
try:
    import oss_build  # noqa: E402
    import oss_series  # noqa: E402
    import oss_photo  # noqa: E402
    import oss_preview  # noqa: E402
    _OSS_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover - 依赖缺失时给明确降级
    oss_build = oss_series = oss_photo = oss_preview = None
    _OSS_IMPORT_ERR = repr(_e)

# V3.6 第一梯队硬门槛（FreeCAD 1.1 无头：跨平台内核 / 参数化特征树 / TechDraw 工程图）
try:
    import fc_runtime  # noqa: E402
    import fc_param  # noqa: E402
    import fc_drawing  # noqa: E402
    import tier1_gate  # noqa: E402
    _FC_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    fc_runtime = fc_param = fc_drawing = tier1_gate = None
    _FC_IMPORT_ERR = repr(_e)

# V3.7 P1 视觉闭环（独立视觉判官 / 标尺与相机标定 / 公开基准）
try:
    import visual_judge  # noqa: E402
    import photo_scale  # noqa: E402
    import benchmark  # noqa: E402
    _P1_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    visual_judge = photo_scale = benchmark = None
    _P1_IMPORT_ERR = repr(_e)

# V3.8 AI 候选初模 + 四段式强制门禁（生成式适配 / 受控命令序列 / 内核-视觉-人工确认）
try:
    import gen_adapter  # noqa: E402
    import cad_candidate  # noqa: E402
    import gated_pipeline  # noqa: E402
    _V38_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    gen_adapter = cad_candidate = gated_pipeline = None
    _V38_IMPORT_ERR = repr(_e)


# V3.9 C 路线与缺口补齐（CadQuery 安全翻译 / 候选可编辑特征树 / 交付包）
try:
    import cadquery_translator  # noqa: E402
    import candidate_fc  # noqa: E402
    import delivery_package  # noqa: E402
    _V39_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    cadquery_translator = candidate_fc = delivery_package = None
    _V39_IMPORT_ERR = repr(_e)


def _v39_unavailable():
    return {"ok": False, "status": "failed", "code": "V39_BACKEND_MISSING",
            "text": "V3.9 模块不可用：%s" % _V39_IMPORT_ERR}

# V3.10 装配层级（多零件配合/BOM树/爆炸图）与 CadQuery 隔离沙箱
try:
    import assembly_package  # noqa: E402
    import sandbox_exec  # noqa: E402
    import sandbox_feature  # noqa: E402
    _V310_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    assembly_package = sandbox_exec = sandbox_feature = None
    _V310_IMPORT_ERR = repr(_e)


def _v310_unavailable():
    return {"ok": False, "status": "failed", "code": "V310_BACKEND_MISSING",
            "text": "V3.10 模块不可用：%s" % _V310_IMPORT_ERR}


# V3.15 草图翻译器补强：照片→标定点云桥接与翻译/沙箱双引擎一致性
try:
    import photo_pointcloud  # noqa: E402
    import engine_parity  # noqa: E402
    _V315_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    photo_pointcloud = engine_parity = None
    _V315_IMPORT_ERR = repr(_e)


def _v315_unavailable():
    return {"ok": False, "status": "failed", "code": "V315_BACKEND_MISSING",
            "text": "V3.15 模块不可用：%s" % _V315_IMPORT_ERR}


# V4.0 五个硬差距补齐：build123d 代码路线 / 本地 VLM / SW 异型孔与原生特征
try:
    import b123d_route  # noqa: E402
    import vlm_review  # noqa: E402
    import sw_native_ext  # noqa: E402
    _V40_IMPORT_ERR = ""
except Exception as _e:  # pragma: no cover
    b123d_route = vlm_review = sw_native_ext = None
    _V40_IMPORT_ERR = repr(_e)

# V4.1：SW 工程图派生视图 + 商用授权门禁
try:
    import sw_derived_views  # noqa: E402
    import sw_license_gate  # noqa: E402
except Exception:
    sw_derived_views = sw_license_gate = None


def _v40_unavailable():
    return {"ok": False, "status": "failed", "code": "V40_BACKEND_MISSING",
            "text": "V4.0 模块不可用：%s" % _V40_IMPORT_ERR}


def tool_b123d_code_route(spec=None, out_dir=None):
    if b123d_route is None:
        return _v40_unavailable()
    return b123d_route.route(spec or {}, out_dir=out_dir)


def tool_vlm_review(step_path=None, image_paths=None, expect=None, question="", out_dir=None):
    if vlm_review is None:
        return _v40_unavailable()
    return vlm_review.review(step_path=step_path, image_paths=image_paths,
                             expect=expect, question=question, out_dir=out_dir)


def tool_sw_hole_wizard(spec=None, out_dir=None):
    if sw_native_ext is None:
        return _v40_unavailable()
    return sw_native_ext.hole_wizard(spec or {}, out_dir=out_dir)


def tool_sw_native_features(spec=None, out_dir=None):
    if sw_native_ext is None:
        return _v40_unavailable()
    return sw_native_ext.native_features(spec or {}, out_dir=out_dir)


def tool_sw_derived_view(spec=None, out_dir=None):
    if sw_derived_views is None:
        return _v40_unavailable()
    return sw_derived_views.derived_views(spec or {}, out_dir=out_dir)


def tool_license_check(item_id=None, commercial_use=True):
    if sw_license_gate is None:
        return {"ok": False, "status": "failed", "code": "LICENSE_GATE_MISSING"}
    if item_id:
        return sw_license_gate.check_commercial_use(item_id, commercial_use=commercial_use)
    return sw_license_gate.audit()


def _oss_unavailable():
    return {"ok": False, "status": "failed", "code": "OSS_BACKEND_MISSING",
            "text": "开源无头后端不可用：%s" % _OSS_IMPORT_ERR}


def tool_oss_build(spec=None, out_dir=None, verify=True):
    if oss_build is None:
        return _oss_unavailable()
    return oss_build.build(spec or {}, out_dir=out_dir, verify=verify)


def tool_oss_series(spec=None, out_dir=None, verify=True):
    if oss_series is None:
        return _oss_unavailable()
    return oss_series.derive(spec or {}, out_dir=out_dir, verify=verify)


def tool_oss_photo(image_path="", reference_mm=None, reference_px=None,
                   color="teal", roi=None, out_annotated=None):
    if oss_photo is None:
        return _oss_unavailable()
    return oss_photo.measure_photo(image_path, reference_mm=reference_mm,
                                   reference_px=reference_px, color=color,
                                   roi=roi, out_annotated=out_annotated)


def tool_oss_preview(glb_path="", out_html="", out_dir=None, shots=True, views=None):
    if oss_preview is None:
        return _oss_unavailable()
    return oss_preview.preview(glb_path, out_html, out_dir=out_dir, shots=shots,
                               views=tuple(views) if views else
                               ("iso", "front", "right", "top", "rear"))

def _fc_unavailable():
    return {"ok": False, "status": "failed", "code": "FREECAD_BACKEND_MISSING",
            "text": "FreeCAD 无头后端不可用：%s" % _FC_IMPORT_ERR}


def tool_fc_runtime_status():
    if fc_runtime is None:
        return _fc_unavailable()
    info = fc_runtime.runtime_info()
    info["status"] = "ok" if info.get("ok") else "failed"
    info["text"] = ("跨平台无头内核：FreeCAD %s / OCCT，模块 %s，不依赖 SolidWorks"
                    % (info.get("version"), ",".join(info.get("modules", [])))) if info.get("ok") else info.get("text", "")
    return info


def tool_fc_param_tree(spec=None, out_dir=None, verify=True):
    if fc_param is None:
        return _fc_unavailable()
    r = fc_param.build_param_tree(spec or {}, out_dir=out_dir, verify=verify)
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    return r


def tool_fc_drawing(spec=None, out_dir=None):
    if fc_drawing is None:
        return _fc_unavailable()
    r = fc_drawing.make_drawing(spec or {}, out_dir=out_dir)
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    return r


def tool_tier1_gate(param_dir=None, drawing_dir=None):
    if tier1_gate is None:
        return _fc_unavailable()
    r = tier1_gate.status(param_dir, drawing_dir)
    r["status"] = "ok" if r.get("ok") else "failed"
    r["text"] = "第一梯队硬门槛状态：%s" % r.get("tier", "")
    return r


def _p1_unavailable():
    return {"ok": False, "status": "failed", "code": "P1_BACKEND_MISSING",
            "text": "P1 视觉闭环后端不可用：%s" % _P1_IMPORT_ERR}


def tool_visual_judge(photo_path="", candidate_path="", step_path=None,
                      view="front", roi=None, thresholds=None, out_dir=None, label="candidate",
                      anchor_specs=None):
    if visual_judge is None:
        return _p1_unavailable()
    r = visual_judge.judge(photo_path, candidate_path, step_path=step_path, view=view,
                           roi=roi, thresholds=thresholds, out_dir=out_dir, label=label,
                           anchor_specs=anchor_specs)
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    return r


def tool_photo_scale(image_path="", reference_mm=None, reference_px=None,
                     color="teal", roi=None, out_annotated=None):
    if photo_scale is None:
        return _p1_unavailable()
    return photo_scale.scale_from_reference(image_path, reference_mm=reference_mm,
                                            reference_px=reference_px, color=color,
                                            roi=roi, out_annotated=out_annotated)


def tool_benchmark_run(out_dir=None, manifest_path=None, regenerate=True):
    if benchmark is None:
        return _p1_unavailable()
    r = benchmark.run(out_dir=out_dir, manifest_path=manifest_path, regenerate=regenerate)
    r["status"] = "ok" if r.get("ok") else "rejected"
    return r


def _v38_unavailable():
    return {"ok": False, "status": "failed", "code": "V38_BACKEND_MISSING",
            "text": "V3.8 候选/门禁后端不可用：%s" % _V38_IMPORT_ERR}


def tool_upstream_catalog():
    if gen_adapter is None:
        return _v38_unavailable()
    return gen_adapter.upstream_catalog()


def tool_cad_candidate_propose(photo_path=None, reference_mm=None, reference_px=None,
                               template="drum_screen", n_candidates=3,
                               upstream_model=None, allow_upstream=False,
                               view_paths=None, candidate_programs=None,
                               commercial_use=False):
    if cad_candidate is None or gen_adapter is None:
        return _v38_unavailable()
    adapter = None
    if upstream_model:
        adapter = gen_adapter.propose_from_upstream(
            upstream_model, observation={"photo_path": photo_path,
                                         "reference_mm": reference_mm,
                                         "reference_px": reference_px},
            allow_upstream=allow_upstream, commercial_use=bool(commercial_use))
    r = cad_candidate.local_propose(
        photo_path=photo_path, reference_mm=reference_mm, reference_px=reference_px,
        template=template, n_candidates=n_candidates, view_paths=view_paths,
        extra_programs=candidate_programs)
    r["upstream_adapter"] = adapter
    r["status"] = "ok" if r.get("ok") else "rejected"
    r["auto_release_allowed"] = False
    return r


def tool_gated_pipeline(spec=None, out_dir=None):
    if gated_pipeline is None:
        return _v38_unavailable()
    r = gated_pipeline.run(spec or {}, out_dir=out_dir)
    r.setdefault("status", "ok" if r.get("ok") else "rejected")
    return r


def tool_cadquery_translate(code="", max_chars=None):
    if cadquery_translator is None:
        return _v39_unavailable()
    r = cadquery_translator.translate(code, max_chars=max_chars or cadquery_translator.MAX_CODE_CHARS)
    r.setdefault("status", "ok" if r.get("ok") else "rejected")
    return r


def tool_candidate_delivery(program=None, out_dir=None, name="candidate_delivery",
                            title=None, drawing_number=None, tolerance=None,
                            edit=None, do_drawing=True):
    if delivery_package is None:
        return _v39_unavailable()
    if not isinstance(program, dict):
        return {"ok": False, "status": "rejected", "code": "PROGRAM_REQUIRED",
                "text": "candidate_delivery 需要 cadcmd/1 program 对象"}
    r = delivery_package.build_delivery(
        program, out_dir=out_dir, name=name, title=title, drawing_number=drawing_number,
        tolerance=tolerance, edit=edit, do_drawing=do_drawing)
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    return r


DEFAULT_OUT_ROOT = r"D:\deliverables\接收项目\2026-12-23\pipeline_out"
def tool_sandbox_execute(code="", out_dir=None, name="sandbox", timeout_s=None):
    if sandbox_exec is None:
        return _v310_unavailable()
    r = sandbox_exec.execute_cadquery(code, out_dir=out_dir, name=name,
                                      timeout=int(timeout_s or sandbox_exec.DEFAULT_TIMEOUT))
    r.setdefault("status", "ok" if r.get("ok") else "rejected")
    # V3.11 回退路径：沙箱 trace → cadcmd/1 可编辑程序（仅校验，不重编译；重建+体积校验走 rebuild）
    if r.get("ok") and sandbox_feature is not None:
        fp = sandbox_feature.program_from_trace(r.get("trace"))
        r["feature_rebuild"] = {
            "available": bool(fp.get("ok")), "code": fp.get("code"),
            "how": ("把 feature_program 交给 candidate_delivery(program=...) 出原生可编辑特征树 + 图纸；"
                    "体积会与沙箱 STEP 交叉校验（sandbox_feature.rebuild）"
                    if fp.get("ok") else
                    "trace 不可表达（模型输出取了原始形/无界构造），降级为 STEP 候选（L2）："
                    "可交 assembly_delivery 作零件，但没有可编辑特征树")}
        if fp.get("ok"):
            r["feature_program"] = fp["program"]
        r["text"] = (r.get("text") or "") + (
            "｜可编辑回退：%s" % ("feature_program 可用（candidate_delivery 出特征树）"
                                 if fp.get("ok") else "trace 不可表达，降级 STEP 候选"))
    return r


def tool_assembly_delivery(parts=None, mates=None, tree=None, out_dir=None, name="assembly",
                           explode=None, instance_placements=None, tolerance_chain=None,
                           subassemblies=None):
    if assembly_package is None:
        return _v310_unavailable()
    r = assembly_package.build_assembly(parts or [], mates=mates, tree=tree, out_dir=out_dir,
                                        name=name, explode=explode,
                                        instance_placements=instance_placements,
                                        tolerance_chain=tolerance_chain, subassemblies=subassemblies)
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    return r


def tool_photo_to_pointcloud(photo_paths=None, reference_mm=None, reference_px=None,
                             scale_mm_per_px=None, thickness_mm=None, threshold=None,
                             domain_report=True):
    """V3.15：已标定正交照片 → 256×3 归一化点云 + 域偏差统计（非 VGGT/SfM）。"""
    if photo_pointcloud is None:
        return _v315_unavailable()
    kw = {}
    if threshold is not None:
        kw["threshold"] = threshold
    r = photo_pointcloud.point_cloud_from_photos(
        photo_paths, reference_mm=reference_mm, reference_px=reference_px,
        scale_mm_per_px=scale_mm_per_px, thickness_mm=thickness_mm, **kw)
    if r.get("ok") and domain_report:
        r["domain_shift_report"] = photo_pointcloud.domain_shift_report(r["points"])
    r.setdefault("status", "ok" if r.get("ok") else "needs_input")
    return r


def tool_engine_parity(code="", out_dir=None, name="parity", isolation="process"):
    """V3.15：同一份 CadQuery 源码在翻译支线与沙箱支线的体积/包围盒一致性校验。"""
    if engine_parity is None:
        return _v315_unavailable()
    r = engine_parity.check(code, out_dir=out_dir, name=name, isolation=isolation)
    r.setdefault("status", "ok" if r.get("ok") else "rejected")
    return r


AGENT_SPEC_PATH = os.path.join(HERE, "specs", "agent_last_spec.json")
LOG_DIR = os.path.join(ROOT, "logs")
MCP_LOG = os.path.join(LOG_DIR, "agent_mcp.log")


# ======================================================================
# 一、手动操作指导库（SolidWorks 2023 中文界面；步骤按实际界面写）
# ======================================================================

GUIDE_LIBRARY = [
    {"id": "new_part", "title": "新建零件并确认单位",
     "keywords": ["新建零件", "新建", "单位", "模板", "开始画", "第一个零件", "mmgs"],
     "steps": ["文件 → 新建 → 选「gb_part」零件模板（没有就点「高级」选零件模板）→ 确定。",
               "右下角状态栏看单位：MMGS（毫米-克-秒）。不是就点它改成 MMGS。",
               "第一张草图尽量画在「上视基准面」并贴着坐标原点，主视图方向才和工程图一致。"]},
    {"id": "sketch", "title": "画草图：矩形、圆、中心线、智能尺寸",
     "keywords": ["草图", "画矩形", "矩形", "画圆", "圆", "中心线", "智能尺寸", "标注", "几何关系", "完全定义", "欠定义"],
     "steps": ["左侧特征树点选基准面（如上视基准面）→ 点「草图绘制」。",
               "画矩形：草图工具栏「中心矩形」或「边角矩形」，从原点拉出；对称件先画一条过原点的中心线，再用「镜像实体」。",
               "加几何关系：按住 Ctrl 选两条线/圆心和原点 → 左侧「添加几何关系」里点 重合/对称/相等/垂直。",
               "标尺寸：点「智能尺寸」，点直线或两点再点空白处放尺寸，改数回车；数字变黑才是完全定义。",
               "退出草图：点右上角「退出草图」图标，或直接切「特征」选项卡建下一个特征。"]},
    {"id": "extrude", "title": "拉伸凸台 / 基体（把草图变实体）",
     "keywords": ["拉伸", "凸台", "基体", "实体", "高度", "厚度", "拉伸高度", "拉伸方向"],
     "steps": ["点草图工具栏「特征」→「拉伸凸台/基体」。",
               "方向：注意预览箭头朝哪边，点箭头可反向。",
               "终止条件选「给定深度」，深度直接输数字（单位 mm），确认勾选「合并结果」。",
               "点绿色对勾。特征树会多出「凸台-拉伸1」，右键可改名（如「底板-拉伸」）。"]},
    {"id": "hole_wizard", "title": "打孔：异型孔向导（GB 通孔 / 螺纹孔）还是拉伸切除",
     "keywords": ["孔", "打孔", "异型孔", "孔向导", "通孔", "螺纹孔", "沉头", "钻孔", "直径", "切除"],
     "steps": ["推荐「特征」→「异型孔向导」：类型选「孔」或「直孔」，标准选 GB，规格选对应孔径，终止条件选「完全贯穿」。",
               "「位置」标签页：在面上点孔心位置，用「智能尺寸」标孔心到两条基准边的距离（如离板边 15、孔距 90/50）。",
               "非标安装孔也可用：在基准面画草图圆（直径 φ11），「拉伸切除」→ 终止条件「完全贯穿」。",
               "孔距≥1.5d、边距≥1.2d；M6/M8/M10 的底孔与通孔直接问「M8 孔多大」，我给速查表。"]},
    {"id": "material", "title": "写材质、看质量和标题栏数值",
     "keywords": ["材质", "材料", "质量", "密度", "kg", "重量", "标题栏", "gb_steel", "q235", "q345", "不锈钢", "45钢"],
     "steps": ["左侧特征树右键「材质 <未指定>」→「编辑材料」。",
               "本工具随附了 gb_steel 自定义材料库（Q235B/Q235/Q345B/45/304）；没有的话先让智能体 install_material_lib 或手动把 pipeline/materials/gb_steel.sldmat 复制到 C:\\ProgramData\\SOLIDWORKS\\SOLIDWORKS 2023\\自定义材料\\。",
               "在「自定义材料 → gb_steel」里选牌号 → 点「应用」→「关闭」。",
               "质量不用手填：树里右键「材质」→「质量属性」可看质量，工程图标题栏会自动带出材质和按密度算好的质量。",
               "质量参考：Q235B 密度 7850 kg/m³，Q345B 同为 7850，304 为 7930。"]},
    {"id": "assembly_insert", "title": "新建装配体并插入零件",
     "keywords": ["装配", "装配体", "插入零件", "固定", "第一个零件", "导入零件"],
     "steps": ["文件 → 新建 → 选「gb_assembly」装配体模板 → 确定。",
               "「装配体」工具栏 →「插入零部件」→ 浏览选底板 → 在绘图区点一下放下；第一个零件默认固定（坐标前有 (f)）。",
               "再插入立板、筋板，每个件放下时点空白处即可，位置不对后面用配合拖回去。",
               "重要：被插入的零件文件要先存在（另存过盘），不要从没保存的窗口拖。"]},
    {"id": "mates", "title": "加配合：重合、距离、同心",
     "keywords": ["配合", "重合", "同心", "距离配合", "约束", "拖动", "自由度", "定位", "装不上"],
     "steps": ["工具栏「配合」→ 点选两个面（或两条边）：",
               "- 立板下表面 ↔ 底板上表面：选「距离」，输底板厚度（或选「重合」直接贴上）。",
               "- 立板侧面 ↔ 底板侧面：选「重合」做左右居中。",
               "- 立板端面 ↔ 底板端面：选「距离」，输位置尺寸。",
               "顺序按 重合/同心 → 距离/角度 来，同一约束不要重复加；装完按住左键拖一下零件，能拖说明还有自由度，不能拖说明全约束。",
               "筋板同理：底面贴底板上表面、侧面贴立板侧面，用两个距离配合定位置。"]},
    {"id": "interference", "title": "装配干涉检查",
     "keywords": ["干涉", "干涉检查", "碰撞", "干涉检测", "重叠"],
     "steps": ["装配体里点「评估」选项卡 →「干涉检查」。",
               "左侧可勾选「视重合为干涉」与否（贴合面一般不算干涉，取消勾选）、「忽略隐藏实体」。",
               "点「计算」→ 列表里逐条看干涉体积与涉及零件；有则改配合距离或零件尺寸，再点「计算」复查。",
               "本工具自动化建模时就是用与这个命令相同的干涉检测接口，实测 0 处。"]},
    {"id": "drawing_new", "title": "从零件/装配体新建工程图（三视图）",
     "keywords": ["工程图", "三视图", "出图", "图纸", "新建工程图", "投影", "视角", "a3", "图框"],
     "steps": ["先把零件/装配体文件保存并保持打开；文件 →「从零件制作工程图」（装配体则「从装配体制作工程图」）。",
               "选 A3 图框模板（gb_a3 等）→ 确定，右侧出现视图调色板。",
               "把「前视」「上视」「右视」拖进图纸，或点「模型视图」一次选多个方向；国内默认第一角投影（模板已设好），投影要选第三角时在图纸属性里改。",
               "视图不够用再加「投影视图」「剖视图」「局部视图」；拖动视图时按住虚线框对齐。",
               "若视图太大放不下：选中视图 → 左侧「比例」改 1:2 或 1:5。"]},
    {"id": "drawing_dims", "title": "工程图自动带尺寸（模型项目）与手工补标",
     "keywords": ["模型项目", "带尺寸", "尺寸", "标尺寸", "自动标注", "驱动尺寸", "为工程图标注", "标注尺寸", "工程图尺寸"],
     "steps": ["最省事：建模草图里标的驱动尺寸默认就能带出来；没带出来的，在草图编辑时右键那个尺寸 → 勾选「为工程图标注」。",
               "工程图里点「注解」选项卡 →「模型项目」→ 点选要带尺寸的视图（或整张图纸）→ 勾选「全部」或按类型选 → 确定，尺寸自动落到视图上。",
               "手工补标：注解 →「智能尺寸」，按与建模同一基准标（外形长宽、孔径 φ、孔心距），不要重复标、不要封闭尺寸链。",
               "摆放：拖尺寸文字到视图外侧空白处，避免压住图线；尺寸数字不能手动改值。"]},
    {"id": "title_block", "title": "标题栏：材质、质量、比例、名称",
     "keywords": ["标题栏", "比例", "图名", "图号", "改名", "重量栏", "填标题栏"],
     "steps": ["标题栏里材质/质量是「链接到模型属性」的：零件属性里填好材质和名称，标题栏自动更新（质量由 SolidWorks 按材质密度算）。",
               "手动改：右键标题栏文字 →「在窗口中编辑文字」或双击文字修改；名称、图号、日期手填。",
               "比例：右键视图 →「属性」里看比例；大改过比例的图纸，标题栏「比例」要手动改成一致。",
               "材质写对了质量栏才有意义：树里材质未指定时 SW 默认按普通碳钢估算，不能用来下料。"]},
    {"id": "export", "title": "导出 PDF / DXF",
     "keywords": ["导出", "pdf", "dxf", "另存为", "存pdf", "发图", "打印"],
     "steps": ["PDF：文件 →「另存为」→ 保存类型选 PDF (*.pdf) → 选项里可勾「黑白」「按图纸比例」→ 保存。",
               "DXF：先选中要导出的视图/图纸，文件 →「另存为」→ 保存类型选 DXF (*.dxf) → 在「导出选项」里选导出图纸或所选实体 → 保存。",
               "下料用的板件轮廓 DXF 一般导出单件视图、按 1:1 输出，不要带图框标题栏。"]},
    {"id": "sheet_metal", "title": "钣金：基体法兰 → 边线法兰 → 平板型式（展开）",
     "keywords": ["钣金", "基体法兰", "薄片", "边线法兰", "斜接法兰", "褶边", "绘制的折弯", "褶边", "释放槽",
                  "折弯", "折弯半径", "折弯系数", "K因子", "k因子", "展开", "平板型式", "钣金展开", "折弯线",
                  "切口", "通风口", "转换到钣金"],
     "steps": ["基体法兰：先在基准面画好封闭草图（第一张草图贴原点、完全定义）→「钣金」→「基体法兰/薄片」→ 选草图/轮廓 → 填板厚（看预览箭头方向）→ 填折弯半径（常规 R ≥ 板厚）→ K 因子（冷轧钢 0.4~0.5，按厂内折弯表）→ ✓。注意：不要用「拉伸凸台」，那是普通实体不能展开。",
               "边线法兰：点「钣金 → 边线法兰」→ 选要折的边线 → 填法兰长度、角度（常用 90°）、法兰位置（材料内/外/折弯在外）→ 边角处理（撕裂/斜接/折弯）→ 释放槽 → ✓；长度太短会报错（直段至少约 2×板厚+折弯半径）。",
               "按草图线折：用「钣金 → 绘制的折弯」先画折弯线草图再折；连续折边可用「斜接法兰」；端口收边用「褶边」。",
               "展开核对：点「钣金 → 平板型式」→ 选固定面（选不参与折弯的大底板面）→ ✓ 生成展开；改过板厚/半径/K 因子后要右键平板型式压缩/解除压缩或重建刷新。",
               "下料：平板型式里「文件 → 另存为」选 DXF，导出选项选平板型式视图、1:1、只带外轮廓+折弯线（不要图框标题栏）。",
               "防 NG：孔边到折弯线 ≥ 2.5×板厚 + 折弯半径（长槽 ≥ 4×板厚 + 折弯半径），太近折弯会把孔拉成椭圆；可让 dfm_check 传 thickness_mm / bend_r_mm / hole_to_bend_mm 算。"]},
    {"id": "weldment", "title": "焊件：3D 草图骨架 → 结构构件 → 剪裁 → 焊缝/角撑板 → 切割清单",
     "keywords": ["焊件", "结构构件", "3d草图", "3D草图", "骨架", "方管", "矩形管", "角钢", "槽钢", "工字钢", "型材",
                  "剪裁", "延伸", "角撑板", "顶端盖", "端盖", "焊缝", "焊接", "切割清单", "焊件切割清单", "焊接件"],
     "steps": ["画骨架：「焊件」→「3D 草图」→ 用直线按图纸把每根型材的中心线画出来（同一平面内也可用普通草图）→ 标尺寸定位骨架（骨架长度就是型材下料长度）。",
               "结构构件：「焊件 → 结构构件」→ 左侧选 标准（如 GB/T 6728）/ 类型（方管、矩形管、角钢、槽钢、工字钢）/ 规格 → 在「组」里选骨架线段（同组线段要连续、共面；断开会被拆成多组）→ 调「找出基准点/角部处理」→ ✓。",
               "剪裁/延伸：「焊件 → 剪裁/延伸」→ 选 要剪裁的实体（次管端头）与 剪裁边界（主管面/基准面）→ 按需勾「允许延伸」→ ✓；原则：主管留长不剪，次管剪到主管表面；剪错删该剪裁特征重做。",
               "焊缝/角撑板/端盖：受力节点用「角撑板」选两型材相交面填厚度/等距；型材端口用「端盖」封板；「焊缝」点交接边选焊缝类型与焊脚（焊脚经验下限 ≥ 0.7×薄板厚，按 GB 50661 复核）——不要用拉伸画实体焊缝，否则切割清单重复统计。",
               "切割清单：特征树「切割清单」右键 →「更新」，核对每项规格/长度/数量（名称可改可读规格如 方管 40×40×3）；出工程图用「从零件制作工程图」→ 插入 → 表格 →「焊件切割清单表」+ 焊缝符号。",
               "单件下料：右键切割清单里的某一行 →「孤立」→ 另存 STEP/DXF；下料单以切割清单的长度/数量为准。"]},
]

RULE_GUIDE_HINTS = {
    "S-00": "先确认模板和单位 MMGS，再开始画。",
    "S-01": "第一张草图放上视基准面并贴原点。",
    "S-02": "对称件先画中心线，用镜像，不要两边各画一遍。",
    "S-03": "定位靠几何关系（重合/对称/垂直），别急着堆尺寸。",
    "S-04": "退出草图前必须完全定义（数字变黑）。",
    "S-05": "草图不许有交叉线、多余线段，否则拉伸失败。",
    "S-06": "构造线只作定位，不参与轮廓。",
    "F-01": "建模顺序：大形 → 孔槽 → 圆角 → 倒角 → 阵列。",
    "F-02": "拉伸先看方向箭头，深度单位是 mm。",
    "F-04": "圆角放最后做。",
    "H-01": "标准孔用异型孔向导，别用拉伸切除代替。",
    "H-03": "螺纹用装饰螺纹线表示，不画实体螺纹。",
    "H-04": "孔距 ≥1.5d，边距 ≥1.2d，盲孔留底。",
    "A-01": "装配第一个零件固定并与原点对齐。",
    "A-02": "配合顺序：重合 → 同心 → 距离/角度。",
    "A-04": "拖一拖看剩余自由度，再做干涉检查。",
    "D-01": "主视图选反映形状最多、符合工作位置的方向。",
    "D-03": "尺寸基准统一，封闭尺寸链留一个开口。",
    "D-05": "粗糙度、材料牌号、标准写全。",
    "SM-01": "钣金第一步用「基体法兰/薄片」，不是拉伸凸台。",
    "SM-02": "折弯半径不小于板厚，冷弯才不开裂。",
    "SM-03": "边线法兰：长度/角度/边角处理/释放槽一次定好。",
    "SM-04": "平板型式（展开）核对后再出 DXF 下料。",
    "SM-05": "孔边到折弯线 ≥ 2.5×板厚 + 折弯半径。",
    "W-01": "焊件先画 3D 草图骨架，再用结构构件生成型材。",
    "W-02": "结构构件按标准型材规格选，不手改截面。",
    "W-03": "剪裁/延伸：主管不剪，次管剪到主管表面。",
    "W-04": "焊缝用焊缝特征，节点加角撑板/端盖。",
    "W-05": "焊件出图前更新切割清单，图纸带切割清单表。",
}


# ======================================================================
# 二、口语需求 → 设计单（确定性解析，不依赖 LLM；缺什么就问什么，不编数）
# ======================================================================

_CN_NUM = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "单": 1, "双": 2}
_MAT_ALIASES = [("Q235B", "Q235B"), ("Q345B", "Q345B"), ("Q235", "Q235"), ("Q345", "Q345"),
                ("45钢", "45"), ("45#", "45"), ("45号钢", "45"), ("304不锈钢", "304"), ("304", "304"),
                ("316L", "316L"), ("316", "316")]
_NUM = r"(\d+(?:\.\d+)?)"


def _cn_int(tok):
    tok = (tok or "").strip()
    if tok.isdigit():
        return int(tok)
    return _CN_NUM.get(tok)


def _norm_txt(t):
    return (t or "").replace("，", ",").replace("；", ";").replace("：", ":").replace("（", "(") \
        .replace("）", ")").replace("×", "x").replace("X", "x").replace("＊", "x").replace("*", "x")


def parse_requirement(text):
    """把一句口语需求解析成设计单；缺关键尺寸就列问题，不瞎填。返回 dict。"""
    t = _norm_txt(text)
    tl = t.lower()
    raw = {"name": "bracket", "title": "", "material": None, "surface": "",
           "base": {"L": None, "W": None, "T": None, "holes": {"n": 0, "d": 0, "edge": 0}},
           "upright": {"W": None, "H": None, "T": None},
           "gusset": {"B": 0, "H": 0, "T": 0, "n": 0}, "notes": None}
    missing, notes_added = [], []

    # 材料
    mat_raw = None
    for pat, canon in _MAT_ALIASES:
        m = re.search(pat, text, flags=re.I)
        if m:
            mat_raw, raw_mat = canon, m.group(0)
            break
    if mat_raw:
        raw["material"] = mat_raw
    else:
        raw["material"] = "Q235B"
        notes_added.append("材料没提，按 Q235B 算（要换直接说）")

    # 表面处理
    surf_pool = ["热镀锌", "镀锌", "喷塑", "喷漆", "发黑", "阳极氧化", "本色", "不处理", "不镀锌"]
    for s in surf_pool:
        if s in t:
            if s in ("不处理", "本色", "不镀锌"):
                raw["surface"] = ""
            else:
                raw["surface"] = s
            break

    # 底板 L x W
    m = re.search(r"底板[^,;。]{0,14}?" + _NUM + r"\s*x\s*" + _NUM, t)
    if not m:
        m = re.search(_NUM + r"\s*x\s*" + _NUM + r"\s*(?:mm|毫米)?\s*(?:的)?\s*(?:L型|L形|T型|立式|卧式|安装|板式)*\s*(?:支架|支座|托架)", t, flags=re.I)
    if m:
        raw["base"]["L"], raw["base"]["W"] = float(m.group(1)), float(m.group(2))

    # 底板厚度 T
    m = re.search(r"底板[^,;。]{0,16}?(?:厚|厚度)\s*" + _NUM, t) or \
        re.search(r"底板[^,;。]{0,16}?" + _NUM + r"\s*(?:mm|毫米)?\s*厚", t) or \
        re.search(r"底板[^,;。]{0,16}?" + _NUM + r"\s*(?:mm|毫米)?\s*$", t)
    if m:
        raw["base"]["T"] = float(m.group(1))

    # 孔
    m = re.search(r"([一两二三四0-9])\s*个[^,;。]{0,14}?(?:孔)", t) or re.search(r"([一两二三四0-9])\s*个?\s*(?:安装孔|通孔|螺栓孔|孔)", t)
    if m and ("孔" in t):
        raw["base"]["holes"]["n"] = _cn_int(m.group(1)) or 0
    if raw["base"]["holes"]["n"]:
        m = re.search(r"(?:直径|孔径|φ|Φ|Ø|Ø|D\s*=?)\s*" + _NUM, t, flags=re.I)
        if m:
            raw["base"]["holes"]["d"] = float(m.group(1))
        m = re.search(r"(?:离|距|距离)[^,;。]{0,6}?边[^,;。]{0,4}?" + _NUM, t) or re.search(r"边距\s*" + _NUM, t)
        if m:
            raw["base"]["holes"]["edge"] = float(m.group(1))

    # 立板
    m = re.search(r"立板[^,;。]{0,20}?" + _NUM + r"\s*x\s*" + _NUM + r"\s*x\s*" + _NUM, t)
    if m:
        raw["upright"]["W"], raw["upright"]["H"], raw["upright"]["T"] = map(float, m.groups())
    else:
        m = re.search(r"立板[^,;。]{0,10}?" + _NUM + r"\s*x\s*" + _NUM + r"[^,;。]{0,10}?(?:厚|厚度)\s*" + _NUM, t)
        if not m:
            m = re.search(r"立板[^,;。]{0,10}?" + _NUM + r"\s*x\s*" + _NUM + r"[^,;。]{0,10}?" + _NUM + r"\s*(?:mm|毫米)?\s*厚", t)
        if m:
            raw["upright"]["W"], raw["upright"]["H"], raw["upright"]["T"] = map(float, m.groups())

    # 筋板
    m = re.search(r"([一两二0-9])\s*片[^,;。]{0,8}?" + _NUM + r"\s*x\s*" + _NUM + r"\s*x\s*" + _NUM + r"[^,;。]{0,8}?筋板", t)
    if m:
        raw["gusset"]["n"] = _cn_int(m.group(1)) or 0
        raw["gusset"]["B"], raw["gusset"]["H"], raw["gusset"]["T"] = map(float, m.groups()[1:])
    else:
        m = re.search(r"筋板[^,;。]{0,8}?" + _NUM + r"\s*x\s*" + _NUM + r"\s*x\s*" + _NUM, t)
        if m:
            mc = re.search(r"([一两二0-9])\s*片", t)
            raw["gusset"]["n"] = _cn_int(mc.group(1)) if mc else 1
            raw["gusset"]["B"], raw["gusset"]["H"], raw["gusset"]["T"] = map(float, m.groups())

    # 技术要求
    mn = re.search(r"技术要求[:：]?\s*(.+)$", t)
    if mn:
        parts = [x.strip(" 。.;；") for x in re.split(r"[;。]", mn.group(1)) if x.strip(" 。.;；")]
        raw["notes"] = parts or None

    # 缺项检查
    if raw["base"]["L"] is None or raw["base"]["W"] is None:
        missing.append("底板长×宽（例如 100x80）")
    if raw["base"]["T"] is None:
        missing.append("底板厚度（例如 8mm 厚）")
    if raw["base"]["holes"]["n"] and (not raw["base"]["holes"]["d"] or not raw["base"]["holes"]["edge"]):
        missing.append("孔的直径和离板边距离（例如 4 个直径 9 的孔离边 12）")
    if raw["upright"]["W"] is None:
        missing.append("立板 宽×高×厚（例如 100x60x8）")
    if raw["gusset"]["n"] and not (raw["gusset"]["B"] and raw["gusset"]["H"] and raw["gusset"]["T"]):
        missing.append("筋板 水平边×竖边×厚（例如 30x40x6）")

    res = {"ok": False, "missing": missing, "notes": notes_added, "raw": raw, "spec": None,
           "warnings": [], "summary": "", "name": ""}
    if missing:
        return res

    if raw["base"]["L"] and raw["base"]["W"] and not raw["title"]:
        raw["title"] = "L型安装支架 %gx%g" % (raw["base"]["L"], raw["base"]["W"])
        raw["name"] = "bracket_%dx%d" % (round(raw["base"]["L"]), round(raw["base"]["W"]))
    try:
        sp, warns = spec_mod.validate(raw)
    except spec_mod.SpecError as e:
        res["errors"] = e.errors
        return res
    res.update({"ok": True, "spec": sp, "warnings": warns, "summary": spec_summary(sp),
                "name": sp["name"]})
    return res


def spec_summary(spec):
    b, u, g = spec["base"], spec["upright"], spec["gusset"]
    h = b["holes"]
    holes = ("%d×φ%g 孔，孔心距板边 %g（孔距 %g×%g）" % (
        h["n"], h["d"], h["edge"], b["L"] - 2 * h["edge"], b["W"] - 2 * h["edge"])) if h["n"] else "无孔"
    return "\n".join([
        "设计单：%s（%s）" % (spec["title"], spec["name"]),
        "- 材料：%s，表面：%s" % (spec["material"], spec["surface"] or "未指定"),
        "- 底板：%g×%g×%g，%s" % (b["L"], b["W"], b["T"], holes),
        "- 立板：%g×%g×%g；筋板：%g×%g×%g ×%d 片" % (u["W"], u["H"], u["T"], g["B"], g["H"], g["T"], g["n"]),
        "- 技术要求：%s" % ("；".join(spec["notes"]) if spec["notes"] else "无"),
    ])


# ======================================================================
# 三、工具实现（供离线路由、LLM 工具调用、MCP 三种入口共用）
# ======================================================================

_TOOL_CACHE = {}


def tool_sw_status(args=None):
    """只读采集当前 SolidWorks 状态。"""
    try:
        from sw_conn import connect
        import sw_state
    except Exception as e:
        return {"ok": False, "text": "无法加载 SolidWorks 读取模块：%r" % (e,)}
    try:
        sw = connect()
    except Exception as e:
        return {"ok": False, "text": "连不上 SolidWorks（确认 SW 已启动并已登录）：%r" % (e,)}
    if sw is None:
        return {"ok": False, "text": "当前环境连不到 SolidWorks（非 Windows 或未启动）。"}
    try:
        st = sw_state.collect_state(sw)
    except Exception as e:
        return {"ok": False, "text": "读取状态失败：%r" % (e,)}
    if not st.get("doc"):
        return {"ok": True, "state": st,
                "text": "当前 SolidWorks 里没有打开任何文档（空白状态）。要新建零件：文件 → 新建 → gb_part 模板。"}
    doc = st["doc"]
    lines = ["当前文档：%s（%s，%s）" % (doc.get("name"), doc.get("type"), "已修改未保存" if doc.get("modified") else "已保存"),
             "- 路径：%s" % (doc.get("path") or "（未保存）")]
    sk = st.get("active_sketch")
    if sk:
        label = {"fully": "完全定义", "under": "欠定义（缺尺寸或几何关系）", "over": "过定义（尺寸/关系重复）",
                 "unknown": "未知"}.get(sk.get("status"), sk.get("status"))
        lines.append("- 正在编辑草图：%s，状态：%s" % (sk.get("name"), label))
    else:
        lines.append("- 当前没有处于编辑状态的草图")
    mod = st.get("module")
    minfo = st.get("module_info") or {}
    if mod == "sheet_metal":
        t, r, k = minfo.get("thickness_mm"), minfo.get("bend_radius_mm"), minfo.get("k_factor")
        lines.append("- 模块：钣金件（板厚 %s mm，折弯半径 %s，K=%s；法兰 %s 条、折弯特征 %s 个；平板型式 %s）" % (
            ("%g" % t) if t is not None else "未读到", ("R%g" % r) if r is not None else "未读到",
            ("%g" % k) if k is not None else "未读到", minfo.get("flanges"), minfo.get("bends"),
            "已建" if minfo.get("has_flat_pattern") else "未建"))
    elif mod == "weldment":
        lines.append("- 模块：焊件（结构构件 %s 根、剪裁/延伸 %s 处、角撑板 %s、端盖 %s、焊缝 %s、切割清单 %s）" % (
            minfo.get("members"), minfo.get("trims"), minfo.get("gussets"), minfo.get("end_caps"),
            minfo.get("weld_beads"), "有" if minfo.get("cut_list") else "无"))
    elif mod == "part" and minfo.get("has_3d_sketch"):
        lines.append("- 模块：普通零件，但已有 3D 草图（若要做焊件：焊件 → 结构构件）")
    feats = st.get("features") or []
    if feats:
        lines.append("- 特征树（%d 项）：%s" % (len(feats), "、".join(f.get("name", "") for f in feats[:15])))
    mass = st.get("mass")
    if mass:
        m = mass.get("mass_kg")
        lines.append("- 质量属性：%s kg，体积 %s m³" % (
            ("%.4f" % m) if m is not None else "?", ("%.6e" % mass.get("volume_m3")) if mass.get("volume_m3") is not None else "?"))
    sel = (st.get("selection") or {}).get("count") or 0
    lines.append("- 当前选中对象数：%d" % sel)
    return {"ok": True, "state": st, "text": "\n".join(lines)}


def _gb_rules():
    try:
        with open(os.path.join(ROOT, "rules", "sop_rules.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def manual_guide(topic):
    """按问题匹配：手动操作步骤库 + 规则标题 + 错误速查 + 孔规格/形位公差。"""
    t = _norm_txt(topic or "").lower()
    doc = _gb_rules()
    out, used = [], []

    # 1) 操作步骤库打分
    scored = []
    for g in GUIDE_LIBRARY:
        s = sum(3 for kw in g["keywords"] if kw.lower() in t)
        if s:
            scored.append((s, g))
    scored.sort(key=lambda x: -x[0])
    for s, g in scored[:2]:
        out.append("### %s\n" % g["title"] + "\n".join("%d. %s" % (i + 1, x) for i, x in enumerate(g["steps"])))
        used.append(g["id"])

    # 2) 错误速查
    for e in doc.get("error_quick") or []:
        kw = str(e.get("keyword", ""))
        if kw and kw.lower() in t:
            out.append("### 报错/症状：%s（%s）\n- 现象：%s\n- 常见原因：%s\n- 处理：%s\n- 相关规则：%s" % (
                e.get("id"), e.get("symptom"), e.get("symptom"), e.get("cause"), e.get("fix"), e.get("rule")))

    # 3) 规则标题命中
    for rid, r in (doc.get("rules") or {}).items():
        title = str(r.get("title", ""))
        toks = re.findall(r"[\u4e00-\u9fa5]{2,}", title)
        hit = sum(1 for tk in toks if len(tk) >= 2 and tk in t)
        if hit >= 2:
            hint = RULE_GUIDE_HINTS.get(rid, "")
            out.append("### 规则 %s｜%s\n- %s\n- 要点：%s" % (rid, title, r.get("stage", ""), hint or "按标题执行，详见规则库 rules/sop_rules.json"))

    # 4) GB 孔推荐
    mh = re.search(r"m\s*(\d+)", t)
    if mh:
        from rule_engine import gb_hole_recommend
        rec = gb_hole_recommend("M" + mh.group(1))
        if rec and rec.get("spec"):
            out.append("### %s 孔规格速查\n- 螺纹底孔：%s mm；通孔：%s mm；沉头：%s\n- 出处：%s" % (
                rec["spec"], rec.get("tap_drill_mm"), rec.get("clearance_mm"), rec.get("countersink_mm"), rec.get("source")))

    # 5) 形位公差
    if any(k in t for k in ("形位", "公差", "基准", "粗糙度", "gdt")):
        import dfm as dfm_mod
        cat = dfm_mod.gdt_catalog()
        syms = ["%s %s" % (s.get("symbol", ""), s.get("name", "")) for s in (cat.get("symbols") or [])]
        out.append("### GD&T 几何公差速查（%s）\n- 常用符号：%s\n- %s" % (
            cat.get("standard", ""), "；".join(syms[:16]), cat.get("drawing_prompt", "")))

    if not out:
        topics = "、".join(g["title"] for g in GUIDE_LIBRARY)
        return {"ok": False, "text": "没匹配到具体的操作步骤。可以这样问：「拉伸凸台怎么手动做」「工程图怎么带尺寸」「材质在哪写」「装配怎么加配合」「欠定义怎么办」。\n目前内置的手动指导主题：%s" % topics}

    head = "关于「%s」，手动操作步骤如下（SolidWorks 2023 中文界面）：\n" % (topic or "").strip()
    return {"ok": True, "text": head + "\n\n" + "\n\n".join(out), "matched": used}


def manual_plan(spec=None, text=None):
    """按设计单参数生成一份「手把手在人机界面里自己做」的分步方案（带具体数值）。"""
    if spec is None and text:
        p = parse_requirement(text)
        if not p.get("ok"):
            return {"ok": False, "text": "先把需求说全才能排手动步骤，还缺：%s" % "；".join(p.get("missing") or p.get("errors") or ["参数不合法"])}
        spec = p["spec"]
    if spec is None:
        return {"ok": False, "text": "需要 design spec 或口语需求文本"}
    b, u, g = spec["base"], spec["upright"], spec["gusset"]
    h = b["holes"]
    L, W, T = b["L"], b["W"], b["T"]
    steps = []
    steps.append("**准备**：文件 → 新建 → gb_part 模板，确认右下角单位 MMGS。")
    steps.append("**底板**：选上视基准面 → 草图绘制 → 中心矩形从原点拉出，标长 %g、宽 %g，矩形中心与原点重合（完全定义）→ 特征 → 拉伸凸台/基体，给定深度 %g mm。" % (L, W, T))
    if h["n"]:
        px, py = L - 2 * h["edge"], W - 2 * h["edge"]
        pos = ("孔心在 (±%g, ±%g)" % (px / 2, py / 2)) if h["n"] == 4 else ("孔心在 (±%g, 0)" % (px / 2))
        steps.append("**孔（%d×φ%g 通孔）**：在上表面草图或异型孔向导位置页，标孔心离板边 %g；%s；拉伸切除/异型孔向导选「完全贯穿」。验算孔距 = %g×%g。" % (
            h["n"], h["d"], h["edge"], pos, px, py))
    steps.append("**底板材质**：树里右键「材质 <未指定>」→ 编辑材料 → 自定义材料 gb_steel → 选 %s → 应用。（gb_steel.sldmat 需已放进 SW 自定义材料目录，缺了跟智能体说一声装库）" % spec["material"])
    steps.append("**立板（%g×%g×%g）**：新建零件，上视基准面草图画 %g×%g 矩形（宽×厚）→ 拉伸 %g mm；材质 %s。" % (
        u["W"], u["H"], u["T"], u["W"], u["T"], u["H"], spec["material"]))
    if g["n"]:
        steps.append("**筋板（%g×%g×%g ×%d 片）**：新建零件，前视基准面画直角三角形：水平直角边 %g、竖直直角边 %g，原点放直角顶点 → 拉伸厚度 %g mm；材质 %s。要 %d 片就做 1 个零件在装配里放 %d 个实例（或用镜像）。" % (
            g["B"], g["H"], g["T"], g["n"], g["B"], g["H"], g["T"], spec["material"], g["n"], g["n"]))
    steps.append("**装配**：新建 gb_assembly → 插入底板（第一个零件固定，与原点对齐）→ 插入立板：立板下表面贴底板上表面（距离配合 = 底板厚 %g；或重合贴面），宽度方向与底板居中重合，端面到基准端面距离按你图纸定位 → 插入筋板：底面贴底板上表面、侧面贴立板侧面，再用距离配合定沿长度方向位置（对称布置）。" % T)
    if g["n"]:
        steps.append("**检查**：按住左键拖零件应拖不动（全约束）；评估 → 干涉检查 → 计算，应 0 处（贴合面不算干涉时取消勾选「视重合为干涉」）。")
    steps.append("**工程图**：从零件制作工程图 → A3 模板 → 拖入前视/上视/右视 → 注解 → 模型项目 带出驱动尺寸（没带的回草图右键尺寸勾「为工程图标注」）→ 核对尺寸、填标题栏名称/比例 → 另存 PDF；板件轮廓另存 DXF 下料。")
    steps.append("**自检数值**：底板质量约 %.3f kg、立板约 %.3f kg、筋板约 %.3f kg（按 %s 密度 %g kg/m³ 估算，最终以 SW 质量属性为准）。" % (
        L * W * T * 1e-9 * spec["density_kg_m3"], u["W"] * u["H"] * u["T"] * 1e-9 * spec["density_kg_m3"],
        g["B"] * g["H"] / 2.0 * g["T"] * 1e-9 * spec["density_kg_m3"], spec["material"], spec["density_kg_m3"]))
    text_out = "手动制作步骤（%s，SolidWorks 2023 中文界面）：\n\n%s" % (spec["title"], "\n\n".join("%d. %s" % (i + 1, s) for i, s in enumerate(steps)))
    return {"ok": True, "text": text_out, "steps": steps, "spec": spec}


def dfm_check(params):
    import dfm as dfm_mod
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except Exception:
            return {"ok": False, "status": "needs_input",
                    "text": "params 需要 JSON 对象，如 {\"wall_mm\": 3, \"hole_d_mm\": 9, \"edge_dist_mm\": 12, \"hole_pitch_mm\": 76}"}
    if not isinstance(params, dict):
        return {"ok": False, "status": "needs_input", "text": "params 需要 dict"}
    rep = dfm_mod.check_params(params)
    return {"ok": "error" not in rep, "status": rep.get("status", "ok" if "error" not in rep else "needs_input"),
            "risk": rep.get("risk"), "report": rep, "text": dfm_mod.render_md(rep)}


def gdt_lookup(query=""):
    import dfm as dfm_mod
    cat = dfm_mod.gdt_catalog()
    syms = cat.get("symbols") or []
    q = (query or "").strip()
    if q:
        hit = [s for s in syms if q in json.dumps(s, ensure_ascii=False)]
        syms = hit or syms
    lines = ["# GD&T 几何公差速查（%s）" % cat.get("standard", ""), ""]
    for s in syms[:24]:
        lines.append("- %s　%s　%s" % (s.get("symbol", ""), s.get("name", ""), s.get("desc") or s.get("note") or s.get("usage") or ""))
    if cat.get("drawing_prompt"):
        lines += ["", "标注提示：" + str(cat["drawing_prompt"])]
    if cat.get("note"):
        lines += ["", "> " + str(cat["note"])]
    return {"ok": True, "text": "\n".join(lines)}


def kb_search(query="", standard="", cat="", entry_id="", limit=8):
    """检索机械制图与 SOLIDWORKS 自动化知识库（knowledge/kb.json，确定性纯本地）。"""
    kb_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "knowledge")
    if kb_dir not in sys.path:
        sys.path.insert(0, kb_dir)
    import kb_search as _kb
    data = _kb.load()
    rows = _kb.search(data, query, standard, cat, entry_id)
    total = len(rows)
    rows = rows[:max(1, int(limit or 8))]
    ents = data.get("entries") or []
    rev = sum(1 for e in ents if e.get("review_status") == "reviewed")
    pend = sum(1 for e in ents if e.get("review_status") not in ("reviewed", "revoked"))
    lines = ["# 知识库检索：命中 %d 条（显示 %d 条）" % (total, len(rows)),
             "（知识库审核状态：已人工审核 %d / 待人工复核 %d；待复核条目仅作参考，不算已审核依据）" % (rev, pend), ""]
    for e in rows:
        lines.append(_kb.format_entry(e))
        lines.append("")
    return {"ok": True, "total": total, "entries": rows,
            "review_status": {"reviewed": rev, "pending": pend},
            "text": "\n".join(lines) if rows else "未命中；可试试 --list 或更短的关键词。"}


def preflight_check(params=None):
    """出图前合规预检（GB/T 14689/14690/14691/14692、孔边距、焊脚、焊接方法、密度）。"""
    kb_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "knowledge")
    if kb_dir not in sys.path:
        sys.path.insert(0, kb_dir)
    import preflight as _pf
    r = _pf.check(params or {})
    lines = ["# 出图前合规预检：%s（%d/%d）" % (
        "PASS" if r["ok"] else "FAIL", r["pass"], len(r["checks"])), ""]
    for c in r["checks"]:
        lines.append("- %s %s [%s] %s" % (
            "PASS" if c["ok"] else "FAIL", c["code"], c["std"], c["detail"]))
    return dict(r, status="ok" if r["ok"] else "needs_input", text="\n".join(lines))


def capability_matrix(query=""):
    """查能力矩阵：每个工具的 verified/stable/pilot/blocked 等级与证据、明确不支持的边界。"""
    m = capabilities.matrix()
    return {"ok": True, "status": "ok", "counts": m["counts"], "blocked": m["blocked"],
            "text": capabilities.render_text(m, query)}


def tolerance_chain_check(chain=None):
    """尺寸链/公差累积计算（极值法 + 均方根法，确定性数学）。"""
    import tolerance_chain as tc
    if isinstance(chain, str):
        try:
            chain = json.loads(chain)
        except Exception as e:
            return {"ok": False, "status": "needs_input", "text": "尺寸链 JSON 解析失败：%s" % e}
    if chain is None:
        return {"ok": False, "status": "needs_input",
                "text": "需要尺寸链对象：{\"name\":\"...\",\"links\":[{\"name\":\"A\",\"nominal\":40,\"tol_plus\":0.05,\"tol_minus\":0.05,\"dir\":1}],\"total\":可选}"}
    r = tc.check(chain)
    return dict(r, text=tc.render_text(r))


def fits_check(designation="", size=None, hole="", shaft="", basis="", fit_type="", min_mm=None, max_mm=None):
    """极限与配合查表（V3.2）：ISO 286-1:2010 / GB/T 1800.1 已验证子集，算偏差/间隙/过盈或推荐候选配合。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import fits_check as fc
    if designation or (hole and shaft):
        payload = {"designation": designation, "hole": hole, "shaft": shaft, "size": size}
    elif basis or fit_type:
        payload = {"basis": basis, "type": fit_type, "size": size, "min_mm": min_mm, "max_mm": max_mm}
    else:
        payload = {}
    r = fc.check(payload)
    return dict(r, text=fc.render_text(r))


def step_verify(file_path="", expect=None, tol_mm=0.05):
    """STEP 独立复测（V3.2）：隔离 venv 的 SimpleCADAPI/OCP 子进程只读重开 STEP，量测并与期望比对。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import step_verify as sv
    r = sv.verify(file_path, expect=expect, tol_mm=tol_mm)
    return dict(r, text=sv.render_text(r))


def contract_verify(out_dir="", spec=None):
    """交付契约复测（V3.2）：独立子进程重开下料 DXF，按设计单契约逐项实测比对（fail-closed）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import contract_verify as cv
    if isinstance(spec, str):
        if os.path.isfile(spec):
            with open(spec, "r", encoding="utf-8") as f:
                spec = json.load(f)
        else:
            try:
                spec = json.loads(spec)
            except Exception as e:
                return {"ok": False, "status": "needs_input", "text": "spec 解析失败：%s" % e}
    r = cv.verify_dir(out_dir, spec=spec)
    return dict(r, text=cv.render_text(r))


def drawing_edit(file_path="", plan=None, out_path=None, dry_run=False):
    """图纸改图守卫（V3.2）：按白名单计划改 DXF 副本，受保护图层强制不动，返回修订对比。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import drawing_edit as de
    r = de.check_plan(file_path, plan) if dry_run else de.apply_plan(file_path, plan, out_path or None)
    return dict(r, text=de.render_text(r))


def solid_metrics(file_path="", expect=None, tol_mm=0.05, tol_rel=0.005):
    """实体数值硬校验（V3.3，CADSmith 借鉴）：先量包围盒/体积/面数/实体有效性，数值门不过不许往下走。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import solid_metrics as sm
    if isinstance(expect, str):
        try:
            expect = json.loads(expect) if expect.strip() else None
        except Exception as e:
            return {"ok": False, "status": "needs_input", "code": "NEEDS_INPUT", "text": "expect 解析失败：%s" % e}
    r = sm.check(file_path, expect=expect, tol_mm=tol_mm, tol_rel=tol_rel)
    return dict(r, text=sm.render_text(r))


def role_review(out_dir="", spec=None, step_path="", max_rounds=2):
    """五角色评审链（V3.3，Multi-Agent-CAD 借鉴）：规划/几何/实现/修复/独立评判，中间产物与修复历史可审计。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import role_review as rr
    if isinstance(spec, str):
        if os.path.isfile(spec):
            with open(spec, "r", encoding="utf-8") as f:
                spec = json.load(f)
        else:
            try:
                spec = json.loads(spec)
            except Exception as e:
                return {"ok": False, "status": "needs_input", "code": "NO_SPEC", "text": "spec 解析失败：%s" % e}
    r = rr.review(out_dir, spec=spec, step_path=step_path or None, max_rounds=max_rounds)
    return dict(r, text=rr.render_text(r))


def kb_provenance(entry_id=""):
    """知识库来源指纹与人工审核状态核验（V3.1）。"""
    kb_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "knowledge")
    if kb_dir not in sys.path:
        sys.path.insert(0, kb_dir)
    import provenance
    r = provenance.verify()
    if entry_id:
        kb = provenance._load()
        e = next((x for x in kb.get("entries") or [] if x.get("id") == entry_id), None)
        r["entry"] = e
    r.setdefault("status", "ok" if r.get("ok") else "failed")
    text = "# 知识库来源核验：%s\n%s" % ("通过" if r.get("ok") else "不通过", r.get("detail"))
    if r.get("mismatch"):
        text += "\n指纹不符（内容被改过）：%s" % "、".join(r["mismatch"][:10])
    if r.get("unstamped"):
        text += "\n未打标条目：%s" % "、".join(str(x) for x in r["unstamped"][:10])
    text += "\n人工审核：python knowledge/provenance.py approve <条目id> --by <审核人>（未审核条目只作参考）"
    r["text"] = text
    return r


def check_drawing(file_path, truth=None, extra=None):
    if not file_path or not os.path.isfile(file_path):
        return {"ok": False, "status": "needs_input", "text": "文件不存在：%s（给 PDF 或 DXF 的完整路径）" % file_path}
    import drawing_check
    rep = drawing_check.check(file_path, truth, extra=extra)
    md = drawing_check.render_md(rep)
    cnt = rep.get("summary") or {}
    return {"ok": True, "status": rep.get("status", "ok"), "overall": rep.get("summary", {}).get("status"),
            "count": cnt, "extra": (rep.get("extra_checks") or {}).get("status"), "text": md[:6000]}


def install_material_lib():
    """把随附 gb_steel.sldmat 装进 SW 自定义材料目录（覆盖前备份）。"""
    import materials as mat_mod
    r = mat_mod.install_library()
    if not r.get("ok"):
        return {"ok": False, "text": "安装失败：%s" % r.get("error")}
    if not r.get("installed"):
        return {"ok": True, "text": "gb_steel 材料库已在 SW 自定义材料目录（%s），不需要再装。" % mat_mod.SW_CUSTOM_DIR}
    return {"ok": True, "text": "已安装 gb_steel.sldmat 到 %s%s" % (
        mat_mod.SW_CUSTOM_DIR, ("；覆盖前已备份旧文件：%s" % r["backup"]) if r.get("backup") else "")}


def read_report(out_dir):
    if not out_dir:
        return {"ok": False, "text": "需要输出目录路径"}
    pj = os.path.join(out_dir, "report.json")
    pm = os.path.join(out_dir, "report.md")
    if not os.path.isfile(pj):
        return {"ok": False, "text": "该目录没有 report.json：%s" % out_dir}
    with open(pj, "r", encoding="utf-8") as f:
        rep = json.load(f)
    import ai_bridge
    ds = None
    dsp = os.path.join(out_dir, "delivery_status.json")
    if os.path.isfile(dsp):
        try:
            ds = json.load(open(dsp, "r", encoding="utf-8"))
        except Exception:
            ds = None
    txt = result_summary(rep) + "\n\n完整报告：%s" % pm
    if ds:
        txt += "\n交付状态：%s%s｜风险分 %s/100（%s）" % (
            ds.get("status"), ("（%s）" % ds.get("code")) if ds.get("code") else "",
            (ds.get("risk") or {}).get("score"), (ds.get("risk") or {}).get("level"))
    return {"ok": True, "status": rep.get("status") or (ds or {}).get("status") or "ok",
            "digest": ai_bridge._digest(rep), "report_md": pm, "delivery": ds, "text": txt}


def list_outputs(root=None):
    root = root or DEFAULT_OUT_ROOT
    if not os.path.isdir(root):
        return {"ok": False, "text": "输出根目录不存在：%s" % root}
    lines = ["已有输出（%s）：" % root]
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        if os.path.isdir(d):
            md = os.path.join(d, "report.md")
            ts = datetime.datetime.fromtimestamp(os.path.getmtime(d)).strftime("%m-%d %H:%M")
            lines.append("- %s  [%s]%s" % (name, ts, "" if os.path.isfile(md) else "  (无 report.md)"))
    return {"ok": True, "text": "\n".join(lines)}


def result_summary(report):
    """把 runner 报告压成一段确定性的中文汇报（不靠 LLM 也能读）。"""
    s = report.get("spec") or {}
    lines = []
    ok = not (report.get("errors") or [])
    lines.append("流水线结果：%s（耗时 %.1f s）" % ("全部通过，0 错误" if ok else "有 %d 个错误" % len(report["errors"]), report.get("elapsed_s") or 0))
    if report.get("status"):
        rk = report.get("risk") or {}
        lines.append("交付状态：%s%s" % (report["status"], (
            "｜风险分 %s/100（%s）" % (rk.get("score"), rk.get("level"))) if rk else ""))
    cv = report.get("contract_verify")
    if cv:
        lines.append("交付契约复测：%s（%s/%s 项通过）%s" % (
            cv.get("status"), cv.get("passed"), len(cv.get("checks") or []),
            ("：" + cv["detail"]) if cv.get("status") != "ok" and cv.get("detail") else ""))
    lines.append("设计单：%s，材料 %s" % (s.get("title"), s.get("material")))
    parts = report.get("parts") or {}
    for k, label in (("base", "底板"), ("upright", "立板"), ("gusset", "筋板")):
        p = parts.get(k)
        if not p:
            lines.append("- %s：缺失" % label)
            continue
        mat = p.get("material_applied") or {}
        bb = p.get("bbox_mm") or []
        if len(bb) == 6:
            ext = sorted([abs(bb[3] - bb[0]), abs(bb[4] - bb[1]), abs(bb[5] - bb[2])], reverse=True)
            dims_txt = "外形 %g×%g×%g mm" % (ext[0], ext[1], ext[2])
        else:
            dims_txt = "外形 %s" % bb
        lines.append("- %s %s，材质 %s，质量 %s kg，包围盒/体积校验%s" % (
            label, dims_txt,
            mat.get("name") or "未写入",
            ("%.4f" % mat["mass_kg"]) if mat.get("mass_kg") else "?",
            "通过" if (p.get("bbox_ok") and p.get("volume_ok")) else "不通过"))
    asm = report.get("assembly") or {}
    if asm:
        mates = asm.get("mates") or []
        inter = asm.get("interference") or {}
        lines.append("- 装配：%d 个部件，配合 %d 条（%s），实例原点%s，干涉检查 %s，体积校验%s" % (
            len(asm.get("added") or []), len(mates),
            "全部生效" if asm.get("mates_ok") else "有失败",
            "一致" if asm.get("origins_ok") else "不一致",
            ("%d 处" % inter.get("count")) if inter.get("checked") else "未执行",
            "通过" if asm.get("volume_ok") else "不通过"))
    drws = [d for d in (report.get("drawings") or []) if not d.get("error")]
    if drws:
        lines.append("- 工程图 %d 张：%s" % (len(drws), "；".join(
            "%s（视图 %s，缩放 %s，自动尺寸 %s）" % (d.get("label"), (d.get("layout") or {}).get("views"),
                                             (d.get("layout") or {}).get("scale"), d.get("dims_total")) for d in drws)))
    cl = report.get("cutlist") or {}
    if cl:
        lines.append("- 下料：%d 件，合计 %.4f kg，DXF %s" % (
            len(cl.get("items") or []), cl.get("total_kg") or 0,
            "全部生成" if all(i.get("dxf_ok") for i in (cl.get("items") or [])) else "有失败"))
    if report.get("warnings"):
        lines.append("- 提醒：" + "；".join(report["warnings"]))
    if report.get("errors"):
        lines.append("- 错误：" + "；".join(report["errors"]))
    out_dir = report.get("out_dir") or ""
    lines.append("输出目录：%s" % out_dir)
    lines.append("报告：%s" % os.path.join(out_dir, "report.md"))
    return "\n".join(lines)


def run_pipeline(spec=None, spec_path=None, out_dir=None, do_drawings=True, confirmed=False, runner_fn=None):
    """自动化入口：未经确认（confirmed 不为 True）只回确认清单，绝不建模。"""
    sp = None
    if spec is not None:
        try:
            sp, warns = spec_mod.validate(spec)
        except spec_mod.SpecError as e:
            return {"ok": False, "status": "needs_input", "stage": "validate", "text": "设计单校验不通过，未建模：" + "；".join(e.errors)}
    elif spec_path:
        if not os.path.isfile(spec_path):
            return {"ok": False, "status": "needs_input", "stage": "validate", "text": "设计单文件不存在：%s" % spec_path}
        try:
            sp, warns = spec_mod.load(spec_path)
        except Exception as e:
            return {"ok": False, "status": "needs_input", "stage": "validate", "text": "设计单校验不通过，未建模：%s" % e}
    else:
        return {"ok": False, "status": "needs_input", "stage": "validate", "text": "需要 design spec 或 spec_path"}
    if not confirmed:
        return {"ok": False, "status": "needs_input", "stage": "confirm", "need_confirm": True, "spec": sp,
                "text": "这一步会在 SolidWorks 里真实建模出图，需要你本人确认后才执行。\n" + spec_summary(sp) +
                        "\n确认请明确回复「确认」（工具侧传 confirmed=true）；不确认就什么都不动。"}
    if spec is not None:
        os.makedirs(os.path.dirname(AGENT_SPEC_PATH), exist_ok=True)
        with open(AGENT_SPEC_PATH, "w", encoding="utf-8") as f:
            json.dump(sp, f, ensure_ascii=False, indent=1)
        spec_path = os.path.abspath(AGENT_SPEC_PATH)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.abspath(out_dir or os.path.join(DEFAULT_OUT_ROOT, "%s_%s" % (sp["name"], ts)))
    # V3.1 审批审计链：用户明确确认后先落 approval.json（绑定设计单指纹），runner 会复核指纹
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "approval.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"mode": "chat_confirmed", "confirmed": True, "confirmed_by": "user_chat",
                       "confirmed_at": datetime.datetime.now().isoformat(timespec="seconds"),
                       "spec_sha256": trust.sha256_obj(sp),
                       "spec_path": os.path.abspath(spec_path) if spec_path else None},
                      f, ensure_ascii=False, indent=1)
    except Exception as e:
        return {"ok": False, "status": "failed", "stage": "approval", "text": "审批记录写入失败：%r" % (e,)}
    if runner_fn is None:
        import runner as runner_mod
        runner_fn = runner_mod.run
    t0 = time.time()
    try:
        report = runner_fn(spec_path, out_dir, do_drawings=do_drawings)
    except Exception as e:
        traceback.print_exc()
        if trust.is_sw_unavailable(e):
            # deck_only 降级：SW 不在线 → 只给手动步骤，不建模不出图，不伪造通过
            try:
                mp = manual_plan(spec=sp)
                steps = mp.get("text") or ""
            except Exception:
                steps = ""
            return {"ok": False, "status": "deck_only", "code": "SW_UNAVAILABLE", "stage": "run",
                    "out_dir": out_dir,
                    "text": "连不上 SolidWorks，本次降级为 deck_only（只给手动步骤，未建模、未出图、未伪造成功）：%s\n%s" % (e, steps)}
        return {"ok": False, "status": "failed", "stage": "run", "text": "流水线执行异常：%r" % (e,)}
    import ai_bridge
    try:
        digest = ai_bridge._digest(report)
    except Exception:
        digest = {}
    ok = not (report.get("errors") or [])
    rk = report.get("risk") or {}
    return {"ok": ok, "status": report.get("status") or trust.from_bool(ok), "stage": "done",
            "out_dir": report.get("out_dir") or out_dir,
            "report_md": os.path.join(report.get("out_dir") or out_dir, "report.md"),
            "digest": digest, "errors": report.get("errors") or [], "warnings": report.get("warnings") or [],
            "risk": {"score": rk.get("score"), "level": rk.get("level"), "blocking": rk.get("blocking")} if rk else None,
            "elapsed_s": round(time.time() - t0, 1), "text": result_summary(report)}


def cad_build(plan=None, out_path="", mock=False):
    """工具：SolidWorks 特征建模总线（新建零件，按特征清单逐特征回读）。"""
    import sw_build
    if plan is None:
        return {"ok": False, "status": "needs_input", "text": "缺少 plan（{features:[...]} 特征清单）"}
    return sw_build.build_part(plan, out_path, mock=bool(mock))


def sw_export(file_path="", fmt="", out_path=None, mock=False):
    """工具：零件导出 STEP/IGES/STL（装配体拒绝并给替代路径）。"""
    import sw_export as _m
    return _m.export_file(file_path, fmt, out_path, mock=bool(mock))


def drawing_annotate(file_path="", ops=None, out_path=None, mock=False):
    """工具：工程图副本追加标注/表格（不覆盖原图）。"""
    import sw_drawing
    return sw_drawing.annotate_drawing(file_path, ops if ops is not None else [], out_path, mock=bool(mock))


def assembly_op(file_path="", ops=None, out_path=None, mock=False):
    """工具：装配体副本操作（原生爆炸视图）。"""
    import sw_assembly
    return sw_assembly.assembly_op(file_path, ops if ops is not None else [], out_path, mock=bool(mock))


def sw_addins(action="list", target="", mock=False):
    """工具：SolidWorks 模块/插件盘点与显式加载。"""
    import addin_bridge
    return addin_bridge.tool_sw_addins(action, target, mock=bool(mock))


def sheetmetal_build(spec=None, out_path="", mock=False):
    """工具：钣金自动建模（基体法兰 + 0..4 条边线法兰，新建零件保存新文件）。"""
    import sw_sheetmetal
    if spec is None:
        return {"ok": False, "status": "needs_input", "text": "缺少 spec（{thickness, bend_radius, plane, rect, flanges}）"}
    return sw_sheetmetal.sheetmetal_build(spec, out_path, mock=bool(mock))


def weldment_build(spec=None, out_path="", mock=False):
    """工具：焊件自动建模（矩形草图 → 焊件 + 结构构件，新建零件保存新文件）。"""
    import sw_weldment
    if spec is None:
        return {"ok": False, "status": "needs_input", "text": "缺少 spec（{profile, plane, rect, corner, angle}）"}
    return sw_weldment.weldment_build(spec, out_path, mock=bool(mock))


def motion_sim(file_path="", spec=None, out_path=None, mock=False):
    """工具：装配体副本 Motion 运动算例（引力 + 恒速马达 → 设时长 → 计算 → 读结果）。"""
    import sw_motion
    return sw_motion.motion_sim(file_path, spec if spec is not None else {}, out_path, mock=bool(mock))


def agent_help(args=None):
    return {"ok": True, "text": "\n".join([
        "我是 SolidWorks 设计助手（自建智能体），定位是 AI 设计辅助人工作图：",
        "1) 问现状：「我现在草图什么状态」「模型质量多少」→ 只读查 SolidWorks 当前状态。",
        "2) 问操作：「拉伸凸台怎么手动做」「工程图怎么带尺寸」「材质在哪写」「欠定义怎么办」「M8 孔多大」→ 给分步手动指导。",
        "3) 要自动化：直接说「要一个 120x80 的 L 型支架：底板 10 厚，四个 φ11 孔离边 15，立板 120x70x10，一片 40x50x8 筋板，材料 Q345B，热镀锌」→ 解析成设计单 → 列清单等你确认 → 回复「确认」才建模出图。",
        "4) 要手动做：同一句需求后面加「手动做」→ 按你的尺寸给一份手把手步骤，你在 SW 里自己画。",
        "5) 要体检：把 PDF/DXF 路径发我「帮我检查这张图」，或给 DFM 参数（壁厚/孔径/边距/孔距）查防 NG。",
        "6) 查产物：「有哪些输出」「读一下某某目录的报告」。",
        "7) 查制图标准与知识库：「焊缝符号怎么标」「GB/T 324」「孔边距要求」→ kb_search；给参数做出图前合规预检 → preflight_check。",
        "8) 查能力等级与边界：「这个系统能做什么/哪些不能做」→ capability_matrix（verified/stable/pilot/blocked 四级标签；blocked 能力返回 CAPABILITY_GAP，不谎报成功）。",
        "9) 算公差链：「A 40±0.05、B 30±0.03、槽宽 4±0.02 减环，总长公差多少」→ tolerance_chain_check（极值法+均方根法+蒙特卡洛+灵敏度排序）；查知识库来源指纹与人工审核状态 → kb_provenance。",
        "10) 查配合：「φ50 H7/g6 间隙多少」「基孔制间隙配合 φ25 要 0.01~0.06 选什么」→ fits_check（ISO 286-1:2010 已验证子集，超出范围直接拒绝不猜）。",
        "11) 复核与改图：STEP 独立复测 → step_verify；输出目录交付契约复测 → contract_verify；DXF 按计划改副本（不动受保护图层与原图）→ drawing_edit。",
        "12) 实体数值门与五角色评审：STEP 实体先量数值（包围盒/体积/面数/实体有效性，数值不过不许往下走，视觉评审仍 blocked）→ solid_metrics；对输出目录做「规划/几何/实现/修复/独立评判」五角色可审计评审（落 role_review/ 中间产物 + 修复历史）→ role_review。",
        "13) 特征建模/补标/爆炸/导出/插件：cad_build 按特征清单新建零件（拉伸/切除/旋转/圆角/倒角/抽壳/线性阵列/镜像/属性/配置）；drawing_annotate 在图纸副本追加技术要求/形位公差框/粗糙度/焊接符号/BOM/球标/$PRPSHEET 标题栏字段；assembly_op 在装配体副本建原生爆炸视图；sw_export 导零件 STEP/IGES/STL（装配体拒绝自动导）；sw_addins 盘点/显式加载已装插件（求解器需许可，未接入）。",
        "14) 钣金/焊件/运动仿真：sheetmetal_build 新建钣金零件（基体法兰矩形+板厚+折弯半径，可加 0..4 条边线法兰，自动带平板型式）；weldment_build 新建焊件零件（矩形草图+焊件轮廓库 sldlfp 与配置名 → 结构构件组，输出实体数/体积）；motion_sim 在装配体副本做 Motion 运动算例（引力+恒速旋转/直线马达 → 设时长 → 计算 → 读 GetResults 是否过期，保存后重开读回运动要素）。",
        "未确认前不会动 SolidWorks；自动建模范围目前是「底板+立板+1~2 片三角筋板」这一种板式支架。",
    ])}


# ======================================================================
# 四、工具注册表（MCP / LLM function calling 用同一份 schema）
# ======================================================================

TOOL_SPECS = [
    {"name": "agent_help", "fn": agent_help, "description": "列出智能体能做什么、怎么提问。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "sw_status", "fn": tool_sw_status, "description": "只读查询 SolidWorks 当前状态：打开的文档、正在编辑的草图及完全/欠定义状态、特征树、质量、选中对象。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "manual_guide", "fn": lambda topic="": manual_guide(topic),
     "description": "SolidWorks 手动操作指导：按问题给分步步骤（新建零件/草图/拉伸/打孔/材质/装配配合/干涉检查/工程图/带尺寸/标题栏/导出），也含报错速查、GB 孔规格、GD&T 速查。",
     "parameters": {"type": "object", "properties": {"topic": {"type": "string", "description": "用户的问题原文"}}, "required": ["topic"]}},
    {"name": "manual_plan", "fn": lambda spec=None, text=None: manual_plan(spec, text),
     "description": "按具体设计单或口语需求，生成带数值的手把手手动制作步骤（底板/孔/立板/筋板/装配/工程图）。",
     "parameters": {"type": "object", "properties": {"text": {"type": "string", "description": "口语需求原文"}, "spec": {"type": "object", "description": "设计单对象（可选）"}}}},
    {"name": "parse_requirement", "fn": lambda text="": (lambda r: dict(r, ok=r.get("ok"), status=("ok" if r.get("ok") else "needs_input"), text=(spec_summary(r["spec"]) + ("\n提醒：" + "；".join((r.get("warnings") or []) + (r.get("notes") or [])) if (r.get("warnings") or r.get("notes")) else "") if r.get("ok") else "需求还缺信息，请补充：" + "；".join(r.get("missing") or r.get("errors") or []))))(parse_requirement(text)),
     "description": "把用户口语需求解析成板式支架设计单（确定性解析，不编数）：返回是否完整、缺什么、设计单摘要。只草拟，不建模。",
     "parameters": {"type": "object", "properties": {"text": {"type": "string", "description": "用户的原始需求描述"}}, "required": ["text"]}},
    {"name": "run_pipeline", "fn": run_pipeline,
     "description": "自动化建模出图：SolidWorks 真实建模 → 写材质 → 装配配合 → 干涉检查 → 4 张工程图 → 下料 DXF → 报告。硬门禁：confirmed 不为 true 时只返回确认清单不执行；必须先让用户看过设计单并明确确认才传 confirmed=true。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "设计单对象（parse_requirement 的结果里拿，或用户自己给的）"},
         "spec_path": {"type": "string", "description": "设计单 JSON 文件路径（与 spec 二选一）"},
         "out_dir": {"type": "string", "description": "输出目录（可选）"},
         "do_drawings": {"type": "boolean", "description": "是否出工程图，默认 true"},
         "confirmed": {"type": "boolean", "description": "用户已明确确认才传 true"}}, "required": ["confirmed"]}},
    {"name": "check_drawing", "fn": lambda file_path="", truth=None: check_drawing(file_path, truth),
     "description": "检查工程图 PDF/DXF：提取尺寸数字/标题栏做 12 项体检，返回报告。",
     "parameters": {"type": "object", "properties": {"file_path": {"type": "string", "description": "PDF 或 DXF 的完整路径"},
                                                              "truth": {"type": "object", "description": "期望尺寸（可选）"}}, "required": ["file_path"]}},
    {"name": "dfm_check", "fn": dfm_check,
     "description": "防 NG 设计参数体检（壁厚/孔径/边距/孔距/圆角），只提示不改模型。",
     "parameters": {"type": "object", "properties": {"params": {"type": "object", "description": "如 {wall_mm, hole_d_mm, edge_dist_mm, hole_pitch_mm, fillet_r_mm}", "properties": {}}}, "required": ["params"]}},
    {"name": "gdt_lookup", "fn": lambda query="": gdt_lookup(query),
     "description": "GD&T 几何公差速查（符号、基准规则、标注提示）。",
     "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "关键词（可选）"}}}},
    {"name": "kb_search", "fn": lambda query="", standard="", cat="", entry_id="", limit=8: kb_search(query, standard, cat, entry_id, limit),
     "description": "检索机械制图国标（GB/T 图幅/比例/图线/尺寸/公差/焊缝/螺纹）与 SOLIDWORKS 官网功能、COM API、实测经验知识库。出图前先查。",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "关键词，如 焊缝 / 配合 / 孔 / DXF"},
         "standard": {"type": "string", "description": "标准号片段，如 GB/T 324"},
         "cat": {"type": "string", "description": "分类：国标 / SOLIDWORKS官网 / API / 实测经验"},
         "entry_id": {"type": "string", "description": "条目 id，如 GB-T-324"},
         "limit": {"type": "integer", "description": "最多显示条数，默认 8"}}}},
    {"name": "preflight_check", "fn": lambda params=None: preflight_check(params),
     "description": "出图前合规预检：按 GB/T 14689/14690/14691/14692、孔边距≥1.5d、角焊焊脚 K、焊接方法代号、钢材密度做确定性检查，只提示不改模型。",
     "parameters": {"type": "object", "properties": {"params": {"type": "object", "description": "如 {sheet: A1, scale: 1:10, hole_d: 18, hole_edge_clear: 35.5, weld_k: 6, thin_plate_t: 12, weld_method: 135, density: 7850, first_angle: true}", "properties": {}}}, "required": ["params"]}},
    {"name": "read_report", "fn": read_report,
     "description": "读取某个输出目录的流水线报告摘要。",
     "parameters": {"type": "object", "properties": {"out_dir": {"type": "string", "description": "流水线输出目录"}}, "required": ["out_dir"]}},
    {"name": "list_outputs", "fn": list_outputs,
     "description": "列出流水线已有的输出目录。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "install_material_lib", "fn": lambda: install_material_lib(),
     "description": "把随附 gb_steel.sldmat 材质库安装到 SolidWorks 自定义材料目录（覆盖前备份）。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "capability_matrix", "fn": lambda query="": capability_matrix(query),
     "description": "能力矩阵：列出每个工具的证据等级（verified/stable/pilot/blocked）与限制，以及明确不支持的 blocked 能力（返回 CAPABILITY_GAP，不谎报成功）。",
     "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "关键词过滤（可选）"}}}},
    {"name": "tolerance_chain_check", "fn": lambda chain=None: tolerance_chain_check(chain),
     "description": "尺寸链/公差累积计算：极值法与均方根法，输入 {name, links:[{name, nominal, tol_plus, tol_minus, dir(1增环/-1减环)}]}，缺字段列清单不编数。",
     "parameters": {"type": "object", "properties": {"chain": {"type": "object", "description": "尺寸链对象"}}}},
    {"name": "kb_provenance", "fn": lambda entry_id="": kb_provenance(entry_id),
     "description": "知识库来源核验：每条国标条目的内容 SHA256 指纹与人工审核状态（已审核/待人工复核/被改过）。",
     "parameters": {"type": "object", "properties": {"entry_id": {"type": "string", "description": "可选：看某条详情"}}}},
    {"name": "fits_check", "fn": fits_check,
     "description": "极限与配合查表（ISO 286-1:2010 / GB/T 1800.1 已验证子集，0<D≤500 mm，IT5–IT11）：给配合代号+公称尺寸算孔/轴极限偏差与最小/最大间隙（过盈为负）；或给 basis(hole 基孔制 / shaft 基轴制)+fit_type(clearance/transition/interference)+size+min_mm/max_mm 推荐候选配合。超出子集一律拒绝，不猜数值。",
     "parameters": {"type": "object", "properties": {
         "designation": {"type": "string", "description": "配合代号，如 H7/g6"},
         "size": {"type": "number", "description": "公称尺寸 mm"},
         "hole": {"type": "string", "description": "孔代号（与 shaft 搭配可替代 designation），如 H7"},
         "shaft": {"type": "string", "description": "轴代号，如 g6"},
         "basis": {"type": "string", "description": "推荐用：hole 基孔制 / shaft 基轴制"},
         "fit_type": {"type": "string", "description": "推荐用：clearance / transition / interference"},
         "min_mm": {"type": "number", "description": "推荐用：最小间隙/过盈 mm（负值为过盈）"},
         "max_mm": {"type": "number", "description": "推荐用：最大间隙/过盈 mm"}}}},
    {"name": "step_verify", "fn": step_verify,
     "description": "STEP 独立复测（pilot）：用隔离 venv 的 SimpleCADAPI/OCP 子进程只读重开 .step/.stp，量出 BREP 有效性、实体数、包围盒外形、体积、表面积；给 expect={bbox_mm:[长,宽,高], solids:1, volume_mm3:..., surface_area_mm2:...} 则逐项比对，不符即 failed。不经过 SolidWorks；后端缺失/超时一律 failed，不谎报通过。",
     "parameters": {"type": "object", "properties": {"file_path": {"type": "string", "description": "STEP 文件完整路径"},
                                                              "expect": {"type": "object", "description": "可选期望：{bbox_mm, solids, volume_mm3, surface_area_mm2}"},
                                                              "tol_mm": {"type": "number", "description": "包围盒允差 mm，默认 0.05"}}, "required": ["file_path"]}},
    {"name": "contract_verify", "fn": contract_verify,
     "description": "交付契约复测（pilot，fail-closed）：把设计单锁成契约，独立子进程重开输出目录下 cutlist/*.dxf 实测轮廓包围盒/面积/孔数孔径/标注厚度数量材质/总重，与契约逐项比对，任何不符或缺件 → failed 拒绝放行。",
     "parameters": {"type": "object", "properties": {"out_dir": {"type": "string", "description": "流水线输出目录（含 cutlist/ 与 report.json）"},
                                                              "spec": {"type": "object", "description": "可选设计单；不给则读 out_dir/report.json 里的 spec"}}, "required": ["out_dir"]}},
    {"name": "drawing_edit", "fn": drawing_edit,
     "description": "图纸改图守卫（pilot）：只按白名单编辑计划改 DXF 副本（add_text/add_line/move_entity/delete_entity），受保护图层（TITLE/SEAL/REVISION/图框/标题栏/会签/审核等）两级强制不动，永不覆盖原图；返回修订对比。dry_run=true 只校验计划不写文件。",
     "parameters": {"type": "object", "properties": {"file_path": {"type": "string", "description": "原 DXF 路径（只读）"},
                                                              "plan": {"type": "object", "description": "编辑计划 {ops:[...]}"},
                                                              "out_path": {"type": "string", "description": "副本输出路径（可选，不给自动 _revN.dxf）"},
                                                              "dry_run": {"type": "boolean", "description": "只校验计划不写文件"}}, "required": ["file_path", "plan"]}},
    {"name": "solid_metrics", "fn": solid_metrics,
     "description": "实体数值硬校验（pilot，借鉴 CADSmith 的「实体生成后先量数值」）：用隔离 venv 的 SimpleCADAPI/OCP 子进程只读重开 STEP，先量包围盒/体积/表面积/面数/边数/实体数/BREP 有效性，硬规则（有效、至少1实体、体积>0、面积>0、包围盒三向>0、面数≥4）不过即 failed。可选 expect={bbox_mm, solids, faces, volume_mm3, surface_area_mm2}，未知键不忽略。数值门通过才允许进入后续评审；视觉评审（review.visual_llm）仍 blocked。",
     "parameters": {"type": "object", "properties": {"file_path": {"type": "string", "description": "STEP 文件完整路径（.step/.stp）"},
                                                              "expect": {"type": "object", "description": "可选期望：{bbox_mm, solids, faces, volume_mm3, surface_area_mm2}"},
                                                              "tol_mm": {"type": "number", "description": "包围盒允差 mm，默认 0.05"},
                                                              "tol_rel": {"type": "number", "description": "体积/面积相对允差，默认 0.005"}}, "required": ["file_path"]}},
    {"name": "role_review", "fn": role_review,
     "description": "五角色交付评审链（pilot，借鉴 Multi-Agent-CAD 的角色分工/独立评判者/可审计中间产物）：对已生成的输出目录依次跑 规划(验收计划) → 几何(子进程重开 DXF 实测；给 step_path 则加实体数值门) → 实现(清点 report.json+3 件 DXF 的存在/字节/SHA256) → 修复(问题单+修复历史；默认只诊断不改产物，有 repair_hook 才调用并复测) → 独立评判者(不吃前面角色结论，自己重新起子进程重测重算指纹，给 pass/reject)。中间产物与报告落 <out_dir>/role_review/ 并附 SHA256 清单；评判者结论为最终结论，不通过返回 JUDGE_REJECTED。",
     "parameters": {"type": "object", "properties": {"out_dir": {"type": "string", "description": "流水线输出目录（含 cutlist/ 与 report.json）"},
                                                              "spec": {"type": "object", "description": "可选设计单；不给则读 out_dir/report.json 里的 spec"},
                                                              "step_path": {"type": "string", "description": "可选：STEP 实体路径，几何角色加实体数值门"},
                                                              "max_rounds": {"type": "integer", "description": "修复轮次上限 0~3，默认 2"}}, "required": ["out_dir"]}},
    {"name": "cad_build", "fn": cad_build,
     "description": "SolidWorks 原生特征建模总线（pilot）：按特征清单新建零件并逐特征回读校验（体积/包围盒/特征树），保存到 out_path。支持 extrude 拉伸(rect/circle) / cut 拉伸切除(贯穿或给定深度) / revolve 旋转 / fillet 圆角(按世界坐标边两端点) / chamfer 倒角 / shell 抽壳(按面上一点) / linear_pattern 线性阵列 / mirror 镜像 / props 自定义属性 / configuration 新增配置；坐标尺寸单位 mm。只新建零件，绝不打开或修改已有文档；mock=true 只校验不建模。",
     "parameters": {"type": "object", "properties": {
         "plan": {"type": "object", "description": "{features:[{type:...}, ...]}，如 {features:[{type:'extrude',plane:'top',rect:{L:100,W:60},depth:10},{type:'cut',plane:'top',circle:{cx:20,cy:20,r:5},through:true},{type:'fillet',r:5,edges:[[[0,0,0],[0,10,0]]]}]}"},
         "out_path": {"type": "string", "description": "新零件保存路径（.SLDPRT，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验清单、不连 SolidWorks（可选）"}}, "required": ["plan", "out_path"]}},
    {"name": "sw_export", "fn": sw_export,
     "description": "零件导出（pilot）：把 .SLDPRT 另存为 STEP / IGES / STL 到 out_path（默认同目录同名扩展名），读回文件存在+字节数+源文件 SHA256 未变。装配体 .SLDASM 一律拒绝（真机实测 SW2023 装配体导 STEP 会崩溃），返回 CAPABILITY_GAP 与替代路径；不覆盖已存在文件。",
     "parameters": {"type": "object", "properties": {
         "file_path": {"type": "string", "description": "源零件 .SLDPRT 路径"},
         "fmt": {"type": "string", "description": "step / iges / stl"},
         "out_path": {"type": "string", "description": "输出路径（可选；默认 <源名>.step/.igs/.stl）"},
         "mock": {"type": "boolean", "description": "只校验不导出（可选）"}}, "required": ["file_path", "fmt"]}},
    {"name": "drawing_annotate", "fn": drawing_annotate,
     "description": "工程图副本追加原生标注（pilot，不改原图）：ops 可用 note 技术要求 / prpsheet_note 标题栏字段联动($PRPSHEET 字段，读回解析值，模型无该属性则 needs_input) / gtol 形位公差框(tol1,tol2,datum1,datum2,datum3,x,y) / surface_finish 粗糙度(max_roughness) / weld_symbol 焊接符号 / bom 明细表(装配图,gb-bom-material 模板) / balloons 自动球标 / hole_table 孔表(仅异型孔向导孔可识别，草图圆孔如实 needs_input)。剖视/局部放大/向视/中心线/DimXpert 未接入会拒绝。",
     "parameters": {"type": "object", "properties": {
         "file_path": {"type": "string", "description": "源工程图 .SLDDRW（只读）"},
         "ops": {"type": "array", "description": "标注清单 [{type:'note',text:'...'},{type:'gtol',view:'工程图视图1',tol1:'0.05',datum1:'A',x:0.22,y:0.16},{type:'bom',view:'工程图视图1'},{type:'balloons',view:'工程图视图1'}]"},
         "out_path": {"type": "string", "description": "副本输出路径（可选；默认 <源名>_annotated.SLDDRW，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验不执行（可选）"}}, "required": ["file_path", "ops"]}},
    {"name": "assembly_op", "fn": assembly_op,
     "description": "装配体副本操作（pilot）：在 .SLDASM 副本上建 SolidWorks 原生爆炸视图（ops=[{type:'explode'}]，读回 GetExplodedViewCount 增加且 IsExploded=True 才成功）；不改原装配体。高级配合/子装配/运动算例未接入会拒绝。",
     "parameters": {"type": "object", "properties": {
         "file_path": {"type": "string", "description": "源装配体 .SLDASM（只读）"},
         "ops": {"type": "array", "description": "操作清单，当前仅 [{type:'explode'}]"},
         "out_path": {"type": "string", "description": "副本输出路径（可选；默认 <源名>_edited.SLDASM，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验不执行（可选）"}}, "required": ["file_path", "ops"]}},
    {"name": "sw_addins", "fn": sw_addins,
     "description": "SolidWorks 已装模块/插件盘点与显式加载（pilot）：action=list 盘点 Simulation/Motion/Flow/Plastics/Inspection/TolAnalyst/DFMXpress/Visualize/Composer/eDrawings/Electrical/PCB/CAM/PDM/DesignCheck 等模块的安装与当前进程加载状态；action=load 用模块 id 或 .dll 路径调 LoadAddIn 并以进程模块表读回；action=probe 只盘点并声明许可边界。安装不等于有许可：各模块求解器 API 未接入，不会假装调用。",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "description": "list（默认）/ load / probe"},
         "target": {"type": "string", "description": "load 用：模块 id（如 tolanalyst）或插件 .dll 绝对路径"},
         "mock": {"type": "boolean", "description": "演练（可选）"}}}},
    {"name": "sheetmetal_build", "fn": sheetmetal_build,
     "description": "钣金自动建模（pilot）：新建零件并生成 SolidWorks 原生钣金特征——基体法兰（矩形草图 + 板厚 + 折弯半径，自动带「平板型式」）与 0..4 条边线法兰（edge 取底板四边 y0/y1/x0/x1，length 法兰长度 mm，angle 折弯角 1..180°，可多位）。纯新建零件、只写 out_path 新 .SLDPRT（已存在拒绝覆盖）；逐项回读体积/包围盒/特征树（SMBaseFlange/EdgeFlange/FlatPattern）。mock=true 只校验不建模。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{plane:'front', thickness:2.0, bend_radius:2.0, rect:{x0:0,y0:0,L:100,W:60}, flanges:[{edge:'y0',length:20,angle:90}]}（尺寸 mm）"},
         "out_path": {"type": "string", "description": "新钣金零件保存路径（.SLDPRT，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验规格、不连 SolidWorks（可选）"}}, "required": ["spec", "out_path"]}},
    {"name": "weldment_build", "fn": weldment_build,
     "description": "焊件自动建模（pilot）：新建零件 → 矩形草图（4 段线）→ 焊件文件夹 + 结构构件（全部 4 段同组）→ 按轮廓库 .sldlfp + 配置名生成方管/型材框架。profile.file 是焊件轮廓库相对路径（如 iso/square tube.sldlfp、GB/square-rods.sldlfp），profile.size 是库内配置名（如 20 x 20 x 2；留空用默认配置）；corner 可选 miter/butt1/butt2/none。回读 WeldMemberFeat 特征、实体数、体积、包围盒；只写新 out_path。mock=true 只校验不建模。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{plane:'front', profile:{file:'iso/square tube.sldlfp', size:'20 x 20 x 2'}, rect:{x0:0,y0:0,L:200,W:100}, corner:'miter', angle:0}（尺寸 mm）"},
         "out_path": {"type": "string", "description": "新焊件零件保存路径（.SLDPRT，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验规格、不连 SolidWorks（可选）"}}, "required": ["spec", "out_path"]}},
    {"name": "motion_sim", "fn": motion_sim,
     "description": "运动算例仿真（pilot）：在 .SLDASM 副本上取/建 Motion 运动算例 → 可加引力（gravity.strength）→ 可加恒速马达（motor.kind 旋转 rotary / 直线 linear，motor.component 选组件名如 gusset-1，motor.face 选该组件第一个平面 'plane'/圆柱面 'cylinder' 或面序号，motor.speed 恒速）→ SetDuration 设仿真时长 → Calculate 求解并轮询 IsPlaying → 读时间/GetResults(1).IsOutOfDate 判结果有效 → 保存副本后重开读回运动要素数（saved_check.motion_features）。源装配体不动；高级配合/子装配仍未接入（请配合 assembly_op 的 explode 单独用）。",
     "parameters": {"type": "object", "properties": {
         "file_path": {"type": "string", "description": "源装配体 .SLDASM（只读，可离线复制）"},
         "spec": {"type": "object", "description": "{duration:2.0, gravity:{strength:9.8}, motor:{kind:'rotary', component:'gusset-1', face:'plane', speed:0.5, reverse:false}}；gravity/motor 至少给一个"},
         "out_path": {"type": "string", "description": "副本输出路径（可选；默认 <源名>_motion.SLDASM，必须不存在）"},
         "mock": {"type": "boolean", "description": "只校验规格、不连 SolidWorks（可选）"}}, "required": ["file_path", "spec"]}},
    {"name": "oss_build", "fn": tool_oss_build,
     "description": "无头开源参数化建模（pilot，build123d + OCP/OpenCascade，完全不连 SolidWorks、可在无桌面/CI 运行）：4 种参数化拓扑模板 bracket_plate / drum_screen / box_flange / frame_weld；drum_screen 含真实 B-Rep 错排冲孔筛筒（非贴图）。导出 STEP（OCP）+ GLB（trimesh），并调用隔离 venv 的 step_verify 独立复测实体数与包围盒一致才判 ok。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{template:'drum_screen'|'bracket_plate'|'box_flange'|'frame_weld', params:{...}, name:'...'}；params 覆盖 DEFAULTS，如 drum_screen 可给 body_w/body_d/drum_od/hole_r/hole_cols/hole_rows"},
         "out_dir": {"type": "string", "description": "输出目录（可选，默认工作目录）"},
         "verify": {"type": "boolean", "description": "是否跑 STEP 独立复测（默认 true）"}}, "required": ["spec"]}},
    {"name": "oss_series", "fn": tool_oss_series,
     "description": "参数系列派生（pilot）：同一模板给定 base_params 与多个 variants，逐个无头重生成 STEP/GLB，输出尺寸/体积对照表并逐个过 STEP 独立复测；内置 TCQY63/80/100 参照系列（pipeline/oss_series.py::TCQY_SERIES）。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{template:'...', base_params:{...}, variants:[{name:'...', params:{...}}]}（最多 12 个变体）"},
         "out_dir": {"type": "string", "description": "系列输出根目录"},
         "verify": {"type": "boolean", "description": "是否逐个 STEP 独立复测（默认 true）"}}, "required": ["spec"]}},
    {"name": "oss_photo", "fn": tool_oss_photo,
     "description": "照片轮廓与尺寸半自动量取（pilot，OpenCV）：颜色掩膜 + 最大连通域 + 逐行边界 + 六/多边形逼近 + 中位色。必须人工给定 reference_mm 与 reference_px 完成定标（无标尺照片不编造绝对尺寸）；返回像素/毫米包围盒、逐行尺寸与可选标注图。不做透视矫正与视觉语义判断。",
     "parameters": {"type": "object", "properties": {
         "image_path": {"type": "string", "description": "照片绝对路径（jpg/png）"},
         "reference_mm": {"type": "number", "description": "定标基准实际长度 mm（人工给定）"},
         "reference_px": {"type": "number", "description": "该基准在图中的像素长度（不填则用连通域宽度）"},
         "color": {"type": "string", "description": "teal | white | dark（默认 teal）"},
         "roi": {"type": "array", "items": {"type": "integer"}, "description": "裁剪区 [x0,y0,x1,y1]（可选）"},
         "out_annotated": {"type": "string", "description": "标注图输出路径（可选）"}}, "required": ["image_path"]}},
    {"name": "oss_preview", "fn": tool_oss_preview,
     "description": "自包含 Three.js 交互预览 + 多视角 PNG（pilot，three.js r128 / MIT）：从 GLB 生成单文件 HTML，内嵌 three.min.js 与三角网数据，Z-up 相机自适应包围盒（不出现 SolidWorks 内置视图侧翻）；支持等轴测/正视/左右/俯/后侧、自动旋转与线框，并可用无头 Edge/Chrome 批量出 PNG。",
     "parameters": {"type": "object", "properties": {
         "glb_path": {"type": "string", "description": "oss_build 产出的 .glb 路径"},
         "out_html": {"type": "string", "description": "自包含交互 HTML 输出路径"},
         "out_dir": {"type": "string", "description": "多视角 PNG 输出目录（可选）"},
         "shots": {"type": "boolean", "description": "是否无头截图（默认 true）"},
         "views": {"type": "array", "items": {"type": "string"}, "description": "视角列表 iso/front/right/left/top/rear（可选）"}}, "required": ["glb_path", "out_html"]}},
    {"name": "fc_runtime_status", "fn": tool_fc_runtime_status,
     "description": "跨平台无头内核状态（verified，FreeCAD 1.1 / OCCT 无头）：探测 FreeCAD 版本、Sketcher/Spreadsheet/TechDraw/Part 模块与 solidworks_dependent=False；支持环境变量 FREECAD_PYTHON/FREECAD_HOME 覆盖，适配 Windows/Linux/macOS 与 CI。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "fc_param_tree", "fn": tool_fc_param_tree,
     "description": "FreeCAD 原生参数化特征树（verified）：Spreadsheet 别名与派生公式 + Sketcher 约束 + Part 特征链 + 参数化阵列/冲孔代理，UndoMode=1 事务撤销重做；输出可编辑 .FCStd、STEP 与依赖图 JSON；给定 edit 时实测改参联动 + undo/redo 并按数值门独立复测 STEP。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{params:{drum_od,drum_len,hole_rows,hoop_n,...}, edit:{...}, name:'...'}；edit 用于事务改参联动实测"},
         "out_dir": {"type": "string", "description": "输出目录"},
         "verify": {"type": "boolean", "description": "是否独立复测 STEP（默认 true）"}}, "required": []}},
    {"name": "fc_drawing", "fn": tool_fc_drawing,
     "description": "TechDraw 国标工程图与制造交付（verified）：输入 .FCStd，无头生成主视/左视/俯视/A-A 剖视四视图、自动尺寸标注、ISO A3 图框、BOM 明细表与精确 B-Rep 装配干涉检查；导出 DXF/SVG/PDF（中文 PDF 用 STSong-Light），四视图 Up-to-date + 有效尺寸 + BOM 数值门全过才判 ok。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{fcstd:'...', name:'...', title:'...', drawing_number:'...', scale:0.12, interference:true}"},
         "out_dir": {"type": "string", "description": "输出目录"}}, "required": ["spec"]}},
    {"name": "tier1_gate", "fn": tool_tier1_gate,
     "description": "第一梯队硬门槛证据状态（只读）：按实测文件与运行探测汇总跨平台内核、真参数化特征树、工程图三项等级；未真机的 Linux/macOS 明确标 pending，不把 CI 配置谎报为实测。",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "visual_judge", "fn": tool_visual_judge,
     "description": "独立视觉判官（pilot，OpenCV 5.0 + OCP）：把照片↔渲染↔STEP 三维投影比对变成数值门，输出主色门板/观察窗/轮廓/三维投影 IoU 与绿蓝红差异热图；低于阈值 delivery_gate=block，不得交付。仅做包围盒相似归一化，不做相机标定。",
     "parameters": {"type": "object", "properties": {
         "photo_path": {"type": "string", "description": "真实照片绝对路径"},
         "candidate_path": {"type": "string", "description": "候选彩色渲染图或投影图路径"},
         "step_path": {"type": "string", "description": "候选 STEP 三维模型路径（可选，提供时增加三维投影 IoU 证据）"},
         "view": {"type": "string", "description": "STEP 投影视角 front/rear/right/left/top/iso（默认 front）"},
         "roi": {"type": "array", "items": {"type": "integer"}, "description": "照片裁剪区（可选）"},
         "thresholds": {"type": "object", "description": "覆盖默认数值门 teal_iou/window_iou/contour_iou/projection_iou（可选）"},
         "anchor_specs": {"type": "array", "items": {"type": "object"},
                          "description": "层2 不对称锚点配置（可选）：[{id,color:'dark'|'light_gray' 或 color_rgb+tolerance, expected_side?:'left'|'right'}]；配置后缺锚点不会默认通过"},
         "out_dir": {"type": "string", "description": "差异热图与判定 JSON 输出目录"},
         "label": {"type": "string", "description": "输出文件前缀（默认 candidate）"}},
         "required": ["photo_path", "candidate_path"]}},
    {"name": "photo_scale", "fn": tool_photo_scale,
     "description": "标尺定标与交付门禁（pilot，OpenCV 5.0）：给定已知毫米参考物与像素长度，量取绝对毫米比例与量化误差；无标尺时强制返回「仅比例模型，待标定」并 delivery_gate=block，绝不编造绝对尺寸。配套 photo_scale.calibrate_camera_from_views / pose_from_known_points / essential_pose_from_correspondences 支持多视角内参与位姿标定。",
     "parameters": {"type": "object", "properties": {
         "image_path": {"type": "string", "description": "照片绝对路径"},
         "reference_mm": {"type": "number", "description": "参考物实际长度 mm（不填则强制比例模型标注并阻断）"},
         "reference_px": {"type": "number", "description": "参考物像素长度（不填则用主色连通域宽度）"},
         "color": {"type": "string", "description": "teal | white | dark（默认 teal）"},
         "roi": {"type": "array", "items": {"type": "integer"}, "description": "裁剪区 [x0,y0,x1,y1]（可选）"},
         "out_annotated": {"type": "string", "description": "标注图输出路径（可选）"}},
         "required": ["image_path"]}},
    {"name": "benchmark_run", "fn": tool_benchmark_run,
     "description": "带标尺多视角工业件公开基准（pilot）：按 benchmarks/manifest.json 复跑真实定标样本、V1 返工负样本、OSS 参数扰动多视角样本与异拓扑负探针，输出几何(Chamfer/3D IoU/B-Rep)、视觉(判官 IoU)、可编辑性(参数树联动)三组指标、通过/失败率与门禁准确率，公开失败样本。",
     "parameters": {"type": "object", "properties": {
         "out_dir": {"type": "string", "description": "基准输出目录（可选）"},
         "manifest_path": {"type": "string", "description": "样本清单 JSON（可选，默认 benchmarks/manifest.json）"},
         "regenerate": {"type": "boolean", "description": "是否重新生成合成多视角样本（默认 true）"}},
         "required": []}},
    {"name": "upstream_catalog", "fn": tool_upstream_catalog,
     "description": "生成式/反求 CAD 开源模型目录与本机运行前置探测（pilot）：登记 CAD-Recode / UniCAD-MLLM / VGGT-CAD / VGGT 的许可、训练数据、评测基准、命令序列失效率与 GPU/权重/CadQuery 兼容性；未实跑接线前明确返回 needs_adapter，不伪造神经推理结果。",
     "parameters": {"type": "object", "properties": {}, "required": []}},
    {"name": "cad_candidate_propose", "fn": tool_cad_candidate_propose,
     "description": "受控 CAD 候选初模提议（pilot）：学习 CAD-Recode/UniCAD-MLLM 可执行程序与 VGGT-CAD 几何感知选帧思路，输出 cadcmd/1 命令序列假设族；有标尺时按参考物反推候选尺寸，无标尺强制「仅比例模型，待标定」；不自动出图。",
     "parameters": {"type": "object", "properties": {
         "photo_path": {"type": "string", "description": "现场照片路径（可选）"},
         "reference_mm": {"type": "number", "description": "参考物实际长度 mm（可选，缺省阻断绝对毫米）"},
         "reference_px": {"type": "number", "description": "参考物像素长度（可选）"},
         "template": {"type": "string", "description": "OSS 参数模板（默认 drum_screen）"},
         "n_candidates": {"type": "integer", "description": "候选假设数量 1~5（默认 3）"},
         "upstream_model": {"type": "string", "description": "指定外部生成式模型 id（可选，未接线返回 needs_adapter）"},
         "allow_upstream": {"type": "boolean", "description": "显式允许调用外部模型（默认 false）"},
         "view_paths": {"type": "array", "items": {"type": "string"}, "description": "多视角图像路径（可选，触发几何感知选帧）"},
         "candidate_programs": {"type": "array", "items": {"type": "object"}, "description": "外部生成的 cadcmd/1 候选程序数组（可选）"}},
         "required": []}},
    {"name": "gated_pipeline", "fn": tool_gated_pipeline,
     "description": "四段式强制门禁（pilot）：AI出候选 → OCP/STEP 几何内核校验 → 独立视觉判官打分 → 人工确认（operator+四项检查清单）；skip_gates/auto_release 一律拒绝，无人工确认或标尺不足时 delivery_gate=block，输出完整 pipeline_trace.json。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{photo_path, reference_mm, reference_px, template, n_candidates, candidate_programs, candidate_files:[{step,render}], upstream_model, view_paths, view, gt_step, visual_thresholds, human_confirm, operator, confirm_checklist, confirm_note, verify_independent_step}"},
         "out_dir": {"type": "string", "description": "门禁证据输出目录"}},
         "required": ["spec"]}},
    {"name": "cadquery_translate", "fn": tool_cadquery_translate,
     "description": "C 路线安全翻译（pilot）：把 CAD-Recode 等生成的 CadQuery Python 源码经纯 AST 白名单翻译为 cadcmd/1 程序，绝不执行输入代码；支持轴对齐 XY CSG 链与 Workplane('XY'/'ZX'/'YZ'…)/sketch()/segment()/arc()/close()/push()/circle()/extrude()/union()/cut()/reset()/face(sketch,mode='s') 草图链（ADD_SKETCH/CUT_SKETCH）；白名单外、AST 超限或截断源码 fail-closed 返回 UNSUPPORTED_CADQUERY/CADQUERY_SYNTAX_ERROR 与行号原因。",
     "parameters": {"type": "object", "properties": {
         "code": {"type": "string", "description": "CadQuery Python 源码文本（模型输出）"},
         "max_chars": {"type": "integer", "description": "源码长度上限（默认 20000）"}},
         "required": ["code"]}},
    {"name": "candidate_delivery", "fn": tool_candidate_delivery,
     "description": "候选工程交付包（pilot，L1_editable）：cadcmd/1 候选 → OCP 内核 STEP + FreeCAD 原生可编辑特征树（Spreadsheet 别名 + Part::Box/Cylinder/Part::Extrusion 表达式 + undo/redo 实测，含 ADD_SKETCH/CUT_SKETCH 草图拉伸）+ 三视图/A-A 剖视国标图纸 + BOM + 干涉检查 + 可选公差链；未提供公差链时 needs_input，不编造；仅有 STEP 无程序时走 build_delivery_from_step（L2_step_only，auto_release_allowed=False）；仍需视觉判官与人工确认。",
     "parameters": {"type": "object", "properties": {
         "program": {"type": "object", "description": "cadcmd/1 程序对象"},
         "out_dir": {"type": "string", "description": "输出目录"},
         "name": {"type": "string", "description": "产物名前缀（默认 candidate_delivery）"},
         "title": {"type": "string", "description": "图纸标题（可选）"},
         "drawing_number": {"type": "string", "description": "图号（可选）"},
         "tolerance": {"type": "object", "description": "公差链输入（tolerance_chain.check 格式，可选）"},
         "edit": {"type": "object", "description": "编辑联动实测覆盖 {alias, value}（可选）"},
         "do_drawing": {"type": "boolean", "description": "是否出二维工程图（默认 true）"}},
         "required": ["program"]}},
    {"name": "sandbox_execute", "fn": tool_sandbox_execute,
     "description": "CadQuery 源码隔离沙箱执行（pilot，承接翻译器覆盖不到的模型输出）：AST 白名单预检 → 独立子进程(-I/临时cwd/最小环境/超时强杀) → 受限 builtins 与导入白名单执行 → 导出 STEP → OCP 内核复检；诚实标注为进程级隔离（非容器/非网络隔离）；仍须视觉判官与人工确认。",
     "parameters": {"type": "object", "properties": {
         "code": {"type": "string", "description": "CadQuery Python 源码（模型输出）"},
         "out_dir": {"type": "string", "description": "输出目录"},
         "name": {"type": "string", "description": "产物名前缀（默认 sandbox）"},
         "timeout_s": {"type": "integer", "description": "超时秒数（默认 30）"}},
         "required": ["code"]}},
    {"name": "assembly_delivery", "fn": tool_assembly_delivery,
     "description": "装配层级交付（pilot）：多零件（cadcmd/1 候选或 STEP）+ 轴对齐平移配合（fix/mate/coaxial）、显式单轴角度配合（angle/fix(rot)）、同轴心配合（concentric：圆柱面轴线对齐/自动旋转/offset_mm/spin_deg）与 V3.17 高级/机械配合（hinge 铰链/width 宽度/gear 齿轮/rack 齿条/cam 凸轮/slot 槽）及子装配（subassemblies）确定性求解（冲突/欠约束/复核不过 fail-closed）+ 自由度分析 → FreeCAD App::Part 层级装配 FCStd → 两两干涉 → BOM 树与汇总 → 爆炸视图 FCStd/STEP/等轴测 SVG；可选 qty>1 实体实例偏移(instance_placements) 与装配尺寸链(tolerance_chain)；仍需人工确认。",
     "parameters": {"type": "object", "properties": {
         "parts": {"type": "array", "description": "[{name, program?|step?, material?}]"},
         "mates": {"type": "array", "description": "配合约束 [fix|mate|coaxial|angle|concentric|hinge|width|gear|rack|cam|slot]；concentric 可带 axis_a/axis_b（X|Y|Z 或 {dir,origin}）、offset_mm、flip、spin_deg；hinge={a,b,angle_deg,limits_deg?,offset_mm?}；width={a,b,axis?,offset_mm}（b 在 a 两平行平面间居中）；gear={a,b,teeth_a,teeth_b|ratio,angle_a,phase_deg}；rack={a,b,pitch_radius_mm|module_mm+teeth_pinion,angle_deg,travel_axis,sign}；cam={a,b,profile:[[deg,lift]],|lift_mm,angle_deg,travel_axis,offset_mm}；slot={a,b,slot:{start,end},distance_mm,normal?,axis_b?}"},
         "subassemblies": {"type": "array", "description": "子装配 [{name, parts:[零件名...], mates:[...]}]：组内先独立求解再作刚体，顶层 mates 可用子装配名作 a/b"},
         "tree": {"type": "object", "description": "BOM 结构树 {name, children:[{name,children}|{part,qty}]}"},
         "explode": {"type": "object", "description": "{mode:'direction'|'radial', direction:[x,y,z], spacing_mm}"},
         "instance_placements": {"type": "object", "description": "可选 qty>1 实体实例偏移 {part:[[dx,dy,dz],...]}；不提供则 qty 仅 BOM 计数"},
         "tolerance_chain": {"type": "object", "description": "可选装配尺寸链 {links:[{name,nominal,tol_plus,tol_minus,dir}]}"},
         "out_dir": {"type": "string", "description": "输出目录"},
         "name": {"type": "string", "description": "产物名前缀（默认 assembly）"}},
         "required": ["parts"]}},
    {"name": "photo_to_pointcloud", "fn": tool_photo_to_pointcloud,
     "description": "照片→带尺度 256×3 归一化点云桥接（pilot）：1 或 2 张已标定正交视图照片，需 reference_mm+reference_px 或 scale_mm_per_px，否则 CALIBRATION_REQUIRED；仅轮廓挤出/视觉壳近似，不是 VGGT/SfM；附 domain_shift 统计描述，不得作为精确反求几何投产。",
     "parameters": {"type": "object", "properties": {
         "photo_paths": {"type": "array", "description": "1 或 2 张已标定正交视图照片路径"},
         "reference_mm": {"type": "number", "description": "参考物实际尺寸 mm"},
         "reference_px": {"type": "number", "description": "参考物在照片中的像素长度"},
         "scale_mm_per_px": {"type": "number", "description": "直接给定标比例 mm/px"},
         "thickness_mm": {"type": "number", "description": "厚度先验 mm（单视图必须已知或显式给）"},
         "threshold": {"type": "number", "description": "前景色差阈值（默认 36）"},
         "domain_report": {"type": "boolean", "description": "是否附域偏差统计（默认 true）"}},
         "required": ["photo_paths"]}},
    {"name": "b123d_code_route", "fn": tool_b123d_code_route,
     "description": "V4.0 build123d 确定性代码路线（verified）：AST 白名单+子进程隔离执行 build123d 代码 → OCP B-Rep → STEP 独立复测 → 数值门前置 → 视觉复核 → 人工确认四段门禁；raw 5/5 基准全过，skip_gates 一律 GATE_BYPASS_DENIED。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{code, name?, source?, expect_bbox?, volume_mm3?, checklist?, operator?}"},
         "out_dir": {"type": "string", "description": "输出目录"}},
         "required": ["spec"]}},
    {"name": "vlm_review", "fn": tool_vlm_review,
     "description": "V4.0 本地视觉大模型复核（verified）：数值门 solid_metrics 前置 → 本地 ollama Qwen2.5-VL 3B 逐视图结构化 findings + 差异热图；schema 确定性归一化，高严重度缺陷或模型不可用 fail-closed，不自动放行。",
     "parameters": {"type": "object", "properties": {
         "step_path": {"type": "string", "description": "STEP 路径（先过数值门）"},
         "image_paths": {"type": "array", "description": "可选渲染图路径列表，不给则由 step_path 自动投影"},
         "expect": {"type": "object", "description": "数值门期望 {bbox_mm, volume_mm3}"},
         "question": {"type": "string", "description": "复核重点"},
         "out_dir": {"type": "string", "description": "输出目录"}}}},
    {"name": "sw_hole_wizard", "fn": tool_sw_hole_wizard,
     "description": "V4.0 SOLIDWORKS 2023 异型孔向导（verified）：ISO/GB 螺纹孔或间隙孔，只改副本并复核源 SHA，重建后回读 HoleWzd 特征树。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{part_path?, kind:'thread'|'clearance', standard:'ISO'|'GB', size:'M8', through?, depth_mm?, tap_drill_mm?}"},
         "out_dir": {"type": "string", "description": "输出目录"}},
         "required": ["spec"]}},
    {"name": "sw_native_features", "fn": tool_sw_native_features,
     "description": "V4.1 SOLIDWORKS 2023 原生特征（verified）：op=sweep|loft|thread|cosmetic_thread|draft|rib_draft；draft 用 InsertMultiFaceDraft(mark1/2)，rib_draft 用原生草图+带拔模拉伸并冷重开回读拔模角。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{op:'sweep'|'loft'|'thread'|'cosmetic_thread'|'draft'|'rib_draft', size?:'M8', angle_deg?:5.0, part_path?}"},
         "out_dir": {"type": "string", "description": "输出目录"}},
         "required": ["spec"]}},
    {"name": "sw_derived_view", "fn": tool_sw_derived_view,
     "description": "V4.1 SOLIDWORKS 2023 工程图派生视图（verified）：剖视 A-A / 局部放大 B / 向视 C，冷重开回读视图 Type=2/3/5。",
     "parameters": {"type": "object", "properties": {
         "spec": {"type": "object", "description": "{part_path?, views?:['section','detail','auxiliary'], template?, base_view_name?}"},
         "out_dir": {"type": "string", "description": "输出目录"}}}},
    {"name": "license_check", "fn": tool_license_check,
     "description": "V4.1 商用许可与授权门禁（fail-closed）：列出禁止商用/须授权清单，或对单项返回 LICENSE_REQUIRED / UPSTREAM_LICENSE_BLOCKED 与授权路径。",
     "parameters": {"type": "object", "properties": {
         "item_id": {"type": "string", "description": "许可对象 id；不填则返回全量许可审计表"},
         "commercial_use": {"type": "boolean", "description": "是否用于商业目的（默认 true，fail-closed）"}}}},
    {"name": "engine_parity", "fn": tool_engine_parity,
     "description": "双引擎一致性校验（pilot）：同一份 CadQuery 源码分别走纯 AST 翻译+cadcmd/1 主内核与隔离沙箱垫片，比较体积/包围盒相对差（阈值 0.005）；不一致 fail-closed 返回 PARITY_MISMATCH。",
     "parameters": {"type": "object", "properties": {
         "code": {"type": "string", "description": "CadQuery Python 源码"},
         "out_dir": {"type": "string", "description": "输出目录"},
         "name": {"type": "string", "description": "产物名前缀（默认 parity）"},
         "isolation": {"type": "string", "description": "沙箱隔离模式 process|docker（默认 process）"}},
         "required": ["code"]}},
]

_TOOLS = {t["name"]: t for t in TOOL_SPECS}


def _capability_levels():
    """V3.15：从能力矩阵读取等级，使工具 schema 与能力表一致（矛盾 5）。"""
    try:
        import capabilities
        reg = capabilities.load()
        return {e.get("id"): e.get("level") for e in reg.get("entries", []) if e.get("id")}
    except Exception:
        return {}


def tool_schemas(names=None):
    levels = _capability_levels()
    out = []
    for t in TOOL_SPECS:
        if names and t["name"] not in names:
            continue
        level = levels.get(t["name"]) or "stable"
        desc = t["description"]
        if level in ("pilot", "blocked"):
            desc = "[%s/%s] %s" % (level.upper(),
                                   "未达生产可用，须人工确认" if level == "pilot" else "当前不支持",
                                   desc)
        fn = {"name": t["name"], "description": desc, "parameters": t["parameters"],
              "level": level}
        out.append({"type": "function", "function": fn})
    return out


def dispatch(name, args=None):
    """执行工具，返回 dict；工具内的 print 一律进 stderr，避免污染 MCP/CLI 输出。

    V3.1：未登记/未知工具返回 CAPABILITY_GAP（不谎报成功）；每个结果都带统一 status 词表
    （ok / needs_input / deck_only / failed）与 capability 等级。
    """
    t = _TOOLS.get(name)
    if not t:
        return {"ok": False, "status": "failed", "code": "CAPABILITY_GAP", "tool": name,
                "text": "CAPABILITY_GAP：没有这个工具（不具备该能力）：%s（可用：%s）。"
                        "可用 capability_matrix 查已登记能力与边界。" % (name, "、".join(_TOOLS))}
    args = args or {}
    if not isinstance(args, dict):
        return {"ok": False, "status": "failed", "tool": name, "text": "参数必须是 JSON 对象"}
    buf = io.StringIO()
    t0 = time.time()
    try:
        with contextlib.redirect_stdout(buf):
            r = t["fn"](**args)
    except TypeError as e:
        r = {"ok": False, "text": "参数不对：%s" % e}
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        r = {"ok": False, "status": st, "text": "工具 %s 执行异常：%r" % (name, e), "trace": traceback.format_exc()[-800:]}
    if not isinstance(r, dict):
        r = {"ok": True, "text": str(r)}
    r.setdefault("tool", name)
    r["status"] = trust.from_legacy(r)
    r["capability"] = {"id": name, "level": capabilities.tool_level(name) or "unregistered"}
    r["_elapsed_s"] = round(time.time() - t0, 1)
    noise = buf.getvalue().strip()
    if noise:
        r["_log_tail"] = noise[-1200:]
    _tool_log(name, args, r)
    return r


def _tool_log(name, args, r):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "agent_tools.log"), "a", encoding="utf-8") as f:
            a = json.dumps(args, ensure_ascii=False, default=str)
            f.write("%s %s ok=%s %.1fs args=%s\n" % (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), name, r.get("ok"),
                r.get("_elapsed_s") or 0, a[:300]))
    except Exception:
        pass


# ======================================================================
# 五、对话内核
# ======================================================================

_OFFLINE_SYSTEM = "你是 SolidWorks 设计助手..."

LLM_SYSTEM_PROMPT = """你是 SolidWorks Copilot 自建智能体，定位是「AI 设计辅助人工作图」：既能按用户要求调用工具自动化完成任务，也能一步步指导用户在 SolidWorks 2023 中文界面里手动完成。
工具使用规则：
1. 用户问状态/质量/草图是否完全定义：调 sw_status（只读）。
2. 用户问某操作怎么做、报错怎么修、孔多大、公差怎么写：调 manual_guide；需要按具体尺寸手把手带做时调 manual_plan。
3. 用户提出做支架/零件/出图需求：先调 parse_requirement 解析设计单。
   - 若缺信息：把缺的项逐条列出来问用户，不要自己编数字。
   - 若完整：把设计单摘要给用户看，并说明「回复确认就自动建模出图；想自己做就回手动做」。等用户明确确认后才调 run_pipeline(confirmed=true)；未确认前绝不调用带 confirmed=true 的 run_pipeline。
   - 用户说手动做/自己画：调 manual_plan 把带数值的步骤给他。
4. 用户给 PDF/DXF 路径要求检查图纸：调 check_drawing；问 DFM 参数调 dfm_check；问形位公差调 gdt_lookup。
5. 回答用中文大白话，先结论后步骤，短句分点；只引用工具返回的数字，不编造；工具返回 ok=False 时如实说原因。
6. 未经用户确认，不要做任何写操作（唯一写操作是 run_pipeline confirmed=true 与 install_material_lib）。"""


class Agent:
    """自建智能体：离线规则路由 + OpenAI 兼容端点工具调用两种对话后端。"""

    def __init__(self, base_url=None, model=None, key=None, timeout=120):
        self.pending = None      # 待确认的设计单（离线模式下存这里）
        self.history = []        # LLM 多轮对话上下文（仅 user/assistant 文本）
        self.base_url = (base_url or os.environ.get("SW_AI_BASE_URL", "") or "").rstrip("/")
        self.model = model or os.environ.get("SW_AI_MODEL", "")
        self.key = key or os.environ.get("SW_AI_API_KEY", "")
        self.timeout = timeout

    # ---------- 离线规则路由（无 LLM 时兜底） ----------
    def _offline_confirm_intent(self, t):
        s = re.sub(r"[\s。.!！~～,，]", "", t).lower()
        return s in ("确认", "确定", "是", "好的", "好", "可以", "执行", "跑吧", "开始", "y", "yes", "ok", "okay", "确认执行", "确认建模")
    def _offline_cancel_intent(self, t):
        s = re.sub(r"[\s。.!！~～,，]", "", t).lower()
        return s in ("取消", "不", "算了", "否", "不用了", "n", "no", "先不", "不要")

    def chat_offline(self, text):
        t = (text or "").strip()
        if not t:
            return {"intent": "empty", "reply": "请说需求或问题，例如「拉伸凸台怎么手动做」或「要一个 100x80 的支架…」。"}

        # 0) 有待确认设计单
        if self.pending is not None:
            if self._offline_confirm_intent(t):
                sp, self.pending = self.pending, None
                r = run_pipeline(spec=sp, confirmed=True)
                return {"intent": "run", "reply": r.get("text") or "", "result": r}
            if self._offline_cancel_intent(t):
                self.pending = None
                return {"intent": "cancel", "reply": "好，已取消，没有动 SolidWorks。还想做的话把需求再说一声。"}
            if any(k in t for k in ("手动做", "手动完成", "自己画", "自己做", "手把手", "带我", "教我", "手动方案")) \
                    and not any(k in t for k in ("怎么", "如何", "怎样")):
                sp, self.pending = self.pending, None
                return {"intent": "manual_plan", "reply": manual_plan(spec=sp)["text"]}
            # 其他内容：清掉待确认，按新问题处理（避免误确认）
            self.pending = None

        # 1) 帮助 / 问候
        if any(k in t for k in ("你好", "您好", "你是谁", "能做什么", "会什么", "怎么用", "帮助", "help")) and len(t) <= 40:
            return {"intent": "help", "reply": agent_help()["text"]}

        # 2) 手动计划优先：需求 + 「手动做」
        if any(k in t for k in ("手动做", "手动完成", "自己画", "自己建模", "手把手", "带我", "我自己做")) and re.search(_NUM + r"\s*x\s*" + _NUM, _norm_txt(t)):
            r = manual_plan(text=t)
            return {"intent": "manual_plan", "reply": r["text"]}

        # 3) 自动化需求：带尺寸或明确做支架
        norm = _norm_txt(t)
        if re.search(_NUM + r"\s*x\s*" + _NUM, norm) and any(k in t for k in ("支架", "底板", "立板", "筋板", "做", "设计", "建模")) or \
                (any(k in t for k in ("支架", "底板", "立板", "筋板")) and any(k in t for k in ("做", "设计", "建模", "要"))):
            p = parse_requirement(t)
            if p.get("ok"):
                self.pending = p["spec"]
                extra = []
                if p.get("warnings"):
                    extra.append("校验提醒：" + "；".join(p["warnings"]))
                if p.get("notes"):
                    extra.append("说明：" + "；".join(p["notes"]))
                reply = "\n".join(["收到，先按需求出一份设计单：", p["summary"]] + extra + [
                    "",
                    "接下来你可以：",
                    "- 回复「确认」：自动在 SolidWorks 里建模（3 个零件写材质）→ 装配配合 + 干涉检查 → 4 张工程图带尺寸 → 下料 DXF + 报告；",
                    "- 回复「手动做」：我给一份带具体数值的手把手步骤，你在 SW 里自己画；",
                    "- 回复「取消」：不动 SolidWorks；",
                    "- 要改尺寸/材料直接把新要求再说一遍。"])
                return {"intent": "plan", "reply": reply, "spec": p["spec"]}
            miss = p.get("missing") or p.get("errors") or []
            reply = "还差几项信息才能出设计单，麻烦补一下：\n" + "\n".join("- " + m for m in miss)
            return {"intent": "need_info", "reply": reply, "missing": miss}

        # 4) 图纸体检
        mp = re.search(r"([A-Za-z]:[\\/][^\"'\"\s，,。]+?\.(?:pdf|dxf))", t, flags=re.I)
        if mp and any(k in t.lower() for k in ("检查", "体检", "审", "看", "查")):
            r = check_drawing(mp.group(1))
            return {"intent": "check_drawing", "reply": r.get("text") or ""}
        if mp:
            return {"intent": "check_drawing", "reply": check_drawing(mp.group(1)).get("text") or ""}

        # 5) 报告 / 产物
        md = re.search(r"([A-Za-z]:[\\/][^\s，,。]+)", t)
        if any(k in t for k in ("读报告", "报告里", "看一下报告", "报告说")) and md:
            r = read_report(md.group(1))
            return {"intent": "read_report", "reply": r.get("text") or ""}
        if any(k in t for k in ("有哪些输出", "输出目录", "有哪些产物", "跑过哪些", "历史输出")):
            return {"intent": "list_outputs", "reply": list_outputs()["text"]}
        if "报告" in t and any(k in t for k in ("最新", "刚才", "上一次", "最近")):
            root = DEFAULT_OUT_ROOT
            cands = [d for d in (os.path.join(root, x) for x in os.listdir(root)) if os.path.isdir(d) and os.path.isfile(os.path.join(d, "report.json"))]
            if cands:
                latest = max(cands, key=os.path.getmtime)
                return {"intent": "read_report", "reply": read_report(latest)["text"]}
            return {"intent": "list_outputs", "reply": list_outputs()["text"]}

        # 6) PDCA / DFM
        if any(k in t for k in ("dfm", "DFM", "防ng", "防NG", "参数体检", "壁厚", "孔距", "边距")) and any(k in t for k in ("查", "体检", "检查", "多少", "合适", "规则")):
            return {"intent": "guide", "reply": manual_guide(t + " DFM H-04 M-01")["text"]}

        # 7) 状态查询
        if any(k in t for k in ("状态", "现在", "当前", "卡住", "什么情况", "打开了什么", "哪个文档", "我的模型", "质量多少", "几克")):
            r = tool_sw_status()
            return {"intent": "status", "reply": r["text"]}

        # 8) 指导 / 报错 / 孔规格
        guide_keys = ("怎么", "如何", "怎样", "步骤", "教我", "在哪", "哪里", "为什么", "报错", "失败", "怎么办", "欠定义", "过定义", "红叉", "重建", "拉伸", "草图", "配合", "干涉", "工程图", "标注", "材质", "材料", "标题栏", "导出", "孔", "螺纹", "沉头", "形位", "公差", "基准", "粗糙度", "m6", "m8", "m10", "m12", "新建", "装配", "dxf", "pdf", "比例", "视图", "钣金", "法兰", "折弯", "展开", "平板", "薄片", "焊件", "焊缝", "结构构件", "角撑板", "端盖", "切割清单", "方管", "角钢", "槽钢", "型材", "3d草图", "3d 草图")
        g = manual_guide(t)
        if g.get("ok"):
            return {"intent": "guide", "reply": g["text"]}
        if any(k in t.lower() for k in guide_keys):
            return {"intent": "guide", "reply": g["text"]}

        # 9) 兜底：给能力清单
        return {"intent": "fallback", "reply": "这个问题我离线规则模式答不准。你可以换个说法，或者：\n" + agent_help()["text"]}

    # ---------- OpenAI 兼容端点（function calling 工具循环） ----------
    def _llm(self, messages, tools=None):
        body = {"model": self.model, "temperature": 0.1, "messages": messages}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        req = urllib.request.Request(
            self.base_url + "/chat/completions", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + (self.key or "none")})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            return {"ok": False, "reason": "LLM 端点 HTTP %s" % e.code, "detail": (e.read() or b"")[:300].decode("utf-8", "replace")}
        except Exception as e:
            return {"ok": False, "reason": "调 LLM 失败：%s" % e}
        try:
            return {"ok": True, "message": data["choices"][0]["message"]}
        except Exception:
            return {"ok": False, "reason": "LLM 响应结构不符", "detail": str(data)[:300]}

    def chat_llm(self, text, max_rounds=8):
        msgs = [{"role": "system", "content": LLM_SYSTEM_PROMPT}]
        for h in self.history[-8:]:
            msgs.append(h)
        msgs.append({"role": "user", "content": text})
        trace = []
        for _ in range(max_rounds):
            r = self._llm(msgs, tool_schemas())
            if not r["ok"]:
                return {"intent": "llm_error", "ok": False, "reason": r["reason"], "detail": r.get("detail"), "tool_trace": trace}
            msg = r["message"]
            tcs = msg.get("tool_calls") or []
            if tcs:
                msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs})
                for tc in tcs:
                    fn = tc.get("function") or {}
                    name = fn.get("name")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except Exception:
                        args = {}
                    res = dispatch(name, args)
                    trace.append({"tool": name, "args": args, "ok": res.get("ok")})
                    payload = {k: v for k, v in res.items() if not k.startswith("_")}
                    msgs.append({"role": "tool", "tool_call_id": tc.get("id"), "name": name,
                                 "content": json.dumps(payload, ensure_ascii=False, default=str)[:6000]})
                continue
            reply = msg.get("content") or ""
            self.history.append({"role": "user", "content": text})
            self.history.append({"role": "assistant", "content": reply})
            return {"intent": "llm", "ok": True, "reply": reply, "tool_trace": trace}
        return {"intent": "llm_error", "ok": False, "reason": "工具调用轮数超过上限", "tool_trace": trace}

    # ---------- 统一入口 ----------
    def ask(self, text, backend="auto"):
        use_llm = (backend == "llm") or (backend == "auto" and self.base_url and self.model)
        if use_llm:
            if not (self.base_url and self.model):
                return {"intent": "llm_error", "ok": False, "reply": "未配置 LLM 端点（SW_AI_BASE_URL / SW_AI_MODEL / SW_AI_API_KEY）。"}
            r = self.chat_llm(text)
            if r.get("ok"):
                return r
            # LLM 不可用：如实说明并退回离线规则
            off = self.chat_offline(text)
            off["reply"] = "（LLM 端点不可用：%s，已改用离线规则回答）\n%s" % (r.get("reason"), off.get("reply") or "")
            off["llm_error"] = r.get("reason")
            return off
        return self.chat_offline(text)


def main():
    ap = argparse.ArgumentParser(description="SolidWorks Copilot 自建智能体：问答 / 手动指导 / 确认后自动建模")
    ap.add_argument("--ask", default=None, help="单轮提问或需求")
    ap.add_argument("-i", "--interactive", action="store_true", help="交互对话模式（回复「确认」执行建模）")
    ap.add_argument("--yes", action="store_true", help="配合 --ask：需求类请求解析后直接确认执行（仅演示/自动化用）")
    ap.add_argument("--backend", choices=["auto", "offline", "llm"], default="auto", help="auto=配了 SW_AI_* 就用 LLM，否则离线规则")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--api-key", default=None)
    a = ap.parse_args()

    ag = Agent(base_url=a.base_url, model=a.model, key=a.api_key)
    if a.ask is not None:
        r = ag.ask(a.ask, backend=a.backend)
        print(r.get("reply") or "")
        if a.yes and r.get("intent") == "plan":
            print("-" * 50)
            run = run_pipeline(spec=r.get("spec"), confirmed=True)
            print(run.get("text") or "")
            return 0 if run.get("ok") else 1
        return 0 if r.get("intent") != "llm_error" else 1

    if a.interactive or True:
        print("SolidWorks 设计助手（自建智能体）已就绪。输入「退出」结束；遇到需求我会先出设计单，你回复「确认」才建模。")
        while True:
            try:
                line = input("你> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            if line.lower() in ("退出", "exit", "quit", "q", "bye"):
                break
            r = ag.ask(line, backend=a.backend)
            print("助手> " + (r.get("reply") or ""))
            if r.get("tool_trace"):
                print("（工具调用：%s）" % " → ".join("%s(%s)" % (t["tool"], "ok" if t["ok"] else "失败") for t in r["tool_trace"]))
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
