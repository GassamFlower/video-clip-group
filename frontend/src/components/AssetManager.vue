<template>
  <el-drawer
    v-model="visible"
    title="素材管理"
    direction="rtl"
    size="min(960px, 96vw)"
    destroy-on-close
    class="asset-drawer"
  >
    <template #header>
      <div class="asset-header">
        <span class="asset-title">素材管理</span>
        <span class="asset-sub">
          上传 / 删除 / 预览；视频为<strong>单连接 raw 直传</strong>（<code>X-Filename-B64</code>），多文件<strong>并行</strong>，进度为字节合计。
          贴片 / 字幕同一次多选会在约 50ms 内<strong>合并为一次 HTTP 批量上传</strong>（单次最多 20 个文件；超出会自动连传多批）。并行或排队上传时可用工具栏<strong>停止上传</strong>立即中断当前 HTTP 并清空未发出的队列。单文件上限
          <strong>800MB</strong>。极大素材仍建议本机拷入或
          <code>ingest-local</code> / scripts/ingest_to_inputs.py。
        </span>
      </div>
    </template>

    <el-tabs v-model="activeTab" class="asset-tabs">
      <el-tab-pane v-for="t in tabs" :key="t.kind" :label="t.label" :name="t.kind">
        <template #label>
          <span class="tab-label">
            {{ t.label }}
            <el-badge
              v-if="(items[t.kind] || []).length"
              :value="(items[t.kind] || []).length"
              :max="999"
              class="tab-badge"
            />
          </span>
        </template>

        <div v-if="t.canUpload" class="upload-zone">
          <el-upload
            :ref="(el: unknown) => setUploadRef(t.kind, el)"
            :action="''"
            :http-request="(opts: UploadReq) => doUpload(t.kind as UploadKind, opts)"
            :show-file-list="false"
            multiple
            drag
            :accept="t.accept"
          >
            <el-icon class="upload-ico"><UploadFilled /></el-icon>
            <div class="upload-text">
              拖文件到这里，或<em>点击选择</em>
              <span class="upload-hint">{{ t.hint }}</span>
            </div>
          </el-upload>
          <el-progress
            v-if="uploadProgress[t.kind] != null && uploadProgress[t.kind]! < 100"
            :percentage="uploadProgress[t.kind]"
            :stroke-width="6"
            class="upload-progress"
          />
        </div>

        <div class="asset-toolbar">
          <span class="muted tiny">
            共 {{ (items[t.kind] || []).length }} 个文件
            <template v-if="(assetSelection[t.kind] || []).length">
              · 已选 {{ (assetSelection[t.kind] || []).length }}
            </template>
          </span>
          <div class="toolbar-right">
            <el-input
              v-model="queries[t.kind]"
              size="small"
              placeholder="按文件名筛选"
              clearable
              class="filter-input"
            />
            <el-button size="small" @click="reload(t.kind)">刷新</el-button>
            <el-button
              size="small"
              type="warning"
              plain
              :disabled="!materialUploadBusy"
              @click="stopMaterialUploads"
            >
              停止上传
            </el-button>
            <el-button
              size="small"
              type="danger"
              plain
              :disabled="!(assetSelection[t.kind]?.length)"
              @click="batchRemove(t.kind as FileKind)"
            >
              批量删除
            </el-button>
            <el-tooltip
              v-if="!pageOpensLocalExplorer"
              content="通过局域网 / 域名访问时，无法在您电脑上打开服务器磁盘；点击复制项目内相对路径，可粘贴到已登录服务器桌面的资源管理器。"
              placement="top"
            >
              <el-button size="small" type="primary" plain @click="openFolderOf(t.kind as FileKind)">
                复制目录路径
              </el-button>
            </el-tooltip>
            <el-button
              v-else
              size="small"
              type="primary"
              plain
              @click="openFolderOf(t.kind as FileKind)"
            >
              打开所在文件夹
            </el-button>
          </div>
        </div>

        <el-table
          :ref="(el: unknown) => setAssetTableRef(t.kind, el)"
          :data="filteredItems(t.kind)"
          :row-key="assetRowKey"
          border
          stripe
          class="asset-table"
          row-class-name="asset-row"
          :empty-text="loading[t.kind] ? '加载中…' : '空，没有文件'"
          @selection-change="(rows: FileItem[]) => onAssetSelectionChange(t.kind as FileKind, rows)"
        >
          <el-table-column type="selection" width="46" />
          <el-table-column v-if="t.kind === 'stickers'" label="预览" width="78">
            <template #default="{ row }">
              <img
                :src="previewSrc(t.kind as FileKind, (row as FileItem).name)"
                class="thumb"
                draggable="false"
                @error="onThumbError"
              />
            </template>
          </el-table-column>
          <el-table-column v-if="t.kind === 'videos'" label="位置" width="92">
            <template #default="{ row }">
              <el-tag
                v-if="(row as FileItem).storage === 'archived'"
                type="warning"
                effect="plain"
                size="small"
              >
                已归档
              </el-tag>
              <el-tag
                v-else-if="(row as FileItem).storage === 'missing'"
                type="danger"
                effect="plain"
                size="small"
              >
                缺失
              </el-tag>
              <el-tag v-else type="success" effect="plain" size="small">待处理</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="文件名" min-width="220">
            <template #default="{ row }">
              <span class="row-name">{{ (row as FileItem).name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="大小" width="100">
            <template #default="{ row }">{{ humanSize((row as FileItem).size) }}</template>
          </el-table-column>
          <el-table-column label="修改时间" width="170">
            <template #default="{ row }">{{ humanTime((row as FileItem).modified_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" :width="t.kind === 'videos' ? 340 : 220" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="t.kind === 'videos'"
                link
                type="primary"
                :disabled="(row as FileItem).storage === 'missing'"
                @click="addAsTask((row as FileItem).name)"
              >
                作为任务
              </el-button>
              <el-button
                v-if="t.kind === 'videos' && (row as FileItem).storage === 'archived'"
                link
                type="success"
                @click="restoreArchivedVideo((row as FileItem).name)"
              >
                还原
              </el-button>
              <el-button
                link
                type="info"
                @click="preview(t.kind as FileKind, (row as FileItem).name, (row as FileItem).storage)"
              >
                预览
              </el-button>
              <el-button
                link
                :disabled="t.kind === 'videos' && (row as FileItem).storage === 'missing'"
                @click="openInExplorer(t.kind as FileKind, (row as FileItem).name, (row as FileItem).storage)"
              >
                {{ pageOpensLocalExplorer ? '打开' : '复制路径' }}
              </el-button>
              <el-button
                link
                type="danger"
                @click="removeRow(t.kind as FileKind, row as FileItem)"
              >
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog
      v-model="previewDlg"
      :title="`预览 · ${previewName}`"
      width="min(720px, 96vw)"
      destroy-on-close
      class="asset-preview-dlg"
    >
      <div class="asset-preview-body">
        <video
          v-if="previewIsVideo"
          :src="previewSrcStr"
          controls
          autoplay
          playsinline
          class="asset-preview-video"
        />
        <img
          v-else-if="previewIsImage"
          :src="previewSrcStr"
          class="asset-preview-img"
          draggable="false"
        />
        <pre v-else-if="previewIsText" class="asset-preview-text">{{ previewText }}</pre>
        <div v-else class="muted">暂不支持此格式预览</div>
      </div>
      <template #footer>
        <el-button @click="previewDlg = false">关闭</el-button>
        <a class="dl-btn" :href="previewDownloadUrl" download>下载到本地</a>
      </template>
    </el-dialog>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import * as api from '@/api/index'
import type { FileItem, FileKind } from '@/api/types'
import { browserHostIsLoopback } from '@/utils/publicApiBase'
import { copyTextToClipboard } from '@/utils/clipboardText'
import { workspaceSlugRef } from '@/utils/workspace'

type UploadKind = 'videos' | 'stickers' | 'subtitles'
/** Element Plus 注入的 uid，用于多文件并行时的分文件进度汇总 */
type UploadReq = {
  file: File & { uid?: number }
  onProgress?: (e: { percent: number }) => void
}

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'imported', names: string[]): void
}>()

const visible = computed<boolean>({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const tabs: {
  kind: FileKind
  label: string
  canUpload: boolean
  accept: string
  hint: string
}[] = [
  {
    kind: 'videos',
    label: '视频',
    canUpload: true,
    accept: '.mp4,.mov,.mkv,.avi,.webm,.m4v',
    hint: '单文件≤800MB；单连接 raw 直传；多选并行。mp4 / mov 等 → inputs/videos',
  },
  {
    kind: 'stickers',
    label: '贴片',
    canUpload: true,
    accept: '.png,.jpg,.jpeg,.gif,.webp,.apng',
    hint: '单文件≤800MB；多选每批≤20 个自动连传；透明 PNG / GIF / WebP 等 → inputs/stickers',
  },
  {
    kind: 'subtitles',
    label: '字幕',
    canUpload: true,
    accept: '.srt',
    hint: '单文件≤800MB；多选每批≤20 个；与同名视频自动配对 → inputs/subtitles',
  },
  {
    kind: 'outputs',
    label: '成片',
    canUpload: false,
    accept: '',
    hint: '',
  },
  {
    kind: 'videos-done',
    label: '已归档',
    canUpload: false,
    accept: '',
    hint: '',
  },
]

/** 非回环（如用服务器 IP 打开页面）时不在此机调起资源管理器，改为复制相对路径。 */
const pageOpensLocalExplorer = browserHostIsLoopback()

const KIND_TO_SUB: Record<FileKind, string> = {
  videos: 'inputs/videos',
  stickers: 'inputs/stickers',
  subtitles: 'inputs/subtitles',
  outputs: 'outputs',
  'videos-done': 'inputs/videos/done',
}

const activeTab = ref<FileKind>('videos')
const items = reactive<Record<string, FileItem[]>>({})
const loading = reactive<Record<string, boolean>>({})
const queries = reactive<Record<string, string>>({})
const uploadProgress = reactive<Record<string, number | undefined>>({})
/** 视频并行上传：按 el-upload 的 file.uid 累计字节，避免多任务共用一个百分比来回跳 */
const videoProgressByUid = reactive<Record<number, { loaded: number; total: number }>>({})
let videoListReloadTimer: ReturnType<typeof setTimeout> | null = null

type BatchAssetKind = Extract<UploadKind, 'stickers' | 'subtitles'>
type AssetBatchSlot = {
  file: File & { uid?: number }
  resolve: (v: unknown) => void
  reject: (e: unknown) => void
  bumpEl: (pct: number) => void
}
const assetBatchPending: Record<BatchAssetKind, AssetBatchSlot[]> = {
  stickers: [],
  subtitles: [],
}
const assetBatchFlushTimers: Partial<Record<BatchAssetKind, ReturnType<typeof setTimeout>>> = {}
const ASSET_BATCH_DEBOUNCE_MS = 55
const stickerSubtitleListReloadTimers: Partial<
  Record<BatchAssetKind, ReturnType<typeof setTimeout>>
> = {}

/** 素材抽屉内上传会话：abort 后换新 Controller，供下一轮上传使用 */
const materialUploadAbort = ref<AbortController | null>(null)

function getMaterialUploadSignal(): AbortSignal {
  if (!materialUploadAbort.value || materialUploadAbort.value.signal.aborted) {
    materialUploadAbort.value = new AbortController()
  }
  return materialUploadAbort.value.signal
}

function abortMaterialUploadsAndDrain(opts?: { notify?: boolean }) {
  materialUploadAbort.value?.abort()
  materialUploadAbort.value = new AbortController()
  for (const kind of ['stickers', 'subtitles'] as const) {
    const t = assetBatchFlushTimers[kind]
    if (t) clearTimeout(t)
    assetBatchFlushTimers[kind] = undefined
    const pending = assetBatchPending[kind].splice(0)
    const err = new DOMException('上传已取消', 'AbortError')
    for (const s of pending) {
      try {
        s.bumpEl(0)
        s.reject(err)
      } catch {
        /* ignore */
      }
    }
  }
  for (const uid of Object.keys(videoProgressByUid)) {
    delete videoProgressByUid[Number(uid)]
  }
  uploadProgress['videos'] = undefined
  uploadProgress['stickers'] = undefined
  uploadProgress['subtitles'] = undefined
  if (videoListReloadTimer != null) {
    clearTimeout(videoListReloadTimer)
    videoListReloadTimer = null
  }
  if (opts?.notify) {
    ElMessage.info('已停止上传')
  }
  for (const kind of ['videos', 'stickers', 'subtitles'] as const) {
    const r = uploadRefs[kind] as { clearFiles?: () => void } | undefined
    try {
      r?.clearFiles?.()
    } catch {
      /* ignore */
    }
  }
}

function stopMaterialUploads() {
  abortMaterialUploadsAndDrain({ notify: true })
}

const materialUploadBusy = computed(() => {
  if (Object.keys(videoProgressByUid).length > 0) return true
  if (assetBatchPending.stickers.length > 0 || assetBatchPending.subtitles.length > 0) return true
  for (const k of ['videos', 'stickers', 'subtitles'] as const) {
    const p = uploadProgress[k]
    if (p != null && p < 100) return true
  }
  return false
})

function isUploadCanceled(e: unknown): boolean {
  if (e instanceof DOMException && e.name === 'AbortError') return true
  if (axios.isAxiosError(e) && e.code === 'ERR_CANCELED') return true
  return false
}

const uploadRefs: Record<string, unknown> = {}
/** 各 tab 表格多选 */
const assetSelection = reactive<Record<string, FileItem[]>>({})
const assetTableRefs: Record<string, { clearSelection?: () => void } | null> = {}

function setAssetTableRef(kind: string, el: unknown) {
  assetTableRefs[kind] = (el as { clearSelection?: () => void }) ?? null
}

function assetRowKey(row: FileItem) {
  return `${row.name}\0${row.storage ?? ''}`
}

function onAssetSelectionChange(kind: FileKind, rows: FileItem[]) {
  assetSelection[kind] = rows
}

function setUploadRef(kind: string, el: unknown) {
  if (el) uploadRefs[kind] = el
}

function filteredItems(kind: string): FileItem[] {
  const list = items[kind] || []
  const q = (queries[kind] || '').trim().toLowerCase()
  if (!q) return list
  return list.filter((f) => f.name.toLowerCase().includes(q))
}

async function reload(kind: FileKind) {
  loading[kind] = true
  try {
    let list: FileItem[] = []
    switch (kind) {
      case 'videos':
        list = await api.listVideos()
        break
      case 'stickers':
        list = await api.listStickers()
        break
      case 'subtitles':
        list = await api.listSubtitles()
        break
      case 'outputs':
        list = await api.listOutputs()
        break
      case 'videos-done':
        list = await api.listVideosDone()
        break
    }
    items[kind] = list
  } catch {
    ElMessage.error(`读取 ${kind} 失败`)
  } finally {
    loading[kind] = false
  }
}

async function loadAllTabs() {
  for (const t of tabs) await reload(t.kind)
}

/** 抽屉关闭时清空，避免下次打开瞬间看到上一工作区列表；打开或 slug 变化时按当前 X-Workspace 拉取 */
function resetAssetListsUi() {
  for (const t of tabs) {
    items[t.kind] = []
    queries[t.kind] = ''
    assetSelection[t.kind] = []
    loading[t.kind] = false
  }
  for (const k of Object.keys(assetTableRefs)) {
    assetTableRefs[k]?.clearSelection?.()
  }
}

watch(
  () => [workspaceSlugRef.value, visible.value] as const,
  async ([, open]) => {
    if (!open) {
      abortMaterialUploadsAndDrain()
      resetAssetListsUi()
      return
    }
    await loadAllTabs()
  },
  { flush: 'post', immediate: true },
)

function formatUploadError(e: unknown): string {
  if (axios.isAxiosError(e)) {
    const raw = (e.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof raw === 'string') return raw
    if (Array.isArray(raw)) {
      return raw
        .map((it) => {
          if (typeof it === 'object' && it !== null && 'msg' in it) {
            return String((it as { msg: unknown }).msg)
          }
          return JSON.stringify(it)
        })
        .join('；')
    }
    const st = e.response?.status
    if (st) return `HTTP ${st}${e.message ? ` ${e.message}` : ''}`
    return e.message || '网络请求失败'
  }
  if (e instanceof Error && e.message.trim()) return e.message.trim()
  if (typeof e === 'string' && e.trim()) return e.trim()
  return '上传失败'
}

/** 与 formatUploadError 共用解析逻辑；打开文件夹失败时不应误报「上传失败」。 */
function formatOpenFolderError(e: unknown): string {
  const m = formatUploadError(e)
  return m === '上传失败' ? '无法打开文件夹' : m
}

function updateVideoAggregateProgress() {
  const parts = Object.values(videoProgressByUid)
  if (!parts.length) return
  let sumL = 0
  let sumT = 0
  for (const p of parts) {
    sumL += p.loaded
    sumT += p.total
  }
  if (sumT <= 0) return
  uploadProgress['videos'] = Math.max(1, Math.min(99, Math.round((sumL / sumT) * 100)))
}

function scheduleVideosListReload() {
  if (videoListReloadTimer != null) clearTimeout(videoListReloadTimer)
  videoListReloadTimer = setTimeout(async () => {
    videoListReloadTimer = null
    try {
      await reload('videos')
      await reload('videos-done')
    } catch {
      /* reload 内已提示 */
    }
  }, 250)
}

/** WebSocket `files_changed` 或外部触发：异步刷新素材列表（不阻塞上传 HTTP 收尾） */
async function reloadFileKinds(kinds: string[]) {
  const s = new Set(kinds.map((k) => k.trim().toLowerCase()).filter(Boolean))
  const jobs: Promise<void>[] = []
  if (s.has('videos') || s.has('videos-done')) {
    jobs.push(reload('videos'), reload('videos-done'))
  }
  if (s.has('stickers')) jobs.push(reload('stickers'))
  if (s.has('subtitles')) jobs.push(reload('subtitles'))
  if (s.has('outputs')) jobs.push(reload('outputs'))
  await Promise.all(jobs)
}

defineExpose({ reloadFileKinds })

function scheduleStickerSubtitleListReload(kind: BatchAssetKind) {
  const prev = stickerSubtitleListReloadTimers[kind]
  if (prev) clearTimeout(prev)
  stickerSubtitleListReloadTimers[kind] = setTimeout(async () => {
    stickerSubtitleListReloadTimers[kind] = undefined
    try {
      await reload(kind)
    } catch {
      /* reload 内已提示 */
    }
  }, 220)
}

function scheduleAssetBatchFlush(kind: BatchAssetKind) {
  const prev = assetBatchFlushTimers[kind]
  if (prev) clearTimeout(prev)
  assetBatchFlushTimers[kind] = setTimeout(() => {
    assetBatchFlushTimers[kind] = undefined
    void flushAssetBatch(kind)
  }, ASSET_BATCH_DEBOUNCE_MS)
}

async function flushAssetBatch(kind: BatchAssetKind) {
  const q = assetBatchPending[kind].splice(0, assetBatchPending[kind].length)
  if (!q.length) return
  const signal = getMaterialUploadSignal()
  const files = q.map((s) => s.file)
  uploadProgress[kind] = 1
  try {
    const data = await api.uploadAssets(kind, files, (loaded, total) => {
      const t = Math.max(total, 1)
      const pct = Math.round((loaded / t) * 100)
      uploadProgress[kind] = Math.max(1, Math.min(99, pct))
      for (const s of q) s.bumpEl(pct)
    }, signal)
    uploadProgress[kind] = 100
    setTimeout(() => {
      uploadProgress[kind] = undefined
    }, 600)
    const saved = data.saved || []
    for (const s of q) {
      const row = saved.find((it) => it.filename === s.file.name)
      s.resolve(row ?? { filename: s.file.name, size: s.file.size })
      s.bumpEl(100)
    }
    const n = q.length
    if (n > 1) {
      const label = kind === 'stickers' ? '贴片' : '字幕'
      ElMessage.success(`已批量上传 ${n} 个文件（${label}）`)
    } else {
      ElMessage.success(`${q[0]!.file.name} 已上传`)
    }
    scheduleStickerSubtitleListReload(kind)
  } catch (e: unknown) {
    uploadProgress[kind] = undefined
    const canceled = isUploadCanceled(e)
    for (const s of q) {
      try {
        if (canceled) s.bumpEl(0)
        s.reject(e)
      } catch {
        /* ignore */
      }
    }
    if (canceled) return
    const msg = formatUploadError(e)
    console.error('[素材批量上传]', kind, e)
    ElMessage.error(q.length > 1 ? `批量上传失败（${kind}）：${msg}` : `${q[0]!.file.name}：${msg}`)
  }
}

function enqueueStickerSubtitleUpload(kind: BatchAssetKind, opts: UploadReq): Promise<unknown> {
  return new Promise((resolve, reject) => {
    assetBatchPending[kind].push({
      file: opts.file as File & { uid?: number },
      resolve,
      reject,
      bumpEl: (pct) => opts.onProgress?.({ percent: pct }),
    })
    scheduleAssetBatchFlush(kind)
  })
}

async function doUpload(kind: UploadKind, opts: UploadReq) {
  if (kind === 'stickers' || kind === 'subtitles') {
    try {
      await enqueueStickerSubtitleUpload(kind, opts)
    } catch {
      /* flushAssetBatch 已提示 */
    }
    return
  }

  const file = opts.file
  const videoUid = typeof file.uid === 'number' ? file.uid : undefined

  const bumpElProgress = (pct: number) => {
    opts.onProgress?.({ percent: Math.min(100, Math.max(0, pct)) })
  }

  try {
    if (videoUid != null) {
      videoProgressByUid[videoUid] = { loaded: 0, total: Math.max(1, file.size) }
      updateVideoAggregateProgress()
    } else {
      uploadProgress[kind] = 1
    }

    const signal = getMaterialUploadSignal()
    await api.uploadVideoSmart(file, (loaded, total) => {
      const t = Math.max(total, 1)
      if (videoUid != null) {
        videoProgressByUid[videoUid] = { loaded: loaded, total: t }
        updateVideoAggregateProgress()
      } else {
        uploadProgress[kind] = Math.max(1, Math.round((loaded / t) * 100))
      }
      bumpElProgress(Math.round((loaded / t) * 100))
    }, signal)

    if (videoUid != null) {
      delete videoProgressByUid[videoUid]
      if (Object.keys(videoProgressByUid).length === 0) {
        uploadProgress[kind] = 100
        setTimeout(() => {
          uploadProgress[kind] = undefined
        }, 800)
      } else {
        updateVideoAggregateProgress()
      }
    } else {
      uploadProgress[kind] = 100
      setTimeout(() => {
        uploadProgress[kind] = undefined
      }, 800)
    }

    bumpElProgress(100)

    scheduleVideosListReload()
    ElMessage.success(`${file.name} 已上传`)
  } catch (e: unknown) {
    if (videoUid != null) {
      delete videoProgressByUid[videoUid]
      if (Object.keys(videoProgressByUid).length === 0) {
        uploadProgress[kind] = undefined
      } else {
        updateVideoAggregateProgress()
      }
    } else {
      uploadProgress[kind] = undefined
    }
    if (isUploadCanceled(e)) {
      bumpElProgress(0)
      return
    }
    console.error('[素材上传]', file.name, e)
    ElMessage.error(`${file.name}：${formatUploadError(e)}`)
  }
}

/** 视频标签页：归档素材实际在 inputs/videos/done，预览/删除需对应 API kind */
function resolveVideoFileKind(tabKind: FileKind, storage: FileItem['storage']): FileKind {
  if (tabKind === 'videos' && storage === 'archived') return 'videos-done'
  return tabKind
}

async function deleteAssetRow(kind: FileKind, row: FileItem): Promise<void> {
  const fk = resolveVideoFileKind(kind, row.storage)
  await api.deleteAsset(fk, row.name)
}

async function removeRow(kind: FileKind, row: FileItem) {
  try {
    await ElMessageBox.confirm(
      kind === 'videos' || kind === 'videos-done'
        ? `确定删除「${row.name}」？将删除磁盘上的素材（若仍存在），并同步移除任务表中引用该视频的所有任务。`
        : `确定删除 ${row.name}？删除后不可恢复。`,
      '请确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteAssetRow(kind, row)
    ElMessage.success('已删除')
    if (kind === 'videos' || kind === 'videos-done') {
      emit('imported', [row.name])
      await reload('videos')
      await reload('videos-done')
    } else {
      await reload(kind)
    }
    assetTableRefs[kind]?.clearSelection?.()
    assetSelection[kind] = []
  } catch (e: unknown) {
    const detail = axios.isAxiosError(e)
      ? (e.response?.data as { detail?: unknown } | undefined)?.detail
      : undefined
    ElMessage.error(typeof detail === 'string' ? detail : '删除失败')
  }
}

async function batchRemove(kind: FileKind) {
  const rows = assetSelection[kind] || []
  if (!rows.length) return
  const videoKind = kind === 'videos' || kind === 'videos-done'
  try {
    await ElMessageBox.confirm(
      videoKind
        ? `确定删除选中的 ${rows.length} 项？将删除磁盘上的素材（若仍存在），并同步从任务表移除引用对应视频的所有任务。`
        : `确定删除选中的 ${rows.length} 个文件？删除后不可恢复。`,
      '请确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  let ok = 0
  let fail = 0
  let lastErr = ''
  for (const row of rows) {
    try {
      await deleteAssetRow(kind, row)
      ok++
    } catch (e: unknown) {
      fail++
      const detail = axios.isAxiosError(e)
        ? (e.response?.data as { detail?: unknown } | undefined)?.detail
        : undefined
      if (typeof detail === 'string') lastErr = detail
    }
  }
  assetTableRefs[kind]?.clearSelection?.()
  assetSelection[kind] = []
  if (ok) {
    ElMessage.success(fail ? `已删除 ${ok} 项，${fail} 项失败` : `已删除 ${ok} 项`)
    if (videoKind) emit('imported', rows.map((r) => r.name))
    if (kind === 'videos' || kind === 'videos-done') {
      await reload('videos')
      await reload('videos-done')
    } else {
      await reload(kind)
    }
  } else {
    ElMessage.error(lastErr || '删除失败')
  }
}

async function addAsTask(name: string) {
  try {
    const r = await api.importVideos(false, [name])
    if (r.added > 0) {
      ElMessage.success(`已加入任务表（共 ${r.total} 条）`)
      emit('imported', [name])
    } else {
      ElMessage.info('该视频已在任务表中')
    }
  } catch {
    ElMessage.error('加入任务表失败')
  }
}

async function openInExplorer(kind: FileKind, name: string, storage?: FileItem['storage']) {
  const fk = resolveVideoFileKind(kind, storage)
  const rel = `${KIND_TO_SUB[fk]}/${name}`
  if (!pageOpensLocalExplorer) {
    const ok = await copyTextToClipboard(rel)
    if (ok) ElMessage.success(`已复制相对路径：${rel}`)
    else ElMessage.error('复制失败，请检查浏览器剪贴板权限')
    return
  }
  try {
    await api.openFolder(rel, true)
  } catch (e: unknown) {
    ElMessage.error(formatOpenFolderError(e))
  }
}

async function restoreArchivedVideo(name: string) {
  try {
    await api.restoreDoneVideo(name)
    ElMessage.success('已还原到 inputs/videos')
    await reload('videos')
    await reload('videos-done')
  } catch {
    ElMessage.error('还原失败')
  }
}

async function openFolderOf(kind: FileKind) {
  const dir = KIND_TO_SUB[kind]
  if (!pageOpensLocalExplorer) {
    const ok = await copyTextToClipboard(dir)
    if (ok) ElMessage.success(`已复制目录相对路径：${dir}`)
    else ElMessage.error('复制失败，请检查浏览器剪贴板权限')
    return
  }
  try {
    await api.openFolder(dir, false)
  } catch (e: unknown) {
    ElMessage.error(formatOpenFolderError(e))
  }
}

const previewDlg = ref(false)
const previewName = ref('')
const previewKind = ref<FileKind>('videos')
const previewText = ref('')

const previewIsVideo = computed(() => /\.(mp4|mov|mkv|avi|webm|m4v)$/i.test(previewName.value))
const previewIsImage = computed(() =>
  /\.(png|jpg|jpeg|gif|webp|apng|bmp|svg)$/i.test(previewName.value),
)
const previewIsText = computed(() => /\.(srt|txt|json|csv)$/i.test(previewName.value))
const previewSrcStr = computed(() =>
  previewName.value ? api.previewUrl(previewKind.value, previewName.value) : '',
)
const previewDownloadUrl = computed(() =>
  previewName.value ? api.fileUrl(previewKind.value, previewName.value) : '',
)

async function preview(kind: FileKind, name: string, storage?: FileItem['storage']) {
  if (kind === 'videos' && storage === 'missing') {
    ElMessage.warning('任务引用了该文件名，但磁盘上未找到源文件')
    return
  }
  const fk = resolveVideoFileKind(kind, storage)
  previewKind.value = fk
  previewName.value = name
  previewText.value = ''
  if (/\.(srt|txt|json|csv)$/i.test(name)) {
    try {
      const res = await fetch(api.previewUrl(fk, name))
      previewText.value = await res.text()
    } catch {
      previewText.value = '(读取失败)'
    }
  }
  previewDlg.value = true
}

function previewSrc(kind: FileKind, name: string): string {
  return api.previewUrl(kind, name)
}

function onThumbError(e: Event) {
  ;(e.target as HTMLImageElement).style.opacity = '0.2'
}

function humanSize(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

function humanTime(iso: string): string {
  if (!iso) return ''
  try {
    const d = new Date(iso)
    return d.toLocaleString('zh-CN', { hour12: false })
  } catch {
    return iso
  }
}
</script>

<style scoped>
.asset-drawer :deep(.el-drawer__header) {
  margin-bottom: 0;
  padding: 16px 20px 12px;
  border-bottom: 1px solid #e2e8f0;
}
.asset-drawer :deep(.el-drawer__body) {
  padding: 0 20px 20px;
}
.asset-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.asset-title {
  font-size: 17px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.01em;
}
.asset-sub {
  font-size: 12px;
  color: #64748b;
}

.asset-tabs {
  margin-top: 6px;
}
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.tab-badge :deep(.el-badge__content) {
  background: #e2e8f0;
  color: #475569;
  border: none;
  font-weight: 600;
  font-size: 11px;
}

.upload-zone {
  margin: 8px 0 14px;
}
.upload-zone :deep(.el-upload-dragger) {
  padding: 28px 12px;
  border-radius: 10px;
  border-style: dashed;
  background: #f8fafc;
}
.upload-ico {
  font-size: 36px;
  color: var(--el-color-primary);
  margin-bottom: 6px;
}
.upload-text {
  font-size: 13px;
  color: #475569;
}
.upload-text em {
  color: var(--el-color-primary);
  font-style: normal;
  font-weight: 600;
  margin: 0 2px;
}
.upload-hint {
  display: block;
  margin-top: 6px;
  font-size: 11px;
  color: #94a3b8;
}
.upload-progress {
  margin-top: 8px;
}

.asset-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 6px 0 10px;
}
.toolbar-right {
  display: flex;
  gap: 6px;
  align-items: center;
}
.filter-input {
  width: 180px;
}

.asset-table {
  border-radius: 8px;
  overflow: hidden;
}
.thumb {
  width: 56px;
  height: 56px;
  object-fit: contain;
  background:
    linear-gradient(45deg, #f1f5f9 25%, transparent 25%),
    linear-gradient(-45deg, #f1f5f9 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, #f1f5f9 75%),
    linear-gradient(-45deg, transparent 75%, #f1f5f9 75%);
  background-size: 12px 12px;
  background-position:
    0 0,
    0 6px,
    6px -6px,
    -6px 0;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
}
.row-name {
  font-size: 13px;
  word-break: break-all;
  color: #1e293b;
}
.muted {
  color: var(--el-text-color-secondary);
}
.tiny {
  font-size: 12px;
}

.asset-preview-dlg :deep(.el-dialog__body) {
  padding: 12px 16px 6px;
}
.asset-preview-body {
  background: #000;
  border-radius: 8px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 200px;
  max-height: 70vh;
}
.asset-preview-video {
  width: 100%;
  max-height: 70vh;
  display: block;
}
.asset-preview-img {
  max-width: 100%;
  max-height: 70vh;
  display: block;
  background: repeating-linear-gradient(
    45deg,
    #f8fafc,
    #f8fafc 10px,
    #f1f5f9 10px,
    #f1f5f9 20px
  );
}
.asset-preview-text {
  background: #fff;
  color: #0f172a;
  padding: 12px 14px;
  border-radius: 8px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  width: 100%;
  max-height: 60vh;
  overflow: auto;
  white-space: pre-wrap;
  margin: 0;
}
.dl-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  text-decoration: none;
  margin-left: 12px;
  height: 32px;
  padding: 0 16px;
  border-radius: 6px;
  color: #fff;
  background: var(--el-color-primary);
  font-size: 13px;
  font-weight: 500;
}
.dl-btn:hover {
  background: var(--el-color-primary-light-3);
}
</style>
