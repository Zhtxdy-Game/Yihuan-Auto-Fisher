import cv2
import numpy as np
import win32gui
import win32ui
import win32con
import ctypes


def capture_printwindow(hwnd):
    """
    使用 PrintWindow 截取窗口客户区（后台截图）
    返回: cv::Mat (BGR 格式)
    如果失败返回 None
    """
    if hwnd is None:
        return None

    if win32gui.IsIconic(hwnd):
        return None

    # 获取客户区大小
    client_rect = win32gui.GetClientRect(hwnd)
    width = client_rect[2] - client_rect[0]
    height = client_rect[3] - client_rect[1]
    if width <= 0 or height <= 0:
        return None

    hwnd_dc = win32gui.GetWindowDC(hwnd)
    mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    save_dc = mfc_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
    save_dc.SelectObject(bitmap)

    # PrintWindow
    result = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 0x00000002)
    if result == 0:
        save_dc.BitBlt((0, 0), (width, height), mfc_dc, (0, 0), win32con.SRCCOPY)

    # 获取位图数据（bytes）
    bmpstr = bitmap.GetBitmapBits(True)

    # 释放资源
    win32gui.DeleteObject(bitmap.GetHandle())
    save_dc.DeleteDC()
    mfc_dc.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwnd_dc)

    # 转换为 numpy 数组（BGRA 格式）
    img_bgra = np.frombuffer(bmpstr, dtype=np.uint8).reshape((height, width, 4))
    # 释放 bmpstr 引用（可选）
    del bmpstr

    # 转换为 BGR
    img_bgr = cv2.cvtColor(img_bgra, cv2.COLOR_BGRA2BGR)
    return img_bgr

def capture_dxcam(hwnd):
    """使用 dxcam 截取窗口区域（备用）"""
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
    except Exception as e:
        print(f"[capture_dxcam] 异常: {e}")
        return None

def capture(hwnd, method='printwindow'):
    """
    统一的截图接口
    method: 'printwindow' 或 'dxcam'
    """
    if method == 'printwindow':
        return capture_printwindow(hwnd)
    elif method == 'dxcam':
        return capture_dxcam(hwnd)
    else:
        return None