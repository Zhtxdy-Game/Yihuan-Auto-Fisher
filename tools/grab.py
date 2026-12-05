"""通用抓帧：从指定游戏窗口抓取客户区画面，用于裁模板和校准坐标。

用法：
    # 抓一张
    python tools/grab.py --process Client-Win64-Shipping.exe

    # 每 2 秒抓一张，共 5 张（一边操作游戏一边抓）
    python tools/grab.py --process Client-Win64-Shipping.exe --count 5 --interval 2 --tag 流程

抓出来的是纯客户区（不含标题栏边框），尺寸就是游戏分辨率。
"""
import argparse
import datetime
import os
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import cv2

from core.screencap import capture
from core.winutil import (
    find_window_by_process_name,
    get_window_client_size,
    set_dpi_aware,
)


def main():
    parser = argparse.ArgumentParser(description="抓取游戏窗口画面")
    parser.add_argument("--process", required=True, help="进程名，如 Client-Win64-Shipping.exe")
    parser.add_argument("--count", type=int, default=1, help="抓取张数")
    parser.add_argument("--interval", type=float, default=2.0, help="多张之间的间隔（秒）")
    parser.add_argument("--tag", default="", help="文件名标记，便于区分界面")
    parser.add_argument("--out", default="debug", help="输出目录")
    parser.add_argument(
        "--method", default="printwindow",
        choices=["printwindow", "dxcam"],
        help="截图引擎；printwindow 失败时试 dxcam（窗口不能被遮挡）"
    )
    args = parser.parse_args()

    set_dpi_aware()

    hwnd = find_window_by_process_name(args.process)
    if not hwnd:
        print("未找到进程 %s，确认游戏已运行" % args.process)
        return 1

    width, height = get_window_client_size(hwnd)
    print("窗口客户区: %dx%d" % (width, height))
    if width <= 0 or height <= 0:
        print("窗口已最小化，请先还原窗口")
        return 1

    os.makedirs(args.out, exist_ok=True)

    saved = 0
    for index in range(args.count):
        if index > 0:
            time.sleep(args.interval)

        frame = capture(hwnd, method=args.method)
        if frame is None:
            print("第 %d 张截图失败" % (index + 1))
            continue

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        tag = ("_" + args.tag) if args.tag else ""
        path = os.path.join(args.out, "grab_%s_%02d%s.png" % (stamp, index + 1, tag))
        # 用 imencode + tofile 写中文路径，cv2.imwrite 不支持
        cv2.imencode(".png", frame)[1].tofile(path)
        print("已保存 %s（%dx%d）" % (path, frame.shape[1], frame.shape[0]))
        saved += 1

    print("完成，共 %d 张" % saved)
    return 0 if saved else 1


if __name__ == "__main__":
    sys.exit(main())
