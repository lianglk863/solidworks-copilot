# -*- coding: utf-8 -*-
"""早绑定缓存 + 中英文基准面定位单测（借鉴 luckboy0214-tech/solidworks-mcp）。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

import planes  # noqa: E402
import sw_conn  # noqa: E402


def test_key_of_bilingual():
    assert planes.key_of("前视基准面") == "front"
    assert planes.key_of("Front Plane") == "front"
    assert planes.key_of("上视基准面") == "top"
    assert planes.key_of("Top Plane") == "top"
    assert planes.key_of("右视基准面") == "right"
    assert planes.key_of("Right Plane") == "right"
    assert planes.key_of("front") == "front"
    assert planes.key_of("自定义面") is None


def test_plane_names_cn_en_refplane_index():
    cn = [{"name": n, "type": "RefPlane"} for n in ("前视基准面", "上视基准面", "右视基准面")]
    en = [{"name": n, "type": "RefPlane"} for n in ("Front Plane", "Top Plane", "Right Plane")]
    assert planes.plane_names_from_features(cn) == {
        "front": "前视基准面", "top": "上视基准面", "right": "右视基准面"}
    assert planes.plane_names_from_features(en) == {
        "front": "Front Plane", "top": "Top Plane", "right": "Right Plane"}
    # 名称被改过（如「基准面1」）：按 RefPlane 索引 #1 front / #2 top / #3 right 兜底
    renamed = [{"name": "基准面1", "type": "RefPlane"},
               {"name": "基准面2", "type": "RefPlane"},
               {"name": "基准面3", "type": "RefPlane"}]
    assert planes.plane_names_from_features(renamed) == {
        "front": "基准面1", "top": "基准面2", "right": "基准面3"}


class _FakeExt:
    def __init__(self, valid_names):
        self.valid = set(valid_names)
        self.calls = []

    def SelectByID2(self, name, typ, x, y, z, append, mark, callout, opt):
        self.calls.append((name, typ, append))
        return name in self.valid and typ == "PLANE"


def test_select_plane_falls_back_to_english():
    ext = _FakeExt({"Top Plane"})
    ok, used = planes.select_plane(ext, None, "top")
    assert ok and used == "Top Plane"
    assert ext.calls[0][0] == "上视基准面" and ext.calls[1][0] == "Top Plane"


def test_select_component_plane_bilingual():
    ext = _FakeExt({"Front Plane@立板-1@装配体1"})
    ok, full = planes.select_component_plane(ext, "前视基准面", "立板-1", "装配体1", False)
    assert ok and full == "Front Plane@立板-1@装配体1"
    assert ext.calls[0][0] == "前视基准面@立板-1@装配体1"
    assert ext.calls[1][0] == "Front Plane@立板-1@装配体1"


@pytest.mark.skipif(sys.platform != "win32", reason="早绑定缓存读取依赖 Windows COM")
def test_early_binding_cache_info():
    info = sw_conn.binding_info()
    assert "early_bound_typelib" in info and "typelib_major" in info
    n = sw_conn.warmup()
    assert n >= 0
    assert sw_conn.binding_info()["cached_ifaces"] >= n
    # 同一接口构造器缓存复用
    c1 = sw_conn._iface_class("IModelDoc2")
    c2 = sw_conn._iface_class("IModelDoc2")
    assert c1 is c2


if __name__ == "__main__":
    for fn in (test_key_of_bilingual, test_plane_names_cn_en_refplane_index,
               test_select_plane_falls_back_to_english, test_select_component_plane_bilingual,
               test_early_binding_cache_info):
        fn()
        print("PASS", fn.__name__)
