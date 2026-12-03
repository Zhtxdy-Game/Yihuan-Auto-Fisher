"""实机探测：抓一帧，标出进度条真实位置与当前 ROI，用于校准。

用法（在钓鱼溜鱼状态下运行）：
    python tools/probe.py
    python tools/probe.py --process HTGame.exe --out debug

输出：
    debug/probe_<时间戳>.png   带标注的截图
    控制台打印检测到的坐标，以及当前 ROI 是否覆盖进度条
"""
import argparse
import datetime
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import cv2
import numpy as np

from core.scaling import ScaleProfile
from core.screencap import capture
from core.winutil import find_window_by_process_name, get_window_client_size, set_dpi_aware
from game.yihuan.fisher import Fisher

GREEN = (0, 255, 0)
YELLOW = (0, 215, 255)
RED = (0, 0, 255)
WHITE = (255, 255, 255)


def detect_green_bar(frame):
    """检测有效区间（亮绿色条），返回 (x, y, w, h) 或 None"""
    height = frame.shape[0]
    blue = frame[:, :, 0].astype(int)
    green = frame[:, :, 1].astype(int)
    red = frame[:, :, 2].astype(int)

    mask = (green > 110) & (green > red + 40) & (green > blue + 40)
    # 进度条只可能出现在画面上部
    mask[height // 3:, :] = False

    ys, xs = np.where(mask)
    if len(ys) == 0:
        return None

    return (
        int(xs.min()),
        int(ys.min()),
        int(xs.max() - xs.min() + 1),
        int(ys.max() - ys.min() + 1),
    )


def detect_slider(frame, green_box):
    """在绿条附近检测滑条：暖色、发光、比绿条更高的一根竖条

    做法：先在绿条周边的窄带内按列统计暖色像素，找峰值列（滑条是竖直的，
    列像素数远高于其他元素），再沿该列上下扩展求高度。
    直接取最大连通域会把左上角的「鱼耐力」金色图标误判为滑条。
    """
    if green_box is None:
        return None

    height, width = frame.shape[:2]
    gx, gy, gw, gh = green_box
    scale = width / 1280.0

    top = max(0, gy - int(40 * scale))
    bottom = min(height, gy + int(40 * scale))
    left = max(0, gx - int(60 * scale))
    right = min(width, gx + gw + int(300 * scale))

    blue = frame[:, :, 0].astype(int)
    green = frame[:, :, 1].astype(int)
    red = frame[:, :, 2].astype(int)

    warm = (red > 165) & (green > 130) & (blue < 160) & (red >= green - 15)
    band = warm[top:bottom, left:right]
    if band.size == 0:
        return None

    column_counts = band.sum(axis=0)
    if column_counts.max() < 6 * scale:
        return None

    peak = int(np.argmax(column_counts)) + left

    rows = np.where(warm[:, peak])[0]
    if len(rows) == 0:
        return None

    segments = np.split(rows, np.where(np.diff(rows) > 3)[0] + 1)
    target = None
    for segment in segments:
        if segment.min() <= gy + gh and segment.max() >= gy - gh:
            target = segment
            break
    if target is None:
        target = max(segments, key=len)

    y0, y1 = int(target.min()), int(target.max())

    mid = (y0 + y1) // 2
    row = warm[mid]
    x0 = peak
    while x0 > 0 and row[x0 - 1]:
        x0 -= 1
    x1 = peak
    while x1 < width - 1 and row[x1 + 1]:
        x1 += 1

    return (x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def draw_box(frame, box, color, label):
    if box is None:
        return

    x, y, w, h = box
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
    text_y = y - 6 if y > 16 else y + h + 14
    cv2.putText(
        frame, label, (x, text_y),
        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA
    )


def main():
    parser = argparse.ArgumentParser(description="钓鱼进度条位置探测")
    parser.add_argument("--process", default="HTGame.exe", help="游戏进程名")
    parser.add_argument("--out", default="debug", help="标注图输出目录")
    args = parser.parse_args()

    set_dpi_aware()

    hwnd = find_window_by_process_name(args.process)
    if not hwnd:
        print(f"未找到进程 {args.process}，请确认游戏已运行")
        return 1

    client_width, client_height = get_window_client_size(hwnd)
    try:
        profile = ScaleProfile(client_width, client_height)
    except RuntimeError as error:
        print(f"分辨率不支持：{error}")
        return 1

    frame = capture(hwnd, method="printwindow")
    if frame is None:
        print("截图失败，请确认游戏窗口未最小化")
        return 1

    green_box = detect_green_bar(frame)
    slider_box = detect_slider(frame, green_box)

    _, base_rect, ratio = profile.pick_anchor(Fisher.FIGHT_REGIONS)
    x, y, w, h = base_rect
    roi = (
        int(round(x * ratio)), int(round(y * ratio)),
        int(round(w * ratio)), int(round(h * ratio)),
    )

    canvas = frame.copy()
    draw_box(canvas, roi, RED, "ROI")
    draw_box(canvas, green_box, GREEN, "green")
    draw_box(canvas, slider_box, YELLOW, "slider")

    os.makedirs(args.out, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(args.out, f"probe_{stamp}.png")
    raw_path = os.path.join(args.out, f"raw_{stamp}.png")
    cv2.imwrite(out_path, canvas)
    # 原图单独存一份：标注线会污染颜色检测，离线调参要用无标注的帧
    cv2.imwrite(raw_path, frame)

    print(f"分辨率      : {profile.label}（缩放 {profile.scale:.2f}x）")
    print(f"当前 ROI    : {roi}")
    print(f"绿条包围盒  : {green_box}")
    print(f"滑条包围盒  : {slider_box}")

    if green_box is None:
        print("\n未检测到绿条：请确认当前处于「溜鱼」状态后再运行")
    elif slider_box is None:
        print("\n检测到绿条但未找到滑条：可能是阈值问题，请把标注图发我")
    else:
        gx, gy, gw, gh = green_box
        rx, ry, rw, rh = roi
        covered = (
            rx <= gx and gy >= ry and gx + gw <= rx + rw and gy + gh <= ry + rh
        )
        print(f"\nROI 是否完整覆盖绿条: {'是' if covered else '否'}")
        print(f"建议 ROI（绿条中心线上下各留 20px）: "
              f"[{max(0, gx - 30)}, {max(0, gy - 20)}, {gw + 60}, {gh + 40}]")

    print(f"\n标注图已保存: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
