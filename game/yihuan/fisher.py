import time

from core.scaling import ScaleProfile
from core.screencap import capture
from core.templates import TemplateSet
from core.vision import find_template, match_template_multi_scale
from core.winutil import get_window_client_size
from game.yihuan.controller import YihuanController

VK_F = 0x46
VK_ESC = 0x1B
VK_A = 0x41
VK_D = 0x44


class Fisher:
    STATE_READY    = "ready"
    STATE_WAITING  = "waiting"
    STATE_BITING   = "biting"
    STATE_FIGHTING = "fighting"
    STATE_SUCCESS  = "success"

    # 溜鱼区域 [x, y, width, height]，键为锚点缩放倍率
    # 1.0 -> 1280x720，1.5 -> 1920x1080，两个值均为实机校准结果
    # 其他分辨率按最近锚点等比换算（见 _fight_region）
    FIGHT_REGIONS = {
        1.0: [400, 65, 500, 30],
        1.5: [600, 90, 750, 40],
    }
    DEADZONE      = 10
    LOOP_INTERVAL = 0.02
    FIGHT_TIMEOUT = 50
    WAITING_TIMEOUT = 15

    def __init__(self, hwnd, templates_dir, threshold=0.75,capture_method='printwindow'):
        self.hwnd = hwnd
        self.templates_dir = templates_dir
        self.threshold = threshold
        self.controller = YihuanController(hwnd)

        self.state = self.STATE_READY
        self.done = False
        self.total_runs = 0
        self.success_runs = 0
        self._stop_requested = False
        self._current_key = None
        self._running = False
        self.capture_method = capture_method

        # 如果选择 dxcam，检查是否可用
        if self.capture_method == 'dxcam':
            try:
                import dxcam
            except ImportError:
                print("[警告] dxcam 未安装，自动切换为 printwindow")
                self.capture_method = 'printwindow'

        # ========== 分辨率检测与模板加载 ==========
        client_width, client_height = get_window_client_size(hwnd)
        self.profile = ScaleProfile(client_width, client_height)
        self.resolution = self.profile.label
        print(
            f"[Fisher] 检测到游戏分辨率: {self.resolution}"
            f"（缩放 {self.profile.scale:.2f}x）"
        )

        self.templates_mat = TemplateSet(templates_dir, self.profile).load_all(
            required=['ready', 'biting', 'slider', 'bar_left', 'bar_right']
        )
        # =========================================

    def stop(self):
        """请求停止当前流程（线程安全）"""
        self._stop_requested = True
        # ← 新增：立即释放方向键，防止角色一直跑
        if self._current_key is not None:
            self.controller.key_up(self._current_key)
            self._current_key = None

    def run(self, count=1):
        self._stop_requested = False
        self._running = True
        self._total_count = count
        print(f"[Fisher] 开始自动钓鱼，共 {count} 次")
        
        # ← 新增：启动伪激活守护线程
        self.controller.start_fake_activate_thread()
        
        try:
            for i in range(count):
                if self._stop_requested:
                    print("[Fisher] 已中断")
                    break
                self._run_single()
                self.done = False
                self.state = self.STATE_READY
        finally:
            # ← 新增：停止守护线程
            self.controller.stop_fake_activate_thread()
            
            self._running = False
            if self.total_runs > 0:
                print(f"===== 统计 =====")
                print(f"总次数: {self.total_runs}")
                print(f"成功: {self.success_runs}")
                print(f"成功率: {self.success_runs/self.total_runs*100:.1f}%")
            print("[Fisher] 已停止")

    def _run_single(self):
        self.total_runs += 1
        print(f"第 {self.total_runs}/{self._total_count} 次")
        self.success = False
        self.done = False
        self.state = self.STATE_READY

        while not self.done:
            if self._stop_requested:
                self.done = True
                break

            screenshot = capture(self.hwnd, method=self.capture_method)
            if screenshot is None:
                time.sleep(0.2)
                continue
            if self.state == self.STATE_READY:
                self._handle_ready(screenshot)
            elif self.state == self.STATE_WAITING:
                self._handle_waiting(screenshot)
            elif self.state == self.STATE_BITING:
                self._handle_biting(screenshot)
            elif self.state == self.STATE_FIGHTING:
                self._handle_fighting(screenshot)
            elif self.state == self.STATE_SUCCESS:
                self._handle_success(screenshot)
            time.sleep(0.05)

        if self.success:
            self.success_runs += 1
            print("本次钓鱼成功！")
        else:
            print("本次钓鱼失败")

    def is_running(self):
        return self._running

    def _fight_region(self):
        """按当前缩放倍率取溜鱼区域：以最近的锚点分辨率为基准等比换算"""
        _, base_rect, ratio = self.profile.pick_anchor(self.FIGHT_REGIONS)
        x, y, w, h = base_rect
        return [
            int(round(x * ratio)),
            int(round(y * ratio)),
            int(round(w * ratio)),
            int(round(h * ratio)),
        ]

    def _handle_ready(self, screenshot):
        success, loc, scale, conf = find_template(
            screenshot, self.templates_mat['ready'], threshold=self.threshold
        )
        if success:
            for _ in range(3):
                self.controller.press_key(VK_F, hold_ms=50)
                time.sleep(0.1)
            self.state = self.STATE_WAITING

    def _handle_waiting(self, screenshot):
        if not hasattr(self, '_wait_start'):
            self._wait_start = time.time()

        success, loc, scale, conf = find_template(
            screenshot, self.templates_mat['biting'], threshold=self.threshold
        )
        if success:
            for _ in range(3):
                self.controller.press_key(VK_F, hold_ms=50)
                time.sleep(0.1)
            self.state = self.STATE_FIGHTING
            if hasattr(self, '_wait_start'):
                delattr(self, '_wait_start')
            return

        if time.time() - self._wait_start > self.WAITING_TIMEOUT:
            self.success = False
            self.done = True
            if hasattr(self, '_wait_start'):
                delattr(self, '_wait_start')

    def _handle_biting(self, screenshot):
        self.state = self.STATE_FIGHTING

    def _handle_fighting(self, screenshot):
        start_time = time.time()
        last_bar_width = 100
        last_target = None
        self._current_key = None
        frame_count = 0

        # 溜鱼区域按当前分辨率换算，越界由 ScaleProfile.crop 钳制
        region = self._fight_region()
        rx, ry, rw, rh = region

        slider_template = self.templates_mat.get('slider')
        bar_left_template = self.templates_mat.get('bar_left')
        bar_right_template = self.templates_mat.get('bar_right')
        escape_template = self.templates_mat.get('escape')
        success_template = self.templates_mat.get('success')

        while time.time() - start_time < self.FIGHT_TIMEOUT:
            if self._stop_requested:
                if self._current_key is not None:
                    self.controller.key_up(self._current_key)
                    self._current_key = None
                self.success = False
                self.done = True
                return

            screenshot = capture(self.hwnd, method=self.capture_method)
            if screenshot is None:
                time.sleep(0.02)
                continue
            frame_count += 1

            if frame_count % 25 == 0:
                if escape_template is not None:
                    esc, _, _, _ = find_template(screenshot, escape_template, threshold=0.65)
                    if esc:
                        if self._current_key is not None:
                            self.controller.key_up(self._current_key)
                            self._current_key = None
                        self.success = False
                        self.done = True
                        return
                if success_template is not None:
                    succ, _, _, _ = find_template(screenshot, success_template, threshold=0.75)
                    if succ:
                        if self._current_key is not None:
                            self.controller.key_up(self._current_key)
                            self._current_key = None
                        self.state = self.STATE_SUCCESS
                        return

            roi, _ = self.profile.crop(screenshot, region)
            if roi is None or roi.size == 0:
                time.sleep(0.02)
                continue

            def match_in_roi(template, roi_img):
                if template is None:
                    return False, None, None, 0.0
                success, loc, scale, conf = match_template_multi_scale(
                    roi_img, template, scales=[1.0], threshold=0.5, return_all=False
                )
                if success and loc is not None:
                    center_x = loc[0] + int(template.shape[1] * scale) // 2
                    return True, center_x, scale, conf
                return False, None, None, conf

            found_left, left_x, _, _ = match_in_roi(bar_left_template, roi)
            found_right, right_x, _, _ = match_in_roi(bar_right_template, roi)
            found_slider, slider_x, _, _ = match_in_roi(slider_template, roi)

            if found_left and found_right:
                last_bar_width = right_x - left_x
                target = (left_x + right_x) / 2
                last_target = target
            elif found_left and not found_right:
                target = left_x + last_bar_width / 2
                last_target = target
            elif not found_left and found_right:
                target = right_x - last_bar_width / 2
                last_target = target
            else:
                target = last_target if last_target is not None else rw / 2

            if found_slider:
                offset = slider_x - target
                if offset > self.DEADZONE:
                    if self._current_key != VK_A:
                        if self._current_key is not None:
                            self.controller.key_up(self._current_key)
                        self.controller.key_down(VK_A)
                        self._current_key = VK_A
                elif offset < -self.DEADZONE:
                    if self._current_key != VK_D:
                        if self._current_key is not None:
                            self.controller.key_up(self._current_key)
                        self.controller.key_down(VK_D)
                        self._current_key = VK_D
                else:
                    if self._current_key is not None:
                        self.controller.key_up(self._current_key)
                        self._current_key = None
            time.sleep(self.LOOP_INTERVAL)

        if self._current_key is not None:
            self.controller.key_up(self._current_key)
            self._current_key = None
        self.success = False
        self.done = True

    def _handle_success(self, screenshot):
        time.sleep(0.3)
        self.controller.press_key(VK_ESC, hold_ms=50)
        self.state = self.STATE_READY
        self.done = True
        self.success = True