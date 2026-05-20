from __future__ import annotations

import os

import task_core
from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field
from utils import setup_project_dirs

from app.workspaces_registry import (
    ensure_registry_file,
    load_registry,
    remove_workspace,
    save_registry,
    validate_new_slug,
)

router = APIRouter()


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    slug: str = Field(..., min_length=2, max_length=62)


class WorkspaceDeleteBody(BaseModel):
    """删除工作区须携带口令；默认与内网约定一致，可通过环境变量覆盖。"""

    password: str = Field(default="", description="删除口令")


def _expected_workspace_delete_password() -> str:
    return (os.environ.get("VIDEOCLIPGROUP_WORKSPACE_DELETE_PASSWORD") or "admin123").strip()


@router.get("")
async def list_workspaces() -> dict:
    ensure_registry_file()
    return load_registry()


@router.post("")
async def create_workspace(body: WorkspaceCreate) -> dict:
    ensure_registry_file()
    slug = validate_new_slug(body.slug)
    data = load_registry()
    raw_items = data.get("items")
    items: list = raw_items if isinstance(raw_items, list) else []
    for it in items:
        if isinstance(it, dict) and str(it.get("slug", "")).strip().lower() == slug:
            raise HTTPException(status_code=400, detail="该 slug 已存在")
    root = os.path.join(task_core.BASE_DIR, "workspaces", slug)
    if os.path.exists(root) and not os.path.isdir(root):
        raise HTTPException(status_code=400, detail="目标路径已存在且不是目录")
    setup_project_dirs(root)
    items.append({"slug": slug, "name": body.name.strip()})
    data["items"] = items
    save_registry(data)
    return {"ok": True, "slug": slug, "name": body.name.strip(), "path": root}


@router.delete("/{slug}")
async def delete_workspace(
    slug: str,
    body: WorkspaceDeleteBody = Body(...),
) -> dict:
    """删除工作区：从注册表移除并删除 workspaces/{slug}/ 目录。须校验删除口令。审计见 config/workspace_deletions.log。"""
    if (body.password or "").strip() != _expected_workspace_delete_password():
        raise HTTPException(status_code=403, detail="删除口令错误")
    try:
        info = remove_workspace(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"已从注册表移除，但删除目录失败（请检查占用权限后手动删目录）: {exc}",
        ) from exc
    return {"ok": True, **info}
