"""模板资源加载：按当前分辨率挑选最合适的模板源，并缩放到目标尺寸。

模板按分辨率成对存放（`Auto_Fish_Slider_1280x720.png` / `..._1920x1080.png`）。
加载时选与当前缩放最接近的一套，再微调到精确尺寸：

- 1280x720  -> 直接用 720p 模板，零插值
- 1920x1080 -> 直接用 1080p 模板，零插值
- 其他倍率  -> 取最近的源，缩小用 INTER_AREA（保形），放大用 INTER_CUBIC

这样既满足任意 16:9 分辨率，又不会让两个主力分辨率承担插值损失。
"""
import os

import cv2

TEMPLATE_STEMS = {
    "ready": "Auto_Fish_Ready",
    "biting": "Auto_Fish_Biting",
    "slider": "Auto_Fish_Slider",
    "bar_left": "Auto_Fish_Bar_Left",
    "bar_right": "Auto_Fish_Bar_Right",
    "success": "Auto_Fish_Success",
    "escape": "Auto_Fish_Escape",
    "start": "Auto_Fish_Start",
}

# 模板源分辨率 -> 相对 1280x720 的缩放倍率
SOURCE_SCALES = {
    "1280x720": 1.0,
    "1920x1080": 1.5,
}


class TemplateSet:
    """一组按当前分辨率缩放好的模板。"""

    def __init__(self, templates_dir, profile):
        self.templates_dir = templates_dir
        self.profile = profile
        self.source_label = self._pick_source(profile.scale)
        self.source_scale = SOURCE_SCALES[self.source_label]
        self._cache = {}

    def _pick_source(self, scale):
        return min(SOURCE_SCALES, key=lambda label: abs(SOURCE_SCALES[label] - scale))

    def _path(self, name, source_label):
        stem = TEMPLATE_STEMS.get(name)
        if stem is None:
            return None
        return os.path.join(self.templates_dir, f"{stem}_{source_label}.png")

    def _read(self, name):
        """优先读最近的源，缺失时回退到另一套源"""
        candidates = [self.source_label]
        candidates += [label for label in SOURCE_SCALES if label != self.source_label]

        for label in candidates:
            path = self._path(name, label)
            if path is None or not os.path.exists(path):
                continue
            image = cv2.imread(path)
            if image is not None:
                return image, SOURCE_SCALES[label]
            print(f"警告：模板无法解码 {path}")

        return None, None

    def _to_target(self, image, source_scale):
        factor = self.profile.scale / source_scale
        if abs(factor - 1.0) < 0.01:
            return image

        height, width = image.shape[:2]
        target_width = max(1, int(round(width * factor)))
        target_height = max(1, int(round(height * factor)))
        interpolation = cv2.INTER_AREA if factor < 1.0 else cv2.INTER_CUBIC
        return cv2.resize(
            image, (target_width, target_height), interpolation=interpolation
        )

    def get(self, name):
        if name in self._cache:
            return self._cache[name]

        image, source_scale = self._read(name)
        if image is None:
            return None

        scaled = self._to_target(image, source_scale)
        self._cache[name] = scaled
        return scaled

    def load_all(self, required=()):
        result = {}
        for name in TEMPLATE_STEMS:
            image = self.get(name)
            if image is None:
                if name in required:
                    raise RuntimeError(
                        f"缺少必需模板 {name}"
                        f"（源 {self.source_label}，目录 {self.templates_dir}）"
                    )
                print(f"警告：模板文件不存在 {name}")
                continue
            result[name] = image

        print(
            f"[TemplateSet] 源 {self.source_label}，缩放 {self.profile.scale:.2f}x，"
            f"已加载 {len(result)} 个模板"
        )
        return result
