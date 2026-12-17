"""桌面悬浮挂件：贴在屏幕工作区右下角，浮在 Claude 等所有窗口之上。

- 折叠态：紧凑胶囊，显示 今日 token · 折算消耗 · DeepSeek 余额 摘要
- 鼠标悬浮：展开卡片，显示 token 细分、折算价格拆分、DeepSeek 剩余余额明细
- 左键点击（未配置 Key 时）：配置 DeepSeek API Key
- 右键菜单：配置 API Key、立即刷新、打开主界面、退出

运行：pythonw widget.py   （无控制台窗口）；调试可用 python widget.py
"""
import ctypes
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from tkinter import font as tkfont
from tkinter import messagebox, simpledialog

import deepseek
import pricing
import usage_tracker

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
S1, S2, S3 = "#338ced", "#e76624", "#00a888"
GOOD, WARN, CRIT = "#0aac23", "#fbb315", "#dc3c3d"
TRANSPARENT_KEY = "#010203"
FONT_FAMILY = "Microsoft YaHei UI"

REFRESH_MS = 8000
COLLAPSE_DELAY_MS = 260

# Claude 桌面应用监测：连续 2 次（约 3~6 秒）检测不到其进程就关闭挂件
CLAUDE_CHECK_MS = 3000
CLAUDE_MISS_LIMIT = 2
# 桌面应用可执行文件路径特征（Microsoft Store 版在 WindowsApps\Claude_<版本>\，安装版在 AnthropicClaude\）；
# 不匹配 Claude Code CLI 的 claude.exe（路径含 Claude-3p\claude-code\）
CLAUDE_DESKTOP_PATH_HINTS = ("\\windowsapps\\claude_", "\\anthropicclaude\\")

# 单实例互斥体名；watchdog.py 通过 OpenMutexW 判断挂件是否已在运行
MUTEX_NAME = "Local\\RichangTokenWidget"
# 用户从右键菜单主动退出时的退出码，watchdog 收到后随之退出、不再拉起
EXIT_USER_QUIT = 42

# 逻辑像素（按屏幕 DPI 乘缩放系数 S）
MARGIN = 14
CARD_W = 304
CARD_H = 318
CARD_PAD = 16
CAPSULE_H = 38
CAPSULE_PAD_X = 16


# ---------- 格式化（与主界面 app.js 保持一致） ----------
def fmt_int(n):
    return f"{int(n or 0):,}"


def fmt_token(n):
    n = int(n or 0)
    if n < 10000:
        return fmt_int(n)
    if n >= 100_000_000:
        return f"{n / 1e8:.2f} 亿"
    wan = n / 1e4
    return f"{wan:.1f} 万" if wan >= 100 else f"{wan:.2f} 万"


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
        self.left_at = None
        self.fonts = {}
        self.watch_claude = watch_claude
        self.claude_hints = claude_hints if claude_hints is not None else CLAUDE_DESKTOP_PATH_HINTS
        self.claude_missed = 0
        self.user_quit = False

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
        self.menu.add_command(label="打开主界面", command=lambda: webbrowser.open("http://127.0.0.1:8765/"))
        self.menu.add_command(label="退出", command=self.quit_user)

        self.cv.bind("<Button-1>", self.on_click)
        self.cv.bind("<Button-3>", self.on_menu)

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
                if summary is not None or self.state["summary"] is None:
                    self.state["summary"] = summary
                self.state["balance"] = balance
                self.state["load_error"] = load_error
                self.draw()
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
        text = f"今日 {fmt_token(s['tokens']['total'])} · {fmt_cny(s['cost']['total'])}"
        period_label = (s.get("period") or {}).get("label")
        if period_label:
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

    def segbar(self, x, y, w, h, parts, total):
        nonzero = [p for p in parts if p[1] > 0]
        if not nonzero or total <= 0:
            self.round_rect(x, y, x + w, y + h, h / 2, BG_RAISED)
            return
        gap = self.px(2)
        avail = w - gap * (len(nonzero) - 1)
        cur = x
        for i, (color, value, _label) in enumerate(nonzero):
            if i == len(nonzero) - 1:
                end = x + w
            else:
                remaining_after = len(nonzero) - 1 - i
                max_end = x + w - remaining_after * (gap + self.px(4))
                end = min(cur + max(self.px(4), int(round(avail * value / total))), max_end)
            self.round_rect(cur, y, end, y + h, h / 2, color)
            cur = end + gap

    # ---------- 绘制 ----------
    def draw(self):
        cv = self.cv
        cv.delete("all")
        self.state["config_rect"] = None
        if self.state["expanded"]:
            self.draw_expanded()
        else:
            self.draw_capsule()

    def apply_geometry(self, w, h):
        x = self.area.right - w - self.px(MARGIN)
        y = self.area.bottom - h - self.px(MARGIN)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.cv.configure(width=w, height=h)

    def draw_capsule(self):
        px = self.px
        _, color, _ = self.status()
        text = self.capsule_text()
        f = self.font(12, "bold")
        w = px(CAPSULE_PAD_X) + px(8) + px(8) + f.measure(text) + px(CAPSULE_PAD_X)
        h = px(CAPSULE_H)
        max_w = self.area.right - self.area.left - px(MARGIN * 2)
        w = min(w, max_w)
        self.apply_geometry(w, h)
        self.card(w, h, h / 2)
        self.dot(px(CAPSULE_PAD_X) + px(4), h / 2, color)
        self.cv.create_text(px(CAPSULE_PAD_X) + px(8) + px(8), h / 2, text=text, fill=INK, font=f, anchor="w")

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
        cw = xr - x0

        # 头部
        self.dot(x0 + px(4), px(24), st_color)
        self.text(x0 + px(14), px(24), "今日用量", 13, INK, "bold")
        date_text = s["date"] if s else "—"
        self.text(xr, px(24), date_text, 11, INK3, "normal", "e")

        # 区块一：今日 Token
        self.text(x0, px(46), "今日 Token 使用量", 11, INK2)
        token_parts = []
        total_tokens = 0
        if s is None:
            self.text(x0, px(74), "统计中…", 22, INK2, "bold")
        else:
            t = s["tokens"]
            total_tokens = t["total"]
            self.text(x0, px(72), fmt_token(total_tokens), 26, INK, "bold")
            self.text(xr, px(78), f"{s['requests']} 次请求", 11, INK2, "normal", "e")
            token_parts = [
                (S1, t["cache_hit"], "缓存命中"),
                (S2, t["cache_miss"], "缓存未命中"),
                (S3, t["output"], "输出"),
            ]

        self.segbar(x0, px(96), cw, px(6), token_parts, total_tokens)

        # 三列 token 细分
        col_w = cw / 3
        for i, (color, value, label) in enumerate(token_parts):
            cx = x0 + col_w * i
            self.round_rect(cx, px(116), cx + px(7), px(123), px(2), color)
            self.text(cx + px(11), px(119.5), label, 10.5, INK2)
            self.text(cx, px(137), fmt_token(value), 13, INK, "bold")

        self.divider(x0, xr, px(154))

        # 区块二：折算消耗
        tier_label = s["tier_label"] if s else pricing.get_tier(pricing.DEFAULT_TIER)["label"]
        self.text(x0, px(172), "折算消耗", 11, INK2)
        period = (s or {}).get("period") or {}
        period_label = period.get("label") or "时段 —"
        period_color = WARN if period.get("is_peak") else GOOD
        if s is not None:
            pf = self.font(11)
            self.text(xr, px(172), period_label, 11, INK, "normal", "e")
            self.dot(xr - pf.measure(period_label) - px(9), px(172), period_color, px(3.5))
        else:
            self.text(xr, px(172), period_label, 11, INK3, "normal", "e")
        if s is None:
            self.text(x0, px(194), "—", 22, INK2, "bold")
            self.text(x0, px(218), "按 DeepSeek 官方分时价折算", 10, INK2)
        else:
            c = s["cost"]
            self.text(x0, px(194), fmt_cny(c["total"]), 22, INK, "bold")
            self.text(xr, px(194), tier_label, 10.5, INK3, "normal", "e")
            self.text(x0, px(218), f"命中 {fmt_cny(c['hit'])} · 未命中 {fmt_cny(c['miss'])} · 输出 {fmt_cny(c['output'])}", 10, INK2)

        self.divider(x0, xr, px(234))

        # 区块三：DeepSeek 剩余余额
        self.text(x0, px(252), "DeepSeek 剩余余额", 11, INK2)
        badge_f = self.font(11)
        badge_x = xr - badge_f.measure(badge_text)
        self.dot(badge_x - px(8), px(252), st_color, px(3))
        self.text(xr, px(252), badge_text, 11, INK, "normal", "e")

        value_text, sub_text, clickable = self.balance_view()
        self.text(x0, px(276), value_text, 26, "#ffffff" if (b and b.get("ok")) else INK2, "bold")
        if clickable:
            item = self.text(x0, px(298), sub_text, 10.5, LINK)
            self.state["config_rect"] = cv.bbox(item)
        else:
            self.text(x0, px(298), sub_text, 10.5, INK2)

    # ---------- 交互 ----------
    def poll_hover(self):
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
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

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


def main():
    if not acquire_single_instance():
        return 0
    w = Widget()
    w.run()
    return EXIT_USER_QUIT if w.user_quit else 0


if __name__ == "__main__":
    sys.exit(main())
