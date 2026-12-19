"""运行时路径：兼容源码运行与 PyInstaller 冻结 exe。

- data_dir()：可写数据目录（config.json、watchdog.log）——冻结 exe 放在 exe 所在目录，源码运行时为项目目录
- resource_dir()：只读资源目录（static 等）——冻结时为 PyInstaller 临时解包目录，源码运行时为项目目录
"""
import os
import sys


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def data_dir():
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir():
    return getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
