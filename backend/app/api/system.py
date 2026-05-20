from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from typing import Any, Optional

import task_core
from app.data_root import get_data_root
from app.models.schemas import StoragePathsResponse, SystemStatus
from app.services.ops_probe import liveness_payload, metrics_payload, readiness_payload
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from video_engine import (  # type: ignore
    _find_ffmpeg,
    detect_encoder_capabilities,
    pick_video_encoder,
)
from utils import load_settings

router = APIRouter()


def _started_at(request: Request) -> float:
    return float(getattr(request.app.state, "started_at", 0.0) or time.time())


def _active_jobs(request: Request) -> int:
    runner = getattr(request.app.state, "task_runner", None)
    if runner is None:
        return 0
    return int(getattr(runner, "active_job_count", lambda: 0)())


def _base_dir() -> str:
    return task_core.BASE_DIR


@router.get("/health")
async def health() -> dict[str, Any]:
    """存活探针：进程在跑即 200（负载均衡 / 监控用）。"""
    body = liveness_payload()
    body["security_warnings"] = readiness_payload(
        base_dir=_base_dir(),
        started_at=time.time(),
    )["security_warnings"]
    return body


@router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    """就绪探针：FFmpeg、前端静态资源、磁盘空间等。"""
    return readiness_payload(
        base_dir=_base_dir(),
        started_at=_started_at(request),
        active_jobs=_active_jobs(request),
    )


@router.get("/metrics")
async def metrics(request: Request) -> dict[str, Any]:
    """基础运行指标（JSON）；外置 Prometheus 可用脚本定期抓取此接口。"""
    return metrics_payload(
        base_dir=_base_dir(),
        started_at=_started_at(request),
        active_jobs=_active_jobs(request),
    )


def _smb_display_fields() -> tuple[str, str, str]:
    """VIDEOCLIPGROUP_SMB_* 环境变量，供设置页结构化展示。"""
    smb_unc = (os.environ.get("VIDEOCLIPGROUP_SMB_UNC") or "").strip()
    smb_type = (os.environ.get("VIDEOCLIPGROUP_SMB_SHARE_TYPE") or "").strip()
    smb_local = (os.environ.get("VIDEOCLIPGROUP_SMB_SERVER_PATH") or "").strip()
    if smb_unc and not smb_type:
        smb_type = "SMB（Windows 文件共享）"
    return smb_unc, smb_type, smb_local


@router.get("/storage-paths", response_model=StoragePathsResponse)
async def storage_paths(request: Request) -> StoragePathsResponse:
    """
    返回当前工作区数据目录的绝对路径，便于内网剪辑在 Web 上「看到服务器上放哪」。
    可选：VIDEOCLIPGROUP_UNC_HINT 纯文案；VIDEOCLIPGROUP_SMB_UNC / _SHARE_TYPE /
    _SERVER_PATH 结构化展示局域网共享（见部署文档）。
    """
    slug = (request.headers.get("x-workspace") or "").strip() or "default"
    root = os.path.realpath(get_data_root())
    unc = (os.environ.get("VIDEOCLIPGROUP_UNC_HINT") or "").strip()
    smb_unc, smb_type, smb_local = _smb_display_fields()
    return StoragePathsResponse(
        workspace_slug=slug,
        data_root=root,
        inputs=os.path.join(root, "inputs"),
        inputs_videos=os.path.join(root, "inputs", "videos"),
        inputs_stickers=os.path.join(root, "inputs", "stickers"),
        inputs_subtitles=os.path.join(root, "inputs", "subtitles"),
        outputs=os.path.join(root, "outputs"),
        config=os.path.join(root, "config"),
        temp=os.path.join(root, "temp"),
        unc_access_hint=unc,
        smb_unc=smb_unc,
        smb_share_type=smb_type,
        smb_server_path=smb_local,
    )


class OpenFolderBody(BaseModel):
    path: Optional[str] = None
    select_file: bool = False


def _safe_resolve(p: str) -> str:
    """Reject paths that escape the project base via realpath/commonpath check."""
    base = os.path.realpath(get_data_root())
    target = os.path.realpath(p)
    try:
        common = os.path.commonpath([base, target])
    except ValueError:
        raise HTTPException(status_code=400, detail="路径不在项目目录内")
    if os.path.normcase(common) != os.path.normcase(base):
        raise HTTPException(status_code=400, detail="路径越界，仅允许打开项目目录下的文件")
    return target


@router.post("/open-folder")
async def open_folder(body: OpenFolderBody) -> dict:
    """打开本机资源管理器到指定文件/目录。仅在桌面会话下生效。"""
    raw = (body.path or "").strip()
    target = _safe_resolve(raw) if raw else os.path.realpath(get_data_root())
    if not os.path.exists(target):
        raise HTTPException(status_code=404, detail="目标不存在")

    is_file = os.path.isfile(target)
    try:
        if sys.platform == "win32":
            if body.select_file and is_file:
                subprocess.Popen(["explorer", f"/select,{target}"])
            else:
                folder = target if os.path.isdir(target) else os.path.dirname(target)
                os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            if body.select_file and is_file:
                subprocess.Popen(["open", "-R", target])
            else:
                folder = target if os.path.isdir(target) else os.path.dirname(target)
                subprocess.Popen(["open", folder])
        else:
            folder = target if os.path.isdir(target) else os.path.dirname(target)
            subprocess.Popen(["xdg-open", folder])
        return {"ok": True, "opened": target, "is_file": is_file}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"无法打开: {exc}") from exc


@router.get("/status", response_model=SystemStatus)
async def system_status() -> SystemStatus:
    ffmpeg_path = _find_ffmpeg() or ""
    ffmpeg_version = ""
    if ffmpeg_path and os.path.isfile(ffmpeg_path):
        try:
            out = subprocess.run(
                [ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            line = (out.stdout or "").splitlines()[0] if out.stdout else ""
            ffmpeg_version = line[:200]
        except Exception:
            ffmpeg_version = ""

    gpu_available = False
    gpu_name = ""
    try:
        import torch

        gpu_available = bool(torch.cuda.is_available())
        if gpu_available:
            gpu_name = torch.cuda.get_device_name(0) or "CUDA"
    except Exception:
        pass

    asr_ct2_cuda_devices = -1
    asr_ct2_version = ""
    try:
        import ctranslate2 as ct2

        asr_ct2_version = str(getattr(ct2, "__version__", "") or "")
        asr_ct2_cuda_devices = int(ct2.get_cuda_device_count())
    except Exception:
        pass

    total, used, free = shutil.disk_usage(get_data_root())
    cpu = max(1, os.cpu_count() or 1)
    suggested = max(1, min(cpu // 2 or 1, 4))

    caps = detect_encoder_capabilities()
    cfg = load_settings(task_core.BASE_DIR)
    if cfg.has_section("output"):
        use_gpu = (cfg.get("output", "use_gpu", fallback="auto") or "auto").strip().lower()
        raw_codec = (cfg.get("output", "video_codec", fallback="") or "").strip().lower()
    else:
        use_gpu = "auto"
        raw_codec = ""
    if use_gpu in ("1", "true", "yes", "on"):
        use_gpu = "gpu"
    elif use_gpu in ("0", "false", "no", "off"):
        use_gpu = "cpu"
    explicit = raw_codec
    if use_gpu == "auto" and explicit == "libx264":
        explicit = ""
    if use_gpu == "gpu" and explicit == "libx264":
        explicit = ""
    eff, _src = pick_video_encoder(mode=use_gpu, explicit=explicit)

    return SystemStatus(
        ffmpeg_path=ffmpeg_path or "(未找到)",
        ffmpeg_version=ffmpeg_version or "(未知)",
        gpu_available=gpu_available,
        gpu_name=gpu_name,
        asr_ct2_cuda_devices=asr_ct2_cuda_devices,
        asr_ct2_version=asr_ct2_version,
        disk_total_gb=round(total / (1024**3), 2),
        disk_free_gb=round(free / (1024**3), 2),
        python_version=sys.version.split()[0],
        cpu_count=cpu,
        suggested_workers=suggested,
        ffmpeg_gpu_encoders=caps.get("gpu_available") or [],
        ffmpeg_cpu_encoders=caps.get("cpu_available") or [],
        ffmpeg_recommended_encoder=str(caps.get("recommended") or "libx264"),
        output_use_gpu=use_gpu,
        output_video_codec=raw_codec,
        effective_video_encoder=eff,
    )
