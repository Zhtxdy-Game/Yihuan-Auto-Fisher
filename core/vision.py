import cv2
import numpy as np
import os

def match_template_multi_scale(
    screenshot,
    template,
    scales=None,
    threshold=0.6,
    method=cv2.TM_CCOEFF_NORMED,
    return_all=False
):
    """
    template 可以是文件路径或 numpy.ndarray
    """
    # 如果 template 是字符串，读取文件
    if isinstance(template, str):
        if not os.path.exists(template):
            return False, None, None, 0.0
        template_img = cv2.imread(template)
        if template_img is None:
            return False, None, None, 0.0
    else:
        template_img = template  # 假设是 numpy array

    if screenshot is None or template_img is None:
        return False, None, None, 0.0

    # 转灰度
    screenshot_gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY) if len(screenshot.shape) == 3 else screenshot
    template_gray = cv2.cvtColor(template_img, cv2.COLOR_BGR2GRAY) if len(template_img.shape) == 3 else template_img

    h, w = template_gray.shape[:2]
    sh, sw = screenshot_gray.shape[:2]

    if scales is None:
        scales = [0.5 + i * 0.1 for i in range(11)]

    best_confidence = -1
    best_loc = None
    best_scale = 1.0
    all_matches = []

    for scale in scales:
        new_w = int(w * scale)
        new_h = int(h * scale)
        if new_w < 10 or new_h < 10 or new_w > sw or new_h > sh:
            continue

        scaled_template = cv2.resize(template_gray, (new_w, new_h), interpolation=cv2.INTER_AREA)
        result = cv2.matchTemplate(screenshot_gray, scaled_template, method)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)

        if max_val > best_confidence:
            best_confidence = max_val
            best_loc = max_loc
            best_scale = scale

        if max_val >= threshold:
            all_matches.append((max_loc, scale, max_val))

    success = best_confidence >= threshold and best_loc is not None
    if return_all:
        all_matches.sort(key=lambda x: x[2], reverse=True)
        return success, all_matches
    else:
        return success, best_loc, best_scale, best_confidence

def find_template(screenshot, template_path, scales=None, threshold=0.6, method=cv2.TM_CCOEFF_NORMED):
    """
    template_path 可以是文件路径或 numpy.ndarray
    """
    return match_template_multi_scale(screenshot, template_path, scales, threshold, method, return_all=False)


# ============ 进度条颜色定位 ============
# 实机测量（2026-12-03）：
#   绿条 720p 约 3px 高、1080p 约 11px 高，颜色 BGR≈(23,184,8)
#   滑条 720p 仅 3×9、1080p 仅 4×20，颜色 BGR≈(160,245,253)（暖白偏黄）
# 滑条比模板小 4 倍左右，模板匹配无法命中，改用按列统计的颜色分割。

def _longest_true_run(flags):
    """返回最长连续 True 段的 (start, end)，全 False 时返回 None"""
    runs = _true_runs(flags)
    if not runs:
        return None
    return max(runs, key=lambda run: run[1] - run[0])


def _true_runs(flags):
    """返回所有连续 True 段 [(start, end), ...]，end 为开区间"""
    if not flags.any():
        return []

    padded = np.concatenate(([False], flags, [False]))
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    return [
        (int(start), int(end))
        for start, end in zip(edges[0::2], edges[1::2])
    ]


def find_green_bar(roi):
    """
    在溜鱼 ROI 内定位有效区间（绿色条）
    返回 (left_x, right_x)：相对 ROI 的像素坐标；未找到返回 None
    """
    if roi is None or roi.size == 0:
        return None

    blue = roi[:, :, 0].astype(int)
    green = roi[:, :, 1].astype(int)
    red = roi[:, :, 2].astype(int)

    mask = (green > 120) & (green > red + 40) & (green > blue + 40)
    columns = mask.sum(axis=0)

    min_height = max(2, int(roi.shape[0] * 0.04))
    return _longest_true_run(columns >= min_height)


def find_slider(roi):
    """
    在溜鱼 ROI 内定位滑条（暖白色细竖条）
    返回滑条中心 x（相对 ROI，浮点）；未找到返回 None

    坑：进度条两端的圆形图标（鱼耐力金色 / 鱼线青色）也满足暖白阈值，
    而且比滑条更高，列统计上会压过滑条。所以先按列像素数排序逐个试，
    用「宽度」把圆形图标筛掉——滑条只有 3~5px 宽，图标有 40px。
    """
    if roi is None or roi.size == 0:
        return None

    blue = roi[:, :, 0].astype(int)
    green = roi[:, :, 1].astype(int)
    red = roi[:, :, 2].astype(int)

    mask = (
        (green > 200)
        & (red > 200)
        & (blue > 90)
        & (blue < 245)
        & (red >= green - 30)
    )
    columns = mask.sum(axis=0)
    if columns.size == 0:
        return None

    min_height = max(3, int(roi.shape[0] * 0.12))
    if columns.max() < min_height:
        return None

    # 滑条只有 3~5px 宽，两端圆形图标有 40px，靠「连续段宽度」筛掉图标。
    # 不能先按列高度排序再取前几个：图标又高又宽，会把滑条挤出候选。
    max_width = max(10, int(columns.size * 0.02))
    edge = min_height * 0.5

    best = None
    for start, end in _true_runs(columns >= edge):
        if end - start > max_width:
            continue
        score = int(columns[start:end].max())
        if score < min_height:
            continue
        if best is None or score > best[0]:
            best = (score, start, end)

    if best is None:
        return None

    _, start, end = best
    weights = columns[start:end].astype(float)
    total = weights.sum()
    if total <= 0:
        return float(start)

    offsets = np.arange(start, end)
    return float((offsets * weights).sum() / total)