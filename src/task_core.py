import csv
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from asr_engine import apply_lexicon_to_srt_file, generate_srt_from_video
from utils import setup_project_dirs
from video_engine import build_subtitle_style, process_video, probe_media_duration_seconds


def _resolve_base_dir() -> str:
    """
    开发态：项目根目录（src 的上一级）
    打包态：exe 所在目录（剪辑人员可直接解压即用）
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


BASE_DIR = _resolve_base_dir()
os.environ.setdefault("VIDEOCLIPGROUP_BASE_DIR", BASE_DIR)
CSV_CONFIG_PATH = os.path.join(BASE_DIR, "config", "tasks.csv")
USER_TASK_DEFAULTS_PATH = os.path.join(BASE_DIR, "config", "user_task_defaults.json")

# 个人默认：写入 JSON，新建任务时合并；不含每任务独有的视频/输出文件名
USER_DEFAULT_FIELD_KEYS = [
    "贴片文件名",
    "贴片列表JSON",
    "贴片预设位置",
    "贴片缩放比例",
    "贴片X坐标",
    "贴片Y坐标",
    "贴片开始秒",
    "贴片结束秒",
    "贴片避让字幕",
    "贴片避让边距",
    "字幕模式",
    "人工字幕优先",
    "强制重做ASR",
    "保存ASR到inputs",
    "按文案纠偏ASR",
    "ASR模型",
    "识别语言",
    "字幕节奏",
    "字幕单条最大字数",
    "字幕最短停留秒",
    "字体名称",
    "字体大小",
    "字幕颜色",
    "描边颜色",
    "字幕位置",
    "字幕边距",
    "字幕Y偏移",
    "口播文案",
]


def _user_task_defaults_path(base_dir: str = BASE_DIR) -> str:
    return os.path.join(base_dir, "config", "user_task_defaults.json")


def load_user_task_defaults(base_dir: str = BASE_DIR) -> Dict[str, str]:
    path = _user_task_defaults_path(base_dir)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items() if k in USER_DEFAULT_FIELD_KEYS}
    except Exception:
        return {}


def save_user_task_defaults(values: Dict[str, str], base_dir: str = BASE_DIR) -> None:
    path = _user_task_defaults_path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {k: str(values.get(k, "")).strip() for k in USER_DEFAULT_FIELD_KEYS}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def read_tasks_from_csv(file_path: str) -> List[Dict[str, str]]:
    tasks: List[Dict[str, str]] = []
    with open(file_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tasks.append({k: (v or "").strip() for k, v in row.items()})
    return tasks


def write_tasks_to_csv(file_path: str, tasks: List[Dict[str, str]]) -> None:
    if not tasks:
        return
    headers = list(tasks[0].keys())
    with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(tasks)


def _get(row: Dict[str, str], key: str, default: str = "") -> str:
    v = row.get(key, default)
    return default if (v in ("", "nan", "None", None)) else str(v).strip()


def _get_float(row: Dict[str, str], key: str, default: float) -> float:
    v = _get(row, key, "")
    try:
        return float(v)
    except (ValueError, TypeError):
        return default


def normalize_task(row: Dict[str, str], base_dir: str = BASE_DIR) -> Dict[str, str]:
    """Fill missing keys for UI/cloud compatibility."""
    defaults = {
        "视频文件名": "",
        "输出文件名": "",
        "贴片文件名": "",
        "贴片列表JSON": "",
        "贴片预设位置": "top_right",
        "贴片缩放比例": "1.0",
        "贴片X坐标": "W-w-10",
        "贴片Y坐标": "10",
        "贴片开始秒": "0",
        "贴片结束秒": "-1",
        "贴片避让字幕": "1",
        "贴片避让边距": "12",
        "字幕模式": "auto",
        "人工字幕优先": "1",
        "强制重做ASR": "0",
        "保存ASR到inputs": "1",
        "按文案纠偏ASR": "1",
        "ASR模型": "base",
        "识别语言": "zh",
        "字幕节奏": "auto",
        "字幕单条最大字数": "22",
        "字幕最短停留秒": "0.8",
        "字体名称": "Microsoft YaHei",
        "字体大小": "24",
        "字幕颜色": "FFFFFF",
        "描边颜色": "000000",
        "字幕位置": "bottom",
        "字幕边距": "25",
        "字幕Y偏移": "0",
        "口播文案": "",
    }
    defaults.update(load_user_task_defaults(base_dir))
    out = dict(defaults)
    out.update({k: str(v) for k, v in row.items()})
    return out


def _apply_sticker_preset(preset: str, x: str, y: str) -> tuple:
    p = (preset or "custom").strip().lower()
    mapping = {
        "top_left": ("10", "10"),
        "top_right": ("W-w-10", "10"),
        "bottom_left": ("10", "H-h-10"),
        "bottom_right": ("W-w-10", "H-h-10"),
        "center": ("(W-w)/2", "(H-h)/2"),
    }
    if p in mapping:
        return mapping[p]
    return x or "W-w-10", y or "10"


def _sticker_item_from_dict(it: Dict[str, Any], base_dir: str) -> Optional[Dict[str, Any]]:
    if not isinstance(it, dict):
        return None
    fname = str(it.get("file") or it.get("贴片文件名") or "").strip()
    if not fname:
        return None
    path = os.path.join(base_dir, "inputs", "stickers", fname)
    preset = str(it.get("preset") or it.get("贴片预设位置") or "custom").strip().lower()
    try:
        scale = float(it.get("scale", it.get("贴片缩放比例", 1.0)))
    except (TypeError, ValueError):
        scale = 1.0
    sx = str(it.get("x", it.get("贴片X坐标", "")) or "").strip()
    sy = str(it.get("y", it.get("贴片Y坐标", "")) or "").strip()
    sx, sy = _apply_sticker_preset(preset, sx, sy)
    try:
        start = float(it.get("start", it.get("贴片开始秒", 0)))
    except (TypeError, ValueError):
        start = 0.0
    try:
        end = float(it.get("end", it.get("贴片结束秒", -1)))
    except (TypeError, ValueError):
        end = -1.0
    return {
        "path": path,
        "preset": preset,
        "x": sx,
        "y": sy,
        "start": start,
        "end": end,
        "scale": scale,
    }


def build_sticker_specs(row: Dict[str, str], base_dir: str = BASE_DIR) -> List[Dict[str, Any]]:
    """Resolve overlay list for video_engine (paths may not exist — engine skips)."""
    row = normalize_task(row, base_dir=base_dir)
    raw = _get(row, "贴片列表JSON", "").strip()
    if raw:
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            items = None
        if isinstance(items, list):
            specs: List[Dict[str, Any]] = []
            for it in items:
                spec = _sticker_item_from_dict(it, base_dir)
                if spec:
                    specs.append(spec)
            return specs

    sticker_name = _get(row, "贴片文件名")
    if not sticker_name:
        return []
    sticker_path = os.path.join(base_dir, "inputs", "stickers", sticker_name)
    sticker_anchor = _get(row, "贴片预设位置", "top_right").lower()
    sticker_scale = _get_float(row, "贴片缩放比例", 1.0)
    sticker_x = _get(row, "贴片X坐标", "W-w-10")
    sticker_y = _get(row, "贴片Y坐标", "10")
    sticker_x, sticker_y = _apply_sticker_preset(sticker_anchor, sticker_x, sticker_y)
    sticker_start = _get_float(row, "贴片开始秒", 0.0)
    sticker_end = _get_float(row, "贴片结束秒", -1.0)
    return [{
        "path": sticker_path,
        "preset": sticker_anchor,
        "x": sticker_x,
        "y": sticker_y,
        "start": sticker_start,
        "end": sticker_end,
        "scale": sticker_scale,
    }]


def sync_legacy_sticker_fields_from_json(row: Dict[str, str]) -> Dict[str, str]:
    """Keep first sticker in legacy columns for旧版 CSV / 脚本兼容。"""
    row = dict(row)
    raw = _get(row, "贴片列表JSON", "").strip()
    if not raw:
        return row
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return row
    if not isinstance(items, list) or not items:
        row["贴片文件名"] = ""
        return row
    first = items[0] if isinstance(items[0], dict) else {}
    row["贴片文件名"] = str(first.get("file") or first.get("贴片文件名") or "").strip()
    row["贴片预设位置"] = str(first.get("preset") or first.get("贴片预设位置") or "custom").strip() or "custom"
    try:
        row["贴片缩放比例"] = str(float(first.get("scale", first.get("贴片缩放比例", 1.0))))
    except (TypeError, ValueError):
        row["贴片缩放比例"] = "1.0"
    row["贴片X坐标"] = str(first.get("x", first.get("贴片X坐标", "")) or "").strip() or row.get("贴片X坐标", "W-w-10")
    row["贴片Y坐标"] = str(first.get("y", first.get("贴片Y坐标", "")) or "").strip() or row.get("贴片Y坐标", "10")
    try:
        row["贴片开始秒"] = str(int(float(first.get("start", first.get("贴片开始秒", 0)))))
    except (TypeError, ValueError):
        row["贴片开始秒"] = "0"
    try:
        end_v = float(first.get("end", first.get("贴片结束秒", -1)))
        row["贴片结束秒"] = str(int(end_v)) if end_v == int(end_v) else str(end_v)
    except (TypeError, ValueError):
        row["贴片结束秒"] = "-1"
    return row


STICKER_PRESET_ROW_KEYS = (
    "贴片文件名",
    "贴片列表JSON",
    "贴片预设位置",
    "贴片缩放比例",
    "贴片X坐标",
    "贴片Y坐标",
    "贴片开始秒",
    "贴片结束秒",
)

_CN_STICKER_TO_JSON = (
    ("贴片文件名", "file"),
    ("贴片预设位置", "preset"),
    ("贴片缩放比例", "scale"),
    ("贴片X坐标", "x"),
    ("贴片Y坐标", "y"),
    ("贴片开始秒", "start"),
    ("贴片结束秒", "end"),
)


def merge_sticker_preset_into_task_row(
    row: Dict[str, str], preset: Dict[str, Any], base_dir: str = BASE_DIR
) -> Dict[str, str]:
    """
    将贴片样式预设合并到单行任务：更新 legacy 列，并在存在「贴片列表JSON」时同步第 0 层。
    用于「贴纸预设→全部任务」等批量操作；与 Web 端多贴片预设一致。
    """
    row = dict(normalize_task(row, base_dir=base_dir))
    if not preset:
        return row

    if "贴片列表JSON" in preset and not str(preset.get("贴片列表JSON", "")).strip():
        row["贴片列表JSON"] = ""
        nd = normalize_task({}, base_dir=base_dir)
        for cn, _ in _CN_STICKER_TO_JSON:
            row[cn] = str(preset[cn]).strip() if cn in preset else nd.get(cn, "")
        return row

    # Web「另存为预设」等场景：整表替换为多图层 JSON（键不在 _CN_STICKER_TO_JSON 里，原先会漏掉）
    _pj = preset.get("贴片列表JSON")
    if _pj is not None and str(_pj).strip():
        row["贴片列表JSON"] = str(_pj).strip()
        return sync_legacy_sticker_fields_from_json(row)

    raw = row.get("贴片列表JSON", "").strip()
    items: Any = None
    if raw:
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            items = None

    if isinstance(items, list) and items:
        new_items: List[Any] = []
        for idx, it in enumerate(items):
            if not isinstance(it, dict):
                new_items.append(it)
                continue
            d = dict(it)
            if idx == 0:
                for cn, jk in _CN_STICKER_TO_JSON:
                    if cn in preset:
                        d[jk] = str(preset[cn]).strip()
            new_items.append(d)
        pruned = [
            x
            for x in new_items
            if isinstance(x, dict) and str(x.get("file") or x.get("贴片文件名") or "").strip()
        ]
        row["贴片列表JSON"] = json.dumps(pruned, ensure_ascii=False) if pruned else ""
        if not pruned:
            nd = normalize_task({}, base_dir=base_dir)
            for k in STICKER_PRESET_ROW_KEYS:
                row[k] = nd.get(k, "")
        row = sync_legacy_sticker_fields_from_json(row)
        return row

    for cn, _ in _CN_STICKER_TO_JSON:
        if cn in preset:
            row[cn] = str(preset[cn]).strip() if preset[cn] is not None else ""
    return row


def run_single_task(
    row: Dict[str, str],
    base_dir: str = BASE_DIR,
    log: Optional[Callable[[str], None]] = None,
) -> Dict[str, str]:
    """Core execution unit; cloud service can call this directly."""
    if log is None:
        log = print

    row = normalize_task(row, base_dir=base_dir)
    video_name = _get(row, "视频文件名")
    if not video_name:
        return {"status": "skip", "message": "视频文件名为空"}

    video_path = os.path.join(base_dir, "inputs", "videos", video_name)
    if not os.path.exists(video_path):
        return {"status": "skip", "message": f"视频不存在: {video_path}"}

    output_name = _get(row, "输出文件名") or f"result_{video_name}"
    output_path = os.path.join(base_dir, "outputs", output_name)

    sticker_specs = build_sticker_specs(row, base_dir=base_dir)

    font_name = _get(row, "字体名称", "Microsoft YaHei")
    font_size = int(_get(row, "字体大小", "24") or 24)
    primary_color = _get(row, "字幕颜色", "FFFFFF")
    outline_color = _get(row, "描边颜色", "000000")
    sub_position = _get(row, "字幕位置", "bottom")
    margin_v = int(_get(row, "字幕边距", "25") or 25)
    y_offset = int(_get(row, "字幕Y偏移", "0") or 0)
    subtitle_style = build_subtitle_style(
        font_name=font_name,
        font_size=font_size,
        primary_color=primary_color,
        outline_color=outline_color,
        margin_v=margin_v,
        position=sub_position,
        y_offset=y_offset,
    )

    subtitle_mode = _get(row, "字幕模式", "auto").lower()
    manual_subtitle_priority = _get(row, "人工字幕优先", "1").lower() in ("1", "true", "yes", "y", "on")
    force_asr = _get(row, "强制重做ASR", "0").lower() in ("1", "true", "yes", "y", "on")
    save_asr_to_inputs = _get(row, "保存ASR到inputs", "1").lower() in ("1", "true", "yes", "y", "on")
    align_script_asr = _get(row, "按文案纠偏ASR", "1").lower() in ("1", "true", "yes", "y", "on")
    asr_model = _get(row, "ASR模型", "base")
    asr_language = _get(row, "识别语言", "zh")
    subtitle_rhythm = _get(row, "字幕节奏", "auto")
    subtitle_max_chars = max(8, int(_get_float(row, "字幕单条最大字数", 22)))
    subtitle_min_duration = max(0.2, _get_float(row, "字幕最短停留秒", 0.8))
    script_text = _get(row, "口播文案", "") if align_script_asr else ""
    sticker_avoid_subtitle = _get(row, "贴片避让字幕", "1").lower() in ("1", "true", "yes", "y", "on")
    sticker_avoid_padding = max(0, int(_get_float(row, "贴片避让边距", 12.0)))

    video_basename = os.path.splitext(video_name)[0]
    local_srt = os.path.join(base_dir, "inputs", "subtitles", f"{video_basename}.srt")
    srt_path = None

    def _apply_lexicon_if_srt(path: Optional[str]) -> None:
        if path and os.path.isfile(path):
            apply_lexicon_to_srt_file(path, config_base_dir=base_dir, log=log)

    log(f"[任务] {video_name}")
    if subtitle_mode == "none":
        log("  [字幕] none，跳过字幕")
    elif subtitle_mode == "custom":
        if os.path.exists(local_srt):
            srt_path = local_srt
            _apply_lexicon_if_srt(srt_path)
            log(f"  [字幕] custom 使用 {local_srt}")
        else:
            log("  [字幕] custom 但本地字幕不存在，继续无字幕")
    else:
        if os.path.exists(local_srt) and manual_subtitle_priority:
            srt_path = local_srt
            _apply_lexicon_if_srt(srt_path)
            log(f"  [字幕] 人工字幕优先，使用已有字幕 {local_srt}")
        elif os.path.exists(local_srt) and not force_asr:
            srt_path = local_srt
            _apply_lexicon_if_srt(srt_path)
            log(f"  [字幕] 使用已有字幕 {local_srt}")
        else:
            target_dir = os.path.join(base_dir, "inputs", "subtitles") if save_asr_to_inputs else os.path.join(base_dir, "temp")
            try:
                srt_path = generate_srt_from_video(
                    video_path,
                    target_dir,
                    model_size=asr_model,
                    language=asr_language,
                    subtitle_rhythm=subtitle_rhythm,
                    subtitle_max_chars=subtitle_max_chars,
                    subtitle_min_duration=subtitle_min_duration,
                    script_text=script_text,
                    log=log,
                    config_base_dir=base_dir,
                )
            except Exception as exc:
                log(f"  [警告] ASR 失败，继续无字幕: {exc}")
                srt_path = None

    vid_dur = probe_media_duration_seconds(video_path)
    # 编码耗时与分辨率/滤镜/编码器相关；用时长×倍数作尺，避免 Web 端长时间卡在 0%
    scale = max(vid_dur * 3.5, 180.0) if vid_dur > 0 else 300.0
    stop_render_hb = threading.Event()

    def _render_heartbeat() -> None:
        t0 = time.time()
        while not stop_render_hb.wait(10.0):
            elapsed = time.time() - t0
            pct = min(94.0, 100.0 * elapsed / scale)
            log(
                f"  [渲染] 进度 {pct:5.1f}% （估算·FFmpeg 编码中；"
                f"大文件或 libx264 可能需数分钟，完成后会跳到 100%）"
            )

    log(f"  [渲染] 开始合成（视频时长约 {vid_dur:.1f}s）…")
    hb = threading.Thread(target=_render_heartbeat, daemon=True)
    hb.start()
    try:
        process_video(
            video_path=video_path,
            srt_path=srt_path,
            output_path=output_path,
            sticker_specs=sticker_specs,
            subtitle_style=subtitle_style,
            sticker_avoid_subtitle=sticker_avoid_subtitle,
            sticker_avoid_padding=sticker_avoid_padding,
        )
    finally:
        stop_render_hb.set()
    return {"status": "success", "output_path": output_path}


def run_asr_only(
    row: Dict[str, str],
    base_dir: str = BASE_DIR,
    log: Optional[Callable[[str], None]] = None,
) -> Dict[str, str]:
    """Only regenerate subtitle file, never render video."""
    if log is None:
        log = print
    row = normalize_task(row, base_dir=base_dir)
    video_name = _get(row, "视频文件名")
    if not video_name:
        return {"status": "skip", "message": "视频文件名为空"}
    video_path = os.path.join(base_dir, "inputs", "videos", video_name)
    if not os.path.exists(video_path):
        return {"status": "skip", "message": f"视频不存在: {video_path}"}

    asr_model = _get(row, "ASR模型", "base")
    asr_language = _get(row, "识别语言", "zh")
    subtitle_rhythm = _get(row, "字幕节奏", "auto")
    subtitle_max_chars = max(8, int(_get_float(row, "字幕单条最大字数", 22)))
    subtitle_min_duration = max(0.2, _get_float(row, "字幕最短停留秒", 0.8))
    align_script_asr = _get(row, "按文案纠偏ASR", "1").lower() in ("1", "true", "yes", "y", "on")
    script_text = _get(row, "口播文案", "") if align_script_asr else ""
    save_asr_to_inputs = _get(row, "保存ASR到inputs", "1").lower() in ("1", "true", "yes", "y", "on")
    target_dir = os.path.join(base_dir, "inputs", "subtitles") if save_asr_to_inputs else os.path.join(base_dir, "temp")
    srt_path = generate_srt_from_video(
        video_path,
        target_dir,
        model_size=asr_model,
        language=asr_language,
        subtitle_rhythm=subtitle_rhythm,
        subtitle_max_chars=subtitle_max_chars,
        subtitle_min_duration=subtitle_min_duration,
        script_text=script_text,
        log=log,
        config_base_dir=base_dir,
    )
    return {"status": "success", "srt_path": srt_path}


def run_batch_asr(
    tasks: List[Dict[str, str]],
    base_dir: str = BASE_DIR,
    log: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    abort_event: Optional[threading.Event] = None,
) -> List[Dict[str, str]]:
    """Generate ASR subtitles for all tasks sequentially（同进程顺序执行）。

    Web 服务端的批量 ASR 已改为在 ``TaskRunner.run_batch_asr`` 中按条起子进程，
    与单条 ASR 一致并支持进度解析；本函数仍供脚本/离线批处理调用。
    """
    if log is None:
        log = print
    results: List[Dict[str, str]] = []
    for i, row in enumerate(tasks):
        if abort_event is not None and abort_event.is_set():
            log("  [批量] 用户已中止，剩余任务不再识别")
            for _j in range(i, len(tasks)):
                results.append({"status": "skipped", "message": "批量已中止"})
            if progress_cb and tasks:
                progress_cb(min(i, len(tasks) - 1), "已中止")
            break
        video_name = _get(row, "视频文件名")
        if progress_cb:
            progress_cb(i, "识别中")
        if not video_name:
            results.append({"status": "skip", "message": "视频文件名为空"})
            if progress_cb:
                progress_cb(i, "跳过")
            continue
        try:
            forced = dict(row)
            forced["强制重做ASR"] = "1"
            result = run_asr_only(forced, base_dir=base_dir, log=log)
            results.append(result)
            if progress_cb:
                progress_cb(i, "已识别")
        except Exception as exc:
            results.append({"status": "failed", "message": str(exc)})
            log(f"  [错误] {video_name} ASR失败: {exc}")
            if progress_cb:
                progress_cb(i, "失败")
    return results


def run_batch_tasks(
    tasks: List[Dict[str, str]],
    max_workers: int = 1,
    log: Optional[Callable[[str], None]] = None,
    base_dir: str = BASE_DIR,
) -> List[Dict[str, str]]:
    if log is None:
        log = print
    setup_project_dirs(base_dir)
    max_workers = max(1, int(max_workers))
    results: List[Dict[str, str]] = [None] * len(tasks)  # type: ignore

    if max_workers == 1:
        for i, row in enumerate(tasks):
            try:
                results[i] = run_single_task(row, base_dir=base_dir, log=log)
            except Exception as exc:
                results[i] = {"status": "failed", "message": str(exc)}
        return results

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        future_map = {
            ex.submit(run_single_task, row, base_dir, log): idx for idx, row in enumerate(tasks)
        }
        for future in as_completed(future_map):
            idx = future_map[future]
            try:
                results[idx] = future.result()
            except Exception as exc:
                results[idx] = {"status": "failed", "message": str(exc)}
    return results
