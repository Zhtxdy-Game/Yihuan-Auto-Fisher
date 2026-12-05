"""程序入口。

职责边界：
- 修正 sys.path，保证以源码方式运行时 core / game / ui 三个包可被导入
- 把控制权交给 ui.app.main()

打包入口同样指向本文件（见 异环自动钓鱼.spec）。
"""
import os
import sys

# 以源码方式运行时，把项目根目录加入搜索路径；打包后根目录已是 sys._MEIPASS
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from game.yihuan.ui import main


if __name__ == "__main__":
    main()
