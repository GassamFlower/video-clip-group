"""当前 HTTP 请求对应的数据根目录（工作区），由中间件写入 ContextVar。"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Optional

_data_root: ContextVar[Optional[str]] = ContextVar("vcg_data_root", default=None)


def get_data_root() -> str:
    v = _data_root.get()
    if v is None:
        import task_core

        return task_core.BASE_DIR
    return v


def bind_data_root(value: str) -> Any:
    return _data_root.set(value)


def unbind_data_root(token: Any) -> None:
    _data_root.reset(token)
