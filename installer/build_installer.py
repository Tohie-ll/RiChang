"""构建 Windows 安装包 dist/RiChang-Setup-<VERSION>.zip（纯标准库）。

用法：python installer/build_installer.py [--out-dir <输出目录>]
"""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import installer  # noqa: E402

INSTALLER_FILES = ["install.bat", "uninstall.bat", "installer.py"]
APP_FILES = [
    "README.md",
    "config.example.json",
    "启动悬浮挂件.bat",
    "crashlog.py",
    "deepseek.py",
    "paths.py",
    "pricing.py",
    "richang.py",
    "server.py",
    "usage_tracker.py",
    "watchdog.py",
    "widget.py",
]
APP_DIRS = ["static"]
SKIP_NAMES = {"config.json", "watchdog.log", "__pycache__"}


def build(out_dir):
    name = f"RiChang-Setup-{installer.VERSION}"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, name + ".zip")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in INSTALLER_FILES:
            z.write(os.path.join(HERE, f), f"{name}/{f}")
        for f in APP_FILES:
            if f in SKIP_NAMES:
                continue
            src = os.path.join(ROOT, f)
            if not os.path.isfile(src):
                raise SystemExit(f"缺少文件：{src}")
            z.write(src, f"{name}/app/{f}")
        for d in APP_DIRS:
            for f in sorted(os.listdir(os.path.join(ROOT, d))):
                if f in SKIP_NAMES:
                    continue
                src = os.path.join(ROOT, d, f)
                if os.path.isfile(src):
                    z.write(src, f"{name}/app/{d}/{f}")
    return out_path


if __name__ == "__main__":
    out_dir = os.path.join(ROOT, "dist")
    if "--out-dir" in sys.argv:
        out_dir = sys.argv[sys.argv.index("--out-dir") + 1]
    path = build(out_dir)
    print(path)
    print(os.path.getsize(path), "bytes")
