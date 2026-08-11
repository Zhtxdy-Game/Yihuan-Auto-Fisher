import ctypes
from ctypes import wintypes
import win32gui

def set_dpi_aware():
    """设置进程为 Per-Monitor DPI Aware V2，确保 GetClientRect 返回物理像素"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_window_client_size(hwnd):
    """获取窗口客户区的物理像素尺寸 (width, height)"""
    rect = win32gui.GetClientRect(hwnd)
    return rect[2] - rect[0], rect[3] - rect[1]

def find_window_by_process_name(process_name):
    """
    通过进程名（如 HTGame.exe）查找可见窗口句柄。
    匹配方式为不区分大小写的精确匹配。
    """
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    target_hwnd = [None]

    def enum_callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True

        # 获取窗口所属进程 ID
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        # 打开进程查询信息（PROCESS_QUERY_LIMITED_INFORMATION = 0x1000）
        h_process = kernel32.OpenProcess(0x1000, False, pid.value)
        if not h_process:
            return True

        # 获取进程完整路径
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h_process, 0, buf, ctypes.byref(size)):
            full_path = buf.value
            exe_name = full_path.split("\\")[-1]
            if process_name.lower() == exe_name.lower():
                target_hwnd[0] = hwnd
                kernel32.CloseHandle(h_process)
                return False  # 找到后立即停止枚举

        kernel32.CloseHandle(h_process)
        return True

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(EnumWindowsProc(enum_callback), 0)

    return target_hwnd[0]