"""离线帧诊断：对已保存的实机截帧批量跑定位，看检出率有没有退化。

用途：改过阈值、模板或 ROI 之后，先跑一遍确认没有把原来能识别的帧搞坏。

用法：
    python tools/probe.py            # 先在游戏里抓几张 raw_*.png
    python tools/diagnose.py         # 再离线跑诊断
"""
import argparse
import glob
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import cv2

from core.scaling import ScaleProfile
from core.templates import TemplateSet
from core.vision import find_green_bar, match_template_multi_scale
from game.yihuan.fisher import Fisher


def diagnose(path):
    """返回 (分辨率标签, 绿条, 滑条中心)"""
    image = cv2.imread(path)
    if image is None:
        return None

    height, width = image.shape[:2]
    try:
        profile = ScaleProfile(width, height)
    except RuntimeError:
        return None

    templates = TemplateSet("templates", profile).load_all()
    roi, _ = profile.crop_abs(image, profile.rect(Fisher.FIGHT_REGION_BASE))

    bar = find_green_bar(roi)

    slider = None
    template = templates.get("slider")
    if template is not None:
        matched, loc, scale, _ = match_template_multi_scale(
            roi, template,
            scales=[0.95, 1.0, 1.05], threshold=Fisher.SLIDER_THRESHOLD
        )
        if matched and loc is not None:
            slider = loc[0] + int(template.shape[1] * scale) // 2

    return profile.label, bar, slider


def main():
    parser = argparse.ArgumentParser(description="离线帧诊断")
    parser.add_argument("--dir", default="debug", help="截图目录")
    args = parser.parse_args()

    paths = sorted(glob.glob(os.path.join(args.dir, "raw_*.png")))
    if not paths:
        print("目录 %s 里没有 raw_*.png，先运行 tools/probe.py 抓几张" % args.dir)
        return 1

    print("%-22s %-10s %-18s %-10s" % ("文件", "分辨率", "绿条(相对ROI)", "滑条"))
    print("-" * 64)

    total = bar_ok = slider_ok = 0
    for path in paths:
        result = diagnose(path)
        if result is None:
            print("%-22s 无法解析" % os.path.basename(path))
            continue

        label, bar, slider = result
        total += 1
        if bar is not None:
            bar_ok += 1
        if slider is not None:
            slider_ok += 1

        print("%-22s %-10s %-18s %-10s" % (
            os.path.basename(path),
            label,
            ("%d~%d" % bar) if bar else "未检出",
            ("%.0f" % slider) if slider is not None else "未检出",
        ))

    print("-" * 64)
    print("共 %d 帧：绿条检出 %d，滑条检出 %d" % (total, bar_ok, slider_ok))
    return 0


if __name__ == "__main__":
    sys.exit(main())
