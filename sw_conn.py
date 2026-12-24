# -*- coding: utf-8 -*-
"""连接正在运行的 SolidWorks（Windows + pywin32）。

- 不启动新实例，只附着到当前打开的那个 SolidWorks。
- 通过 makepy 生成的类型化接口调用：SolidWorks 返回的子对象多为 IDispatch，
  动态分发下无参方法（FirstFeature/GetTypeName2 等）会被当成属性而调用失败。
- 非 Windows 或 --mock 时返回 None，由上层走 mock 数据。
"""
import platform

SW_PROGID = "SldWorks.Application"
SW_TYPELIB_LIBID = "{83A33D31-27C5-11CE-BFD4-00400513BB57}"
# SolidWorks 类型库主版本：2025=33、2024=32、2023=31、2022=30、2021=29（逐个尝试）
_SW_TYPELIB_VERSIONS = (33, 32, 31, 30, 29)
_MOD = None
_MOD_MAJOR = None       # 命中的类型库主版本，避免每次扫描 33/32/31...
_IFACE_CACHE = {}       # 早绑定接口构造器缓存（借鉴 luckboy0214 的缓存 DLL 思路）

# 常用接口，连接成功后一次性预热，减少后续 typed() 的属性查找开销
_WARM_IFACES = (
    "ISldWorks", "IModelDoc2", "IModelDocExtension", "IFeature", "IFeatureManager",
    "ISketch", "ISketchManager", "ISketchSegment", "ISketchLine", "ISketchArc",
    "ISketchPoint", "ISelectionMgr", "IPartDoc", "IAssemblyDoc", "IDrawingDoc",
    "IInterferenceDetectionMgr", "ISheetMetalFeatureData",
)


def _module():
    global _MOD, _MOD_MAJOR
    if _MOD is not None:
        return _MOD
    from win32com.client import gencache
    order = (_MOD_MAJOR,) + tuple(v for v in _SW_TYPELIB_VERSIONS if v != _MOD_MAJOR) if _MOD_MAJOR else _SW_TYPELIB_VERSIONS
    for major in order:
        try:
            m = gencache.EnsureModule(SW_TYPELIB_LIBID, 0, major, 0)
            if m is not None and hasattr(m, "SldWorks"):
                _MOD, _MOD_MAJOR = m, major
                return _MOD
        except Exception:
            continue
    return None


def _iface_class(iface):
    """返回缓存的早绑定接口构造器（无类型库时返回 None）。"""
    cls = _IFACE_CACHE.get(iface)
    if cls is not None:
        return cls
    if iface in _IFACE_CACHE:
        return None  # 已确认不存在，避免反复 getattr
    m = _module()
    cls = getattr(m, iface, None) if m is not None else None
    _IFACE_CACHE[iface] = cls
    return cls


def warmup():
    """预热常用早绑定接口类，返回缓存成功个数。"""
    n = 0
    for name in _WARM_IFACES:
        if _iface_class(name) is not None:
            n += 1
    return n


def typed(iface, obj):
    """把 SolidWorks 返回的动态分发对象包成类型化接口；失败时原样返回。"""
    if obj is None:
        return None
    cls = _iface_class(iface)
    if cls is None:
        return obj
    try:
        return cls(obj._oleobj_)
    except Exception:
        return obj


def binding_info():
    """早绑定诊断信息：类型库版本、已缓存接口数、当前连接是否早绑定。"""
    m = _module()
    return {
        "early_bound_typelib": m is not None,
        "typelib_major": _MOD_MAJOR,
        "cached_ifaces": sum(1 for v in _IFACE_CACHE.values() if v is not None),
    }


def is_early_bound(sw):
    """判断 SW 连接对象是否走 makepy 生成的早绑定类。"""
    return sw is not None and "gen_py" in type(sw).__module__


def connect(mock=False):
    if mock:
        return None

    if platform.system() != "Windows":
        raise RuntimeError("SolidWorks COM 只能在 Windows 上连接；请用 --mock 预览面板。")

    import win32com.client

    # 只附着到已运行的实例，不新起 SolidWorks
    try:
        win32com.client.GetActiveObject(SW_PROGID)
    except Exception:
        raise RuntimeError("没有检测到正在运行的 SolidWorks，请先启动 SolidWorks 并打开一个文档")

    m = _module()
    if m is not None and hasattr(m, "SldWorks"):
        sw = m.SldWorks()
        warmup()  # 一次预热早绑定接口类，避免每个 typed() 都查属性
        try:
            sw.Visible = True
        except Exception:
            pass
        return sw

    # 兜底：类型库不可用时退回动态分发（部分无参方法可能不可用）
    try:
        sw = win32com.client.gencache.EnsureDispatch(SW_PROGID)
    except Exception:
        sw = win32com.client.Dispatch(SW_PROGID)
    try:
        sw.Visible = True
    except Exception:
        pass
    return sw


def const(name, default=None):
    """取 SolidWorks 类型库常量；取不到返回 default。"""
    try:
        import win32com.client
        return getattr(win32com.client.constants, name)
    except Exception:
        return default
