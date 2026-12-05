# 游戏自动化工具集

基于图像识别的后台自动化工具，目前包含两个游戏：

| 游戏 | 自动化内容 | 入口 |
|---|---|---|
| 异环（Neverness to Everness） | 全自动钓鱼 | `main_yihuan.py` |
| 鸣潮（Wuthering Waves） | 周常「幻梦游园」 | `main_wuthering.py` |

**真后台运行**：不抢占鼠标键盘，游戏窗口可以最小化或被遮挡，挂机时能正常做别的事。

## 通用能力

`core/` 是与游戏无关的底层能力，换个游戏只需要重写 `game/<名字>/`：

| 模块 | 作用 |
|---|---|
| `screencap.py` | 截图引擎（PrintWindow / DXCam），自动裁掉窗口边框 |
| `vision.py` | 模板匹配、颜色定位、最长连续段 |
| `input.py` | 键鼠注入（消息 / SendInput / keybd_event） |
| `activation.py` | 窗口伪激活，UE 引擎后台接收输入的前提 |
| `humanizer.py` | 输入节奏随机化，降低机械特征 |
| `scaling.py` | 16:9 等比换算，一套坐标适配多种分辨率 |
| `logger.py` | 日志分级：界面看结果，文件看细节 |
| `winutil.py` | 找窗口、读客户区、DPI 感知 |

## 目录结构

```
core/                    通用能力（与游戏无关，可整体复用到新项目）
game/
  yihuan/                异环适配层
    fisher.py            钓鱼状态机
    controller.py        控制器
    ui.py                界面
    templates/           识别模板
  wuthering/             鸣潮适配层
    weekly.py            周常状态机
    controller.py        控制器
    ui.py                界面
    templates/           识别模板
tools/                   调试与打包工具
main_yihuan.py           异环入口
main_wuthering.py        鸣潮入口
config.py                可调参数
```

每个游戏自成一个目录，模板、界面、状态机都在里面——想单独拆分或复制到别的仓库，整目录拿走即可。

## 异环 · 自动钓鱼

全自动完成「抛竿 → 等上钩 → 溜鱼控条 → 结算」。

### 使用

1. 游戏窗口化运行，分辨率 1280×720 或 1920×1080（16:9）
2. 角色站到钓鱼点旁，进入准备状态（出现按 F 抛竿提示）
3. 以**管理员身份**运行 `main_yihuan.py` 或打包后的 exe
4. 输入钓鱼次数，点「开始钓鱼」

### 模板

游戏更新后识别不准，替换 `game/yihuan/templates/` 里的 png 即可：

```
Auto_Fish_Ready_1280x720.png      抛竿提示
Auto_Fish_Biting_1280x720.png     上钩提示
Auto_Fish_Slider_1280x720.png     溜鱼滑条
Auto_Fish_Bar_Left/Right_*.png    绿条两端
Auto_Fish_Success/Escape_*.png    结果提示
```

以 1280×720 为基准，1080p 自动放大 1.5 倍，只维护一套即可。

重新截模板：进到对应画面 → `python tools/probe.py` 抓帧 → 从 `debug/` 里裁目标元素 → 覆盖同名文件。

## 鸣潮 · 周常幻梦游园

自动完成「开始游戏 → 每阶段用祝福 → 每天点进入下一天 → 征聘选卡 → 阶段结算」，直到打满。

### 使用

1. **手动**进到「幻梦游园」开始界面
2. 运行 `main_wuthering.py`
3. 填进程名（默认 `Client-Win64-Shipping.exe`）和把数（默认 3）
4. 点开始

### 行为说明

- 祝福用「美梦一瞬」，每阶段开始自动使用
- 征聘按品质选卡：**金 > 紫 > 蓝 > 灰**，同品质取最左
- 奇遇一律选「不感兴趣」
- 商店自动关闭
- 打满 6000 游历值自动停（`config.py` 里 `SKIP_MAX_CHECK` 可临时关掉这个判断）

### 模板

`game/wuthering/templates/`，以 1280×720 为基准，1080p 自动放大 1.5 倍。

## 运行

```bash
pip install -r requirements.txt

python main_yihuan.py       # 异环
python main_wuthering.py    # 鸣潮
```

## 打包

```bash
python tools/build_release.py        # 异环
```

自动完成 PyInstaller 打包 → 模板外置到 exe 同级 → 压缩成 Release 包。

产物为**目录模式**，分发时整个目录一起拷贝，不能只拷 exe。

## 日志

- **界面**：只显示结果（第 N 次、成功/失败、统计）
- **文件**：`logs/autofish.log` 记录全部细节（识别数据、控制过程、补按重抛等）

排查问题先看日志文件。

## 参数

集中在 `config.py`，改完重启生效：

```python
READY_THRESHOLD   = 0.75    # 异环：抛竿/上钩提示匹配阈值
SLIDER_THRESHOLD  = 0.50    # 异环：溜鱼滑条匹配阈值
RECAST_INTERVAL   = 5.5     # 异环：补按 F 间隔
HUMANIZER_LEVEL   = "light" # 两个游戏共用：节奏随机化强度
SKIP_MAX_CHECK    = False   # 鸣潮：是否跳过游历值上限判断
```

## 调试工具

| 工具 | 用途 |
|---|---|
| `tools/grab.py` | 抓游戏画面（`--process 进程名 --tag 标记`） |
| `tools/probe.py` | 异环：标出进度条位置，校准 ROI |
| `tools/diagnose.py` | 异环：批量跑已存帧，看识别有没有退化 |
| `tools/click_test.py` | 测试鼠标点击方式是否被游戏接收 |
| `tools/build_release.py` | 打包 + 生成 Release 压缩包 |

## 说明

仅供学习与个人使用。使用第三方工具可能违反游戏用户协议，请自行评估风险。
