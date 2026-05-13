"""DJI Bot — Windows GUI Application."""
import json
import logging
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from queue import Queue
from io import StringIO

import customtkinter as ctk

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

APP_DIR = Path(__file__).parent
CONFIG_PATH = APP_DIR / "config.json"

# ---- Config helpers ----

def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)

def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

# ---- Log capture ----

class QueueHandler(logging.Handler):
    def __init__(self, queue: Queue):
        super().__init__()
        self.queue = queue
        self.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s", "%H:%M:%S"))

    def emit(self, record):
        self.queue.put(self.format(record))

# ---- Monitor Thread ----

class MonitorThread(threading.Thread):
    def __init__(self, on_status, on_log):
        super().__init__(daemon=True)
        self.on_status = on_status
        self.on_log = on_log
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def run(self):
        from monitor import StockMonitor
        try:
            monitor = StockMonitor()

            def callback(status):
                self.on_status(status)

            monitor.set_on_stock_callback(callback)

            self.on_log("监控线程启动", "monitor")
            while not self._stop_event.is_set():
                s = monitor.check_stock()
                code = s.get("code", "unknown")
                self.on_status(s)
                if monitor.is_available():
                    self.on_log(f"检测到库存! 状态: {code}", "monitor")
                    callback(s)
                    break
                if self._stop_event.wait(monitor.poll_interval + 0.5):
                    break
        except Exception as e:
            self.on_log(f"监控出错: {e}", "error")


# ---- Main GUI Application ----

class DJIBotApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("DJI Bot — 大疆官网自动抢购工具")
        self.geometry("960x680")
        self.minsize(800, 560)

        # State
        self.config = load_config()
        self.monitor_thread: MonitorThread | None = None
        self.purchase_threads: list[threading.Thread] = []
        self.log_queue = Queue()

        # Setup logging
        self._setup_logging()

        # Build UI
        self._build_sidebar()
        self._build_main_area()

        # Start background tasks
        self._update_clock()
        self._poll_log_queue()

        # Close handler
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---- Logging ----

    def _setup_logging(self):
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        root_logger.handlers.clear()
        root_logger.addHandler(QueueHandler(self.log_queue))

    def _poll_log_queue(self):
        while not self.log_queue.empty():
            msg = self.log_queue.get_nowait()
            self._append_log(msg)
        self.after(200, self._poll_log_queue)

    def _append_log(self, msg: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _log(self, msg: str, tag: str = "info"):
        logging.getLogger(tag).info(msg)

    # ---- UI: Sidebar ----

    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # Logo / Title
        ctk.CTkLabel(sidebar, text="DJI Bot", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(20, 5))
        ctk.CTkLabel(sidebar, text="Osmo Pocket 4 抢购工具", font=ctk.CTkFont(size=12), text_color="gray").pack(pady=(0, 20))

        # Navigation
        self.nav_buttons = {}
        for label, icon in [("控制台", "🏠"), ("配置", "⚙"), ("账号", "👤"), ("日志", "📋")]:
            btn = ctk.CTkButton(
                sidebar, text=f"  {icon}  {label}", anchor="w",
                font=ctk.CTkFont(size=14),
                fg_color="transparent",
                hover_color=("gray70", "gray30"),
                command=lambda l=label: self._switch_tab(l),
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[label] = btn

        # Spacer
        ctk.CTkFrame(sidebar, fg_color="transparent", height=20).pack(fill="x", expand=True)

        # Version
        ctk.CTkLabel(sidebar, text="v1.0.0", font=ctk.CTkFont(size=11), text_color="gray50").pack(pady=(0, 10))

    # ---- UI: Main Area ----

    def _build_main_area(self):
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(side="right", fill="both", expand=True, padx=(0, 0))

        self.tab_frames: dict[str, ctk.CTkFrame] = {}
        self._build_dashboard()
        self._build_config_tab()
        self._build_accounts_tab()
        self._build_log_tab()

        self._switch_tab("控制台")

    def _switch_tab(self, name: str):
        for btn_name, btn in self.nav_buttons.items():
            if btn_name == name:
                btn.configure(fg_color=("gray75", "gray35"))
            else:
                btn.configure(fg_color="transparent")

        for tab_name, frame in self.tab_frames.items():
            if tab_name == name:
                frame.pack(fill="both", expand=True, padx=20, pady=15)
            else:
                frame.pack_forget()

    # ---- Dashboard Tab ----

    def _build_dashboard(self):
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.tab_frames["控制台"] = frame

        # Top status row
        status_row = ctk.CTkFrame(frame, fg_color="transparent")
        status_row.pack(fill="x", pady=(0, 10))

        # Product info card
        product_card = ctk.CTkFrame(status_row)
        product_card.pack(side="left", fill="x", expand=True, padx=(0, 5))

        product = self.config.get("product", {})
        ctk.CTkLabel(product_card, text="目标商品", font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w", padx=15, pady=(10, 0))
        ctk.CTkLabel(product_card, text=product.get("name", "Osmo Pocket 4"),
                     font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=15)
        ctk.CTkLabel(product_card, text=f"¥{product.get('max_price', 2999)}  |  标准套装",
                     font=ctk.CTkFont(size=12), text_color="gray").pack(anchor="w", padx=15, pady=(0, 10))

        # Stock status card
        stock_card = ctk.CTkFrame(status_row)
        stock_card.pack(side="right", fill="x", expand=True, padx=(5, 0))

        ctk.CTkLabel(stock_card, text="库存状态", font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w", padx=15, pady=(10, 0))
        self.stock_status_label = ctk.CTkLabel(stock_card, text="未检测", font=ctk.CTkFont(size=18, weight="bold"))
        self.stock_status_label.pack(anchor="w", padx=15)
        self.stock_status_text = ctk.CTkLabel(stock_card, text="点击下方按钮开始监控", font=ctk.CTkFont(size=12), text_color="gray")
        self.stock_status_text.pack(anchor="w", padx=15)
        self.stock_indicator = ctk.CTkFrame(stock_card, width=12, height=12, fg_color="gray", corner_radius=6)
        self.stock_indicator.place(x=15, y=18)

        # Countdown card
        countdown_row = ctk.CTkFrame(frame, fg_color="transparent")
        countdown_row.pack(fill="x", pady=5)

        countdown_card = ctk.CTkFrame(countdown_row)
        countdown_card.pack(fill="x")

        ctk.CTkLabel(countdown_card, text="距离开售", font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w", padx=15, pady=(10, 0))
        self.countdown_label = ctk.CTkLabel(countdown_card, text="--:--:--",
                                            font=ctk.CTkFont(size=36, weight="bold"))
        self.countdown_label.pack(anchor="w", padx=15)
        schedule = self.config.get("schedule", {})
        target = schedule.get("target_time", "11:00")
        ctk.CTkLabel(countdown_card, text=f"目标时间: {target} | 提前 {schedule.get('monitor_before_seconds', 300)}秒 开始监控",
                     font=ctk.CTkFont(size=12), text_color="gray").pack(anchor="w", padx=15, pady=(0, 10))

        # Account quick status
        acc_row = ctk.CTkFrame(frame, fg_color="transparent")
        acc_row.pack(fill="x", pady=5)

        acc_card = ctk.CTkFrame(acc_row)
        acc_card.pack(fill="x")

        ctk.CTkLabel(acc_card, text="账号状态", font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w", padx=15, pady=(10, 0))
        self.account_status_text = ctk.CTkLabel(acc_card, text="", font=ctk.CTkFont(size=13))
        self.account_status_text.pack(anchor="w", padx=15, pady=(0, 10))

        # Action buttons
        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x", pady=10)

        self.start_btn = ctk.CTkButton(btn_row, text="开始监控并抢购", height=45, font=ctk.CTkFont(size=16, weight="bold"),
                                       command=self._start_monitoring, fg_color="#2563EB", hover_color="#1D4ED8")
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 5))

        self.stop_btn = ctk.CTkButton(btn_row, text="停止", height=45, font=ctk.CTkFont(size=16),
                                      command=self._stop_monitoring, fg_color="#DC2626", hover_color="#B91C1C",
                                      state="disabled")
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=(5, 0))

        # Quick actions
        quick_row = ctk.CTkFrame(frame, fg_color="transparent")
        quick_row.pack(fill="x", pady=5)

        ctk.CTkButton(quick_row, text="检查库存", command=self._check_stock_only,
                      fg_color="transparent", border_width=1, border_color="gray50").pack(side="left", padx=(0, 5))
        ctk.CTkButton(quick_row, text="登录账号", command=self._open_login_wizard,
                      fg_color="transparent", border_width=1, border_color="gray50").pack(side="left", padx=5)
        ctk.CTkButton(quick_row, text="测试通知", command=self._test_notification,
                      fg_color="transparent", border_width=1, border_color="gray50").pack(side="left", padx=5)

        # Update account status
        self._refresh_account_status()

    def _update_clock(self):
        now = datetime.now()
        schedule = self.config.get("schedule", {})
        target_str = schedule.get("target_time", "11:00")
        target_h, target_m = map(int, target_str.split(":"))
        target_time = now.replace(hour=target_h, minute=target_m, second=0, microsecond=0)

        if now > target_time:
            target_time += timedelta(days=1)

        diff = target_time - now
        total_seconds = int(diff.total_seconds())
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60

        self.countdown_label.configure(text=f"{hours:02d}:{minutes:02d}:{seconds:02d}")

        # Update countdown color
        if total_seconds < 60:
            self.countdown_label.configure(text_color="#EF4444")
        elif total_seconds < 300:
            self.countdown_label.configure(text_color="#F59E0B")
        else:
            self.countdown_label.configure(text_color=("gray10", "gray90"))

        self.after(1000, self._update_clock)

    def _refresh_account_status(self):
        accounts = self.config.get("accounts", [])
        logged_in = 0
        for i, acc in enumerate(accounts):
            state_file = APP_DIR / "profiles" / f"account_{i}" / "browser_state.json"
            if state_file.exists():
                logged_in += 1

        total = len(accounts) if accounts else 1
        self.account_status_text.configure(
            text=f"{logged_in}/{total} 个账号已登录  |  {self.config['auto_pay']['enabled'] and '自动付款: 开启' or '自动付款: 关闭'}"
        )

    # ---- Config Tab ----

    def _build_config_tab(self):
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.tab_frames["配置"] = frame

        # Scrollable
        scroll = ctk.CTkScrollableFrame(frame)
        scroll.pack(fill="both", expand=True)

        cfg = self.config
        product = cfg.get("product", {})
        schedule = cfg.get("schedule", {})
        address = cfg.get("address", {})
        auto_pay = cfg.get("auto_pay", {})
        notify = cfg.get("notification", {})

        # Product section
        self._section_label(scroll, "商品设置")
        self._labeled_entry(scroll, "商品名称", product, "name")
        self._labeled_entry(scroll, "商品 URL", product, "url")
        self._labeled_entry(scroll, "VID", product, "vid")
        self._labeled_entry(scroll, "EAN", product, "ean")
        self._labeled_entry(scroll, "最高价格", product, "max_price")

        # Schedule section
        self._section_label(scroll, "时间设置")
        self._labeled_entry(scroll, "目标时间 (HH:MM)", schedule, "target_time")
        self._labeled_entry(scroll, "提前监控 (秒)", schedule, "monitor_before_seconds")
        self._labeled_entry(scroll, "轮询间隔 (秒)", schedule, "poll_interval_seconds")

        # Address section
        self._section_label(scroll, "收货地址")
        for k, label in [("name", "收货人"), ("phone", "手机号"), ("province", "省"), ("city", "市"), ("district", "区"), ("detail", "详细地址")]:
            self._labeled_entry(scroll, label, address, k)

        # Auto-pay section
        self._section_label(scroll, "自动付款")
        ap_frame = ctk.CTkFrame(scroll)
        ap_frame.pack(fill="x", padx=10, pady=5)
        self.auto_pay_var = ctk.BooleanVar(value=auto_pay.get("enabled", False))
        ctk.CTkSwitch(ap_frame, text="启用自动付款", variable=self.auto_pay_var,
                      command=lambda: self._update_config_value(auto_pay, "enabled", self.auto_pay_var.get())).pack(side="left", padx=10)
        method_var = ctk.StringVar(value=auto_pay.get("method", "alipay"))
        ctk.CTkOptionMenu(ap_frame, values=["alipay", "wechat", "card"], variable=method_var,
                          command=lambda v: self._update_config_value(auto_pay, "method", v)).pack(side="right", padx=10)

        self._labeled_entry(scroll, "支付密码", auto_pay, "password", show="*")

        # Notification section
        self._section_label(scroll, "通知设置")
        n_frame = ctk.CTkFrame(scroll)
        n_frame.pack(fill="x", padx=10, pady=5)
        self.notify_var = ctk.BooleanVar(value=notify.get("desktop_enabled", True))
        ctk.CTkSwitch(n_frame, text="桌面通知", variable=self.notify_var,
                      command=lambda: self._update_config_value(notify, "desktop_enabled", self.notify_var.get())).pack(side="left", padx=10)
        self.sound_var = ctk.BooleanVar(value=notify.get("desktop_sound", True))
        ctk.CTkSwitch(n_frame, text="声音提醒", variable=self.sound_var,
                      command=lambda: self._update_config_value(notify, "desktop_sound", self.sound_var.get())).pack(side="left", padx=20)

        self._labeled_entry(scroll, "Server酱 Key", notify, "server_chan_key")

        # Save button
        ctk.CTkButton(scroll, text="保存配置", height=40, font=ctk.CTkFont(size=14, weight="bold"),
                      command=self._save_config_and_refresh).pack(pady=15)

    def _section_label(self, parent, text: str):
        ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=10, pady=(15, 5))

    def _labeled_entry(self, parent, label: str, section: dict, key: str, show: str | None = None):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=3)

        ctk.CTkLabel(row, text=label, width=100, anchor="w", font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 10))

        val = section.get(key, "")
        var = ctk.StringVar(value=str(val) if val is not None else "")
        entry = ctk.CTkEntry(row, textvariable=var, show=show)
        entry.pack(side="right", fill="x", expand=True)

        # Store reference for saving
        if not hasattr(self, '_entry_vars'):
            self._entry_vars = {}
        self._entry_vars[(id(section), key)] = var

    def _update_config_value(self, section: dict, key: str, value):
        section[key] = value
        save_config(self.config)

    def _save_config_and_refresh(self):
        # Read all entry vars back to config
        for (section_id, key), var in getattr(self, '_entry_vars', {}).items():
            # Find the section
            for sec in [self.config.get("product", {}), self.config.get("schedule", {}),
                        self.config.get("address", {}), self.config.get("auto_pay", {}),
                        self.config.get("notification", {})]:
                if id(sec) == section_id:
                    val = var.get()
                    # Try to cast to int if it's a numeric field
                    if key in ("max_price", "monitor_before_seconds", "poll_interval_seconds"):
                        try:
                            val = int(val)
                        except ValueError:
                            pass
                    sec[key] = val
                    break

        save_config(self.config)
        self._log("配置已保存", "config")
        self._refresh_account_status()

    # ---- Accounts Tab ----

    def _build_accounts_tab(self):
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.tab_frames["账号"] = frame

        top_bar = ctk.CTkFrame(frame, fg_color="transparent")
        top_bar.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(top_bar, text="账号列表", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
        ctk.CTkButton(top_bar, text="+ 添加账号", command=self._add_account).pack(side="right")
        ctk.CTkButton(top_bar, text="全部登录", command=self._open_login_wizard).pack(side="right", padx=5)

        self.accounts_list = ctk.CTkScrollableFrame(frame)
        self.accounts_list.pack(fill="both", expand=True)

        self._refresh_accounts_list()

    def _refresh_accounts_list(self):
        for w in self.accounts_list.winfo_children():
            w.destroy()

        accounts = self.config.get("accounts", [])
        if not accounts:
            ctk.CTkLabel(self.accounts_list, text="暂无账号，点击\"添加账号\"",
                         font=ctk.CTkFont(size=13), text_color="gray").pack(pady=30)
            return

        for i, acc in enumerate(accounts):
            self._account_row(i, acc)

    def _account_row(self, index: int, acc: dict):
        state_file = APP_DIR / "profiles" / f"account_{index}" / "browser_state.json"
        is_logged = state_file.exists()

        card = ctk.CTkFrame(self.accounts_list)
        card.pack(fill="x", pady=3)

        # Status dot
        color = "#22C55E" if is_logged else "#EF4444"
        dot = ctk.CTkFrame(card, width=10, height=10, fg_color=color, corner_radius=5)
        dot.pack(side="left", padx=(10, 5))

        name = acc.get("name", f"账号{index+1}")
        phone = acc.get("phone", "未设置")

        ctk.CTkLabel(card, text=f"{name}", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=5)
        ctk.CTkLabel(card, text=f"  {phone}", font=ctk.CTkFont(size=12), text_color="gray").pack(side="left")
        status_text = "已登录" if is_logged else "未登录"
        ctk.CTkLabel(card, text=status_text, font=ctk.CTkFont(size=11),
                     text_color=color).pack(side="left", padx=10)

        # Action buttons
        ctk.CTkButton(card, text="登录", width=60, height=28, font=ctk.CTkFont(size=11),
                      command=lambda i=index: self._login_single(i)).pack(side="right", padx=(5, 10))
        ctk.CTkButton(card, text="删除", width=60, height=28, font=ctk.CTkFont(size=11),
                      fg_color="#DC2626", hover_color="#B91C1C",
                      command=lambda i=index: self._delete_account(i)).pack(side="right", padx=5)

    def _add_account(self):
        dialog = ctk.CTkInputDialog(text="输入账号名称:", title="添加账号")
        name = dialog.get_input()
        if name:
            self.config.setdefault("accounts", []).append({
                "name": name, "phone": "", "password": "", "proxy": None
            })
            save_config(self.config)
            self._refresh_accounts_list()
            self._refresh_account_status()

    def _delete_account(self, index: int):
        if index < len(self.config.get("accounts", [])):
            del self.config["accounts"][index]
            save_config(self.config)
            self._refresh_accounts_list()
            self._refresh_account_status()

    def _login_single(self, index: int):
        self._log(f"正在为账号 {index+1} 打开登录窗口...", "account")
        threading.Thread(target=self._run_login, args=(index,), daemon=True).start()

    def _run_login(self, index: int):
        from purchaser import Purchaser
        p = Purchaser(account_index=index)
        p.login_interactive()
        self._log(f"账号 {index+1} 登录完成", "account")
        self.after(0, self._refresh_accounts_list)
        self.after(0, self._refresh_account_status)

    # ---- Log Tab ----

    def _build_log_tab(self):
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.tab_frames["日志"] = frame

        top_bar = ctk.CTkFrame(frame, fg_color="transparent")
        top_bar.pack(fill="x", pady=(0, 5))
        ctk.CTkLabel(top_bar, text="运行日志", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
        ctk.CTkButton(top_bar, text="清空", width=60, command=self._clear_log).pack(side="right")

        self.log_text = ctk.CTkTextbox(frame, font=ctk.CTkFont(family="Consolas", size=12))
        self.log_text.pack(fill="both", expand=True)

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # ---- Actions ----

    def _start_monitoring(self):
        # Check if accounts are logged in
        accounts = self.config.get("accounts", [])
        all_logged = True
        for i in range(len(accounts)):
            state_file = APP_DIR / "profiles" / f"account_{i}" / "browser_state.json"
            if not state_file.exists():
                all_logged = False
                break

        if not all_logged:
            self._log("警告: 部分账号未登录，请先切换到「账号」标签登录", "warning")

        self._log("=" * 50, "system")
        self._log("开始监控库存...", "system")
        self._log(f"目标时间: {self.config['schedule']['target_time']}", "system")
        self._log(f"账号数量: {len(accounts)}", "system")
        self._log("=" * 50, "system")

        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.stock_status_label.configure(text="监控中...", text_color="#F59E0B")
        self.stock_indicator.configure(fg_color="#F59E0B")

        def on_status(status):
            code = status.get("code", "unknown")
            text = status.get("text", "")
            self.after(0, lambda: self._update_stock_ui(code, text))

        def on_log(msg):
            self._log(msg, "monitor")

        # Start monitor in background
        self.monitor_thread = MonitorThread(on_status, on_log)
        self.monitor_thread.start()

    def _update_stock_ui(self, code: str, text: str):
        if code in ("in_stock", "on_sale", "available"):
            self.stock_status_label.configure(text="有货!", text_color="#22C55E")
            self.stock_indicator.configure(fg_color="#22C55E")
            self.stock_status_text.configure(text=text)
        elif code in ("out_of_stock", "sold_out"):
            self.stock_status_label.configure(text="缺货", text_color="#EF4444")
            self.stock_indicator.configure(fg_color="#EF4444")
            self.stock_status_text.configure(text=text)
        else:
            self.stock_status_label.configure(text="检测中", text_color="#F59E0B")
            self.stock_indicator.configure(fg_color="#F59E0B")
            self.stock_status_text.configure(text=text)

    def _stop_monitoring(self):
        if self.monitor_thread:
            self.monitor_thread.stop()
            self.monitor_thread = None
        self._log("监控已停止", "system")

        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.stock_status_label.configure(text="已停止", text_color="gray")
        self.stock_indicator.configure(fg_color="gray")

    def _check_stock_only(self):
        self._log("手动检查库存...", "system")
        threading.Thread(target=self._run_stock_check, daemon=True).start()

    def _run_stock_check(self):
        from monitor import StockMonitor
        m = StockMonitor()
        s = m.check_stock()
        code = s.get("code", "unknown")
        text = s.get("text", "")
        available = m.is_available()
        self.after(0, lambda: self._update_stock_ui(code, text))
        self._log(f"库存状态: {code} — {text} (可购买: {available})", "stock")

    def _open_login_wizard(self):
        accounts = self.config.get("accounts", [])
        if not accounts:
            self._log("请先在「账号」标签中添加账号", "warning")
            return
        self._log("打开登录窗口...", "account")
        threading.Thread(target=self._run_login_wizard, daemon=True).start()

    def _run_login_wizard(self):
        from login_setup import setup_accounts
        setup_accounts()
        self._log("登录向导完成", "account")
        self.after(0, self._refresh_accounts_list)
        self.after(0, self._refresh_account_status)

    def _test_notification(self):
        try:
            from notifier import notify_desktop, notify_server_chan
            cfg = self.config.get("notification", {})

            if cfg.get("desktop_enabled", True):
                notify_desktop("DJI Bot 测试", "如果你看到这条消息，桌面通知正常！")
                self._log("桌面通知已发送", "notify")

            if cfg.get("server_chan_key"):
                notify_server_chan(cfg["server_chan_key"], "DJI Bot 测试", "微信推送通知正常")
                self._log("Server酱通知已发送", "notify")
            else:
                self._log("未配置 Server酱 Key，跳过微信推送。获取地址: sct.ftqq.com", "notify")
        except Exception as e:
            self._log(f"通知测试失败: {e}", "error")

    def _on_close(self):
        if self.monitor_thread:
            self.monitor_thread.stop()
        self.destroy()


# ---- Entry point ----

def main():
    app = DJIBotApp()
    app.mainloop()


if __name__ == "__main__":
    main()
