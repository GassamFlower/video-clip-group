"""
Windows 打包运行时的 DLL 搜索路径（PyInstaller one-dir / onefile）。

在导入 numpy / pydantic_core / ctranslate2 / faster_whisper / tokenizers 等原生扩展之前调用，
缓解：DLL load failed while importing _core。
"""

from __future__ import annotations

import os
import sys

_registered: bool = False


def _walk_native_dirs(top: str, max_depth: int, add_one) -> None:
    """仅用于 PyInstaller 解包目录：把含 .dll / .pyd 的目录加入 DLL 搜索。"""
    top = os.path.normpath(top)
    if not os.path.isdir(top):
        return
    top_prefix = top + os.sep
    try:
        for root, dirnames, filenames in os.walk(top):
            rel = root[len(top_prefix) :] if root.startswith(top_prefix) else ""
            depth = 0 if not rel else rel.count(os.sep) + 1
            if depth > max_depth:
                dirnames[:] = []
                continue
            low = [f.lower() for f in filenames]
            if any(f.endswith(".dll") or f.endswith(".pyd") for f in low):
                add_one(root)
    except OSError:
        pass


def add_windows_dll_search_paths_frozen() -> None:
    global _registered
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    if not hasattr(os, "add_dll_directory"):
        return
    if _registered:
        return

    roots: list[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(os.path.normpath(meipass))
    exe_dir = os.path.normpath(os.path.dirname(os.path.abspath(sys.executable)))
    roots.append(exe_dir)
    internal = os.path.join(exe_dir, "_internal")
    internal_n = os.path.normpath(internal) if os.path.isdir(internal) else ""
    if internal_n:
        roots.append(internal_n)

    seen: set[str] = set()
    path_extra: list[str] = []

    def add_one(d: str) -> None:
        d = os.path.normpath(d)
        if not d or d in seen or not os.path.isdir(d):
            return
        seen.add(d)
        path_extra.append(d)
        try:
            os.add_dll_directory(d)
        except (OSError, ValueError, AttributeError):
            pass

    for r in roots:
        add_one(r)
        try:
            with os.scandir(r) as it:
                for e in it:
                    if not e.is_dir():
                        continue
                    name = e.name.lower()
                    if name.endswith(".libs") or name in (
                        "numpy",
                        "numpy.libs",
                        "ctranslate2",
                        "av",
                        "tokenizers",
                        "pydantic_core",
                        "onnxruntime",
                        "scipy",
                        "scipy.libs",
                    ):
                        add_one(e.path)
        except OSError:
            pass

    # 只对解包目录深度扫描（勿对 exe 所在盘根递归）
    if meipass:
        _walk_native_dirs(os.path.normpath(meipass), max_depth=8, add_one=add_one)
    if internal_n:
        _walk_native_dirs(internal_n, max_depth=8, add_one=add_one)

    if path_extra:
        os.environ["PATH"] = os.pathsep.join(path_extra) + os.pathsep + os.environ.get("PATH", "")

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    _registered = True
