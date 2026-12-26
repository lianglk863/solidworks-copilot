# -*- coding: utf-8 -*-
"""运动算例仿真（V3.4.0）：在装配体 **副本** 上建 SolidWorks Motion 算例要素并求解，不覆盖原装配。

能力范围（真机 SW 2023 已验证）：
- 取/建运动算例：IModelDocExtension.GetMotionStudyManager → GetMotionStudyNames / GetMotionStudy；
  该对象是 SolidWorks MotionStudy 类型库的晚绑定对象，零参方法（Activate / Calculate / Stop）
  直接以属性访问触发执行，GetDuration / GetTime / IsPlaying / GetMotionFeaturesCount 同为属性读取。
- 引力：MotionStudy.CreateDefinition(74=AEMGravity) → Strength → CreateFeature。
- 马达：MotionStudy.CreateDefinition(78=旋转 / 77=直线) → ConstantSpeedMotor(speed) /
  DirectionReference=选中面 / RelativeComponent=组件 / ReverseDirection → CreateFeature。
- 求解：SetDuration(秒) → Calculate → 轮询 IsPlaying 直到结束 → GetResults(1).IsOutOfDate 判结果有效性。
- 保存副本后会重新打开读回运动要素数（saved_motion_features），确认运动算例写进了文件。

真机验证（bracket.SLDASM 副本，4 组件：base-1 / gusset-1 / gusset-2 / upright-1）：
  引力 9.8 m/s² + gusset-1 平面上的旋转马达 0.5 rad/s，duration=2.0s
  → 运动要素 旋转马达1(AEMRotationalMotor)、引力(AEMGravity)；Calculate 返回 True，GetTime=2.0，
    GetResults(1).IsOutOfDate=False。
"""

import hashlib
import math
import os
import shutil
import time

KINDS = ("rotary", "linear")
FACES = ("plane", "cylinder")
FID_GRAVITY = 74          # swFmAEMGravity
FID_LINEAR_MOTOR = 77     # swFmAEMLinearMotor
FID_ROTARY_MOTOR = 78     # swFmAEMRotationalMotor
DEFAULT_GRAVITY = 9.80665
MIN_DURATION_S = 0.05
MAX_DURATION_S = 60.0
MAX_SPEED = 1000.0
MAX_FACE_INDEX = 1000
CALC_TIMEOUT_S = 20.0


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _num(v, lo, hi, label, errs, allow_zero=False):
    if not _is_num(v):
        errs.append("%s 必须是数字" % label)
        return None
    f = float(v)
    low_ok = (f >= lo) if allow_zero else (f > lo)
    if not low_ok or f > hi:
        errs.append("%s 超出范围（%s, %s]：%r" % (label, lo, hi, v))
        return None
    return f


def validate_spec(spec):
    """校验运动算例规格，返回 (norm, errs)。纯函数，离线可测。"""
    errs = []
    if not isinstance(spec, dict):
        return None, ["spec 必须是对象：{duration, gravity, motor, study}"]
    duration = _num(spec.get("duration", 2.0), MIN_DURATION_S, MAX_DURATION_S, "duration", errs)

    gravity = spec.get("gravity")
    g = None
    if gravity is True:
        g = {"strength": DEFAULT_GRAVITY}
    elif gravity in (None, False):
        g = None
    elif isinstance(gravity, dict):
        strength = _num(gravity.get("strength", DEFAULT_GRAVITY), 0.0, 100000.0, "gravity.strength", errs, allow_zero=True)
        g = {"strength": strength}
    else:
        errs.append("gravity 只能是 false / true / {strength}")

    motor = spec.get("motor")
    m = None
    if motor is not None:
        if not isinstance(motor, dict):
            errs.append("motor 必须是对象：{kind, component, face, speed, reverse}")
        else:
            kind = str(motor.get("kind") or "rotary").strip().lower()
            if kind not in KINDS:
                errs.append("motor.kind 只能是 rotary（旋转马达）/ linear（直线马达）")
            comp = str(motor.get("component") or "").strip()
            if not comp or len(comp) > 80:
                errs.append("motor.component 必须是非空组件名（≤80 字符，如 gusset-1）")
            face = motor.get("face", "plane")
            if isinstance(face, bool):
                errs.append("motor.face 只能是 plane / cylinder 或面序号（整数）")
                face = None
            elif isinstance(face, str):
                fl = face.strip().lower()
                if fl not in FACES:
                    errs.append("motor.face 字符串只能是 plane / cylinder")
                    face = None
                else:
                    face = fl
            elif isinstance(face, int):
                if not (0 <= face <= MAX_FACE_INDEX):
                    errs.append("motor.face 序号必须在 0..%d" % MAX_FACE_INDEX)
                    face = None
            else:
                errs.append("motor.face 只能是 plane / cylinder 或面序号（整数）")
                face = None
            speed = _num(motor.get("speed", 1.0), 0.0, MAX_SPEED, "motor.speed", errs)
            rev = motor.get("reverse", False)
            if not isinstance(rev, bool):
                errs.append("motor.reverse 必须是布尔值")
            m = {"kind": kind, "component": comp, "face": face, "speed": speed, "reverse": rev}

    if g is None and m is None:
        errs.append("spec 至少要有 gravity 或 motor 之一（否则没有可求解的运动要素）")

    study = spec.get("study")
    if study is not None:
        if not isinstance(study, str) or not study.strip() or len(study) > 60:
            errs.append("study 必须是已存在的运动算例名（≤60 字符）或留空")
            study = None
        else:
            study = study.strip()
    if errs:
        return None, errs
    return {"duration": duration, "gravity": g, "motor": m, "study": study}, []


def _call(o, n, *a):
    v = getattr(o, n)
    return v(*a) if callable(v) else v


def motion_sim(file_path, spec, out_path=None, mock=False):
    """在装配体副本上做 Motion 运动算例：引力 + 恒速马达 → 设定时长 → 计算 → 读结果有效性。"""
    norm, errs = validate_spec(spec)
    if errs:
        return {"ok": False, "status": "needs_input", "code": "SPEC_INVALID", "errors": errs,
                "text": "运动算例规格不合法，未执行：" + "；".join(errs)}
    src = os.path.abspath(str(file_path or ""))
    if not os.path.isfile(src) or not src.lower().endswith(".sldasm"):
        return {"ok": False, "status": "needs_input", "code": "BAD_SOURCE", "text": "需要存在的 .SLDASM 装配体：%s" % src}
    if out_path is None:
        out_path = os.path.splitext(src)[0] + "_motion.SLDASM"
    out_path = os.path.abspath(str(out_path))
    if not out_path.lower().endswith(".sldasm"):
        return {"ok": False, "status": "needs_input", "code": "BAD_OUT_PATH", "text": "out_path 必须是 .SLDASM：%s" % out_path}
    if os.path.normcase(out_path) == os.path.normcase(src):
        return {"ok": False, "status": "needs_input", "code": "OVERWRITE_REFUSED", "text": "out_path 不能等于源装配体（不覆盖原文件）"}
    if os.path.exists(out_path):
        return {"ok": False, "status": "needs_input", "code": "OUTPUT_EXISTS", "text": "out_path 已存在，拒绝覆盖：%s" % out_path}
    if mock:
        steps = []
        if norm["gravity"] is not None:
            steps.append({"i": len(steps), "type": "gravity", "ok": True, "mock": True})
        if norm["motor"] is not None:
            steps.append({"i": len(steps), "type": "motor", "ok": True, "mock": True})
        steps.append({"i": len(steps), "type": "duration", "seconds": norm["duration"], "ok": True, "mock": True})
        steps.append({"i": len(steps), "type": "calculate", "ok": True, "mock": True})
        return {"ok": True, "status": "deck_only", "mock": True, "out_path": out_path, "steps": steps,
                "text": "演练模式（mock）：%d 步运动算例流程，未连接 SolidWorks，未生成副本。" % len(steps)}

    import trust
    raw = None
    try:
        import sw_conn
        from sw_conn import typed
        sw = sw_conn.connect()
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "code": "SW_UNAVAILABLE", "text": "SolidWorks 不可用，未执行：%s" % e}
    sha0 = _sha(src)
    try:
        shutil.copyfile(src, out_path)
    except Exception as e:
        return {"ok": False, "status": "failed", "code": "COPY_FAILED", "text": "复制装配体失败：%r" % (e,)}
    try:
        raw = sw.OpenDoc(out_path, 2)
        if raw is None:
            return {"ok": False, "status": "failed", "code": "OPEN_FAILED", "text": "SolidWorks 打不开装配体副本：%s" % out_path}
        d = typed("IModelDoc2", raw)
        asm = typed("IAssemblyDoc", raw)
        ext = typed("IModelDocExtension", d.Extension)
        ms = ext.GetMotionStudyManager()
        if ms is None:
            return {"ok": False, "status": "failed", "code": "MOTION_UNAVAILABLE", "text": "取不到 MotionStudyManager（Motion 未安装/未加载？）"}
        names = [str(x) for x in (ms.GetMotionStudyNames or ())]
        study_name = norm["study"]
        if study_name and study_name not in names:
            return {"ok": False, "status": "needs_input", "code": "STUDY_NOT_FOUND",
                    "text": "指定运动算例 %r 不存在，现有：%s" % (study_name, names)}
        created = False
        if not names:
            try:
                ms.CreateMotionStudy()
            except Exception:
                pass                              # 晚绑定返回对象包装会抛错，但算例已建；看名单
            names = [str(x) for x in (ms.GetMotionStudyNames or ())]
            if not names:
                return {"ok": False, "status": "failed", "code": "CREATE_STUDY_FAILED", "text": "装配体内建运动算例失败"}
            created = True
        if not study_name:
            study_name = names[-1] if created else names[0]
        st = ms.GetMotionStudy(study_name)
        if st is None:
            return {"ok": False, "status": "failed", "code": "STUDY_UNAVAILABLE", "text": "取不到运动算例 %r" % study_name}
        try:
            st.Activate
            active = bool(st.IsActive)
        except Exception:
            active = False

        def read_feats():
            rawf = st.GetMotionFeatures
            if rawf is None:
                return []
            if not isinstance(rawf, (list, tuple)):
                rawf = [rawf]
            out = []
            for f in rawf:
                try:
                    ff = typed("IFeature", f)
                    out.append({"name": str(_call(ff, "Name")), "type": str(_call(ff, "GetTypeName"))})
                except Exception as e:
                    out.append({"name": "?", "type": "?", "error": "%s" % (e,)})
            return out

        before = read_feats()
        steps = []
        # ---- 引力 ----
        if norm["gravity"] is not None:
            s = {"i": len(steps), "type": "gravity", "ok": False, "strength": norm["gravity"]["strength"]}
            try:
                fd = st.CreateDefinition(FID_GRAVITY)
                if fd is None:
                    raise RuntimeError("CreateDefinition(74) 返回 None（运动算例未激活？active=%r）" % active)
                fd.Strength = norm["gravity"]["strength"]
                s["strength_readback"] = float(fd.Strength)
                okc = st.CreateFeature(fd)
                if okc is None:
                    raise RuntimeError("CreateFeature 返回 None（引力）")
                after = read_feats()
                new = [f for f in after if f["name"] not in [b["name"] for b in before]]
                hit = [f for f in new if f["type"] == "AEMGravity"]
                if not hit:
                    raise RuntimeError("特征未新增 AEMGravity（新要素：%s）" % new)
                s["feature"] = hit[0]["name"]
                s["feature_type"] = hit[0]["type"]
                s["ok"] = True
                before = after
            except Exception as e:
                s["error"] = "%s" % (e,)
            steps.append(s)
        # ---- 马达 ----
        if norm["motor"] is not None and all(x["ok"] for x in steps):
            mo = norm["motor"]
            s = {"i": len(steps), "type": "motor", "ok": False, "kind": mo["kind"],
                 "component": mo["component"], "speed": mo["speed"]}
            try:
                comps = asm.GetComponents(True) or []
                target = None
                comp_names = []
                for c in comps:
                    cc = typed("IComponent2", c)
                    try:
                        nm = str(_call(cc, "Name2"))
                    except Exception:
                        continue
                    comp_names.append(nm)
                    if nm == mo["component"] and target is None:
                        target = cc
                s["components"] = comp_names
                if target is None:
                    raise RuntimeError("装配体里找不到组件 %r（现有：%s）" % (mo["component"], comp_names))
                raw_body = target.GetBody()
                bodies = raw_body if isinstance(raw_body, (list, tuple)) else ([raw_body] if raw_body is not None else [])
                faces = []
                for b in bodies:
                    faces.extend(typed("IBody2", b).GetFaces() or [])
                if not faces:
                    raise RuntimeError("组件 %s 没有可选的实体面" % mo["component"])
                pick_idx = None
                face_desc = []
                for k, f in enumerate(faces):
                    ff = typed("IFace2", f)
                    try:
                        surf = typed("ISurface", ff.GetSurface())
                    except Exception:
                        continue
                    is_plane = bool(_safe_bool(surf, "IsPlane"))
                    is_cyl = bool(_safe_bool(surf, "IsCylinder"))
                    face_desc.append({"index": k, "plane": is_plane, "cylinder": is_cyl})
                    if pick_idx is None:
                        if isinstance(mo["face"], int) and mo["face"] == k:
                            pick_idx = k
                        elif mo["face"] == "plane" and is_plane:
                            pick_idx = k
                        elif mo["face"] == "cylinder" and is_cyl:
                            pick_idx = k
                s["faces"] = face_desc
                if pick_idx is None:
                    raise RuntimeError("组件 %s 上找不到 face=%r 的面（共 %d 个面）" % (mo["component"], mo["face"], len(faces)))
                s["face_index"] = pick_idx
                face = typed("IFace2", faces[pick_idx])
                d.ClearSelection2(True)
                if not typed("IEntity", face).Select4(False, None):
                    raise RuntimeError("选不中组件 %s 的第 %d 个面" % (mo["component"], pick_idx))
                sel = typed("ISelectionMgr", d.SelectionManager).GetSelectedObject6(1, -1)
                mfd = st.CreateDefinition(FID_LINEAR_MOTOR if mo["kind"] == "linear" else FID_ROTARY_MOTOR)
                if mfd is None:
                    raise RuntimeError("CreateDefinition(%d) 返回 None" % (FID_LINEAR_MOTOR if mo["kind"] == "linear" else FID_ROTARY_MOTOR))
                mfd.ConstantSpeedMotor(mo["speed"])
                mfd.DirectionReference = sel
                mfd.RelativeComponent = target
                mfd.ReverseDirection = bool(mo["reverse"])
                try:
                    s["velocity_readback"] = float(mfd.Velocity)
                except Exception:
                    pass
                okc = st.CreateFeature(mfd)
                if okc is None:
                    raise RuntimeError("CreateFeature 返回 None（马达）")
                want_type = "AEMLinearMotor" if mo["kind"] == "linear" else "AEMRotationalMotor"
                after = read_feats()
                new = [f for f in after if f["name"] not in [b["name"] for b in before]]
                hit = [f for f in new if f["type"] == want_type]
                if not hit:
                    raise RuntimeError("特征未新增 %s（新要素：%s）" % (want_type, new))
                s["feature"] = hit[0]["name"]
                s["feature_type"] = hit[0]["type"]
                s["ok"] = True
                before = after
            except Exception as e:
                s["error"] = "%s" % (e,)
            steps.append(s)
        # ---- 时长 ----
        steps.append({"i": len(steps), "type": "duration", "seconds": norm["duration"], "ok": False})
        try:
            sd = steps[-1]
            ret = st.SetDuration(norm["duration"])
            dur = float(st.GetDuration)
            sd["duration_readback"] = dur
            sd["ok"] = bool(ret) and abs(dur - norm["duration"]) <= 0.05
            if not sd["ok"]:
                sd["error"] = "SetDuration 返回 %r，回读 %s" % (ret, dur)
        except Exception as e:
            steps[-1]["error"] = "%s" % (e,)
        # ---- 计算 ----
        calc = {"i": len(steps), "type": "calculate", "ok": False}
        steps.append(calc)
        if all(x["ok"] for x in steps[:-1]):
            try:
                t0 = time.time()
                calc_ret = getattr(st, "Calculate")      # 零参方法：属性访问即执行（触发第 1 次可能返回 True）
                time.sleep(0.2)
                deadline = time.time() + CALC_TIMEOUT_S
                while time.time() < deadline:
                    try:
                        if not bool(st.IsPlaying):
                            break
                    except Exception:
                        break
                    time.sleep(0.3)
                still = False
                try:
                    still = bool(st.IsPlaying)
                except Exception:
                    pass
                if still:
                    try:
                        st.Stop
                    except Exception:
                        pass
                calc["calculate_ret"] = bool(calc_ret) if isinstance(calc_ret, bool) else str(calc_ret)
                calc["elapsed_s"] = round(time.time() - t0, 2)
                calc["still_playing_after_timeout"] = still
                calc["sim_time_s"] = float(st.GetTime)
                res = st.GetResults(1)
                ood = None
                valid = False
                if res is not None:
                    try:
                        ood = bool(res.IsOutOfDate)
                        valid = not ood
                    except Exception:
                        pass
                calc["results_valid"] = valid
                calc["results_out_of_date"] = ood
                try:
                    res2 = st.GetResults(2)
                    calc["results_alt_out_of_date"] = bool(res2.IsOutOfDate) if res2 is not None else None
                except Exception:
                    pass
                calc["ok"] = bool(valid and calc["sim_time_s"] > 0)
                if not calc["ok"]:
                    calc["error"] = "结果无效（GetResults(1)=%r，IsOutOfDate=%r，sim_time=%s）" % (res is not None, ood, calc["sim_time_s"])
            except Exception as e:
                calc["error"] = "%s" % (e,)
        else:
            calc["error"] = "前置步骤未全部成功，未计算"
        feats = read_feats()
        ok_all = all(x["ok"] for x in steps)
        saved = False
        size = 0
        saved_check = None
        if ok_all:
            try:
                ret_save = d.SaveAs3(out_path, 0, 1)
                saved = (ret_save == 0) and os.path.isfile(out_path)
                size = os.path.getsize(out_path) if saved else 0
                if not saved:
                    steps.append({"i": len(steps), "type": "save", "ok": False, "error": "SaveAs3 返回 %r" % (ret_save,)})
                    ok_all = False
            except Exception as e:
                steps.append({"i": len(steps), "type": "save", "ok": False, "error": "%s" % (e,)})
                ok_all = False
        sha1 = _sha(src)
        source_unchanged = sha0 == sha1
        # 保存后重开读回（确认运动要素写进文件）
        if ok_all and saved:
            try:
                sw.CloseDoc(out_path)
                raw = None
                raw2 = sw.OpenDoc(out_path, 2)
                if raw2 is not None:
                    d2 = typed("IModelDoc2", raw2)
                    ms2 = typed("IModelDocExtension", d2.Extension).GetMotionStudyManager()
                    names2 = [str(x) for x in (ms2.GetMotionStudyNames or ())]
                    st2 = ms2.GetMotionStudy(study_name) if study_name in names2 else (ms2.GetMotionStudy(names2[0]) if names2 else None)
                    if st2 is not None:
                        try:
                            st2.Activate            # 重开后要素数是惰性的：先激活算例再读
                            time.sleep(0.3)
                        except Exception:
                            pass
                    saved_check = {"reopened": True, "studies": names2,
                                   "motion_features": int(st2.GetMotionFeaturesCount) if st2 is not None else 0,
                                   "duration": float(st2.GetDuration) if st2 is not None else None}
                    sw.CloseDoc(out_path)
                else:
                    saved_check = {"reopened": False}
            except Exception as e:
                saved_check = {"reopened": False, "error": "%s" % (e,)}
        steps_ok = all(x["ok"] for x in steps if x["type"] != "save")
        status = "ok" if (ok_all and saved and source_unchanged) else ("needs_input" if not steps_ok else "failed")
        done = sum(1 for s in steps if s.get("ok"))
        dur_step = next((x for x in steps if x["type"] == "duration"), {})
        txt = "运动算例%s：%d/%d 步成功，算例「%s」%s；时长回读 %s s，计算耗时 %s s，仿真时刻 %s s，结果%s；运动要素 %d 个%s；%s" % (
            "完成" if status == "ok" else "未完成", done, len(steps), study_name,
            "已激活" if active else "未激活", dur_step.get("duration_readback"),
            calc.get("elapsed_s"), calc.get("sim_time_s"),
            "有效" if calc.get("results_valid") else "无效/未取到", len(feats),
            ("，保存并重开读回运动要素 %s 个" % saved_check.get("motion_features")) if saved_check else "",
            ("源装配体未改动，副本已保存 " + out_path) if (saved and source_unchanged) else "未保存或源文件异常")
        bad = [s for s in steps if not s.get("ok")]
        if bad:
            txt += " 失败：" + "；".join("%s:%s" % (s.get("type"), s.get("error")) for s in bad)
        return {"ok": status == "ok", "status": status, "out_path": out_path, "saved": saved, "bytes": size,
                "source_unchanged": source_unchanged, "study": study_name, "study_created": created,
                "study_activated": active, "motion_features": feats, "steps": steps,
                "saved_check": saved_check, "mock": False, "text": txt}
    except Exception as e:
        st = "deck_only" if trust.is_sw_unavailable(e) else "failed"
        return {"ok": False, "status": st, "code": "MOTION_ERROR", "out_path": out_path,
                "text": "运动算例异常：%r" % (e,)}
    finally:
        try:
            if raw is not None:
                sw.CloseDoc(out_path)
        except Exception:
            pass


def _safe_bool(surf, name):
    try:
        v = getattr(surf, name)
        return bool(v() if callable(v) else v)
    except Exception:
        return False
