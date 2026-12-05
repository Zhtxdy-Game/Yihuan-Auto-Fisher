"""可调参数集中在这里，改完重启程序生效。

只放需要手工调整的量；纯内部常量（如缓存大小、帧间隔）留在代码里。
"""

# ---------- 模板匹配 ----------
READY_THRESHOLD = 0.75      # 抛竿提示、上钩提示的匹配阈值
SLIDER_THRESHOLD = 0.50     # 溜鱼滑条的匹配阈值（实测命中帧 0.59~0.88）

# ---------- 溜鱼 ----------
SAFE_MARGIN_RATIO = 0.18    # 安全区在绿条两端各内缩的比例
FIGHT_TIMEOUT = 50          # 单次溜鱼最长秒数

# ---------- 抛竿与等待 ----------
WAITING_TIMEOUT = 15        # 等待上钩最长秒数，超时判本轮失败
RECAST_INTERVAL = 5.5       # 等待期间补按 F 的间隔（游戏里 10s 内必上钩）
CAST_MIN = 3                # 抛竿连按 F 的最少次数
CAST_MAX = 4                # 抛竿连按 F 的最多次数

# ---------- 人性化 ----------
HUMANIZER_LEVEL = "light"   # off / light / medium

# ---------- 日志 ----------
LOG_TO_FILE = True          # 是否写 logs/autofish.log

# ---------- 鸣潮周常 ----------
SKIP_MAX_CHECK = False      # 跳过「游历值已达到上限」判断
                            # 测试流程时可临时设 True，正式使用应为 False
