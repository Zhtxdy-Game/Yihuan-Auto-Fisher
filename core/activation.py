"""窗口伪激活：让后台窗口认为自己仍处于前台，从而接收 SendMessage 发来的输入。

### 为什么需要

UE 引擎的游戏（异环、鸣潮等）在窗口失去前台状态后会丢弃输入消息。
窗口被遮挡时，`SendMessage(WM_KEYDOWN)` 发过去引擎直接忽略。
本模块通过周期性注入 `WM_ACTIVATE` 骗过引擎，让后台输入仍然生效。

### 两个必须注意的点

1. **不能只靠守护线程**。守护线程有间隔（默认 1s），刚好落在间隔里的操作会被丢弃。
   所以每次低频操作（抛竿、按 ESC、点击）前都要单独 `touch()` 一次。
2. **激活后要等一小会儿再发按键**。`SendMessage(WM_ACTIVATE)` 返回只代表消息投递完成，
   引擎把"已激活"状态应用到输入队列还需要几十毫秒，这期间发过去的按键会被丢。
   `touch()` 里的 `settle` 就是这段等待。

### 复用

```python
activator = FakeActivator(hwnd)
activator.start()          # 启动守护线程
activator.touch()          # 单次激活并等待落定（按键前调用）
activator.stop()           # 退出时务必调用
```
"""
import threading
import time

import win32gui


class FakeActivator:
    """周期性向目标窗口注入 WM_ACTIVATE，维持"前台"假象。"""

    WM_ACTIVATE = 0x0006
    WA_ACTIVE = 1

    def __init__(self, hwnd, interval=1.0, settle=0.04):
        """
        hwnd:     目标窗口句柄
        interval: 守护线程强化间隔（秒）
        settle:   激活后等待引擎处理的时间（秒）
        """
        self.hwnd = hwnd
        self.interval = interval
        self.settle = settle
        self._event = threading.Event()
        self._thread = None

    def activate(self):
        """同步注入一次激活消息"""
        if self.hwnd:
            win32gui.SendMessage(self.hwnd, self.WM_ACTIVATE, self.WA_ACTIVE, 0)

    def touch(self):
        """激活一次并等待落定，按键/点击之前调用"""
        self.activate()
        if self.settle > 0:
            time.sleep(self.settle)

    def start(self):
        """启动守护线程，重复调用安全"""
        if self._thread is not None and self._thread.is_alive():
            return

        self._event.set()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def stop(self):
        """停止守护线程，重复调用安全"""
        self._event.clear()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def _worker(self):
        while self._event.is_set():
            self.activate()

            deadline = time.time() + self.interval
            while time.time() < deadline:
                if not self._event.is_set():
                    break
                time.sleep(0.1)
