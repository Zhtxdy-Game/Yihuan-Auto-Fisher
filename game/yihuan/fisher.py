import time

from core.scaling import ScaleProfile
from core.screencap import capture
from core.templates import TemplateSet
from core.vision import find_green_bar, find_slider, find_template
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

    # 溜鱼区域：以 1280x720 为基底，任意 16:9 分辨率等比换算
    # 实测进度条会随游戏视角平移（720p 上观察到 100px 以上的位移），
    # 所以 ROI 需要留足裕量，把两端图标也包进来（图标靠形状过滤排除）
    FIGHT_REGION_BASE = [300, 45, 750, 60]
    DEADZONE         = 10      # 保留作参考，实际控制改用「安全区 + 脉冲」
    SAFE_MARGIN_RATIO = 0.18   # 安全区在绿条两端各内缩的比例
    PULSE_MIN_MS     = 20      # 单次按键最短时长
    PULSE_MAX_MS     = 45      # 单次按键最长时长（太长会冲过头）
    PULSE_MS_PER_PX  = 0.15    # 每偏离 1px 增加的按键时长
    PREDICT_SECONDS  = 0.12    # 按滑条速度前瞻的时间
    LOOP_INTERVAL    = 0.005   # 溜鱼阶段主循环等待，控制频率主要受截图耗时限制
    CHECK_INTERVAL   = 0.1     # 成功/逃脱检测节流
    LOG_INTERVAL     = 0.5     # 溜鱼控制日志间隔（用于实机调参）
    SLIDER_MEMORY_FRAMES = 15  # 滑条丢失后沿用上一位置的帧数
    BAR_MEMORY_FRAMES    = 10  # 绿条丢失后沿用上一位置的帧数，超过就放弃本帧控制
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
        self._fight_start = None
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
            # 溜鱼阶段要高频，其他状态可以慢一点
            delay = self.LOOP_INTERVAL if self.state == self.STATE_FIGHTING else 0.05
            time.sleep(delay)

        if self.success:
            self.success_runs += 1
            print("本次钓鱼成功！")
        else:
            print("本次钓鱼失败")

    def is_running(self):
        return self._running

    def _fight_region(self):
        """溜鱼区域，返回**实际像素**矩形

        统一走 1280x720 基底换算（P2 起不再保留锚点原值），
        调用方应配合 profile.crop_abs 使用。
        """
        return list(self.profile.rect(self.FIGHT_REGION_BASE))

    def _handle_ready(self, screenshot):
        # 模板已按当前分辨率缩放，只需小范围容差；实机 UI 尺寸会有几个百分点的浮动
        success, loc, scale, conf = find_template(
            screenshot, self.templates_mat['ready'],
            scales=[0.9, 1.0, 1.1], threshold=self.threshold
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
            screenshot, self.templates_mat['biting'],
            scales=[0.9, 1.0, 1.1], threshold=self.threshold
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
        """溜鱼单帧处理：定位 → 决策 → 按键

        改为一帧一调用（不再内部嵌套 while），由主循环统一取帧。
        好处：不重复截图，控制频率只受主循环约束，也不会漏掉状态检测。
        """
        if self._fight_start is None:
            self._fight_start = time.time()
            self._last_bar = None
            self._last_slider = None
            self._last_slider_time = None
            self._slider_velocity = 0.0
            self._slider_miss = 0
            self._bar_miss = 0
            self._last_check = 0.0
            self._last_log = 0.0
            self._roi_origin = 0
            self._current_key = None
            self._release_at = 0.0

        if time.time() - self._fight_start > self.FIGHT_TIMEOUT:
            print("[Fisher] 溜鱼超时")
            self._finish_fight(success=False)
            return

        # 成功 / 逃脱检测按时间节流，不再依赖帧计数
        now = time.time()
        if now - self._last_check >= self.CHECK_INTERVAL:
            self._last_check = now
            if self._detect_escape(screenshot):
                print("[Fisher] 鱼跑了")
                self._finish_fight(success=False)
                return
            if self._detect_success(screenshot):
                self._release_key()
                self.state = self.STATE_SUCCESS
                self._fight_start = None
                return

        roi, roi_rect = self.profile.crop_abs(screenshot, self._fight_region())
        if roi is None or roi.size == 0:
            self._release_key()
            return
        self._roi_origin = roi_rect[0]

        bar = find_green_bar(roi)
        if bar is not None:
            self._last_bar = bar
            self._bar_miss = 0
        else:
            # 进度条会随视角平移，可能暂时移出 ROI；沿用旧值一小会儿，之后必须放弃，
            # 否则会拿过时的区间一直往一个方向按，表现为「一直往某边滑」
            self._bar_miss += 1
            if self._bar_miss > self.BAR_MEMORY_FRAMES:
                self._last_bar = None
                self._last_slider = None
                self._release_key()
                return

        if self._last_bar is None:
            self._release_key()
            return

        slider_x = find_slider(roi, hint=self._last_slider)
        if slider_x is None:
            self._slider_miss += 1
            if self._slider_miss <= self.SLIDER_MEMORY_FRAMES and self._last_slider is not None:
                slider_x = self._last_slider
            else:
                # 连续丢失，松开按键，避免一直往一个方向跑
                self._release_key()
                return
        else:
            self._slider_miss = 0

        # 上一次脉冲还没走完就先等它走完，避免按住不放导致过冲
        now = time.time()
        if self._current_key is not None:
            if now < self._release_at:
                return
            self._release_key()

        # 速度估计 + 前瞻：滑条有惯性，等它真的越界再按键就已经晚了，
        # 这是「在绿条旁边来回滑」的成因。
        if self._last_slider is not None and self._last_slider_time is not None:
            dt = now - self._last_slider_time
            if 0.002 < dt < 0.25:
                velocity = (slider_x - self._last_slider) / dt
                self._slider_velocity = 0.6 * self._slider_velocity + 0.4 * velocity

        predicted = slider_x + self._slider_velocity * self.PREDICT_SECONDS

        if self._slider_miss == 0:
            self._last_slider = slider_x
        self._last_slider_time = now

        # 安全区：滑条只要还在绿条内（两端各内缩 18%）就不动。
        # 原来用「中心点 ±10px」判定，等于要求滑条精确居中，
        # 绿条宽 140px 时每帧都在微调，表现出来就是在绿条旁边来回滑。
        bar_left, bar_right = self._last_bar
        margin = max(6, int((bar_right - bar_left) * self.SAFE_MARGIN_RATIO))
        safe_left = bar_left + margin
        safe_right = bar_right - margin

        if predicted < safe_left:
            direction = VK_D        # 滑条偏左，向右推
            deviation = safe_left - predicted
        elif predicted > safe_right:
            direction = VK_A        # 滑条偏右，向左推
            deviation = predicted - safe_right
        else:
            direction = None
            deviation = 0.0

        if now - self._last_log >= self.LOG_INTERVAL:
            self._last_log = now
            origin = self._roi_origin
            print(
                '[溜鱼] 绿条 %d~%d 滑条 %.0f 预测 %.0f 速度 %.0f 安全区 %d~%d -> %s'
                % (
                    origin + bar_left, origin + bar_right,
                    origin + slider_x, origin + predicted, self._slider_velocity,
                    origin + safe_left, origin + safe_right,
                    {VK_A: '按A', VK_D: '按D'}.get(direction, '保持'),
                )
            )

        if direction is None:
            return

        pulse_ms = self.PULSE_MIN_MS + deviation * self.PULSE_MS_PER_PX
        pulse_ms = int(min(self.PULSE_MAX_MS, max(self.PULSE_MIN_MS, pulse_ms)))

        self.controller.key_down(direction)
        self._current_key = direction
        self._release_at = now + pulse_ms / 1000.0

    def _release_key(self):
        if self._current_key is not None:
            self.controller.key_up(self._current_key)
            self._current_key = None
        self._release_at = 0.0

    def _finish_fight(self, success):
        self._release_key()
        self.success = success
        self.done = True
        self._fight_start = None

    def _detect_escape(self, screenshot):
        escape_template = self.templates_mat.get('escape')
        if escape_template is None:
            return False
        matched, _, _, _ = find_template(
            screenshot, escape_template,
            scales=[0.9, 1.0, 1.1], threshold=0.65
        )
        return matched

    def _detect_success(self, screenshot):
        success_template = self.templates_mat.get('success')
        if success_template is None:
            return False
        matched, _, _, _ = find_template(
            screenshot, success_template,
            scales=[0.9, 1.0, 1.1], threshold=0.75
        )
        return matched

    def _handle_success(self, screenshot):
        time.sleep(0.3)
        self.controller.press_key(VK_ESC, hold_ms=50)
        self.state = self.STATE_READY
        self.done = True
        self.success = True