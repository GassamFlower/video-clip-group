from __future__ import annotations

from enum import Enum
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class SubtitleMode(str, Enum):
    auto = "auto"
    custom = "custom"
    none = "none"


class StickerLayer(BaseModel):
    file: str = ""
    preset: str = "top_right"
    scale: float = 1.0
    x: str = "W-w-10"
    y: str = "10"
    start: float = 0.0
    end: float = -1.0


class TaskCreate(BaseModel):
    video_name: str = Field(..., description="视频文件名（位于 inputs/videos）")
    output_name: str = ""
    subtitle_mode: SubtitleMode = SubtitleMode.auto
    manual_subtitle_priority: bool = True
    force_asr: bool = False
    save_asr_to_inputs: bool = True
    align_script_asr: bool = True
    asr_model: str = "base"
    asr_language: str = "zh"
    subtitle_rhythm: str = "auto"
    subtitle_max_chars: int = 22
    subtitle_min_duration: float = 0.8
    font_name: str = "Microsoft YaHei"
    font_size: int = 24
    primary_color: str = "FFFFFF"
    outline_color: str = "000000"
    subtitle_position: str = "bottom"
    subtitle_margin_v: int = 25
    subtitle_y_offset: int = 0
    script_text: str = ""
    sticker_layers: List[StickerLayer] = Field(default_factory=list)
    sticker_avoid_subtitle: bool = True
    sticker_avoid_padding: int = 12


class TaskUpdate(BaseModel):
    video_name: Optional[str] = None
    output_name: Optional[str] = None
    subtitle_mode: Optional[SubtitleMode] = None
    manual_subtitle_priority: Optional[bool] = None
    force_asr: Optional[bool] = None
    save_asr_to_inputs: Optional[bool] = None
    align_script_asr: Optional[bool] = None
    asr_model: Optional[str] = None
    asr_language: Optional[str] = None
    subtitle_rhythm: Optional[str] = None
    subtitle_max_chars: Optional[int] = None
    subtitle_min_duration: Optional[float] = None
    font_name: Optional[str] = None
    font_size: Optional[int] = None
    primary_color: Optional[str] = None
    outline_color: Optional[str] = None
    subtitle_position: Optional[str] = None
    subtitle_margin_v: Optional[int] = None
    subtitle_y_offset: Optional[int] = None
    script_text: Optional[str] = None
    sticker_layers: Optional[List[StickerLayer]] = None
    sticker_avoid_subtitle: Optional[bool] = None
    sticker_avoid_padding: Optional[int] = None


class TaskResponse(BaseModel):
    id: str
    status: str
    config: TaskCreate
    output_path: Optional[str] = None
    error_message: Optional[str] = Field(default=None, description="失败时的错误说明")
    progress: float = Field(default=0.0, description="最近一次运行进度 0–100")
    detail: Optional[str] = Field(default=None, description="排队/识别中/跳过原因等说明")
    created_at: str = ""
    updated_at: str = ""


class TaskBatchUpdateBody(BaseModel):
    tasks: List[dict]


class ImportVideosBody(BaseModel):
    video_names: Optional[List[str]] = None
    scan: bool = Field(
        default=True,
        description="为 True 且未传 video_names 时，扫描 inputs/videos 并追加不在任务表中的视频",
    )


class BatchDeleteBody(BaseModel):
    """仅删除指定行；不可删光任务表（与单条删除一致，至少保留一行）。"""

    ids: List[str] = Field(..., min_length=1, description="任务 id（CSV 行号字符串）列表")


class RemoveTasksByVideoNameBody(BaseModel):
    """按视频文件名移除任务表行（与素材管理「缺失」或删文件后同步一致）。"""

    video_name: str = Field(..., min_length=1, description="视频文件名，须与任务表「视频文件名」列完全一致")


class BatchIdsBody(BaseModel):
    ids: Optional[List[str]] = Field(default=None, description="任务 id 列表；为空则处理全部任务")
    max_workers: Optional[int] = Field(
        default=None,
        ge=1,
        le=64,
        description="渲染并发数；不传则按 CPU/2 自动选择（最多 4，沿用旧逻辑）",
    )
    archive_videos: bool = Field(
        default=False,
        description="批渲染成功后把源视频移动到 inputs/videos/done/，仅当该视频的所有命中任务都成功才会移动",
    )


class GenerateCombinationsBody(BaseModel):
    """笛卡尔积生成：每个视频 × 每个贴片 = 一条任务（继承个人默认值）。"""

    video_names: Optional[List[str]] = Field(
        default=None,
        description="参与组合的视频文件名；留空且 scan_videos=True 时扫描 inputs/videos",
    )
    sticker_names: Optional[List[str]] = Field(
        default=None,
        description="参与组合的贴片文件名；留空且 scan_stickers=True 时扫描 inputs/stickers",
    )
    scan_videos: bool = True
    scan_stickers: bool = True
    output_pattern: str = Field(
        default="{video}_{sticker}.mp4",
        description="可用占位符：{video} 视频不含扩展名；{sticker} 贴片不含扩展名；{ext} 视频原扩展名（不含点）",
    )
    sticker_preset: str = Field(
        default="bottom_right",
        description="贴片角点：top_left/top_right/bottom_left/bottom_right/center",
    )
    sticker_scale: float = Field(default=1.0, ge=0.05, le=10.0)
    subtitle_mode: Optional[SubtitleMode] = Field(
        default=SubtitleMode.none,
        description="组合任务通常只做贴片不要字幕；可改成 auto 让 ASR 跑一遍",
    )
    skip_existing: bool = Field(
        default=True,
        description="若任务表中已存在相同 视频+贴片+输出名 的组合则跳过",
    )
    sticker_four_corners: bool = Field(
        default=False,
        description="为 True 时，每条组合任务在四个角各叠一层贴片（左上/右上/左下/右下），"
        "贴片文件与当前组合中的那张相同，无需至少 4 个贴片文件",
    )
    sticker_four_corners_random: bool = Field(
        default=False,
        description="需与 sticker_four_corners 同时为 True。每条任务只按「视频」计一条，"
        "从已选贴片中随机取 4 张分配到四角（不少于 4 张时为无放回；不足 4 张时有放回）。"
        "输出模板里 {sticker} 为四角贴片主文件名（无扩展名）用下划线连接。",
    )


class ApplyPresetBody(BaseModel):
    preset_id: str = Field(..., description="web_presets.json 中的预设 id")
    task_ids: Optional[List[str]] = Field(
        default=None,
        description="要应用的任务行 id；为空表示全部任务",
    )

    @field_validator("preset_id", mode="before")
    @classmethod
    def _coerce_preset_id(cls, v: Any) -> str:
        return str(v).strip() if v is not None else ""

    @field_validator("task_ids", mode="before")
    @classmethod
    def _coerce_task_ids(cls, v: Any) -> Optional[List[str]]:
        if v is None:
            return None
        if not isinstance(v, list):
            return None
        out = [str(x).strip() for x in v if str(x).strip() != ""]
        return out or None


class FileItem(BaseModel):
    name: str
    size: int
    modified_at: str
    storage: Literal["active", "archived", "missing"] = Field(
        default="active",
        description="active=inputs/videos；archived=任务引用且在 inputs/videos/done；missing=任务引用但磁盘未找到",
    )


class SubtitleContentBody(BaseModel):
    content: str


class SubtitleSyncBody(BaseModel):
    """将一份 SRT 内容复制到多个目标文件名（inputs/subtitles 下）。"""

    source: str = Field(..., description="源字幕文件名，如 foo.srt")
    targets: List[str] = Field(
        ...,
        min_length=1,
        max_length=150,
        description="目标字幕文件名列表，与源内容一致；不含源本身",
    )
    overwrite: bool = Field(default=True, description="目标已存在时是否覆盖；为 false 则跳过已有文件")


class OutputsZipBody(BaseModel):
    """将 outputs 目录下多个成品打成 zip 供浏览器下载。"""

    filenames: List[str] = Field(..., min_length=1, max_length=50, description="成品文件名列表（basename）")


class LocalIngestBody(BaseModel):
    """将本机磁盘上已有文件复制/移动到 inputs（不走浏览器上传）。须在 settings.ini [ingest] 中配置 allowed_roots。"""

    target: Literal["videos", "stickers", "subtitles"]
    source_paths: List[str] = Field(..., min_length=1, max_length=80)
    mode: Literal["copy", "move"] = "move"

    @field_validator("source_paths", mode="before")
    @classmethod
    def _strip_paths(cls, v: Any) -> List[str]:
        if not isinstance(v, list):
            raise TypeError("source_paths 须为字符串数组")
        out = [str(p).strip() for p in v if str(p).strip()]
        if not out:
            raise ValueError("source_paths 不能为空")
        return out


class SystemStatus(BaseModel):
    ffmpeg_path: str
    ffmpeg_version: str
    gpu_available: bool
    gpu_name: str
    # faster-whisper / ASR 实际使用 ctranslate2；与 PyTorch 无关
    asr_ct2_cuda_devices: int = -1
    asr_ct2_version: str = ""
    disk_total_gb: float
    disk_free_gb: float
    python_version: str
    cpu_count: int = 1
    suggested_workers: int = 1
    # FFmpeg 硬件编码能力（与 PyTorch CUDA 无关）
    ffmpeg_gpu_encoders: List[str] = Field(default_factory=list)
    ffmpeg_cpu_encoders: List[str] = Field(default_factory=list)
    ffmpeg_recommended_encoder: str = ""
    output_use_gpu: str = "auto"
    output_video_codec: str = ""
    effective_video_encoder: str = ""


class StoragePathsResponse(BaseModel):
    """当前工作区在服务器上的绝对路径（内网运维给剪辑「看到放哪」用）；勿暴露到公网。"""

    workspace_slug: str = "default"
    data_root: str = ""
    inputs: str = ""
    inputs_videos: str = ""
    inputs_stickers: str = ""
    inputs_subtitles: str = ""
    outputs: str = ""
    config: str = ""
    temp: str = ""
    # 运维在服务器环境变量中配置的说明，例如 UNC：\\192.168.101.141\共享名
    unc_access_hint: str = ""
    # 结构化 SMB 展示（剪辑映射网络驱动器用）；均来自环境变量，不设则为空
    smb_unc: str = ""
    smb_share_type: str = ""
    smb_server_path: str = ""


class OutputEncodingBody(BaseModel):
    """写入 config/settings.ini 的 [output] 编码相关项。"""

    use_gpu: str = Field(default="auto", description="auto | gpu | cpu")
    video_codec: Optional[str] = Field(
        default=None,
        description="强制编码器名，留空或空字符串表示不强制（由 use_gpu 自动选）",
    )


class PresetItem(BaseModel):
    id: str
    name: str
    kind: str = Field(description="subtitle | sticker")
    data: dict[str, Any] = Field(default_factory=dict)


class PresetCreate(BaseModel):
    name: str
    kind: str = "subtitle"
    data: dict[str, Any] = Field(default_factory=dict)


class PresetDraftGenerateBody(BaseModel):
    """按自然语言描述生成预设草案（仅草案，不落库）。"""

    description: str = Field(default="", description="剪辑人员输入的风格/用途描述")
    kind: str = Field(default="subtitle", description="subtitle | sticker")


class PresetDraftResponse(BaseModel):
    name_suggestion: str = ""
    kind: str = "subtitle"
    data: dict[str, Any] = Field(default_factory=dict)
    hints: List[str] = Field(default_factory=list)


class SettingsIniResponse(BaseModel):
    sections: dict[str, dict[str, str]]


class UserDefaultsResponse(BaseModel):
    values: dict[str, str]


class AsrLexiconResponse(BaseModel):
    """与 config/asr_lexicon.json 中 replacements 字段一致。"""

    replacements: dict[str, str] = Field(default_factory=dict)


class AsrLexiconPutBody(BaseModel):
    replacements: dict[str, str] = Field(default_factory=dict)
