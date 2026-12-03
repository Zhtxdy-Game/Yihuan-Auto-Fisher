# 异环自动钓鱼工具

基于图像识别的异环（Neverness to Everness）后台自动钓鱼辅助。

## 功能
- 全自动钓鱼流程（抛竿 → 等待 → 溜鱼 → 结算）
- **真后台运行**，游戏可最小化/遮挡，不干扰用户
- 支持 1920×1080 和 1280×720 分辨率
- 双截图引擎（PrintWindow / DXCam）
- 随时停止，安全释放按键

## 使用
1. 游戏以 **1920×1080** 或 **1280×720** 窗口化运行
2. 角色站在钓鱼点旁，进入钓鱼准备状态
3. 以**管理员身份**运行 `异环自动钓鱼.exe`
4. 输入钓鱼次数，点击「开始钓鱼」

## 截图方式
| 方式 | 适用场景 | 注意 |
|------|---------|------|
| PrintWindow | 本地游戏 | 窗口可被遮挡 |
| DXCam | 云游戏/高帧率 | 窗口不可被遮挡，需安装 dxcam |

## 源码运行
```bash
pip install -r requirements.txt
python main.py
```
注意：`templates/` 文件夹必须与 `main.py` 位于同一目录下。

## 目录结构
```
main.py            程序入口
core/              核心能力：截图、视觉识别、输入注入、人性化、分辨率换算
game/yihuan/       异环适配：钓鱼状态机、伪激活控制器
ui/                界面
tools/             调试工具（probe.py 用于校准进度条位置）
templates/         图像模板资源
```

## 人性化（反检测）

`core/humanizer.py` 把固定节拍改成随机节奏，与游戏逻辑无关，可直接复用到其他项目：

```python
from core.humanizer import Humanizer

h = Humanizer("light")            # 关闭 / light / medium
h.sleep(0.1)                      # 0.1s ± 20%
h.count(3, 4)                     # 随机 3~4 次
for x, y in h.path((100, 100), (500, 300)):
    move_cursor(x, y)             # 贝塞尔轨迹
```

界面上可选强度，默认「轻」。关闭时行为与旧版完全一致。

## 日志

- 界面：只显示「第 N/M 次」「成功/失败」「统计」等结果信息
- 文件：`logs/autofish.log` 记录全部细节（溜鱼控制数据、补按重抛、识别情况），出问题先看这个

## 参数调整

可调参数集中在 `config.py`，改完重启生效，不用翻代码：

```python
READY_THRESHOLD   = 0.75    # 抛竿/上钩提示的匹配阈值
SLIDER_THRESHOLD  = 0.50    # 溜鱼滑条匹配阈值
SAFE_MARGIN_RATIO = 0.18    # 安全区内缩比例
WAITING_TIMEOUT   = 15      # 等待上钩超时
RECAST_INTERVAL   = 5.5     # 补按 F 间隔
```

## 打包

```bash
venv/Scripts/pyinstaller.exe 异环自动钓鱼.spec --noconfirm
```

产物为**目录模式**：`dist/异环自动钓鱼/`，分发时整个目录一起拷走。
exe 只有 5MB，依赖都在 `_internal/` 里，启动比单文件模式快。
日志写在 exe 同级的 `logs/autofish.log`。

体积主要来自 OpenCV（`_internal/cv2` 约 112MB），属于正常范围。

## 常见问题

**Q: 提示"未找到进程 HTGame.exe"？**  
A: 打开任务管理器 → 详细信息 → 找到游戏进程 → 右键属性查看实际 exe 名称（可能是 `HTGame.exe` 或 `HTGame-Win64-Shipping.exe` 等），填入 GUI 的"进程名称"栏。

**Q: 提示"分辨率不支持"？**  
A: 目前仅支持 1920×1080 和 1280×720 两种分辨率，请在游戏设置中切换。

**Q: 开始钓鱼后没有反应？**  
A: 请确认游戏窗口处于钓鱼准备状态（按 F 后出现钓鱼提示圈）。如果使用了 DXCam，请确保游戏窗口**未被遮挡**。