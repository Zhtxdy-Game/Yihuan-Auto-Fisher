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

识别只用模板匹配定位「界面特征元素」（按钮或标题），
点击位置用固定坐标（1600x900 以下同构，1280x720 已实测校对）。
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
from game.wuthering.controller import WuWaController

logger = get_logger()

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

# 模板名 -> 搜索区域，限定区域能把全屏匹配的开销砍掉九成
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

# 「本周游历值 已达到上限」只在开始界面判断
MAX_REGION = (20, 80, 350, 120)

# 点击坐标（1280x720 实测）
CLICK = {
    "start_game":     (1131, 660),
    "bless_card_2":   (685, 350),
    "bless_confirm":  (1055, 607),
    "target_confirm": (643, 474),
    "next_day":       (1140, 612),
    "bless_button":   (225, 577),
    "bless_use":      (171, 567),   # 左侧祝福卡片里的「使用祝福」
    "recruit_confirm": (957, 578),
    "recruit_skip":   (735, 578),
    "stage_next":     (785, 474),
    "shop_close":     (1060, 49),
    "event_no":       (664, 342),   # 兜底值，正常走模板定位
    "event_confirm":  (957, 450),
    "result_home":    (850, 607),
}

# 征聘三张卡的横向范围，用于采样品质边框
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
    def __init__(self, hwnd, templates_dir, threshold=0.72, humanizer=None):
        self.hwnd = hwnd
        self.templates_dir = templates_dir
        self.threshold = threshold
        self.humanizer = humanizer if humanizer is not None else Humanizer("off")
        self.controller = WuWaController(hwnd, self.humanizer)

        self._templates = {}
        self._stop_requested = False
        self._running = False
        self._need_bless = False
        self._load_templates()

    # ---------- 模板 ----------
    def _load_templates(self):
        for name in list(TEMPLATE_REGIONS) + ["ui_max", "ui_event_no"]:
            path = os.path.join(self.templates_dir, "%s_1280x720.png" % name)
            if not os.path.exists(path):
                logger.warning("缺少模板 %s" % path)
                continue
            image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is not None:
                self._templates[name] = image

        logger.debug("已加载 %d 个鸣潮模板" % len(self._templates))

    # ---------- 识别 ----------
    def _match(self, frame, name, region):
        template = self._templates.get(name)
        if template is None:
            return 0.0

        x, y, w, h = region
        roi = frame[y:y + h, x:x + w]
        if roi.size == 0 or roi.shape[0] < template.shape[0] or roi.shape[1] < template.shape[1]:
            return 0.0

        matched, loc, scale, conf = match_template_multi_scale(
            roi, template, scales=[1.0], threshold=self.threshold
        )
        return float(conf) if matched else 0.0

    def classify(self, frame):
        """按优先级判断当前界面。弹窗优先于底层界面。"""
        best_state, best_conf = STATE_UNKNOWN, 0.0

        for name, region in TEMPLATE_REGIONS.items():
            conf = self._match(frame, name, region)
            if conf > best_conf:
                best_state = name.replace("ui_", "")
                best_conf = conf

        if best_conf < self.threshold:
            return STATE_UNKNOWN
        return best_state

    def has_reached_max(self, frame):
        """开始界面是否显示「已达到上限」"""
        return self._match(frame, "ui_max", MAX_REGION) >= self.threshold

    # ---------- 征聘选卡 ----------
    def _sample_cards(self, frame):
        """返回三张卡的 (品质, 边框颜色)，用于选最优

        边框位于卡片左沿的 left-6 ~ left-1（实测偏差，按 left+2 采会落到卡内白底上）。
        """
        results = []
        for left, right in CARD_X:
            strip = frame[CARD_SAMPLE_Y[0]:CARD_SAMPLE_Y[1], left - 6:left - 1]
            if strip.size == 0:
                results.append(("gray", (0, 0, 0)))
                continue
            color = strip.reshape(-1, 3).mean(axis=0)
            results.append((classify_quality(color), tuple(int(v) for v in color)))
        return results

    def _pick_best_card(self, frame):
        """品质优先，同品质取最左

        点击位置取卡片**上部**（名条区，y≈140）：
        卡片中部大片文字是可点击的名词解释，点中会弹出「名词注释」面板把流程打断。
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

        left, right = CARD_X[best_index]
        return best_index, (left + right) // 2, 140

    def _find_event_no(self, frame):
        """定位「你对此不感兴趣」选项

        奇遇的选项数量与文字长度每次不同，布局会整体移动（实测同一选项在两个
        界面里纵向差 60px、横向差 130px），固定坐标必然点空，必须按文字找。
        """
        template = self._templates.get("ui_event_no")
        if template is None:
            return None

        roi = frame[150:520, 380:1250]
        matched, loc, scale, conf = match_template_multi_scale(
            roi, template, scales=[1.0], threshold=0.6
        )
        if not matched or loc is None:
            return None

        return (
            380 + loc[0] + template.shape[1] // 2,
            150 + loc[1] + template.shape[0] // 2,
        )

    # ---------- 动作 ----------
    def _click(self, key):
        point = CLICK.get(key)
        if point is None:
            logger.warning("未知点击动作 %s" % key)
            return
        self.controller.click(point[0], point[1])

    def _use_blessing(self):
        """点左下祝福按钮，再点「使用祝福」"""
        self._click("bless_button")
        time.sleep(0.5)
        self.controller.click(*CLICK["bless_use"])
        time.sleep(0.5)

    # ---------- 主流程 ----------
    def run(self, max_rounds=2):
        self._running = True
        self._stop_requested = False
        self.controller.start()

        try:
            for index in range(max_rounds):
                if self._stop_requested:
                    break
                logger.info("第 %d/%d 把" % (index + 1, max_rounds))
                finished = self._play_once()
                if not finished:
                    break
                time.sleep(2.0)
        finally:
            self.controller.stop()
            self._running = False

    def _play_once(self):
        """打一把，返回 False 表示达到上限或需要停止"""
        deadline = time.time() + self.ROUND_TIMEOUT
        stuck = 0
        last_state = None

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
                if config.SKIP_MAX_CHECK:
                    logger.info("开始界面 → 点开始游戏（已跳过上限判断）")
                else:
                    logger.info("开始界面 → 点开始游戏")
                self._click("start_game")
                self._need_bless = True
                time.sleep(0.8)

            elif state == STATE_TARGET:
                logger.info("阶段目标 → 确认")
                self._click("target_confirm")
                time.sleep(0.8)

            elif state == STATE_MAIN:
                if self._need_bless:
                    logger.info("新阶段开始 → 使用祝福")
                    self._use_blessing()
                    self._need_bless = False
                else:
                    self._click("next_day")
                    time.sleep(0.8)

            elif state == STATE_RECRUIT:
                index, x, y = self._pick_best_card(frame)
                logger.info("征聘 → 选第 %d 张" % (index + 1))
                self.controller.click(x, y)
                time.sleep(0.25)
                self._click("recruit_confirm")
                time.sleep(0.6)

            elif state == STATE_EVENT:
                target = self._find_event_no(frame)
                if target is not None:
                    logger.info("奇遇 → 不感兴趣 (%d, %d)" % target)
                    self.controller.click(target[0], target[1])
                else:
                    logger.info("奇遇 → 不感兴趣（模板未命中，用兜底坐标）")
                    self._click("event_no")
                time.sleep(0.35)
                self._click("event_confirm")
                time.sleep(0.6)

            elif state == STATE_STAGE:
                logger.info("阶段结算 → 进入新阶段")
                self._click("stage_next")
                self._need_bless = True
                time.sleep(1.0)

            elif state == STATE_SHOP:
                logger.info("商店 → 关闭")
                self._click("shop_close")
                time.sleep(0.6)

            elif state == STATE_RESULT:
                logger.info("结算结果 → 返回主页")
                self._click("result_home")
                time.sleep(1.2)

            elif state == STATE_BLESS:
                logger.info("祝福界面 → 确认")
                self._click("bless_confirm")
                time.sleep(0.6)

            last_state = state

        logger.info("本轮超时")
        return True

    # ---------- 控制 ----------
    def stop(self):
        self._stop_requested = True

    def is_running(self):
        return self._running

    ROUND_TIMEOUT = 60 * 40     # 单把最多 40 分钟（7 阶段，每阶段约 5 天）
