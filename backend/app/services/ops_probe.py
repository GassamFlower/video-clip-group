"""运维探针：健康检查、就绪探测、基础指标（仅标准库）。"""
from __future__ import annotations

import os
import shutil
import sys
import time
from typing import Any, Optional

import task_core
from app.data_root import get_data_root
from utils import load_settings
from video_engine import _find_ffmpeg  # type: ignore

_DEFAULT_WS_DELETE_PW = "admin123"
_MIN_DISK_FREE_GB = float(os.environ.get("VIDEOCLIPGROUP_MIN_DISK_FREE_GB", "1"))


def _env_flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _frontend_dist_ok(base_dir: str) -> bool:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        candidates = []
        if meipass:
            candidates.append(os.path.join(meipass, "frontend", "dist", "index.html"))
        candidates.append(os.path.join(base_dir, "_internal", "frontend", "dist", "index.html"))
        candidates.append(os.path.join(base_dir, "frontend", "dist", "index.html"))
        return any(os.path.isfile(p) for p in candidates)
    return os.path.isfile(os.path.join(base_dir, "frontend", "dist", "index.html"))


def collect_security_warnings() -> list[str]:
    warnings: list[str] = []
    pw = (os.environ.get("VIDEOCLIPGROUP_WORKSPACE_DELETE_PASSWORD") or "").strip()
    if not pw or pw == _DEFAULT_WS_DELETE_PW:
        warnings.append(
            "工作区删除口令仍为默认值或未设置；生产请设置 VIDEOCLIPGROUP_WORKSPACE_DELETE_PASSWORD"
        )
    if _env_flag("VIDEOCLIPGROUP_ALLOW_LAN"):
        cors = (os.environ.get("VIDEOCLIPGROUP_CORS_ORIGINS") or "").strip()
        if not cors:
            warnings.append(
                "已开启 VIDEOCLIPGROUP_ALLOW_LAN 且未限制 CORS 来源；仅建议内网可信环境使用"
            )
    host = (os.environ.get("VIDEOCLIPGROUP_HOST") or "0.0.0.0").strip()
    if host in ("0.0.0.0", "::"):
        warnings.append(
            "服务监听所有网卡；公网暴露请前置防火墙或反代，并勿使用默认删除口令"
        )
    return warnings


def liveness_payload() -> dict[str, Any]:
    return {"status": "ok", "service": "videoclipgroup"}


def readiness_payload(
    *,
    base_dir: str,
    started_at: float,
    active_jobs: int = 0,
) -> dict[str, Any]:
    checks: dict[str, bool] = {}
    reasons: list[str] = []

    checks["ffmpeg"] = bool(_find_ffmpeg())
    if not checks["ffmpeg"]:
        reasons.append("未找到 FFmpeg")

    checks["frontend_dist"] = _frontend_dist_ok(base_dir)
    if not checks["frontend_dist"]:
        reasons.append("未找到 frontend/dist/index.html，请先 npm run build")

    try:
        _total, _used, free = shutil.disk_usage(get_data_root())
        free_gb = free / (1024**3)
        checks["disk_space"] = free_gb >= _MIN_DISK_FREE_GB
        if not checks["disk_space"]:
            reasons.append(f"数据盘剩余空间不足 {free_gb:.2f} GB（阈值 {_MIN_DISK_FREE_GB} GB）")
    except Exception as exc:
        checks["disk_space"] = False
        reasons.append(f"无法读取磁盘空间: {exc}")

    cfg_path = os.path.join(get_data_root(), "config", "tasks.csv")
    checks["tasks_csv"] = os.path.isfile(cfg_path)
    if not checks["tasks_csv"]:
        reasons.append("当前工作区缺少 config/tasks.csv（新建任务后会生成）")

    ready = checks["ffmpeg"] and checks["frontend_dist"] and checks["disk_space"]
    return {
        "ready": ready,
        "checks": checks,
        "reasons": reasons,
        "uptime_sec": round(max(0.0, time.time() - started_at), 1),
        "active_jobs": active_jobs,
        "security_warnings": collect_security_warnings(),
    }


def metrics_payload(
    *,
    base_dir: str,
    started_at: float,
    active_jobs: int = 0,
) -> dict[str, Any]:
    root = get_data_root()
    total, _used, free = shutil.disk_usage(root)
    ffmpeg_path = _find_ffmpeg() or ""
    cfg = load_settings(task_core.BASE_DIR)
    asr_device = (os.environ.get("VIDEOCLIPGROUP_ASR_DEVICE") or "").strip() or "(auto)"

    return {
        "uptime_sec": round(max(0.0, time.time() - started_at), 1),
        "active_jobs": active_jobs,
        "cpu_count": max(1, os.cpu_count() or 1),
        "disk_total_gb": round(total / (1024**3), 2),
        "disk_free_gb": round(free / (1024**3), 2),
        "data_root": os.path.realpath(root),
        "base_dir": os.path.realpath(base_dir),
        "ffmpeg_found": bool(ffmpeg_path),
        "python_version": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "allow_lan": _env_flag("VIDEOCLIPGROUP_ALLOW_LAN"),
        "listen_host": (os.environ.get("VIDEOCLIPGROUP_HOST") or "0.0.0.0").strip(),
        "listen_port": int(os.environ.get("VIDEOCLIPGROUP_PORT", os.environ.get("PORT", "3000"))),
        "asr_device_env": asr_device,
        "has_asr_section": cfg.has_section("asr"),
        "security_warning_count": len(collect_security_warnings()),
    }
