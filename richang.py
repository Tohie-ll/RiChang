"""RiChang 统一入口：按命令行参数分派挂件 / 守护进程 / 本地服务。

打包后的 RiChang.exe 用法：
    RiChang.exe --widget [--no-watch-claude]   显示桌面悬浮挂件
    RiChang.exe --watchdog                     常驻守护：Claude 打开时自动拉起挂件（登录自启动用）
    RiChang.exe --server [--port 8765] [--no-open]   启动本地主界面服务
    RiChang.exe                                等同 --server（打开主界面）

源码运行：python richang.py --watchdog 等。
"""
import sys

import crashlog

MODE_FLAGS = ("--widget", "--watchdog", "--server")
ROLES = {None: "server", "--server": "server", "--widget": "widget", "--watchdog": "watchdog"}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = None
    for flag in MODE_FLAGS:
        if flag in argv:
            mode = flag
            argv.remove(flag)
            break
    crashlog.install(ROLES[mode])
    try:
        if mode == "--widget":
            import widget

            return widget.main(argv)
        if mode == "--watchdog":
            import watchdog

            return watchdog.main()
        import server

        return server.main(argv)
    except KeyboardInterrupt:
        return 0
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - 打包为无控制台 exe 时把启动/运行异常写入崩溃日志
        crashlog.log_exception("fatal error in richang main")
        return 1


if __name__ == "__main__":
    sys.exit(main())
