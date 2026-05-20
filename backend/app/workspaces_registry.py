"""工作区注册表（多人分类）：slug → 独立目录 workspaces/{slug}/。"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
from datetime import datetime, timezone
from typing import Any

import task_core

_log = logging.getLogger("vcg.workspace")

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{0,61}[a-z0-9])?$")


def registry_path() -> str:
    return os.path.join(task_core.BASE_DIR, "config", "workspaces.json")


def default_registry() -> dict[str, Any]:
    return {"version": 1, "items": [{"slug": "default", "name": "默认（主目录）"}]}


def load_registry() -> dict[str, Any]:
    p = registry_path()
    if not os.path.isfile(p):
        return default_registry()
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return default_registry()
        items = data.get("items")
        if not isinstance(items, list) or not items:
            return default_registry()
        return data
    except Exception:
        return default_registry()


def save_registry(data: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(registry_path()), exist_ok=True)
    with open(registry_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ensure_registry_file() -> None:
    p = registry_path()
    if not os.path.isfile(p):
        save_registry(default_registry())


def list_slugs() -> set[str]:
    data = load_registry()
    slugs: set[str] = set()
    for it in data.get("items", []):
        if isinstance(it, dict) and it.get("slug"):
            slugs.add(str(it["slug"]).strip())
    if not slugs:
        slugs.add("default")
    return slugs


def resolve_data_root(slug: str) -> str:
    """根据 slug 返回任务/素材/输出所用目录；未知 slug 抛 ValueError。"""
    ensure_registry_file()
    s = (slug or "").strip() or "default"
    if s == "default":
        return task_core.BASE_DIR
    if s not in list_slugs():
        raise ValueError(f"未知工作区: {s}")
    return os.path.join(task_core.BASE_DIR, "workspaces", s)


def validate_new_slug(slug: str) -> str:
    s = (slug or "").strip().lower()
    if s == "default":
        raise ValueError("slug 不能为 default")
    if not _SLUG_RE.match(s):
        raise ValueError("slug 须为 2–62 位小写字母、数字、连字符或下划线，且不能以符号结尾")
    return s


def workspace_deletion_log_path() -> str:
    """工作区删除审计日志（JSON Lines），与 tasks.csv 同处 config 下。"""
    return os.path.join(task_core.BASE_DIR, "config", "workspace_deletions.log")


def append_workspace_deletion_log(entry: dict[str, Any]) -> None:
    """追加一行 JSON；同时打一条标准日志便于 journal / 控制台检索。"""
    row = dict(entry)
    row["ts"] = datetime.now(timezone.utc).isoformat()
    p = workspace_deletion_log_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    line = json.dumps(row, ensure_ascii=False) + "\n"
    with open(p, "a", encoding="utf-8") as f:
        f.write(line)
    slug = row.get("slug", "?")
    phase = row.get("phase", "?")
    _log.warning("workspace_deletion %s slug=%s", phase, slug)


def remove_workspace(slug: str) -> dict[str, Any]:
    """
    从注册表移除工作区并删除 workspaces/{slug}/ 目录（若存在）。
    不可删除 default。成功返回 {slug, name, path, tree_deleted}。
    """
    s = (slug or "").strip().lower()
    if s == "default":
        raise ValueError("不能删除默认工作区 default")
    ensure_registry_file()
    data = load_registry()
    raw = data.get("items")
    items = [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
    removed_name = ""
    new_items: list[dict[str, Any]] = []
    found = False
    for it in items:
        sl = str(it.get("slug", "")).strip().lower()
        if sl == s:
            found = True
            removed_name = str(it.get("name") or "").strip()
            continue
        new_items.append(it)
    if not found:
        raise ValueError(f"工作区不存在: {s}")
    root = os.path.join(task_core.BASE_DIR, "workspaces", s)
    root_abs = os.path.abspath(root)
    append_workspace_deletion_log(
        {
            "phase": "delete_requested",
            "slug": s,
            "name": removed_name,
            "path": root_abs,
        }
    )
    data["items"] = new_items
    save_registry(data)
    tree_deleted = False
    try:
        if os.path.isdir(root):
            shutil.rmtree(root)
            tree_deleted = True
        append_workspace_deletion_log(
            {
                "phase": "delete_completed",
                "slug": s,
                "name": removed_name,
                "path": root_abs,
                "tree_deleted": tree_deleted,
            }
        )
    except Exception as exc:
        append_workspace_deletion_log(
            {
                "phase": "delete_filesystem_error",
                "slug": s,
                "name": removed_name,
                "path": root_abs,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
        raise
    return {"slug": s, "name": removed_name, "path": root_abs, "tree_deleted": tree_deleted}
