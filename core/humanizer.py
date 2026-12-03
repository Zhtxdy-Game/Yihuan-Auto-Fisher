"""输入人性化：把机械的时间节奏与鼠标轨迹变得不那么规律。

本模块不依赖任何游戏适配层，可被其他自动化项目直接复用：

    from core.humanizer import Humanizer

    humanizer = Humanizer("light")

    humanizer.sleep(0.1)                        # 0.1s ± 20%
    for _ in range(humanizer.count(3, 4)):      # 随机 3~4 次
        do_something()
    for x, y in humanizer.path((100, 100), (500, 300)):
        move_cursor(x, y)                       # 二次贝塞尔轨迹

设计取舍
--------
后台消息模式（SendMessage）不产生真实光标事件，鼠标轨迹对它没有意义；
真正有价值的是**时间维度的去周期化**——固定 0.1s 间隔、固定 3 次连按
这类规律比缺少鼠标抖动更容易被行为分析识别。
所以时间抖动对所有模式生效，轨迹只对硬件模拟模式生效。
"""
import math
import random
import time

# 强度 -> 时间抖动幅度（相对比例）
LEVELS = {
    "off": 0.0,
    "light": 0.20,
    "medium": 0.35,
}

# 落点随机偏移的最大像素（仅在开启时生效）
LANDING_JITTER = 2


class Humanizer:
    """按强度给输入节奏加随机扰动。"""

    def __init__(self, level="light", seed=None):
        self.level = level if level in LEVELS else "light"
        self.ratio = LEVELS[self.level]
        self._random = random.Random(seed)

    @property
    def enabled(self):
        return self.ratio > 0.0

    def jitter(self, seconds):
        """在给定秒数上叠加 ±ratio 的随机浮动"""
        if not self.enabled or seconds <= 0:
            return seconds

        low = 1.0 - self.ratio
        high = 1.0 + self.ratio
        return seconds * self._random.uniform(low, high)

    def uniform(self, low, high):
        """区间随机；关闭时取中点，保证行为与旧版一致"""
        if not self.enabled:
            return (low + high) / 2.0
        if low >= high:
            return low
        return self._random.uniform(low, high)

    def count(self, low, high):
        """随机次数；关闭时取下界"""
        if not self.enabled or low >= high:
            return low
        return self._random.randint(low, high)

    def sleep(self, seconds):
        """随机化后的等待"""
        time.sleep(self.jitter(seconds))

    def landing_offset(self):
        """落点偏移，返回 (dx, dy)"""
        if not self.enabled:
            return 0, 0
        return (
            self._random.randint(-LANDING_JITTER, LANDING_JITTER),
            self._random.randint(-LANDING_JITTER, LANDING_JITTER),
        )

    def path(self, start, end, max_steps=32):
        """生成从 start 到 end 的二次贝塞尔轨迹点（含终点，不含起点）

        控制点取中点沿垂直方向随机偏移，模拟人手不走直线的习惯。
        距离越远分段越多，单步距离控制在 10~20px，近似匀速。
        """
        start_x, start_y = start
        end_x, end_y = end

        delta_x = end_x - start_x
        delta_y = end_y - start_y
        distance = math.hypot(delta_x, delta_y)

        if distance < 1.0:
            return [(int(round(end_x)), int(round(end_y)))]

        steps = max(6, min(max_steps, int(distance / 14)))

        if self.enabled:
            # 垂直单位向量
            normal_x = -delta_y / distance
            normal_y = delta_x / distance
            bend = self._random.uniform(-0.18, 0.18) * distance
            control_x = start_x + delta_x / 2.0 + normal_x * bend
            control_y = start_y + delta_y / 2.0 + normal_y * bend
        else:
            control_x = start_x + delta_x / 2.0
            control_y = start_y + delta_y / 2.0

        points = []
        for index in range(1, steps + 1):
            t = index / steps
            inverse = 1.0 - t
            x = inverse * inverse * start_x + 2 * inverse * t * control_x + t * t * end_x
            y = inverse * inverse * start_y + 2 * inverse * t * control_y + t * t * end_y
            points.append((int(round(x)), int(round(y))))

        return points

    def move_interval(self):
        """轨迹相邻两点之间的停顿，模拟光标移动的采样间隔"""
        if not self.enabled:
            return 0.0
        return self._random.uniform(0.002, 0.006)
