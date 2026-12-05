"""鸣潮周常「幻梦游园」自动化。

流程
----
    START  开始界面 ──(已满上限则结束)
      └─ 点「开始游戏」→ TARGET
    TARGET 阶段目标弹窗 → 点「确认」→ MAIN
    MAIN   主界面
      ├─ 新阶段第 1 天：点祝福按钮 → 使用祝福
      ├─ 点「进入下一天」
      └─ 下一帧按优先级判断：征聘 / 奇遇 / 阶段结算 / 商店 / 结果
    RESULT 结果 → 点「返回主页」→ 回到 START

分辨率
------
所有坐标与搜索区域都以 1280x720 为基准书写，运行时按
`scale = 客户区宽 / 1280` 等比换算，模板也按同一倍率缩放。
1920x1080 时 scale=1.5。要求 16:9，非 16:9 直接报错。
"""
import os
import time

import cv2
import numpy as np

import config
from core.humanizer import Humanizer
from core.logger import get_logger
from core.screencap import capture
from core.vision import match_template_multi_scale
from core.winutil import get_window_client_size
from game.wuthering.controller import WuWaController

logger = get_logger()

BASE_WIDTH = 1280
BASE_HEIGHT = 720

STATE_START = "start"
STATE_BLESS = "bless"
STATE_TARGET = "target"
STATE_MAIN = "main"
STATE_RECRUIT = "recruit"
STATE_EVENT = "event"
STATE_STAGE = "stage"
STATE_SHOP = "shop"
STATE_RESULT = "result"
STATE_UNKNOWN = "unknown"

# 模板名 -> 搜索区域（1280x720 基准），限定区域能把全屏匹配的开销砍掉九成
TEMPLATE_REGIONS = {
    "ui_result":  (500, 520, 470, 160),
    "ui_stage":   (560, 120, 480, 100),
    "ui_shop":    (120, 10, 380, 80),
    "ui_event":   (560, 90, 540, 90),
    "ui_recruit": (600, 520, 320, 100),
    "ui_target":  (380, 120, 560, 90),
    "ui_bless":   (560, 120, 500, 90),
    "ui_main":    (1000, 550, 280, 130),
    "ui_start":   (980, 590, 290, 130),
}

MAX_REGION = (20, 80, 350, 120)
EVENT_NO_REGION = (380, 150, 870, 370)

# 点击坐标（1280x720 基准）
CLICK = {
    "start_game":      (1131, 660),
    "bless_card_2":    (685, 350),
    "bless_confirm":   (1055, 607),
    "target_confirm":  (643, 474),
    "next_day":        (1140, 612),
    "bless_button":    (225, 577),
    "bless_use":       (171, 567),
    "recruit_confirm": (957, 578),
    "recruit_skip":    (735, 578),
    "stage_next":      (785, 474),
    "shop_close":      (1060, 49),
    "event_no":        (664, 342),
    "event_confirm":   (957, 450),
    "result_home":     (850, 607),
}

# 征聘三张卡的横向范围（1280x720 基准），用于采样品质边框
CARD_X = [(219, 462), (521, 770), (823, 1084)]
CARD_SAMPLE_Y = (250, 420)

QUALITY_RANK = {"gold": 4, "purple": 3, "blue": 2, "gray": 1}
QUALITY_NAME = {"gold": "金", "purple": "紫", "blue": "蓝", "gray": "灰"}


def classify_quality(bgr):
    """按边框颜色判断品质：金 > 紫 > 蓝 > 灰"""
    blue, green, red = float(bgr[0]), float(bgr[1]), float(bgr[2])
    spread = max(blue, green, red) - min(blue, green, red)

    if spread < 25:
        return "gray"
    if red > green > blue:
        return "gold"
    if red > green:
        return "purple"
    return "blue"


class WuWaWeekly:
    ROUND_TIMEOUT = 60 * 40     # 单把最多 40 分钟

    def __init__(self, hwnd, templates_dir, threshold=0.72, humanizer=None):
        self.hwnd = hwnd
        self.templates_dir = templates_dir
        self.threshold = threshold
        self.humanizer = humanizer if humanizer is not None else Humanizer("off")
        self.controller = WuWaController(hwnd, self.humanizer)

        client_width, client_height = get_window_client_size(hwnd)
        if client_width <= 0 or client_height <= 0:
            raise RuntimeError("游戏窗口未就绪（可能已最小化）")

        ratio = client_width / float(client_height)
        if abs(ratio - BASE_WIDTH / float(BASE_HEIGHT)) > 0.02:
            raise RuntimeError(
                "仅支持 16:9 分辨率，当前 %dx%d" % (client_width, client_height)
            )

        self.scale = client_width / float(BASE_WIDTH)
        logger.info("客户区 %dx%d，缩放 %.2fx" % (client_width, client_height, self.scale))

        self._templates = {}
        self._stop_requested = False
        self._running = False
        self._need_bless = False
        self._load_templates()

    # ---------- 缩放 ----------
    def _point(self, key):
        x, y = CLICK[key]
        return int(round(x * self.scale)), int(round(y * self.scale))

    def _region(self, name):
        return self._scale_box(TEMPLATE_REGIONS[name])

    def _scale_box(self, box):
        x, y, w, h = box
        return (
            int(round(x * self.scale)), int(round(y * self.scale)),
            int(round(w * self.scale)), int(round(h * self.scale)),
        )

    def _cards(self):
        return [(int(round(l * self.scale)), int(round(r * self.scale))) for l, r in CARD_X]

    # ---------- 模板 ----------
    def _load_templates(self):
        names = list(TEMPLATE_REGIONS) + ["ui_max", "ui_event_no"]
        for name in names:
            path = os.path.join(self.templates_dir, "%s_1280x720.png" % name)
            if not os.path.exists(path):
                logger.warning("缺少模板 %s" % path)
                continue

            image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                continue

            if abs(self.scale - 1.0) > 0.01:
                width = max(1, int(round(image.shape[1] * self.scale)))
                height = max(1, int(round(image.shape[0] * self.scale)))
                image = cv2.resize(image, (width, height), interpolation=cv2.INTER_CUBIC)

            self._templates[name] = image

        logger.debug("已加载 %d 个模板（缩放 %.2fx）" % (len(self._templates), self.scale))

    # ---------- 识别 ----------
    def _match(self, frame, name, region):
        template = self._templates.get(name)
        if template is None:
            return 0.0

        x, y, w, h = region
        roi = frame[y:y + h, x:x + w]
        if roi.size == 0:
            return 0.0
        if roi.shape[0] < template.shape[0] or roi.shape[1] < template.shape[1]:
            return 0.0

        matched, loc, scale, conf = match_template_multi_scale(
            roi, template, scales=[1.0], threshold=self.threshold
        )
        return float(conf) if matched else 0.0

    def classify(self, frame):
        """按优先级判断当前界面。弹窗优先于底层界面。"""
        best_state, best_conf = STATE_UNKNOWN, 0.0

        for name in TEMPLATE_REGIONS:
            conf = self._match(frame, name, self._region(name))
            if conf > best_conf:
                best_state = name.replace("ui_", "")
                best_conf = conf

        if best_conf < self.threshold:
            return STATE_UNKNOWN
        return best_state

    def has_reached_max(self, frame):
        return self._match(frame, "ui_max", self._scale_box(MAX_REGION)) >= self.threshold

    # ---------- 征聘 ----------
    def _sample_cards(self, frame):
        """返回三张卡的 (品质, 边框颜色)

        边框位于卡片左沿的 left-6 ~ left-1（实测偏差，按 left+2 采会落到卡内白底上）。
        """
        y0 = int(round(CARD_SAMPLE_Y[0] * self.scale))
        y1 = int(round(CARD_SAMPLE_Y[1] * self.scale))
        offset = int(round(6 * self.scale))

        results = []
        for left, right in self._cards():
            strip = frame[y0:y1, left - offset:left - offset // 2]
            if strip.size == 0:
                results.append(("gray", (0, 0, 0)))
                continue
            color = strip.reshape(-1, 3).mean(axis=0)
            results.append((classify_quality(color), tuple(int(v) for v in color)))
        return results

    def _pick_best_card(self, frame):
        """品质优先，同品质取最左

        点击位置取卡片**上部**（名条区）：卡片中部大片文字是可点击的名词解释，
        点中会弹出「名词注释」面板把流程打断。
        """
        cards = self._sample_cards(frame)
        logger.debug(
            "征聘卡片品质: %s" % " | ".join(
                "%s(%s)" % (QUALITY_NAME[q], c) for q, c in cards
            )
        )

        best_index, best_rank = 0, -1
        for index, (quality, _) in enumerate(cards):
            rank = QUALITY_RANK.get(quality, 0)
            if rank > best_rank:
                best_index, best_rank = index, rank

        cards_x = self._cards()
        left, right = cards_x[best_index]
        return best_index, (left + right) // 2, int(round(140 * self.scale))

    def _find_event_no(self, frame):
        """定位「你对此不感兴趣」

        奇遇的选项数量与文字长度每次都不同，布局会整体移动（实测同一选项在两帧
        里纵向差 60px、横向差 130px），固定坐标必然点空，必须按文字找。
        """
        template = self._templates.get("ui_event_no")
        if template is None:
            return None

        x, y, w, h = self._scale_box(EVENT_NO_REGION)
        roi = frame[y:y + h, x:x + w]
        if roi.size == 0:
            return None

        matched, loc, scale, conf = match_template_multi_scale(
            roi, template, scales=[1.0], threshold=0.6
        )
        if not matched or loc is None:
            return None

        return (
            x + loc[0] + template.shape[1] // 2,
            y + loc[1] + template.shape[0] // 2,
        )

    # ---------- 动作 ----------
    def _click(self, key):
        point = self._point(key)
        self.controller.click(point[0], point[1])

    def _use_blessing(self):
        """点左下祝福按钮，等卡片展开后再点「使用祝福」

        等待偏保守：卡片有弹出动画，点太快会点在动画中途，表现为「没点到」。
        """
        self._click("bless_button")
        time.sleep(1.0)
        point = self._point("bless_use")
        self.controller.click(point[0], point[1])
        time.sleep(0.8)

    # ---------- 主流程 ----------
    def run(self, max_rounds=3):
        self._running = True
        self._stop_requested = False
        self.controller.start()

        try:
            for index in range(max_rounds):
                if self._stop_requested:
                    break
                logger.info("第 %d/%d 把" % (index + 1, max_rounds))
                if not self._play_once():
                    break
                time.sleep(2.0)
        finally:
            self.controller.stop()
            self._running = False

    def _play_once(self):
        """打一把，返回 False 表示达到上限或需要停止"""
        deadline = time.time() + self.ROUND_TIMEOUT
        stuck = 0

        while time.time() < deadline:
            if self._stop_requested:
                return False

            frame = capture(self.hwnd, method='printwindow')
            if frame is None:
                time.sleep(0.3)
                continue

            state = self.classify(frame)

            if state == STATE_UNKNOWN:
                stuck += 1
                if stuck > 20:
                    logger.info("连续识别不到界面，结束本轮")
                    return False
                time.sleep(0.3)
                continue
            stuck = 0

            if state == STATE_START:
                if not config.SKIP_MAX_CHECK and self.has_reached_max(frame):
                    logger.info("本周游历值已达到上限，停止")
                    return False
                logger.debug("开始界面 → 点开始游戏")
                self._click("start_game")
                self._need_bless = True
                time.sleep(1.0)

            elif state == STATE_TARGET:
                logger.debug("阶段目标 → 确认")
                self._click("target_confirm")
                time.sleep(1.0)

            elif state == STATE_MAIN:
                if self._need_bless:
                    logger.debug("新阶段开始 → 使用祝福")
                    self._use_blessing()
                    self._need_bless = False
                else:
                    self._click("next_day")
                    time.sleep(0.8)

            elif state == STATE_RECRUIT:
                index, x, y = self._pick_best_card(frame)
                logger.debug("征聘 → 选第 %d 张" % (index + 1))
                self.controller.click(x, y)
                time.sleep(0.3)
                self._click("recruit_confirm")
                time.sleep(0.7)

            elif state == STATE_EVENT:
                target = self._find_event_no(frame)
                if target is not None:
                    logger.debug("奇遇 → 不感兴趣 (%d, %d)" % target)
                    self.controller.click(target[0], target[1])
                else:
                    logger.debug("奇遇 → 不感兴趣（模板未命中，用兜底坐标）")
                    self._click("event_no")
                time.sleep(0.4)
                self._click("event_confirm")
                time.sleep(0.7)

            elif state == STATE_STAGE:
                logger.debug("阶段结算 → 进入新阶段")
                self._click("stage_next")
                self._need_bless = True
                time.sleep(1.2)

            elif state == STATE_SHOP:
                logger.debug("商店 → 关闭")
                self._click("shop_close")
                time.sleep(0.7)

            elif state == STATE_RESULT:
                logger.debug("结算结果 → 返回主页")
                self._click("result_home")
                time.sleep(1.5)

            elif state == STATE_BLESS:
                logger.debug("祝福界面 → 确认")
                self._click("bless_confirm")
                time.sleep(0.7)

        logger.info("本轮超时")
        return True

    # ---------- 控制 ----------
    def stop(self):
        self._stop_requested = True

    def is_running(self):
        return self._running
