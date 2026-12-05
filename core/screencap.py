"""窗口截图：PrintWindow（后台）与 DXCam（前台区域）两种引擎。"""
import ctypes

import numpy as np
import win32con
import win32gui
import win32ui
from core.logger import get_logger

logger = get_logger()


def capture_printwindow(hwnd):
    """
    使用 PrintWindow 截取窗口客户区（后台截图）
    返回 BGR 的 numpy 数组，失败返回 None

    为什么不能直接用客户区尺寸创建位图
    ----------------------------------
    PrintWindow 是从**窗口左上角**开始绘制的，会连同标题栏和边框一起画。
    如果位图按客户区尺寸创建，标题栏会占掉顶部 30px，客户区被整体下移并裁掉底部，
    出来的图既不是你要的分辨率，坐标也全部偏移。
    所以位图按整个窗口尺寸创建，画完再按「客户区相对窗口的偏移」裁出客户区。

    GDI 对象统一放在 finally 释放：异常路径不释放会累积句柄，
    跑久了表现为截图失败，甚至 OpenCV 分配内存时报 Insufficient memory。
    """
    if hwnd is None:
        return None

    if win32gui.IsIconic(hwnd):
        return None

    client_rect = win32gui.GetClientRect(hwnd)
    client_width = client_rect[2] - client_rect[0]
    client_height = client_rect[3] - client_rect[1]
    if client_width <= 0 or client_height <= 0:
        return None

    window_rect = win32gui.GetWindowRect(hwnd)
    window_width = window_rect[2] - window_rect[0]
    window_height = window_rect[3] - window_rect[1]
    if window_width <= 0 or window_height <= 0:
        return None

    # 客户区左上角相对窗口左上角的偏移（无边框窗口时为 0）
    client_origin = win32gui.ClientToScreen(hwnd, (0, 0))
    offset_x = max(0, client_origin[0] - window_rect[0])
    offset_y = max(0, client_origin[1] - window_rect[1])

    hwnd_dc = None
    mfc_dc = None
    save_dc = None
    bitmap = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, window_width, window_height)
        save_dc.SelectObject(bitmap)

        result = ctypes.windll.user32.PrintWindow(
            hwnd, save_dc.GetSafeHdc(), 0x00000002
        )
        if result == 0:
            save_dc.BitBlt(
                (0, 0), (window_width, window_height), mfc_dc, (0, 0), win32con.SRCCOPY
            )

        bmpstr = bitmap.GetBitmapBits(True)
        full = np.frombuffer(bmpstr, dtype=np.uint8).reshape((window_height, window_width, 4))
        # 切掉标题栏与边框，只留客户区；alpha 通道一并去掉
        frame = full[offset_y:offset_y + client_height,
                     offset_x:offset_x + client_width, :3].copy()
        del bmpstr, full
        return frame
    finally:
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        if save_dc is not None:
            save_dc.DeleteDC()
        if mfc_dc is not None:
            mfc_dc.DeleteDC()
        if hwnd_dc is not None:
            win32gui.ReleaseDC(hwnd, hwnd_dc)


def capture_dxcam(hwnd):
    """使用 dxcam 截取窗口区域（备用，要求窗口可见）"""
    if hwnd is None:
        return None
    if win32gui.IsIconic(hwnd):
        return None

    rect = win32gui.GetWindowRect(hwnd)
    left, top, right, bottom = rect
    if right - left <= 0 or bottom - top <= 0:
        return None

    try:
        import dxcam
        cam = dxcam.create(region=(left, top, right, bottom), output_color="BGR")
        frame = cam.grab()
        cam.release()
        return frame
    except Exception as error:
        logger.debug(f"[capture_dxcam] 异常: {error}")
        return None


def capture(hwnd, method='printwindow'):
    """
    统一截图接口
    method: 'printwindow' 或 'dxcam'

    任何异常都收敛成 None，让调用方跳过这一帧。
    否则单帧的 OpenCV 内存错误会顺着线程冒泡，把整轮任务直接终止。
    """
    try:
        if method == 'printwindow':
            return capture_printwindow(hwnd)
        if method == 'dxcam':
            return capture_dxcam(hwnd)
        return None
    except Exception as error:
        logger.debug(f"[capture] 截图失败: {error}")
        return None
