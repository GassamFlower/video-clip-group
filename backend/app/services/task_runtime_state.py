"""任务运行态（渲染/ASR 进度与结果）：内存 + JSON 落盘，刷新页面后仍可从 GET /tasks 恢复。"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from typing import Any, Optional


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class TaskRuntimeStore:
    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._by_id: dict[str, dict[str, Any]] = {}
        self._timer: Optional[threading.Timer] = None
        self._timer_lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self._path):
            return
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw = data.get("tasks") if isinstance(data, dict) else None
            if isinstance(raw, dict):
                self._by_id = {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            self._by_id = {}

    def _persist_payload(self, snapshot: dict[str, dict[str, Any]]) -> None:
        parent = os.path.dirname(self._path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "tasks": snapshot}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self._path)

    def _flush(self) -> None:
        with self._lock:
            snap = {k: dict(v) for k, v in self._by_id.items()}
        try:
            self._persist_payload(snap)
        except Exception:
            pass

    def _schedule_save(self, *, force: bool) -> None:
        if force:
            with self._timer_lock:
                if self._timer is not None:
                    self._timer.cancel()
                    self._timer = None
            self._flush()
            return
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()

            def _fire() -> None:
                with self._timer_lock:
                    self._timer = None
                self._flush()

            t = threading.Timer(1.2, _fire)
            t.daemon = True
            self._timer = t
            t.start()

    def get(self, task_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            if str(task_id) not in self._by_id:
                return None
            return dict(self._by_id[str(task_id)])

    def record_progress(self, task_id: str, status: str, progress: float, msg: str = "") -> None:
        tid = str(task_id)
        if tid == "batch":
            return
        force = status in ("completed", "failed", "skipped", "queued")
        try:
            prog = max(0.0, min(100.0, float(progress)))
        except (TypeError, ValueError):
            prog = 0.0
        msg_s = str(msg or "")
        with self._lock:
            cur = dict(self._by_id.get(tid, {}))
            cur["status"] = status
            cur["progress"] = prog
            cur["message"] = msg_s
            cur["updated_at"] = _iso_now()
            if status == "completed":
                cur["output_path"] = msg_s
                cur["error_message"] = ""
            elif status == "failed":
                cur["error_message"] = msg_s
            elif status == "skipped":
                cur["error_message"] = ""
            self._by_id[tid] = cur
        self._schedule_save(force=force)

    def reset_task(self, task_id: str) -> None:
        tid = str(task_id)
        with self._lock:
            self._by_id.pop(tid, None)
        self._schedule_save(force=True)

    def clear(self) -> None:
        with self._lock:
            self._by_id.clear()
        self._schedule_save(force=True)
