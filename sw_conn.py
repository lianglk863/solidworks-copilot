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


def _module():
    global _MOD
    if _MOD is not None:
        return _MOD
    from win32com.client import gencache
    for major in _SW_TYPELIB_VERSIONS:
        try:
            m = gencache.EnsureModule(SW_TYPELIB_LIBID, 0, major, 0)
            if m is not None and hasattr(m, "SldWorks"):
                _MOD = m
                return _MOD
        except Exception:
            continue
    return None


def typed(iface, obj):
    """把 SolidWorks 返回的动态分发对象包成类型化接口；失败时原样返回。"""
    if obj is None:
        return None
    m = _module()
    if m is None or not hasattr(m, iface):
        return obj
    try:
        return getattr(m, iface)(obj._oleobj_)
    except Exception:
        return obj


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
