"""桌面悬浮挂件：贴在屏幕工作区右下角，浮在 Claude 等所有窗口之上。

- 折叠态：紧凑胶囊，显示 今日 token · 折算消耗 · DeepSeek 余额 摘要
- 鼠标悬浮：展开卡片，显示 token 细分、折算价格拆分、DeepSeek 剩余余额明细
- 左键点击（未配置 Key 时）：配置 DeepSeek API Key
- 全局热键 Alt+Q：切换隐藏 / 显示（默认显示）
- 右键菜单：配置 API Key、立即刷新、隐藏挂件、打开主界面、退出

运行：pythonw widget.py            （无控制台窗口）；调试可用 python widget.py
      pythonw widget.py --no-watch-claude  （只跑挂件本身，不监测 Claude 桌面应用进程）
"""
import ctypes
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from tkinter import font as tkfont
from tkinter import messagebox, simpledialog

import deepseek
import paths
import pricing
import usage_tracker

DASHBOARD_URL = "http://127.0.0.1:8765/"

# 必须在创建 Tk 之前启用 DPI 感知，避免高分屏下被系统拉伸模糊
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass

BG = "#191919"
BG_RAISED = "#212121"
BORDER = "#363636"
DIVIDER = "#2c2c2c"
INK = "#efefef"
INK2 = "#9c9c9c"
INK3 = "#737373"
LINK = "#6aabf1"
GOOD, WARN, CRIT = "#0aac23", "#fbb315", "#dc3c3d"
TRANSPARENT_KEY = "#010203"
FONT_FAMILY = "Microsoft YaHei UI"

REFRESH_MS = 8000
COLLAPSE_DELAY_MS = 260

# Claude 桌面应用监测：每秒检查一次，连续 2 次（约 1~2 秒）检测不到其进程就关闭挂件
CLAUDE_CHECK_MS = 1000
CLAUDE_MISS_LIMIT = 2
# 桌面应用可执行文件路径特征（Microsoft Store 版在 WindowsApps\Claude_<版本>\，安装版在 AnthropicClaude\）；
# 不匹配 Claude Code CLI 的 claude.exe（路径含 Claude-3p\claude-code\）
CLAUDE_DESKTOP_PATH_HINTS = ("\\windowsapps\\claude_", "\\anthropicclaude\\")

# 单实例互斥体名；watchdog.py 通过 OpenMutexW 判断挂件是否已在运行
MUTEX_NAME = "Local\\RichangTokenWidget"
# 用户从右键菜单主动退出时的退出码，watchdog 收到后随之退出、不再拉起
EXIT_USER_QUIT = 42

# 全局热键：切换隐藏 / 显示，默认 Alt+Q，可在 config.json 的 widget_hotkey 中修改或右键菜单设置
HOTKEY_ID = 1
DEFAULT_HOTKEY = "Alt+Q"
HOTKEY_CONFIG_KEY = "widget_hotkey"
HOTKEY_MOD_ALT = 0x0001
HOTKEY_MOD_CONTROL = 0x0002
HOTKEY_MOD_SHIFT = 0x0004
HOTKEY_MOD_WIN = 0x0008
HOTKEY_MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_APP_RELOAD_HOTKEY = 0x8001

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.GetKeyState.argtypes = [ctypes.c_int]
_user32.GetKeyState.restype = ctypes.c_short


def _key_down(vk):
    return bool(_user32.GetKeyState(vk) & 0x8000)


def _format_hotkey(mods, name):
    parts = []
    if mods & HOTKEY_MOD_CONTROL:
        parts.append("Ctrl")
    if mods & HOTKEY_MOD_ALT:
        parts.append("Alt")
    if mods & HOTKEY_MOD_SHIFT:
        parts.append("Shift")
    if mods & HOTKEY_MOD_WIN:
        parts.append("Win")
    parts.append(name)
    return "+".join(parts)


def parse_hotkey(text):
    """解析 "Ctrl+Alt+Q" 这类快捷键文本，返回 (mods, vk, 规范文本)，非法时抛 ValueError。"""
    parts = [p.strip() for p in str(text or "").split("+") if p.strip()]
    mods = 0
    key = None
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= HOTKEY_MOD_CONTROL
        elif low == "alt":
            mods |= HOTKEY_MOD_ALT
        elif low == "shift":
            mods |= HOTKEY_MOD_SHIFT
        elif low in ("win", "windows"):
            mods |= HOTKEY_MOD_WIN
        else:
            if key is not None:
                raise ValueError("快捷键只能包含一个主键")
            key = part
    if key is None or mods == 0:
        raise ValueError("快捷键需要一个修饰键（Ctrl / Alt / Shift / Win）加一个主键")
    up = key.upper()
    if len(up) == 1 and up.isascii() and (up.isalpha() or up.isdigit()):
        vk, name = ord(up), up
    elif up.startswith("F") and up[1:].isdigit() and 1 <= int(up[1:]) <= 12:
        vk, name = 0x70 + int(up[1:]) - 1, up
    else:
        raise ValueError("主键仅支持字母 A-Z、数字 0-9 或 F1-F12")
    return mods, vk, _format_hotkey(mods, name)


def load_hotkey():
    """读取保存的快捷键 (mods, vk)，无配置或非法时回退到默认 Alt+Q。"""
    try:
        mods, vk, canonical = parse_hotkey(deepseek.get_config_value(HOTKEY_CONFIG_KEY) or DEFAULT_HOTKEY)
    except ValueError:
        mods, vk, canonical = parse_hotkey(DEFAULT_HOTKEY)
    return (mods, vk), canonical

# 逻辑像素（按屏幕 DPI 乘缩放系数 S）；贴紧工作区最右下角（任务栏上沿 / 屏幕右缘）
MARGIN = 0
CARD_W = 304
CARD_H = 204
CARD_PAD = 16
CAPSULE_H = 38
CAPSULE_PAD_X = 16


# ---------- 格式化（与主界面 app.js 保持一致） ----------
def fmt_cny(v, digits=None):
    v = float(v or 0)
    if digits is not None:
        return f"¥{v:.{digits}f}"
    if v == 0:
        return "¥0.00"
    if v >= 100:
        return f"¥{v:.2f}"
    if v >= 1:
        return f"¥{v:.3f}"
    return f"¥{v:.4f}"


def fmt_clock(iso):
    if not iso:
        return "—"
    try:
        return iso[11:19]
    except Exception:  # noqa: BLE001
        return "—"


def currency_symbol(code):
    if code == "USD":
        return "$"
    if code == "CNY":
        return "¥"
    return (code or "") + " "


def clip(text, limit=26):
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def pick_main_balance(balance):
    infos = balance.get("balance_infos") or []
    for info in infos:
        if info.get("currency") == "CNY":
            return info
    return infos[0] if infos else None


# ---------- 工作区（排除任务栏） ----------
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def work_area():
    rect = _RECT()
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    except Exception:  # noqa: BLE001
        pass
    if rect.right <= rect.left or rect.bottom <= rect.top:
        rect.left, rect.top, rect.right, rect.bottom = 0, 0, 1920, 1080
    return rect


# ---------- Claude 桌面应用进程监测 ----------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.restype = wintypes.BOOL
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_k32.Process32NextW.restype = wintypes.BOOL
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenMutexW.restype = wintypes.HANDLE
_k32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]

_mutex_handle = None


def acquire_single_instance():
    """创建单实例互斥体；已有挂件实例在运行时返回 False。"""
    global _mutex_handle
    ctypes.set_last_error(0)
    handle = _k32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        if handle:
            _k32.CloseHandle(handle)
        return False
    _mutex_handle = handle
    return True


def _process_path(pid):
    handle = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(520)
        buf = ctypes.create_unicode_buffer(520)
        if _k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        _k32.CloseHandle(handle)


def claude_desktop_running(hints=CLAUDE_DESKTOP_PATH_HINTS):
    """Claude 桌面应用是否有进程在运行（Claude Code CLI 进程不算）。"""
    snap = _k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE:
        return False
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = _k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() in ("claude.exe", "claude"):
                low = _process_path(entry.th32ProcessID).lower()
                if any(hint in low for hint in hints):
                    return True
            ok = _k32.Process32NextW(snap, ctypes.byref(entry))
        return False
    finally:
        _k32.CloseHandle(snap)


class Widget:
    def __init__(self, claude_hints=None, watch_claude=True):
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
        except tk.TclError:
            pass
        self.root.configure(bg=TRANSPARENT_KEY)

        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.area = work_area()
        self.cv = tk.Canvas(self.root, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.cv.pack()

        self.state = {"summary": None, "balance": None, "expanded": False, "config_rect": None, "load_error": None}
        self.queue = queue.Queue()
        self._refresh_in_flight = False
        self._refresh_pending = False
        self.left_at = None
        self.fonts = {}
        self.watch_claude = watch_claude
        self.claude_hints = claude_hints if claude_hints is not None else CLAUDE_DESKTOP_PATH_HINTS
        self.claude_missed = 0
        self.user_quit = False
        self.hidden = False
        self.hotkey, self.hotkey_label = load_hotkey()
        self.hotkey_ok = False
        self.hotkey_queue = queue.Queue()
        self.hotkey_ready = threading.Event()
        self._listener_user32 = None
        self.hotkey_thread_id = None
        self._pending_hotkey = None
        self._reload_done = threading.Event()

        self.menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=BG_RAISED,
            fg=INK,
            activebackground="#2e2e2e",
            activeforeground=INK,
            bd=0,
            font=self.font(12),
        )
        self.menu.add_command(label="配置 DeepSeek API Key…", command=self.ask_api_key)
        self.menu.add_command(label="立即刷新", command=lambda: self.refresh_async(force=True))
        self.menu.add_separator()
        self.hide_menu_index = self.menu.index("end") + 1
        self.menu.add_command(label=f"隐藏挂件（{self.hotkey_label}）", command=self.hide_widget)
        self.menu.add_command(label="设置快捷键…", command=self.ask_hotkey)
        self.menu.add_command(label="打开主界面", command=self.open_dashboard)
        self.menu.add_command(label="退出", command=self.quit_user)

        self.cv.bind("<Button-1>", self.on_click)
        self.cv.bind("<Button-3>", self.on_menu)

        self.start_hotkey_listener()
        self.hotkey_ready.wait(1.0)

        self.draw()
        self.refresh_async()
        self.root.after(120, self.poll_queue)
        self.root.after(REFRESH_MS, self.periodic_refresh)
        self.root.after(100, self.poll_hover)
        if self.watch_claude:
            self.poll_claude()

    # ---------- 缩放与字体 ----------
    def px(self, v):
        return max(1, int(round(v * self.scale)))

    def font(self, size, weight="normal"):
        key = (size, weight)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(family=FONT_FAMILY, size=-self.px(size), weight=weight)
        return self.fonts[key]

    # ---------- 数据刷新 ----------
    def refresh_async(self, force=False):
        if self._refresh_in_flight:
            if force:
                self._refresh_pending = True
            return
        self._refresh_in_flight = True

        def work():
            summary = None
            load_error = None
            try:
                summary = usage_tracker.summarize(tier=pricing.DEFAULT_TIER)
            except Exception as exc:  # noqa: BLE001
                load_error = f"统计失败：{exc}"
            try:
                balance = deepseek.fetch_balance(force=force)
            except Exception as exc:  # noqa: BLE001
                balance = {"configured": True, "ok": False, "error": f"查询余额失败：{exc}"}
            self.queue.put((summary, balance, load_error))

        threading.Thread(target=work, daemon=True).start()

    def poll_queue(self):
        try:
            while True:
                summary, balance, load_error = self.queue.get_nowait()
                self._refresh_in_flight = False
                if summary is not None or self.state["summary"] is None:
                    self.state["summary"] = summary
                self.state["balance"] = balance
                self.state["load_error"] = load_error
                self.draw()
                if self._refresh_pending:
                    self._refresh_pending = False
                    self.refresh_async(force=True)
        except queue.Empty:
            pass
        try:
            while self.hotkey_queue.get_nowait():
                self.toggle_hidden()
        except queue.Empty:
            pass
        self.root.after(120, self.poll_queue)

    def periodic_refresh(self):
        self.refresh_async()
        self.root.after(REFRESH_MS, self.periodic_refresh)

    # ---------- 状态汇总 ----------
    def status(self):
        """返回 (状态名, 颜色, 徽章文字)。"""
        b = self.state["balance"]
        if b is None:
            return "pending", INK3, "连接中"
        if not b.get("configured"):
            return "warn", WARN, "未配置 Key"
        if not b.get("ok"):
            return "error", CRIT, "连接失败"
        main = pick_main_balance(b)
        if main is None:
            return "error", CRIT, "无余额数据"
        if not b.get("is_available"):
            return "error", CRIT, "余额不足"
        return "ok", GOOD, "已连接"

    def balance_view(self):
        """返回 (主值, 副文字, 是否可点击配置)。"""
        b = self.state["balance"]
        if b is None:
            return "—", "正在连接 DeepSeek 余额接口…", False
        if not b.get("configured"):
            return "—", "点击此处或右键配置 DeepSeek API Key", True
        if not b.get("ok"):
            return "—", clip(b.get("error") or "查询 DeepSeek 余额失败", 30), False
        main = pick_main_balance(b)
        if main is None:
            return "—", "DeepSeek 未返回余额信息", False
        sym = currency_symbol(main.get("currency"))
        total = float(main.get("total_balance") or 0)
        granted = float(main.get("granted_balance") or 0)
        topped = float(main.get("topped_up_balance") or 0)
        sub = f"赠 {sym}{granted:.2f} · 充 {sym}{topped:.2f} · 更新 {fmt_clock(b.get('fetched_at'))}"
        return f"{sym}{total:.2f}", sub, False

    def capsule_text(self):
        s = self.state["summary"]
        b = self.state["balance"]
        if s is None:
            return self.state["load_error"] or "正在统计今日用量…"
        text = f"今日 {fmt_cny(s['cost']['total'])}"
        period = s.get("period") or {}
        period_label = period.get("label")
        if period_label:
            countdown_short = period.get("countdown_short")
            if countdown_short:
                next_short = "空闲" if period.get("is_peak") else "高峰"
                text += f" · {period_label} {countdown_short}后转{next_short}"
            else:
                text += f" · {period_label}"
        if b is None:
            tail = "余额连接中"
        elif not b.get("configured"):
            tail = "未配置 Key"
        elif not b.get("ok"):
            tail = "余额查询失败"
        else:
            main = pick_main_balance(b)
            tail = f"余额 {currency_symbol(main.get('currency'))}{float(main.get('total_balance') or 0):.2f}" if main else "无余额数据"
        return f"{text} · {tail}"

    # ---------- 绘制基础 ----------
    def round_rect(self, x1, y1, x2, y2, r, fill):
        cv = self.cv
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        if r <= 0:
            cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline="")
            return
        cv.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="")
        cv.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline="")
        for cx, cy in ((x1, y1), (x2 - 2 * r, y1), (x1, y2 - 2 * r), (x2 - 2 * r, y2 - 2 * r)):
            cv.create_oval(cx, cy, cx + 2 * r, cy + 2 * r, fill=fill, outline="")

    def card(self, w, h, r):
        self.round_rect(0, 0, w, h, r, BORDER)
        b = self.px(1)
        self.round_rect(b, b, w - b, h - b, max(0, r - b), BG)

    def dot(self, cx, cy, color, r=None):
        r = r if r is not None else self.px(4)
        self.cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")

    def text(self, x, y, s, size, color=INK, weight="normal", anchor="w"):
        return self.cv.create_text(x, y, text=s, fill=color, font=self.font(size, weight), anchor=anchor)

    def divider(self, x1, x2, y):
        self.cv.create_line(x1, y, x2, y, fill=DIVIDER, width=self.px(1))

    # ---------- 绘制 ----------
    def draw(self):
        cv = self.cv
        cv.delete("all")
        self.state["config_rect"] = None
        # 每次重绘刷新工作区，任务栏位置 / 分辨率变化后仍贴在任务栏上方的右下角
        self.area = work_area()
        if self.state["expanded"]:
            self.draw_expanded()
        else:
            self.draw_capsule()

    def apply_geometry(self, w, h):
        x = self.area.right - w - self.px(MARGIN)
        y = self.area.bottom - h - self.px(MARGIN)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.cv.configure(width=w, height=h)

    def _fit_text(self, text, font, max_width):
        """把文本截短到 max_width 内（末尾加省略号）。"""
        if max_width <= 0:
            return ""
        if font.measure(text) <= max_width:
            return text
        if font.measure("…") > max_width:
            return ""
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.measure(text[:mid] + "…") <= max_width:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo] + "…"

    def draw_capsule(self):
        px = self.px
        _, color, _ = self.status()
        text = self.capsule_text()
        f = self.font(12, "bold")
        pad_left = px(CAPSULE_PAD_X) + px(8) + px(8)
        pad_right = px(CAPSULE_PAD_X)
        max_w = self.area.right - self.area.left - px(MARGIN * 2)
        text = self._fit_text(text, f, max_w - pad_left - pad_right)
        w = min(pad_left + f.measure(text) + pad_right, max_w)
        h = px(CAPSULE_H)
        self.apply_geometry(w, h)
        self.card(w, h, h / 2)
        self.dot(px(CAPSULE_PAD_X) + px(4), h / 2, color)
        self.cv.create_text(pad_left, h / 2, text=text, fill=INK, font=f, anchor="w")

    def draw_expanded(self):
        px = self.px
        cv = self.cv
        s = self.state["summary"]
        b = self.state["balance"]
        st_name, st_color, badge_text = self.status()

        w = px(CARD_W)
        h = px(CARD_H)
        self.apply_geometry(w, h)
        self.card(w, h, px(16))

        x0 = px(CARD_PAD)
        xr = w - px(CARD_PAD)

        # 头部
        self.dot(x0 + px(4), px(24), st_color)
        self.text(x0 + px(14), px(24), "今日用量", 13, INK, "bold")
        date_text = s["date"] if s else "—"
        self.text(xr, px(24), date_text, 11, INK3, "normal", "e")

        # 区块一：折算消耗
        tier_label = s["tier_label"] if s else pricing.get_tier(pricing.DEFAULT_TIER)["label"]
        self.text(x0, px(52), "折算消耗", 11, INK2)
        period = (s or {}).get("period") or {}
        period_label = period.get("label") or "时段 —"
        period_color = WARN if period.get("is_peak") else GOOD
        countdown_text = period.get("countdown_text") or ""
        period_display = f"{period_label} · {countdown_text}后转{'空闲' if period.get('is_peak') else '高峰'}" if countdown_text else period_label
        if s is not None:
            pf = self.font(11)
            self.text(xr, px(52), period_display, 11, INK, "normal", "e")
            self.dot(xr - pf.measure(period_display) - px(9), px(52), period_color, px(3.5))
        else:
            self.text(xr, px(52), period_label, 11, INK3, "normal", "e")
        if s is None:
            self.text(x0, px(76), "—", 22, INK2, "bold")
            self.text(x0, px(100), "按 DeepSeek 官方分时价折算", 10, INK2)
        else:
            c = s["cost"]
            self.text(x0, px(76), fmt_cny(c["total"]), 22, INK, "bold")
            self.text(xr, px(76), tier_label, 10.5, INK3, "normal", "e")
            self.text(x0, px(100), f"命中 {fmt_cny(c['hit'])} · 未命中 {fmt_cny(c['miss'])} · 输出 {fmt_cny(c['output'])}", 10, INK2)

        self.divider(x0, xr, px(116))

        # 区块二：DeepSeek 剩余余额
        self.text(x0, px(134), "DeepSeek 剩余余额", 11, INK2)
        badge_f = self.font(11)
        badge_x = xr - badge_f.measure(badge_text)
        self.dot(badge_x - px(8), px(134), st_color, px(3))
        self.text(xr, px(134), badge_text, 11, INK, "normal", "e")

        value_text, sub_text, clickable = self.balance_view()
        self.text(x0, px(158), value_text, 26, "#ffffff" if (b and b.get("ok")) else INK2, "bold")
        if clickable:
            item = self.text(x0, px(182), sub_text, 10.5, LINK)
            self.state["config_rect"] = cv.bbox(item)
        else:
            self.text(x0, px(182), sub_text, 10.5, INK2)

    # ---------- 全局热键与隐藏 / 显示 ----------
    def start_hotkey_listener(self):
        def listen():
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            user32.RegisterHotKey.restype = wintypes.BOOL
            user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = wintypes.BOOL
            self._listener_user32 = user32
            self.hotkey_thread_id = kernel32.GetCurrentThreadId()
            self._apply_hotkey(self.hotkey)
            self.hotkey_ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self.hotkey_queue.put(True)
                elif msg.message == WM_APP_RELOAD_HOTKEY:
                    self._apply_hotkey(self._pending_hotkey)
                    self._reload_done.set()
            self._apply_hotkey(None)

        threading.Thread(target=listen, daemon=True).start()

    def _apply_hotkey(self, hotkey):
        """在热键监听线程中调用：注销旧热键并注册 hotkey（None 表示只注销）。"""
        user32 = self._listener_user32
        if self.hotkey_ok:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.hotkey_ok = False
        if hotkey is None:
            return
        mods, vk = hotkey
        self.hotkey_ok = bool(user32.RegisterHotKey(None, HOTKEY_ID, mods | HOTKEY_MOD_NOREPEAT, vk))

    def _send_hotkey_reload(self, hotkey):
        if not self.hotkey_thread_id:
            return False
        self._pending_hotkey = hotkey
        self._reload_done.clear()
        if not _user32.PostThreadMessageW(self.hotkey_thread_id, WM_APP_RELOAD_HOTKEY, 0, 0):
            return False
        return self._reload_done.wait(1.5)

    def try_set_hotkey(self, mods, vk, canonical, save=True):
        """主线程调用：尝试注册新快捷键并保存；被占用失败时恢复原快捷键。"""
        old = self.hotkey
        if (mods, vk) == old and self.hotkey_ok:
            self.hotkey_label = canonical
            self._update_hotkey_menu()
            return True
        ok = False
        if self._send_hotkey_reload((mods, vk)):
            ok = self.hotkey_ok
        if not ok:
            self._send_hotkey_reload(old)
            return False
        self.hotkey = (mods, vk)
        self.hotkey_label = canonical
        self._update_hotkey_menu()
        if save:
            try:
                deepseek.set_config_value(HOTKEY_CONFIG_KEY, canonical)
            except OSError:
                pass
        return True

    def _update_hotkey_menu(self):
        self.menu.entryconfigure(self.hide_menu_index, label=f"隐藏挂件（{self.hotkey_label}）")

    def suspend_hotkey(self):
        if self.hotkey_ok:
            self._send_hotkey_reload(None)

    def resume_hotkey(self):
        if not self.hotkey_ok:
            self._send_hotkey_reload(self.hotkey)

    def ask_hotkey(self):
        self.suspend_hotkey()
        win = tk.Toplevel(self.root)
        win.title("设置快捷键")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.attributes("-topmost", True)

        current = tk.Label(win, text="", bg=BG, fg=INK2, font=self.font(11), anchor="w")
        current.pack(fill="x", padx=20, pady=(16, 4))
        prompt = tk.Label(win, text="请按下新的快捷键…", bg=BG, fg=INK, font=self.font(20, "bold"), anchor="w")
        prompt.pack(fill="x", padx=20, pady=(0, 8))
        status = tk.Label(win, text="需包含 Ctrl / Alt / Shift / Win 之一，主键支持字母、数字、F1-F12", bg=BG, fg=INK3, font=self.font(10.5), anchor="w", justify="left")
        status.pack(fill="x", padx=20, pady=(0, 14))
        tip = tk.Label(win, text="Esc 取消 · Backspace 恢复默认（Alt+Q）", bg=BG, fg=INK3, font=self.font(10), anchor="w")
        tip.pack(fill="x", padx=20, pady=(0, 14))

        def refresh_current():
            current.configure(text=f"当前快捷键：{self.hotkey_label}")

        refresh_current()

        def show_error(msg):
            prompt.configure(text="未设置", fg=INK2)
            status.configure(text=msg, fg="#f08f8f")

        def close():
            if not self.hotkey_ok:
                self.resume_hotkey()
            win.destroy()

        def apply(mods, vk, name):
            canonical = _format_hotkey(mods, name)
            if self.try_set_hotkey(mods, vk, canonical):
                close()
                return True
            self.suspend_hotkey()
            refresh_current()
            show_error(f"{canonical} 注册失败（可能已被其他程序占用），请换一个")
            return False

        MODIFIER_KEYS = {
            "Alt_L", "Alt_R", "Control_L", "Control_R", "Shift_L", "Shift_R",
            "Win_L", "Win_R", "Super_L", "Super_R", "Meta_L", "Meta_R", "Caps_Lock", "Num_Lock",
        }

        def on_key(event):
            if event.keysym == "Escape":
                close()
                return "break"
            if event.keysym == "BackSpace":
                mods, vk, canonical = parse_hotkey(DEFAULT_HOTKEY)
                prompt.configure(text=canonical, fg=INK)
                apply(mods, vk, canonical.rsplit("+", 1)[-1])
                return "break"
            if event.keysym in MODIFIER_KEYS:
                return "break"
            mods = 0
            if _key_down(0x11):  # VK_CONTROL
                mods |= HOTKEY_MOD_CONTROL
            if _key_down(0x12):  # VK_MENU (Alt)
                mods |= HOTKEY_MOD_ALT
            if _key_down(0x10):  # VK_SHIFT
                mods |= HOTKEY_MOD_SHIFT
            if _key_down(0x5B) or _key_down(0x5C):  # VK_LWIN / VK_RWIN
                mods |= HOTKEY_MOD_WIN
            kc = event.keycode
            name = None
            if 0x41 <= kc <= 0x5A:
                name = chr(kc)
            elif 0x30 <= kc <= 0x39:
                name = chr(kc)
            elif 0x70 <= kc <= 0x7B:
                name = f"F{kc - 0x70 + 1}"
            else:
                ks = event.keysym.upper()
                if len(ks) == 1 and ks.isascii() and (ks.isalpha() or ks.isdigit()):
                    name, kc = ks, ord(ks)
                elif ks.startswith("F") and ks[1:].isdigit() and 1 <= int(ks[1:]) <= 12:
                    name, kc = ks, 0x70 + int(ks[1:]) - 1
            if name is None:
                show_error("该按键不支持，主键请用字母 A-Z、数字 0-9 或 F1-F12")
                return "break"
            prompt.configure(text=_format_hotkey(mods, name), fg=INK)
            if mods == 0:
                show_error("快捷键至少需要一个修饰键（Ctrl / Alt / Shift / Win）")
                return "break"
            status.configure(text="需包含 Ctrl / Alt / Shift / Win 之一，主键支持字母、数字、F1-F12", fg=INK3)
            apply(mods, kc, name)
            return "break"

        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<KeyPress>", on_key)
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        win.geometry(f"+{x}+{y}")
        win.focus_force()
        win.grab_set()

    def hide_widget(self):
        if self.hidden:
            return
        self.hidden = True
        self.state["expanded"] = False
        self.left_at = None
        self.root.withdraw()

    def show_widget(self):
        if not self.hidden:
            return
        self.hidden = False
        self.root.deiconify()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
        except tk.TclError:
            pass
        self.draw()

    def toggle_hidden(self):
        if self.hidden:
            self.show_widget()
        elif self.hotkey_ok:
            self.hide_widget()

    # ---------- 交互 ----------
    def poll_hover(self):
        if self.hidden:
            self.root.after(100, self.poll_hover)
            return
        # 轮询鼠标位置而不是依赖 Enter/Leave：窗口在鼠标下方缩放时 Enter 不一定会再触发
        x, y = self.root.winfo_pointerxy()
        wx, wy = self.root.winfo_rootx(), self.root.winfo_rooty()
        ww, wh = self.root.winfo_width(), self.root.winfo_height()
        inside = wx <= x < wx + ww and wy <= y < wy + wh
        if inside:
            self.left_at = None
            if not self.state["expanded"]:
                self.state["expanded"] = True
                self.draw()
        elif self.state["expanded"]:
            now = time.monotonic()
            if self.left_at is None:
                self.left_at = now
            elif (now - self.left_at) * 1000 >= COLLAPSE_DELAY_MS:
                self.left_at = None
                self.state["expanded"] = False
                self.draw()
        self.root.after(100, self.poll_hover)

    def on_click(self, event):
        rect = self.state["config_rect"]
        balance = self.state["balance"]
        needs_key = rect is not None and rect[0] - self.px(4) <= event.x <= rect[2] + self.px(4) and rect[1] - self.px(4) <= event.y <= rect[3] + self.px(4)
        if needs_key or (balance is not None and not balance.get("configured")):
            self.ask_api_key()

    def on_menu(self, event):
        # 热键注册失败时不提供隐藏，避免隐藏后无法再唤出
        self.menu.entryconfigure(self.hide_menu_index, state="normal" if self.hotkey_ok else "disabled")
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def open_dashboard(self):
        if paths.is_frozen():
            # 打包版没有 server.py 脚本：拉起自身 --server 模式；端口已占用时 server 会直接打开浏览器
            try:
                subprocess.Popen([sys.executable, "--server"], cwd=paths.data_dir(), close_fds=True)
            except OSError:
                webbrowser.open(DASHBOARD_URL)
            return
        webbrowser.open(DASHBOARD_URL)

    def ask_api_key(self):
        key = simpledialog.askstring("DeepSeek API Key", "粘贴 DeepSeek API Key（保存到本机 config.json）：", show="*", parent=self.root)
        if not key or not key.strip():
            return
        try:
            deepseek.set_api_key(key)
        except (ValueError, OSError) as exc:
            messagebox.showerror("保存失败", str(exc), parent=self.root)
            return
        self.refresh_async(force=True)

    # ---------- Claude 进程监测：Claude 退出后挂件自动关闭 ----------
    def poll_claude(self):
        if claude_desktop_running(self.claude_hints):
            self.claude_missed = 0
        else:
            self.claude_missed += 1
            if self.claude_missed >= CLAUDE_MISS_LIMIT:
                self.root.destroy()
                return
        self.root.after(CLAUDE_CHECK_MS, self.poll_claude)

    def quit_user(self):
        self.user_quit = True
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    watch_claude = "--no-watch-claude" not in argv
    if not acquire_single_instance():
        return 0
    w = Widget(watch_claude=watch_claude)
    w.run()
    return EXIT_USER_QUIT if w.user_quit else 0


if __name__ == "__main__":
    sys.exit(main())
