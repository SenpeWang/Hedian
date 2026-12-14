"""CUDA 动态库环境引导与清理工具."""

from __future__ import annotations

import glob
import os
import site
import sys


def setup_nvidia_ld_library_path() -> None:
    """将当前 Python 环境内的 nvidia site-packages lib 目录前置写入 LD_LIBRARY_PATH."""
    try:
        nv_root = os.path.join(
            sys.prefix,
            "lib",
            f"python{sys.version_info[0]}.{sys.version_info[1]}",
            "site-packages",
            "nvidia",
        )
        if not os.path.isdir(nv_root):
            for site_pkg in site.getsitepackages():
                candidate = os.path.join(site_pkg, "nvidia")
                if os.path.isdir(candidate):
                    nv_root = candidate
                    break
        nv_libs = glob.glob(os.path.join(nv_root, "*", "lib"))
        if nv_libs:
            current_ld = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = ":".join(nv_libs) + (":" + current_ld if current_ld else "")
    except Exception:
        pass


def clear_ld_library_path() -> None:
    """清理 LD_LIBRARY_PATH, 避免 nvidia pip 运行时库被 PyTorch 误链接."""
    if "LD_LIBRARY_PATH" in os.environ:
        del os.environ["LD_LIBRARY_PATH"]
