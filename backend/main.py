"""
VideoClipGroup Web API 入口。
运行：在 backend 目录下执行 `python run.py` 或 `uvicorn main:app --host 0.0.0.0 --port 3000`
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from contextlib import asynccontextmanager

try:
    from multiprocessing import freeze_support

    freeze_support()
except ImportError:
    pass

# 项目根：开发态为 backend 的上一级；PyInstaller 打包态为 exe 所在目录（与 task_core 一致）
def _resolve_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    _backend_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(_backend_dir)


_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE_DIR = _resolve_base_dir()
# 打包后业务模块在 PyInstaller 归档内；勿把 exe 同级的 src 插到最前，否则会遮蔽归档且漏掉三方可执行依赖
if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(_BASE_DIR, "src"))


def _resolve_frontend_dist(base_dir: str) -> str:
    """
    前端构建产物目录（须含 index.html）。
    开发 / 旧版打包：{base_dir}/frontend/dist
    PyInstaller 6 onedir：常在 sys._MEIPASS 或 {base_dir}/_internal/frontend/dist（与 exe 同级的 _internal）
    """
    candidates = [os.path.join(base_dir, "frontend", "dist")]
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.insert(0, os.path.join(meipass, "frontend", "dist"))
        candidates.insert(0, os.path.join(base_dir, "_internal", "frontend", "dist"))
    for p in candidates:
        if os.path.isfile(os.path.join(p, "index.html")):
            return p
    return os.path.join(base_dir, "frontend", "dist")


def _listen_port() -> int:
    return int(os.environ.get("VIDEOCLIPGROUP_PORT", os.environ.get("PORT", "3000")))


from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware

from app.api import config, files, system, tasks, workspaces, ws
from app.api.auth import router as auth_router
from app.services.task_runner import TaskRunner
from app.services.ws_manager import WSManager
from app.workspace_middleware import WorkspaceContextMiddleware
from app.workspaces_registry import ensure_registry_file
from utils import setup_project_dirs


class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.started_at = time.time()
    setup_project_dirs(_BASE_DIR)
    ensure_registry_file()
    ws_manager = WSManager()
    ws_manager.set_loop(asyncio.get_running_loop())
    app.state.ws_manager = ws_manager
    app.state.runtime_stores_by_root = {}
    app.state.task_runner = TaskRunner(ws_manager)
    p = _listen_port()
    host_hint = (os.environ.get("VIDEOCLIPGROUP_HOST") or "0.0.0.0").strip()
    print(f"[VideoClipGroup] API: http://127.0.0.1:{p}/docs  （局域网请用本机 IP:{p}）")
    print(f"[VideoClipGroup] 安装/默认数据目录: {_BASE_DIR}  监听: {host_hint}:{p}")
    yield


app = FastAPI(title="VideoClipGroup API", version="2.0", lifespan=lifespan)

# 响应压缩（静态资源与较大 JSON）
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(_SecurityHeadersMiddleware)

_trusted = (os.environ.get("VIDEOCLIPGROUP_TRUSTED_HOSTS") or "").strip()
if _trusted:
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    _hosts = [x.strip() for x in _trusted.split(",") if x.strip()]
    if _hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=_hosts)

_cors = (os.environ.get("VIDEOCLIPGROUP_CORS_ORIGINS") or "").strip()
if _cors == "*":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
elif _cors:
    _origins = [x.strip() for x in _cors.split(",") if x.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    # 默认仅允许本机；局域网访问可设 VIDEOCLIPGROUP_ALLOW_LAN=1 或 VIDEOCLIPGROUP_CORS_ORIGINS=*
    _lan = (os.environ.get("VIDEOCLIPGROUP_ALLOW_LAN") or "").strip().lower() in ("1", "true", "yes", "on")
    # 内网多人用主机名访问时 Origin 形如 http://FILE-SERVER:3000，仅匹配 IP 会导致上传等预检失败
    _origin_re = (
        r"https?://[^/?#]+$"
        if _lan
        else r"https?://(127\.0\.0\.1|localhost)(:\d+)?$"
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=_origin_re,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.add_middleware(WorkspaceContextMiddleware)

app.include_router(tasks.router, prefix="/api/tasks", tags=["tasks"])
app.include_router(files.router, prefix="/api/files", tags=["files"])
app.include_router(config.router, prefix="/api/config", tags=["config"])
app.include_router(system.router, prefix="/api/system", tags=["system"])
app.include_router(workspaces.router, prefix="/api/workspaces", tags=["workspaces"])
app.include_router(ws.router, prefix="/ws", tags=["websocket"])
app.include_router(auth_router)  # /api/auth/*

# ── 标准化错误响应 ──────────────────────────────────────────


@app.exception_handler(404)
async def not_found(request: Request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=404, content={"success": False, "detail": "请求的资源不存在"})


@app.exception_handler(500)
async def server_error(request: Request, exc):
    import traceback
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=500, content={"success": False, "detail": "服务器内部错误，请稍后重试"})


# ── 前端静态文件 ────────────────────────────────────────────
_FRONTEND_DIST = _resolve_frontend_dist(_BASE_DIR)
if os.path.isdir(_FRONTEND_DIST) and os.path.isfile(os.path.join(_FRONTEND_DIST, "index.html")):
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
