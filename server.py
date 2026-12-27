# -*- coding: utf-8 -*-
"""SolidWorks Copilot L2/L3 本地服务（只监听 127.0.0.1）。

用法：
    python server.py              # 真机：附着已运行的 SolidWorks（2023 SP1.0 已实机校准）
    python server.py --mock       # 无 SW 环境：用 sample_state.json 预览面板
    SW_PORT=8765 python server.py
"""
import datetime
import json
import os
import sys
import threading
import time

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.serving import WSGIRequestHandler


class _CloseConnHandler(WSGIRequestHandler):
    """强制 HTTP/1.0：每个响应后关闭连接，避免单线程模式下 keep-alive 连接堆积饿死新请求。"""
    protocol_version = "HTTP/1.0"

import com_worker
import delivery_gates
import dfm
import drawing_check
from drills import drill_engine
import permissions
import review
import selftest
import verification
from rule_engine import error_card, list_error_topics, make_card
from sw_actions import apply_action
from sw_conn import connect
from sw_measure import measure
from sw_state import collect_state

ROOT = os.path.dirname(os.path.abspath(__file__))
PANEL_DIR = os.path.join(ROOT, "panel")
LOG_DIR = os.path.join(ROOT, "logs")
MOCK = os.environ.get("SW_MOCK") == "1" or "--mock" in sys.argv
PORT = int(os.environ.get("SW_PORT", "8765"))

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 体检 PDF ≤ 20MB


@app.after_request
def _no_cache(resp):
    # TaskPane 内嵌 IE WebBrowser 会缓存旧 HTML，禁用缓存保证改版后刷新即生效
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    resp.headers["Connection"] = "close"
    return resp
_sw = None
_sw_error = None
_sw_last_try = 0.0
_RETRY_INTERVAL = 2.0  # 连接失败后 2 秒内不重复尝试，之后自动重连

# V2.3：haunchen/solidworks-mcp 的 STA COM Worker 线程。
# 真机默认开启：所有 COM 调用收敛到单一 STA 线程，HTTP 线程只投递可调用对象并等 Future；
# SW_NO_WORKER=1 可退回旧的单线程直连模式（便于对照排障）。
USE_WORKER = (not MOCK) and (os.name == "nt") and os.environ.get("SW_NO_WORKER") != "1"
_worker = com_worker.STAComWorker.get_instance()


def _ensure_worker():
    """懒启动 STA Worker（导入本模块做单测时不拉线程）。"""
    if USE_WORKER and not _worker.status()["running"]:
        _worker.start(connect_fn=lambda: connect(mock=False))
    return _worker


def _com_call(func, *args, timeout=com_worker.COM_TIMEOUT, **kwargs):
    """统一 COM 调用入口：worker 模式投递 STA 线程，否则旧直连模式。"""
    if USE_WORKER:
        return _ensure_worker().call_with_sw(func, *args, timeout=timeout, **kwargs)
    sw = get_sw()
    if sw is None:
        raise RuntimeError(_sw_error or "未连接 SolidWorks")
    return func(sw, *args, **kwargs)

# 多个面板实例（TaskPane IE + 浏览器）每 2 秒轮询同一状态，短时缓存合并重复 COM 采集，
# 避免单线程模式下 COM 采集成为瓶颈、连接队列被打满导致新请求超时。
_STATE_CACHE = {"t": 0.0, "state": None, "err": None, "dur": 0.0}
_CACHE_LOCK = threading.Lock()  # threaded=True 下保护缓存读-采集-写，避免并发重复采集
_STATE_TTL = 2.0  # 秒：单次采集约 1.5~1.9 s，配合面板 2 s 轮询接近随动；动作后立即失效
_STATE_TTL_MIN = 2.0
_STATE_TTL_MAX = 5.0


def _state_ttl():
    """缓存有效期随单次采集耗时自适应（dur*1.4+0.1，夹在 2~5 s）。

    背景（V2.1.2 实测）：COM 采集 1.7 s + 面板固定 2 s 轮询时，TTL 固定 2 s 会让
    每个 tick 都落在过期边界上触发采集，服务端长期 85% 占用；多一个客户端（浏览器 +
    TaskPane 或外部请求）就在单线程里排队，实测快照延迟飙到 28 s。
    采集完成时刻记 t，按实际耗时给足缓存窗口：常规节奏变为「采一次 → 下一次轮询命中缓存」。
    """
    dur = float(_STATE_CACHE.get("dur") or 0.0)
    return max(_STATE_TTL_MIN, min(_STATE_TTL_MAX, dur * 1.4 + 0.1))

# 活动文档身份跟踪（借鉴 ashuein/solidworks-agent：切换文档即重置会话）：
# 每次真采集后比对文档身份（类型|路径|名称），变了立刻清状态缓存、
# 建议卡会话号 +1（面板据此清掉旧文档的建议卡/体检结果），并记 logs/doc_switch.log。
_DOC_TRACK = {"seen": False, "key": None, "prev": None, "session": 0,
              "changed": False, "changed_at": None}


def doc_identity_key(state):
    """从 state 取文档身份键；无文档返回 None。未保存的新文档没有 path，用 类型|名称 区分。"""
    doc = (state or {}).get("doc") or {}
    if not doc:
        return None
    path = (doc.get("path") or "").strip()
    name = (doc.get("name") or "").strip()
    typ = (doc.get("type") or "").strip()
    if not path and not name:
        return None
    # SolidWorks 文档路径按 Windows 语义大小写不敏感；Linux 上 os.path.normcase 不做归一化
    norm_path = path.replace("\\", "/").lower() if path else ""
    return "%s|%s|%s" % (typ.lower(), norm_path, name.lower())


def _log_doc_switch(prev, cur):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        rec = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
               "event": "doc_identity_changed", "from": prev, "to": cur}
        with open(os.path.join(LOG_DIR, "doc_switch.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def track_doc_state(state):
    """比对文档身份；变更时清状态缓存并重置建议卡会话。首次观察不算切换。返回值：是否发生切换。"""
    key = doc_identity_key(state)
    changed = False
    if _DOC_TRACK["seen"] and key != _DOC_TRACK["key"]:
        changed = True
        _DOC_TRACK["prev"] = _DOC_TRACK["key"]
        _DOC_TRACK["session"] += 1
        _DOC_TRACK["changed_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        _STATE_CACHE["t"] = 0.0  # 清状态缓存：下一次轮询立刻重新采集新文档
        _log_doc_switch(_DOC_TRACK["prev"], key)
    if not _DOC_TRACK["seen"]:
        _DOC_TRACK["seen"] = True
    _DOC_TRACK["key"] = key
    _DOC_TRACK["changed"] = changed
    return changed


def doc_identity_payload():
    return {
        "key": _DOC_TRACK["key"], "session": _DOC_TRACK["session"],
        "changed": _DOC_TRACK["changed"], "previous_key": _DOC_TRACK["prev"],
        "changed_at": _DOC_TRACK["changed_at"],
    }


def _reset_doc_track():
    """单测辅助：清空文档身份跟踪状态。"""
    _DOC_TRACK.update({"seen": False, "key": None, "prev": None, "session": 0,
                       "changed": False, "changed_at": None})
    _STATE_CACHE.update({"t": 0.0, "state": None, "err": None})


def _sw_alive(sw):
    """探活缓存的 COM 连接：SolidWorks 被关掉/重启后旧代理会抛 RPC 错或返回空，必须丢弃重连。"""
    if sw is None:
        return False
    try:
        rn = sw.RevisionNumber()
        if not rn:
            return False
        sw.GetDocuments()
        return True
    except Exception:
        return False


def _drop_sw():
    """丢弃缓存的 SolidWorks 连接并清状态缓存，下一次 get_sw() 会立刻重连。"""
    global _sw, _sw_error, _sw_last_try
    _sw = None
    _sw_error = None
    _sw_last_try = 0.0
    _STATE_CACHE["t"] = 0.0


def get_sw():
    global _sw, _sw_error, _sw_last_try
    if MOCK:
        return None
    if _sw is not None:
        if _sw_alive(_sw):
            return _sw
        print("[sw] 缓存的 SolidWorks 连接已失效（SW 可能重启过），丢弃重连", flush=True)
        _drop_sw()
    now = time.time()
    if _sw_error is not None and (now - _sw_last_try) < _RETRY_INTERVAL:
        return None
    _sw_last_try = now
    try:
        _sw = connect(mock=False)
        _sw_error = None
    except Exception as e:  # 连接失败时记住原因，允许稍后自动重试
        _sw_error = str(e)
    return _sw


def audit(rec):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        rec = dict(rec)
        rec["time"] = datetime.datetime.now().isoformat(timespec="seconds")
        with open(os.path.join(LOG_DIR, "apply.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _collect_with_retry(sw):
    """采集状态；连接在采集途中失效（SW 重启）时立即重连重采一次，避免面板卡在「没有打开文档」。"""
    try:
        state = collect_state(sw, mock=False)
    except Exception as e:
        _drop_sw()
        return None, str(e)
    if (state or {}).get("doc") is None and not _sw_alive(sw):
        print("[sw] 采集到空文档且连接已失效，重连后重采", flush=True)
        _drop_sw()
        sw2 = get_sw()
        if sw2 is not None:
            try:
                return collect_state(sw2, mock=False), None
            except Exception as e:
                _drop_sw()
                return None, str(e)
    return state, None


def _state_safe(use_cache=True):
    if MOCK:
        state = collect_state(None, mock=True)
        track_doc_state(state)
        return state, None
    with _CACHE_LOCK:
        now = time.time()
        if use_cache and (now - _STATE_CACHE["t"]) < _state_ttl():
            return _STATE_CACHE["state"], _STATE_CACHE["err"]
        t0 = now
        if USE_WORKER:
            try:
                state = _com_call(lambda sw: collect_state(sw, mock=False))
                err = None
            except Exception as e:
                state, err = None, str(e)
                if _worker.status().get("error"):
                    err = "%s（%s）" % (err, _worker.status()["error"])
        else:
            sw = get_sw()
            if sw is None:
                state, err = None, _sw_error or "未连接 SolidWorks"
            else:
                state, err = _collect_with_retry(sw)
        done = time.time()
        # t 记「采集完成时刻」：下一轮按距本次返回过了多久判断能否复用缓存
        _STATE_CACHE.update({"t": done, "state": state, "err": err, "dur": done - t0})
        track_doc_state(state)  # 文档变了立刻清缓存（_STATE_CACHE["t"]=0），下一轮重新采集
        return state, err


@app.get("/")
def index():
    return send_from_directory(PANEL_DIR, "index.html")


@app.get("/ie")
def ie_panel():
    """IE11 兼容版面板：给 SolidWorks TaskPane 里的 WebBrowser 控件用。"""
    return send_from_directory(PANEL_DIR, "ie.html")


@app.get("/api/state")
def api_state():
    state, err = _state_safe()
    if err:
        return jsonify({"mock": MOCK, "state": None, "error": err})
    return jsonify({"mock": MOCK, "state": state})


@app.get("/api/card")
def api_card():
    state, err = _state_safe()
    if err:
        return jsonify({"mock": MOCK, "card": None, "error": err})
    return jsonify({"mock": MOCK, "card": make_card(state)})


@app.get("/api/snapshot")
def api_snapshot():
    """一次 COM 采集同时返回 state + card：面板轮询只走这一路，消除单线程排队。"""
    state, err = _state_safe()
    if err:
        return jsonify({"mock": MOCK, "state": None, "card": None, "error": err,
                        "doc_identity": doc_identity_payload()})
    return jsonify({"mock": MOCK, "state": state, "card": make_card(state),
                    "doc_identity": doc_identity_payload()})


@app.get("/api/error_quick")
def api_error_quick():
    """L1 十条报错速查：无参返回目录，?q= 返回对应建议卡（复用 6 栏结构）。"""
    q = request.args.get("q", "").strip()
    if q:
        card = error_card(q)
        if card is None:
            return jsonify({"topics": list_error_topics(), "card": None}), 404
        return jsonify({"card": card})
    return jsonify({"topics": list_error_topics()})


@app.get("/api/selftest")
def api_selftest():
    """一键诊断：逐项报告 COM 只读调用与本地依赖可用性，指出失败项。只读。"""
    if MOCK:
        return jsonify(selftest.run_selftest(sw=None, mock=True, connect_fn=None))
    try:
        return jsonify(_com_call(lambda sw: selftest.run_selftest(sw=sw, mock=False, connect_fn=None)))
    except Exception as e:
        return jsonify({"error": "自检执行失败：%s" % e, "worker": _worker.status()})


@app.post("/api/apply")
def api_apply():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    if not isinstance(action, dict):
        return jsonify({"ok": False, "msg": "缺少 action"}), 400
    # 三级权限 + 禁止自授权：模式由人通过环境变量/本地配置切换，请求体夹带 mode/elevate 一律拒绝
    ok, msg, mode = permissions.gate(action.get("type"), body.get("confirm"), body=body)
    if not ok:
        res = {"ok": False, "msg": msg, "mode": mode}
        audit({"action": action, "result": res, "permission": "refused"})
        return jsonify(res), 400

    if MOCK:
        res = apply_action(None, action, mock=True)
    else:
        try:
            res = _com_call(lambda sw: apply_action(sw, action, mock=False))
        except Exception as e:
            res = {"ok": False, "msg": str(e)}

    with _CACHE_LOCK:
        _STATE_CACHE["t"] = 0.0  # 白名单动作后立刻失效状态缓存，保证面板下一次轮询拿到新状态
    audit({"action": action, "result": res})
    return jsonify(res)


@app.post("/api/drawing_check")
def api_drawing_check():
    """交图体检：PDF/DXF 文本层 ↔ 模型真值，返回 report.json + report.md。只读。"""
    tol = 0.05
    truth = None
    pdf_src = None

    if request.content_type and request.content_type.startswith("multipart/form-data"):
        # 兼容字段 pdf / dxf / file（按浏览器 <input> 字段名）
        up = request.files.get("pdf") or request.files.get("dxf") or request.files.get("file")
        if up and up.filename:
            pdf_src = up.read()
        try:
            tol = float(request.form.get("tol", "0.05"))
        except ValueError:
            tol = 0.05
        tstr = request.form.get("truth")
        if tstr:
            try:
                truth = json.loads(tstr)
            except Exception:
                return jsonify({"error": "truth 不是合法 JSON"}), 400
    else:
        body = request.get_json(silent=True) or {}
        doc_path = body.get("pdf_path") or body.get("dxf_path")
        if doc_path:
            # 防路径穿越：只允许 D:\deliverables 与项目目录内
            root = os.path.normcase(os.path.abspath(doc_path))
            allowed = (os.path.normcase(os.path.abspath("D:/deliverables")),
                       os.path.normcase(os.path.abspath(ROOT)))
            if not any(root.startswith(a) for a in allowed):
                return jsonify({"error": "图纸路径不在允许目录内"}), 400
            if not os.path.isfile(doc_path):
                return jsonify({"error": "图纸文件不存在"}), 404
            pdf_src = doc_path
        try:
            tol = float(body.get("tol", 0.05))
        except (TypeError, ValueError):
            tol = 0.05
        truth = body.get("truth")

    if pdf_src is None:
        return jsonify({"error": "缺少图纸（上传字段 pdf/dxf/file，或 pdf_path/dxf_path）"}), 400

    # 真值来源：请求显式提供 > 真机自动测量 > 无（只做格式检查）
    truth_source = "请求提供"
    if truth is None and not MOCK:
        try:
            truth = _com_call(lambda sw: measure(sw))
            truth_source = "SolidWorks 当前活动文档"
        except Exception as e:
            truth_source = "测量失败：%s" % e
    if truth is None:
        truth_source = "无模型真值（仅格式检查）"

    try:
        rep = drawing_check.check(pdf_src, truth=truth, tol=tol)
    except Exception as e:
        return jsonify({"error": "体检执行失败：%s" % e}), 500
    rep["truth_source"] = truth_source
    rep["truth"] = truth
    return jsonify(rep)


@app.get("/api/drills")
def api_drills():
    """T3 陪练题库目录：可按 cert=CSWA/CSWP、category=轴/板/支架/箱体 过滤。"""
    return jsonify({
        "certs": ["CSWA", "CSWP"], "categories": ["轴", "板", "支架", "箱体"],
        "drills": drill_engine.list_drills(
            cert=request.args.get("cert") or None,
            category=request.args.get("category") or None),
    })


@app.get("/api/drill")
def api_drill():
    """T3 出题：给 drill_id 出指定题；否则按 cert/category 出第一道；不含机器判分期望值。"""
    q = drill_engine.issue(
        drill_id=request.args.get("id") or None,
        cert=request.args.get("cert") or None,
        category=request.args.get("category") or None)
    if q is None:
        return jsonify({"error": "没有匹配的题目"}), 404
    return jsonify(q)


@app.post("/api/drill_grade")
def api_drill_grade():
    """T3 批改：body {drill_id, submission} 按评分点逐条判分；只读，不建模。"""
    body = request.get_json(silent=True) or {}
    drill_id = body.get("drill_id")
    if not drill_id:
        return jsonify({"error": "缺少 drill_id"}), 400
    submission = body.get("submission") or {}
    if not isinstance(submission, dict):
        return jsonify({"error": "submission 必须是对象"}), 400
    res = drill_engine.grade(drill_id, submission)
    # 只有显式 record=true 才写入真实错题历史（面板会带；测试/试跑默认不污染薄弱项）
    if "error" not in res and body.get("record") is True:
        rec = drill_engine.record_attempt(res, source=str(body.get("source") or "panel")[:20])
        res["recorded"] = rec is not None
    return jsonify(res)


@app.get("/api/weak_profile")
def api_weak_profile():
    """个性化薄弱项：错题→规则号映射后的统计清单（只读真实 drill_attempts.jsonl，不编造）。"""
    return jsonify(drill_engine.weak_profile(source=request.args.get("source") or None))


@app.get("/api/review")
def api_review():
    """T4 复盘：apply.log 周错因统计 + 改前/改后命中率对比；只读。"""
    return jsonify(review.api_summary())


@app.get("/api/permission")
def api_permission():
    """三级权限说明（只读展示；模式只能由人通过环境变量/本地配置切换，API 不提供提权入口）。"""
    return jsonify(permissions.describe())


@app.route("/api/delivery_gates", methods=["GET", "POST"])
def api_delivery_gates():
    """交付门禁 8 道（G1–G8）：可由状态采集与交图体检报告自动判定的门自动判，其余如实 manual。"""
    body = request.get_json(silent=True) or {}
    check_report = body.get("check_report")
    if check_report is None and request.method == "GET" and request.args.get("with_check") == "1":
        check_report = None
    state = None
    if not MOCK:
        state, _err = _state_safe()
    if body.get("state") is not None:
        state = body.get("state")
    rep = delivery_gates.evaluate(state=state, check_report=check_report)
    rep["report_md"] = delivery_gates.render_md(rep)
    return jsonify(rep)


@app.get("/api/gdt")
def api_gdt():
    """GD&T 几何公差提示目录（GB/T 1182 方向；只提示不代做）。"""
    return jsonify(dfm.gdt_catalog())


@app.post("/api/dfm_check")
def api_dfm_check():
    """防 NG 设计参数体检：body {params:{wall_mm,...}}，纯确定性参数校验，只提示不改模型。"""
    body = request.get_json(silent=True) or {}
    params = body.get("params")
    if not isinstance(params, dict):
        return jsonify({"error": "params 必须是对象"}), 400
    rep = dfm.check_params(params)
    rep["report_md"] = dfm.render_md(rep)
    return jsonify(rep)


@app.route("/api/verification", methods=["GET", "POST"])
def api_verification():
    """验收集规化：返回 verification_spec 与本次真机采集结果；POST save=true 时落盘 live-proof。"""
    col = verification.collect_live(server_module=sys.modules[__name__])
    proof = verification.run_proof(col)
    proof["spec"] = verification.SPEC
    proof["report_md"] = verification.render_md(proof)
    if request.method == "POST" and (request.get_json(silent=True) or {}).get("save") is True:
        proof["saved"] = verification.save_proof(proof)
    return jsonify(proof)


if __name__ == "__main__":
    print("=" * 56)
    print(" SolidWorks Copilot  %s" % ("[MOCK 预览模式]" if MOCK else "[连接 SolidWorks]"))
    print(" 面板地址: http://127.0.0.1:%d" % PORT)
    print(" 说明: 打开 SolidWorks 并新建/打开一个文档，再刷新面板")
    print("=" * 56)
    # STA Worker 模式下所有 COM 收敛到单一 STA 线程，HTTP 可并发：
    # 静态页/缓存命中立即返回，COM 调用在 worker 串行排队，互不饿死。
    # 旧直连模式（SW_NO_WORKER=1 / MOCK）仍单线程串行，保证 COM 只在主线程。
    if USE_WORKER:
        st = _ensure_worker().status()
        print(" COM STA Worker: %s（线程 %s）" % ("启用" if st["running"] else "启动中", st["thread"]), flush=True)
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=USE_WORKER,
            use_reloader=False, request_handler=_CloseConnHandler)
