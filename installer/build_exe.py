"""用 PyInstaller 把程序打成单文件 RiChang.exe（内置 Python 运行时，用户无需安装 Python）。

用法：python installer/build_exe.py
输出：build/exe-dist/RiChang.exe
构建依赖（仅构建时需要）：python -m pip install pyinstaller
运行依赖：无（Python 标准库 + tkinter 已打进 exe）
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUILD_DIR = os.path.join(ROOT, "build")
WORK_DIR = os.path.join(BUILD_DIR, "pyinstaller")
DIST_DIR = os.path.join(BUILD_DIR, "exe-dist")
STATIC_DIR = os.path.join(ROOT, "static")


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller，请先运行：python -m pip install pyinstaller")
        return 1
    os.makedirs(WORK_DIR, exist_ok=True)
    os.makedirs(DIST_DIR, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "RiChang",
        "--distpath",
        DIST_DIR,
        "--workpath",
        os.path.join(WORK_DIR, "work"),
        "--specpath",
        WORK_DIR,
        "--add-data",
        f"{STATIC_DIR}{os.pathsep}static",
        "--hidden-import",
        "crashlog",
        "--hidden-import",
        "widget",
        "--hidden-import",
        "watchdog",
        "--hidden-import",
        "server",
        "--hidden-import",
        "tkinter",
        "--hidden-import",
        "tkinter.font",
        "--hidden-import",
        "tkinter.messagebox",
        "--hidden-import",
        "tkinter.simpledialog",
        os.path.join(ROOT, "richang.py"),
    ]
    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print("PyInstaller 构建失败")
        return result.returncode
    exe = os.path.join(DIST_DIR, "RiChang.exe")
    if not os.path.isfile(exe):
        print("构建完成但未找到", exe)
        return 1
    print(exe)
    print(os.path.getsize(exe), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
