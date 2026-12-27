# -*- coding: utf-8 -*-
"""SolidWorks 已安装模块/插件桥（V3.4.0）：盘点已安装 → 当前进程是否加载 → 按 DLL 显式加载。

边界（如实）：
- 本模块只做「发现 + 加载 + 状态读回」，不代替各专业模块的求解器 API：
  Simulation / Motion / Flow / Plastics / Inspection / TolAnalyst / DFMXpress / Visualize / Composer /
  Electrical / PCB / CAM / PDM / eDrawings 等的调用需要各自许可，未逐个激活验证，调用层未接入（保持 blocked）。
- 只读盘点：安装目录 / 注册表 AddInsStartup / 当前 SLDWORKS 进程模块表（psutil）。
- `load_addin` 只接受显式给出的 .dll 路径（或模块 id 解析出的唯一 dll），加载后以进程模块表读回是否真的进了进程。
"""
import os

INSTALL_ROOT = r"C:\Program Files\SOLIDWORKS Corp"

# id, 中文名, 安装探测路径（相对 INSTALL_ROOT）, 进程模块关键字（小写，命中任一即认为已加载）
MODULES = [
    {"id": "simulation", "name": "SOLIDWORKS Simulation（静力/热/疲劳）",
     "paths": ["SOLIDWORKS\\Simulation", "SOLIDWORKS\\Simulation\\sldsimulation.exe"], "keys": ["simulationaddin", "sldsimulation"]},
    {"id": "motion", "name": "SOLIDWORKS Motion（运动算例）",
     "paths": ["SOLIDWORKS\\api\\redist\\SolidWorks.Interop.swmotionstudy.dll", "SOLIDWORKS\\lang\\chinese-simplified\\cmotionsw.tlb"],
     "keys": ["motionaddin", "swmotionstudyaddin", "motionstudy"]},
    {"id": "flow_simulation", "name": "SOLIDWORKS Flow Simulation（流体/传热）",
     "paths": ["SOLIDWORKS Flow Simulation"], "keys": ["flowaddin", "fwaddin"]},
    {"id": "plastics", "name": "SOLIDWORKS Plastics（注塑）",
     "paths": ["SOLIDWORKS Plastics"], "keys": ["plasticsaddin", "simpoe"]},
    {"id": "inspection", "name": "SOLIDWORKS Inspection（检验计划/气泡）",
     "paths": ["SOLIDWORKS Inspection"], "keys": ["inspectionaddin", "swinspection"]},
    {"id": "tolanalyst", "name": "SOLIDWORKS TolAnalyst（公差叠加）",
     "paths": ["SOLIDWORKS\\SwAddinTolAnalyst.dll", "SOLIDWORKS\\TolAnalyst"], "keys": ["tolanalyst"]},
    {"id": "dfmxpress", "name": "SOLIDWORKS DFMXpress（可制造性检查）",
     "paths": ["SOLIDWORKS\\DFMXpress"], "keys": ["dfmxp"]},
    {"id": "visualize", "name": "SOLIDWORKS Visualize / PhotoView 360（渲染）",
     "paths": ["SOLIDWORKS Visualize", "SOLIDWORKS\\photoview"], "keys": ["visualizeaddin", "pv360", "photoview"]},
    {"id": "composer", "name": "SOLIDWORKS Composer（技术插图）",
     "paths": ["SOLIDWORKS Composer"], "keys": ["composer"]},
    {"id": "edrawings", "name": "eDrawings（轻量审阅）",
     "paths": ["eDrawings"], "keys": ["edrawings"]},
    {"id": "electrical", "name": "SOLIDWORKS Electrical（电气）",
     "paths": ["SOLIDWORKS Electrical"], "keys": ["electrical"]},
    {"id": "pcb", "name": "SOLIDWORKS PCB",
     "paths": ["SOLIDWORKS PCB"], "keys": ["pcb"]},
    {"id": "cam", "name": "SOLIDWORKS CAM",
     "paths": ["SOLIDWORKS CAM"], "keys": ["camworks", "swcam"]},
    {"id": "pdm", "name": "SOLIDWORKS PDM / Manage",
     "paths": ["SOLIDWORKS PDM", "SOLIDWORKS Manage Client"], "keys": ["pdm", "conisio"]},
    {"id": "design_check", "name": "Design Check（图纸/模型规范检查）",
     "paths": ["SOLIDWORKS\\Dsgnchku.dll", "SOLIDWORKS\\Dsgnchk"], "keys": ["dsgnchk"]},
    {"id": "circuitworks", "name": "CircuitWorks（ECAD 导入）",
     "paths": ["SOLIDWORKS\\CircuitWorksFull"], "keys": ["circuitworks"]},
    {"id": "scanto3d", "name": "ScanTo3D（网格反求）",
     "paths": ["SOLIDWORKS\\ScanTo3D"], "keys": ["scanto3d"]},
    {"id": "driveworksxpress", "name": "DriveWorksXpress（参数驱动）",
     "paths": ["SOLIDWORKS\\DriveWorksXpress"], "keys": ["driveworks"]},
    {"id": "floxpress", "name": "FloXpress（流体估算）",
     "paths": ["SOLIDWORKS\\FloXpress"], "keys": ["floxpress"]},
    {"id": "print3d", "name": "3D Print / Print3D（打印准备）",
     "paths": ["SOLIDWORKS\\print3d"], "keys": ["print3d"]},
]


def _existing(root, rel):
    # MODULES 的探测路径沿用 Windows 反斜杠写法；在 Linux/macOS 上须先归一化分隔符
    p = os.path.join(root, rel.replace("\\", "/"))
    return p if os.path.exists(p) else None


def classify(root, loaded_names):
    """纯函数：按安装路径与进程模块表给每个模块打 installed / loaded。"""
    loaded_low = [str(x).lower() for x in (loaded_names or [])]
    out = []
    for m in MODULES:
        hit = None
        for rel in m["paths"]:
            hit = _existing(root, rel)
            if hit:
                break
        inst = hit is not None
        mod_hit = None
        for k in m["keys"]:
            for ln in loaded_low:
                if k in ln:
                    mod_hit = ln
                    break
            if mod_hit:
                break
        out.append({"id": m["id"], "name": m["name"], "installed": inst, "installed_path": hit,
                    "loaded": bool(mod_hit), "loaded_module": mod_hit})
    return out


def scan_products(root=None):
    root = root or INSTALL_ROOT
    if not os.path.isdir(root):
        return []
    try:
        return sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
    except Exception:
        return []


def loaded_modules():
    """当前 SLDWORKS 进程已加载的模块文件名（小写）。无 psutil/无进程返回 ([], note)。"""
    try:
        import psutil
    except Exception:
        return [], "psutil 未安装：无法读取进程模块表（只能看安装状态）"
    pids = []
    try:
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() == "sldworks.exe":
                pids.append(p)
    except Exception as e:
        return [], "枚举进程失败：%r" % (e,)
    if not pids:
        return [], "SLDWORKS.exe 没在运行"
    names = []
    try:
        for mm in pids[0].memory_maps():
            path = getattr(mm, "path", "") or ""
            if path and path.lower().endswith(".dll"):
                names.append(os.path.basename(path).lower())
    except Exception as e:
        return [], "读取模块表失败：%r" % (e,)
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return seen, None


def inventory(root=None):
    root = root or INSTALL_ROOT
    loaded, note = loaded_modules()
    mods = classify(root, loaded)
    return {
        "install_root": root, "exists": os.path.isdir(root),
        "products": scan_products(root),
        "process_loaded_count": len(loaded), "process_loaded": loaded[:80],
        "process_note": note,
        "modules": mods,
        "installed_count": sum(1 for m in mods if m["installed"]),
        "loaded_count": sum(1 for m in mods if m["loaded"]),
        "license_note": "安装≠有许可：这些专业模块仅盘点/加载，未激活许可也未调用其求解器 API",
    }


def resolve_addin_dll(target, root=None):
    """把模块 id 或 dll 文件名解析成唯一 .dll 绝对路径。"""
    root = root or INSTALL_ROOT
    t = str(target or "").strip()
    if not t:
        return None, "target 为空"
    if os.path.isfile(t) and t.lower().endswith(".dll"):
        return os.path.abspath(t), None
    m = [x for x in MODULES if x["id"] == t.lower()]
    if not m:
        return None, "不认识的模块 id：%s（可按 'list' 查看 id，或直接给 .dll 绝对路径）" % t
    if not os.path.isdir(root):
        return None, "安装根目录不存在：%s" % root
    base = None
    for rel in m[0]["paths"]:
        p = os.path.join(root, rel)
        if os.path.isdir(p):
            base = p
            break
    if not base:
        return None, "模块 %s 的安装目录没找到（可能未安装）" % t
    keys = m[0]["keys"]
    cands = []
    for dp, dn, fn in os.walk(base):
        if dp[len(base):].count(os.sep) > 3:
            dn[:] = []
            continue
        for f in fn:
            fl = f.lower()
            if fl.endswith(".dll") and any(k in fl for k in keys):
                cands.append(os.path.join(dp, f))
    if not cands:
        return None, "在 %s 下没找到含关键字的插件 DLL（%s）；请直接给 .dll 绝对路径" % (base, "、".join(keys))
    cands.sort(key=lambda x: ("addin" not in os.path.basename(x).lower(), len(x)))
    return cands[0], None


def load_addin_dll(dll_path):
    """调 ISldWorks.LoadAddIn 加载指定 DLL；返回 {ok, ret, loaded_after, module}。"""
    dll_path = os.path.abspath(dll_path)
    try:
        import sw_conn
        sw = sw_conn.connect()
    except Exception as e:
        return {"ok": False, "code": "SW_UNAVAILABLE", "error": "%s" % (e,)}
    ret = None
    err = None
    try:
        ret = sw.LoadAddIn(dll_path)
    except Exception as e:
        err = "%r" % (e,)
    loaded, note = loaded_modules()
    mod = os.path.basename(dll_path).lower()
    after = any(mod == x or mod in x for x in loaded)
    return {"ok": err is None, "ret": ret, "dll": dll_path, "loaded_after": after,
            "module": mod, "process_note": note, "error": err}


def tool_sw_addins(action="list", target="", mock=False):
    """智能体工具：SolidWorks 模块/插件盘点与显式加载。"""
    act = str(action or "list").strip().lower()
    if act == "list":
        inv = inventory()
        if not inv["exists"] and not inv["modules"]:
            return {"ok": False, "status": "needs_input", "code": "NOT_INSTALLED",
                    "text": "没找到 SolidWorks 安装目录：%s" % inv["install_root"]}
        txt = ("SolidWorks 模块盘点：安装 %d 个、当前进程已加载 %d 个（已加载：%s）。"
               "已安装：%s。%s" % (
                   inv["installed_count"], inv["loaded_count"],
                   "、".join(m["id"] for m in inv["modules"] if m["loaded"]) or "无",
                   "、".join(m["id"] for m in inv["modules"] if m["installed"]),
                   "注：" + (inv["process_note"] or "进程模块表已读") + "；" + inv["license_note"]))
        if mock:
            return {"ok": True, "status": "deck_only", "mock": True, "inventory": inv, "text": "[演练] " + txt}
        return {"ok": True, "status": "ok", "inventory": inv, "text": txt}
    if act == "load":
        if not target:
            return {"ok": False, "status": "needs_input", "code": "TARGET_REQUIRED",
                    "text": "需要 target：模块 id（如 tolanalyst）或插件 .dll 绝对路径"}
        dll, e = resolve_addin_dll(target)
        if e:
            return {"ok": False, "status": "needs_input", "code": "ADDIN_NOT_FOUND", "text": e}
        r = load_addin_dll(dll)
        if r.get("error"):
            r.update({"ok": False, "status": "failed", "code": "LOAD_ERROR",
                      "text": "LoadAddIn 调用失败：%s" % r["error"]})
            return r
        r["status"] = "ok" if r.get("loaded_after") else "needs_input"
        if r.get("loaded_after"):
            r["text"] = "插件已加载进 SolidWorks 进程：%s（LoadAddIn 返回 %s）" % (dll, r.get("ret"))
        else:
            r["ok"] = False
            r["code"] = "NOT_LOADED"
            r["text"] = ("已调用 LoadAddIn（返回 %s），但进程模块表里还没看到 %s"
                         "（可能未授权/许可不可用/需重启 SolidWorks）" % (r.get("ret"), r["module"]))
        return r
    if act == "probe":
        inv = inventory()
        return {"ok": True, "status": "needs_input", "code": "LICENSE_NOT_VERIFIED", "inventory": inv,
                "text": "只完成了安装/加载状态盘点：%s。各专业模块求解器调用需单独许可并逐个真机验证，当前未接入、不会假装调用。"
                        % ("已加载：" + ("、".join(m["id"] for m in inv["modules"] if m["loaded"]) or "无"))}
    return {"ok": False, "status": "needs_input", "code": "BAD_ACTION",
            "text": "action 只支持 list / load / probe"}
