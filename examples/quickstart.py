# -*- coding: utf-8 -*-
"""V4.3 快速上手（默认 --mock 完全离线，不需要 SolidWorks）。

    python examples/quickstart.py --mock
    python examples/quickstart.py --sw --out _quickstart_out

说明：示例里的 36 条样本是**合成的演示数据**，仅用于演示 ≥30 条门禁与 Cpk 复算，
绝不代表现场实测；真实过程能力须导入客户现场记录。
"""
import argparse
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import capabilities  # noqa: E402
import ezdxf  # noqa: E402
from pipeline import drawing_edit, enterprise, gen_planner, measured_samples  # noqa: E402


def _demo_dxf(path):
    doc = ezdxf.new("R2010")
    doc.layers.add("NOTES")
    doc.layers.add("TITLE")
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "NOTES"})
    msp.add_text("QMS-DEMO", dxfattribs={"layer": "TITLE", "height": 3})
    doc.saveas(path)
    return path


def run(out_dir, use_sw=False):
    os.makedirs(out_dir, exist_ok=True)
    res = {}

    # 1) 能力矩阵与契约
    m = capabilities.matrix()
    res["capabilities"] = {"version": m["version"], "counts": m["counts"],
                           "contract_ok": capabilities.verify_contract()["ok"]}

    # 2) DXF 12 类白名单改图 + 受保护图层拦截
    src = _demo_dxf(os.path.join(out_dir, "demo.dxf"))
    plan = {"ops": [
        {"op": "add_line", "start": [0, 10], "end": [50, 10], "layer": "NOTES"},
        {"op": "add_circle", "center": [20, 20], "r": 5, "layer": "NOTES"},
        {"op": "add_center_mark", "center": [20, 20], "size": 3, "layer": "NOTES"},
        {"op": "add_text", "text": "DEMO", "at": [5, 30], "layer": "NOTES", "height": 3},
    ]}
    r = drawing_edit.apply_plan(src, plan, os.path.join(out_dir, "demo_edited.dxf"))
    guard = drawing_edit.apply_plan(src, {"ops": [
        {"op": "add_text", "text": "X", "at": [0, 0], "layer": "TITLE"}]})
    res["drawing_edit"] = {"applied": r.get("ok"), "protected_layer_blocked":
                           guard.get("code") == "PROTECTED_LAYER"}

    # 3) 实测样本通道：36 条合成演示样本（非现场实测）
    rng = random.Random(20261231)
    rows = [{"sample_id": "DEMO-%03d" % i, "height_mm": round(26482 + rng.gauss(0, 2.0), 4)}
            for i in range(1, 37)]
    ev = measured_samples.evaluate(rows, lsl=26474.0, usl=26490.0, target=26482.0)
    res["measured_samples"] = {"status": ev["status"], "n": ev["n"],
                               "Cpk": (ev.get("capability") or {}).get("Cpk"),
                               "note": "合成演示样本，仅演示通道口径，非现场实测"}
    short = measured_samples.evaluate(rows[:12], lsl=26474.0, usl=26490.0, target=26482.0)
    res["measured_samples"]["short_gate"] = short["status"]

    # 4) 确定性模板计划（--sw 时真机出 SLDPRT；--mock 只出计划与证据包）
    text = "圆法兰 od=120 t=12 id=50 6个Φ9孔"
    g = gen_planner.generate(text, out_dir=os.path.join(out_dir, "gen"), name="flange_demo",
                             use_sw=use_sw)
    res["generative"] = {"ok": g.get("ok"), "status": g.get("status"),
                         "volume_mm3": g.get("volume_mm3"), "use_sw": use_sw}

    # 5) 多租户 RBAC + 哈希链审计
    db = os.path.join(out_dir, "enterprise.db")
    t = enterprise.create_tenant(db, "demo-tenant")
    u = enterprise.add_user(db, t["tenant_id"], "viewer-demo", "viewer")
    deny = enterprise.authorize(db, u["token"], "write", action="write", obj="demo.dxf")
    audit = enterprise.verify_audit_chain(db, t["tenant_id"])
    res["enterprise"] = {"viewer_write_denied": not deny.get("allowed"),
                         "deny_code": deny.get("code"),
                         "audit_chain_ok": audit.get("ok")}

    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="离线演练（默认）")
    ap.add_argument("--sw", action="store_true", help="连接本机 SolidWorks 真机生成")
    ap.add_argument("--out", default=os.path.join(ROOT, "_quickstart_out"))
    a = ap.parse_args(argv)
    if a.mock and a.sw:
        ap.error("--mock 与 --sw 互斥")
    res = run(os.path.abspath(a.out), use_sw=a.sw)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
