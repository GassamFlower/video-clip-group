import os
import re
import shutil
import subprocess
import configparser
import uuid

_TOP_ANCHORED_Y_RE = re.compile(r"^\s*(\d+)\s*$")
_BOTTOM_ANCHORED_Y_RE = re.compile(r"^\s*H-h(?:\s*-\s*(\d+))?\s*$", re.IGNORECASE)


# ── FFmpeg 路径自动探测 ──────────────────────────────────────────────
def _find_ffmpeg():
    """
    探测顺序：
      1. config/settings.ini 中 [ffmpeg] path
      2. imageio-ffmpeg 自带的二进制（推荐，自带 libass）
      3. 系统 PATH 中的 ffmpeg
      4. 常见 Conda / 默认安装路径兜底
    """
    base_dir = os.environ.get(
        "VIDEOCLIPGROUP_BASE_DIR",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    ini_path = os.path.join(base_dir, 'config', 'settings.ini')
    if os.path.exists(ini_path):
        cfg = configparser.ConfigParser()
        cfg.read(ini_path, encoding='utf-8')
        path = cfg.get('ffmpeg', 'path', fallback='').strip()
        if path and os.path.exists(path):
            return path

    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass

    found = shutil.which('ffmpeg')
    if found:
        return found

    candidates = [
        r'E:\anaconda3\envs\VideoClip\Library\bin\ffmpeg.exe',
        r'C:\ProgramData\Anaconda3\Library\bin\ffmpeg.exe',
        r'C:\ffmpeg\bin\ffmpeg.exe',
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return 'ffmpeg'


FFMPEG_PATH = _find_ffmpeg()
_ffmpeg_dir = os.path.dirname(FFMPEG_PATH)
if _ffmpeg_dir and os.path.isdir(_ffmpeg_dir):
    os.environ['PATH'] = _ffmpeg_dir + os.pathsep + os.environ.get('PATH', '')


def probe_media_duration_seconds(media_path: str) -> float:
    """
    读取媒体容器时长（秒），供渲染阶段输出粗略进度。
    失败或未探测到时返回 0.0。
    """
    ffmpeg_bin = FFMPEG_PATH or "ffmpeg"
    base = os.path.dirname(os.path.abspath(ffmpeg_bin))
    low = os.path.basename(ffmpeg_bin).lower()
    if "ffmpeg" in low:
        probe_bin = os.path.join(base, low.replace("ffmpeg", "ffprobe"))
    else:
        probe_bin = os.path.join(base, "ffprobe.exe" if os.name == "nt" else "ffprobe")
    if not os.path.isfile(probe_bin):
        probe_bin = shutil.which("ffprobe") or "ffprobe"
    path_abs = os.path.abspath(media_path)
    if not os.path.isfile(path_abs):
        return 0.0
    try:
        r = subprocess.run(
            [
                probe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path_abs,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if r.returncode != 0:
            return 0.0
        return max(0.0, float((r.stdout or "").strip() or 0.0))
    except Exception:
        return 0.0


# ffmpeg-python 延迟导入：避免仅启动 Web / 导入本模块就必须安装 pip 包；
# PyInstaller 仍可通过 web_entry 在 frozen 下显式 import 或 hiddenimports 打入包。
_ffmpeg_py_mod = None


def _ffmpeg_py():
    global _ffmpeg_py_mod
    if _ffmpeg_py_mod is None:
        import ffmpeg as _m
        if not hasattr(_m, "input"):
            mod_path = getattr(_m, "__file__", "unknown")
            raise RuntimeError(
                "检测到错误的 ffmpeg Python 包，当前模块不包含 ffmpeg.input。\n"
                f"当前导入: {mod_path}\n"
                "请在正在运行服务的同一 Python 环境执行：\n"
                "  python -m pip uninstall -y ffmpeg python-ffmpeg\n"
                "  python -m pip install -U ffmpeg-python\n"
                "然后重启服务再试。"
            )

        _ffmpeg_py_mod = _m
    return _ffmpeg_py_mod


# ── FFmpeg 能力检测 ────────────────────────────────────────────────
_FILTER_CACHE = None
_ENCODER_CACHE = None


def _ffmpeg_has_filter(filter_name):
    """检查指定滤镜是否在当前 FFmpeg 中可用。"""
    global _FILTER_CACHE
    if _FILTER_CACHE is None:
        try:
            r = subprocess.run(
                [FFMPEG_PATH, '-hide_banner', '-filters'],
                capture_output=True, text=True, timeout=10,
            )
            _FILTER_CACHE = r.stdout
        except Exception:
            _FILTER_CACHE = ''
    return any(
        f' {filter_name} ' in line
        for line in _FILTER_CACHE.split('\n')
    )


def _list_encoders():
    """返回当前 FFmpeg 编译进的视频编码器名集合（小写）。"""
    global _ENCODER_CACHE
    if _ENCODER_CACHE is not None:
        return _ENCODER_CACHE
    names = set()
    try:
        r = subprocess.run(
            [FFMPEG_PATH, '-hide_banner', '-encoders'],
            capture_output=True, text=True, timeout=10,
        )
        for line in r.stdout.splitlines():
            # 视频编码器行格式：" V..... h264_nvenc           NVIDIA NVENC H.264 ..."
            stripped = line.strip()
            if not stripped or len(line) < 8:
                continue
            head = line[:7]
            if 'V' not in head:
                continue
            parts = stripped.split()
            if len(parts) < 2:
                continue
            cand = parts[1]
            if cand and cand[0].isalpha():
                names.add(cand.lower())
    except Exception:
        pass
    _ENCODER_CACHE = names
    return names


# 偏好顺序：硬件优先，回退 CPU。GPU 编码通常 5-10× 快于 libx264。
_GPU_PREFERRED = (
    'h264_nvenc',     # NVIDIA NVENC
    'hevc_nvenc',     # NVIDIA NVENC HEVC
    'h264_amf',       # AMD AMF
    'h264_qsv',       # Intel Quick Sync
    'h264_videotoolbox',  # macOS VideoToolbox
)
_CPU_FALLBACK = ('libx264',)


def detect_encoder_capabilities():
    """供 system_status 使用：返回当前可用的编码器列表与建议默认。"""
    encoders = _list_encoders()
    gpu = [e for e in _GPU_PREFERRED if e in encoders]
    cpu = [e for e in _CPU_FALLBACK if e in encoders]
    return {
        'all_encoders': sorted(encoders),
        'gpu_available': gpu,
        'cpu_available': cpu,
        'recommended': (gpu[0] if gpu else (cpu[0] if cpu else 'libx264')),
    }


def pick_video_encoder(mode='auto', explicit=''):
    """
    选择实际渲染要用的编码器。
      mode='auto' → 有 GPU 用 GPU，没有用 libx264
      mode='gpu'  → 强制走第一个 GPU；没找到回退 libx264 并在日志里警告
      mode='cpu'  → 强制 libx264
      explicit='hevc_nvenc' 等 → 优先用显式名（前提是当前 FFmpeg 支持）
    返回 (encoder_name, source_label)
    """
    encoders = _list_encoders()
    explicit = (explicit or '').strip().lower()
    if explicit and explicit in encoders:
        return explicit, 'explicit'

    mode = (mode or 'auto').strip().lower()
    if mode == 'cpu':
        return 'libx264', 'cpu-forced'
    if mode == 'gpu':
        for cand in _GPU_PREFERRED:
            if cand in encoders:
                return cand, 'gpu-forced'
        return 'libx264', 'gpu-fallback-cpu'
    # auto
    for cand in _GPU_PREFERRED:
        if cand in encoders:
            return cand, 'auto-gpu'
    return 'libx264', 'auto-cpu'


# ── 简体字幕字体（避免繁体/日文字体导致字形不符合大陆习惯）────────────
_DEFAULT_SUBTITLE_SC_FONT = "Microsoft YaHei"
# 精确匹配（不区分大小写时用 lower 键查）
_SC_FONT_REPLACE_LOWER = {
    "mingliu": _DEFAULT_SUBTITLE_SC_FONT,
    "pmingliu": _DEFAULT_SUBTITLE_SC_FONT,
    "mingliu_hkscs": _DEFAULT_SUBTITLE_SC_FONT,
    "mingliu-extb": _DEFAULT_SUBTITLE_SC_FONT,
    "ms gothic": _DEFAULT_SUBTITLE_SC_FONT,
    "ms pgothic": _DEFAULT_SUBTITLE_SC_FONT,
    "ms ui gothic": _DEFAULT_SUBTITLE_SC_FONT,
    "yu gothic": _DEFAULT_SUBTITLE_SC_FONT,
    "yugothic": _DEFAULT_SUBTITLE_SC_FONT,
    "meiryo": _DEFAULT_SUBTITLE_SC_FONT,
    "meiryo ui": _DEFAULT_SUBTITLE_SC_FONT,
    "microsoft jhenghei": _DEFAULT_SUBTITLE_SC_FONT,
    "microsoft jhenghei ui": _DEFAULT_SUBTITLE_SC_FONT,
    "dfkai-sb": _DEFAULT_SUBTITLE_SC_FONT,
    "dfkaisb": _DEFAULT_SUBTITLE_SC_FONT,
    "biaukai": _DEFAULT_SUBTITLE_SC_FONT,
    "hiragino sans tc": _DEFAULT_SUBTITLE_SC_FONT,
}
_SC_FONT_REPLACE_EXACT_ZH = {
    "新細明體": _DEFAULT_SUBTITLE_SC_FONT,
    "細明體": _DEFAULT_SUBTITLE_SC_FONT,
    "微軟正黑體": _DEFAULT_SUBTITLE_SC_FONT,
    "標楷體": _DEFAULT_SUBTITLE_SC_FONT,
}


def _ensure_simplified_chinese_font(font_name: str) -> str:
    """
    成片字幕统一走「简体字形友好」的字体族：将常见繁体/日文字体名映射为微软雅黑；
    保留 SimHei/SimSun/微软雅黑/黑体/宋体及名称中含 SC/CN/简体 的字体。
    """
    raw = str(font_name or "").strip()
    if not raw:
        return _DEFAULT_SUBTITLE_SC_FONT
    if raw in _SC_FONT_REPLACE_EXACT_ZH:
        return _SC_FONT_REPLACE_EXACT_ZH[raw]
    low = raw.lower()
    if low in _SC_FONT_REPLACE_LOWER:
        return _SC_FONT_REPLACE_LOWER[low]
    if "cjk sc" in low or "sc " in low or low.endswith(" sc") or "简体" in raw or "简黑" in raw:
        return raw
    if "cjk jp" in low or "cjk tc" in low or "cjk hk" in low or "cjk kr" in low:
        return _DEFAULT_SUBTITLE_SC_FONT
    if "mingliu" in low or "pmingliu" in low or "jhenghei" in low:
        return _DEFAULT_SUBTITLE_SC_FONT
    return raw


# ── 字幕样式（libass 路径用 force_style，drawtext 路径直接用字段）──
_POSITION_TO_ALIGNMENT = {
    'bottom': 2,  # 底部居中
    'top':    8,  # 顶部居中
    'center': 5,  # 屏幕居中
    'custom': 8,  # 自定义Y（按距顶部像素）
}


def _normalize_rgb_hex(value):
    """Normalize color to 6-hex RRGGBB."""
    s = str(value or "").strip().replace("#", "").upper()
    if len(s) == 3 and all(ch in "0123456789ABCDEF" for ch in s):
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6 or any(ch not in "0123456789ABCDEF" for ch in s):
        return "FFFFFF"
    return s


def _rgb_to_ass_bgr(rgb_hex):
    """ASS color expects BBGGRR, not RRGGBB."""
    rgb = _normalize_rgb_hex(rgb_hex)
    r = rgb[0:2]
    g = rgb[2:4]
    b = rgb[4:6]
    return f"{b}{g}{r}"


def build_subtitle_style(
    font_name=None,
    font_size=24,
    primary_color='FFFFFF',
    outline_color='000000',
    border_style=1,
    outline=1.5,
    shadow=1,
    margin_v=25,
    position='bottom',
    y_offset=0,
):
    """
    返回样式字典；同时附带一个 .force_style_string 字段供 libass 路径直接使用。
    字体名会经 _ensure_simplified_chinese_font 规范为简体友好字体。
    """
    original_font = str(font_name or "").strip()
    font_name = _ensure_simplified_chinese_font(original_font or _DEFAULT_SUBTITLE_SC_FONT)
    if original_font and font_name != original_font:
        print(f"  [字幕] 字体「{original_font}」已替换为简体常用字体「{font_name}」")
    position_norm = str(position).lower()
    alignment = _POSITION_TO_ALIGNMENT.get(position_norm, 2)
    y_offset = int(y_offset)
    # 规则：
    # - top/bottom: 在基础边距上做微调（正值下移，负值上移）
    # - center: 默认居中；若有偏移则转成“顶部绝对Y”来实现上下微调
    # - custom: y_offset 视为“距顶部绝对Y像素”
    if position_norm == 'top':
        margin_effective = max(0, int(margin_v) + y_offset)
    elif position_norm == 'bottom':
        margin_effective = max(0, int(margin_v) - y_offset)
    elif position_norm == 'center':
        if y_offset == 0:
            margin_effective = int(margin_v)
        else:
            alignment = 8
            margin_effective = max(0, 960 + y_offset)  # 按1080x1920基准
    elif position_norm == 'custom':
        alignment = 8
        margin_effective = max(0, y_offset)
    else:
        margin_effective = int(margin_v)
    primary_rgb = _normalize_rgb_hex(primary_color)
    outline_rgb = _normalize_rgb_hex(outline_color)
    # libass force_style 颜色是 BBGGRR
    primary_ass = _rgb_to_ass_bgr(primary_rgb)
    outline_ass = _rgb_to_ass_bgr(outline_rgb)
    force_style = (
        f"FontName={font_name},"
        f"FontSize={font_size},"
        f"PrimaryColour=&H00{primary_ass},"
        f"OutlineColour=&H00{outline_ass},"
        f"BorderStyle={border_style},"
        f"Outline={outline},"
        f"Shadow={shadow},"
        f"MarginV={margin_effective},"
        f"Alignment={alignment}"
    )
    return {
        'font_name':     font_name,
        'font_size':     int(font_size),
        # drawtext 路径使用常规 RGB
        'primary_color': primary_rgb,
        'outline_color': outline_rgb,
        'margin_v':      margin_effective,
        'position':      position_norm,
        'y_offset':      y_offset,
        'force_style':   force_style,
    }


# ── 字体文件解析（drawtext 兜底用）────────────────────────────────
_FONT_LOOKUP = {
    'SimHei':           ['C:/Windows/Fonts/simhei.ttf'],
    '黑体':              ['C:/Windows/Fonts/simhei.ttf'],
    'Microsoft YaHei':  ['C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyh.ttf'],
    'Microsoft YaHei UI': ['C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyhui.ttf'],
    '微软雅黑':          ['C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyh.ttf'],
    'SimSun':           ['C:/Windows/Fonts/simsun.ttc'],
    '宋体':              ['C:/Windows/Fonts/simsun.ttc'],
    'KaiTi':            ['C:/Windows/Fonts/simkai.ttf'],
    '楷体':              ['C:/Windows/Fonts/simkai.ttf'],
    'FangSong':         ['C:/Windows/Fonts/simfang.ttf'],
    '仿宋':              ['C:/Windows/Fonts/simfang.ttf'],
    'PingFang SC':      ['/System/Library/Fonts/PingFang.ttc'],
    'Arial':            ['C:/Windows/Fonts/arial.ttf'],
}
_FONT_FALLBACK = [
    'C:/Windows/Fonts/msyh.ttc',
    'C:/Windows/Fonts/simhei.ttf',
    'C:/Windows/Fonts/simsun.ttc',
    'C:/Windows/Fonts/arial.ttf',
    '/System/Library/Fonts/PingFang.ttc',
]


def _resolve_font_file(font_name):
    for c in _FONT_LOOKUP.get(font_name, []) + _FONT_FALLBACK:
        if os.path.exists(c):
            return c
    return None


# ── SRT 解析（drawtext 兜底用）────────────────────────────────────
_TS_RE = re.compile(
    r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*'
    r'(\d+):(\d+):(\d+)[,.](\d+)'
)


def _parse_srt(srt_path):
    """返回 [(start_sec, end_sec, text), ...]"""
    with open(srt_path, 'r', encoding='utf-8-sig') as f:
        content = f.read()
    blocks = re.split(r'\n\s*\n', content.strip())
    entries = []
    for block in blocks:
        lines = block.strip().split('\n')
        ts_idx = None
        for i, line in enumerate(lines):
            if _TS_RE.search(line):
                ts_idx = i
                break
        if ts_idx is None:
            continue
        m = _TS_RE.search(lines[ts_idx])
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(x) for x in m.groups())
        start = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000
        end   = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000
        text = '\n'.join(lines[ts_idx + 1:]).strip()
        if text:
            entries.append((start, end, text))
    return entries


# ── drawtext 兜底字幕 ────────────────────────────────────────────
def _apply_drawtext_subtitles(v, srt_path, style, work_dir):
    """
    在没有 libass / subtitles 滤镜可用时，使用 drawtext + textfile
    实现按时间轴出现的字幕。返回 (新视频流, 临时文件列表)。
    """
    entries = _parse_srt(srt_path)
    if not entries:
        return v, []

    font_file = _resolve_font_file(style['font_name'])
    if not font_file:
        raise RuntimeError(
            "drawtext 兜底失败：找不到任何可用字体。"
            "请将 'config/settings.ini' 中的 ffmpeg.path 指向带 libass 的 ffmpeg，"
            "或在系统中安装 SimHei / Microsoft YaHei 字体。"
        )

    # 位置映射
    if style['position'] == 'top':
        y_expr = str(style['margin_v'])
    elif style['position'] == 'center':
        y_expr = '(h-text_h)/2'
    else:
        y_expr = f"h-text_h-{style['margin_v']}"
    x_expr = '(w-text_w)/2'

    primary = f"0x{style['primary_color'].upper()}"
    outline = f"0x{style['outline_color'].upper()}"

    text_files = []
    for i, (start, end, text) in enumerate(entries):
        tf = os.path.join(work_dir, f'_drawtext_{i:04d}.txt')
        with open(tf, 'w', encoding='utf-8') as f:
            f.write(text)
        text_files.append(tf)

        v = v.filter(
            'drawtext',
            fontfile=font_file.replace('\\', '/'),
            textfile=tf.replace('\\', '/'),
            reload=0,
            fontsize=style['font_size'],
            fontcolor=primary,
            bordercolor=outline,
            borderw=2,
            x=x_expr,
            y=y_expr,
            line_spacing=4,
            enable=f'between(t,{start},{end})',
        )
    return v, text_files


def _overlay_one_sticker(
    v_stream,
    sticker_path,
    sticker_x,
    sticker_y,
    sticker_start,
    sticker_end,
    sticker_scale,
    *,
    branch_index=0,
):
    """在视频流上叠加单个贴片；返回新视频流。

    branch_index：同一任务中多次叠加时递增。ffmpeg-python 会把完全相同的
    input+scale 子图合并成一个节点，导致一个 scale 输出连到多个 overlay 而报错
    （multiple outgoing edges… split filter is probably required）。
    在 scale 表达式里加入 branch_index*0 使各分支参数唯一，避免误合并。
    """
    if not sticker_path or not os.path.exists(sticker_path):
        return v_stream

    sticker_abs = os.path.abspath(sticker_path)
    ext = os.path.splitext(sticker_abs)[1].lower()
    is_gif = ext == '.gif'

    ff = _ffmpeg_py()
    if is_gif:
        sticker_input = ff.input(sticker_abs, ignore_loop=0)
    else:
        sticker_input = ff.input(sticker_abs)
    sticker_video = sticker_input.video
    try:
        scale_ratio = float(sticker_scale)
    except (TypeError, ValueError):
        scale_ratio = 1.0
    scale_ratio = max(0.05, min(scale_ratio, 10.0))
    # 表达式末尾 +{branch_index}*0 恒为 0，仅用于打破 ffmpeg-python 对相同子图的合并
    bi = int(branch_index)
    w_scale = f'iw*{scale_ratio:.6f}+{bi}*0'
    h_scale = f'ih*{scale_ratio:.6f}+{bi}*0'
    sticker_video = sticker_video.filter('scale', w_scale, h_scale)

    start = float(sticker_start) if sticker_start not in (None, '', 'nan') else 0.0
    try:
        end = float(sticker_end) if sticker_end not in (None, '', 'nan') else -1.0
    except (TypeError, ValueError):
        end = -1.0

    if end > 0:
        enable_expr = f"between(t,{start},{end})"
    elif start > 0:
        enable_expr = f"gte(t,{start})"
    else:
        enable_expr = None

    print(f"  [贴片] 叠加: {os.path.basename(sticker_path)}  "
          f"缩放={scale_ratio:.2f}x  "
          f"位置=({sticker_x}, {sticker_y})  "
          f"时段={'全程' if enable_expr is None else f'{start}s ~ {end}s'}")

    overlay_kwargs = dict(x=sticker_x, y=sticker_y)
    if is_gif:
        overlay_kwargs['shortest'] = 0
    if enable_expr:
        overlay_kwargs['enable'] = enable_expr

    return ff.overlay(v_stream, sticker_video, **overlay_kwargs)


def _subtitle_safe_bands(style: dict, safe_padding: int) -> tuple[int, int]:
    """返回 (顶部安全带像素, 底部安全带像素)。"""
    font_size = int(style.get("font_size", 24) or 24)
    margin_v = int(style.get("margin_v", 25) or 25)
    # 经验值：单行+描边占用接近 2 倍字号，再加一点缓冲
    text_band = int(font_size * 2.0) + int(max(0, safe_padding))
    return margin_v + text_band, margin_v + text_band


def _avoid_subtitle_overlap_for_sticker(spec: dict, style: dict, safe_padding: int) -> dict:
    """
    在常见角点/边距表达式下自动避让字幕区域。
    仅改写 y（x 不变），并保持表达式风格：
    - top 形如 "10"
    - bottom 形如 "H-h-10"
    """
    out = dict(spec)
    pos = str(style.get("position", "bottom") or "bottom").lower()
    y_raw = str(spec.get("y", "") or "").strip()
    if not y_raw or pos not in ("top", "bottom"):
        return out
    safe_top, safe_bottom = _subtitle_safe_bands(style, safe_padding)

    if pos == "bottom":
        m = _BOTTOM_ANCHORED_Y_RE.match(y_raw)
        if not m:
            return out
        cur = int(m.group(1) or "0")
        if cur >= safe_bottom:
            return out
        out["y"] = f"H-h-{safe_bottom}"
        print(f"  [贴片] 避让字幕：Y 从 {y_raw} 调整为 {out['y']}")
        return out

    m = _TOP_ANCHORED_Y_RE.match(y_raw)
    if not m:
        return out
    cur = int(m.group(1) or "0")
    if cur >= safe_top:
        return out
    out["y"] = str(safe_top)
    print(f"  [贴片] 避让字幕：Y 从 {y_raw} 调整为 {out['y']}")
    return out


# ── 主处理函数 ──────────────────────────────────────────────────────
def _load_encoder_settings(base_dir):
    """从 settings.ini [output] 读取编码偏好，返回 (mode, explicit_codec, audio_codec, audio_bitrate)。"""
    cfg = configparser.ConfigParser()
    ini_path = os.path.join(base_dir, 'config', 'settings.ini')
    if os.path.exists(ini_path):
        try:
            cfg.read(ini_path, encoding='utf-8')
        except Exception:
            pass
    if not cfg.has_section('output'):
        return 'auto', '', 'aac', '128k'
    mode = (cfg.get('output', 'use_gpu', fallback='auto') or 'auto').strip().lower()
    if mode in ('1', 'true', 'yes', 'on'):
        mode = 'gpu'
    elif mode in ('0', 'false', 'no', 'off'):
        mode = 'cpu'
    explicit = (cfg.get('output', 'video_codec', fallback='') or '').strip().lower()
    # 旧版默认 video_codec=libx264 与 use_gpu=auto 同时存在时，不应把 libx264 当成「强制编码」锁死 GPU 分支
    if mode == 'auto' and explicit == 'libx264':
        explicit = ''
    if mode == 'gpu' and explicit == 'libx264':
        explicit = ''
    audio_codec = (cfg.get('output', 'audio_codec', fallback='aac') or 'aac').strip()
    audio_bitrate = (cfg.get('output', 'audio_bitrate', fallback='128k') or '128k').strip()
    return mode, explicit, audio_codec, audio_bitrate


def _encoder_extra_kwargs(encoder):
    """不同编码器最常用的"快但够好"参数预设。"""
    enc = (encoder or '').lower()
    if enc in ('h264_nvenc', 'hevc_nvenc'):
        return {'preset': 'p4', 'rc': 'vbr', 'cq': 23}
    if enc == 'h264_qsv':
        return {'preset': 'medium', 'global_quality': 23}
    if enc == 'h264_amf':
        return {'quality': 'speed', 'rc': 'cqp', 'qp_i': 23, 'qp_p': 23}
    if enc == 'h264_videotoolbox':
        return {'b:v': '6M'}
    # libx264 走 CRF 模式更稳
    return {'crf': 23, 'preset': 'veryfast'}


def process_video(
    video_path,
    srt_path,
    output_path,
    sticker_specs=None,
    subtitle_style=None,
    # ── 兼容旧参数（单贴片）────────────────────────────────────────
    sticker_path=None,
    sticker_x='W-w-10',
    sticker_y='10',
    sticker_start=0,
    sticker_end=-1,
    sticker_scale=1.0,
    sticker_avoid_subtitle=True,
    sticker_avoid_padding=12,
):
    """
    将 SRT 字幕与贴片合成到视频中。
    优先使用 libass `subtitles` 滤镜；若不可用则自动切换 drawtext 兜底。

    sticker_specs: 列表，每项含 path, x, y, start, end, scale（由 task_core 生成）。
    若 sticker_specs 为 None，则使用 sticker_path 等旧参数构造单贴片。
    """
    print(f"[视频合成] 开始处理: {os.path.basename(video_path)}")
    print(f"  [FFmpeg] {FFMPEG_PATH}")

    # 兼容旧调用方式：subtitle_style 也可能是字符串
    if isinstance(subtitle_style, str):
        legacy_style = subtitle_style
        subtitle_style = build_subtitle_style()
        subtitle_style['force_style'] = legacy_style
    elif subtitle_style is None:
        subtitle_style = build_subtitle_style()

    output_path = os.path.abspath(output_path)
    work_dir = os.path.dirname(output_path)
    os.makedirs(work_dir, exist_ok=True)

    ff = _ffmpeg_py()
    video_input = ff.input(os.path.abspath(video_path))
    audio = video_input.audio
    v = video_input.video

    temp_files = []
    temp_dirs = []
    # 关键：subtitles 滤镜在 Windows 上对路径中的 ':' 转义极其敏感，
    # 必须把 SRT 拷到当前工作目录并使用相对路径。
    cwd_for_run = os.getcwd()
    run_token = uuid.uuid4().hex[:10]
    temp_run_dir = os.path.join(cwd_for_run, f"_tmp_vcg_{run_token}")
    os.makedirs(temp_run_dir, exist_ok=True)
    temp_dirs.append(temp_run_dir)
    rel_srt_name = f"_tmp_vcg_{run_token}/subtitles.srt"

    # ── 1. 字幕 ────────────────────────────────────────────────────
    if srt_path and os.path.exists(srt_path):
        if _ffmpeg_has_filter('subtitles'):
            temp_srt = os.path.join(cwd_for_run, rel_srt_name.replace('/', os.sep))
            shutil.copy2(srt_path, temp_srt)
            temp_files.append(temp_srt)
            print(f"  [字幕] libass 路径，应用: {os.path.basename(srt_path)}")
            v = v.filter(
                'subtitles',
                filename=rel_srt_name,
                force_style=subtitle_style['force_style'],
            )
        elif _ffmpeg_has_filter('drawtext'):
            print(f"  [字幕] 当前 FFmpeg 缺少 libass，启用 drawtext 兜底: {os.path.basename(srt_path)}")
            v, dt_files = _apply_drawtext_subtitles(v, srt_path, subtitle_style, temp_run_dir)
            temp_files.extend(dt_files)
        else:
            print("  [警告] FFmpeg 既无 subtitles 也无 drawtext 滤镜，无法压字幕，已跳过。")
    elif srt_path:
        print(f"  [警告] 字幕文件不存在，已跳过: {srt_path}")

    # ── 2. 贴片（可多图层顺序叠加，后者在上层）───────────────────────
    specs = sticker_specs
    if specs is None:
        if sticker_path:
            specs = [{
                "path": sticker_path,
                "x": sticker_x,
                "y": sticker_y,
                "start": sticker_start,
                "end": sticker_end,
                "scale": sticker_scale,
            }]
        else:
            specs = []

    safe_padding = max(0, int(sticker_avoid_padding or 0))
    for branch_i, raw_spec in enumerate(specs):
        spec = dict(raw_spec or {})
        p = spec.get("path") if isinstance(spec, dict) else None
        if not p:
            continue
        if not os.path.exists(p):
            print(f"  [警告] 贴片文件不存在，已跳过: {p}")
            continue
        if sticker_avoid_subtitle and srt_path:
            spec = _avoid_subtitle_overlap_for_sticker(spec, subtitle_style, safe_padding)
        v = _overlay_one_sticker(
            v,
            p,
            spec.get("x", "W-w-10"),
            spec.get("y", "10"),
            spec.get("start", 0),
            spec.get("end", -1),
            spec.get("scale", 1.0),
            branch_index=branch_i,
        )

    # ── 3. 输出 ────────────────────────────────────────────────────
    base_dir = os.environ.get(
        "VIDEOCLIPGROUP_BASE_DIR",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    use_gpu_mode, explicit_codec, audio_codec, audio_bitrate = _load_encoder_settings(base_dir)
    encoder, src_label = pick_video_encoder(mode=use_gpu_mode, explicit=explicit_codec)
    print(
        f"  [编码] {encoder} ({src_label})  音频={audio_codec}@{audio_bitrate}"
        + ("；失败时将回退 libx264" if encoder != "libx264" else "")
    )

    def _stderr_tail(err: Exception, limit: int = 1200) -> str:
        raw = getattr(err, "stderr", None) or b""
        if isinstance(raw, bytes):
            try:
                s = raw.decode("utf-8", errors="replace")
            except Exception:
                s = str(raw)
        else:
            s = str(raw)
        s = s.strip()
        return s[-limit:] if len(s) > limit else s

    encoders_to_try: list[tuple[str, str]] = [(encoder, src_label)]
    if encoder != "libx264":
        encoders_to_try.append(("libx264", "fallback-cpu-after-error"))

    try:
        for enc_try, label_try in encoders_to_try:
            enc_extra_try = _encoder_extra_kwargs(enc_try)
            output_kwargs = {
                "vcodec": enc_try,
                "acodec": audio_codec,
                "b:a": audio_bitrate,
            }
            output_kwargs.update(enc_extra_try)
            print(f"  [编码] 尝试 {enc_try} ({label_try})")
            out = ff.output(v, audio, output_path, **output_kwargs)
            try:
                ff.run(out, cmd=FFMPEG_PATH, overwrite_output=True, quiet=False)
                print(f"  [完成] 输出文件: {output_path}")
                break
            except ff.Error as e:
                tail = _stderr_tail(e)
                print("  [错误] FFmpeg 执行失败:")
                if tail:
                    print(tail)
                if enc_try != "libx264" and encoders_to_try[-1][0] == "libx264":
                    print("  [编码] 硬件编码可能不可用，将用 libx264 再试一次…")
                    continue
                msg = f"FFmpeg 失败 ({enc_try}): {tail or str(e)}"
                raise RuntimeError(msg) from e
    finally:
        for tf in temp_files:
            try:
                os.remove(tf)
            except Exception:
                pass
        for td in temp_dirs:
            try:
                shutil.rmtree(td, ignore_errors=True)
            except Exception:
                pass
