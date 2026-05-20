from __future__ import annotations

import json
import os
import uuid
from typing import Any

import task_core
from app.data_root import get_data_root
from app.models.schemas import (
    AsrLexiconPutBody,
    AsrLexiconResponse,
    OutputEncodingBody,
    PresetCreate,
    PresetDraftGenerateBody,
    PresetDraftResponse,
    PresetItem,
    SettingsIniResponse,
    UserDefaultsResponse,
)
from fastapi import APIRouter, HTTPException
from utils import load_settings
from video_engine import pick_video_encoder  # type: ignore

router = APIRouter()


def _presets_path() -> str:
    return os.path.join(get_data_root(), "config", "web_presets.json")


def _load_presets() -> list[dict[str, Any]]:
    p = _presets_path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_presets(items: list[dict[str, Any]]) -> None:
    p = _presets_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def _normalize_kind(kind: str) -> str:
    raw = (kind or "subtitle").strip().lower()
    if raw in ("sticker", "贴片", "水印", "角标", "stickers"):
        return "sticker"
    return "subtitle"


def _preset_name_by_desc(desc: str, kind: str) -> str:
    s = (desc or "").strip()
    if not s:
        return "新预设草案"
    short = s[:18].replace("\n", " ").strip()
    if kind == "sticker":
        return f"贴片草案·{short}"
    return f"字幕草案·{short}"


def _subtitle_draft_from_desc(desc: str) -> tuple[dict[str, Any], list[str]]:
    text = (desc or "").lower()
    data: dict[str, Any] = {
        "font_name": "Microsoft YaHei",
        "font_size": 24,
        "primary_color": "FFFFFF",
        "outline_color": "000000",
        "subtitle_position": "bottom",
        "subtitle_margin_v": 25,
        "subtitle_y_offset": 0,
        "subtitle_mode": "auto",
        "asr_model": "base",
        "asr_language": "zh",
        "subtitle_max_chars": 22,
        "subtitle_min_duration": 0.8,
    }
    hints: list[str] = []

    if any(k in text for k in ("英文", "english", "en ")) and "中英" not in text:
        data["asr_language"] = "en"
        hints.append("已按描述推测识别语言为英文（en）")
    if any(k in text for k in ("日文", "日语", "japanese", "jp")):
        data["asr_language"] = "ja"
        hints.append("已按描述推测识别语言为日文（ja）")

    if any(k in text for k in ("大字", "字大", "醒目", "标题感")):
        data["font_size"] = 32
        hints.append("按“大字/醒目”提升了字体大小")
    elif any(k in text for k in ("小字", "字小", "不挡画面")):
        data["font_size"] = 20
        hints.append("按“小字/不挡画面”降低了字体大小")

    if any(k in text for k in ("上方", "顶部")):
        data["subtitle_position"] = "top"
    if any(k in text for k in ("居中", "中间")):
        data["subtitle_position"] = "center"

    if any(k in text for k in ("白字黑边", "白字 黑边", "白色")):
        data["primary_color"] = "FFFFFF"
        data["outline_color"] = "000000"
    if any(k in text for k in ("黄字", "黄色")):
        data["primary_color"] = "FFD400"
    if any(k in text for k in ("黑字白边", "黑色")):
        data["primary_color"] = "111111"
        data["outline_color"] = "F2F2F2"

    if any(k in text for k in ("快节奏", "短句", "口播快")):
        data["subtitle_max_chars"] = 18
        data["subtitle_min_duration"] = 0.6
    elif any(k in text for k in ("慢一点", "长句", "稳定")):
        data["subtitle_max_chars"] = 26
        data["subtitle_min_duration"] = 1.0

    if any(k in text for k in ("高精度", "更准", "质量优先")):
        data["asr_model"] = "medium"
    elif any(k in text for k in ("快速", "快一点", "先跑通", "试跑")):
        data["asr_model"] = "tiny"

    if any(k in text for k in ("只用人工字幕", "只用字幕文件", "custom")):
        data["subtitle_mode"] = "custom"
    elif any(k in text for k in ("无字幕", "不要字幕", "none")):
        data["subtitle_mode"] = "none"

    return data, hints


def _sticker_draft_from_desc(desc: str) -> tuple[dict[str, Any], list[str]]:
    text = (desc or "").lower()
    preset = "top_right"
    if "左上" in text:
        preset = "top_left"
    elif "左下" in text:
        preset = "bottom_left"
    elif "右下" in text:
        preset = "bottom_right"
    elif "中间" in text or "居中" in text:
        preset = "center"
    scale = 1.0
    if any(k in text for k in ("小一点", "缩小", "低调")):
        scale = 0.6
    elif any(k in text for k in ("大一点", "放大", "醒目")):
        scale = 1.3
    data: dict[str, Any] = {
        "file": "",
        "preset": preset,
        "scale": scale,
        "x": "W-w-10",
        "y": "10",
        "start": 0,
        "end": -1,
    }
    hints = ["请把 file 改成 inputs/stickers 中真实文件名，例如 logo.png"]
    return data, hints


@router.get("/settings", response_model=SettingsIniResponse)
async def get_settings_ini() -> SettingsIniResponse:
    cfg = load_settings(task_core.BASE_DIR)
    sections: dict[str, dict[str, str]] = {}
    for sec in cfg.sections():
        sections[sec] = {k: str(v) for k, v in cfg.items(sec)}
    return SettingsIniResponse(sections=sections)


@router.put("/output-encoding")
async def put_output_encoding(body: OutputEncodingBody) -> dict:
    """更新 [output] 中的 use_gpu / video_codec（其余 audio_* 不变）。"""
    mode = (body.use_gpu or "auto").strip().lower()
    if mode not in ("auto", "gpu", "cpu"):
        raise HTTPException(status_code=400, detail="use_gpu 必须是 auto、gpu 或 cpu")
    vc_raw = body.video_codec if body.video_codec is not None else ""
    vc = str(vc_raw).strip().lower()
    ini_path = os.path.join(task_core.BASE_DIR, "config", "settings.ini")
    os.makedirs(os.path.dirname(ini_path), exist_ok=True)
    cfg = load_settings(task_core.BASE_DIR)
    if not cfg.has_section("output"):
        cfg.add_section("output")
    cfg.set("output", "use_gpu", mode)
    cfg.set("output", "video_codec", vc)
    with open(ini_path, "w", encoding="utf-8") as f:
        cfg.write(f)

    explicit = vc
    if mode == "auto" and explicit == "libx264":
        explicit = ""
    if mode == "gpu" and explicit == "libx264":
        explicit = ""
    eff, src = pick_video_encoder(mode=mode, explicit=explicit)
    return {"ok": True, "use_gpu": mode, "video_codec": vc, "effective_encoder": eff, "pick_source": src}


@router.get("/user-defaults", response_model=UserDefaultsResponse)
async def get_user_defaults() -> UserDefaultsResponse:
    return UserDefaultsResponse(values=task_core.load_user_task_defaults(get_data_root()))


@router.put("/user-defaults", response_model=UserDefaultsResponse)
async def put_user_defaults(body: UserDefaultsResponse) -> UserDefaultsResponse:
    task_core.save_user_task_defaults(body.values, get_data_root())
    return UserDefaultsResponse(values=task_core.load_user_task_defaults(get_data_root()))


_LEXICON_MAX_PAIRS = 1000
_LEXICON_MAX_LEN = 64


def _asr_lexicon_path() -> str:
    return os.path.join(get_data_root(), "config", "asr_lexicon.json")


def _normalize_lexicon_put(raw: dict[str, Any]) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="replacements 须为 JSON 对象")
    out: dict[str, str] = {}
    for k, v in raw.items():
        sk = str(k).strip()
        sv = str(v).strip()
        if not sk or not sv or sk == sv:
            continue
        if len(sk) > _LEXICON_MAX_LEN or len(sv) > _LEXICON_MAX_LEN:
            raise HTTPException(
                status_code=400,
                detail=f"单条错词/正词长度请勿超过 {_LEXICON_MAX_LEN} 字",
            )
        out[sk] = sv
    if len(out) > _LEXICON_MAX_PAIRS:
        raise HTTPException(
            status_code=400,
            detail=f"词条数量请勿超过 {_LEXICON_MAX_PAIRS} 条",
        )
    return out


@router.get("/asr-lexicon", response_model=AsrLexiconResponse)
async def get_asr_lexicon() -> AsrLexiconResponse:
    path = _asr_lexicon_path()
    if not os.path.isfile(path):
        return AsrLexiconResponse(replacements={})
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读取 asr_lexicon 失败: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("replacements"), dict):
        mapping = data.get("replacements") or {}
    elif isinstance(data, dict):
        mapping = {k: v for k, v in data.items() if k != "replacements"}
    else:
        mapping = {}
    repl: dict[str, str] = {}
    if isinstance(mapping, dict):
        for k, v in mapping.items():
            sk = str(k).strip()
            sv = str(v).strip()
            if sk and sv and sk != sv:
                repl[sk] = sv
    return AsrLexiconResponse(replacements=repl)


@router.put("/asr-lexicon", response_model=AsrLexiconResponse)
async def put_asr_lexicon(body: AsrLexiconPutBody) -> AsrLexiconResponse:
    repl = _normalize_lexicon_put(body.replacements)
    path = _asr_lexicon_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # 长键优先写入，与引擎加载后排序一致，便于人工阅读
    ordered = dict(sorted(repl.items(), key=lambda kv: len(kv[0]), reverse=True))
    payload = {"replacements": ordered}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"写入失败: {exc}") from exc
    try:
        from asr_engine import clear_asr_lexicon_cache

        clear_asr_lexicon_cache()
    except Exception:
        pass
    return AsrLexiconResponse(replacements=ordered)


@router.get("/presets", response_model=list[PresetItem])
async def list_presets() -> list[PresetItem]:
    out: list[PresetItem] = []
    for i, p in enumerate(_load_presets()):
        if not isinstance(p, dict):
            continue
        out.append(
            PresetItem(
                id=str(p.get("id", i)),
                name=str(p.get("name", f"预设{i}")),
                kind=str(p.get("kind", "subtitle")),
                data=dict(p.get("data", {})),
            )
        )
    return out


@router.post("/presets", response_model=PresetItem)
async def create_preset(body: PresetCreate) -> PresetItem:
    items = _load_presets()
    new_id = uuid.uuid4().hex[:12]
    entry = {"id": new_id, "name": body.name, "kind": body.kind, "data": body.data}
    items.append(entry)
    _save_presets(items)
    return PresetItem(id=new_id, name=body.name, kind=body.kind, data=body.data)


@router.put("/presets/{preset_id}", response_model=PresetItem)
async def update_preset(preset_id: str, body: PresetCreate) -> PresetItem:
    items = _load_presets()
    for i, p in enumerate(items):
        if str(p.get("id")) == preset_id:
            items[i] = {"id": preset_id, "name": body.name, "kind": body.kind, "data": body.data}
            _save_presets(items)
            return PresetItem(id=preset_id, name=body.name, kind=body.kind, data=body.data)
    raise HTTPException(status_code=404, detail="预设不存在")


@router.delete("/presets/{preset_id}")
async def delete_preset(preset_id: str) -> dict:
    items = _load_presets()
    new_items = [p for p in items if str(p.get("id")) != preset_id]
    if len(new_items) == len(items):
        raise HTTPException(status_code=404, detail="预设不存在")
    _save_presets(new_items)
    return {"ok": True}


@router.post("/presets/draft", response_model=PresetDraftResponse)
async def generate_preset_draft(body: PresetDraftGenerateBody) -> PresetDraftResponse:
    desc = (body.description or "").strip()
    if not desc:
        raise HTTPException(status_code=400, detail="请先输入需求描述，再生成草案")
    kind = _normalize_kind(body.kind)
    if kind == "sticker":
        data, hints = _sticker_draft_from_desc(desc)
    else:
        data, hints = _subtitle_draft_from_desc(desc)
    return PresetDraftResponse(
        name_suggestion=_preset_name_by_desc(desc, kind),
        kind=kind,
        data=data,
        hints=hints,
    )
