"""CSV 行（中文列名）与 API TaskCreate / TaskUpdate 之间的转换。"""
from __future__ import annotations

import csv
import json
import os
from typing import Any, Dict, List, Optional

from app.models.schemas import StickerLayer, SubtitleMode, TaskCreate, TaskUpdate

import task_core


def _bool_to_cn(b: bool) -> str:
    return "1" if b else "0"


def _cn_to_bool(v: str, default: bool = True) -> bool:
    s = (v or "").strip().lower()
    if s in ("", "nan", "none"):
        return default
    return s in ("1", "true", "yes", "y", "on")


def _cn_to_int(v: str, default: int) -> int:
    try:
        return int(float((v or "").strip()))
    except (TypeError, ValueError):
        return default


def _cn_to_float(v: str, default: float) -> float:
    try:
        return float((v or "").strip())
    except (TypeError, ValueError):
        return default


def row_to_task_create(row: Dict[str, str]) -> TaskCreate:
    from app.data_root import get_data_root

    row = task_core.normalize_task(row, base_dir=get_data_root())
    raw = task_core._get(row, "贴片列表JSON", "").strip()
    layers: List[StickerLayer] = []
    if raw:
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            items = None
        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                try:
                    scale = float(it.get("scale", it.get("贴片缩放比例", 1.0)))
                except (TypeError, ValueError):
                    scale = 1.0
                try:
                    start = float(it.get("start", it.get("贴片开始秒", 0)))
                except (TypeError, ValueError):
                    start = 0.0
                try:
                    end = float(it.get("end", it.get("贴片结束秒", -1)))
                except (TypeError, ValueError):
                    end = -1.0
                layers.append(
                    StickerLayer(
                        file=str(it.get("file") or it.get("贴片文件名") or "").strip(),
                        preset=str(it.get("preset") or it.get("贴片预设位置") or "top_right").strip(),
                        scale=scale,
                        x=str(it.get("x", it.get("贴片X坐标", "W-w-10")) or "W-w-10"),
                        y=str(it.get("y", it.get("贴片Y坐标", "10")) or "10"),
                        start=start,
                        end=end,
                    )
                )
    # 兼容旧 CSV：若缺少「贴片列表JSON」列，回退读取单层旧字段，保证编辑页/预览可见
    if not layers:
        legacy_file = task_core._get(row, "贴片文件名", "").strip()
        if legacy_file:
            try:
                legacy_scale = float(task_core._get(row, "贴片缩放比例", "1.0") or 1.0)
            except (TypeError, ValueError):
                legacy_scale = 1.0
            try:
                legacy_start = float(task_core._get(row, "贴片开始秒", "0") or 0)
            except (TypeError, ValueError):
                legacy_start = 0.0
            try:
                legacy_end = float(task_core._get(row, "贴片结束秒", "-1") or -1)
            except (TypeError, ValueError):
                legacy_end = -1.0
            layers.append(
                StickerLayer(
                    file=legacy_file,
                    preset=task_core._get(row, "贴片预设位置", "top_right"),
                    scale=legacy_scale,
                    x=task_core._get(row, "贴片X坐标", "W-w-10"),
                    y=task_core._get(row, "贴片Y坐标", "10"),
                    start=legacy_start,
                    end=legacy_end,
                )
            )
    sm = task_core._get(row, "字幕模式", "auto").lower()
    try:
        subtitle_mode = SubtitleMode(sm)
    except ValueError:
        subtitle_mode = SubtitleMode.auto

    return TaskCreate(
        video_name=task_core._get(row, "视频文件名"),
        output_name=task_core._get(row, "输出文件名"),
        subtitle_mode=subtitle_mode,
        manual_subtitle_priority=_cn_to_bool(task_core._get(row, "人工字幕优先", "1"), True),
        force_asr=_cn_to_bool(task_core._get(row, "强制重做ASR", "0"), False),
        save_asr_to_inputs=_cn_to_bool(task_core._get(row, "保存ASR到inputs", "1"), True),
        align_script_asr=_cn_to_bool(task_core._get(row, "按文案纠偏ASR", "1"), True),
        asr_model=task_core._get(row, "ASR模型", "base"),
        asr_language=task_core._get(row, "识别语言", "zh"),
        subtitle_rhythm=task_core._get(row, "字幕节奏", "auto"),
        subtitle_max_chars=max(8, _cn_to_int(task_core._get(row, "字幕单条最大字数", "22"), 22)),
        subtitle_min_duration=max(0.2, _cn_to_float(task_core._get(row, "字幕最短停留秒", "0.8"), 0.8)),
        font_name=task_core._get(row, "字体名称", "Microsoft YaHei"),
        font_size=int(task_core._get(row, "字体大小", "24") or 24),
        primary_color=task_core._get(row, "字幕颜色", "FFFFFF"),
        outline_color=task_core._get(row, "描边颜色", "000000"),
        subtitle_position=task_core._get(row, "字幕位置", "bottom"),
        subtitle_margin_v=int(task_core._get(row, "字幕边距", "25") or 25),
        subtitle_y_offset=int(task_core._get(row, "字幕Y偏移", "0") or 0),
        script_text=task_core._get(row, "口播文案", ""),
        sticker_layers=layers,
        sticker_avoid_subtitle=_cn_to_bool(task_core._get(row, "贴片避让字幕", "1"), True),
        sticker_avoid_padding=max(0, _cn_to_int(task_core._get(row, "贴片避让边距", "12"), 12)),
    )


def task_create_to_row(cfg: TaskCreate, prev: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    from app.data_root import get_data_root

    base = task_core.normalize_task(prev or {}, base_dir=get_data_root())
    layers_json = ""
    if cfg.sticker_layers:
        arr: List[Dict[str, Any]] = []
        for L in cfg.sticker_layers:
            arr.append(
                {
                    "file": L.file,
                    "preset": L.preset,
                    "scale": L.scale,
                    "x": L.x,
                    "y": L.y,
                    "start": L.start,
                    "end": L.end,
                }
            )
        layers_json = json.dumps(arr, ensure_ascii=False)
    row: Dict[str, str] = {
        **base,
        "视频文件名": cfg.video_name.strip(),
        "输出文件名": (cfg.output_name or "").strip(),
        "贴片列表JSON": layers_json,
        "贴片文件名": cfg.sticker_layers[0].file if cfg.sticker_layers else "",
        "贴片预设位置": cfg.sticker_layers[0].preset if cfg.sticker_layers else base.get("贴片预设位置", "top_right"),
        "贴片缩放比例": str(cfg.sticker_layers[0].scale) if cfg.sticker_layers else base.get("贴片缩放比例", "1.0"),
        "贴片X坐标": cfg.sticker_layers[0].x if cfg.sticker_layers else base.get("贴片X坐标", "W-w-10"),
        "贴片Y坐标": cfg.sticker_layers[0].y if cfg.sticker_layers else base.get("贴片Y坐标", "10"),
        "贴片开始秒": str(int(cfg.sticker_layers[0].start)) if cfg.sticker_layers else base.get("贴片开始秒", "0"),
        "贴片结束秒": (
            str(int(cfg.sticker_layers[0].end))
            if cfg.sticker_layers and float(cfg.sticker_layers[0].end) == int(cfg.sticker_layers[0].end)
            else (str(cfg.sticker_layers[0].end) if cfg.sticker_layers else base.get("贴片结束秒", "-1"))
        ),
        "字幕模式": cfg.subtitle_mode.value,
        "人工字幕优先": _bool_to_cn(cfg.manual_subtitle_priority),
        "强制重做ASR": _bool_to_cn(cfg.force_asr),
        "保存ASR到inputs": _bool_to_cn(cfg.save_asr_to_inputs),
        "按文案纠偏ASR": _bool_to_cn(cfg.align_script_asr),
        "ASR模型": cfg.asr_model,
        "识别语言": cfg.asr_language,
        "字幕节奏": cfg.subtitle_rhythm,
        "字幕单条最大字数": str(cfg.subtitle_max_chars),
        "字幕最短停留秒": str(cfg.subtitle_min_duration),
        "字体名称": cfg.font_name,
        "字体大小": str(cfg.font_size),
        "字幕颜色": cfg.primary_color.lstrip("#"),
        "描边颜色": cfg.outline_color.lstrip("#"),
        "字幕位置": cfg.subtitle_position,
        "字幕边距": str(cfg.subtitle_margin_v),
        "字幕Y偏移": str(cfg.subtitle_y_offset),
        "口播文案": cfg.script_text or "",
        "贴片避让字幕": _bool_to_cn(cfg.sticker_avoid_subtitle),
        "贴片避让边距": str(cfg.sticker_avoid_padding),
    }
    if not cfg.sticker_layers:
        row["贴片文件名"] = ""
        row["贴片列表JSON"] = ""
    return task_core.sync_legacy_sticker_fields_from_json(row)


def merge_update(prev: Dict[str, str], upd: TaskUpdate) -> Dict[str, str]:
    cfg = row_to_task_create(prev)
    data = cfg.model_dump()
    patch = upd.model_dump(exclude_unset=True)
    for k, v in patch.items():
        if k == "sticker_layers" and v is not None:
            data[k] = [StickerLayer(**x) if isinstance(x, dict) else x for x in v]
        elif k == "subtitle_mode" and v is not None:
            data[k] = v if isinstance(v, str) else v.value
        elif v is not None:
            data[k] = v
    if isinstance(data.get("subtitle_mode"), str):
        data["subtitle_mode"] = SubtitleMode(data["subtitle_mode"])
    new_cfg = TaskCreate(**data)
    return task_create_to_row(new_cfg, prev)


def csv_headers_from_row(row: Dict[str, str]) -> List[str]:
    """保持与现有 tasks.csv 相同的列顺序（以首行为准）。"""
    from app.data_root import get_data_root

    path = os.path.join(get_data_root(), "config", "tasks.csv")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            r = csv.reader(f)
            header = next(r, None)
            if header:
                # 旧表头可能缺失新增列（如「贴片列表JSON」）；这里追加缺失列，避免写入时丢字段。
                out = list(header)
                seen = set(out)
                for k in row.keys():
                    if k not in seen:
                        out.append(k)
                        seen.add(k)
                return out
    return list(row.keys())
