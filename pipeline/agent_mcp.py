# -*- coding: utf-8 -*-
"""自建智能体 MCP 服务（stdio，JSON-RPC 2.0 按行分隔）：把 pipeline/agent.py 的工具集
暴露给 WorkBuddy / Claude 等 MCP 客户端当「大脑」，用户直接对话即可：问状态、要手动步骤、
让智能体自动跑流水线（run_pipeline 有 confirmed 硬门禁）。

不依赖第三方 MCP SDK。stdout 只走协议消息，工具里的打印全部重定向到 stderr；
日志写 logs/agent_mcp.log。

启动（MCP 客户端配置里写）：
    python D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot/pipeline/agent_mcp.py
"""
import datetime
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agent  # noqa: E402

SERVER_NAME = "solidworks-copilot-agent"
SERVER_VERSION = "3.17.0"
PROTOCOL_VERSION = "2024-11-05"
INSTRUCTIONS = (
    "SolidWorks Copilot 自建智能体（AI 设计辅助人工作图）。"
    "问现状用 sw_status；问怎么做/报错/孔规格/公差用 manual_guide；"
    "要按具体尺寸手把手带做用 manual_plan；"
    "用户要做支架/出图：先 parse_requirement 出设计单摘要给用户看，缺信息就列出来问，"
    "用户明确回复确认后才调 run_pipeline(confirmed=true)，未确认前绝不建模；"
    "检查 PDF/DXF 图纸用 check_drawing；DFM 参数体检用 dfm_check；"
    "查能力等级与边界用 capability_matrix（blocked 能力返回 CAPABILITY_GAP，不谎报）；"
    "算尺寸链/公差累积用 tolerance_chain_check（极值法+RSS+蒙特卡洛+灵敏度）；"
    "查极限配合用 fits_check（ISO 286/GB/T 1800 已验证子集）；"
    "STEP 独立复测用 step_verify；输出目录交付契约复测用 contract_verify；"
    "DXF 改图只按白名单计划写副本、受保护图层不动，用 drawing_edit；"
    "实体生成后先量数值（包围盒/体积/面数/实体有效性，数值门在视觉评判之前）用 solid_metrics；"
    "对输出目录做规划/几何/实现/修复/独立评判五角色可审计评审用 role_review；"
    "按特征清单新建 SolidWorks 零件（拉伸/切除/旋转/圆角/倒角/抽壳/线性阵列/镜像/属性/配置）用 cad_build；"
    "零件导 STEP/IGES/STL 用 sw_export（装配体一律拒绝自动导）；"
    "工程图副本补技术要求/形位公差/粗糙度/焊接符号/BOM/球标/标题栏字段用 drawing_annotate；"
    "装配体副本建原生爆炸视图用 assembly_op；已装插件盘点/显式加载用 sw_addins（求解器需许可，未接入）；"
    "新建钣金零件（基体法兰+边线法兰+平板型式）用 sheetmetal_build；新建焊件零件（矩形草图+焊件轮廓+结构构件）用 weldment_build；"
    "装配体副本做运动算例（引力+恒速旋转/直线马达→设时长→计算→判结果有效性）用 motion_sim（只写副本，源装配体不动）；"
    "查知识库来源与审核状态用 kb_provenance。"
    "所有工具结果都有统一 status：ok / needs_input / deck_only / failed。"
)


def _log(msg):
    try:
        os.makedirs(agent.LOG_DIR, exist_ok=True)
        with open(agent.MCP_LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def _result(rid, result):
    _send({"jsonrpc": "2.0", "id": rid, "result": result})


def _error(rid, code, message):
    _send({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def _tool_text(res):
    """把工具返回 dict 变成 MCP 文本内容。"""
    txt = res.get("text")
    if not txt:
        payload = {k: v for k, v in res.items() if not k.startswith("_") and k not in ("spec", "state")}
        txt = json.dumps(payload, ensure_ascii=False, default=str)[:8000]
    if res.get("need_confirm"):
        txt += "\n（等待用户本人确认：未确认不要再用 confirmed=true 重试）"
    return txt


def handle(msg):
    """处理一条 JSON-RPC 消息；通知类（无 id）返回 None。"""
    method = msg.get("method")
    rid = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        return _result(rid, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": INSTRUCTIONS,
        })
    if method in ("notifications/initialized", "initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return _result(rid, {})
    if method == "tools/list":
        tools = []
        for t in agent.TOOL_SPECS:
            tools.append({"name": t["name"], "description": t["description"], "inputSchema": t["parameters"]})
        return _result(rid, {"tools": tools})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        _log("call %s %s" % (name, json.dumps(args, ensure_ascii=False, default=str)[:400]))
        res = agent.dispatch(name, args)
        _log("done %s ok=%s %.1fs" % (name, res.get("ok"), res.get("_elapsed_s") or 0))
        return _result(rid, {"content": [{"type": "text", "text": _tool_text(res)}],
                             "isError": not bool(res.get("ok")) and not res.get("need_confirm"),
                             "structuredContent": {k: v for k, v in res.items() if not k.startswith("_")}})
    if method in ("resources/list", "prompts/list"):
        return _result(rid, {"resources": []} if method.startswith("resources") else {"prompts": []})
    if rid is None:
        return None
    return _error(rid, -32601, "Method not found: %s" % method)


def main():
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    _log("server start pid=%d" % os.getpid())
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            _log("bad json: %s" % line[:200])
            continue
        try:
            if isinstance(msg, list):
                for m in msg:
                    handle(m)
            else:
                handle(msg)
        except Exception as e:
            _log("handler error: %r\n%s" % (e, traceback.format_exc()[-800:]))
            if isinstance(msg, dict) and msg.get("id") is not None:
                _error(msg.get("id"), -32603, "Internal error: %r" % (e,))
    _log("server exit")


if __name__ == "__main__":
    main()
