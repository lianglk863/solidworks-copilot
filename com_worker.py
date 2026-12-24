# -*- coding: utf-8 -*-
"""SolidWorks COM 专用 STA Worker 线程（借鉴 MIT 项目 haunchen/solidworks-mcp）。

SolidWorks COM 要求所有调用发生在同一个单线程公寓（STA）里。
本模块把 COM 连接与全部 COM 调用收敛到一个 daemon 线程 `sw-com-worker`，
主线程（Flask）只通过 Future 把可调用对象投递到队列并同步/异步等待结果：

    HTTP 线程  ──submit(可调用对象)──>  [队列]  ──>  sw-com-worker (STA, CoInitialize)
              <────concurrent.futures.Future────      └─ pywin32 早绑定 COM → SolidWorks

好处：
- 杜绝跨线程 COM 代理失效、RPC_E_WRONG_THREAD 与主线程 COM 初始化冲突；
- Flask 可安全改为 threaded=True：静态页/缓存命中立即返回，COM  bulky 调用在 worker 串行排队，
  不再把整个 HTTP 服务器堵死；
- 连接探活、失效重连都在 worker 内完成，外部不持有裸 COM 代理。
"""
import asyncio
import threading
import time
from concurrent.futures import Future

try:
    import pythoncom
except ImportError:  # pragma: no cover - 非 Windows 单测环境
    pythoncom = None

_SHUTDOWN = object()
COM_TIMEOUT = 30


class STAComWorker:
    """单例：所有 SolidWorks COM 调用在同一个 STA 线程串行执行。"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                obj = super().__new__(cls)
                obj._initialized = False
                cls._instance = obj
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._thread = None
        self._queue = []
        self._queue_event = threading.Event()
        self._queue_lock = threading.Lock()
        self._sw_app = None
        self._ready = threading.Event()
        self._running = False
        self._connect_fn = None
        self._last_error = None
        self._last_try = 0.0
        self._retry_interval = 2.0
        self._calls = 0

    @classmethod
    def get_instance(cls):
        return cls()

    # ---------- 生命周期 ----------
    def start(self, connect_fn=None, wait=10.0):
        if self._running:
            return
        if connect_fn is not None:
            self._connect_fn = connect_fn
        self._running = True
        self._thread = threading.Thread(target=self._worker_loop, name="sw-com-worker", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=wait)

    def _worker_loop(self):
        if pythoncom is not None:
            pythoncom.CoInitialize()
        try:
            self._init_com()
            self._ready.set()
            while self._running:
                self._queue_event.wait(timeout=1.0)
                self._queue_event.clear()
                self._process_queue()
        except Exception as e:
            self._last_error = str(e)
            self._ready.set()
        finally:
            self._sw_app = None
            if pythoncom is not None:
                pythoncom.CoUninitialize()

    def _init_com(self):
        now = time.time()
        if self._last_error is not None and (now - self._last_try) < self._retry_interval:
            return
        self._last_try = now
        try:
            if self._connect_fn is None:
                raise RuntimeError("未设置 COM 连接函数")
            app = self._connect_fn()
            self._sw_app = app
            self._last_error = None if app is not None else "connect_fn 返回 None"
        except Exception as e:
            self._sw_app = None
            self._last_error = str(e)

    @staticmethod
    def _alive(sw):
        if sw is None:
            return False
        try:
            if not sw.RevisionNumber():
                return False
            sw.GetDocuments()
            return True
        except Exception:
            return False

    def shutdown(self, timeout=5.0):
        if not self._running:
            return
        with self._queue_lock:
            self._queue.append(_SHUTDOWN)
        self._queue_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._running = False

    # ---------- 任务派发 ----------
    def _process_queue(self):
        with self._queue_lock:
            tasks = list(self._queue)
            self._queue.clear()
        for item in tasks:
            if item is _SHUTDOWN:
                self._running = False
                return
            func, args, kwargs, future = item
            try:
                future.set_result(func(*args, **kwargs))
            except Exception as e:
                future.set_exception(e)

    def submit(self, func, *args, timeout=COM_TIMEOUT, **kwargs):
        """同步提交：阻塞 HTTP 线程直到 STA 线程执行完，返回 func 的结果。"""
        if not self._running:
            raise RuntimeError("COM Worker 未启动")
        future = Future()
        with self._queue_lock:
            self._queue.append((func, args, kwargs, future))
        self._queue_event.set()
        return future.result(timeout=timeout)

    async def submit_async(self, func, *args, timeout=COM_TIMEOUT, **kwargs):
        """异步桥接（asyncio + Future）：供 async 路由调用，不阻塞事件循环。"""
        if not self._running:
            raise RuntimeError("COM Worker 未启动")
        future = Future()
        with self._queue_lock:
            self._queue.append((func, args, kwargs, future))
        self._queue_event.set()
        loop = asyncio.get_running_loop()
        return await asyncio.wait_for(
            loop.run_in_executor(None, future.result, timeout), timeout=timeout + 5)

    def _ensure_and_call(self, runner):
        """在 STA 线程内探活、失效重连、再执行 runner(sw)。"""
        if self._sw_app is None or not self._alive(self._sw_app):
            self._init_com()
        if self._sw_app is None:
            raise RuntimeError(self._last_error or "未连接 SolidWorks")
        self._calls += 1
        return runner(self._sw_app)

    def call_with_sw(self, func, *args, timeout=COM_TIMEOUT, **kwargs):
        """在 STA 线程内调用 func(sw, *args, **kwargs)；所有 COM 操作走这一入口。"""
        def _runner(sw):
            return func(sw, *args, **kwargs)
        return self.submit(self._ensure_and_call, _runner, timeout=timeout)

    async def call_with_sw_async(self, func, *args, timeout=COM_TIMEOUT, **kwargs):
        """call_with_sw 的 asyncio 桥接版（等价于 haunchen 的 sw.execute(func)）。"""
        def _runner(sw):
            return func(sw, *args, **kwargs)
        return await self.submit_async(self._ensure_and_call, _runner, timeout=timeout)

    def status(self):
        return {
            "running": self._running,
            "thread": self._thread.name if self._thread else None,
            "alive": self._alive(self._sw_app),
            "calls": self._calls,
            "error": self._last_error,
        }
