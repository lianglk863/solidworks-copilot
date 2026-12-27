# -*- coding: utf-8 -*-
"""T5 诊断单测：不依赖 SolidWorks，验证逐项检查与失败项指出。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import selftest
import server as srv


def test_mock():
    r = selftest.run_selftest(mock=True)
    assert r["overall"] == "mock", r["overall"]
    assert r["failed"] == 0, r["failed_names"]
    assert r["skipped"] >= 7, r["skipped"]
    assert any(i["name"] == "离线规则引擎 make_card" and i["status"] == "ok" for i in r["items"])
    print("mock 诊断：OK（COM 项跳过，本地依赖与规则引擎通过）")


def test_no_sw():
    r = selftest.run_selftest(mock=False, connect_fn=lambda: (_ for _ in ()).throw(RuntimeError("没检测到 SW")))
    assert r["overall"] == "fail", r["overall"]
    assert any("COM 附着" in n for n in r["failed_names"]), r["failed_names"]
    assert "COM 附着 SldWorks" in r["failed_names"]
    print("无 SW 诊断：OK（指出 COM 附着失败项）")


class _FakeDoc:
    def GetTitle(self): return "测试零件.SLDPRT"
    def GetPathName(self): return ""
    def GetType(self): return 1
    def GetSaveFlag(self): return False
    def FirstFeature(self): return None
    def GetActiveSketch2(self): return None
    @property
    def SelectionManager(self):
        class _SM:
            def GetSelectedObjectCount2(self, _): return 0
        return _SM()
    @property
    def Extension(self):
        class _E:
            def CreateMassProperty2(self): return None
        return _E()


class _FakeSW:
    RevisionNumber = "31.1.0"
    @property
    def ActiveDoc(self): return _FakeDoc()


@pytest.mark.skipif(sys.platform != "win32", reason="SolidWorks COM 仅在 Windows 可用")
def test_fake_sw():
    r = selftest.run_selftest(sw=_FakeSW(), mock=False)
    assert r["overall"] == "pass", (r["overall"], r["failed_names"])
    assert r["failed"] == 0 and r["passed"] >= 10, (r["passed"], r["failed_names"])
    print("模拟正常 SW 诊断：OK（全部 %d 项通过）" % r["passed"])


@pytest.mark.skipif(sys.platform != "win32", reason="SolidWorks COM 仅在 Windows 可用")
def test_endpoints():
    c = srv.app.test_client()
    r = c.get("/api/selftest")
    assert r.status_code == 200 and "items" in r.get_json()
    s = c.get("/api/snapshot")
    assert s.status_code == 200
    d = s.get_json()
    assert "state" in d and "card" in d and "mock" in d
    print("HTTP 端点：OK（/api/selftest + /api/snapshot，单次采集同时返回 state/card）")


if __name__ == "__main__":
    test_mock()
    test_no_sw()
    test_fake_sw()
    test_endpoints()
    print("ALL PASS (T5)")
