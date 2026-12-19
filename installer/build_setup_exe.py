"""用 Inno Setup 把 build/exe-dist/RiChang.exe 编译成单文件安装程序 dist/RiChang-Setup.exe。

用法：python installer/build_setup_exe.py [--iscc <ISCC.exe 路径>]
前置：先运行 python installer/build_exe.py 生成 RiChang.exe。
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import installer  # noqa: E402

ISS_PATH = os.path.join(HERE, "RiChang.iss")
EXE_PATH = os.path.join(ROOT, "build", "exe-dist", "RiChang.exe")
OUT_PATH = os.path.join(ROOT, "dist", "RiChang-Setup.exe")


def find_iscc(argv):
    candidates = []
    if "--iscc" in argv:
        candidates.append(argv[argv.index("--iscc") + 1])
    if os.environ.get("ISCC"):
        candidates.append(os.environ["ISCC"])
    found = shutil.which("ISCC")
    if found:
        candidates.append(found)
    local_appdata = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    for base in (
        os.path.join(local_appdata, "Programs", "Inno Setup 6"),
        r"C:\Program Files (x86)\Inno Setup 6",
        r"C:\Program Files\Inno Setup 6",
    ):
        candidates.append(os.path.join(base, "ISCC.exe"))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not os.path.isfile(EXE_PATH):
        print("缺少 build/exe-dist/RiChang.exe，请先运行：python installer/build_exe.py")
        return 1
    iscc = find_iscc(argv)
    if not iscc:
        print("未找到 Inno Setup 编译器 ISCC.exe，请安装 Inno Setup 6 或通过 --iscc 指定路径。")
        return 1
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    cmd = [iscc, f"/DMyAppVersion={installer.VERSION}", ISS_PATH]
    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print("Inno Setup 编译失败")
        return result.returncode
    if not os.path.isfile(OUT_PATH):
        print("编译完成但未找到", OUT_PATH)
        return 1
    print(OUT_PATH)
    print(os.path.getsize(OUT_PATH), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
