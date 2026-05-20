# PyInstaller runtime hook：在任何业务代码 import 之前执行。
import os
import sys


def _fallback_minimal() -> None:
    if not hasattr(os, "add_dll_directory"):
        return
    extra: list[str] = []
    for d in (
        getattr(sys, "_MEIPASS", None),
        os.path.dirname(os.path.abspath(sys.executable)),
        os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "_internal"),
    ):
        if not d or not os.path.isdir(d):
            continue
        d = os.path.normpath(d)
        extra.append(d)
        try:
            os.add_dll_directory(d)
        except (OSError, ValueError, AttributeError):
            pass
    if extra:
        os.environ["PATH"] = os.pathsep.join(extra) + os.pathsep + os.environ.get("PATH", "")


def _run() -> None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import win_runtime

        win_runtime.add_windows_dll_search_paths_frozen()
    except Exception:
        _fallback_minimal()


_run()
