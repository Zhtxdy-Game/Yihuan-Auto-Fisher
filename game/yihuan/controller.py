"""
异环游戏专属控制器
封装：
- 窗口伪激活（Fake Activation）：让后台游戏认为自己处于前台，从而接收输入
- 键盘输入（SendMessage）
"""
import win32gui
import win32con
import threading
import time
from core.humanizer import Humanizer
from core.input import Keyboard


class YihuanController:
    WM_ACTIVATE = 0x0006
    WA_ACTIVE = 1

    def __init__(self, hwnd, humanizer=None):
        self.hwnd = hwnd
        self.humanizer = humanizer if humanizer is not None else Humanizer("off")
        self._fake_activate_event = threading.Event()
        self._fake_activate_thread = None

    # ========== 伪激活核心 ==========
    def fake_activate(self):
        """向目标窗口同步发送 WM_ACTIVATE，欺骗游戏引擎认为自己处于前台"""
        if self.hwnd:
            # SendMessage 是同步的，确保激活处理完成后再继续，避免竞态
            win32gui.SendMessage(self.hwnd, self.WM_ACTIVATE, self.WA_ACTIVE, 0)

    def start_fake_activate_thread(self):
        """启动持续伪激活守护线程（每 3 秒强化一次）"""
        if self._fake_activate_thread and self._fake_activate_thread.is_alive():
            return
        self._fake_activate_event.set()
        self._fake_activate_thread = threading.Thread(
            target=self._fake_activate_worker, daemon=True
        )
        self._fake_activate_thread.start()

    def stop_fake_activate_thread(self):
        """停止守护线程"""
        self._fake_activate_event.clear()
        if self._fake_activate_thread:
            self._fake_activate_thread.join(timeout=1.0)
            self._fake_activate_thread = None

    def _fake_activate_worker(self):
        """守护线程：每秒注入一次 WM_ACTIVATE（10 × 0.1s 检查停止信号）"""
        while self._fake_activate_event.is_set():
            self.fake_activate()
            for _ in range(10):
                if not self._fake_activate_event.is_set():
                    break
                time.sleep(0.1)

    # ========== 输入操作 ==========
    # 注意：溜鱼时每秒要切换几十次按键，这条路径上不能有 fake_activate + sleep，
    # 否则单次换键就会阻塞 200ms，控制必然滞后。伪激活交给守护线程维持。
    def press_key(self, vk_code, hold_ms=50):
        self.fake_activate()
        hold = int(round(self.humanizer.jitter(hold_ms / 1000.0) * 1000))
        Keyboard.press_key(self.hwnd, vk_code, method='message', hold_ms=max(10, hold))

    def key_down(self, vk_code):
        win32gui.SendMessage(self.hwnd, win32con.WM_KEYDOWN, vk_code, 0)

    def key_up(self, vk_code):
        win32gui.SendMessage(self.hwnd, win32con.WM_KEYUP, vk_code, 0)

    def click(self, x, y):
        """后台鼠标点击（客户区坐标）"""
        from core.input import Mouse
        self.fake_activate()
        Mouse.click_client(self.hwnd, x, y, method='message', humanizer=self.humanizer)