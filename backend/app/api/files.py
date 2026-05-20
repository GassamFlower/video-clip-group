from __future__ import annotations

import asyncio
import base64
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from urllib.parse import unquote

import aiofiles
import task_core
from app.data_root import get_data_root
from app.models.schemas import (
    FileItem,
    LocalIngestBody,
    OutputsZipBody,
    SubtitleContentBody,
    SubtitleSyncBody,
)
from fastapi import APIRouter, BackgroundTasks, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from utils import load_settings

# multipart 上传：单次 read 块越大，async 往返越少（贴片/字幕仍走此路径）
_SAVE_UPLOAD_CHUNK = 16 * 1024 * 1024
# 原始流上传：合并 ASGI 小块后再写盘（大块减少写盘次数，利于大文件与多路并行）
_RAW_UPLOAD_COALESCE = 64 * 1024 * 1024
# 产品上限：单文件 800MiB；multipart 单次最多 20 个文件（须在任意使用其默认值的函数之前定义）
_MAX_SINGLE_UPLOAD_BYTES = 800 * 1024 * 1024
_MAX_MULTI_UPLOAD_FILES = 20

router = APIRouter()


def _workspace_slug(request: Request) -> str:
    return (request.headers.get("x-workspace") or "").strip() or "default"


def _notify_files_changed(request: Request, kinds: list[str]) -> None:
    ws = getattr(request.app.state, "ws_manager", None)
    if ws is None or not kinds:
        return
    try:
        ws.files_changed(kinds, workspace=_workspace_slug(request))
    except Exception:
        pass


def _kinds_after_ingest_or_upload(target: str) -> list[str]:
    t = (target or "").strip().lower()
    if t == "videos":
        return ["videos", "videos-done"]
    return [t]


def _kinds_after_delete(kind: str) -> list[str]:
    k = (kind or "").strip().lower()
    if k == "videos":
        return ["videos", "videos-done"]
    if k == "videos-done":
        return ["videos-done", "videos"]
    return [k]


async def _save_upload_to_path(
    upload: UploadFile,
    dest_path: str,
    *,
    max_bytes: int = _MAX_SINGLE_UPLOAD_BYTES,
) -> int:
    """
    将 UploadFile 流式写入 dest_path（先写同目录 .vcg_part 再 replace，避免半截文件）。
    返回写入字节数。
    """
    part = f"{dest_path}.vcg_part"
    total = 0
    try:
        with open(part, "wb", buffering=_SAVE_UPLOAD_CHUNK) as out:
            while True:
                chunk = await upload.read(_SAVE_UPLOAD_CHUNK)
                if not chunk:
                    break
                next_total = total + len(chunk)
                if next_total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"单个文件超过上限 {max_bytes // (1024 * 1024)}MB",
                    )
                out.write(chunk)
                total = next_total
        os.replace(part, dest_path)
    except HTTPException:
        try:
            if os.path.isfile(part):
                os.remove(part)
        except OSError:
            pass
        raise
    except Exception:
        try:
            if os.path.isfile(part):
                os.remove(part)
        except OSError:
            pass
        raise
    return total


async def _save_one_multipart_file(upload: UploadFile, dest_dir: str) -> dict:
    """upload-multi 单文件落盘，供 asyncio.gather 并行调用（各文件路径不同，互不覆盖）。"""
    raw = upload.filename or "upload.bin"
    name = os.path.basename(raw.replace("\\", "/"))
    path = os.path.join(dest_dir, name)
    size = await _save_upload_to_path(upload, path)
    return {"filename": name, "size": size}


async def _save_raw_body_to_path(
    request: Request,
    dest_path: str,
    *,
    max_bytes: int = _MAX_SINGLE_UPLOAD_BYTES,
) -> int:
    """HTTP 原始 body → 磁盘（无 multipart 编解码，适合数百 MB 视频直传）。"""
    part = f"{dest_path}.vcg_part"
    total = 0
    buf = bytearray()
    try:
        async with aiofiles.open(part, "wb") as out:
            async for chunk in request.stream():
                if not chunk:
                    continue
                next_total = total + len(chunk)
                if next_total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"单个文件超过上限 {max_bytes // (1024 * 1024)}MB",
                    )
                total = next_total
                buf.extend(chunk)
                while len(buf) >= _RAW_UPLOAD_COALESCE:
                    await out.write(bytes(buf[:_RAW_UPLOAD_COALESCE]))
                    del buf[:_RAW_UPLOAD_COALESCE]
            if buf:
                await out.write(bytes(buf))
        os.replace(part, dest_path)
    except HTTPException:
        try:
            if os.path.isfile(part):
                os.remove(part)
        except OSError:
            pass
        raise
    except Exception:
        try:
            if os.path.isfile(part):
                os.remove(part)
        except OSError:
            pass
        raise
    return total


async def _append_request_stream_to_file(request: Request, path: str, mode: str) -> int:
    """将 request.stream() 追加写入 path（mode 为 wb 或 ab），返回本请求写入的字节数。"""
    received = 0
    buf = bytearray()
    async with aiofiles.open(path, mode) as out:
        async for chunk in request.stream():
            if not chunk:
                continue
            received += len(chunk)
            buf.extend(chunk)
            while len(buf) >= _RAW_UPLOAD_COALESCE:
                await out.write(bytes(buf[:_RAW_UPLOAD_COALESCE]))
                del buf[:_RAW_UPLOAD_COALESCE]
        if buf:
            await out.write(bytes(buf))
    return received


_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
_STICKER_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".apng")
_SUBTITLE_EXT = (".srt",)

_INGEST_TARGET_EXTS = {
    "videos": _VIDEO_EXT,
    "stickers": _STICKER_EXT,
    "subtitles": _SUBTITLE_EXT,
}

_CHUNK_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{8,120}$")


def _basename_from_upload_headers(x_filename: str, x_filename_b64: str | None) -> str:
    """
    优先使用 X-Filename-B64（UTF-8 文件名经标准 Base64），避免仅依赖 X-Filename 百分号编码
    在部分代理/中间件下对非 ASCII 或较长文件名处理异常。
    """
    b64 = (x_filename_b64 or "").strip()
    if b64:
        try:
            pad = (-len(b64)) % 4
            if pad:
                b64 += "=" * pad
            decoded = base64.b64decode(b64, validate=False).decode("utf-8")
            name = os.path.basename(decoded.replace("\\", "/"))
            if name:
                return name
        except Exception:
            pass
    raw_name = unquote((x_filename or "").strip() or "")
    return os.path.basename(raw_name.replace("\\", "/"))


def _safe_chunk_session_id(raw: str) -> str:
    s = (raw or "").strip()
    if not _CHUNK_SESSION_ID_RE.fullmatch(s):
        raise HTTPException(status_code=400, detail="无效 X-Upload-Id")
    return s


def _parse_int_header(h: str | None, label: str, *, minimum: int) -> int:
    try:
        v = int((h or "").strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"无效 {label}") from exc
    if v < minimum:
        raise HTTPException(status_code=400, detail=f"无效 {label}")
    return v


def _chunk_part_path(target: str, session_id: str) -> str:
    d = os.path.join(get_data_root(), "inputs", target, ".vcg_upload_chunks")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{session_id}.part")


def _parse_ingest_allowed_roots() -> list[str]:
    cfg = load_settings(task_core.BASE_DIR)
    if not cfg.has_section("ingest"):
        return []
    raw = (cfg.get("ingest", "allowed_roots", fallback="") or "").strip()
    roots: list[str] = []
    for part in raw.replace("\n", ",").split(","):
        p = part.strip().strip('"').strip("'")
        if p:
            roots.append(os.path.normpath(p))
    return roots


def _realpath_safe(p: str) -> str | None:
    try:
        return os.path.realpath(p)
    except OSError:
        return None


def _path_under_allowed_root(candidate: str, roots: list[str]) -> bool:
    c = _realpath_safe(candidate)
    if not c:
        return False
    for r in roots:
        rr = _realpath_safe(r)
        if not rr or not os.path.isdir(rr):
            continue
        try:
            common = os.path.commonpath([rr, c])
        except ValueError:
            continue
        if os.path.normcase(common) == os.path.normcase(rr):
            return True
    return False


def _unique_dest_path(dest_dir: str, filename: str) -> str:
    name = os.path.basename(filename.replace("\\", "/"))
    base, ext = os.path.splitext(name)
    dst = os.path.join(dest_dir, name)
    i = 1
    while os.path.exists(dst):
        dst = os.path.join(dest_dir, f"{base}_{i}{ext}")
        i += 1
    return dst


def _list_dir(sub: str, extensions: tuple[str, ...] | None = None) -> list[FileItem]:
    d = os.path.join(get_data_root(), "inputs", sub)
    if not os.path.isdir(d):
        return []
    items: list[FileItem] = []
    for name in sorted(os.listdir(d)):
        path = os.path.join(d, name)
        if not os.path.isfile(path):
            continue
        if extensions and not name.lower().endswith(extensions):
            continue
        st = os.stat(path)
        items.append(
            FileItem(
                name=name,
                size=st.st_size,
                modified_at=datetime.fromtimestamp(st.st_mtime).isoformat(),
            )
        )
    return items


def _task_referenced_video_filenames() -> set[str]:
    """任务表中出现的视频文件名（用于与素材库对齐：归档后仍挂在任务上的视频）。"""
    # 须与 tasks API 一致：按当前 X-Workspace 绑定的数据根读 tasks.csv，勿用 task_core.CSV_CONFIG_PATH（主目录）
    p = os.path.join(get_data_root(), "config", "tasks.csv")
    if not os.path.exists(p):
        return set()
    rows = task_core.read_tasks_from_csv(p)
    out: set[str] = set()
    for r in rows:
        v = (task_core._get(r, "视频文件名") or "").strip()
        if not v:
            continue
        low = v.lower()
        if any(low.endswith(ext) for ext in _VIDEO_EXT):
            out.add(v)
    return out


def _list_videos_merged() -> list[FileItem]:
    """inputs/videos 中的文件 + 任务引用但仅在 done/ 或缺失的条目，与任务页对齐。"""
    active_items = _list_dir("videos", _VIDEO_EXT)
    by_name = {it.name for it in active_items}
    extras: list[FileItem] = []
    done_dir = os.path.join(get_data_root(), "inputs", "videos", "done")
    for name in sorted(_task_referenced_video_filenames()):
        if name in by_name:
            continue
        done_path = os.path.join(done_dir, name)
        if os.path.isfile(done_path):
            st = os.stat(done_path)
            extras.append(
                FileItem(
                    name=name,
                    size=st.st_size,
                    modified_at=datetime.fromtimestamp(st.st_mtime).isoformat(),
                    storage="archived",
                )
            )
        else:
            extras.append(
                FileItem(
                    name=name,
                    size=0,
                    modified_at="",
                    storage="missing",
                )
            )
    order = {"active": 0, "archived": 1, "missing": 2}
    merged = list(active_items) + extras
    merged.sort(key=lambda x: (order.get(x.storage, 9), x.name.lower()))
    return merged


@router.get("/videos", response_model=list[FileItem])
async def list_videos() -> list[FileItem]:
    return await asyncio.to_thread(_list_videos_merged)


@router.get("/stickers", response_model=list[FileItem])
async def list_stickers() -> list[FileItem]:
    return await asyncio.to_thread(_list_dir, "stickers", _STICKER_EXT)


@router.get("/subtitles", response_model=list[FileItem])
async def list_subtitles() -> list[FileItem]:
    return await asyncio.to_thread(_list_dir, "subtitles", (".srt",))


@router.get("/outputs", response_model=list[FileItem])
async def list_outputs() -> list[FileItem]:
    def _scan_outputs() -> list[FileItem]:
        d = os.path.join(get_data_root(), "outputs")
        if not os.path.isdir(d):
            return []
        items: list[FileItem] = []
        for name in sorted(os.listdir(d)):
            path = os.path.join(d, name)
            if not os.path.isfile(path):
                continue
            st = os.stat(path)
            items.append(
                FileItem(
                    name=name,
                    size=st.st_size,
                    modified_at=datetime.fromtimestamp(st.st_mtime).isoformat(),
                )
            )
        return items

    return await asyncio.to_thread(_scan_outputs)


@router.get("/videos-done", response_model=list[FileItem])
async def list_videos_done() -> list[FileItem]:
    """已归档的源视频（批量渲染后自动移入）。"""

    def _scan_done() -> list[FileItem]:
        d = os.path.join(get_data_root(), "inputs", "videos", "done")
        if not os.path.isdir(d):
            return []
        items: list[FileItem] = []
        for name in sorted(os.listdir(d)):
            path = os.path.join(d, name)
            if not os.path.isfile(path):
                continue
            st = os.stat(path)
            items.append(
                FileItem(
                    name=name,
                    size=st.st_size,
                    modified_at=datetime.fromtimestamp(st.st_mtime).isoformat(),
                )
            )
        return items

    return await asyncio.to_thread(_scan_done)


@router.post("/videos-done/{filename}/restore")
async def restore_done_video(filename: str) -> dict:
    """把 inputs/videos/done/<file> 还原到 inputs/videos/。"""
    name = os.path.basename(filename.replace("\\", "/"))
    src = os.path.join(get_data_root(), "inputs", "videos", "done", name)
    if not os.path.isfile(src):
        raise HTTPException(status_code=404, detail="文件不存在")
    dst_dir = os.path.join(get_data_root(), "inputs", "videos")
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, name)
    base, ext = os.path.splitext(name)
    i = 1
    while os.path.exists(dst):
        dst = os.path.join(dst_dir, f"{base}_{i}{ext}")
        i += 1
    os.replace(src, dst)
    return {"ok": True, "restored": os.path.basename(dst)}


@router.post("/upload")
async def upload(
    request: Request,
    target: str = Form("videos"),
    file: UploadFile = File(...),
) -> dict:
    if target not in ("videos", "stickers", "subtitles"):
        raise HTTPException(status_code=400, detail="target 必须是 videos | stickers | subtitles")
    dest_dir = os.path.join(get_data_root(), "inputs", target)
    os.makedirs(dest_dir, exist_ok=True)
    raw = file.filename or "upload.bin"
    name = os.path.basename(raw.replace("\\", "/"))
    path = os.path.join(dest_dir, name)
    size = await _save_upload_to_path(file, path)
    _notify_files_changed(request, _kinds_after_ingest_or_upload(target))
    return {"filename": name, "size": size, "path": path}


@router.post("/upload-multi")
async def upload_multi(
    request: Request,
    target: str = Form("videos"),
    files: list[UploadFile] = File(...),
) -> dict:
    if target not in ("videos", "stickers", "subtitles"):
        raise HTTPException(status_code=400, detail="target 必须是 videos | stickers | subtitles")
    if not files:
        raise HTTPException(status_code=400, detail="未选择文件")
    if len(files) > _MAX_MULTI_UPLOAD_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"单次请求最多上传 {_MAX_MULTI_UPLOAD_FILES} 个文件，请分批选择",
        )
    dest_dir = os.path.join(get_data_root(), "inputs", target)
    os.makedirs(dest_dir, exist_ok=True)
    saved: list[dict] = list(
        await asyncio.gather(*[_save_one_multipart_file(f, dest_dir) for f in files])
    )
    _notify_files_changed(request, _kinds_after_ingest_or_upload(target))
    return {"saved": saved, "count": len(saved)}


@router.post("/upload-raw")
async def upload_raw(
    request: Request,
    x_target: str = Header(..., alias="X-Target"),
    x_filename: str = Header(default="", alias="X-Filename"),
    x_filename_b64: str | None = Header(default=None, alias="X-Filename-B64"),
) -> dict:
    """
    原始二进制上传（无 multipart）：body 即文件内容，适合数百 MB 视频，降低编解码与内存峰值。
    须设置头：X-Target: videos|stickers|subtitles，X-Filename: URL 编码后的 basename。
    可选 X-Filename-B64：文件名的 UTF-8 字节再做标准 Base64（与 X-Filename 二选一即可，优先 B64）。
    """
    target = (x_target or "").strip().lower()
    if target not in ("videos", "stickers", "subtitles"):
        raise HTTPException(status_code=400, detail="X-Target 必须是 videos | stickers | subtitles")
    name = _basename_from_upload_headers(x_filename, x_filename_b64)
    if not name:
        raise HTTPException(status_code=400, detail="无效文件名")
    low = name.lower()
    if target == "videos" and not any(low.endswith(ext) for ext in _VIDEO_EXT):
        raise HTTPException(status_code=400, detail=f"不支持的视频扩展名: {name}")
    if target == "stickers" and not any(low.endswith(ext) for ext in _STICKER_EXT):
        raise HTTPException(status_code=400, detail=f"不支持的贴片扩展名: {name}")
    if target == "subtitles" and not any(low.endswith(ext) for ext in _SUBTITLE_EXT):
        raise HTTPException(status_code=400, detail=f"不支持的字幕扩展名: {name}")

    dest_dir = os.path.join(get_data_root(), "inputs", target)
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, name)
    size = await _save_raw_body_to_path(request, path)
    if size <= 0:
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass
        raise HTTPException(status_code=400, detail="空文件或未收到请求体")
    _notify_files_changed(request, _kinds_after_ingest_or_upload(target))
    return {"filename": name, "size": size, "path": path}


@router.post("/upload-chunk")
async def upload_chunk(
    request: Request,
    x_target: str = Header(..., alias="X-Target"),
    x_filename: str = Header(default="", alias="X-Filename"),
    x_upload_id: str = Header(..., alias="X-Upload-Id"),
    x_chunk_index: str = Header(..., alias="X-Chunk-Index"),
    x_chunk_total: str = Header(..., alias="X-Chunk-Total"),
    x_total_size: str = Header(..., alias="X-Total-Size"),
    x_filename_b64: str | None = Header(default=None, alias="X-Filename-B64"),
) -> dict:
    """
    视频分块上传：按序 POST 每块原始 body，末块校验总大小后移入 inputs/videos。
    须严格按块序发送。适合无法使用单流 ``/upload-raw`` 的极低内存客户端；
    常规浏览器大文件优先走 ``/upload-raw`` 单连接直传以获得更高吞吐。
    """
    target = (x_target or "").strip().lower()
    if target != "videos":
        raise HTTPException(status_code=400, detail="分块上传仅支持 X-Target: videos")
    name = _basename_from_upload_headers(x_filename, x_filename_b64)
    if not name:
        raise HTTPException(status_code=400, detail="无效文件名")
    low = name.lower()
    if not any(low.endswith(ext) for ext in _VIDEO_EXT):
        raise HTTPException(status_code=400, detail=f"不支持的视频扩展名: {name}")

    session = _safe_chunk_session_id(x_upload_id)
    idx = _parse_int_header(x_chunk_index, "X-Chunk-Index", minimum=0)
    total_chunks = _parse_int_header(x_chunk_total, "X-Chunk-Total", minimum=1)
    total_size = _parse_int_header(x_total_size, "X-Total-Size", minimum=1)
    if total_size > _MAX_SINGLE_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"文件总大小超过上限 {_MAX_SINGLE_UPLOAD_BYTES // (1024 * 1024)}MB",
        )
    if idx >= total_chunks:
        raise HTTPException(status_code=400, detail="无效分块序号")

    part_path = _chunk_part_path(target, session)
    if idx == 0 and os.path.isfile(part_path):
        try:
            os.remove(part_path)
        except OSError:
            pass
    mode = "wb" if idx == 0 else "ab"
    await _append_request_stream_to_file(request, part_path, mode)

    if idx < total_chunks - 1:
        return {"ok": True, "done": False, "chunk_index": idx}

    sz = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
    if sz != total_size:
        try:
            os.remove(part_path)
        except OSError:
            pass
        raise HTTPException(
            status_code=400,
            detail=f"合并大小不匹配：期望 {total_size} 字节，实际 {sz} 字节",
        )
    dest_dir = os.path.join(get_data_root(), "inputs", target)
    os.makedirs(dest_dir, exist_ok=True)
    final_path = os.path.join(dest_dir, name)
    try:
        os.replace(part_path, final_path)
    except OSError:
        try:
            shutil.move(part_path, final_path)
        except OSError as exc2:
            try:
                if os.path.isfile(part_path):
                    os.remove(part_path)
            except OSError:
                pass
            raise HTTPException(status_code=500, detail=f"落盘失败: {exc2}") from exc2
    _notify_files_changed(request, _kinds_after_ingest_or_upload("videos"))
    return {"ok": True, "done": True, "filename": name, "size": sz, "path": final_path}


@router.post("/ingest-local")
async def ingest_local(request: Request, body: LocalIngestBody) -> dict:
    """
    本机磁盘入库：将 allowed_roots 下的文件 copy/move 到 inputs 子目录（适合数百 MB 级素材，免走 HTTP 上传）。
    须在 config/settings.ini [ingest] allowed_roots 中配置源目录白名单。
    """
    roots = _parse_ingest_allowed_roots()
    if not roots:
        raise HTTPException(
            status_code=400,
            detail="未配置 [ingest] allowed_roots（config/settings.ini），本接口已禁用。",
        )
    dest_dir = os.path.join(get_data_root(), "inputs", body.target)
    os.makedirs(dest_dir, exist_ok=True)
    allowed_exts = _INGEST_TARGET_EXTS[body.target]
    saved: list[dict] = []
    errors: list[dict] = []

    for raw in body.source_paths:
        src = os.path.normpath(raw.strip())
        if not os.path.isfile(src):
            errors.append({"path": raw, "detail": "不是已存在的文件"})
            continue
        if not _path_under_allowed_root(src, roots):
            errors.append({"path": raw, "detail": "不在 allowed_roots 白名单目录下"})
            continue
        low = src.lower()
        if not any(low.endswith(ext) for ext in allowed_exts):
            errors.append({"path": raw, "detail": f"扩展名与 target={body.target} 不匹配"})
            continue
        dst = _unique_dest_path(dest_dir, src)
        try:
            if body.mode == "move":
                shutil.move(src, dst)
            else:
                shutil.copy2(src, dst)
            st = os.stat(dst)
            saved.append({"filename": os.path.basename(dst), "size": st.st_size, "path": dst})
        except OSError as exc:
            errors.append({"path": raw, "detail": str(exc)})

    if saved:
        _notify_files_changed(request, _kinds_after_ingest_or_upload(body.target))
    return {"saved": saved, "errors": errors, "count": len(saved)}


_KIND_DIR_MAP = {
    "outputs": ("outputs",),
    "videos": ("inputs", "videos"),
    "stickers": ("inputs", "stickers"),
    "subtitles": ("inputs", "subtitles"),
    "videos-done": ("inputs", "videos", "done"),
}


def _resolve_kind_path(kind: str, name: str) -> str:
    rel = _KIND_DIR_MAP.get(kind)
    if not rel:
        raise HTTPException(status_code=400, detail="无效 kind")
    safe_name = os.path.basename(name.replace("\\", "/"))
    return os.path.join(get_data_root(), *rel, safe_name)


@router.get("/download/{kind}/{filename}")
async def download(kind: str, filename: str) -> FileResponse:
    base = _resolve_kind_path(kind, filename)
    if not os.path.isfile(base):
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(base, filename=os.path.basename(base))


@router.get("/preview/{kind}/{filename}")
async def preview(kind: str, filename: str) -> FileResponse:
    """以 inline 方式返回文件，用于浏览器内 <video> / <img> 直接预览。"""
    base = _resolve_kind_path(kind, filename)
    if not os.path.isfile(base):
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(base)


@router.delete("/{kind}/{filename}")
async def delete_file(kind: str, filename: str, request: Request) -> dict:
    base = _resolve_kind_path(kind, filename)
    deleted_name = os.path.basename(base)
    exists = os.path.isfile(base)

    if kind in ("videos", "videos-done"):
        from app.api.tasks import purge_tasks_by_video_filename

        tasks_removed, tasks_remaining = purge_tasks_by_video_filename(deleted_name)
        if tasks_removed:
            rs = getattr(request.app.state, "task_runtime_store", None)
            if rs:
                rs.clear()
        if not exists:
            if tasks_removed > 0:
                _notify_files_changed(request, _kinds_after_delete(kind))
                return {
                    "ok": True,
                    "deleted": deleted_name,
                    "tasks_removed": tasks_removed,
                    "tasks_remaining": tasks_remaining,
                    "file_deleted": False,
                }
            raise HTTPException(status_code=404, detail="文件不存在")
        try:
            os.remove(base)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"删除失败: {exc}") from exc
        _notify_files_changed(request, _kinds_after_delete(kind))
        return {
            "ok": True,
            "deleted": deleted_name,
            "tasks_removed": tasks_removed,
            "tasks_remaining": tasks_remaining,
            "file_deleted": True,
        }

    if not exists:
        raise HTTPException(status_code=404, detail="文件不存在")
    try:
        os.remove(base)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"删除失败: {exc}") from exc
    _notify_files_changed(request, _kinds_after_delete(kind))
    return {"ok": True, "deleted": deleted_name, "file_deleted": True}


@router.get("/subtitle/{filename}")
async def get_subtitle(filename: str) -> dict:
    name = os.path.basename(filename.replace("\\", "/"))
    path = os.path.join(get_data_root(), "inputs", "subtitles", name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="字幕不存在")
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return {"filename": name, "content": f.read()}


@router.put("/subtitle/{filename}")
async def put_subtitle(filename: str, body: SubtitleContentBody) -> dict:
    name = os.path.basename(filename.replace("\\", "/"))
    path = os.path.join(get_data_root(), "inputs", "subtitles", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body.content)
    return {"status": "saved", "filename": name}


_MAX_OUTPUTS_ZIP_FILES = 50
_MAX_OUTPUTS_ZIP_TOTAL_BYTES = 8 * 1024 * 1024 * 1024


def _write_outputs_zip(zip_path: str, paths: list[tuple[str, str]]) -> None:
    """paths: (absolute_file_path, arcname_in_zip)"""
    used: set[str] = set()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
        for i, (fp, bn) in enumerate(paths):
            arc = bn
            if arc in used:
                stem, ext = os.path.splitext(bn)
                arc = f"{stem}_{i}{ext}"
            used.add(arc)
            zf.write(fp, arc)


@router.post("/subtitle/sync")
async def sync_subtitle(request: Request, body: SubtitleSyncBody) -> dict:
    """将源 SRT 全文复制到多个目标文件名（同一工作区 inputs/subtitles）。"""
    src = os.path.basename(body.source.replace("\\", "/")).strip()
    if not src.lower().endswith(".srt"):
        raise HTTPException(status_code=400, detail="source 须为 .srt 文件名")
    src_path = os.path.join(get_data_root(), "inputs", "subtitles", src)
    if not os.path.isfile(src_path):
        raise HTTPException(status_code=404, detail="源字幕不存在，请先 ASR 或上传字幕")
    with open(src_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if not content.strip():
        raise HTTPException(status_code=400, detail="源字幕为空，无可同步内容")

    seen: set[str] = set()
    targets: list[str] = []
    for raw in body.targets:
        t = os.path.basename(str(raw).replace("\\", "/")).strip()
        if not t.lower().endswith(".srt"):
            raise HTTPException(status_code=400, detail=f"目标须为 .srt 文件名: {raw!r}")
        if t == src:
            continue
        if t in seen:
            continue
        seen.add(t)
        targets.append(t)
    if not targets:
        raise HTTPException(status_code=400, detail="没有有效的目标（不能与源同名）")
    if len(targets) > 150:
        raise HTTPException(status_code=400, detail="单次最多同步 150 个目标")

    sub_dir = os.path.join(get_data_root(), "inputs", "subtitles")
    os.makedirs(sub_dir, exist_ok=True)
    written = 0
    skipped_items: list[dict[str, str]] = []
    for t in targets:
        dest = os.path.join(sub_dir, t)
        if os.path.exists(dest) and not body.overwrite:
            skipped_items.append({"filename": t, "reason": "已存在"})
            continue
        with open(dest, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        written += 1
    if written:
        _notify_files_changed(request, ["subtitles"])
    return {
        "ok": True,
        "written": written,
        "skipped": len(skipped_items),
        "skipped_items": skipped_items,
    }


@router.post("/outputs/download-zip")
async def download_outputs_zip(
    background_tasks: BackgroundTasks,
    body: OutputsZipBody,
) -> FileResponse:
    """将多个成品打成 zip；须带 X-Workspace 与单任务下载一致。"""
    root = os.path.join(get_data_root(), "outputs")
    seen: set[str] = set()
    names: list[str] = []
    for raw in body.filenames:
        bn = os.path.basename(str(raw).replace("\\", "/")).strip()
        if not bn or bn in seen:
            continue
        seen.add(bn)
        names.append(bn)
    if not names:
        raise HTTPException(status_code=400, detail="filenames 不能为空")
    if len(names) > _MAX_OUTPUTS_ZIP_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"单次最多打包 {_MAX_OUTPUTS_ZIP_FILES} 个成品",
        )

    paths: list[tuple[str, str]] = []
    total = 0
    for bn in names:
        fp = os.path.join(root, bn)
        if not os.path.isfile(fp):
            raise HTTPException(status_code=404, detail=f"成品不存在: {bn}")
        total += os.path.getsize(fp)
        paths.append((fp, bn))
    if total > _MAX_OUTPUTS_ZIP_TOTAL_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"所选文件合计超过上限（{_MAX_OUTPUTS_ZIP_TOTAL_BYTES // (1024 ** 3)}GB），请分批下载",
        )

    fd, tmp_zip = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    try:
        await asyncio.to_thread(_write_outputs_zip, tmp_zip, paths)
    except Exception:
        try:
            os.unlink(tmp_zip)
        except OSError:
            pass
        raise

    def _cleanup() -> None:
        try:
            os.unlink(tmp_zip)
        except OSError:
            pass

    background_tasks.add_task(_cleanup)
    return FileResponse(
        tmp_zip,
        filename="videoclip_outputs.zip",
        media_type="application/zip",
    )
