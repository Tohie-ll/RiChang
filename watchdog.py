"""守护进程：Claude 桌面应用打开时自动拉起悬浮挂件。

- 每 2 秒检查：Claude 桌面应用在运行 且 挂件未运行 → 启动 widget.py
- Claude 退出 → 挂件自行退出（widget.py 内的进程监测），守护继续等待 Claude 再次打开
- 用户从挂件右键菜单点“退出” → 挂件以退出码 42 结束 → 守护随之退出，不再拉起
- 挂件启动后 5 秒内异常退出 → 冷却 10 秒再重试，避免崩溃循环
- 登录自启动：HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run 的值 RichangTokenWidget

运行：pythonw watchdog.py
"""
import ctypes
import os
import subprocess
import sys
import time

import paths
import widget

BASE_DIR = paths.data_dir()
WIDGET_SCRIPT = os.path.join(BASE_DIR, "widget.py")
LOG_PATH = os.path.join(BASE_DIR, "watchdog.log")

POLL_SECONDS = 2
QUICK_EXIT_SECONDS = 5
RETRY_BACKOFF_SECONDS = 10
WATCHDOG_MUTEX_NAME = "Local\\RichangTokenWatchdog"
SYNCHRONIZE = 0x00100000

_k32 = widget._k32
_watchdog_mutex = None


def _log(message):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 64 * 1024:
            os.remove(LOG_PATH)
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def acquire_watchdog_instance():
    """守护进程单实例；已有守护在运行时返回 False。"""
    global _watchdog_mutex
    ctypes.set_last_error(0)
    handle = _k32.CreateMutexW(None, False, WATCHDOG_MUTEX_NAME)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        if handle:
            _k32.CloseHandle(handle)
        return False
    _watchdog_mutex = handle
    return True


def widget_running():
    """挂件是否已在运行（widget.py 启动时创建的命名互斥体是否存在）。"""
    handle = _k32.OpenMutexW(SYNCHRONIZE, False, widget.MUTEX_NAME)
    if handle:
        _k32.CloseHandle(handle)
        return True
    return False


def widget_command():
    if paths.is_frozen():
        return [sys.executable, "--widget"]
    exe = sys.executable or "pythonw.exe"
    candidate = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.isfile(candidate):
        exe = candidate
    return [exe, WIDGET_SCRIPT]


def launch_widget():
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(widget_command(), cwd=BASE_DIR, creationflags=flags, close_fds=True)


def main():
    if not acquire_watchdog_instance():
        return 0
    proc = None
    launched_at = 0.0
    backoff_until = 0.0
    while True:
        try:
            if proc is not None and proc.poll() is not None:
                code = proc.returncode
                proc = None
                if code == widget.EXIT_USER_QUIT:
                    _log("widget quit by user (code 42), watchdog stops")
                    return 0
                if time.monotonic() - launched_at < QUICK_EXIT_SECONDS:
                    backoff_until = time.monotonic() + RETRY_BACKOFF_SECONDS
                    _log(f"widget exited quickly (code {code}), retry after {RETRY_BACKOFF_SECONDS}s")
            now = time.monotonic()
            if proc is None and now >= backoff_until and widget.claude_desktop_running() and not widget_running():
                proc = launch_widget()
                launched_at = time.monotonic()
                _log(f"claude is running -> launched widget pid {proc.pid}")
        except Exception as exc:  # noqa: BLE001 - 守护进程不能因单次异常退出
            _log(f"watchdog error: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
