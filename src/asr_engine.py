import difflib
import json
import os
import re
import sys
import threading
import time
import configparser
from typing import Callable, Optional

# 文案纠偏默认阈值（可被 settings.ini [asr] script_align_min_sim 覆盖）
_SCRIPT_ALIGN_MIN_SIM_DEFAULT = 0.28
# 按 asr_lexicon.json 绝对路径缓存，避免多工作区切换时串词典
_LEXICON_CACHE: dict[str, list[tuple[str, str]]] = {}


def _probe_asr_native_imports(emit: Callable[[str], None]) -> None:
    """打包环境下列举 import，便于日志中直接看到哪条依赖链失败。"""
    if not (getattr(sys, "frozen", False) and sys.platform == "win32"):
        return
    emit("  [ASR/探测] 依次检测原生依赖 import …")
    for mod in (
        "numpy",
        "numpy.core._multiarray_umath",
        "av",
        "tokenizers",
        "pydantic_core",
        "ctranslate2",
        "faster_whisper",
    ):
        try:
            __import__(mod)
            emit(f"  [ASR/探测] OK  {mod}")
        except Exception as ex:
            emit(f"  [ASR/探测] FAIL {mod}: {type(ex).__name__}: {ex}")


def generate_srt_from_video(
    video_path,
    target_dir,
    model_size='base',
    language='zh',
    subtitle_rhythm='standard',
    subtitle_max_chars: int = 22,
    subtitle_min_duration: float = 0.8,
    script_text: str = "",
    log: Optional[Callable[[str], None]] = None,
    config_base_dir: Optional[str] = None,
):
    """
    从视频中提取语音，生成时间轴对齐的 SRT 字幕文件。

    Parameters
    ----------
    video_path  : 输入视频路径
    target_dir  : SRT 输出目录（一般是 inputs/subtitles 或 temp）
    model_size  : Whisper 模型大小，可选 tiny / base / small / medium / large-v3
                  越大越准确但越慢；base (~140MB) 适合中文日常对话
    language    : 语音语言提示，如 'zh'（中文）、'en'（英文）、'auto'（自动检测）
    """
    emit = log or print
    os.makedirs(target_dir, exist_ok=True)

    if getattr(sys, "frozen", False) and sys.platform == "win32":
        try:
            from win_runtime import add_windows_dll_search_paths_frozen

            add_windows_dll_search_paths_frozen()
        except Exception:
            pass

    emit(f"  [ASR] 加载 Whisper 模型 ({model_size})... (首次会下载，约 75MB-3GB)")
    t0 = time.time()
    try:
        from faster_whisper import WhisperModel
    except (ImportError, OSError) as e:
        detail = f"{type(e).__name__}: {e}"
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            _probe_asr_native_imports(emit)
            msg_low = str(e).lower()
            if "dll load failed" in msg_low or "_core" in msg_low or isinstance(e, OSError):
                raise RuntimeError(
                    "语音识别（打包环境）依赖未加载。\n"
                    f"【底层异常】{detail}\n"
                    "请看上文 [ASR/探测]：第一个 FAIL 即问题模块。"
                    "若为 av：多为 PyAV 的 FFmpeg DLL（av.libs）未随 exe 发布，请用当前仓库 spec 整包重打。"
                    "其他常见：安装 VC++ 2015–2022 x64；打包环境 numpy<2。"
                    "可改用人工字幕或关闭自动 ASR。"
                ) from e
        raise

    model = _load_whisper_model_with_fallback(WhisperModel, model_size, emit=emit)
    emit(f"  [ASR] 模型加载完成，耗时 {time.time()-t0:.1f}s")

    lang_hint = language if language and language.lower() not in ('auto', 'none', '') else None
    emit(f"  [ASR] 开始转写: {os.path.basename(video_path)}  语言提示={lang_hint or '自动检测'}")

    t1 = time.time()
    video_basename = os.path.basename(video_path)
    srt_filename = os.path.splitext(video_basename)[0] + '.srt'
    srt_path = os.path.join(target_dir, srt_filename)

    try:
        raw_segments = _transcribe_video_to_raw_segments(model, video_path, lang_hint, emit)
    except (RuntimeError, OSError) as exc:
        if not _is_gpu_inference_runtime_dll_error(exc):
            raise
        emit(
            "  [ASR] GPU 推理缺少 CUDA/cuBLAS 等运行库（常见：模型已加载到 cuda，但首帧推理才报错），"
            "已自动改用 CPU 重新加载并重试（会变慢）。"
            "若需使用 GPU：安装与当前 ctranslate2 匹配的 CUDA 12 工具包并确保其 bin 在 PATH，"
            "或在 config/settings.ini 将 [asr] device 设为 cpu。"
        )
        model_cpu, _cpu_tried = _try_load_whisper_model(WhisperModel, model_size, emit=emit, cpu_only=True)
        if model_cpu is None:
            raise RuntimeError(
                "GPU 因缺少 CUDA 运行库失败后，CPU 模型也无法加载，请检查 faster-whisper/ctranslate2 与本地模型路径。"
            ) from exc
        raw_segments = _transcribe_video_to_raw_segments(model_cpu, video_path, lang_hint, emit)

    rhythm_cfg = _get_rhythm_config(
        subtitle_rhythm,
        raw_segments,
        subtitle_max_chars=subtitle_max_chars,
        subtitle_min_duration=subtitle_min_duration,
        emit=emit,
    )
    script_text = str(script_text or "").strip()
    # 术语词典须在 backbone 拷贝之后立即应用（此前 backbone 在替换前拷贝，导致纠错未进字幕）
    lexicon = _load_asr_lexicon(emit=emit, config_base_dir=config_base_dir)
    backbone = list(raw_segments)
    if lexicon:
        backbone = _apply_lexicon_on_segments(backbone, lexicon)

    if script_text:
        script_text = _apply_lexicon_replacements(script_text, lexicon)
        align_min = _load_script_align_min_sim(config_base_dir=config_base_dir)
        backbone = _apply_script_text_to_timeline(
            backbone,
            script_text,
            max_chars=rhythm_cfg["max_chars"],
            emit=emit,
            script_align_min_sim=align_min,
            lexicon=lexicon,
        )
    subtitle_entries = _refine_subtitle_segments(
        backbone,
        max_chars=rhythm_cfg["max_chars"],
        max_duration=rhythm_cfg["max_duration"],
        min_duration=rhythm_cfg["min_duration"],
    )
    if script_text:
        subtitle_entries = _smooth_subtitle_entries(subtitle_entries, rhythm_cfg, emit=emit)
    if lexicon:
        subtitle_entries = _apply_lexicon_on_segments(subtitle_entries, lexicon)

    comma_as_space = _load_subtitle_comma_as_space(config_base_dir)
    seg_count = 0
    with open(srt_path, 'w', encoding='utf-8') as f:
        for i, (start, end, text) in enumerate(subtitle_entries, start=1):
            f.write(f"{i}\n")
            f.write(f"{_fmt_ts(start)} --> {_fmt_ts(end)}\n")
            line = _normalize_subtitle_display_text(text, comma_as_space=comma_as_space)
            f.write(f"{line}\n\n")
            seg_count = i

    emit(
        f"  [ASR] 转写完成，原始分段 {len(raw_segments)} 段，"
        f"优化后字幕 {seg_count} 段，耗时 {time.time()-t1:.1f}s"
    )
    emit(f"  [ASR] SRT 已生成: {srt_path}")
    return srt_path


def _normalize_for_script_compare(s: str) -> str:
    """去空白便于中文相似度比较（不改变语义字符）。"""
    return re.sub(r"[\s\u3000]+", "", (s or "").strip())


def _load_subtitle_comma_as_space(config_base_dir: Optional[str] = None) -> bool:
    """
    字幕展示是否将逗号替换为空格（切句后行尾「，」来自 _split_text_into_chunks）。
    配置：config/settings.ini [asr] comma_as_space，默认 1。
    """
    ini_path = os.path.join(_base_dir_for_config(config_base_dir), "config", "settings.ini")
    cfg = configparser.ConfigParser()
    if os.path.isfile(ini_path):
        try:
            cfg.read(ini_path, encoding="utf-8")
        except Exception:
            pass
    if cfg.has_section("asr"):
        raw = (cfg.get("asr", "comma_as_space", fallback="1") or "1").strip().lower()
        if raw in ("0", "false", "no", "off"):
            return False
    return True


def _normalize_subtitle_display_text(text: str, *, comma_as_space: bool = True) -> str:
    """ASR 字幕烧录前展示用：默认将中英文逗号替换为空格。"""
    s = str(text or "").strip()
    if not s or not comma_as_space:
        return s
    s = s.replace("，", " ").replace(",", " ")
    return re.sub(r"\s+", " ", s).strip()


def clear_asr_lexicon_cache() -> None:
    """Web 端更新 asr_lexicon.json 后调用，使同进程内下次识别重读文件。"""
    global _LEXICON_CACHE
    _LEXICON_CACHE = {}


def apply_lexicon_to_srt_file(
    srt_path: str,
    *,
    config_base_dir: Optional[str] = None,
    log: Optional[Callable[[str], None]] = None,
) -> bool:
    """对已有 SRT 文本行做术语替换（复用旧字幕、跳过 ASR 时仍生效）。"""
    emit = log or print
    if not srt_path or not os.path.isfile(srt_path):
        return False
    lexicon = _load_asr_lexicon(emit=emit, config_base_dir=config_base_dir)
    if not lexicon:
        return False
    try:
        with open(srt_path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
    except OSError as exc:
        emit(f"  [ASR] 术语词典：无法读取 SRT {srt_path}: {exc}")
        return False
    ts_re = re.compile(
        r"^\d{2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[,.]\d{3}\s*$"
    )
    changed = False
    out_lines: list[str] = []
    for line in lines:
        raw = line.rstrip("\n\r")
        if raw.strip().isdigit() or ts_re.match(raw.strip()):
            out_lines.append(line)
            continue
        if not raw.strip():
            out_lines.append(line)
            continue
        new_raw = _apply_lexicon_replacements(raw, lexicon)
        new_raw = _normalize_subtitle_display_text(
            new_raw,
            comma_as_space=_load_subtitle_comma_as_space(config_base_dir),
        )
        if new_raw != raw:
            changed = True
        out_lines.append(new_raw + ("\n" if line.endswith("\n") else ""))
    if not changed:
        return False
    try:
        with open(srt_path, "w", encoding="utf-8") as f:
            f.writelines(out_lines)
    except OSError as exc:
        emit(f"  [ASR] 术语词典：无法写回 SRT {srt_path}: {exc}")
        return False
    emit(f"  [ASR] 已对已有字幕应用术语词典: {os.path.basename(srt_path)}")
    return True


def _load_script_align_min_sim(*, config_base_dir: Optional[str] = None) -> float:
    """
    口播文案与 ASR 按段比对时的最低相似度；低于则保留 ASR 字以免错位。
    配置：config/settings.ini [asr] script_align_min_sim，范围建议 0.12～0.55。
    """
    ini_path = os.path.join(_base_dir_for_config(config_base_dir), "config", "settings.ini")
    raw = ""
    cfg = configparser.ConfigParser()
    if os.path.isfile(ini_path):
        try:
            cfg.read(ini_path, encoding="utf-8")
        except Exception:
            pass
    if cfg.has_section("asr"):
        raw = (cfg.get("asr", "script_align_min_sim", fallback="") or "").strip()
    if not raw:
        return _SCRIPT_ALIGN_MIN_SIM_DEFAULT
    try:
        v = float(raw.replace(",", "."))
    except ValueError:
        return _SCRIPT_ALIGN_MIN_SIM_DEFAULT
    return max(0.12, min(0.55, v))


def _base_dir_for_config(config_base_dir: Optional[str] = None) -> str:
    if config_base_dir:
        return os.path.abspath(config_base_dir)
    return os.environ.get(
        "VIDEOCLIPGROUP_BASE_DIR",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )


def _load_asr_lexicon(
    emit=print,
    *,
    config_base_dir: Optional[str] = None,
) -> list[tuple[str, str]]:
    """
    从 config/asr_lexicon.json 读取纠错词典。
    支持两种格式：
    1) {"错词":"正词", ...}
    2) {"replacements":{"错词":"正词", ...}}
    """
    global _LEXICON_CACHE
    path = os.path.join(_base_dir_for_config(config_base_dir), "config", "asr_lexicon.json")
    if path in _LEXICON_CACHE:
        return _LEXICON_CACHE[path]
    if not os.path.isfile(path):
        _LEXICON_CACHE[path] = []
        return _LEXICON_CACHE[path]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("replacements"), dict):
            mapping = data.get("replacements") or {}
        elif isinstance(data, dict):
            mapping = data
        else:
            mapping = {}
        pairs: list[tuple[str, str]] = []
        for k, v in mapping.items():
            src = str(k or "").strip()
            dst = str(v or "").strip()
            if src and dst and src != dst:
                pairs.append((src, dst))
        pairs.sort(key=lambda x: len(x[0]), reverse=True)
        _LEXICON_CACHE[path] = pairs
        if pairs:
            emit(f"  [ASR] 术语词典已加载：{len(pairs)} 条（{path}）")
        return _LEXICON_CACHE[path]
    except Exception as exc:
        emit(f"  [ASR] 术语词典读取失败，已忽略：{exc}")
        _LEXICON_CACHE[path] = []
        return _LEXICON_CACHE[path]


def _apply_lexicon_replacements(text: str, lexicon: list[tuple[str, str]]) -> str:
    if not text or not lexicon:
        return text
    out = str(text)
    for src, dst in lexicon:
        out = out.replace(src, dst)
    return out


def _apply_lexicon_on_segments(
    segments: list[tuple[float, float, str]],
    lexicon: list[tuple[str, str]],
) -> list[tuple[float, float, str]]:
    if not lexicon:
        return segments
    out: list[tuple[float, float, str]] = []
    for s, e, t in segments:
        out.append((s, e, _apply_lexicon_replacements(t, lexicon)))
    return out


def _script_vs_asr_similarity(script_part: str, asr_text: str) -> float:
    a = _normalize_for_script_compare(script_part)
    b = _normalize_for_script_compare(asr_text)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return float(difflib.SequenceMatcher(None, a, b).ratio())


def _apply_script_text_to_timeline(
    subtitle_entries,
    script_text: str,
    max_chars: int,
    emit=print,
    *,
    script_align_min_sim: float = _SCRIPT_ALIGN_MIN_SIM_DEFAULT,
    lexicon: Optional[list[tuple[str, str]]] = None,
):
    """
    用原始文案覆盖 ASR 文本，保留各段起止时间（通常传入 Whisper 原始分段）。
    建议在 _refine_subtitle_segments 之前调用，使后续拆句只在「真实语音段」内分配时长。
    - 按时长占比在文案上切分，并尽量落在标点后；
    - 混合策略：若某段文案与对应 ASR 相似度过低，保留 ASR，降低口播错位风险。
    """
    cleaned = str(script_text or "").strip()
    if not cleaned:
        return subtitle_entries
    # 只压缩空白，不改动标点与文字本体
    cleaned = re.sub(r"[ \t\r\f\v]+", " ", cleaned).replace("\n", "")
    if not cleaned:
        return subtitle_entries
    if not subtitle_entries:
        return subtitle_entries

    n = len(subtitle_entries)
    if n == 1:
        s0, e0, asr_old = subtitle_entries[0]
        asr_old = (asr_old or "").strip()
        if asr_old and _script_vs_asr_similarity(cleaned, asr_old) < script_align_min_sim:
            emit("  [ASR] 文案纠偏：单段与 ASR 相似度不足，保留 ASR 文本")
            if lexicon:
                asr_old = _apply_lexicon_replacements(asr_old, lexicon)
            return [(s0, e0, asr_old)]
        emit("  [ASR] 文案纠偏已应用：单段时间轴采用全文案")
        return [(s0, e0, cleaned)]

    total_chars = len(cleaned)
    if total_chars <= 1:
        return subtitle_entries

    # 以字幕时长占比切文案，优先切在标点后，减少“语义断裂”导致的口播不同步感
    durations = [max(0.05, float(end) - float(start)) for start, end, _ in subtitle_entries]
    total_duration = max(1e-6, sum(durations))

    punct = set("。！？!?；;，,、：:）)]】》")
    candidate_cuts = {0, total_chars}
    for i, ch in enumerate(cleaned):
        if ch in punct:
            candidate_cuts.add(i + 1)
    # 防止长文本无标点，补一层均匀候选点
    step = max(4, int(max_chars))
    for i in range(step, total_chars, step):
        candidate_cuts.add(i)
    sorted_cuts = sorted(candidate_cuts)

    def _best_cut_for_segment(target: int, lo: int, hi: int, asr_text: str) -> int:
        """
        联合考虑：
        1) 与时长占比目标 target 的距离
        2) 切出来文本与当前 ASR 文本的相似度（越高越好）
        """
        best = lo
        best_score = float("-inf")
        span = max(1, hi - lo)
        asr_base = (asr_text or "").strip()
        for c in sorted_cuts:
            if c < lo or c > hi:
                continue
            chunk = cleaned[prev:c].strip()
            if not chunk:
                continue
            dist_penalty = abs(c - target) / span
            sim = _script_vs_asr_similarity(chunk, asr_base) if asr_base else 0.0
            # 相似度权重大于距离：优先保住“读出来像这句”的文本
            score = (sim * 1.25) - (dist_penalty * 0.35)
            if score > best_score:
                best = c
                best_score = score
        return best

    out = []
    prev = 0
    cum = 0.0
    for i in range(n):
        start, end, asr_old = subtitle_entries[i]
        if i == n - 1:
            cut = total_chars
        else:
            cum += durations[i]
            target = int(round((cum / total_duration) * total_chars))
            # 保证后续每段至少留 1 字
            lo = prev + 1
            hi = total_chars - (n - i - 1)
            cut = _best_cut_for_segment(target, lo, hi, asr_old)
            cut = max(lo, min(cut, hi))
        text_i = cleaned[prev:cut].strip()
        if not text_i:
            text_i = cleaned[prev:prev + 1]
            cut = min(total_chars, prev + 1)
        out.append((start, end, text_i))
        prev = cut

    kept_asr = 0
    used_script = 0
    merged = []
    for (start, end, script_part), (_, _, asr_old) in zip(out, subtitle_entries):
        asr_old = (asr_old or "").strip()
        script_part = (script_part or "").strip()
        if not script_part:
            merged.append((start, end, asr_old))
            kept_asr += 1 if asr_old else 0
            continue
        if not asr_old:
            merged.append((start, end, script_part))
            used_script += 1
            continue
        sim = _script_vs_asr_similarity(script_part, asr_old)
        if sim >= script_align_min_sim:
            merged.append((start, end, script_part))
            used_script += 1
        else:
            kept_text = asr_old
            if lexicon:
                kept_text = _apply_lexicon_replacements(kept_text, lexicon)
            merged.append((start, end, kept_text))
            kept_asr += 1

    emit(
        f"  [ASR] 文案纠偏已应用：{n} 段；按时长+标点切分后，"
        f"采用文案 {used_script} 段、保留 ASR {kept_asr} 段（相似度<{script_align_min_sim:.2f} 避免错位）"
    )
    return merged


def _smooth_subtitle_entries(entries, rhythm_cfg, emit=print):
    """
    精修后轻量整理：消除小段重叠/微缝，合并过碎且时间连续的相邻行，提升观感连贯性。
    仅在启用口播文案纠偏路径后调用（避免无文案时改变纯 ASR 节奏）。
    """
    if not entries:
        return entries
    max_c = max(12, int(rhythm_cfg["max_chars"] * 1.2))
    max_d = float(rhythm_cfg["max_duration"]) * 1.35
    max_gap = 0.14

    rows = [[float(s), float(e), str(t or "").strip()] for s, e, t in entries]

    # 消除重叠与极窄缝隙（使相邻段首尾相接）
    for i in range(len(rows) - 1):
        s0, e0, t0 = rows[i]
        s1, e1, t1 = rows[i + 1]
        if e0 > s1:
            rows[i][1] = max(s0 + 0.04, s1 - 0.02)
        elif 0 < s1 - e0 < max_gap:
            rows[i][1] = s1
    for i in range(1, len(rows)):
        if rows[i][0] < rows[i - 1][1]:
            rows[i][0] = rows[i - 1][1]

    # 合并：时间几乎连续 + 合并后字数/总时长在容忍范围内
    out: list[tuple[float, float, str]] = []
    i = 0
    while i < len(rows):
        s, e, t = rows[i][0], rows[i][1], rows[i][2]
        j = i
        while j + 1 < len(rows):
            s2, e2, t2 = rows[j + 1][0], rows[j + 1][1], rows[j + 1][2]
            gap = max(0.0, s2 - e)
            if gap > max_gap:
                break
            merged = (t + t2).strip()
            span = e2 - s
            dur1, dur2 = e - s, e2 - s2
            if len(merged) > max_c:
                break
            if span > max_d and min(dur1, dur2) > 0.22:
                break
            e, t = e2, merged
            j += 1
        if e <= s + 1e-4:
            e = s + 0.12
        out.append((s, e, t))
        i = j + 1

    if len(out) != len(entries):
        emit(f"  [ASR] 字幕时间轴平滑：{len(entries)} -> {len(out)} 段（去缝/合并碎句）")
    return out


def _get_rhythm_config(
    subtitle_rhythm,
    raw_segments,
    subtitle_max_chars: int = 22,
    subtitle_min_duration: float = 0.8,
    emit=print,
):
    mode = str(subtitle_rhythm or "standard").strip().lower()
    presets = {
        "tight": {"max_chars": 16, "max_duration": 2.4, "min_duration": 0.65},
        "standard": {"max_chars": 22, "max_duration": 3.2, "min_duration": 0.8},
        "relaxed": {"max_chars": 28, "max_duration": 4.2, "min_duration": 1.0},
    }
    auto_mode = mode == "auto"
    cps = _estimate_chars_per_second(raw_segments)
    if auto_mode:
        mode = _guess_rhythm_mode_from_cps(cps)
        emit(f"  [ASR] 自动节奏估算: 语速={cps:.2f}字/秒 -> {mode}")
    cfg = dict(presets.get(mode, presets["standard"]))
    try:
        req_max_chars = max(8, int(subtitle_max_chars))
    except (TypeError, ValueError):
        req_max_chars = cfg["max_chars"]
    try:
        req_min_duration = max(0.2, float(subtitle_min_duration))
    except (TypeError, ValueError):
        req_min_duration = cfg["min_duration"]

    # 仅在 auto 且用户仍使用默认值时，按语速自动推荐更友好的可读性参数。
    # 一旦用户手工改过（非 22 / 0.8），则尊重用户配置。
    if auto_mode and req_max_chars == 22 and abs(req_min_duration - 0.8) < 1e-6:
        tuned_max, tuned_min = _auto_tune_readability_by_cps(cps)
        cfg["max_chars"] = tuned_max
        cfg["min_duration"] = tuned_min
        emit(
            "  [ASR] 可读性自适应="
            + f"max_chars {tuned_max}, min_duration {tuned_min:.2f}s（基于语速自动推荐）"
        )
    else:
        cfg["max_chars"] = req_max_chars
        cfg["min_duration"] = req_min_duration
    # 防止 min > max 时分段调度异常
    cfg["min_duration"] = min(cfg["min_duration"], cfg["max_duration"])
    emit(
        "  [ASR] 字幕节奏="
        + f"{mode} (max_chars={cfg['max_chars']}, "
        + f"max_duration={cfg['max_duration']}, min_duration={cfg['min_duration']})"
    )
    return cfg


def _iter_exception_chain(exc: BaseException):
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        yield cur
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__


def _is_gpu_inference_runtime_dll_error(exc: BaseException) -> bool:
    """
    部分环境 faster-whisper/ctranslate2 在 CUDA 上能完成构造，首帧 encode 才报缺 cuBLAS/cuDNN 等 DLL。
    """
    for e in _iter_exception_chain(exc):
        msg = str(e).lower()
        if not msg:
            continue
        if not any(
            k in msg
            for k in (
                "cublas",
                "cudnn",
                "cudart",
                "cusparse",
                "cusolver",
                "nvrtc",
                "cufft",
                "curand",
            )
        ):
            continue
        if any(
            k in msg
            for k in (
                "not found or cannot be loaded",
                "cannot be loaded",
                "dll load failed",
                "找不到指定的模块",
                "找不到",
                "error loading",
                "error 126",
                "error 127",
            )
        ):
            return True
    return False


def _is_model_network_error(exc: Exception) -> bool:
    s = str(exc).lower()
    keys = (
        "connecttimeout",
        "timed out",
        "winerror 10060",
        "cannot find the appropriate snapshot folder",
        "check your internet connection",
    )
    return any(k in s for k in keys)


def _load_asr_runtime_prefs() -> tuple[str, bool]:
    """
    返回 (device_pref, prefer_gpu)：
    - device_pref: auto / cpu / cuda
    - prefer_gpu: 是否优先尝试 GPU
    """
    env_pref = os.environ.get("VIDEOCLIPGROUP_ASR_DEVICE", "").strip().lower()
    if env_pref in ("cpu", "cuda", "auto"):
        return env_pref, env_pref == "cuda"

    device_pref = "auto"
    prefer_gpu = False
    ini_path = os.path.join(_base_dir_for_config(), "config", "settings.ini")
    cfg = configparser.ConfigParser()
    if os.path.isfile(ini_path):
        try:
            cfg.read(ini_path, encoding="utf-8")
        except Exception:
            pass
    if cfg.has_section("asr"):
        raw = (cfg.get("asr", "device", fallback="auto") or "auto").strip().lower()
        if raw in ("cpu", "cuda", "auto"):
            device_pref = raw
        prefer_gpu = (cfg.get("asr", "prefer_gpu", fallback="0") or "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
    return device_pref, prefer_gpu


def _device_compute_plan(*, cpu_only: bool = False) -> list[tuple[str, tuple[str, ...]]]:
    """
    根据配置生成加载顺序：
    - CUDA 优先：float16 -> int8_float16 -> int8
    - CPU：int8 -> int8_float32 -> float32
    """
    cpu_plan = ("cpu", ("int8", "int8_float32", "float32"))
    if cpu_only:
        return [cpu_plan]
    device_pref, prefer_gpu = _load_asr_runtime_prefs()
    cuda_plan = ("cuda", ("float16", "int8_float16", "int8"))
    if device_pref == "cpu":
        return [cpu_plan]
    if device_pref == "cuda":
        return [cuda_plan, cpu_plan]
    if prefer_gpu:
        return [cuda_plan, cpu_plan]
    return [cpu_plan, cuda_plan]


def _candidate_local_whisper_paths(model_name: str) -> list[str]:
    """
    生成可离线加载的本地模型候选路径（按优先级）。
    支持：
    1) 直接把 ASR 模型名配置成绝对/相对路径；
    2) 环境变量指定模型根目录（VIDEOCLIPGROUP_WHISPER_MODEL_DIR 等）；
    3) 项目内约定目录（models/whisper、models/faster-whisper）。
    """
    model = str(model_name or "").strip()
    if not model:
        return []

    out: list[str] = []
    seen: set[str] = set()

    def _append_if_dir(path: str) -> None:
        if not path:
            return
        full = os.path.abspath(path)
        norm = os.path.normcase(full)
        if norm in seen:
            return
        if os.path.isdir(full):
            seen.add(norm)
            out.append(full)

    def _append_hf_snapshot_dirs(hub_root: str, repo_suffix: str) -> None:
        """
        兼容 huggingface_hub 的缓存目录：
        <hub_root>/models--systran--faster-whisper-<model>/snapshots/<commit>/
        """
        if not hub_root:
            return
        repo_dir = os.path.join(hub_root, f"models--systran--faster-whisper-{repo_suffix}")
        snapshots_dir = os.path.join(repo_dir, "snapshots")
        if not os.path.isdir(snapshots_dir):
            return
        try:
            children = [
                os.path.join(snapshots_dir, name)
                for name in os.listdir(snapshots_dir)
                if os.path.isdir(os.path.join(snapshots_dir, name))
            ]
        except Exception:
            children = []
        for p in sorted(children):
            _append_if_dir(p)

    # 允许直接传本地目录（例如 tasks.csv 中 ASR模型 填一个路径）
    _append_if_dir(model)

    base = _base_dir_for_config()
    env_roots = [
        os.environ.get("VIDEOCLIPGROUP_WHISPER_MODEL_DIR", "").strip(),
        os.environ.get("WHISPER_MODEL_DIR", "").strip(),
        os.environ.get("FASTER_WHISPER_MODEL_DIR", "").strip(),
    ]
    for root in env_roots:
        if not root:
            continue
        _append_if_dir(os.path.join(root, model))
        # 兼容已直接指向具体模型目录的场景
        _append_if_dir(root)
        _append_hf_snapshot_dirs(root, model)

    _append_if_dir(os.path.join(base, "models", "faster-whisper", model))
    _append_if_dir(os.path.join(base, "models", "fw-models", model))
    _append_if_dir(os.path.join(base, "models", "whisper", model))
    _append_if_dir(os.path.join(base, "models", model))
    _append_hf_snapshot_dirs(os.path.join(base, "models", "faster-whisper"), model)
    _append_hf_snapshot_dirs(os.path.join(base, "models", "fw-models"), model)
    _append_hf_snapshot_dirs(os.path.join(base, "models"), model)
    return out


def _load_model_for_all_compute_types(
    WhisperModel,
    model_ref: str,
    label: str,
    device: str,
    compute_types: tuple[str, ...],
    emit=print,
):
    tried = []
    for compute_type in compute_types:
        try:
            emit(f"  [ASR] 尝试加载模型: {label} device={device} compute_type={compute_type}")
            return WhisperModel(model_ref, device=device, compute_type=compute_type), tried
        except Exception as exc:
            tried.append(f"{label}/{device}/{compute_type}: {exc}")
            emit(f"  [ASR] 加载失败，回退下一个 compute_type: {compute_type}")
    return None, tried


def _try_load_whisper_model(WhisperModel, model_name: str, emit=print, *, cpu_only: bool = False):
    tried = []
    plan = _device_compute_plan(cpu_only=cpu_only)
    emit("  [ASR] 设备加载顺序: " + " -> ".join([p[0] for p in plan]))
    local_paths = _candidate_local_whisper_paths(model_name)
    if local_paths:
        emit(f"  [ASR] 检测到本地模型候选目录 {len(local_paths)} 个，优先离线加载...")
        for p in local_paths:
            for device, compute_types in plan:
                loaded_local, tried_local = _load_model_for_all_compute_types(
                    WhisperModel, p, f"local:{p}", device, compute_types, emit=emit
                )
                tried.extend(tried_local)
                if loaded_local is not None:
                    emit(f"  [ASR] 已使用本地模型目录: {p}")
                    return loaded_local, tried

    for device, compute_types in plan:
        loaded_remote, tried_remote = _load_model_for_all_compute_types(
            WhisperModel, model_name, model_name, device, compute_types, emit=emit
        )
        tried.extend(tried_remote)
        if loaded_remote is not None:
            return loaded_remote, tried
    return None, tried


def _load_whisper_model_with_fallback(WhisperModel, model_size, emit=print):
    """
    不同 CPU/系统上 ctranslate2 对 compute_type 支持不一致，
    按兼容性从快到稳逐级回退，避免“生成字幕(ASR)失败”。
    """
    model = str(model_size or "base").strip() or "base"
    loaded, tried = _try_load_whisper_model(WhisperModel, model, emit=emit)
    if loaded is not None:
        return loaded

    # 网络超时 + 未缓存时，降级尝试本地常用小模型，避免整个 ASR 直接不可用
    net_err = any(_is_model_network_error(Exception(x)) for x in tried)
    if net_err and model not in ("base", "small", "tiny"):
        emit("  [ASR] 检测到模型下载超时，尝试降级到更小模型（base/small/tiny）...")
        for fallback_model in ("base", "small", "tiny"):
            loaded2, tried2 = _try_load_whisper_model(WhisperModel, fallback_model, emit=emit)
            tried.extend(tried2)
            if loaded2 is not None:
                emit(f"  [ASR] 已自动降级模型: {model} -> {fallback_model}")
                return loaded2

    detail = " | ".join(tried[-3:])
    hint = (
        "可将模型预下载到本地目录后离线加载（建议其一）："
        "1) <项目根>/models/faster-whisper/<模型名>；"
        "2) <项目根>/models/whisper/<模型名>；"
        "3) 设置环境变量 VIDEOCLIPGROUP_WHISPER_MODEL_DIR 指向模型根目录。"
    )
    raise RuntimeError(
        "Whisper 模型加载失败（已尝试 int8/int8_float32/float32，含必要降级）。"
        f" 详细信息: {detail}。"
        f" 若在离线/弱网环境，请先在联网环境预下载模型后再运行。{hint}"
    )


def _guess_rhythm_mode_from_segments(raw_segments):
    """根据语速(字/秒)粗略估算字幕节奏模式。"""
    cps = _estimate_chars_per_second(raw_segments)
    mode = _guess_rhythm_mode_from_cps(cps)
    print(f"  [ASR] 自动节奏估算: 语速={cps:.2f}字/秒 -> {mode}")
    return mode


def _estimate_chars_per_second(raw_segments) -> float:
    """估算语速（字/秒），供 auto 节奏和可读性参数自适应使用。"""
    total_chars = 0
    total_speech = 0.0
    for start, end, text in raw_segments:
        span = max(0.0, float(end) - float(start))
        if span <= 0:
            continue
        cleaned = re.sub(r"\s+", "", str(text or ""))
        total_chars += len(cleaned)
        total_speech += span
    if total_speech <= 1e-6:
        return 0.0
    return total_chars / total_speech


def _guess_rhythm_mode_from_cps(cps: float) -> str:
    """根据语速估算 tight/standard/relaxed。"""
    # 经验阈值：快语速 -> tight；慢语速 -> relaxed；其余 standard
    if cps >= 5.2:
        return "tight"
    if cps <= 2.8:
        return "relaxed"
    return "standard"


def _auto_tune_readability_by_cps(cps: float) -> tuple[int, float]:
    """
    按语速自动推荐：
    - 语速快：单条更短，最短停留更低（避免积压）
    - 语速慢：单条稍长，最短停留更高（减少闪烁）
    """
    if cps >= 5.6:
        return 16, 0.55
    if cps >= 4.6:
        return 18, 0.65
    if cps >= 3.2:
        return 22, 0.80
    if cps >= 2.4:
        return 26, 1.00
    return 30, 1.20


def _refine_subtitle_segments(raw_segments, max_chars=22, max_duration=3.2, min_duration=0.8):
    """
    将 ASR 原始分段优化为更适合阅读的字幕段：
    1) 按句号/问号/感叹号/逗号等标点切句；
    2) 过长句按字数再切分；
    3) 为子句按字符占比分配时间，并约束最短/最长时长。
    """
    entries = []
    for start, end, text in raw_segments:
        if end <= start:
            continue
        chunks = _split_text_into_chunks(text, max_chars=max_chars)
        if not chunks:
            continue
        timed = _allocate_time_for_chunks(
            start, end, chunks, min_duration=min_duration, max_duration=max_duration
        )
        entries.extend(timed)
    return entries


def _split_text_into_chunks(text, max_chars=22):
    # 先按中英文常见句读切分（保留标点）
    parts = [p.strip() for p in re.findall(r".+?[。！？!?；;，,、]|.+$", text) if p.strip()]
    chunks = []
    for p in parts:
        # 再按最大字数切分，避免一个字幕太长
        while len(p) > max_chars:
            cut = p[:max_chars]
            # 尝试在前半部分优先按停顿符切开
            split_idx = max(cut.rfind("，"), cut.rfind(","), cut.rfind("、"))
            if split_idx >= max_chars // 2:
                chunks.append(p[: split_idx + 1].strip())
                p = p[split_idx + 1 :].strip()
            else:
                chunks.append(cut.strip())
                p = p[max_chars:].strip()
        if p:
            chunks.append(p)
    return [c for c in chunks if c]


def _allocate_time_for_chunks(start, end, chunks, min_duration=0.8, max_duration=3.2):
    total = end - start
    if total <= 0:
        return []

    weights = [max(1, len(c)) for c in chunks]
    weight_sum = sum(weights)
    raw_durations = [total * w / weight_sum for w in weights]

    # 先做上限裁剪，避免“很长一句显示太久”
    durations = [min(d, max_duration) for d in raw_durations]
    used = sum(durations)
    remain = total - used

    # 把剩余时间按权重分给还没到上限的片段
    if remain > 0:
        expandable = [i for i, d in enumerate(durations) if d < max_duration]
        while remain > 1e-6 and expandable:
            bonus = remain / len(expandable)
            next_expandable = []
            for i in expandable:
                room = max_duration - durations[i]
                add = min(room, bonus)
                durations[i] += add
                remain -= add
                if durations[i] < max_duration - 1e-6:
                    next_expandable.append(i)
            expandable = next_expandable

    # 兜底：若总时长很短，允许小于 min_duration；否则尽量保证最低可读时间
    if total >= min_duration * len(chunks):
        for i in range(len(durations)):
            if durations[i] < min_duration:
                need = min_duration - durations[i]
                donors = [j for j in range(len(durations)) if j != i and durations[j] > min_duration]
                for j in donors:
                    give = min(need, durations[j] - min_duration)
                    durations[j] -= give
                    durations[i] += give
                    need -= give
                    if need <= 1e-6:
                        break

    result = []
    t = start
    for i, chunk in enumerate(chunks):
        if i == len(chunks) - 1:
            t2 = end
        else:
            t2 = min(end, t + max(0.08, durations[i]))
        if t2 > t:
            result.append((t, t2, chunk))
        t = t2
    return result


def _fmt_ts(seconds: float) -> str:
    """将秒数转为 SRT 时间戳格式 HH:MM:SS,mmm。"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _transcribe_video_to_raw_segments(model, video_path, lang_hint, emit):
    """
    faster-whisper 转写并收集原始分段；可能在建模后首次迭代才触发 CUDA DLL 缺失。
    """
    try:
        segments, info = model.transcribe(
            video_path,
            beam_size=5,
            language=lang_hint,
            word_timestamps=False,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
        )
    except Exception as exc:
        raise RuntimeError(
            f"Whisper 转写失败: {exc}. "
            "请检查视频文件是否可播放、模型是否已下载完成，"
            "并确认 requirements 依赖已完整安装。"
        ) from exc
    detected = getattr(info, "language", lang_hint or "?")
    duration = getattr(info, "duration", 0.0)
    emit(f"  [ASR] 检测语言={detected}  音频时长={duration:.1f}s  开始流式转写...")
    dur_safe = max(float(duration or 0.0), 1.0)
    emit(
        "  [ASR] 提示：首段文字出来前可能长时间无新日志；"
        "CPU 上常见为「音频时长」的数倍耗时，界面进度条依赖下方「进度」行。"
    )

    first_seg_evt = threading.Event()

    def _asr_heartbeat() -> None:
        t0 = time.time()
        denom = max(dur_safe * 8.0, 90.0)
        while not first_seg_evt.wait(10.0):
            elapsed = time.time() - t0
            est = min(88.0, 100.0 * elapsed / denom)
            emit(
                f"  [ASR] 进度 {est:5.1f}% （估算·等待首段/推理中；"
                f"若已用 GPU 仍慢，可检查任务里 ASR 模型是否过大）"
            )

    hb = threading.Thread(target=_asr_heartbeat, daemon=True)
    hb.start()

    raw_segments: list[tuple[float, float, str]] = []
    try:
        for i, seg in enumerate(segments, start=1):
            text = (seg.text or "").strip()
            if not text:
                continue
            if not first_seg_evt.is_set():
                first_seg_evt.set()
            raw_segments.append((float(seg.start), float(seg.end), text))
            if duration > 0:
                progress = min(seg.end / duration * 100, 100.0)
                emit(f"  [ASR] 进度 {progress:5.1f}%  [{_fmt_ts(seg.start)} → {_fmt_ts(seg.end)}] {text[:40]}")
            else:
                emit(f"  [ASR] 段{i}: [{_fmt_ts(seg.start)} → {_fmt_ts(seg.end)}] {text[:40]}")
    finally:
        first_seg_evt.set()
    return raw_segments
