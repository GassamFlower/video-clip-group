import axios, { AxiosHeaders } from 'axios'
import { getWorkspaceSlug } from '@/utils/workspace'
import { buildApiUrl, resolveApiBase } from '@/utils/publicApiBase'
import { MAX_ASSET_MULTI_FILES, MAX_ASSET_UPLOAD_BYTES } from '@/constants/uploadLimits'
import type {
  BatchRenderOptions,
  FileItem,
  FileKind,
  GenerateCombinationsBody,
  GenerateCombinationsResult,
  PresetItem,
  PresetDraftResponse,
  SystemStatus,
  StoragePathsResponse,
  TaskCreate,
  TaskResponse,
} from './types'

/** 与后端同域时默认 /api；勿将 VITE_API_BASE 写成 127.0.0.1 用于内网多机（见 publicApiBase.ts） */
function apiBase(): string {
  return resolveApiBase()
}

const http = axios.create({
  baseURL: apiBase(),
  timeout: 600_000,
})

http.interceptors.request.use((config) => {
  const slug = getWorkspaceSlug()
  const headers = AxiosHeaders.from(config.headers)
  headers.set('X-Workspace', slug)
  // 添加认证 Token
  const { authHeader } = require('@/stores/auth')
  const ah = authHeader()
  if (ah.Authorization) {
    headers.set('Authorization', ah.Authorization)
  }
  // 勿把 Content-Type 钉成 application/json，否则 multipart 会丢 boundary，远程浏览器上传易失败
  if (config.data instanceof FormData) {
    headers.delete('Content-Type')
    headers.delete('content-type')
  }
  config.headers = headers
  return config
})

// ── 响应拦截器：统一错误处理 ──────────────────────────────────

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const detail = error.response?.data?.detail
    if (detail) {
      // 后端返回了中文错误消息 — 直接透传
      error.userMessage = detail
    } else if (error.code === 'ERR_NETWORK') {
      error.userMessage = '网络连接失败，请确认服务正在运行'
    } else if (error.code === 'ECONNABORTED') {
      error.userMessage = '请求超时，请稍后重试'
    } else {
      error.userMessage = '操作失败，请稍后重试'
    }

    // 401 → 跳转登录页（延迟一点避免页面闪烁）
    if (error.response?.status === 401) {
      const { clearAuth, isLoggedIn } = require('@/stores/auth')
      if (isLoggedIn()) {
        clearAuth()
        setTimeout(() => {
          window.location.href = '/login'
        }, 500)
      }
    }

    return Promise.reject(error)
  }
)

export interface WorkspaceItem {
  slug: string
  name: string
}

export async function fetchWorkspaces(): Promise<WorkspaceItem[]> {
  const { data } = await http.get<{ items?: WorkspaceItem[] }>('/workspaces')
  const items = data.items
  return Array.isArray(items) ? items : []
}

export async function createWorkspace(body: {
  name: string
  slug: string
}): Promise<{ ok: boolean; slug: string; name: string; path: string }> {
  const { data } = await http.post('/workspaces', {
    name: body.name.trim(),
    slug: body.slug.trim().toLowerCase(),
  })
  return data as { ok: boolean; slug: string; name: string; path: string }
}

/** 删除工作区（不可删 default）；须传删除口令；服务端写入 config/workspace_deletions.log */
export async function deleteWorkspace(
  slug: string,
  password: string,
): Promise<{
  ok: boolean
  slug: string
  name: string
  path: string
  tree_deleted: boolean
}> {
  const { data } = await http.delete(`/workspaces/${encodeURIComponent(slug.trim())}`, {
    data: { password: (password || '').trim() },
  })
  return data as {
    ok: boolean
    slug: string
    name: string
    path: string
    tree_deleted: boolean
  }
}

export async function fetchTasks(): Promise<TaskResponse[]> {
  const { data } = await http.get<TaskResponse[]>('/tasks')
  return data
}

export async function updateTask(id: string, patch: Partial<TaskCreate>): Promise<TaskResponse> {
  const { data } = await http.put<TaskResponse>(`/tasks/${id}`, patch)
  return data
}

export async function deleteTask(id: string): Promise<void> {
  await http.delete(`/tasks/${id}`)
}

export async function importVideos(
  scan = true,
  videoNames?: string[],
): Promise<{ added: number; total: number }> {
  const { data } = await http.post('/tasks/import-videos', {
    scan,
    video_names: videoNames && videoNames.length ? videoNames : null,
  })
  return data
}

export async function renderTask(id: string): Promise<void> {
  await http.post(`/tasks/${id}/render`)
}

export async function asrTask(id: string): Promise<void> {
  await http.post(`/tasks/${id}/asr`)
}

/** 停止当前任务行正在进行的 ASR 或单任务渲染（后端 terminate 子进程） */
export async function stopTask(id: string): Promise<{ ok: boolean; message?: string; task_id?: string }> {
  const { data } = await http.post(`/tasks/${id}/stop`)
  return data as { ok: boolean; message?: string; task_id?: string }
}

/** 中止当前批量 ASR / 顺序批量渲染（在条与条之间生效） */
export async function cancelBatchTasks(): Promise<{ ok: boolean; message?: string }> {
  const { data } = await http.post('/tasks/batch/cancel')
  return data as { ok: boolean; message?: string }
}

export async function batchRender(
  opts: BatchRenderOptions | string[] = {},
): Promise<{ total: number; requested: number; skipped_invalid: number; skipped_duplicate: number }> {
  const body: BatchRenderOptions = Array.isArray(opts) ? { ids: opts } : opts
  const payload: Record<string, unknown> = {}
  if (body.ids?.length) payload.ids = body.ids
  if (body.max_workers != null) payload.max_workers = body.max_workers
  if (body.archive_videos != null) payload.archive_videos = body.archive_videos
  const { data } = await http.post<{
    total: number
    requested: number
    skipped_invalid: number
    skipped_duplicate: number
  }>('/tasks/batch-render', payload)
  return data
}

export async function batchAsr(
  ids?: string[],
): Promise<{ total: number; requested: number; skipped_invalid: number; skipped_duplicate: number }> {
  const { data } = await http.post<{
    total: number
    requested: number
    skipped_invalid: number
    skipped_duplicate: number
  }>('/tasks/batch-asr', ids?.length ? { ids } : {})
  return data
}

export async function batchDeleteTasks(ids: string[]): Promise<{ deleted: number; remaining: number }> {
  const { data } = await http.post<{ deleted: number; remaining: number; ok: boolean }>(
    '/tasks/batch-delete',
    { ids },
  )
  return { deleted: data.deleted, remaining: data.remaining }
}

export async function generateCombinations(
  body: GenerateCombinationsBody,
): Promise<GenerateCombinationsResult> {
  const { data } = await http.post<GenerateCombinationsResult>(
    '/tasks/generate-combinations',
    body,
  )
  return data
}

export async function listVideos(): Promise<FileItem[]> {
  const { data } = await http.get<FileItem[]>('/files/videos')
  return data
}

export async function listStickers(): Promise<FileItem[]> {
  const { data } = await http.get<FileItem[]>('/files/stickers')
  return data
}

export async function listSubtitles(): Promise<FileItem[]> {
  const { data } = await http.get<FileItem[]>('/files/subtitles')
  return data
}

export async function listOutputs(): Promise<FileItem[]> {
  const { data } = await http.get<FileItem[]>('/files/outputs')
  return data
}

export async function listVideosDone(): Promise<FileItem[]> {
  const { data } = await http.get<FileItem[]>('/files/videos-done')
  return data
}

export async function restoreDoneVideo(name: string): Promise<void> {
  await http.post(`/files/videos-done/${encodeURIComponent(name)}/restore`)
}

export type { FileKind } from './types'

export function fileUrl(kind: FileKind, name: string): string {
  return `${apiBase()}/files/download/${kind}/${encodeURIComponent(name)}`
}

/** Inline preview (no Content-Disposition) — for <video> / <img> in browser. */
export function previewUrl(kind: FileKind, name: string): string {
  return `${apiBase()}/files/preview/${kind}/${encodeURIComponent(name)}`
}

export async function deleteAsset(kind: FileKind, name: string): Promise<void> {
  await http.delete(`/files/${kind}/${encodeURIComponent(name)}`)
}

export async function uploadAssets(
  target: 'videos' | 'stickers' | 'subtitles',
  files: File[],
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<{ saved: { filename: string; size: number }[]; count: number }> {
  for (const f of files) {
    if (f.size > MAX_ASSET_UPLOAD_BYTES) {
      throw new Error(
        `「${f.name}」超过单文件上限 800MB（当前约 ${(f.size / (1024 * 1024)).toFixed(0)}MB）`,
      )
    }
  }
  const totalBytes = Math.max(1, files.reduce((s, f) => s + f.size, 0))
  const saved: { filename: string; size: number }[] = []
  let prevBytes = 0
  for (let i = 0; i < files.length; i += MAX_ASSET_MULTI_FILES) {
    const batch = files.slice(i, i + MAX_ASSET_MULTI_FILES)
    const fd = new FormData()
    fd.append('target', target)
    for (const f of batch) fd.append('files', f, f.name)
    const { data } = await http.post('/files/upload-multi', fd, {
      signal,
      onUploadProgress: (e) => {
        if (onProgress && e.total) {
          onProgress(prevBytes + e.loaded, totalBytes)
        }
      },
    })
    const part = (data as { saved?: { filename: string; size: number }[] }).saved
    if (Array.isArray(part)) {
      for (const row of part) saved.push(row)
    }
    prevBytes += batch.reduce((s, f) => s + f.size, 0)
  }
  return { saved, count: saved.length }
}

/** 分块大小（仅 uploadVideoChunked 保留作极低内存场景手动调用） */
const VIDEO_CHUNK_BYTES = 32 * 1024 * 1024

function uploadFilenameToBase64Header(name: string): string {
  const bytes = new TextEncoder().encode(name)
  let binary = ''
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]!)
  return btoa(binary)
}

function fastApiDetailToString(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((it) => {
        if (typeof it === 'object' && it !== null && 'msg' in it) {
          return String((it as { msg: unknown }).msg)
        }
        return JSON.stringify(it)
      })
      .join('；')
  }
  return null
}

/** 分块上传会话 ID；部分内网浏览器 / WebView 无 `crypto.randomUUID` */
function clientRandomUUID(): string {
  const c = globalThis.crypto
  if (c && typeof c.randomUUID === 'function') return c.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0
    const v = ch === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

const VIDEO_XHR_TIMEOUT_MS = 900_000

type VideoUploadJson = { filename: string; size: number; path: string }

function xhrPostWorkspaceJson(
  path: string,
  slug: string,
  body: XMLHttpRequestBodyInit,
  extraHeaders: Record<string, string>,
  onProgress: ((loaded: number, total: number) => void) | undefined,
  signal?: AbortSignal,
): Promise<VideoUploadJson> {
  const url = buildApiUrl(path)
  return new Promise((resolve, reject) => {
    let settled = false
    const xhr = new XMLHttpRequest()
    const cleanup = () => {
      if (signal) signal.removeEventListener('abort', onSignalAbort)
    }
    const settle = (action: 'ok' | 'err', val?: VideoUploadJson, err?: unknown) => {
      if (settled) return
      settled = true
      cleanup()
      if (action === 'ok' && val) resolve(val)
      else reject(err instanceof Error ? err : new Error(String(err)))
    }
    const onSignalAbort = () => {
      try {
        xhr.abort()
      } catch {
        /* ignore */
      }
    }
    if (signal) {
      if (signal.aborted) {
        settle('err', undefined, new DOMException('已取消上传', 'AbortError'))
        return
      }
      signal.addEventListener('abort', onSignalAbort)
    }
    xhr.open('POST', url)
    xhr.setRequestHeader('X-Workspace', slug)
    for (const [k, v] of Object.entries(extraHeaders)) {
      xhr.setRequestHeader(k, v)
    }
    xhr.timeout = VIDEO_XHR_TIMEOUT_MS
    xhr.upload.onprogress = (ev) => {
      if (onProgress && ev.lengthComputable) {
        onProgress(ev.loaded, ev.total)
      }
    }
    xhr.onerror = () => settle('err', undefined, new Error('网络错误（XHR）'))
    xhr.ontimeout = () => settle('err', undefined, new Error('上传超时'))
    xhr.onabort = () => settle('err', undefined, new DOMException('已取消上传', 'AbortError'))
    xhr.onload = () => {
      if (xhr.status === 0) {
        settle('err', undefined, new DOMException('已取消上传', 'AbortError'))
        return
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          const data = JSON.parse(xhr.responseText || '{}') as {
            filename?: string
            size?: number
            path?: string
          }
          if (data.filename != null && data.size != null && data.path != null) {
            settle('ok', {
              filename: data.filename,
              size: data.size,
              path: data.path,
            })
          } else {
            settle('err', undefined, new Error('响应格式异常'))
          }
        } catch (e) {
          settle('err', undefined, e instanceof Error ? e : new Error(String(e)))
        }
        return
      }
      let msg = xhr.statusText || `HTTP ${xhr.status}`
      try {
        const j = JSON.parse(xhr.responseText || '{}') as { detail?: unknown }
        const parsed = fastApiDetailToString(j.detail)
        if (parsed) msg = parsed
      } catch {
        /* ignore */
      }
      settle('err', undefined, new Error(`[${xhr.status}] ${msg}`))
    }
    xhr.send(body)
  })
}

/** 视频单文件上传：XHR + FormData（少数环境 raw 异常时可改用此接口） */
export async function uploadVideoRaw(
  file: File,
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<VideoUploadJson> {
  const fd = new FormData()
  fd.append('target', 'videos')
  fd.append('file', file, file.name)
  return xhrPostWorkspaceJson('/files/upload', getWorkspaceSlug(), fd, {}, onProgress, signal)
}

/** 视频单流直传：body 为原始字节，与 `/files/upload-raw` 对齐（默认走此路径，吞吐更好） */
export async function uploadVideoRawBody(
  file: File,
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<VideoUploadJson> {
  const name = file.name || 'video.bin'
  return xhrPostWorkspaceJson(
    '/files/upload-raw',
    getWorkspaceSlug(),
    file,
    {
      'X-Target': 'videos',
      'X-Filename-B64': uploadFilenameToBase64Header(name),
      'X-Filename': encodeURIComponent(name),
      'Content-Type': 'application/octet-stream',
    },
    onProgress,
    signal,
  )
}

/** 大视频分块上传（低内存机器更友好） */
export async function uploadVideoChunked(
  file: File,
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<{ filename: string; size: number; path: string }> {
  const name = file.name || 'video.bin'
  const total = file.size
  if (total < 1) {
    throw new Error('空文件')
  }
  if (total > MAX_ASSET_UPLOAD_BYTES) {
    throw new Error(`单个文件不能超过 800MB（当前约 ${(total / (1024 * 1024)).toFixed(0)}MB）`)
  }
  const uploadId = clientRandomUUID()
  const chunkTotal = Math.max(1, Math.ceil(total / VIDEO_CHUNK_BYTES))
  let last: { filename: string; size: number; path: string } | null = null
  for (let i = 0; i < chunkTotal; i++) {
    const start = i * VIDEO_CHUNK_BYTES
    const end = Math.min(start + VIDEO_CHUNK_BYTES, total)
    const blob = file.slice(start, end)
    const { data } = await http.post<{
      ok: boolean
      done?: boolean
      filename?: string
      size?: number
      path?: string
      chunk_index?: number
    }>('/files/upload-chunk', blob, {
      signal,
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Target': 'videos',
        'X-Filename': encodeURIComponent(name),
        'X-Filename-B64': uploadFilenameToBase64Header(name),
        'X-Upload-Id': uploadId,
        'X-Chunk-Index': String(i),
        'X-Chunk-Total': String(chunkTotal),
        'X-Total-Size': String(total),
      },
      maxBodyLength: Infinity,
      maxContentLength: Infinity,
      onUploadProgress: (e) => {
        if (onProgress && e.total) {
          const base = start
          onProgress(Math.min(base + e.loaded, total), total)
        }
      },
    })
    if (data.done && data.filename && data.path != null && data.size != null) {
      last = { filename: data.filename, size: data.size, path: data.path }
    }
  }
  if (!last) {
    throw new Error('分块上传未完成')
  }
  return last
}

/** 视频一律走 raw 单流（X-Filename-B64），避免 multipart 编解码开销；与 uploadVideoRaw（FormData）并存供特殊场景 */
export async function uploadVideoSmart(
  file: File,
  onProgress?: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<{ filename: string; size: number; path: string }> {
  if (file.size < 1) {
    throw new Error('空文件')
  }
  if (file.size > MAX_ASSET_UPLOAD_BYTES) {
    throw new Error(`单个文件不能超过 800MB（当前约 ${(file.size / (1024 * 1024)).toFixed(0)}MB）`)
  }
  return uploadVideoRawBody(file, onProgress, signal)
}

/** 本机入库：将磁盘路径上的文件 move/copy 到 inputs（需在 settings.ini [ingest] 配置 allowed_roots） */
export async function ingestLocalAssets(
  target: 'videos' | 'stickers' | 'subtitles',
  sourcePaths: string[],
  mode: 'copy' | 'move' = 'move',
): Promise<{
  saved: { filename: string; size: number; path: string }[]
  errors: { path: string; detail: string }[]
  count: number
}> {
  const { data } = await http.post('/files/ingest-local', {
    target,
    source_paths: sourcePaths,
    mode,
  })
  return data
}

export async function openFolder(path?: string, selectFile = false): Promise<void> {
  await http.post('/system/open-folder', { path: path ?? '', select_file: selectFile })
}

export async function fetchSystemStatus(): Promise<SystemStatus> {
  const { data } = await http.get<SystemStatus>('/system/status')
  return data
}

export async function fetchStoragePaths(): Promise<StoragePathsResponse> {
  const { data } = await http.get<StoragePathsResponse>('/system/storage-paths')
  return data
}

const LS_USER_DEFAULTS = 'vcg_user_defaults_json'

export async function fetchUserDefaults(): Promise<Record<string, string>> {
  try {
    const { data } = await http.get<{ values: Record<string, string> }>('/config/user-defaults')
    const v = data.values || {}
    try {
      localStorage.setItem(LS_USER_DEFAULTS, JSON.stringify(v))
    } catch {
      /* ignore */
    }
    return v
  } catch {
    try {
      const raw = localStorage.getItem(LS_USER_DEFAULTS)
      if (raw) return JSON.parse(raw) as Record<string, string>
    } catch {
      /* ignore */
    }
    return {}
  }
}

export async function saveUserDefaults(values: Record<string, string>): Promise<Record<string, string>> {
  try {
    localStorage.setItem(LS_USER_DEFAULTS, JSON.stringify(values))
  } catch {
    /* ignore */
  }
  const { data } = await http.put<{ values: Record<string, string> }>('/config/user-defaults', { values })
  return data.values
}

export async function fetchAsrLexicon(): Promise<{ replacements: Record<string, string> }> {
  const { data } = await http.get<{ replacements: Record<string, string> }>('/config/asr-lexicon')
  return data
}

export async function putAsrLexicon(body: {
  replacements: Record<string, string>
}): Promise<{ replacements: Record<string, string> }> {
  const { data } = await http.put<{ replacements: Record<string, string> }>('/config/asr-lexicon', body)
  return data
}

export async function getSubtitleContent(filename: string): Promise<string> {
  try {
    const { data } = await http.get<{ content: string }>(`/files/subtitle/${encodeURIComponent(filename)}`)
    return data.content ?? ''
  } catch (e: unknown) {
    const st = axios.isAxiosError(e) ? e.response?.status : 0
    if (st === 404) return ''
    throw e
  }
}

export async function saveSubtitleContent(filename: string, content: string): Promise<void> {
  await http.put(`/files/subtitle/${encodeURIComponent(filename)}`, { content })
}

export function triggerBrowserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  try {
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.rel = 'noopener'
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** 带 X-Workspace 下载（浏览器 <a href> 不会带自定义头，多工作区须用此方式） */
export async function downloadFileWithWorkspace(apiPath: string, downloadName: string): Promise<void> {
  const url = buildApiUrl(apiPath.startsWith('/') ? apiPath : `/${apiPath}`)
  const res = await fetch(url, { headers: { 'X-Workspace': getWorkspaceSlug() } })
  if (!res.ok) {
    let msg = `HTTP ${res.status}`
    try {
      const ct = res.headers.get('content-type') || ''
      if (ct.includes('application/json')) {
        const j = (await res.json()) as { detail?: unknown }
        if (typeof j.detail === 'string') msg = j.detail
      }
    } catch {
      /* ignore */
    }
    throw new Error(msg)
  }
  const blob = await res.blob()
  triggerBrowserDownload(blob, downloadName)
}

export async function syncSubtitles(body: {
  source: string
  targets: string[]
  overwrite?: boolean
}): Promise<{
  ok: boolean
  written: number
  skipped: number
  skipped_items: { filename: string; reason: string }[]
}> {
  const { data } = await http.post('/files/subtitle/sync', body)
  return data as {
    ok: boolean
    written: number
    skipped: number
    skipped_items: { filename: string; reason: string }[]
  }
}

export async function downloadOutputsZipBlob(filenames: string[]): Promise<Blob> {
  try {
    const res = await http.post(
      `/files/outputs/download-zip`,
      { filenames },
      {
        responseType: 'blob',
        timeout: 600_000,
      },
    )
    return res.data as Blob
  } catch (e: unknown) {
    if (axios.isAxiosError(e) && e.response?.data instanceof Blob) {
      const t = await e.response.data.text()
      try {
        const j = JSON.parse(t) as { detail?: unknown }
        const d = j.detail
        const msg =
          typeof d === 'string'
            ? d
            : Array.isArray(d)
              ? d
                  .map((x) =>
                    typeof x === 'object' && x && 'msg' in x ? String((x as { msg: unknown }).msg) : String(x),
                  )
                  .join('；')
              : t.slice(0, 400)
        throw new Error(msg)
      } catch (inner) {
        if (inner instanceof Error && inner.message !== 'Unexpected end of JSON input') throw inner
      }
      throw new Error(t.slice(0, 400) || '打包失败')
    }
    throw e
  }
}

export async function putOutputEncoding(body: {
  use_gpu: string
  video_codec?: string | null
}): Promise<{
  ok: boolean
  use_gpu: string
  video_codec: string
  effective_encoder: string
  pick_source: string
}> {
  const { data } = await http.put('/config/output-encoding', body)
  return data
}

export async function fetchPresets(): Promise<PresetItem[]> {
  const { data } = await http.get<PresetItem[]>('/config/presets')
  return data
}

export async function createPreset(body: {
  name: string
  kind: string
  data: Record<string, unknown>
}): Promise<PresetItem> {
  const { data } = await http.post<PresetItem>('/config/presets', body)
  return data
}

export async function generatePresetDraft(body: {
  description: string
  kind?: string
}): Promise<PresetDraftResponse> {
  const { data } = await http.post<PresetDraftResponse>('/config/presets/draft', {
    description: body.description,
    kind: body.kind || 'subtitle',
  })
  return data
}

export async function updatePreset(
  id: string,
  body: { name: string; kind: string; data: Record<string, unknown> },
): Promise<PresetItem> {
  const { data } = await http.put<PresetItem>(`/config/presets/${encodeURIComponent(id)}`, body)
  return data
}

export async function deletePreset(id: string): Promise<void> {
  await http.delete(`/config/presets/${encodeURIComponent(id)}`)
}

export async function applyPreset(
  presetId: string,
  taskIds?: string[],
): Promise<{
  updated: number
  message?: string
  skipped_sticker_empty?: number
  skipped_subtitle_empty?: number
  subtitle_validation_errors?: number
}> {
  const { data } = await http.post<{
    updated?: number
    message?: string
    skipped_sticker_empty?: number
    skipped_subtitle_empty?: number
    subtitle_validation_errors?: number
  }>('/tasks/apply-preset', {
    preset_id: String(presetId ?? '').trim(),
    task_ids: taskIds?.length ? taskIds.map((id) => String(id)) : null,
  })
  return {
    updated: data.updated ?? 0,
    message: data.message,
    skipped_sticker_empty: data.skipped_sticker_empty,
    skipped_subtitle_empty: data.skipped_subtitle_empty,
    subtitle_validation_errors: data.subtitle_validation_errors,
  }
}
