"""分辨率缩放：以 1280x720 为基底，等比换算几何量与模板尺寸。

设计约定
--------
1. 画面中的位置、宽高（ROI、死区、偏移）只写一份基底值，运行时乘 scale 得到实际像素。
2. 已实机验证过的锚点分辨率（1280x720 / 1920x1080）保留各自原始数值，
   避免"统一基底"把已经调好的参数改坏。
3. 其他分辨率（1600x900、2560x1440、3840x2160 等）按最近锚点等比换算。

之所以不统一成单一基底：现有两组数字并非严格等比（1080p 的 y=90 与 720p 的 y=65
换算后差 5px），说明它们是分别手调的结果。在 P2 重新校准 ROI 之前，
保留锚点原值可以保证两个主力分辨率零回归。
"""
BASE_WIDTH = 1280
BASE_HEIGHT = 720


class UnsupportedResolution(RuntimeError):
    """窗口客户区不是 16:9，无法按基底等比换算。"""


class ScaleProfile:
    """当前窗口相对 1280x720 基底的缩放关系。"""

    def __init__(self, client_width, client_height, tolerance=2):
        if client_width <= 0 or client_height <= 0:
            raise UnsupportedResolution(
                f"窗口客户区尺寸无效：{client_width}x{client_height}"
            )

        expected_height = client_width * BASE_HEIGHT / BASE_WIDTH
        if abs(client_height - expected_height) > tolerance:
            raise UnsupportedResolution(
                f"分辨率 {client_width}x{client_height} 不是 16:9，"
                f"本工具按 1280x720 基底等比换算，仅支持 16:9 分辨率"
            )

        self.client_width = client_width
        self.client_height = client_height
        self.scale = client_width / BASE_WIDTH

    @property
    def label(self):
        return f"{self.client_width}x{self.client_height}"

    def point(self, base_x, base_y):
        """基底坐标 -> 实际像素坐标"""
        return (
            int(round(base_x * self.scale)),
            int(round(base_y * self.scale)),
        )

    def length(self, base_length):
        """基底长度 -> 实际像素长度，至少 1px"""
        return max(1, int(round(base_length * self.scale)))

    def rect(self, base_rect):
        """基底矩形 [x, y, w, h] -> 实际像素矩形"""
        x, y, w, h = base_rect
        px, py = self.point(x, y)
        return (px, py, self.length(w), self.length(h))

    def crop(self, image, base_rect):
        """按基底矩形裁剪图像，返回 (roi, 实际矩形)，越界自动钳制"""
        return self.crop_abs(image, self.rect(base_rect))

    def crop_abs(self, image, rect):
        """按已经是实际像素的矩形裁剪，不再缩放

        注意与 crop() 的区别：若调用方已经算过实际坐标（例如锚点换算后），
        必须用本方法，否则会被二次缩放。
        """
        if image is None:
            return None, (0, 0, 0, 0)

        x, y, w, h = rect
        image_height, image_width = image.shape[:2]

        x = max(0, min(int(x), image_width - 1))
        y = max(0, min(int(y), image_height - 1))
        w = max(1, min(int(w), image_width - x))
        h = max(1, min(int(h), image_height - y))

        return image[y:y + h, x:x + w], (x, y, w, h)

    def anchor_ratio(self, anchor_scale):
        """相对某个锚点的缩放比（锚点自身为 1.0）"""
        return self.scale / anchor_scale

    def pick_anchor(self, anchors):
        """从 {锚点倍率: 数据} 中选最接近的锚点，返回 (锚点倍率, 数据, 换算比)"""
        nearest = min(anchors, key=lambda key: abs(key - self.scale))
        return nearest, anchors[nearest], self.scale / nearest
