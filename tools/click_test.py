"""点击方式测试：验证后台鼠标点击能否被游戏接收。

UE 引擎的游戏经常忽略纯消息注入的鼠标点击（因为它要走光标位置和命中测试），
所以先确认哪种方式有效，再决定整个自动化是"后台运行"还是"前台模拟"。

用法（站在主界面、能看到「进入下一天」时执行）：

    # 方式一：SendMessage（同步投递，不占鼠标）
    python tools/click_test.py --process Client-Win64-Shipping.exe --method message

    # 方式二：PostMessage（异步投递，不占鼠标）
    python tools/click_test.py --process Client-Win64-Shipping.exe --method post

    # 方式三：硬件模拟（会移动真实光标，必须游戏在前台）
    python tools/click_test.py --process Client-Win64-Shipping.exe --method hardware

默认点击坐标是「进入下一天」按钮。判断依据：天数有没有 +1。
哪个方式有效就用哪个，后面的代码按这个结论写。
"""
import argparse
import ctypes
import sys
import time

_ROOT = None
try:
    import os

    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
except Exception:
    pass

from ctypes import wintypes

from core.winutil import find_window_by_process_name, get_window_client_size, set_dpi_aware

user32 = ctypes.windll.user32

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

DEFAULT_X = 1108
DEFAULT_Y = 640


def click_message(hwnd, x, y):
    """SendMessage 同步投递鼠标消息"""
    lparam = x | (y << 16)
    user32.SendMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
    time.sleep(0.02)
    user32.SendMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam)
    time.sleep(0.06)
    user32.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam)


def click_post(hwnd, x, y):
    """PostMessage 异步投递鼠标消息"""
    lparam = x | (y << 16)
    user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
    time.sleep(0.02)
    user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam)
    time.sleep(0.06)
    user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lparam)


def click_hardware(hwnd, x, y):
    """硬件模拟：移动真实光标后点击，需要游戏在前台"""
    point = wintypes.POINT(x, y)
    user32.ClientToScreen(hwnd, ctypes.byref(point))
    user32.SetCursorPos(point.x, point.y)
    time.sleep(0.1)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def main():
    parser = argparse.ArgumentParser(description="测试鼠标点击方式")
    parser.add_argument("--process", required=True, help="进程名")
    parser.add_argument(
        "--method", default="message",
        choices=["message", "post", "hardware"],
        help="点击方式"
    )
    parser.add_argument("--x", type=int, default=DEFAULT_X, help="客户区 x 坐标")
    parser.add_argument("--y", type=int, default=DEFAULT_Y, help="客户区 y 坐标")
    args = parser.parse_args()

    set_dpi_aware()

    hwnd = find_window_by_process_name(args.process)
    if not hwnd:
        print("未找到进程 %s" % args.process)
        return 1

    width, height = get_window_client_size(hwnd)
    print("窗口句柄: %s" % hwnd)
    print("客户区尺寸: %dx%d" % (width, height))
    if width <= 0 or height <= 0:
        print("窗口已最小化，请先还原")
        return 1

    if args.x >= width or args.y >= height:
        print("点击坐标 (%d, %d) 超出客户区范围" % (args.x, args.y))
        return 1

    foreground = user32.GetForegroundWindow()
    print("当前前台窗口: %s（游戏窗口: %s）" % (foreground, hwnd))
    print("点击坐标: (%d, %d)  方式: %s" % (args.x, args.y, args.method))

    if args.method == "hardware":
        if foreground != hwnd:
            print("硬件模式需要游戏在前台，正在尝试置前…")
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.5)
        print("注意：会移动真实光标")

    time.sleep(1.0)

    if args.method == "message":
        click_message(hwnd, args.x, args.y)
    elif args.method == "post":
        click_post(hwnd, args.x, args.y)
    else:
        click_hardware(hwnd, args.x, args.y)

    print("已发送点击，请观察游戏是否有反应（比如天数 +1）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
