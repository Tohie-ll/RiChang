"""崩溃日志：把未捕获异常写入数据目录 crash.log，便于排查（尤其打包成无控制台 exe 后的闪退）。

日志与 config.json 同目录：源码运行为项目目录，安装后为安装目录（如 %LOCALAPPDATA%\\RiChang）。
写入失败不会影响主流程；单个日志超过 256KB 时轮换为 crash.log.1。
"""
import os
import sys
import threading
import time
import traceback

import paths

LOG_NAME = "crash.log"
MAX_LOG_BYTES = 256 * 1024
_installed = False
_role = "app"
_lock = threading.Lock()


def log_path():
    return os.path.join(paths.data_dir(), LOG_NAME)


def _write(entry):
    with _lock:
        path = log_path()
        try:
            if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
                backup = path + ".1"
                try:
                    os.remove(backup)
                except OSError:
                    pass
                os.replace(path, backup)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(entry)
                fh.flush()
        except OSError:
            pass


def _header(context):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"===== [{stamp}] {context} (role={_role}) =====\n"
        f"argv={sys.argv!r}\n"
        f"exe={sys.executable!r} frozen={paths.is_frozen()} python={sys.version.split()[0]}\n"
    )


def log_exception(context="error", exc_type=None, exc_value=None, exc_tb=None):
    """记录当前（或指定）异常及堆栈到 crash.log。"""
    if exc_value is None and exc_tb is None:
        exc_type, exc_value, exc_tb = sys.exc_info()
    try:
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb)) if exc_value is not None else ""
        _write(_header(context) + detail + "\n")
    except Exception:  # noqa: BLE001 - 崩溃日志自身不能再抛异常
        pass


def log_message(context, message):
    """记录一条普通错误信息（无堆栈），返回是否写入成功。"""
    try:
        _write(_header(context) + str(message).rstrip("\n") + "\n\n")
        return True
    except Exception:  # noqa: BLE001
        return False


def install(role="app"):
    """安装主线程与后台线程的未捕获异常钩子；可重复调用，仅更新角色名。"""
    global _installed, _role
    _role = role
    if _installed:
        return
    _installed = True
    orig_sys_hook = sys.excepthook
    orig_thread_hook = getattr(threading, "excepthook", None)

    def sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log_exception("uncaught exception", exc_type, exc_value, exc_tb)
        if not paths.is_frozen() and orig_sys_hook is not None:
            orig_sys_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = sys_hook

    def thread_hook(args):
        if issubclass(args.exc_type, SystemExit):
            return
        name = args.thread.name if args.thread is not None else "?"
        log_exception(f"uncaught exception in thread {name}", args.exc_type, args.exc_value, args.exc_traceback)
        if not paths.is_frozen() and orig_thread_hook is not None:
            orig_thread_hook(args)

    if orig_thread_hook is not None:
        threading.excepthook = thread_hook
