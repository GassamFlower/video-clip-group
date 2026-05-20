<template>
  <el-dialog
    v-model="visible"
    title="批量组合生成（视频 × 贴片）"
    width="min(960px, 96vw)"
    :close-on-click-modal="false"
    destroy-on-close
    class="combo-dialog"
    @open="onOpen"
  >
    <el-alert type="info" :closable="false" show-icon class="combo-tip">
      <template #title>怎么用</template>
      把视频放到 <code>inputs/videos</code>，贴片放到 <code>inputs/stickers</code>，下面分别勾选要参与的视频和贴片。
      会按「每个视频 × 每个贴片」生成一条任务，输出文件名按下方模板拼接。已存在的相同组合会自动跳过。
      可开启「四角同时贴片」：可在四角重复同一张图，或改为从已选贴片中<strong>随机抽 4 张</strong>各占一角（后者每条任务只按视频计数）。
    </el-alert>

    <div class="combo-grid">
      <el-card shadow="never" class="combo-pane">
        <template #header>
          <div class="combo-pane-head">
            <strong>视频（{{ selectedVideos.length }} / {{ videos.length }}）</strong>
            <div class="head-actions">
              <el-button size="small" link @click="selectAll('video')">全选</el-button>
              <el-button size="small" link @click="invert('video')">反选</el-button>
              <el-button size="small" link @click="clearSel('video')">清空</el-button>
              <el-button size="small" link @click="reload">刷新</el-button>
            </div>
          </div>
        </template>
        <el-input
          v-model="videoQuery"
          size="small"
          placeholder="按文件名筛选"
          clearable
          class="combo-search"
        />
        <div class="combo-list">
          <el-checkbox-group v-model="selectedVideos">
            <div v-for="v in filteredVideos" :key="v.name" class="combo-row">
              <el-checkbox :value="v.name" :label="v.name">
                <span class="row-name">{{ v.name }}</span>
              </el-checkbox>
              <span class="row-meta">{{ humanSize(v.size) }}</span>
            </div>
            <el-empty
              v-if="!filteredVideos.length"
              :image-size="56"
              description="没有匹配的视频"
            />
          </el-checkbox-group>
        </div>
      </el-card>

      <el-card shadow="never" class="combo-pane">
        <template #header>
          <div class="combo-pane-head">
            <strong>贴片（{{ selectedStickers.length }} / {{ stickers.length }}）</strong>
            <div class="head-actions">
              <el-button size="small" link @click="selectAll('sticker')">全选</el-button>
              <el-button size="small" link @click="invert('sticker')">反选</el-button>
              <el-button size="small" link @click="clearSel('sticker')">清空</el-button>
              <el-button size="small" link @click="reload">刷新</el-button>
            </div>
          </div>
        </template>
        <el-input
          v-model="stickerQuery"
          size="small"
          placeholder="按文件名筛选"
          clearable
          class="combo-search"
        />
        <div class="combo-list">
          <el-checkbox-group v-model="selectedStickers">
            <div v-for="s in filteredStickers" :key="s.name" class="combo-row">
              <el-checkbox :value="s.name" :label="s.name">
                <span class="row-name">{{ s.name }}</span>
              </el-checkbox>
              <span class="row-meta">{{ humanSize(s.size) }}</span>
            </div>
            <el-empty
              v-if="!filteredStickers.length"
              :image-size="56"
              description="没有匹配的贴片"
            />
          </el-checkbox-group>
        </div>
      </el-card>
    </div>

    <el-form label-width="120px" size="default" class="combo-form">
      <el-form-item label="输出文件名模板">
        <el-input v-model="form.output_pattern" placeholder="{video}_{sticker}.mp4">
          <template #append>{{ exampleName }}</template>
        </el-input>
        <div class="hint">
          可用占位符：<code>{video}</code> 视频不含扩展名 ·
          <code>{sticker}</code> 贴片不含扩展名 ·
          <code>{ext}</code> 视频原扩展名（不含点）
          · 随机四角模式下 <code>{sticker}</code> 为四个主文件名以下划线连接
        </div>
      </el-form-item>
      <el-form-item label="四角贴片">
        <div class="four-corners-row">
          <el-switch
            v-model="form.sticker_four_corners"
            active-text="四角同时贴片（左上·右上·左下·右下各一层）"
            inactive-text="关闭（仅单角）"
          />
        </div>
        <div v-if="form.sticker_four_corners" class="four-corners-sub">
          <el-radio-group v-model="fourCornersFillMode" class="fc-mode-rg">
            <el-radio value="same">
              四角使用<strong>同一贴片</strong>（任务数 = 视频数 × 贴片数）
            </el-radio>
            <el-radio value="random">
              四角<strong>随机各一张</strong>（任务数 = 视频数；从已选贴片中抽 4 张，≥4 张时不重复，不足时有放回）
            </el-radio>
          </el-radio-group>
          <div class="hint four-corners-hint">
            <template v-if="!form.sticker_four_corners_random">
              每条任务对应「当前视频 × 当前贴片」；该贴片在四角各出现一次（缩放相同）。只选 1 张贴片也可。
            </template>
            <template v-else>
              每个视频生成一条任务，四角贴片每次提交时重新随机；输出名中 <code>{sticker}</code> 为本次四角主文件名拼接，便于区分。
            </template>
          </div>
        </div>
      </el-form-item>
      <el-form-item label="贴片角点">
        <el-radio-group v-model="form.sticker_preset" :disabled="form.sticker_four_corners">
          <el-radio value="top_left">左上</el-radio>
          <el-radio value="top_right">右上</el-radio>
          <el-radio value="bottom_left">左下</el-radio>
          <el-radio value="bottom_right">右下</el-radio>
          <el-radio value="center">居中</el-radio>
        </el-radio-group>
        <div v-if="form.sticker_four_corners" class="hint">
          开启四角贴片时由程序固定四角位置，此处单角选项不适用。
        </div>
      </el-form-item>
      <el-form-item label="缩放">
        <el-input-number
          v-model="form.sticker_scale"
          :min="0.05"
          :max="5"
          :step="0.05"
          :precision="2"
        />
        <span class="hint inline">视频原宽高基础上的缩放比例（与单任务编辑一致）</span>
      </el-form-item>
      <el-form-item label="字幕">
        <el-radio-group v-model="form.subtitle_mode">
          <el-radio value="none">不要字幕（最快，等同 video_batch）</el-radio>
          <el-radio value="auto">自动 ASR</el-radio>
          <el-radio value="custom">仅人工 SRT</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="重复组合">
        <el-switch v-model="form.skip_existing" active-text="跳过已存在的相同组合" />
      </el-form-item>
    </el-form>

    <el-alert
      :type="willCreate > 0 ? 'success' : 'warning'"
      :closable="false"
      show-icon
      class="combo-summary"
    >
      <template #title>
        将创建 <strong>{{ willCreate }}</strong> 条任务
        <template v-if="form.sticker_four_corners && form.sticker_four_corners_random">
          （{{ selectedVideos.length }} 个视频；每条约 4 张贴片随机）
        </template>
        <template v-else> ({{ selectedVideos.length }} 视频 × {{ selectedStickers.length }} 贴片) </template>
      </template>
    </el-alert>

    <template #footer>
      <div class="combo-footer">
        <el-button size="large" @click="visible = false">取消</el-button>
        <el-button
          type="primary"
          size="large"
          :loading="submitting"
          :disabled="willCreate === 0"
          @click="submit"
        >
          生成 {{ willCreate }} 条任务
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import * as api from '@/api/index'
import type { FileItem, GenerateCombinationsBody, SubtitleMode } from '@/api/types'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'created', summary: { added: number; skipped: number; total: number }): void
}>()

const visible = computed<boolean>({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const videos = ref<FileItem[]>([])
const stickers = ref<FileItem[]>([])
const selectedVideos = ref<string[]>([])
const selectedStickers = ref<string[]>([])
const videoQuery = ref('')
const stickerQuery = ref('')
const submitting = ref(false)

const form = ref<Required<GenerateCombinationsBody>>({
  video_names: null,
  sticker_names: null,
  scan_videos: false,
  scan_stickers: false,
  output_pattern: '{video}_{sticker}.mp4',
  sticker_preset: 'bottom_right',
  sticker_scale: 1.0,
  subtitle_mode: 'none' as SubtitleMode,
  skip_existing: true,
  sticker_four_corners: false,
  sticker_four_corners_random: false,
})

/** 四角贴片：同一图重复 / 随机四张（与 form.sticker_four_corners_random 同步） */
const fourCornersFillMode = computed<'same' | 'random'>({
  get: () => (form.value.sticker_four_corners_random ? 'random' : 'same'),
  set: (v) => {
    form.value.sticker_four_corners_random = v === 'random'
  },
})

const filteredVideos = computed(() => {
  const q = videoQuery.value.trim().toLowerCase()
  if (!q) return videos.value
  return videos.value.filter((v) => v.name.toLowerCase().includes(q))
})

const filteredStickers = computed(() => {
  const q = stickerQuery.value.trim().toLowerCase()
  if (!q) return stickers.value
  return stickers.value.filter((s) => s.name.toLowerCase().includes(q))
})

const willCreate = computed(() => {
  const v = selectedVideos.value.length
  const s = selectedStickers.value.length
  if (!v || !s) return 0
  if (form.value.sticker_four_corners && form.value.sticker_four_corners_random) return v
  return v * s
})

function quadPreviewFiles(): string[] {
  const sel = selectedStickers.value.length ? selectedStickers.value : [stickers.value[0]?.name || 'logo.png']
  if (sel.length >= 4) return sel.slice(0, 4)
  if (sel.length === 1) return [sel[0], sel[0], sel[0], sel[0]]
  if (sel.length === 2) return [sel[0], sel[1], sel[0], sel[1]]
  return [sel[0], sel[1], sel[2], sel[0]]
}

const exampleName = computed(() => {
  const v = selectedVideos.value[0] ?? videos.value[0]?.name ?? 'demo.mp4'
  const pat = form.value.output_pattern || '{video}_{sticker}.mp4'
  if (form.value.sticker_four_corners && form.value.sticker_four_corners_random) {
    const quad = quadPreviewFiles()
    const stickerCombined = quad.map((name) => basenameNoExt(name)).join('_')
    return formatPattern(pat, v, stickerCombined)
  }
  const s = selectedStickers.value[0] ?? stickers.value[0]?.name ?? 'logo.png'
  return formatPattern(pat, v, s)
})

function basenameNoExt(name: string): string {
  const d = name.lastIndexOf('.')
  return d > 0 ? name.slice(0, d) : name
}

function formatPattern(pattern: string, video: string, sticker: string): string {
  const dot = video.lastIndexOf('.')
  const v_base = dot > 0 ? video.slice(0, dot) : video
  const v_ext = dot > 0 ? video.slice(dot + 1) : 'mp4'
  const s_base = sticker.includes('_') && !sticker.includes('.') ? sticker : basenameNoExt(sticker)
  let name = pattern
    .replace(/\{video\}/g, v_base)
    .replace(/\{sticker\}/g, s_base)
    .replace(/\{ext\}/g, v_ext)
  if (!/\.[a-zA-Z0-9]{1,8}$/.test(name)) name += `.${v_ext || 'mp4'}`
  return name
}

function humanSize(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

async function reload() {
  try {
    const [vs, ss] = await Promise.all([api.listVideos(), api.listStickers()])
    videos.value = vs
    stickers.value = ss
  } catch {
    ElMessage.error('读取素材失败')
  }
}

function selectAll(kind: 'video' | 'sticker') {
  if (kind === 'video') selectedVideos.value = filteredVideos.value.map((x) => x.name)
  else selectedStickers.value = filteredStickers.value.map((x) => x.name)
}
function clearSel(kind: 'video' | 'sticker') {
  if (kind === 'video') selectedVideos.value = []
  else selectedStickers.value = []
}
function invert(kind: 'video' | 'sticker') {
  if (kind === 'video') {
    const all = filteredVideos.value.map((x) => x.name)
    const set = new Set(selectedVideos.value)
    selectedVideos.value = all.filter((n) => !set.has(n))
  } else {
    const all = filteredStickers.value.map((x) => x.name)
    const set = new Set(selectedStickers.value)
    selectedStickers.value = all.filter((n) => !set.has(n))
  }
}

watch(visible, (v) => {
  if (v) reload()
})

watch(
  () => form.value.sticker_four_corners,
  (on) => {
    if (!on) form.value.sticker_four_corners_random = false
  },
)

async function onOpen() {
  await reload()
  if (videos.value.length && selectedVideos.value.length === 0) {
    selectedVideos.value = videos.value.map((x) => x.name)
  }
  if (stickers.value.length && selectedStickers.value.length === 0) {
    selectedStickers.value = stickers.value.map((x) => x.name)
  }
}

async function submit() {
  if (!willCreate.value) return
  submitting.value = true
  try {
    const r = await api.generateCombinations({
      video_names: selectedVideos.value,
      sticker_names: selectedStickers.value,
      scan_videos: false,
      scan_stickers: false,
      output_pattern: form.value.output_pattern,
      sticker_preset: form.value.sticker_preset,
      sticker_scale: form.value.sticker_scale,
      subtitle_mode: form.value.subtitle_mode,
      skip_existing: form.value.skip_existing,
      sticker_four_corners: form.value.sticker_four_corners,
      sticker_four_corners_random: form.value.sticker_four_corners_random,
    })
    ElMessage.success(`已创建 ${r.added} 条，跳过 ${r.skipped} 条；任务表共 ${r.total} 条`)
    emit('created', { added: r.added, skipped: r.skipped, total: r.total })
    visible.value = false
  } catch {
    ElMessage.error('生成失败')
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.combo-dialog :deep(.el-dialog__body) {
  padding-top: 12px;
}

.combo-tip {
  margin-bottom: 14px;
  border-radius: 10px;
}

.combo-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-bottom: 16px;
}

@media (max-width: 760px) {
  .combo-grid {
    grid-template-columns: 1fr;
  }
}

.combo-pane {
  border-radius: 10px;
}
.combo-pane :deep(.el-card__header) {
  padding: 10px 14px;
}
.combo-pane :deep(.el-card__body) {
  padding: 12px 14px;
}

.combo-pane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.head-actions {
  display: flex;
  gap: 4px;
}

.combo-search {
  margin-bottom: 8px;
}

.combo-list {
  max-height: 280px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 4px 8px;
  background: #fafbfc;
}

.combo-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 4px 2px;
  border-bottom: 1px dashed #eef2f7;
}
.combo-row:last-child {
  border-bottom: none;
}
.row-name {
  font-size: 13px;
  word-break: break-all;
}
.row-meta {
  font-size: 11px;
  color: #94a3b8;
  margin-left: 6px;
  flex-shrink: 0;
}

.combo-form {
  margin-top: 6px;
}
.four-corners-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.four-corners-hint {
  margin-top: 8px;
}
.four-corners-sub {
  width: 100%;
}
.fc-mode-rg {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.fc-mode-rg :deep(.el-radio) {
  margin-right: 0;
  height: auto;
  white-space: normal;
  align-items: flex-start;
}
.hint {
  font-size: 12px;
  color: #64748b;
  line-height: 1.5;
  margin-top: 4px;
}
.hint.inline {
  display: inline;
  margin-left: 8px;
}
.hint code {
  font-size: 11px;
  padding: 1px 5px;
  background: #e2e8f0;
  border-radius: 4px;
  color: #0f172a;
  margin: 0 2px;
}

.combo-summary {
  margin-top: 10px;
  border-radius: 10px;
}

.combo-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
