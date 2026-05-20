"""WebSocket：向所有连接广播进度与日志（工作线程通过 run_coroutine_threadsafe 投递）。"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import WebSocket

logger = logging.getLogger(__name__)


def _with_workspace(payload: dict[str, Any], workspace: Optional[str]) -> dict[str, Any]:
    if workspace:
        return {**payload, "workspace": workspace}
    return payload


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class WSManager:
    def __init__(self) -> None:
        self.connections: List[WebSocket] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.connections.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.connections:
            self.connections.remove(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if "timestamp" not in message:
            message = {**message, "timestamp": _iso()}
        data = json.dumps(message, ensure_ascii=False)
        dead: List[WebSocket] = []
        for conn in self.connections:
            try:
                await conn.send_text(data)
            except Exception:
                dead.append(conn)
        for conn in dead:
            self.disconnect(conn)

    def schedule_broadcast(self, message: dict[str, Any]) -> None:
        """从非 async 线程调用。"""
        if not self._loop or not self._loop.is_running():
            return
        try:
            fut = asyncio.run_coroutine_threadsafe(self.broadcast(message), self._loop)

            def _done(cb: asyncio.Future) -> None:
                exc = cb.exception()
                if exc:
                    logger.warning("ws broadcast failed", exc_info=exc)

            fut.add_done_callback(_done)
        except Exception as exc:
            logger.debug("schedule_broadcast failed: %s", exc)

    def log(
        self,
        task_id: str,
        message: str,
        level: str = "info",
        *,
        workspace: Optional[str] = None,
    ) -> None:
        self.schedule_broadcast(
            _with_workspace(
                {"type": "log", "task_id": task_id, "level": level, "message": message},
                workspace,
            )
        )

    def task_progress(
        self,
        task_id: str,
        status: str,
        progress: float,
        msg: str = "",
        *,
        workspace: Optional[str] = None,
    ) -> None:
        self.schedule_broadcast(
            _with_workspace(
                {
                    "type": "task_progress",
                    "task_id": task_id,
                    "status": status,
                    "progress": progress,
                    "message": msg,
                },
                workspace,
            )
        )

    def batch_progress(
        self,
        total: int,
        completed: int,
        failed: int,
        current_task: str,
        *,
        workspace: Optional[str] = None,
    ) -> None:
        self.schedule_broadcast(
            _with_workspace(
                {
                    "type": "batch_progress",
                    "total": total,
                    "completed": completed,
                    "failed": failed,
                    "current_task": current_task,
                },
                workspace,
            )
        )

    def files_changed(self, kinds: list[str], *, workspace: Optional[str] = None) -> None:
        """素材目录变更（上传/删除/入库），客户端可异步刷新列表，不必等上传 HTTP 收尾后再拉列表。"""
        if not kinds:
            return
        self.schedule_broadcast(
            _with_workspace({"type": "files_changed", "kinds": kinds}, workspace)
        )
