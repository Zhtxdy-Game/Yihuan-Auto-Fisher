"""鸣潮（Wuthering Waves）控制器：把 core 的通用能力拼装成这个游戏要用的操作接口。

和异环的控制器结构一致，区别只在输入方式是**鼠标点击**而不是键盘：
异环用 F/A/D，鸣潮的幻梦游园基本全是点按钮。
实测三种点击方式都能生效，这里用 SendMessage（后台、不占鼠标、不用切前台）。
"""
from core.activation import FakeActivator
from core.humanizer import Humanizer
from core.input import Mouse


class WuWaController:
    def __init__(self, hwnd, humanizer=None):
        self.hwnd = hwnd
        self.humanizer = humanizer if humanizer is not None else Humanizer("off")
        self.activator = FakeActivator(hwnd)

    def start(self):
        self.activator.start()

    def stop(self):
        self.activator.stop()

    def click(self, x, y, hold_ms=40):
        """客户区坐标点击。

        每次点击前都激活一次：低频操作（点按钮）和溜鱼那种高频按住不一样，
        多花 40ms 换稳定性是值得的。
        """
        self.activator.touch()
        hold = int(round(self.humanizer.jitter(hold_ms / 1000.0) * 1000))
        Mouse.click_client(
            self.hwnd, int(x), int(y),
            method='message',
            hold_ms=max(10, hold),
            humanizer=self.humanizer,
        )
