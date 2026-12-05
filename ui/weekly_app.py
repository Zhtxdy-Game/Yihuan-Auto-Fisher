"""鸣潮周常自动化的界面。

结构和 ui/app.py 一致（同样的 DPI 适配、日志分级、按钮切换），
只是把钓鱼相关的输入项换成了鸣潮的。
"""
import logging
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import messagebox, scrolledtext, ttk

import config
from core.humanizer import Humanizer
from core.logger import attach_gui_logging, get_logger, setup_file_logging
from core.winutil import find_window_by_process_name, get_window_client_size, set_dpi_aware
from game.wuthering.weekly import WuWaWeekly

set_dpi_aware()

FONT_FAMILY = "Microsoft YaHei"
FONT_MONO = "Consolas"
DESIGN_WIDTH = 560
DESIGN_HEIGHT = 460

GUIDE_TEXT = (
    "1. 手动进入「幻梦游园」开始界面，再点开始\n"
    "2. 默认打 2 把到第 7 阶段，满 6000 游历值自动停\n"
    "3. 程序在后台点击，不抢占鼠标\n"
    "4. 随时可点「停止」\n"
    "5. 请以管理员身份运行"
)


class WeeklyGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("鸣潮周常自动化")

        self.dpi_scale = self._apply_dpi_scaling()
        self.fonts = self._build_fonts()

        self.runner = None
        self.worker = None
        self.log_queue = queue.Queue()
        self.hwnd = None
        self._poll_job = None
        self.templates_dir = self._get_templates_dir()
        self.logger = self._setup_logging()

        self._setup_style()
        self._build_ui()
        self._fit_window()
        self._find_window()
        self._poll_log()

        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ---------- DPI ----------
    def _apply_dpi_scaling(self):
        try:
            dpi = float(self.root.winfo_fpixels("1i"))
        except Exception:
            dpi = 96.0
        if dpi <= 0:
            dpi = 96.0
        self.root.tk.call("tk", "scaling", dpi / 72.0)
        return dpi / 96.0

    def _build_fonts(self):
        return {
            "title": (FONT_FAMILY, 15, "bold"),
            "normal": (FONT_FAMILY, 9),
            "small": (FONT_FAMILY, 8),
            "button": (FONT_FAMILY, 11, "bold"),
            "log": (FONT_MONO, 9),
        }

    def _setup_style(self):
        try:
            ttk.Style().configure("TCombobox", font=self.fonts["normal"])
        except Exception:
            pass

    def _scaled(self, value):
        return int(round(value * self.dpi_scale))

    @staticmethod
    def _get_templates_dir():
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
            external = os.path.join(base, "templates", "wuthering")
            if os.path.isdir(external):
                return external
            return os.path.join(sys._MEIPASS, "templates", "wuthering")
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, "templates", "wuthering")

    @staticmethod
    def _get_log_dir():
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
        else:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, "logs")

    def _setup_logging(self):
        logger = get_logger()
        if config.LOG_TO_FILE:
            try:
                setup_file_logging(self._get_log_dir())
            except Exception as error:
                print("日志初始化失败：%s" % error)
        attach_gui_logging(self.log_queue, logging.INFO)
        return logger

    # ---------- 界面 ----------
    def _build_ui(self):
        fonts = self.fonts
        pad = self._scaled(15)
        wrap = self._scaled(DESIGN_WIDTH - 60)

        tk.Label(self.root, text="鸣潮周常 · 幻梦游园", font=fonts["title"]).pack(pady=self._scaled(10))

        guide = tk.LabelFrame(self.root, text="使用说明", font=fonts["normal"],
                              padx=self._scaled(10), pady=self._scaled(5))
        guide.pack(fill="x", padx=pad, pady=self._scaled(5))
        tk.Label(guide, text=GUIDE_TEXT, justify="left", font=fonts["normal"],
                 fg="#555", wraplength=wrap).pack(anchor="w")

        ctrl = tk.Frame(self.root)
        ctrl.pack(fill="x", padx=pad, pady=self._scaled(10))

        self.lbl_window = tk.Label(ctrl, text="正在查找游戏窗口...", font=fonts["normal"],
                                   fg="gray", anchor="w", wraplength=wrap)
        self.lbl_window.pack(fill="x", pady=(0, self._scaled(5)))

        proc_row = tk.Frame(ctrl)
        proc_row.pack(fill="x", pady=(0, self._scaled(5)))
        tk.Label(proc_row, text="进程名称：", font=fonts["normal"]).pack(side="left")
        self.entry_process = tk.Entry(proc_row, width=28, font=fonts["normal"])
        self.entry_process.insert(0, "Client-Win64-Shipping.exe")
        self.entry_process.pack(side="left")

        count_row = tk.Frame(ctrl)
        count_row.pack(fill="x")
        tk.Label(count_row, text="挑战把数：", font=fonts["normal"]).pack(side="left")
        self.entry_rounds = tk.Entry(count_row, width=6, font=fonts["normal"])
        self.entry_rounds.insert(0, "3")
        self.entry_rounds.pack(side="left")
        tk.Label(count_row, text="把（每把到第 7 阶段）", font=fonts["small"], fg="gray").pack(
            side="left", padx=(self._scaled(3), 0))

        self.btn_toggle = tk.Button(
            self.root, text="开始", font=fonts["button"],
            bg="#4CAF50", fg="white", activebackground="#45a049",
            width=14, height=1, command=self._on_toggle, cursor="hand2"
        )
        self.btn_toggle.pack(pady=self._scaled(10))

        log_frame = tk.LabelFrame(self.root, text="运行日志", font=fonts["normal"],
                                  padx=self._scaled(5), pady=self._scaled(5))
        log_frame.pack(fill="both", expand=True, padx=pad, pady=(0, self._scaled(10)))

        self.txt_log = scrolledtext.ScrolledText(log_frame, state="disabled",
                                                 wrap="word", font=fonts["log"], height=9)
        self.txt_log.pack(fill="both", expand=True)

    def _fit_window(self):
        self.root.update_idletasks()
        width = max(self._scaled(DESIGN_WIDTH), self.root.winfo_reqwidth())
        height = max(self._scaled(DESIGN_HEIGHT), self.root.winfo_reqheight())
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(width, screen_w - self._scaled(40))
        height = min(height, screen_h - self._scaled(80))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.root.geometry("%dx%d+%d+%d" % (width, height, x, y))
        self.root.minsize(self._scaled(480), self._scaled(380))

    # ---------- 窗口查找 ----------
    def _find_window(self):
        name = self.entry_process.get().strip()
        self.hwnd = find_window_by_process_name(name)
        if self.hwnd:
            try:
                w, h = get_window_client_size(self.hwnd)
                text = "已找到 %s（%dx%d）" % (name, w, h)
                color = "green"
            except Exception:
                text, color = "已找到 %s" % name, "green"
        else:
            text, color = "未找到 %s，确认游戏已运行" % name, "red"
        self.lbl_window.config(text=text, fg=color)

    # ---------- 控制 ----------
    def _on_toggle(self):
        if self.runner and self.runner.is_running():
            self._stop()
        else:
            self._start()

    def _start(self):
        self._find_window()
        if self.hwnd is None:
            messagebox.showerror("错误", "未找到游戏窗口，请检查进程名")
            return

        try:
            rounds = int(self.entry_rounds.get().strip())
            if rounds <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "请输入正整数把数")
            return

        if not os.path.isdir(self.templates_dir):
            messagebox.showerror("错误", "模板目录不存在：%s" % self.templates_dir)
            return

        self.runner = WuWaWeekly(self.hwnd, self.templates_dir, humanizer=Humanizer(config.HUMANIZER_LEVEL))

        self.btn_toggle.config(text="停止", bg="#f44336", activebackground="#d32f2f")
        self.entry_process.config(state="disabled")
        self.entry_rounds.config(state="disabled")

        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.config(state="disabled")

        self.worker = threading.Thread(target=self._run_worker, args=(rounds,), daemon=True)
        self.worker.start()

    def _run_worker(self, rounds):
        try:
            self.runner.run(rounds)
        except Exception:
            self.logger.exception("[异常] 周常流程中断")
        finally:
            self.root.after(0, self._on_finished)

    def _stop(self):
        if self.runner:
            self.runner.stop()

    def _on_finished(self):
        self.btn_toggle.config(text="开始", bg="#4CAF50", activebackground="#45a049")
        self.entry_process.config(state="normal")
        self.entry_rounds.config(state="normal")

    # ---------- 日志 ----------
    def _poll_log(self):
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.txt_log.config(state="normal")
            self.txt_log.insert("end", message + "\n")
            self.txt_log.see("end")
            self.txt_log.config(state="disabled")
        self._poll_job = self.root.after(100, self._poll_log)

    def on_closing(self):
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if self.runner and self.runner.is_running():
            self.runner.stop()
            if self.worker:
                self.worker.join(timeout=2)
        self.root.destroy()


def main():
    try:
        root = tk.Tk()
        WeeklyGUI(root)
        root.mainloop()
    except Exception as error:
        with open("error.log", "w", encoding="utf-8") as file:
            file.write(traceback.format_exc())
        messagebox.showerror("启动错误", "程序启动失败：%s\n请检查 error.log" % error)


if __name__ == "__main__":
    main()
