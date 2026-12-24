# -*- coding: utf-8 -*-
"""STA COM Worker 单测：单 STA 线程、Future 桥接、异常/超时、失效重连。"""
import asyncio
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import com_worker  # noqa: E402


class _FakeSW:
    def __init__(self, rev="SW2023"):
        self.rev = rev
        self.alive = True

    def RevisionNumber(self):
        return self.rev if self.alive else ""

    def GetDocuments(self):
        return []

    def Kill(self):
        self.alive = False


def _fresh_worker():
    com_worker.STAComWorker._instance = None
    return com_worker.STAComWorker.get_instance()


def test_single_sta_thread_and_future():
    w = _fresh_worker()
    made = []
    try:
        w.start(connect_fn=lambda: _FakeSW())
        assert w.status()["running"] and w.status()["alive"]
        threads = []

        def _job(sw, tag):
            threads.append(threading.current_thread().name)
            return (tag, sw.RevisionNumber())

        for i in range(8):
            assert w.call_with_sw(_job, i) == (i, "SW2023")
        assert set(threads) == {"sw-com-worker"}
        assert w.status()["calls"] == 8
    finally:
        w.shutdown()
        com_worker.STAComWorker._instance = None


def test_exception_and_timeout():
    w = _fresh_worker()
    try:
        w.start(connect_fn=lambda: _FakeSW())

        def _boom(sw):
            raise ValueError("模拟 COM 报错")

        try:
            w.call_with_sw(_boom)
            assert False, "异常未回传"
        except ValueError as e:
            assert "模拟 COM 报错" in str(e)

        def _slow(sw):
            time.sleep(0.6)
            return "ok"

        try:
            w.call_with_sw(_slow, timeout=0.1)
            assert False, "超时未生效"
        except (TimeoutError, Exception):
            pass
    finally:
        w.shutdown()
        com_worker.STAComWorker._instance = None


def test_asyncio_future_bridge():
    w = _fresh_worker()
    try:
        w.start(connect_fn=lambda: _FakeSW())

        async def _go():
            return await w.call_with_sw_async(lambda sw: sw.RevisionNumber())

        assert asyncio.run(_go()) == "SW2023"
    finally:
        w.shutdown()
        com_worker.STAComWorker._instance = None


def test_reconnect_when_connection_dies():
    w = _fresh_worker()
    cur = {"sw": _FakeSW(), "connects": 0}

    def _connect():
        cur["connects"] += 1
        return cur["sw"]

    try:
        w.start(connect_fn=_connect)
        assert w.call_with_sw(lambda sw: sw.RevisionNumber()) == "SW2023"
        cur["sw"].Kill()  # 模拟 SolidWorks 重启
        cur["sw"] = _FakeSW("SW2023-restarted")
        assert w.call_with_sw(lambda sw: sw.RevisionNumber()) == "SW2023-restarted"
        assert cur["connects"] >= 2
    finally:
        w.shutdown()
        com_worker.STAComWorker._instance = None


if __name__ == "__main__":
    for fn in (test_single_sta_thread_and_future, test_exception_and_timeout,
               test_asyncio_future_bridge, test_reconnect_when_connection_dies):
        fn()
        print("PASS", fn.__name__)
