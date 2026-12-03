import sys
import os
import traceback
import tkinter as tk
from tkinter import messagebox, scrolledtext
import threading
import queue
from tkinter import ttk
from game.yihuan.fisher import Fisher
from core.winutil import find_window_by_process_name, set_dpi_aware, get_window_client_size


# 程序入口最先执行：设置 DPI 感知
set_dpi_aware()
# ========== 日志重定向器（线程安全）==========
class QueueWriter:
    def __init__(self, log_queue):
        self.queue = log_queue

    def write(self, s):
        if s and s.strip():
            self.queue.put(s.strip())

    def flush(self):
        pass


# ========== 主窗口 ==========
class FisherGUI:
    def __init__(self, root):
        def get_templates_dir():
            """获取模板目录路径（兼容 PyInstaller 打包与分层目录结构）"""
            if getattr(sys, 'frozen', False):
                # 打包后的路径
                base = sys._MEIPASS
            else:
                # 开发环境：本文件位于 <root>/ui/app.py，模板在 <root>/templates
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            return os.path.join(base, "templates")
        self.root = root
        self.root.title("Auto Fisher Tool")
        self.root.geometry("600x520")
        self.root.resizable(False, False)

        self.fisher = None
        self.fisher_thread = None
        self.log_queue = queue.Queue()
        self.hwnd = None

        self._build_ui()
        self._find_game_window()
        self._poll_log_queue()
        self.root = root
        self.templates_dir = get_templates_dir()


    # ---------- 界面布局 ----------
    def _build_ui(self):
        
        # 标题
        tk.Label(self.root, text="异环自动钓鱼工具", font=("Microsoft YaHei", 16, "bold")).pack(pady=10)

        # 指导信息框
        guide_frame = tk.LabelFrame(self.root, text="使用说明", font=("Microsoft YaHei", 9), padx=10, pady=5)
        guide_frame.pack(fill="x", padx=15, pady=5)
        guide_text = (
            "1. 确保异环游戏窗口已打开，角色站在钓鱼点旁,并且进入准备钓鱼的状态(按F抛竿的环节)\n"
            "2. 输入钓鱼次数，点击「开始钓鱼」\n"
            "3. 程序在后台自动运行，不会抢占你的前台窗口\n"
            "4. 可随时点击「停止」强制结束当前任务\n"
            "5.请在1920*1080或1280*720分辨率下使用,1920*1080效果更好\n"
            "6.请以管理员身份运行该程序"
        )
        tk.Label(guide_frame, text=guide_text, justify="left", font=("Microsoft YaHei", 9), fg="#555").pack()

        # 状态与输入
        ctrl_frame = tk.Frame(self.root)
        ctrl_frame.pack(fill="x", padx=15, pady=10)

        # 窗口状态
        self.lbl_window = tk.Label(ctrl_frame, text="正在查找游戏窗口...", font=("Microsoft YaHei", 9), fg="gray")
        self.lbl_window.pack(anchor="w", pady=(0, 5))

        # 进程名称输入（替代原来的窗口标题）
        title_frame = tk.Frame(ctrl_frame)
        title_frame.pack(anchor="w", pady=(0, 5))
        tk.Label(title_frame, text="进程名称：", font=("Microsoft YaHei", 9)).pack(side="left")
        self.entry_title = tk.Entry(title_frame, width=25, font=("Microsoft YaHei", 9))
        self.entry_title.insert(0, "HTGame.exe")   
        self.entry_title.pack(side="left")
        tk.Label(title_frame, text="（如 HTGame.exe,在任务管理器中点击对应进程的属性查看）", font=("Microsoft YaHei", 8), fg="gray").pack(side="left", padx=(3, 0))

        # 次数输入
        input_frame = tk.Frame(ctrl_frame)
        input_frame.pack(anchor="w")
        tk.Label(input_frame, text="钓鱼次数：", font=("Microsoft YaHei", 9)).pack(side="left")
        self.entry_count = tk.Entry(input_frame, width=8, font=("Microsoft YaHei", 9))
        self.entry_count.insert(0, "10")
        self.entry_count.pack(side="left")
        tk.Label(input_frame, text="次", font=("Microsoft YaHei", 9)).pack(side="left", padx=(3, 0))

        # 截图方式选择
        capture_frame = tk.Frame(ctrl_frame)
        capture_frame.pack(anchor="w", pady=(5, 0))
        tk.Label(capture_frame, text="截图方式：", font=("Microsoft YaHei", 9)).pack(side="left")
        self.capture_method_var = tk.StringVar(value="printwindow")
        self.combo_capture = ttk.Combobox(
            capture_frame,
            textvariable=self.capture_method_var,
            values=["printwindow", "dxcam"],
            state="readonly",
            width=15
        )
        self.combo_capture.pack(side="left", padx=5)
        tk.Label(capture_frame, text="（使用dxcam时,游戏窗口不可被遮挡）", font=("Microsoft YaHei", 8), fg="gray").pack(side="left")

        # 开始/停止按钮（同一个按钮切换）
        self.btn_toggle = tk.Button(
            self.root,
            text="开始钓鱼",
            font=("Microsoft YaHei", 11, "bold"),
            bg="#4CAF50",
            fg="white",
            activebackground="#45a049",
            width=16,
            height=1,
            command=self._on_toggle,
            cursor="hand2"
        )
        self.btn_toggle.pack(pady=10)

        # 日志输出框
        log_frame = tk.LabelFrame(self.root, text="运行日志", font=("Microsoft YaHei", 9), padx=5, pady=5)
        log_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        self.txt_log = scrolledtext.ScrolledText(
            log_frame,
            state="disabled",
            wrap="word",
            font=("Consolas", 9),
            height=10
        )
        self.txt_log.pack(fill="both", expand=True)

    # ---------- 查找游戏窗口 ----------
    def _find_game_window(self):
        proc_name = self.entry_title.get().strip()
        self.hwnd = find_window_by_process_name(proc_name)
        if self.hwnd:
            # 显示分辨率信息
            try:
                w, h = get_window_client_size(self.hwnd)
                res_text = f"分辨率 {w}x{h}"
            except Exception:
                res_text = "分辨率未知"
            self.lbl_window.config(
                text=f"✅ 已找到进程 {proc_name} (HWND:{self.hwnd}, {res_text})", fg="green"
            )
        else:
            self.lbl_window.config(
                text=f"❌ 未找到进程 {proc_name}，请确认游戏已运行", fg="red"
            )

    # ---------- 按钮点击 ----------
    def _on_toggle(self):
        if self.fisher and self.fisher.is_running():
            self._stop_fishing()
        else:
            self._start_fishing()

    # ---------- 开始钓鱼 ----------
    def _start_fishing(self):
        self._find_game_window()
        if self.hwnd is None:
            messagebox.showerror("错误", "未找到游戏窗口，请检查进程名是否正确")
            return

        try:
            count = int(self.entry_count.get().strip())
            if count <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "请输入有效的正整数作为钓鱼次数")
            return

        # 创建 Fisher 实例时传入截图方式
        try:
            if not os.path.exists(self.templates_dir):
                messagebox.showerror("错误", f"模板目录不存在：{self.templates_dir}")
                return
            capture_method = self.capture_method_var.get()
            self.fisher = Fisher(self.hwnd, self.templates_dir, threshold=0.75, capture_method=capture_method)
        except RuntimeError as e:
            messagebox.showerror("分辨率不支持", str(e))
            return

        # 切换按钮为停止状态
        self.btn_toggle.config(text="停止钓鱼", bg="#f44336", activebackground="#d32f2f")
        self.entry_count.config(state="disabled")
        self.entry_title.config(state="disabled")
        self.combo_capture.config(state="disabled")   

        # 清空日志
        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.config(state="disabled")

        # 启动后台线程，并重定向 stdout
        self.fisher_thread = threading.Thread(target=self._fisher_worker, args=(count,), daemon=True)
        self.fisher_thread.start()

    def _fisher_worker(self, count):
        old_stdout = sys.stdout
        sys.stdout = QueueWriter(self.log_queue)
        try:
            self.fisher.run(count)
        except Exception as e:
            print(f"[异常] {e}")
        finally:
            sys.stdout = old_stdout
            # 任务结束后，在主线程恢复按钮状态
            self.root.after(0, self._on_fishing_finished)

    # ---------- 停止钓鱼 ----------
    def _stop_fishing(self):
        if self.fisher:
            self.fisher.stop()

    def _on_fishing_finished(self):
        self.btn_toggle.config(text="开始钓鱼", bg="#4CAF50", activebackground="#45a049")
        self.entry_count.config(state="normal")
        self.entry_title.config(state="normal")
        self.combo_capture.config(state="normal")   

    # ---------- 日志轮询（主线程）----------
    def _poll_log_queue(self):
        while True:
            try:
                msg = self.log_queue.get_nowait()
                self._append_log(msg)
            except queue.Empty:
                break
        self.root.after(100, self._poll_log_queue)

    def _append_log(self, msg):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def on_closing(self):
        """窗口关闭时停止线程"""
        if self.fisher and self.fisher.is_running():
            self.fisher.stop()
            if self.fisher_thread:
                self.fisher_thread.join(timeout=1)
        self.root.destroy()

def main():
    try:
        root = tk.Tk()
        app = FisherGUI(root)
        root.mainloop()
    except Exception as e:
        # 将错误写入当前目录下的 error.log
        with open("error.log", "w") as f:
            f.write(traceback.format_exc())
        # 也可以弹窗显示
        import tkinter.messagebox as msg
        msg.showerror("启动错误", f"程序启动失败：{e}\n请检查 error.log 文件")

if __name__ == "__main__":
    main()

