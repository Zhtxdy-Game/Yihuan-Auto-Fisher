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