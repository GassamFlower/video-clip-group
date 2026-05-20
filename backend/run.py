"""开发启动：uvicorn main:app"""
import os
import sys

# 确保从 backend 目录加载 main
_backend = os.path.dirname(os.path.abspath(__file__))
os.chdir(_backend)
if _backend not in sys.path:
    sys.path.insert(0, _backend)


def _log_asr_local_model_status() -> None:
    base = os.path.dirname(_backend)
    model_root = os.environ.get("VIDEOCLIPGROUP_WHISPER_MODEL_DIR", "").strip()
    if not model_root:
        p1 = os.path.join(base, "models", "faster-whisper")
        p2 = os.path.join(base, "models", "fw-models")
        model_root = p1 if os.path.isdir(p1) else p2
    names = ("tiny", "base", "small", "medium", "large-v3")
    print(f"[ASR] 本地模型根目录: {model_root}")
    for name in names:
        direct_ok = os.path.isfile(os.path.join(model_root, name, "model.bin"))
        hub_root = os.path.join(model_root, f"models--systran--faster-whisper-{name}", "snapshots")
        hub_ok = False
        if os.path.isdir(hub_root):
            try:
                for child in os.listdir(hub_root):
                    if os.path.isfile(os.path.join(hub_root, child, "model.bin")):
                        hub_ok = True
                        break
            except Exception:
                hub_ok = False
        mark = "READY" if (direct_ok or hub_ok) else "MISS"
        src = f"{name}" if direct_ok else (f"hf-cache:{name}" if hub_ok else f"{name}")
        print(f"[ASR] {mark:>5} {src}")


if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    import uvicorn

    _log_asr_local_model_status()
    port = int(os.environ.get("VIDEOCLIPGROUP_PORT", os.environ.get("PORT", "3000")))
    _host = (os.environ.get("VIDEOCLIPGROUP_HOST") or "0.0.0.0").strip()
    _kw = {"host": _host, "port": port, "reload": False}
    try:
        import httptools  # noqa: F401

        _kw["http"] = "httptools"
    except ImportError:
        pass
    uvicorn.run("main:app", **_kw)
