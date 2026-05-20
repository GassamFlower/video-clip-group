from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.data_root import bind_data_root, unbind_data_root
from app.workspaces_registry import resolve_data_root


class WorkspaceContextMiddleware(BaseHTTPMiddleware):
    """解析 X-Workspace，在 /api/* 请求周期内设置数据根目录。"""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path or ""
        if path.startswith("/api/workspaces"):
            return await call_next(request)
        if path.startswith("/api/"):
            slug = (request.headers.get("x-workspace") or "").strip() or "default"
            try:
                root = resolve_data_root(slug)
            except ValueError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=400)
            token = bind_data_root(root)
            try:
                return await call_next(request)
            finally:
                unbind_data_root(token)
        return await call_next(request)
