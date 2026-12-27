# -*- coding: utf-8 -*-
"""生成式/反求 CAD 模型适配层（V3.8）：只做诚实接线，绝不伪造神经推理结果。

本模块把公开生成式/反求 CAD 项目登记为「候选初模提议器」，并记录可核验的
许可、训练数据、评测基准与运行前置条件：
  - CAD-Recode（filaPro/cad-recode, ICCV 2025）：Qwen2-1.5B + 单层点云投影 →
    CadQuery Python 程序；权重/数据集 CC-BY-NC-4.0（非商用）；训练语料为 100 万
    程序化干净 CAD 点云，评测 DeepCAD / Fusion360 / CC3D。
  - UniCAD-MLLM（arXiv 2606.05058）：Qwen2-VL-2B + 点云线性投影 → CadQuery 程序；
    4 个固定位姿重渲染视图；8×A800 训练约 800 GPU 小时。
  - VGGT-CAD（arXiv 2609.21225）：VGGT 几何先验 + 相机条件 token + 非自回归
    CAD 命令解码；VideoCAD 由 ABC-mono 重渲染 36 视图构建；论文报告命令准确率
    0.8213、参数准确率 0.7104、B-Rep 无效率 0.3020（即约三成命令序列无法编译）。
  - VGGT（facebookresearch/vggt, CVPR 2025）：前馈相机/深度/点云先验，代码允许
    商用但 VGGT-1B 原始权重非商用（VGGT-1B-Commercial 另授权）；只出几何先验，
    不直接输出 CAD 命令序列。

设计门禁：
  1. 未完成「GPU + 权重 + 兼容 CadQuery/OCP 后端」实跑前置检查前，调用一律返回
     status='needs_adapter' / code='UPSTREAM_UNAVAILABLE'，不生成假候选；
  2. 不 eval 任意模型生成的 Python 字符串；外部模型必须输出受控 cadcmd/1 程序，
     由 pipeline/cad_candidate.validate_program 做语法/范围校验后再编译；
  3. 明确标注 clean_rerender_benchmark=True、shop_phone_domain_shift='unverified'，
     即「干净重渲染训练 → 车间手机随手拍」迁移未经证据支持。
"""
import importlib.util
import json
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HF_HUB = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
CONFIG_ENV = "SW_AI_NEURAL_BACKEND_CONFIG"
DEFAULT_CONFIG = os.path.join(ROOT, "config", "neural_backends.json")
BACKEND_REGISTRY = {}

UPSTREAM_MODELS = {
    "cad_recode": {
        "name": "CAD-Recode",
        "repo": "https://github.com/filaPro/cad-recode",
        "paper": "arXiv:2412.14042 / ICCV 2025",
        "license": "code/model/dataset CC-BY-NC-4.0 (非商用)",
        "license_spdx": "CC-BY-NC-4.0",
        "commercial_use_allowed": False,
        "commercial_block_reason": "权重/代码/数据集均为 CC-BY-NC-4.0：禁止商用；商用须换可商用权重或自训",
        "backbone": "Qwen2-1.5B + 单层点云线性投影",
        "output": "CadQuery Python 程序",
        "training_data": "100 万程序化生成的干净 CAD 点云（合成）",
        "benchmarks": ["DeepCAD", "Fusion360", "CC3D"],
        "weights_repo": "filapro/cad-recode-v1.5",
        "needs_cadquery": True,
        "needs_gpu": True,
        "published_invalid_rate": None,
        "domain_shift": "unverified",
    },
    "unicad_mllm": {
        "name": "UniCAD-MLLM",
        "repo": "https://arxiv.org/abs/2606.05058",
        "paper": "arXiv:2606.05058 (SenseTime Research / Tetras.AI)",
        "license": "论文承诺开源数据集/代码/权重，商用许可需逐项核验",
        "license_spdx": "UNVERIFIED",
        "commercial_use_allowed": False,
        "commercial_block_reason": "商用许可未核验（fail-closed 按不可商用处理）",
        "backbone": "Qwen2-VL-2B + 256 点 FPS 线性投影",
        "output": "CadQuery 程序 / CAD 问答文本",
        "training_data": "UniCAD 基准，4 个固定位姿重渲染视图 + 草图合成",
        "benchmarks": ["UniCAD", "Fusion360"],
        "weights_repo": None,
        "needs_cadquery": True,
        "needs_gpu": True,
        "published_invalid_rate": None,
        "domain_shift": "unverified",
    },
    "vggt_cad": {
        "name": "VGGT-CAD",
        "repo": "https://arxiv.org/abs/2609.21225",
        "paper": "arXiv:2609.21225",
        "license": "未确认公开训练权重与代码仓库",
        "license_spdx": "UNVERIFIED",
        "commercial_use_allowed": False,
        "commercial_block_reason": "权重/代码仓库与许可均未确认（fail-closed 按不可商用处理）",
        "backbone": "VGGT 几何先验 + 相机 token + 可变视图聚合 + 非自回归解码",
        "output": "草图/拉伸 CAD 命令序列",
        "training_data": "VideoCAD（ABC-mono 208853 模型重渲染 36 视图，7518708 帧）",
        "benchmarks": ["VideoCAD"],
        "weights_repo": None,
        "needs_cadquery": False,
        "needs_gpu": True,
        "published_invalid_rate": 0.3020,
        "published_command_acc": 0.8213,
        "published_param_acc": 0.7104,
        "domain_shift": "unverified",
    },
    "vggt": {
        "name": "VGGT",
        "repo": "https://github.com/facebookresearch/vggt",
        "paper": "CVPR 2025",
        "license": "代码允许商用；VGGT-1B 原始权重非商用，VGGT-1B-Commercial 另授权",
        "license_spdx": "MIXED(code commercial / VGGT-1B weights non-commercial)",
        "commercial_use_allowed": False,
        "commercial_block_reason": "VGGT-1B 原始权重非商用；商用须改用 VGGT-1B-Commercial 另授权权重",
        "backbone": "前馈多视图 Transformer",
        "output": "相机内外参 / 深度 / 点图 / 点轨迹（不直接输出 CAD 命令）",
        "training_data": "多视图场景重建语料",
        "benchmarks": ["Co3D"],
        "weights_repo": "facebook/VGGT-1B",
        "needs_cadquery": False,
        "needs_gpu": True,
        "published_invalid_rate": None,
        "domain_shift": "unverified",
    },
}


def license_info(model):
    """模型许可元数据（供门禁与报告引用）；未登记模型 fail-closed。"""
    meta = UPSTREAM_MODELS.get(model)
    if not meta:
        return {"model": model, "known": False, "license": None, "license_spdx": "UNKNOWN",
                "commercial_use_allowed": False,
                "commercial_block_reason": "未登记模型，按不可商用处理"}
    return {"model": model, "known": True, "name": meta.get("name"),
            "license": meta.get("license"), "license_spdx": meta.get("license_spdx"),
            "commercial_use_allowed": bool(meta.get("commercial_use_allowed")),
            "commercial_block_reason": meta.get("commercial_block_reason")}


def _has_local_weights(repo_id):
    if not repo_id:
        return False
    folder = "models--" + repo_id.replace("/", "--")
    return os.path.isdir(os.path.join(HF_HUB, folder))


def _cadquery_compatible():
    try:
        import cadquery as cq  # noqa: F401
        return True, ""
    except Exception as e:
        return False, repr(e)


def runtime_probe():
    """本机真实运行前置探测；不下载权重、不假装已接线。"""
    torch_spec = importlib.util.find_spec("torch")
    tf_spec = importlib.util.find_spec("transformers")
    torch_ok = False
    cuda_ok = False
    torch_ver = None
    if torch_spec is not None:
        try:
            import torch
            torch_ok = True
            torch_ver = torch.__version__
            cuda_ok = bool(torch.cuda.is_available())
        except Exception:
            pass
    cq_ok, cq_err = _cadquery_compatible()
    checked = {}
    for mid, meta in UPSTREAM_MODELS.items():
        wr = meta["weights_repo"]
        checked[mid] = {
            "weights_repo": wr,
            "weights_cached": _has_local_weights(wr) if wr else False,
            "needs_gpu": meta["needs_gpu"],
            "needs_cadquery": meta["needs_cadquery"],
            "ready": bool(torch_ok and (not meta["needs_gpu"] or cuda_ok) and
                          (not meta["needs_cadquery"] or cq_ok) and
                          wr and _has_local_weights(wr)),
        }
    return {
        "ok": False,  # 本机默认无已接线可用神经候选模型
        "torch": torch_ok, "torch_version": torch_ver, "cuda": cuda_ok,
        "transformers": tf_spec is not None,
        "cadquery_compatible": cq_ok, "cadquery_error": cq_err,
        "models": checked,
        "clean_rerender_benchmark": True,
        "shop_phone_domain_shift": "unverified",
        "fallback": "pipeline/cad_candidate.local_propose + cadcmd/1 受控命令序列",
        "text": ("torch=%s cuda=%s CadQuery/OCP兼容=%s；公开模型权重未完成实跑接线，"
                 "神经候选不可用，走本地受控候选提议 + 几何内核/视觉判官/人工确认门禁"
                 % (torch_ver or "缺失", cuda_ok, cq_ok)),
    }


def upstream_catalog():
    """公开模型目录 + 本机运行前置，供能力矩阵与报告引用。"""
    probe = runtime_probe()
    items = []
    for mid, meta in UPSTREAM_MODELS.items():
        row = dict(meta)
        row["id"] = mid
        row["runtime"] = probe["models"].get(mid, {})
        items.append(row)
    return {
        "ok": True, "status": "ok", "models": items, "runtime_probe": probe,
        "providers": provider_status(),
        "backend_config_env": CONFIG_ENV, "backend_config_default": DEFAULT_CONFIG,
        "architecture": "AI出候选 → 几何内核校验 → 视觉判官打分 → 人工确认",
        "auto_release_allowed": False,
        "license_gate": {
            "enforced_at": "propose_from_upstream(commercial_use=True)",
            "blocked_code": "UPSTREAM_LICENSE_BLOCKED",
            "commercial_allowed_models": [m for m, x in UPSTREAM_MODELS.items()
                                          if x.get("commercial_use_allowed")],
            "blocked_for_commercial": [m for m, x in UPSTREAM_MODELS.items()
                                       if not x.get("commercial_use_allowed")],
        },
        "limits": [
            "训练/评测以干净重渲染 CAD 数据为主，车间手机随手拍迁移未验证",
            "命令序列失效率高（VGGT-CAD 论文 VideoCAD 多视角 IR=0.3020）",
            "CAD-Recode 权重与数据集 CC-BY-NC-4.0，商用前须换可商用权重或自训",
        ],
    }


def register_backend(model, infer_fn, backend_kind="python_callable", note="",
                     allow_upstream=True):
    """登记进程内推理函数；backend_kind='mock_probe' 仅用于接线自检，不是神经推理。"""
    if model not in UPSTREAM_MODELS:
        raise ValueError("未登记的生成式模型：%r；可选 %s" % (model, ", ".join(UPSTREAM_MODELS)))
    if not callable(infer_fn):
        raise TypeError("infer_fn 必须是 callable，且返回 cadcmd/1 dict")
    BACKEND_REGISTRY[model] = {
        "infer_fn": infer_fn, "backend_kind": backend_kind,
        "note": note, "allow_upstream": bool(allow_upstream)}
    return provider_status()


def unregister_backend(model):
    BACKEND_REGISTRY.pop(model, None)
    return provider_status()


def config_backends(config_path=None):
    """读取 HTTP 推理后端配置：SW_AI_NEURAL_BACKEND_CONFIG 或 config/neural_backends.json。"""
    path = config_path or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG
    if not os.path.isfile(path):
        return {"ok": False, "config_path": os.path.abspath(path), "backends": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        return {"ok": False, "config_path": os.path.abspath(path),
                "backends": [], "error": repr(e)}
    items = raw.get("backends", []) if isinstance(raw, dict) else raw
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and it.get("model") in UPSTREAM_MODELS and it.get("endpoint"):
            e = dict(it)
            e.setdefault("backend_kind", "http_json")
            e.setdefault("timeout_s", 30)
            e["enabled"] = bool(it.get("enabled", True))
            e["allow_upstream"] = bool(it.get("allow_upstream", True))
            out.append(e)
    return {"ok": True, "config_path": os.path.abspath(path), "backends": out}


def _call_http_backend(entry, observation):
    """调用 HTTP 后端，并把服务端自报的 backend_kind/is_neural_inference 一并带回。

    服务端声明优先于配置文件中的传输标签（http_json 只是协议类型，不代表真神经推理）。
    """
    payload = json.dumps({"model": entry["model"], "observation": observation or {}},
                         ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(entry["endpoint"], data=payload,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=float(entry.get("timeout_s") or 30)) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return None, None, {"ok": False, "status": "failed", "code": "UPSTREAM_HTTP_FAILED",
                            "model": entry["model"], "endpoint": entry["endpoint"],
                            "text": "外部 HTTP 推理服务调用失败：%r" % e}
    if isinstance(body, dict):
        meta = {k: body[k] for k in ("backend_kind", "is_neural_inference", "note")
                if k in body}
        if "program" in body:
            return body["program"], meta, None  # str 会触发统一 UNSAFE_CODE_REJECTED
        if "schema" in body and "commands" in body:
            return body, meta, None
        if isinstance(body.get("cadquery_code"), str):
            # C 路线：GPU 侧 CAD-Recode 返回 CadQuery 源码，由本机纯 AST 翻译为 generic_csg
            return {"cadquery_code": body["cadquery_code"],
                    "translation_hint": body.get("translation_hint")}, meta, None
    return None, None, {"ok": False, "status": "rejected", "code": "UPSTREAM_BAD_RESPONSE",
                        "model": entry["model"],
                        "text": ("HTTP 后端须返回 cadcmd/1 对象、{\"program\": {...}} "
                                 "或 {\"cadquery_code\": \"...\"}")}


def _resolve_backend(model, allow_upstream, infer_fn, observation, config_path=None):
    """按显式 infer_fn → 已注册后端 → HTTP 配置后端 的顺序解析推理来源。"""
    if not allow_upstream:
        return None, None, None
    if infer_fn is not None:
        try:
            return infer_fn(observation or {}), {"backend_kind": "infer_fn",
                                                 "source": "python_callable"}, None
        except Exception as e:
            return None, None, {"ok": False, "status": "failed", "code": "UPSTREAM_INFER_FAILED",
                                "model": model, "text": "外部模型推理失败：%r" % e}
    reg = BACKEND_REGISTRY.get(model)
    if reg and reg.get("allow_upstream"):
        try:
            return reg["infer_fn"](observation or {}), {
                "backend_kind": reg.get("backend_kind", "python_callable"),
                "source": "registered", "note": reg.get("note", "")}, None
        except Exception as e:
            return None, None, {"ok": False, "status": "failed", "code": "UPSTREAM_INFER_FAILED",
                                "model": model, "text": "已注册后端推理失败：%r" % e}
    cfg = config_backends(config_path)
    for entry in cfg["backends"]:
        if entry["model"] == model and entry["enabled"] and entry["allow_upstream"]:
            prog, srv_meta, err = _call_http_backend(entry, observation)
            backend = {"backend_kind": entry.get("backend_kind", "http_json"),
                       "source": "http_config", "endpoint": entry["endpoint"],
                       "config_path": cfg["config_path"],
                       "note": entry.get("note", "")}
            if srv_meta:
                if srv_meta.get("backend_kind"):
                    backend["configured_backend_kind"] = backend["backend_kind"]
                    backend["backend_kind"] = srv_meta["backend_kind"]
                if "is_neural_inference" in srv_meta:
                    backend["server_is_neural_inference"] = bool(srv_meta["is_neural_inference"])
                if srv_meta.get("note"):
                    backend["note"] = srv_meta["note"]
            return prog, backend, err
    return None, None, None


def provider_status(config_path=None):
    """查看神经后端接线状态（不暴露 callable 对象）。"""
    cfg = config_backends(config_path)
    reg = [{"model": k, "backend_kind": v.get("backend_kind"), "source": "registered",
            "note": v.get("note", "")} for k, v in BACKEND_REGISTRY.items()]
    conf = [{"model": x["model"], "backend_kind": x.get("backend_kind"),
             "endpoint": x["endpoint"], "enabled": x["enabled"]}
            for x in cfg["backends"]]
    probe = runtime_probe()
    return {"ok": True, "registered": reg, "configured": conf,
            "config_path": cfg["config_path"], "local_runtime_ready": probe["ok"],
            "runtime_probe_summary": {k: v["ready"] for k, v in probe["models"].items()},
            "text": "已注册后端 %d 个、HTTP 配置后端 %d 个；本机官方权重就绪 %d 个" % (
                len(reg), len(conf), sum(1 for v in probe["models"].values() if v["ready"]))}


def propose_from_upstream(model, observation=None, allow_upstream=False,
                          infer_fn=None, out_dir=None, config_path=None,
                          allow_sandbox=False, commercial_use=False):
    """外部神经候选接线口：显式授权 + 真实推理后端 + 受控 cadcmd/1 输出。

    推断来源优先级：infer_fn 参数 → register_backend 注册函数 → HTTP 配置文件。
    拒绝执行任何 Python 源码字符串；不自动放行，必须进入四段式门禁。
    V3.13 许可门禁：commercial_use=True 时，模型 license 非可商用（NC/未核验）一律在调用
    任何推理后端之前返回 UPSTREAM_LICENSE_BLOCKED；返回值均携带 license 字段。
    """
    meta = UPSTREAM_MODELS.get(model)
    if not meta:
        return {"ok": False, "status": "needs_input", "code": "UNKNOWN_UPSTREAM_MODEL",
                "text": "未登记的生成式模型：%r；可选 %s" % (model, ", ".join(UPSTREAM_MODELS))}
    lic = license_info(model)
    if commercial_use and not lic["commercial_use_allowed"]:
        return {"ok": False, "status": "rejected", "code": "UPSTREAM_LICENSE_BLOCKED",
                "model": model, "model_name": meta["name"], "license": lic,
                "commercial_use": True, "auto_release_allowed": False,
                "text": "%s 许可不允许商用（%s）：%s；未调用推理后端"
                        % (meta["name"], lic["license_spdx"], lic["commercial_block_reason"])}
    r = _propose_upstream_impl(model, meta, observation, allow_upstream, infer_fn, out_dir,
                               config_path, allow_sandbox)
    if isinstance(r, dict):
        r.setdefault("license", lic)
        r.setdefault("commercial_use", bool(commercial_use))
    return r


def _propose_upstream_impl(model, meta, observation, allow_upstream, infer_fn, out_dir,
                           config_path, allow_sandbox):
    inferred, backend, err = _resolve_backend(
        model, allow_upstream, infer_fn, observation, config_path=config_path)
    if err:
        return err
    from_cadquery = False
    if isinstance(inferred, str):
        return {"ok": False, "status": "rejected", "code": "UNSAFE_CODE_REJECTED",
                "model": model, "backend": backend,
                "text": "拒绝直接执行模型输出的 Python 源码字符串；须转换为 cadcmd/1 受控程序"}
    if isinstance(inferred, dict) and isinstance(inferred.get("cadquery_code"), str) \
            and "commands" not in inferred:
        try:
            from . import cadquery_translator
        except ImportError:
            import cadquery_translator
        tr = cadquery_translator.translate(inferred["cadquery_code"])
        translation = {k: tr[k] for k in ("ok", "status", "code", "text", "errors",
                                          "op_count", "ops", "executed_python") if k in tr}
        if backend is not None:
            backend = dict(backend)
            backend["translation"] = translation
        if not tr.get("ok"):
            kind0 = (backend or {}).get("backend_kind", "unknown")
            is_mock0 = (kind0 == "mock_probe" or
                        (backend or {}).get("server_is_neural_inference") is False)
            if allow_sandbox:
                # V3.10：白名单翻译器覆盖不到的模型输出 → 隔离沙箱执行 → OCP 内核复检的 STEP 候选
                try:
                    from . import sandbox_exec
                except ImportError:
                    import sandbox_exec
                sb = sandbox_exec.execute_cadquery(
                    inferred["cadquery_code"],
                    out_dir=os.path.join(out_dir or os.getcwd(), "sandbox"),
                    name="upstream_%s" % model)
                sandbox = {k: sb[k] for k in ("ok", "status", "code", "text", "step", "engine",
                                              "isolation", "kernel", "stats", "elapsed_ms",
                                              "violation") if k in sb}
                if sb.get("ok"):
                    sandbox["trace"] = sb.get("trace")
                    # V3.11 回退路径：沙箱 trace → cadcmd/1 重建 + 体积交叉校验（失败降级 STEP 候选 L2）
                    try:
                        from . import sandbox_feature
                    except ImportError:
                        import sandbox_feature
                    rb = sandbox_feature.rebuild(
                        sb, out_dir=os.path.join(out_dir or os.getcwd(), "sandbox_feature"),
                        name="upstream_%s" % model, compile_check=True)
                    common = {"ok": True, "status": "ok", "model": model,
                              "model_name": meta["name"], "step": sb["step"],
                              "kernel": sb.get("kernel"), "sandbox": sandbox,
                              "translation": translation, "backend": backend,
                              "is_neural_inference": not is_mock0,
                              "domain_shift": "unverified", "clean_rerender_benchmark": True,
                              "auto_release_allowed": False}
                    if rb.get("ok"):
                        return dict(common, program=rb["program"],
                                    program_source="sandbox_trace_rebuilt",
                                    volume_check=rb.get("volume_check"),
                                    editable_rebuild={"ok": True, "code": None,
                                                      "text": rb.get("text")},
                                    text=("翻译器未覆盖（%s）；沙箱执行后由 trace 重建为可编辑 cadcmd/1 程序"
                                          "（与沙箱 STEP 体积交叉校验通过），可交 candidate_delivery 出"
                                          "原生可编辑特征树；沙箱为进程级隔离（非容器/非网络隔离），"
                                          "仍须视觉判官与人工确认" % tr.get("code")))
                    return dict(common, program=None,
                                program_source="sandbox_step",
                                editable_rebuild={"ok": False, "code": rb.get("code"),
                                                  "text": rb.get("text"),
                                                  "volume_check": rb.get("volume_check")},
                                text=("翻译器未覆盖（%s），已转入隔离沙箱执行并经 OCP 内核复检为 STEP 候选；"
                                      "trace 重建不可用（%s）→ 降级为 STEP 候选；沙箱为进程级隔离"
                                      "（非容器/非网络隔离），仍须视觉判官与人工确认"
                                      % (tr.get("code"), rb.get("code"))))
                return {"ok": False, "status": "rejected", "code": "SANDBOX_CANDIDATE_FAILED",
                        "model": model, "model_name": meta["name"], "backend": backend,
                        "translation": translation, "sandbox": sandbox,
                        "is_neural_inference": not is_mock0, "auto_release_allowed": False,
                        "text": "C 路线 CadQuery 源码未被翻译器接受（%s），隔离沙箱亦未通过（%s）" % (
                            tr.get("code"), sb.get("code"))}
            return {"ok": False, "status": "rejected", "code": "UPSTREAM_TRANSLATE_FAILED",
                    "model": model, "model_name": meta["name"], "backend": backend,
                    "translation": translation, "auto_release_allowed": False,
                    "text": "C 路线 CadQuery 源码未能通过受控翻译（%s）：%s" % (
                        tr.get("code"), tr.get("text"))}
        inferred = tr["program"]
        from_cadquery = True
    probe = runtime_probe()
    if inferred is None:
        reasons = []
        if not probe["cuda"]:
            reasons.append("本机无可用 CUDA/GPU（torch=%s）" % (probe["torch_version"] or "缺失"))
        if not probe["cadquery_compatible"] and meta["needs_cadquery"]:
            reasons.append("CadQuery 与当前 OCP 不兼容：%s" % probe["cadquery_error"])
        wr = meta["weights_repo"]
        if wr and not _has_local_weights(wr):
            reasons.append("未缓存模型权重 %s（未下载/未实跑，不编造神经候选）" % wr)
        if wr is None:
            reasons.append("未确认公开可运行权重/代码仓库（仅论文指标）")
        reasons.append("未登记进程内后端、也未配置可用 HTTP 推理服务")
        if not allow_upstream:
            reasons.append("未显式 allow_upstream=True（默认只走本地受控候选）")
        return {
            "ok": False, "status": "needs_adapter", "code": "UPSTREAM_UNAVAILABLE",
            "model": model, "model_name": meta["name"], "reasons": reasons,
            "runtime_probe": probe, "providers": provider_status(config_path),
            "domain_shift": "unverified", "clean_rerender_benchmark": True,
            "fallback": "cad_candidate.local_propose",
            "auto_release_allowed": False,
            "text": "%s 神经候选不可用：%s" % (meta["name"], "；".join(reasons[:3])),
        }
    try:
        from . import cad_candidate
    except ImportError:
        import cad_candidate
    v = cad_candidate.validate_program(inferred)
    kind = (backend or {}).get("backend_kind", "unknown")
    is_mock = (kind == "mock_probe" or
               (backend or {}).get("server_is_neural_inference") is False)
    return {"ok": bool(v["ok"]), "status": "ok" if v["ok"] else "rejected",
            "code": None if v["ok"] else "UPSTREAM_PROGRAM_INVALID",
            "model": model, "model_name": meta["name"], "program": inferred,
            "validation": v, "backend": backend,
            "is_neural_inference": not is_mock,
            "inference_claim": ("mock_probe 接线自检（非神经推理）" if is_mock
                                else "外部后端返回候选，真实神经推理由部署方保证"),
            "local_runtime_probe": {k: x["ready"] for k, x in probe["models"].items()},
            "domain_shift": "unverified", "clean_rerender_benchmark": True,
            "auto_release_allowed": False,
            "program_source": "cadquery_translated" if from_cadquery else "program_direct",
            "text": ("%s 候选来自 %s，受控命令校验 %s；仍须过四段式门禁" % (
                meta["name"], kind, "通过" if v["ok"] else "未通过"))}


if __name__ == "__main__":
    print(json.dumps(upstream_catalog(), ensure_ascii=False, indent=2))
