"""子进程入口：隔离执行 ASR / 单任务渲染，便于主进程 terminate 随时中止。"""
from __future__ import annotations

import os
import sys
import traceback
from typing import Any, Dict


def _bootstrap_paths(data_root: str) -> None:
    os.environ["VIDEOCLIPGROUP_BASE_DIR"] = data_root
    if getattr(sys, "frozen", False):
        return
    src = os.path.join(data_root, "src")
    if os.path.isdir(src) and src not in sys.path:
        sys.path.insert(0, src)


def _put(q: Any, kind: str, payload: Any) -> None:
    try:
        q.put((kind, payload))
    except Exception:
        pass


def run_asr_in_subprocess(row: Dict[str, Any], data_root: str, q: Any) -> None:
    _bootstrap_paths(data_root)
    try:
        import task_core

        def log(msg: str) -> None:
            _put(q, "log", str(msg))

        r = task_core.run_asr_only(row, base_dir=data_root, log=log)
        _put(q, "done", r)
    except BaseException as exc:
        _put(q, "err", f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")


def run_render_in_subprocess(row: Dict[str, Any], data_root: str, q: Any) -> None:
    _bootstrap_paths(data_root)
    try:
        import task_core

        def log(msg: str) -> None:
            _put(q, "log", str(msg))

        r = task_core.run_single_task(row, base_dir=data_root, log=log)
        _put(q, "done", r)
    except BaseException as exc:
        _put(q, "err", f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")
