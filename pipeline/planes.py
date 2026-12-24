# -*- coding: utf-8 -*-
"""中英文界面无关的基准面定位（借鉴 MIT 项目 luckboy0214-tech/solidworks-mcp）。

SolidWorks 默认基准面名随界面语言变化：
  中文版 = 前视基准面 / 上视基准面 / 右视基准面
  英文版 = Front Plane / Top Plane / Right Plane
此外可通过遍历特征树中 GetTypeName2()=="RefPlane" 的前 3 个按索引定位
（#1 front、#2 top、#3 right），彻底摆脱名称依赖。

本模块提供纯函数（可单测）+ COM 选择辅助（选零件基准面、选装配体实例基准面）。
"""
from sw_conn import typed

# 逻辑键 -> 候选名（按命中概率排序）
PLANE_CANDIDATES = {
    "front": ("前视基准面", "Front Plane"),
    "top": ("上视基准面", "Top Plane"),
    "right": ("右视基准面", "Right Plane"),
}
# RefPlane 特征树前三个的标准顺序（luckboy0214 docs/ARCHITECTURE.md）
REFPLANE_INDEX = ("front", "top", "right")

NAME_TO_KEY = {}
for _k, _names in PLANE_CANDIDATES.items():
    for _n in _names:
        NAME_TO_KEY[_n.lower()] = _k

_ORIGIN_CANDIDATES = ("原点", "Origin")


def key_of(name):
    """把中文/英文基准面名或逻辑键归一为 front/top/right；不是标准面返回 None。"""
    if name is None:
        return None
    low = str(name).strip().lower()
    if low in PLANE_CANDIDATES:
        return low
    return NAME_TO_KEY.get(low)


def plane_names_from_features(features):
    """从特征列表 [{'name','type'}] 解析真实基准面名（纯函数，可单测）。

    先按中英文候选名匹配；再用 RefPlane 索引 #1 front / #2 top / #3 right 补齐。
    """
    out = {}
    for f in features or []:
        k = key_of(f.get("name"))
        if k and k not in out:
            out[k] = f.get("name")
    refplanes = [f.get("name") for f in (features or []) if f.get("type") == "RefPlane"]
    for i, k in enumerate(REFPLANE_INDEX):
        if k not in out and i < len(refplanes) and refplanes[i]:
            out[k] = refplanes[i]
    return out


def scan_refplane_features(doc):
    """从当前文档特征树只读扫描基准面特征（含 RefPlane 类型与名称）。"""
    out = []
    try:
        f = doc.FirstFeature()
        while f is not None:
            ft = typed("IFeature", f)
            out.append({"name": ft.Name, "type": ft.GetTypeName2()})
            f = ft.GetNextFeature()
    except Exception:
        pass
    return out


def resolve_planes(doc):
    """真机解析活动文档的 {front/top/right: 实际名称}。"""
    return plane_names_from_features(scan_refplane_features(doc))


def select_plane(ext, doc, key_or_name, append=False):
    """在零件/当前文档里选中标准基准面；返回 (ok, 实际使用的名称)。

    key_or_name 可为逻辑键 ('top') 或任意中英文面名。
    顺序：候选名直选 -> RefPlane 索引兜底 -> 自定义名直选。
    """
    name = str(key_or_name or "")
    key = key_of(name)
    if key:
        for cand in PLANE_CANDIDATES[key]:
            try:
                if ext.SelectByID2(cand, "PLANE", 0, 0, 0, append, 0, None, 0):
                    return True, cand
            except Exception:
                continue
        # 名称都不命中：按 RefPlane 索引定位
        real = resolve_planes(doc).get(key)
        if real:
            try:
                if ext.SelectByID2(real, "PLANE", 0, 0, 0, append, 0, None, 0):
                    return True, real
            except Exception:
                pass
        return False, None
    try:
        return bool(ext.SelectByID2(name, "PLANE", 0, 0, 0, append, 0, None, 0)), name
    except Exception:
        return False, None


def select_component_plane(ext, key_or_name, comp, asm_title, append=False):
    """装配配合选面：'<面名>@<实例名>@<装配体标题>'，中英文候选逐个试。

    返回 (ok, 实际选中的完整面名)。避免配合方案硬编码中文面名在英文版失效。
    """
    name = str(key_or_name or "")
    key = key_of(name)
    cands = PLANE_CANDIDATES[key] if key else (name,)
    for cand in cands:
        full = "%s@%s@%s" % (cand, comp, asm_title)
        try:
            if ext.SelectByID2(full, "PLANE", 0, 0, 0, append, 0, None, 0):
                return True, full
        except Exception:
            continue
    return False, None


def select_origin(ext, append=False):
    """中英文原点选择兜底。"""
    for cand in _ORIGIN_CANDIDATES:
        try:
            if ext.SelectByID2(cand, "ORIGIN", 0, 0, 0, append, 0, None, 0):
                return True, cand
        except Exception:
            continue
    return False, None
