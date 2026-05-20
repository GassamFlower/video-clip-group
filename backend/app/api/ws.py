from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.data_root import bind_data_root, unbind_data_root
from app.workspaces_registry import resolve_data_root

router = APIRouter()


@router.websocket("/tasks")
async def websocket_tasks(websocket: WebSocket) -> None:
    # WebSocket 不能带自定义 Header 时，用查询参数 workspace= 与 REST 的 X-Workspace 对齐
    slug = (websocket.query_params.get("workspace") or "").strip() or "default"
    try:
        root = resolve_data_root(slug)
    except ValueError:
        await websocket.close(code=1008)
        return
    token = bind_data_root(root)
    ws_manager = websocket.app.state.ws_manager
    try:
        await ws_manager.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            ws_manager.disconnect(websocket)
    finally:
        unbind_data_root(token)
