export type SubtitleMode = 'auto' | 'custom' | 'none'

export interface StickerLayer {
  file: string
  preset: string
  scale: number
  x: string
  y: string
  start: number
  end: number
}

export interface TaskCreate {
  video_name: string
  output_name: string
  subtitle_mode: SubtitleMode
  manual_subtitle_priority: boolean
  force_asr: boolean
  save_asr_to_inputs: boolean
  align_script_asr: boolean
  asr_model: string
  asr_language: string
  subtitle_rhythm: string
  subtitle_max_chars: number
  subtitle_min_duration: number
  font_name: string
  font_size: number
  primary_color: string
  outline_color: string
  subtitle_position: string
  subtitle_margin_v: number
  subtitle_y_offset: number
  script_text: string
  sticker_layers: StickerLayer[]
  sticker_avoid_subtitle: boolean
  sticker_avoid_padding: number
}

export interface TaskResponse {
  id: string
  status: string
  config: TaskCreate
  output_path?: string | null
  error_message?: string | null
  progress?: number
  detail?: string | null
  created_at: string
  updated_at: string
}

export interface SystemStatus {
  ffmpeg_path: string
  ffmpeg_version: string
  gpu_available: boolean
  gpu_name: string
  /** faster-whisper / ctranslate2；与 PyTorch 无关。-1 表示未探测到 */
  asr_ct2_cuda_devices?: number
  asr_ct2_version?: string
  disk_total_gb: number
  disk_free_gb: number
  python_version: string
  cpu_count?: number
  suggested_workers?: number
  ffmpeg_gpu_encoders?: string[]
  ffmpeg_cpu_encoders?: string[]
  ffmpeg_recommended_encoder?: string
  output_use_gpu?: string
  output_video_codec?: string
  effective_video_encoder?: string
}

/** 与 GET /api/system/storage-paths 对齐；内网展示服务器绝对路径 */
export interface StoragePathsResponse {
  workspace_slug: string
  data_root: string
  inputs: string
  inputs_videos: string
  inputs_stickers: string
  inputs_subtitles: string
  outputs: string
  config: string
  temp: string
  unc_access_hint: string
  /** 剪辑在本机资源管理器或「映射网络驱动器」中使用的 UNC，如 \\192.168.101.141\共享名 */
  smb_unc: string
  smb_share_type: string
  /** 服务器上被共享的文件夹路径（与 UNC 对应，供对照） */
  smb_server_path: string
}

export interface FileItem {
  name: string
  size: number
  modified_at: string
  /** 视频素材：与任务表对齐；归档或缺失时预览/删除走对应目录 */
  storage?: 'active' | 'archived' | 'missing'
}

export type FileKind = 'videos' | 'stickers' | 'subtitles' | 'outputs' | 'videos-done'

export interface GenerateCombinationsBody {
  video_names?: string[] | null
  sticker_names?: string[] | null
  scan_videos?: boolean
  scan_stickers?: boolean
  output_pattern?: string
  sticker_preset?: string
  sticker_scale?: number
  subtitle_mode?: SubtitleMode
  skip_existing?: boolean
  /** 为 true 时每条任务在四角各叠当前组合中的那张贴片（1 张图会重复 4 次） */
  sticker_four_corners?: boolean
  /** 与 sticker_four_corners 同时为 true：每条任务仅按视频计，从已选贴片中随机抽 4 张占四角 */
  sticker_four_corners_random?: boolean
}

export interface GenerateCombinationsResult {
  added: number
  skipped: number
  total: number
  videos: number
  stickers: number
  message?: string
}

export interface BatchRenderOptions {
  ids?: string[]
  max_workers?: number
  archive_videos?: boolean
}

export interface WsMessage {
  type: string
  task_id?: string
  status?: string
  progress?: number
  message?: string
  level?: string
  total?: number
  completed?: number
  failed?: number
  current_task?: string
  timestamp?: string
  workspace?: string
  /** 素材变更推送：与 /api/files 下列表对应 */
  kinds?: string[]
}

export interface PresetItem {
  id: string
  name: string
  kind: string
  data: Record<string, unknown>
}

export interface PresetDraftResponse {
  name_suggestion: string
  kind: string
  data: Record<string, unknown>
  hints: string[]
}
