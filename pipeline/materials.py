# -*- coding: utf-8 -*-
"""材质库映射：设计单 material 牌号 -> SolidWorks 材质库文件 + 材料名。

本机 SolidWorks 自带库没有 Q235 系列；项目随附 gb_steel.sldmat（Q235B/Q235/
Q345B/45/304），安装位置为 SolidWorks 自定义材料目录（见 SW_CUSTOM_DIR）。
未安装该库时如实返回 not ok，不静默跳过（否则标题栏材质仍是"未指定"）。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED_DIR = os.path.join(HERE, "materials")
LIB_FILE = "gb_steel.sldmat"
SW_CUSTOM_DIR = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2023\自定义材料"
LEGACY_LIB = os.path.join(SW_CUSTOM_DIR, "材料.sldmat")

# 牌号 -> 库内密度 kg/m³
LIB_MATERIALS = {
    "Q235B": 7850,
    "Q235": 7900,
    "Q345B": 7850,
    "45": 7850,
    "304": 7930,
}
ALIASES = {
    "Q235-B": "Q235B", "Q235B钢": "Q235B", "Q235-A": "Q235", "Q345": "Q345B",
    "Q345-B": "Q345B", "45钢": "45", "45#": "45", "304不锈钢": "304", "SUS304": "304",
}


def normalize(name):
    s = str(name or "").strip()
    return ALIASES.get(s, s)


def install_hint():
    return "把 %s 复制到 %s" % (os.path.join("pipeline", "materials", LIB_FILE), SW_CUSTOM_DIR)


def resolve(name):
    """返回 {library, material, expected_density}；牌号不在库或库未安装返回 None。"""
    mat = normalize(name)
    if mat not in LIB_MATERIALS:
        return None
    p = os.path.join(SW_CUSTOM_DIR, LIB_FILE)
    if os.path.isfile(p):
        return {"library": p, "material": mat, "expected_density": float(LIB_MATERIALS[mat])}
    return None


def bundled_exists():
    return os.path.isfile(os.path.join(BUNDLED_DIR, LIB_FILE))


def install_library(force=False):
    """把随附 gb_steel.sldmat 复制到 SW 自定义材料目录（仅新增；目标已存在且不同则先备份）。
    返回 {ok, installed, backup, error}。只动 gb_steel.sldmat 这一个文件。"""
    import shutil
    import time
    src = os.path.join(BUNDLED_DIR, LIB_FILE)
    dst = os.path.join(SW_CUSTOM_DIR, LIB_FILE)
    out = {"ok": False, "installed": False, "backup": None, "error": None}
    if not os.path.isfile(src):
        out["error"] = "随附材料库不存在：%s" % src
        return out
    if os.path.isfile(dst) and not force:
        out.update({"ok": True, "installed": False})
        return out
    try:
        os.makedirs(SW_CUSTOM_DIR, exist_ok=True)
        if os.path.isfile(dst):
            bak = "%s.bak_%s" % (dst, time.strftime("%Y%m%d_%H%M%S"))
            shutil.copy2(dst, bak)
            out["backup"] = bak
        shutil.copy2(src, dst)
        out.update({"ok": os.path.isfile(dst), "installed": True})
    except Exception as e:
        out["error"] = "安装材料库失败：%r" % (e,)
    return out
