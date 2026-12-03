"""
输入模块：提供鼠标和键盘的后台/前台模拟操作
- 鼠标：绝对移动、左键点击、右键点击
- 键盘：按键点击
支持多种模拟方式：
  - 'message'  : 使用 SendMessage/PostMessage（后台）
  - 'sendinput' : 使用 SendInput（硬件级，需激活窗口）
  - 'keybd_event' : 使用 keybd_event（兼容性备用）
"""
import time
import win32gui
import win32con
import win32api
import ctypes
from ctypes import wintypes
from core.logger import get_logger

logger = get_logger()

# ============ 常量 ============
# 鼠标事件常量（用于 mouse_event）
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP   = 0x0004
MOUSEEVENTF_RIGHTDOWN= 0x0008
MOUSEEVENTF_RIGHTUP  = 0x0010
MOUSEEVENTF_MOVE     = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000

# 消息常量
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP   = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP   = 0x0205
MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002

# 键盘虚拟键码（部分常用）
VK_ESCAPE  = 0x1B
VK_SPACE   = 0x20
VK_RETURN  = 0x0D
VK_TAB     = 0x09
VK_BACK    = 0x08
VK_CONTROL = 0x11
VK_MENU    = 0x12  # Alt
VK_SHIFT   = 0x10
VK_CAPITAL = 0x14
VK_A       = 0x41
VK_F       = 0x46
# ... 字母 A-Z 对应 0x41-0x5A，数字 0-9 对应 0x30-0x39

# ============ 辅助函数 ============
user32 = ctypes.windll.user32

def client_to_screen(hwnd, x, y):
    """将客户区坐标转换为屏幕坐标"""
    return win32gui.ClientToScreen(hwnd, (x, y))

# ============ 鼠标类 ============
class Mouse:
    @staticmethod
    def move_abs(hwnd, x, y, method='message'):
        """
        移动鼠标到屏幕绝对坐标（x, y）
        - method: 'message' 仅移动光标（SetCursorPos），但部分游戏可能不响应
                  若需点击，请配合 click 使用
        - 对于后台消息，坐标应为客户区坐标，但此函数接受屏幕坐标，
          若 hwnd 非空，会尝试转换，但一般建议直接用 click_abs 包含移动和点击
        """
        if method == 'message':
            # 如果是后台消息，移动光标可能无意义，我们直接使用 SetCursorPos
            # 但某些游戏会检测光标位置，因此可能有用
            user32.SetCursorPos(x, y)
        else:
            # 硬件模拟移动（sendinput 或 keybd_event 不支持仅移动，通常结合点击）
            # 这里使用 SetCursorPos 作为通用移动
            user32.SetCursorPos(x, y)

    @staticmethod
    def _move_humanized(x, y, humanizer=None):
        """把光标沿贝塞尔轨迹移到目标点；未开启人性化时直接瞬移"""
        if humanizer is None or not humanizer.enabled:
            user32.SetCursorPos(x, y)
            return

        try:
            start = win32api.GetCursorPos()
        except Exception:
            user32.SetCursorPos(x, y)
            return

        dx, dy = humanizer.landing_offset()
        for point_x, point_y in humanizer.path(start, (x + dx, y + dy)):
            user32.SetCursorPos(point_x, point_y)
            time.sleep(humanizer.move_interval())

    @staticmethod
    def click_abs(hwnd, x, y, button='left', method='message', hold_ms=50, activate=True, humanizer=None):
        """
        在屏幕绝对坐标 (x, y) 处点击鼠标
        hwnd: 目标窗口句柄（用于消息方式或激活窗口）
        button: 'left' 或 'right'
        method: 'message' | 'sendinput' | 'keybd_event'
        hold_ms: 按下到释放的间隔（毫秒）
        activate: 如果 method 为硬件模拟，是否先激活窗口
        humanizer: core.humanizer.Humanizer，用于轨迹与按压时长抖动
        """
        if method == 'message':
            # 后台消息：坐标应为客户区坐标
            # 先将屏幕坐标转换为客户区坐标（如果 hwnd 有效）
            if hwnd:
                try:
                    # 获取客户区左上角屏幕坐标
                    client_origin = win32gui.ClientToScreen(hwnd, (0, 0))
                    cx = x - client_origin[0]
                    cy = y - client_origin[1]
                    # 发送消息
                    lParam = cx | (cy << 16)
                    if button == 'left':
                        win32gui.SendMessage(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lParam)
                        time.sleep(hold_ms / 1000.0)
                        win32gui.SendMessage(hwnd, WM_LBUTTONUP, 0, lParam)
                    else:
                        win32gui.SendMessage(hwnd, WM_RBUTTONDOWN, MK_RBUTTON, lParam)
                        time.sleep(hold_ms / 1000.0)
                        win32gui.SendMessage(hwnd, WM_RBUTTONUP, 0, lParam)
                except Exception as e:
                    logger.warning(f"[Mouse.click_abs] 消息点击失败: {e}")
            else:
                logger.warning("[Mouse.click_abs] 消息方式需要有效的 hwnd")
        else:
            # 硬件模拟：沿轨迹移动光标，按压时长也做随机化
            Mouse._move_humanized(x, y, humanizer)
            time.sleep(0.01)

            if humanizer is not None:
                hold_ms = int(round(humanizer.jitter(hold_ms / 1000.0) * 1000))

            if method == 'sendinput':
                Mouse._sendinput_click(button, hold_ms)
            elif method == 'keybd_event':
                Mouse._keybd_event_click(button, hold_ms)
            else:
                logger.warning(f"[Mouse.click_abs] 未知方法: {method}")

    @staticmethod
    def _sendinput_click(button, hold_ms):
        """SendInput 硬件模拟点击"""
        # 定义 INPUT 结构（简化版）
        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
        class INPUT_UNION(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]

        # 按下和释放的标志
        if button == 'left':
            down_flag = 0x0002  # MOUSEEVENTF_LEFTDOWN
            up_flag   = 0x0004  # MOUSEEVENTF_LEFTUP
        else:
            down_flag = 0x0008  # MOUSEEVENTF_RIGHTDOWN
            up_flag   = 0x0010  # MOUSEEVENTF_RIGHTUP

        # 创建输入结构
        mi_down = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=down_flag, time=0, dwExtraInfo=None)
        mi_up   = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=up_flag,   time=0, dwExtraInfo=None)
        inp_down = INPUT(type=0, union=INPUT_UNION(mi=mi_down))
        inp_up   = INPUT(type=0, union=INPUT_UNION(mi=mi_up))

        user32.SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(INPUT))
        time.sleep(hold_ms / 1000.0)
        user32.SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(INPUT))

    @staticmethod
    def _keybd_event_click(button, hold_ms):
        """keybd_event 硬件模拟点击"""
        if button == 'left':
            user32.keybd_event(0x01, 0, 0, 0)  # 左键按下
            time.sleep(hold_ms / 1000.0)
            user32.keybd_event(0x01, 0, 0x0002, 0)  # 左键释放
        else:
            user32.keybd_event(0x02, 0, 0, 0)  # 右键按下
            time.sleep(hold_ms / 1000.0)
            user32.keybd_event(0x02, 0, 0x0002, 0)  # 右键释放

    @staticmethod
    def click_client(hwnd, cx, cy, button='left', method='message', hold_ms=50, activate=True, humanizer=None):
        """
        在客户区坐标 (cx, cy) 处点击（不进行坐标转换）
        适用于后台消息，直接使用客户区坐标
        """
        if method == 'message':
            lParam = cx | (cy << 16)
            if button == 'left':
                win32gui.SendMessage(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lParam)
                time.sleep(hold_ms / 1000.0)
                win32gui.SendMessage(hwnd, WM_LBUTTONUP, 0, lParam)
            else:
                win32gui.SendMessage(hwnd, WM_RBUTTONDOWN, MK_RBUTTON, lParam)
                time.sleep(hold_ms / 1000.0)
                win32gui.SendMessage(hwnd, WM_RBUTTONUP, 0, lParam)
        else:
            # 硬件模拟：需要将客户区坐标转为屏幕坐标
            screen_x, screen_y = client_to_screen(hwnd, cx, cy)
            Mouse.click_abs(
                hwnd, screen_x, screen_y,
                button=button, method=method, hold_ms=hold_ms,
                activate=activate, humanizer=humanizer
            )

# ============ 键盘类 ============
class Keyboard:
    @staticmethod
    def press_key(hwnd, vk_code, method='sendinput', hold_ms=50, activate=True):
        """
        按下并释放一个键
        vk_code: 虚拟键码
        method: 'message' | 'sendinput' | 'keybd_event'
        """
        if method == 'message':
            # 后台消息：WM_KEYDOWN/WM_KEYUP
            win32gui.SendMessage(hwnd, win32con.WM_KEYDOWN, vk_code, 0)
            time.sleep(hold_ms / 1000.0)
            win32gui.SendMessage(hwnd, win32con.WM_KEYUP, vk_code, 0)
        elif method == 'sendinput':
            Keyboard._sendinput_key(vk_code, hold_ms)
        elif method == 'keybd_event':
            Keyboard._keybd_event_key(vk_code, hold_ms)
        else:
            logger.warning(f"[Keyboard.press_key] 未知方法: {method}")

    @staticmethod
    def _sendinput_key(vk_code, hold_ms):
        """SendInput 发送按键"""
        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
        class INPUT_UNION(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT)]
        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]

        ki_down = KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)
        ki_up   = KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=0x0002, time=0, dwExtraInfo=None)  # KEYEVENTF_KEYUP
        inp_down = INPUT(type=1, union=INPUT_UNION(ki=ki_down))
        inp_up   = INPUT(type=1, union=INPUT_UNION(ki=ki_up))

        user32.SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(INPUT))
        time.sleep(hold_ms / 1000.0)
        user32.SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(INPUT))

    @staticmethod
    def _keybd_event_key(vk_code, hold_ms):
        """keybd_event 发送按键"""
        user32.keybd_event(vk_code, 0, 0, 0)
        time.sleep(hold_ms / 1000.0)
        user32.keybd_event(vk_code, 0, 0x0002, 0)

    # 便捷函数
    @staticmethod
    def press_esc(hwnd, **kwargs):
        Keyboard.press_key(hwnd, VK_ESCAPE, **kwargs)
    @staticmethod
    def press_enter(hwnd, **kwargs):
        Keyboard.press_key(hwnd, VK_RETURN, **kwargs)
    @staticmethod
    def press_space(hwnd, **kwargs):
        Keyboard.press_key(hwnd, VK_SPACE, **kwargs)
    # 可扩展其他按键

# ============ 统一接口（可选） ============
def click(hwnd, x, y, button='left', method='message', hold_ms=50, activate=True, humanizer=None):
    """鼠标点击的快捷方式"""
    Mouse.click_abs(
        hwnd, x, y,
        button=button, method=method, hold_ms=hold_ms,
        activate=activate, humanizer=humanizer
    )

def press_key(hwnd, vk_code, method='sendinput', hold_ms=50, activate=True):
    """键盘按键的快捷方式"""
    Keyboard.press_key(hwnd, vk_code, method=method, hold_ms=hold_ms, activate=activate)