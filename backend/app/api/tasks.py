from __future__ import annotations

import json
import os
import random
from datetime import datetime
from typing import Any, List, Optional

import task_core
from app.api.config import _load_presets as _load_web_presets
from app.data_root import get_data_root
from app.models.schemas import (
    ApplyPresetBody,
    BatchDeleteBody,
    BatchIdsBody,
    GenerateCombinationsBody,
    ImportVideosBody,
    RemoveTasksByVideoNameBody,
    StickerLayer,
    SubtitleMode,
    TaskBatchUpdateBody,
    TaskCreate,
    TaskResponse,
    TaskUpdate,
)
from app.services.task_row_mapping import csv_headers_from_row, merge_update, row_to_task_create, task_create_to_row
from app.services.task_runner import TaskRunner
from fastapi import APIRouter, Body, HTTPException, Request

router = APIRouter()


def _tasks_csv_path() -> str:
    return os.path.join(get_data_root(), "config", "tasks.csv")


def _runtime_store(request: Request):
    from app.services.task_runtime_state import TaskRuntimeStore

    root = get_data_root()
    cache: dict = request.app.state.runtime_stores_by_root
    if root not in cache:
        p = os.path.join(root, "config", "task_runtime.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        cache[root] = TaskRuntimeStore(p)
    return cache[root]


def _ws_slug(request: Request) -> str:
    return (request.headers.get("x-workspace") or "default").strip() or "default"


_SUBTITLE_MODE_ALIASES: dict[str, str] = {
    "自动": "auto",
    "仅人工": "custom",
    "无字幕": "none",
    "不要字幕": "none",
}

_CN_SUBTITLE_TO_UPDATE: tuple[tuple[str, str], ...] = (
    ("字幕模式", "subtitle_mode"),
    ("人工字幕优先", "manual_subtitle_priority"),
    ("强制重做ASR", "force_asr"),
    ("保存ASR到inputs", "save_asr_to_inputs"),
    ("按文案纠偏ASR", "align_script_asr"),
    ("ASR模型", "asr_model"),
    ("识别语言", "asr_language"),
    ("字幕节奏", "subtitle_rhythm"),
    ("字幕单条最大字数", "subtitle_max_chars"),
    ("字幕最短停留秒", "subtitle_min_duration"),
    ("字体名称", "font_name"),
    ("字体大小", "font_size"),
    ("字幕颜色", "primary_color"),
    ("描边颜色", "outline_color"),
    ("字幕位置", "subtitle_position"),
    ("字幕边距", "subtitle_margin_v"),
    ("字幕Y偏移", "subtitle_y_offset"),
    ("贴片避让字幕", "sticker_avoid_subtitle"),
    ("贴片避让边距", "sticker_avoid_padding"),
)


def _coerce_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return s in ("1", "true", "yes", "y", "on")


def _coerce_int(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _unwrap_preset_data(pdata: dict[str, Any]) -> dict[str, Any]:
    """兼容单层包在 data 里的写法。"""
    if len(pdata) == 1 and isinstance(pdata.get("data"), dict):
        return dict(pdata["data"])
    return dict(pdata)


def _normalize_subtitle_preset_payload(pdata: dict[str, Any]) -> dict[str, Any]:
    """合并英文 TaskUpdate 键与任务表中文列名，供 TaskUpdate 使用。"""
    raw = _unwrap_preset_data(pdata)
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if k in TaskUpdate.model_fields:
            out[k] = v
    for cn, en in _CN_SUBTITLE_TO_UPDATE:
        if cn in raw and en not in out:
            out[en] = raw[cn]
    for bkey in (
        "manual_subtitle_priority",
        "force_asr",
        "save_asr_to_inputs",
        "align_script_asr",
        "sticker_avoid_subtitle",
    ):
        if bkey in out:
            out[bkey] = _coerce_bool(out[bkey])
    for ikey, dflt in (
        ("font_size", 24),
        ("subtitle_margin_v", 25),
        ("subtitle_y_offset", 0),
        ("subtitle_max_chars", 22),
        ("sticker_avoid_padding", 12),
    ):
        if ikey in out:
            out[ikey] = _coerce_int(out[ikey], dflt)
    if "subtitle_min_duration" in out:
        try:
            out["subtitle_min_duration"] = max(0.2, float(out["subtitle_min_duration"]))
        except (TypeError, ValueError):
            out["subtitle_min_duration"] = 0.8
    if "subtitle_mode" in out and isinstance(out["subtitle_mode"], str):
        sm = out["subtitle_mode"].strip()
        out["subtitle_mode"] = _SUBTITLE_MODE_ALIASES.get(sm, sm)
    return out


def _sticker_preset_is_effective(cn: dict[str, Any]) -> bool:
    if str(cn.get("贴片列表JSON", "")).strip():
        return True
    return bool(str(cn.get("贴片文件名", "")).strip())


def _sticker_preset_cn_from_data(data: dict[str, Any]) -> dict[str, Any]:
    """将预设 data（支持中文列名或英文 file/preset/scale…）转为 merge_sticker_preset_into_task_row 所需形态。"""
    if not isinstance(data, dict):
        return {}
    # Web 端「另存为预设」直接传 sticker_layers 数组
    sl = data.get("sticker_layers")
    if isinstance(sl, list) and sl:
        arr: list[dict[str, Any]] = []
        for it in sl:
            if not isinstance(it, dict):
                continue
            try:
                scale = float(it.get("scale", 1.0))
            except (TypeError, ValueError):
                scale = 1.0
            try:
                start = float(it.get("start", 0))
            except (TypeError, ValueError):
                start = 0.0
            try:
                end = float(it.get("end", -1))
            except (TypeError, ValueError):
                end = -1.0
            arr.append(
                {
                    "file": str(it.get("file", "")).strip(),
                    "preset": str(it.get("preset", "top_right")).strip(),
                    "scale": scale,
                    "x": str(it.get("x", "W-w-10")),
                    "y": str(it.get("y", "10")),
                    "start": start,
                    "end": end,
                }
            )
        arr = [x for x in arr if x.get("file")]
        if arr:
            return {"贴片列表JSON": json.dumps(arr, ensure_ascii=False)}
    cn_markers = ("贴片文件名", "贴片列表JSON", "贴片预设位置", "贴片X坐标", "贴片Y坐标")
    if any(k in data for k in cn_markers):
        return dict(data)
    raw = str(data.get("贴片列表JSON", "")).strip()
    if raw:
        return {"贴片列表JSON": raw}
    try:
        scale = float(data.get("scale", 1.0))
    except (TypeError, ValueError):
        scale = 1.0
    try:
        start = float(data.get("start", 0))
    except (TypeError, ValueError):
        start = 0.0
    try:
        end = float(data.get("end", -1))
    except (TypeError, ValueError):
        end = -1.0
    fn = str(data.get("file", "")).strip()
    if not fn:
        return {}
    return {
        "贴片文件名": fn,
        "贴片预设位置": str(data.get("preset", "top_right")),
        "贴片缩放比例": str(scale),
        "贴片X坐标": str(data.get("x", "W-w-10")),
        "贴片Y坐标": str(data.get("y", "10")),
        "贴片开始秒": str(int(start)) if start == int(start) else str(start),
        "贴片结束秒": str(int(end)) if end == int(end) else str(end),
    }


def _csv_mtime() -> str:
    p = _tasks_csv_path()
    if os.path.exists(p):
        return datetime.fromtimestamp(os.path.getmtime(p)).isoformat()
    return ""


def _read_rows() -> List[dict]:
    p = _tasks_csv_path()
    if not os.path.exists(p):
        return []
    return task_core.read_tasks_from_csv(p)


def _write_rows(rows: List[dict]) -> None:
    if not rows:
        raise HTTPException(status_code=400, detail="任务表不能为空，至少保留一行或删除 CSV 后重建")
    # 兼容后续新增列（如「口播文案」「按文案纠偏ASR」）：
    # 不能只看第 0 行，否则编辑的是非首行时新列会在写回时丢失。
    union_row: dict = {}
    for r in rows:
        union_row.update(r)
    headers = csv_headers_from_row(union_row)
    aligned = [{h: str(r.get(h, "") or "") for h in headers} for r in rows]
    task_core.write_tasks_to_csv(_tasks_csv_path(), aligned)


def purge_tasks_by_video_filename(filename: str) -> tuple[int, int]:
    """
    删除任务表中「视频文件名」与给定 basename 完全一致的所有行。
    返回 (移除行数, 剩余行数)。若无匹配行则不改写 CSV，返回 (0, 当前行数)。
    若移除后会清空任务表则抛出 400。
    """
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    rows = _read_rows()
    if not name or not rows:
        return 0, len(rows)
    kept = [r for r in rows if task_core._get(r, "视频文件名") != name]
    removed = len(rows) - len(kept)
    if removed == 0:
        return 0, len(rows)
    if not kept:
        raise HTTPException(
            status_code=400,
            detail="任务表不能为空：删除该素材会移除全部任务，请先新增或保留至少一条其他任务。",
        )
    _write_rows(kept)
    return removed, len(kept)


def _row_index(task_id: str) -> int:
    try:
        return int(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="无效的任务 id") from exc


def _runner(request: Request) -> TaskRunner:
    return request.app.state.task_runner


def _build_task_response(request: Request, i: int, row: dict, file_ts: str) -> TaskResponse:
    cfg = row_to_task_create(row)
    rid = str(i)
    store = _runtime_store(request)
    entry = store.get(rid)
    if not entry:
        return TaskResponse(
            id=rid,
            status="pending",
            config=cfg,
            created_at=file_ts,
            updated_at=file_ts,
        )
    status = str(entry.get("status", "pending"))
    try:
        progress = float(entry.get("progress", 0) or 0)
    except (TypeError, ValueError):
        progress = 0.0
    output_path = (entry.get("output_path") or "").strip() or None
    msg = (entry.get("message") or "").strip()
    err = (entry.get("error_message") or "").strip()
    updated = (entry.get("updated_at") or "").strip() or file_ts
    if status == "failed":
        em = err or msg or None
        det = None
    elif status == "skipped":
        em = None
        det = msg or None
    elif status == "completed":
        em = None
        det = None
        if not output_path and msg:
            output_path = msg or None
    else:
        em = None
        det = msg or None if msg else None
    return TaskResponse(
        id=rid,
        status=status,
        config=cfg,
        output_path=output_path,
        error_message=em,
        progress=progress,
        detail=det,
        created_at=file_ts,
        updated_at=updated,
    )


@router.get("", response_model=List[TaskResponse])
async def list_tasks(request: Request) -> List[TaskResponse]:
    rows = _read_rows()
    ts = _csv_mtime()
    return [_build_task_response(request, i, row, ts) for i, row in enumerate(rows)]


@router.post("", response_model=TaskResponse)
async def create_task(body: TaskCreate, request: Request) -> TaskResponse:
    rows = _read_rows()
    new_row = task_create_to_row(body, None)
    headers = csv_headers_from_row(new_row)
    new_row = {h: new_row.get(h, "") for h in headers}
    rows.append(new_row)
    _write_rows(rows)
    ts = _csv_mtime()
    return _build_task_response(request, len(rows) - 1, new_row, ts)


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(task_id: str, request: Request) -> TaskResponse:
    rows = _read_rows()
    i = _row_index(task_id)
    if i < 0 or i >= len(rows):
        raise HTTPException(status_code=404, detail="任务不存在")
    ts = _csv_mtime()
    return _build_task_response(request, i, rows[i], ts)


@router.put("/{task_id}", response_model=TaskResponse)
async def update_task(task_id: str, body: TaskUpdate, request: Request) -> TaskResponse:
    rows = _read_rows()
    i = _row_index(task_id)
    if i < 0 or i >= len(rows):
        raise HTTPException(status_code=404, detail="任务不存在")
    merged = merge_update(rows[i], body)
    headers = csv_headers_from_row(merged)
    rows[i] = {h: merged.get(h, "") for h in headers}
    _write_rows(rows)
    rs = _runtime_store(request)
    if rs:
        rs.reset_task(str(i))
    ts = _csv_mtime()
    return _build_task_response(request, i, rows[i], ts)


@router.delete("/{task_id}")
async def delete_task(task_id: str, request: Request) -> dict:
    rows = _read_rows()
    i = _row_index(task_id)
    if i < 0 or i >= len(rows):
        raise HTTPException(status_code=404, detail="任务不存在")
    rows.pop(i)
    _write_rows(rows)
    rs = _runtime_store(request)
    if rs:
        rs.clear()
    return {"ok": True}


@router.post("/batch-update")
async def batch_update(body: TaskBatchUpdateBody, request: Request) -> dict:
    """body.tasks: [{\"id\": \"0\", ...TaskUpdate fields flattened}] 简化版：每项含 id 与任意更新字段。"""
    rows = _read_rows()
    touched: list[str] = []
    for item in body.tasks:
        tid = str(item.get("id", ""))
        if not tid:
            continue
        i = _row_index(tid)
        if i < 0 or i >= len(rows):
            continue
        patch = {k: v for k, v in item.items() if k != "id"}
        if not patch:
            continue
        upd = TaskUpdate(**patch)
        merged = merge_update(rows[i], upd)
        headers = csv_headers_from_row(merged)
        rows[i] = {h: merged.get(h, "") for h in headers}
        touched.append(str(i))
    _write_rows(rows)
    rs = _runtime_store(request)
    if rs and touched:
        for x in touched:
            rs.reset_task(x)
    return {"ok": True, "count": len(rows)}


@router.post("/apply-preset")
async def apply_preset(body: ApplyPresetBody, request: Request) -> dict:
    presets = _load_web_presets()
    preset = next((p for p in presets if str(p.get("id")) == body.preset_id), None)
    if not preset or not isinstance(preset, dict):
        raise HTTPException(status_code=404, detail="预设不存在")
    kind_raw = str(preset.get("kind", "subtitle")).lower().strip()
    # 兼容旧数据或手改 JSON 时的 kind 写法
    if kind_raw in ("sticker", "贴片", "贴纸", "stickers", "watermark"):
        kind = "sticker"
    else:
        kind = kind_raw
    pdata = preset.get("data") if isinstance(preset.get("data"), dict) else {}

    rows = _read_rows()
    if not rows:
        return {"ok": True, "updated": 0, "message": "任务表为空"}

    if body.task_ids:
        indices: List[int] = []
        for tid in body.task_ids:
            try:
                i = int(str(tid).strip())
            except ValueError:
                continue
            if 0 <= i < len(rows):
                indices.append(i)
    else:
        indices = list(range(len(rows)))

    if not indices:
        return {
            "ok": True,
            "updated": 0,
            "message": "所选任务行已无效，请刷新列表后重选",
        }

    changed = 0
    skipped_sticker_empty = 0
    skipped_subtitle_empty = 0
    subtitle_validation_errors = 0
    touched_indices: list[int] = []
    for i in indices:
        row = dict(rows[i])
        if kind == "sticker":
            cn = _sticker_preset_cn_from_data(pdata)
            if not cn or not _sticker_preset_is_effective(cn):
                skipped_sticker_empty += 1
                continue
            merged = task_core.merge_sticker_preset_into_task_row(row, cn, base_dir=get_data_root())
        else:
            norm = _normalize_subtitle_preset_payload(pdata)
            valid = {k: v for k, v in norm.items() if k in TaskUpdate.model_fields}
            if not valid:
                skipped_subtitle_empty += 1
                continue
            try:
                upd = TaskUpdate(**valid)
            except Exception:
                subtitle_validation_errors += 1
                continue
            merged = merge_update(row, upd)
        headers = csv_headers_from_row(merged)
        rows[i] = {h: merged.get(h, "") for h in headers}
        changed += 1
        touched_indices.append(i)

    _write_rows(rows)
    rs = _runtime_store(request)
    if rs and touched_indices:
        for idx in touched_indices:
            rs.reset_task(str(idx))
    out: dict[str, Any] = {"ok": True, "updated": changed, "kind": kind}
    msgs: list[str] = []
    if skipped_sticker_empty:
        out["skipped_sticker_empty"] = skipped_sticker_empty
        msgs.append(
            f"贴片预设无有效 file/sticker_layers，已跳过 {skipped_sticker_empty} 行",
        )
    if skipped_subtitle_empty:
        out["skipped_subtitle_empty"] = skipped_subtitle_empty
        msgs.append(
            f"字幕预设中无可用字段（请用英文字段名或任务表中文列名），已跳过 {skipped_subtitle_empty} 行",
        )
    if subtitle_validation_errors:
        out["subtitle_validation_errors"] = subtitle_validation_errors
        msgs.append(f"{subtitle_validation_errors} 行因参数类型不合法未写入（请检查字体大小等须为数字）")
    if msgs and changed == 0:
        out["message"] = "；".join(msgs)
    elif msgs:
        out["message"] = "；".join(msgs)
    return out


_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
_STICKER_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".apng")


def _scan_dir(sub: str, exts: tuple[str, ...]) -> list[str]:
    d = os.path.join(get_data_root(), "inputs", sub)
    if not os.path.isdir(d):
        return []
    return sorted(
        f
        for f in os.listdir(d)
        if os.path.isfile(os.path.join(d, f)) and f.lower().endswith(exts)
    )


def _format_combo_name(pattern: str, video: str, sticker: str) -> str:
    v_base, v_ext = os.path.splitext(video)
    s_base, _ = os.path.splitext(sticker)
    name = (pattern or "{video}_{sticker}.mp4").format(
        video=v_base,
        sticker=s_base,
        ext=(v_ext.lstrip(".") or "mp4"),
    )
    if not os.path.splitext(name)[1]:
        name += v_ext or ".mp4"
    return name


def _sticker_bases_join(sticker_filenames: list[str]) -> str:
    parts: list[str] = []
    for fn in sticker_filenames:
        b, _ = os.path.splitext(fn or "")
        parts.append(b or "sticker")
    return "_".join(parts)


def _format_combo_name_quad(pattern: str, video: str, quad_stickers: list[str]) -> str:
    """四角随机时 {sticker} 为四张贴片主名以下划线连接（顺序：左上→右上→左下→右下）。"""
    v_base, v_ext = os.path.splitext(video)
    sticker_part = _sticker_bases_join(quad_stickers)
    name = (pattern or "{video}_{sticker}.mp4").format(
        video=v_base,
        sticker=sticker_part,
        ext=(v_ext.lstrip(".") or "mp4"),
    )
    if not os.path.splitext(name)[1]:
        name += v_ext or ".mp4"
    return name


def _pick_four_random_stickers(pool: list[str]) -> list[str]:
    """不少于 4 张：无放回随机 4 张；不足 4 张：有放回抽 4 次。"""
    if len(pool) >= 4:
        return random.sample(pool, 4)
    return random.choices(pool, k=4)


def _pick_four_random_stickers_balanced(pool: list[str], bag: list[str]) -> list[str]:
    """
    更均衡的四角随机：
    - pool >= 4：单个视频内不重复（无放回）
    - pool < 4 ：允许重复（有放回）
    - 跨视频尽量均匀：优先从 bag（打乱池）取，耗尽后重洗
    """
    if len(pool) < 4:
        return random.choices(pool, k=4)

    picked: list[str] = []
    used: set[str] = set()
    while len(picked) < 4:
        if not bag:
            bag.extend(pool)
            random.shuffle(bag)
        cand = bag.pop()
        if cand in used:
            continue
        used.add(cand)
        picked.append(cand)
    return picked


_STICKER_CORNER_PRESETS: tuple[str, ...] = (
    "top_left",
    "top_right",
    "bottom_left",
    "bottom_right",
)


@router.post("/generate-combinations")
async def generate_combinations(body: GenerateCombinationsBody) -> dict:
    """
    视频 × 贴片 笛卡尔积批量生成任务。
    每个组合 = 一条任务，输出文件名按 output_pattern 拼接。
    默认贴片一层；sticker_four_corners 时同一贴片在四角各一层；
    sticker_four_corners_random 时仅按视频出任务，每任务随机 4 张贴片占四角。
    其他字段沿用「个人默认值」。
    """
    videos: list[str] = []
    if body.video_names:
        videos = [v.strip() for v in body.video_names if v and v.strip()]
    elif body.scan_videos:
        videos = _scan_dir("videos", _VIDEO_EXTS)

    stickers: list[str] = []
    if body.sticker_names:
        stickers = [s.strip() for s in body.sticker_names if s and s.strip()]
    elif body.scan_stickers:
        stickers = _scan_dir("stickers", _STICKER_EXTS)

    if not videos or not stickers:
        return {
            "added": 0,
            "skipped": 0,
            "total": len(_read_rows()),
            "videos": len(videos),
            "stickers": len(stickers),
            "message": "没有可用的视频或贴片",
        }

    rows = _read_rows()
    existing_keys = set()
    for r in rows:
        existing_keys.add(
            (
                task_core._get(r, "视频文件名"),
                task_core._get(r, "贴片文件名"),
                task_core._get(r, "输出文件名"),
            )
        )

    preset = (body.sticker_preset or "bottom_right").strip().lower()
    scale = max(0.05, min(float(body.sticker_scale or 1.0), 10.0))
    sub_mode = (body.subtitle_mode or SubtitleMode.none).value

    added = 0
    skipped = 0
    fc_random = bool(body.sticker_four_corners and body.sticker_four_corners_random)

    def _emit_one(v: str, output_name: str, sticker_layers: list[StickerLayer], dedup_mid: str) -> None:
        nonlocal added, skipped
        key = (v, dedup_mid, output_name)
        if body.skip_existing and key in existing_keys:
            skipped += 1
            return
        cfg = TaskCreate(
            video_name=v,
            output_name=output_name,
            subtitle_mode=SubtitleMode(sub_mode),
            sticker_layers=sticker_layers,
        )
        new_row = task_create_to_row(cfg, None)
        headers = csv_headers_from_row(new_row)
        new_row = {h: new_row.get(h, "") for h in headers}
        rows.append(new_row)
        existing_keys.add(key)
        added += 1

    if fc_random:
        random_bag: list[str] = []
        for v in videos:
            quad = _pick_four_random_stickers_balanced(stickers, random_bag)
            output_name = _format_combo_name_quad(body.output_pattern, v, quad)
            dedup_mid = "|".join(quad)
            layers = [
                StickerLayer(file=quad[i], preset=_STICKER_CORNER_PRESETS[i], scale=scale)
                for i in range(4)
            ]
            _emit_one(v, output_name, layers, dedup_mid)
    else:
        for v in videos:
            for s in stickers:
                output_name = _format_combo_name(body.output_pattern, v, s)
                if body.sticker_four_corners:
                    sticker_layers = [
                        StickerLayer(file=s, preset=corner_p, scale=scale)
                        for corner_p in _STICKER_CORNER_PRESETS
                    ]
                    dedup_mid = s
                else:
                    sticker_layers = [StickerLayer(file=s, preset=preset, scale=scale)]
                    dedup_mid = s
                _emit_one(v, output_name, sticker_layers, dedup_mid)

    if added:
        _write_rows(rows)
    return {
        "added": added,
        "skipped": skipped,
        "total": len(rows),
        "videos": len(videos),
        "stickers": len(stickers),
    }


@router.post("/import-videos")
async def import_videos(body: ImportVideosBody) -> dict:
    video_dir = os.path.join(get_data_root(), "inputs", "videos")
    os.makedirs(video_dir, exist_ok=True)
    exts = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
    existing = {task_core._get(r, "视频文件名") for r in _read_rows()}
    names: List[str] = []
    if body.video_names:
        names = [n.strip() for n in body.video_names if n and n.strip()]
    elif body.scan:
        for f in sorted(os.listdir(video_dir)):
            if f.lower().endswith(exts):
                names.append(f)
    added = 0
    rows = _read_rows()
    for name in names:
        if not name or name in existing:
            continue
        template = task_core.normalize_task({}, base_dir=get_data_root())
        template["视频文件名"] = name
        base_name = os.path.splitext(name)[0]
        template["输出文件名"] = f"result_{name}"
        rows.append(template)
        existing.add(name)
        added += 1
    if added:
        _write_rows(rows)
    return {"added": added, "total": len(rows)}


@router.post("/remove-by-video-name")
async def remove_tasks_by_video_name(body: RemoveTasksByVideoNameBody, request: Request) -> dict:
    """仅从任务表移除指定视频文件名的所有行（源文件可能已缺失，供素材管理同步）。"""
    removed, remaining = purge_tasks_by_video_filename(body.video_name)
    if removed:
        rs = _runtime_store(request)
        if rs:
            rs.clear()
    return {"ok": True, "removed": removed, "remaining": remaining}


@router.post("/{task_id}/render")
async def render_one(task_id: str, request: Request) -> dict:
    rows = _read_rows()
    i = _row_index(task_id)
    if i < 0 or i >= len(rows):
        raise HTTPException(status_code=404, detail="任务不存在")
    root = get_data_root()
    rs = _runtime_store(request)
    ws = _ws_slug(request)
    _runner(request).run_render_row(
        str(i), rows[i], data_root=root, runtime=rs, workspace=ws
    )
    return {"status": "submitted", "task_id": str(i)}


@router.post("/{task_id}/asr")
async def asr_one(task_id: str, request: Request) -> dict:
    rows = _read_rows()
    i = _row_index(task_id)
    if i < 0 or i >= len(rows):
        raise HTTPException(status_code=404, detail="任务不存在")
    root = get_data_root()
    rs = _runtime_store(request)
    ws = _ws_slug(request)
    _runner(request).run_asr_row(str(i), rows[i], data_root=root, runtime=rs, workspace=ws)
    return {"status": "submitted", "task_id": str(i)}


@router.post("/batch-render")
async def batch_render(
    request: Request,
    body: Optional[BatchIdsBody] = Body(default=None),
) -> dict:
    rows = _read_rows()
    ids = None if body is None else body.ids
    selected: List[tuple[str, dict]] = []
    skipped_invalid = 0
    skipped_duplicate = 0
    if ids:
        seen: set[int] = set()
        for tid in ids:
            try:
                i = _row_index(tid)
            except HTTPException:
                skipped_invalid += 1
                continue
            if not (0 <= i < len(rows)):
                skipped_invalid += 1
                continue
            if i in seen:
                skipped_duplicate += 1
                continue
            seen.add(i)
            selected.append((str(i), rows[i]))
    else:
        selected = [(str(i), r) for i, r in enumerate(rows)]
    if not selected:
        return {
            "status": "noop",
            "total": 0,
            "requested": len(ids or []),
            "skipped_invalid": skipped_invalid,
            "skipped_duplicate": skipped_duplicate,
        }
    import os as _os

    cpu = max(1, (_os.cpu_count() or 4))
    if body is not None and body.max_workers:
        workers = max(1, min(int(body.max_workers), 16))
    else:
        # 沿用 video_batch 经验：默认 CPU/2，再夹到 4 以下，避免 FFmpeg 互相抢 IO
        workers = max(1, min(cpu // 2 or 1, 4))
    archive = bool(body.archive_videos) if body is not None else False
    root = get_data_root()
    rs = _runtime_store(request)
    ws = _ws_slug(request)
    _runner(request).run_batch_render(
        selected,
        data_root=root,
        runtime=rs,
        max_workers=workers,
        archive_videos=archive,
        workspace=ws,
    )
    return {
        "status": "submitted",
        "total": len(selected),
        "requested": (len(ids) if ids else len(selected)),
        "skipped_invalid": skipped_invalid,
        "skipped_duplicate": skipped_duplicate,
        "max_workers": workers,
        "archive_videos": archive,
    }


@router.post("/batch-asr")
async def batch_asr(
    request: Request,
    body: Optional[BatchIdsBody] = Body(default=None),
) -> dict:
    rows = _read_rows()
    ids = None if body is None else body.ids
    selected: List[tuple[str, dict]] = []
    skipped_invalid = 0
    skipped_duplicate = 0
    if ids:
        seen: set[int] = set()
        for tid in ids:
            try:
                i = _row_index(tid)
            except HTTPException:
                skipped_invalid += 1
                continue
            if not (0 <= i < len(rows)):
                skipped_invalid += 1
                continue
            if i in seen:
                skipped_duplicate += 1
                continue
            seen.add(i)
            selected.append((str(i), rows[i]))
    else:
        selected = [(str(i), r) for i, r in enumerate(rows)]
    if not selected:
        return {
            "status": "noop",
            "total": 0,
            "requested": len(ids or []),
            "skipped_invalid": skipped_invalid,
            "skipped_duplicate": skipped_duplicate,
        }
    root = get_data_root()
    rs = _runtime_store(request)
    ws = _ws_slug(request)
    _runner(request).run_batch_asr(selected, data_root=root, runtime=rs, workspace=ws)
    return {
        "status": "submitted",
        "total": len(selected),
        "requested": (len(ids) if ids else len(selected)),
        "skipped_invalid": skipped_invalid,
        "skipped_duplicate": skipped_duplicate,
    }


@router.post("/batch-delete")
async def batch_delete(body: BatchDeleteBody, request: Request) -> dict:
    """按行号批量删除；不可删至任务表为空（与单条 delete 一致）。"""
    rows = _read_rows()
    indices: set[int] = set()
    for tid in body.ids:
        try:
            i = int(str(tid).strip())
        except ValueError:
            continue
        if 0 <= i < len(rows):
            indices.add(i)
    if not indices:
        return {"ok": True, "deleted": 0, "remaining": len(rows)}
    if len(rows) - len(indices) < 1:
        raise HTTPException(
            status_code=400,
            detail="任务表不能为空：请至少保留一行，或取消部分勾选后再删",
        )
    for i in sorted(indices, reverse=True):
        rows.pop(i)
    _write_rows(rows)
    rs = _runtime_store(request)
    if rs:
        rs.clear()
    return {"ok": True, "deleted": len(indices), "remaining": len(rows)}


@router.post("/batch/cancel")
async def cancel_batch_tasks(request: Request) -> dict:
    """中止当前工作区正在进行的批量 ASR / 顺序批量渲染（在「条与条之间」生效）。"""
    _runner(request).request_batch_cancel()
    return {"ok": True, "message": "已请求中止当前批量任务"}


@router.post("/{task_id}/stop")
async def stop_task(task_id: str, request: Request) -> dict:
    """终止该任务行正在进行的 ASR 或单任务渲染（子进程 terminate）。"""
    ok = _runner(request).cancel_task(task_id)
    if not ok:
        return {
            "ok": False,
            "message": "没有正在运行的子进程（可能已完成，或本行未在跑 ASR/渲染）",
            "task_id": task_id,
        }
    return {"ok": True, "message": "已发送停止", "task_id": task_id}
