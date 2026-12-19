"""RiChang 安装 / 卸载程序（仅用 Python 标准库，Windows）。

安装包（zip）解压后的结构：
    install.bat / uninstall.bat   双击入口
    installer.py                  本脚本
    app/                          程序文件（widget.py、watchdog.py、server.py ...）

用法：
    python installer.py install   [--dir <安装目录>]
    python installer.py uninstall [--dir <安装目录>]
默认安装目录：%LOCALAPPDATA%\\RiChang
"""
import base64
import os
import shutil
import subprocess
import sys
import time
import winreg

APP_NAME = "RiChang"
VERSION = "1.0.0"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "RichangTokenWidget"

UNINSTALL_BAT = """@echo off
chcp 65001 >nul
cd /d "%TEMP%"
set "PY="
for /f "delims=" %%i in ('where python 2^>nul') do (
  if not defined PY (
    echo %%i | findstr /i /c:"WindowsApps" >nul
    if errorlevel 1 set "PY=%%i"
  )
)
if not defined PY (
  py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo 未找到可用的 Python 3，无法卸载。请先安装 Python 3 并勾选 Add python.exe to PATH。
  pause
  exit /b 1
)
%PY% "{installer}" uninstall --dir "{target_dir}"
pause >nul
"""


def default_target():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "RiChang")


def pythonw_path():
    exe = sys.executable
    candidate = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return candidate if os.path.isfile(candidate) else exe


def run_powershell(script):
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    # 不按文本解码：中文 Windows 的 PowerShell 输出是 GBK，解码可能失败；输出也不需要解析
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True,
    )


def stop_processes(target):
    """结束从该安装目录运行的 watchdog / widget 进程。"""
    t = os.path.abspath(target).replace("'", "''").lower()
    script = f"""
$t = '{t}'
Get-CimInstance Win32_Process | Where-Object {{
    $_.CommandLine -and $_.CommandLine.ToLower().Contains($t) -and
    ($_.CommandLine -like '*watchdog.py*' -or $_.CommandLine -like '*widget.py*') -and
    ($_.Name -eq 'pythonw.exe' -or $_.Name -eq 'python.exe')
}} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}
"""
    # 两轮：避免 watchdog 在被结束前又拉起 widget
    for _ in range(2):
        run_powershell(script)
        time.sleep(0.4)


def parse_args(argv):
    command = argv[1] if len(argv) > 1 else ""
    target = None
    rest = argv[2:]
    i = 0
    while i < len(rest):
        if rest[i] == "--dir" and i + 1 < len(rest):
            target = rest[i + 1]
            i += 2
        else:
            i += 1
    return command, target


def install(target=None):
    target = os.path.abspath(target or default_target())
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "app")
    if not os.path.isdir(source):
        print("安装失败：安装包不完整，缺少 app 目录。")
        return 1

    print(f"正在安装 {APP_NAME} {VERSION} 到 {target} ...")
    stop_processes(target)
    os.makedirs(target, exist_ok=True)

    config_path = os.path.join(target, "config.json")
    saved_config = None
    if os.path.isfile(config_path):
        with open(config_path, "rb") as fh:
            saved_config = fh.read()

    shutil.copytree(source, target, dirs_exist_ok=True)

    if saved_config is not None:
        with open(config_path, "wb") as fh:
            fh.write(saved_config)
        print("已保留原有的 config.json（API Key 不会丢失）。")

    # 复制卸载入口到安装目录，之后无需保留安装包
    installer_dst = os.path.join(target, "installer.py")
    shutil.copy2(os.path.abspath(__file__), installer_dst)
    uninstall_bat = os.path.join(target, "uninstall.bat")
    with open(uninstall_bat, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(UNINSTALL_BAT.format(installer=installer_dst, target_dir=target))

    watchdog = os.path.join(target, "watchdog.py")
    command = f'"{pythonw_path()}" "{watchdog}"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
    print("已写入登录自启动项：" + RUN_VALUE)

    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([pythonw_path(), watchdog], cwd=target, creationflags=flags, close_fds=True)

    try:
        import tkinter  # noqa: F401
    except Exception:  # noqa: BLE001
        print("警告：当前 Python 缺少 tkinter，悬浮挂件可能无法显示。")

    print()
    print("安装完成！")
    print("  - 守护进程已启动：Claude 桌面应用打开时，屏幕右下角会自动出现用量挂件。")
    print("  - 首次使用请在挂件里配置 DeepSeek API Key（点击挂件胶囊或右键菜单）。")
    print("  - 卸载：运行安装目录下的 uninstall.bat：")
    print("    " + uninstall_bat)
    return 0


def uninstall(target=None):
    target = os.path.abspath(target or default_target())
    print(f"正在卸载 {APP_NAME}（安装目录：{target}）...")
    try:
        os.chdir(os.environ.get("TEMP") or os.environ.get("SystemRoot") or "C:\\")
    except OSError:
        pass

    stop_processes(target)

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_VALUE)
        print("已移除登录自启动项。")
    except FileNotFoundError:
        pass

    if os.path.isdir(target):
        for _ in range(6):
            try:
                shutil.rmtree(target)
                break
            except OSError:
                time.sleep(0.5)
    if os.path.isdir(target):
        print("部分文件被占用，未能完全删除，请稍后手动删除：" + target)
        return 1

    print("卸载完成。")
    return 0


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    command, target = parse_args(argv)
    if command == "install":
        return install(target)
    if command == "uninstall":
        return uninstall(target)
    print("用法：installer.py install [--dir <安装目录>] | uninstall [--dir <安装目录>]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
