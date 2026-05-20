"""
Web 服务统一入口（开发 / PyInstaller 打包后均可用）。

- 开发：在项目根目录执行  python backend/web_entry.py
- 打包：由 VideoClipGroupWeb.spec 生成 exe，数据目录为 exe 所在目录

打包后若双击 exe 闪退：同目录会生成 VideoClipGroupWeb_error.log；
也可运行「START_WEB_DEBUG.bat」在命令行里看报错。
"""
from __future__ import annotations

import os
import sys
import threading
import traceback

# 打包后尽早注册 DLL 目录（runtime hook 也会做一层；此处再保险）
if getattr(sys, "frozen", False) and sys.platform == "win32":
    try:
        import win_runtime

        win_runtime.add_windows_dll_search_paths_frozen()
    except Exception:
        pass


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here)


def _write_fatal_log(base: str, text: str) -> str:
    path = os.path.join(base, "VideoClipGroupWeb_error.log")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        path = ""
    return path


def _notify_fatal(base: str, title: str, text: str) -> None:
    log_path = _write_fatal_log(base, text)
    msg = "启动失败。\n\n"
    if log_path:
        msg += f"详情已写入（与 exe 同目录）:\n{log_path}\n\n"
    tail = text[-1800:] if len(text) > 1800 else text
    msg += tail
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg[:3200], title, 0x10)
        except Exception:
            pass


def _log_asr_local_model_status(base: str) -> None:
    """
    启动时打印离线 ASR 模型可用性，便于内网环境快速定位“为何还在联网下载”。
    """
    model_root = os.environ.get("VIDEOCLIPGROUP_WHISPER_MODEL_DIR", "").strip()
    if not model_root:
        p1 = os.path.join(base, "models", "faster-whisper")
        p2 = os.path.join(base, "models", "fw-models")
        model_root = p1 if os.path.isdir(p1) else p2
    names = ("tiny", "base", "small", "medium", "large-v3")
    print(f"[ASR] 本地模型根目录: {model_root}")
    for name in names:
        direct = os.path.join(model_root, name)
        direct_ok = os.path.isfile(os.path.join(direct, "model.bin"))
        # 兼容 huggingface hub 缓存形态：models--systran--faster-whisper-<name>/snapshots/<hash>/model.bin
        hub_root = os.path.join(model_root, f"models--systran--faster-whisper-{name}", "snapshots")
        hub_ok = False
        if os.path.isdir(hub_root):
            try:
                for child in os.listdir(hub_root):
                    p = os.path.join(hub_root, child, "model.bin")
                    if os.path.isfile(p):
                        hub_ok = True
                        break
            except Exception:
                hub_ok = False
        mark = "READY" if (direct_ok or hub_ok) else "MISS"
        src = f"{name}" if direct_ok else (f"hf-cache:{name}" if hub_ok else f"{name}")
        print(f"[ASR] {mark:>5} {src}")


def main() -> None:
    base = _base_dir()
    os.chdir(base)
    os.environ.setdefault("VIDEOCLIPGROUP_BASE_DIR", base)
    backend_dir = os.path.join(base, "backend")
    if backend_dir not in sys.path:
        # 关键：必须让 backend/main.py 优先于 src/main.py，避免 `from main import app` 命中错误模块
        sys.path.insert(0, backend_dir)
    if not getattr(sys, "frozen", False):
        src_dir = os.path.join(base, "src")
        if src_dir not in sys.path:
            sys.path.insert(1, src_dir)
    # 须在 numpy / pydantic / faster_whisper 等之前注册 DLL 目录（打包 exe）
    from win_runtime import add_windows_dll_search_paths_frozen

    add_windows_dll_search_paths_frozen()
    _log_asr_local_model_status(base)

    port = int(os.environ.get("VIDEOCLIPGROUP_PORT", os.environ.get("PORT", "3000")))
    open_browser = os.environ.get("VIDEOCLIPGROUP_OPEN_BROWSER", "1").strip() not in ("0", "false", "no")

    def _open_browser() -> None:
        import time
        import webbrowser

        time.sleep(1.6)
        webbrowser.open(f"http://127.0.0.1:{port}/")

    if open_browser:
        threading.Thread(target=_open_browser, daemon=True).start()

    # 打包 exe 时让 PyInstaller 把 ffmpeg-python 打进包（构建环境须已: pip install ffmpeg-python）
    if getattr(sys, "frozen", False):
        import ffmpeg  # noqa: F401

    import uvicorn
    from main import app

    _host = (os.environ.get("VIDEOCLIPGROUP_HOST") or "0.0.0.0").strip()
    _kw = {"host": _host, "port": port, "reload": False, "log_level": "info"}
    try:
        import httptools  # noqa: F401

        _kw["http"] = "httptools"
    except ImportError:
        pass
    uvicorn.run(app, **_kw)


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    try:
        main()
    except BaseException:
        base = _base_dir()
        tb = traceback.format_exc()
        _notify_fatal(base, "VideoClipGroup Web", tb)
        _stdin = sys.stdin
        if getattr(sys, "frozen", False) or (_stdin is not None and _stdin.isatty()):
            try:
                input("\n按回车键关闭窗口…")
            except Exception:
                pass
        sys.exit(1)
