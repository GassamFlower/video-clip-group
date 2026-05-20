<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head-text">
        <h1 class="page-title">任务</h1>
        <p class="page-lead">导入视频、逐条或批量做识别与成片；右侧可查看进度与日志。需要改默认习惯请打开「设置」。</p>
      </div>
      <RouterLink class="settings-pill" to="/settings">
        <el-icon><Setting /></el-icon>
        设置与说明
      </RouterLink>
    </header>

    <el-alert type="info" :closable="false" show-icon class="tip-banner">
      <template #title>常用顺序</template>
      先把视频放进项目的 <code>inputs/videos</code>，再点<strong>扫描并导入</strong>（或<strong>组合生成</strong>做「视频 × 贴片」笛卡尔积）→ 勾选多行可<strong>批量 ASR / 批量渲染</strong>；单条用行内按钮即可。
    </el-alert>

    <el-alert
      v-if="!pageOpensLocalExplorer"
      type="warning"
      :closable="false"
      show-icon
      class="tip-banner tip-remote"
    >
      <template #title>局域网或远程打开本页</template>
      无法在您电脑上调起<strong>服务端</strong>的资源管理器。查看成片请用<strong>预览</strong>或素材管理里的下载；需要进文件夹时，点操作列的<strong>复制路径</strong>（复制的是项目内相对路径），在已登录服务器桌面的资源管理器地址栏粘贴即可定位。
    </el-alert>

    <el-row :gutter="18">
      <el-col :xs="24" :lg="16">
        <el-card shadow="never" class="vcg-surface-card main-card">
          <div class="toolbar">
            <div class="toolbar-left">
              <el-tag v-if="wsOk === true" type="success" effect="light" round class="conn-tag">
                <span class="conn-dot ok" />
                实时日志已连接
              </el-tag>
              <el-tag v-else-if="wsOk === false" type="warning" effect="light" round class="conn-tag">
                <span class="conn-dot warn" />
                正在重新连接…
              </el-tag>
              <el-tag v-else type="info" effect="light" round class="conn-tag">
                <span class="conn-dot" />
                正在连接…
              </el-tag>
              <span v-if="lastLoadedText" class="muted tiny">{{ lastLoadedText }}</span>
              <el-tag
                v-if="selection.length"
                type="primary"
                effect="light"
                round
                class="sel-tag"
                closable
                @close="clearTableSelection"
              >
                已选 {{ selection.length }} 行 · 自动刷新已暂停
              </el-tag>
            </div>
            <div class="toolbar-actions">
              <el-button @click="load">刷新列表</el-button>
              <el-button type="primary" @click="doImport">
                <el-icon class="btn-ico"><FolderOpened /></el-icon>
                扫描并导入视频
              </el-button>
              <el-button
                type="warning"
                plain
                :loading="retryFailedRunning"
                :disabled="retryFailedRunning"
                @click="retryFailedTasks"
              >
                仅重试失败
              </el-button>
              <el-button plain @click="assetOpen = true">
                <el-icon class="btn-ico"><Files /></el-icon>
                素材管理
              </el-button>
              <el-button type="primary" plain @click="comboOpen = true">
                <el-icon class="btn-ico"><Grid /></el-icon>
                组合生成（视频×贴片）
              </el-button>
              <el-dropdown trigger="click" :disabled="!presets.length" @command="onApplyPreset">
                <el-button :disabled="!selection.length || !presets.length" plain type="primary">
                  对选中套用预设
                  <el-icon class="el-icon--right"><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-for="p in presets" :key="p.id" :command="p.id">
                      {{ p.name }}
                      <span class="preset-kind">{{ presetKindLabel(p.kind) }}</span>
                    </el-dropdown-item>
                    <el-dropdown-item v-if="!presets.length" disabled>暂无预设，请到「设置 → 预设管理」新建</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <el-tooltip
                placement="bottom"
                content="与行内「ASR」相同：每条在子进程里识别，总耗时约为各条相加；首段字幕出来前日志里可能出现「估算·等待首段」属正常现象。"
              >
                <span class="toolbar-btn-wrap">
                  <el-button type="warning" plain :disabled="!selection.length" @click="doBatchAsr">批量 ASR</el-button>
                </span>
              </el-tooltip>
              <el-tooltip
                :disabled="canBatchDelete"
                content="请至少保留一条任务：取消部分勾选后再批量删除，或先新增任务。"
                placement="bottom"
              >
                <span class="toolbar-btn-wrap">
                  <el-button type="danger" plain :disabled="!canBatchDelete" @click="doBatchDelete">
                    批量删除
                  </el-button>
                </span>
              </el-tooltip>
              <el-button
                type="primary"
                plain
                :disabled="!selection.length"
                :loading="batchDownloadZipLoading"
                @click="doBatchDownloadOutputs"
              >
                批量下载成片
              </el-button>
              <el-popover placement="bottom-end" :width="280" trigger="click">
                <template #reference>
                  <el-button type="success" plain :disabled="!tasks.length">
                    批量渲染
                    <el-icon class="el-icon--right"><ArrowDown /></el-icon>
                  </el-button>
                </template>
                <div class="render-popover">
                  <div class="render-row">
                    <span class="render-label">范围</span>
                    <span class="render-value">
                      {{ selection.length ? `选中 ${selection.length} 条` : `全部 ${tasks.length} 条` }}
                    </span>
                  </div>
                  <div class="render-row render-row--stack">
                    <span class="render-label">处理模式</span>
                    <el-radio-group v-model="renderTargetMode" size="small" class="render-mode-group">
                      <el-radio-button label="all">全部命中</el-radio-button>
                      <el-radio-button label="unfinished">仅未完成</el-radio-button>
                      <el-radio-button label="failed">仅失败重试</el-radio-button>
                    </el-radio-group>
                  </div>
                  <div class="render-row">
                    <span class="render-label">将提交</span>
                    <span class="render-value">{{ renderEligibleRows.length }} 条</span>
                  </div>
                  <div class="render-row">
                    <span class="render-label">并发数</span>
                    <el-input-number
                      v-model="renderWorkers"
                      :min="1"
                      :max="cpuCount || 16"
                      size="small"
                      controls-position="right"
                      class="render-input"
                    />
                  </div>
                  <div class="render-row">
                    <span class="render-label">渲染后</span>
                    <el-switch
                      v-model="archiveAfterRender"
                      active-text="把成功源视频归档"
                    />
                  </div>
                  <div class="render-hint">
                    本机 CPU {{ cpuCount || '?' }} 核，建议 {{ suggestedWorkers || 1 }}。
                    勾选「归档」会把<strong>所有命中任务都成功</strong>的源视频移到 <code>inputs/videos/done/</code>。
                  </div>
                  <div class="render-actions">
                    <el-button type="success" size="default" :disabled="!renderEligibleRows.length" @click="doBatchRender">
                      开始批量渲染
                    </el-button>
                  </div>
                </div>
              </el-popover>
            </div>
          </div>
          <div class="table-filters">
            <el-input
              v-model="keyword"
              clearable
              class="filter-keyword"
              placeholder="搜索：视频名 / 输出名"
            />
            <el-select v-model="statusFilter" class="filter-status">
              <el-option label="全部状态" value="all" />
              <el-option label="进行中" value="running" />
              <el-option label="失败" value="failed" />
              <el-option label="已完成" value="completed" />
              <el-option label="待处理/排队" value="pending" />
            </el-select>
            <el-tag type="info" effect="light" round>显示 {{ visibleTasks.length }} / {{ tasks.length }}</el-tag>
          </div>
          <el-table
            ref="tableRef"
            :data="visibleTasks"
            border
            stripe
            class="task-table"
            :height="tableHeight"
            row-key="id"
            row-class-name="task-row"
            @selection-change="(r: TaskResponse[]) => (selection = r)"
          >
            <el-table-column type="selection" width="46" reserve-selection />
            <el-table-column prop="id" label="#" width="52" />
            <el-table-column label="视频" min-width="150">
              <template #default="{ row }">{{ (row as TaskResponse).config.video_name }}</template>
            </el-table-column>
            <el-table-column label="输出成片" min-width="140">
              <template #default="{ row }">
                <span class="cell-out">{{ (row as TaskResponse).config.output_name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="字幕" width="108">
              <template #default="{ row }">
                <el-tag :type="subtitleTagType((row as TaskResponse).config.subtitle_mode)" size="small" effect="plain">
                  {{ subtitleModeLabel((row as TaskResponse).config.subtitle_mode) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="状态" min-width="170">
              <template #default="{ row }">
                <div class="status-cell">
                  <el-tag
                    :type="statusOf(row as TaskResponse).tagType"
                    size="small"
                    effect="light"
                    class="status-tag"
                  >
                    <span class="status-dot" :class="statusOf(row as TaskResponse).dotClass" />
                    {{ statusOf(row as TaskResponse).label }}
                  </el-tag>
                  <el-progress
                    v-if="statusOf(row as TaskResponse).showBar"
                    :percentage="statusOf(row as TaskResponse).percent"
                    :stroke-width="6"
                    :show-text="false"
                    :status="statusOf(row as TaskResponse).barStatus"
                    class="status-bar"
                  />
                  <el-tooltip
                    v-if="statusOf(row as TaskResponse).message && statusOf(row as TaskResponse).key === 'failed'"
                    :content="statusOf(row as TaskResponse).message"
                    placement="top"
                  >
                    <span class="status-msg fail">{{ truncateMsg(statusOf(row as TaskResponse).message) }}</span>
                  </el-tooltip>
                  <span
                    v-else-if="statusOf(row as TaskResponse).message"
                    class="status-msg"
                  >{{ truncateMsg(statusOf(row as TaskResponse).message) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="识别模型" width="100">
              <template #default="{ row }">{{ (row as TaskResponse).config.asr_model }}</template>
            </el-table-column>
            <el-table-column label="操作" width="468" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
                <el-dropdown trigger="click" @command="(c: string) => onSubtitleMenuCommand(row as TaskResponse, c)">
                  <span class="subtitle-dd">
                    <el-button link type="primary">
                      字幕
                      <el-icon class="el-icon--right"><ArrowDown /></el-icon>
                    </el-button>
                  </span>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="edit">编辑字幕…</el-dropdown-item>
                      <el-dropdown-item command="download">下载字幕到本地</el-dropdown-item>
                      <el-dropdown-item command="sync" divided>同步到其他任务…</el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
                <el-button link type="warning" @click="runAsr(row)">ASR</el-button>
                <el-button link type="success" @click="runRender(row)">渲染</el-button>
                <el-button
                  v-if="canStopRunning(row as TaskResponse)"
                  link
                  type="danger"
                  @click="stopRunningTask(row as TaskResponse)"
                >
                  停止
                </el-button>
                <el-button
                  v-if="canPreview(row as TaskResponse)"
                  link
                  type="info"
                  @click="openPreview(row as TaskResponse)"
                >
                  预览
                </el-button>
                <el-button
                  v-if="canPreview(row as TaskResponse)"
                  link
                  @click="openInExplorer(row as TaskResponse)"
                >
                  {{ pageOpensLocalExplorer ? '打开' : '复制路径' }}
                </el-button>
                <el-button link type="danger" @click="remove(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="never" class="vcg-surface-card progress-card">
          <template #header>
            <span class="card-head">进度</span>
          </template>
          <div v-if="batch">
            <div class="batch-summary">
              已完成 <strong>{{ batch.completed }}</strong> / {{ batch.total }}，失败
              <strong class="fail-n">{{ batch.failed }}</strong>
              <el-button type="danger" plain size="small" class="batch-stop-btn" @click="cancelCurrentBatch">
                停止本批
              </el-button>
            </div>
            <el-progress :percentage="batchPct" :stroke-width="10" striped :status="batchPct >= 100 ? 'success' : undefined" />
            <div class="sub">{{ batch.current }}</div>
          </div>
          <el-empty v-else description="暂无批量任务" :image-size="72" />
        </el-card>
        <LogPanel class="mt" :lines="logs" @clear="logs = []" />
      </el-col>
    </el-row>

    <el-drawer v-model="drawer" class="task-edit-drawer" size="92%" destroy-on-close>
      <template #header>
        <div class="drawer-header-inner">
          <div class="drawer-header-titles">
            <span class="drawer-title-main">编辑任务</span>
            <span class="drawer-title-sub">左侧改参数，右侧 9:16 竖屏预览会跟着变</span>
          </div>
          <span v-if="editing" class="drawer-task-badge">#{{ editing.id }} · {{ editing.config.video_name }}</span>
        </div>
      </template>
      <div v-if="drawer && editing && previewDraft" class="drawer-body-wrap">
        <p class="drawer-hint">
          修改左侧后，右侧手机框内字幕与贴片会更新（贴片需已放在 <code>inputs/stickers</code>）。贴片可在预览里<strong>按住拖动</strong>，左侧会切换为「自定义」并写入 X/Y；字幕也可直接拖动，会同步写回「字幕位置 / 垂直边距 / Y偏移」。
        </p>
        <div class="drawer-layout">
          <div class="drawer-form">
            <TaskForm :key="drawerKey" ref="formRef" :model-value="previewDraft" @update:modelValue="onDraftUpdate" />
          </div>
          <div class="drawer-preview">
            <PhonePreview
              :config="previewDraft"
              @sticker-position="onStickerPosition"
              @subtitle-position="onSubtitlePosition"
            />
          </div>
        </div>
      </div>
      <template #footer>
        <div class="drawer-footer-inner">
          <el-button size="large" @click="drawer = false">取消</el-button>
          <el-button size="large" plain type="primary" @click="openSavePresetDialog">另存为预设…</el-button>
          <el-button type="primary" size="large" :loading="saving" @click="saveEdit">保存到任务表</el-button>
        </div>
      </template>
    </el-drawer>

    <SubtitleEditorDrawer v-model="subOpen" :filename="subFilename" @saved="load" />

    <el-dialog
      v-model="syncSubtitleOpen"
      title="同步字幕到其他任务"
      width="min(640px, 96vw)"
      destroy-on-close
      class="sync-subtitle-dlg"
      @closed="onSyncSubtitleDialogClosed"
    >
      <template v-if="syncSubtitleSource">
        <p class="sync-sub-hint">
          将 <strong>{{ syncSourceSrtName }}</strong>（视频：{{ syncSubtitleSource.config.video_name }}）的<strong>整份 SRT 内容</strong>写入下方勾选任务的同名字幕文件（<code>inputs/subtitles/</code>）。
        </p>
        <el-form label-width="120px" class="sync-sub-form">
          <el-form-item label="目标已存在时">
            <el-switch v-model="syncSubtitleOverwrite" active-text="覆盖" inactive-text="跳过" />
          </el-form-item>
        </el-form>
        <el-table
          :data="syncSubtitleCandidates"
          border
          max-height="360"
          row-key="id"
          @selection-change="(rows: TaskResponse[]) => (syncSubtitleSelection = rows)"
        >
          <el-table-column type="selection" width="46" />
          <el-table-column prop="id" label="#" width="52" />
          <el-table-column label="视频" min-width="160">
            <template #default="{ row }">{{ (row as TaskResponse).config.video_name }}</template>
          </el-table-column>
          <el-table-column label="将写入字幕文件" min-width="200">
            <template #default="{ row }">{{ videoBasenameToSrt((row as TaskResponse).config.video_name) }}</template>
          </el-table-column>
        </el-table>
      </template>
      <template #footer>
        <el-button @click="syncSubtitleOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="syncSubtitleSubmitting"
          :disabled="!syncSubtitleSelection.length"
          @click="submitSyncSubtitle"
        >
          同步到已选 {{ syncSubtitleSelection.length }} 条
        </el-button>
      </template>
    </el-dialog>

    <CombinationGenerator v-model="comboOpen" @created="onComboCreated" />

    <AssetManager ref="assetManagerRef" v-model="assetOpen" @imported="onComboCreated" />

    <el-dialog
      v-model="previewOpen"
      :title="`预览 · ${previewName}`"
      width="min(720px, 96vw)"
      destroy-on-close
      class="preview-dialog"
    >
      <div class="preview-body">
        <video
          v-if="previewName && previewUrlStr"
          :src="previewUrlStr"
          controls
          autoplay
          playsinline
          class="preview-video"
        />
      </div>
      <template #footer>
        <el-button @click="previewOpen = false">关闭</el-button>
        <a
          v-if="previewDownloadUrl"
          class="preview-download-btn el-button el-button--primary"
          :href="previewDownloadUrl"
          download
        >
          下载到本地
        </a>
      </template>
    </el-dialog>

    <el-dialog
      v-model="savePresetOpen"
      title="另存为预设"
      width="480px"
      destroy-on-close
      @open="onSavePresetOpen"
    >
      <el-form label-width="88px" size="default">
        <el-form-item label="预设名称">
          <el-input v-model="savePresetName" maxlength="40" show-word-limit placeholder="例如：抖音白字黄边" />
        </el-form-item>
        <el-form-item label="类型">
          <el-radio-group v-model="savePresetKind">
            <el-radio value="subtitle">字幕与样式（字体、ASR、颜色等）</el-radio>
            <el-radio value="sticker">贴片（当前所有图层）</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="savePresetOpen = false">取消</el-button>
        <el-button type="primary" :loading="savePresetSaving" @click="confirmSavePreset">保存到预设库</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, Files, FolderOpened, Grid, Setting } from '@element-plus/icons-vue'
import axios from 'axios'
import * as api from '@/api/index'
import type { PresetItem, SubtitleMode, TaskCreate, TaskResponse } from '@/api/types'
import { connectTaskWs } from '@/utils/websocket'
import { getWorkspaceSlug, workspaceSlugRef } from '@/utils/workspace'
import { browserHostIsLoopback } from '@/utils/publicApiBase'
import { copyTextToClipboard } from '@/utils/clipboardText'
import LogPanel from '@/components/LogPanel.vue'
import TaskForm from '@/components/TaskForm.vue'
import SubtitleEditorDrawer from '@/components/SubtitleEditorDrawer.vue'
import PhonePreview from '@/components/PhonePreview.vue'
import CombinationGenerator from '@/components/CombinationGenerator.vue'
import AssetManager from '@/components/AssetManager.vue'

/** 用 localhost 打开页面时可调起本机资源管理器；用服务器 IP/域名访问时改为复制相对路径。 */
const pageOpensLocalExplorer = browserHostIsLoopback()

const tasks = ref<TaskResponse[]>([])
const selection = ref<TaskResponse[]>([])
const logs = ref<string[]>([])
const drawer = ref(false)
const editing = ref<TaskResponse | null>(null)
const formRef = ref<InstanceType<typeof TaskForm> | null>(null)
const tableRef = ref<{ clearSelection: () => void } | null>(null)
const saving = ref(false)

const subOpen = ref(false)
const subFilename = ref('')
const presets = ref<PresetItem[]>([])
const wsOk = ref<boolean | null>(null)
const lastLoadedAt = ref<number | null>(null)

const comboOpen = ref(false)
const assetOpen = ref(false)
const assetManagerRef = ref<{ reloadFileKinds: (kinds: string[]) => Promise<void> } | null>(null)
const renderWorkers = ref<number>(1)
const archiveAfterRender = ref<boolean>(false)
const renderTargetMode = ref<'all' | 'unfinished' | 'failed'>('all')
const cpuCount = ref<number>(0)
const suggestedWorkers = ref<number>(1)
const keyword = ref('')
const statusFilter = ref<'all' | 'running' | 'failed' | 'completed' | 'pending'>('all')
const retryFailedRunning = ref(false)

const syncSubtitleOpen = ref(false)
const syncSubtitleSource = ref<TaskResponse | null>(null)
const syncSubtitleOverwrite = ref(true)
const syncSubtitleSelection = ref<TaskResponse[]>([])
const syncSubtitleSubmitting = ref(false)
const batchDownloadZipLoading = ref(false)

interface RowStatus {
  status: string
  progress: number
  message: string
  outputPath?: string
  updatedAt: number
}
const taskStatusMap = ref<Record<string, RowStatus>>({})

const previewOpen = ref(false)
const previewName = ref('')
const previewUrlStr = computed(() =>
  previewName.value ? api.previewUrl('outputs', previewName.value) : '',
)
const previewDownloadUrl = computed(() =>
  previewName.value ? api.fileUrl('outputs', previewName.value) : '',
)

/** 与表单同步，供 9:16 实时预览 */
const previewDraft = ref<TaskCreate | null>(null)
const drawerKey = ref(0)

const savePresetOpen = ref(false)
const savePresetName = ref('')
const savePresetKind = ref<'subtitle' | 'sticker'>('subtitle')
const savePresetSaving = ref(false)

const batch = ref<{ total: number; completed: number; failed: number; current: string } | null>(null)

const batchPct = computed(() => {
  if (!batch.value || !batch.value.total) return 0
  return Math.min(100, Math.round((100 * batch.value.completed) / batch.value.total))
})

/** 不可删光任务表（与后端一致）；未勾选或全选时禁用批量删除 */
const canBatchDelete = computed(() => {
  const n = selection.value.length
  const total = tasks.value.length
  if (n < 1 || total < 1) return false
  return n < total
})

const renderBaseRows = computed<TaskResponse[]>(() => (selection.value.length ? selection.value : tasks.value))
const renderEligibleRows = computed<TaskResponse[]>(() => {
  const mode = renderTargetMode.value
  if (mode === 'all') return renderBaseRows.value
  if (mode === 'unfinished') return renderBaseRows.value.filter((r) => statusOf(r).key !== 'completed')
  return renderBaseRows.value.filter((r) => statusOf(r).key === 'failed')
})

const tableHeight = computed(() => 'min(520px, calc(100vh - 320px))')
const visibleTasks = computed<TaskResponse[]>(() => {
  const kw = keyword.value.trim().toLowerCase()
  const sf = statusFilter.value
  return tasks.value.filter((row) => {
    if (kw) {
      const video = (row.config.video_name || '').toLowerCase()
      const output = (row.config.output_name || '').toLowerCase()
      if (!video.includes(kw) && !output.includes(kw)) return false
    }
    if (sf === 'all') return true
    const s = statusOf(row).key
    if (sf === 'running') return s === 'asr' || s === 'rendering' || s === 'queued'
    if (sf === 'pending') return s === 'pending' || s === 'queued'
    return s === sf
  })
})

const lastLoadedText = computed(() => {
  if (lastLoadedAt.value == null) return ''
  const d = new Date(lastLoadedAt.value)
  const t = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  return `上次刷新 ${t}`
})

let stopWs: (() => void) | null = null
let poll: ReturnType<typeof setInterval> | null = null

watch([keyword, statusFilter], () => {
  if (!selection.value.length) return
  // 筛选变化后避免“选中的是已隐藏行”造成误操作
  clearTableSelection()
})

function pushLog(line: string) {
  logs.value = [...logs.value, line].slice(-500)
}

function startTaskWebsocket() {
  stopWs?.()
  stopWs = connectTaskWs(
    (msg) => {
      if (msg.workspace && msg.workspace !== getWorkspaceSlug()) return
      if (msg.type === 'files_changed' && Array.isArray(msg.kinds) && msg.kinds.length) {
        void assetManagerRef.value?.reloadFileKinds(msg.kinds)
      }
      if (msg.type === 'log' && msg.message) {
        pushLog(msg.message)
      }
      if (msg.type === 'batch_progress') {
        batch.value = {
          total: msg.total ?? 0,
          completed: msg.completed ?? 0,
          failed: msg.failed ?? 0,
          current: msg.current_task ?? '',
        }
      }
        if (msg.type === 'task_progress' && msg.task_id) {
          const tid = String(msg.task_id)
          if (tid !== 'batch') {
            const status = String(msg.status || 'pending')
            const progress = Math.max(0, Math.min(100, Number(msg.progress ?? 0)))
            const message = String(msg.message ?? '')
            taskStatusMap.value = {
              ...taskStatusMap.value,
              [tid]: {
                status,
                progress,
                message,
                outputPath: status === 'completed' ? message : taskStatusMap.value[tid]?.outputPath,
                updatedAt: Date.now(),
              },
            }
          }
          // 与 type=log 已下发的长句去重：仅在有补充说明时写入（进度条仍更新表格）
          const tail = String(msg.message ?? '').trim()
          if (tail) {
            pushLog(`[${msg.task_id}] ${msg.status} ${msg.progress ?? 0}% ${tail}`)
          }
        }
    },
    {
      onConnectionChange(ok) {
        wsOk.value = ok
      },
    },
  )
}

watch(workspaceSlugRef, async () => {
  tableRef.value?.clearSelection()
  selection.value = []
  taskStatusMap.value = {}
  batch.value = null
  logs.value = []
  await load()
  startTaskWebsocket()
  try {
    await loadSystemHints()
  } catch {
    /* 系统信息失败不打扰 */
  }
})

function subtitleModeLabel(m: SubtitleMode | string): string {
  if (m === 'auto') return '自动'
  if (m === 'custom') return '仅人工'
  if (m === 'none') return '无字幕'
  return String(m)
}

function subtitleTagType(m: SubtitleMode | string): 'success' | 'info' | 'warning' {
  if (m === 'auto') return 'success'
  if (m === 'custom') return 'warning'
  return 'info'
}

function presetKindLabel(kind: string): string {
  if (kind === 'sticker') return '贴片'
  return '字幕'
}

async function load() {
  try {
    const list = await api.fetchTasks()
    tasks.value = list
    presets.value = await api.fetchPresets()
    lastLoadedAt.value = Date.now()
    // 用接口返回的运行态恢复列表（刷新页面后仍显示完成/失败/进度，无需等 WebSocket）
    const next: Record<string, RowStatus> = {}
    for (const row of list) {
      const st = row.status
      if (st && st !== 'pending') {
        const prog = row.progress ?? (st === 'completed' ? 100 : 0)
        const msg =
          row.detail ||
          row.error_message ||
          (st === 'completed' && row.output_path ? row.output_path : '') ||
          ''
        next[row.id] = {
          status: st,
          progress: prog,
          message: msg,
          outputPath: row.output_path ?? undefined,
          updatedAt: Date.now(),
        }
      }
    }
    taskStatusMap.value = next
  } catch {
    ElMessage.error('加载失败，请确认本机服务已启动')
  }
}

async function loadSystemHints() {
  try {
    const s = await api.fetchSystemStatus()
    cpuCount.value = s.cpu_count ?? 0
    suggestedWorkers.value = s.suggested_workers ?? 1
    if (renderWorkers.value <= 1 && suggestedWorkers.value > 1) {
      renderWorkers.value = suggestedWorkers.value
    }
  } catch {
    /* 系统信息失败不打扰用户 */
  }
}

async function onComboCreated() {
  await load()
}

function clearTableSelection() {
  tableRef.value?.clearSelection()
  selection.value = []
}

function cloneConfig(c: TaskCreate): TaskCreate {
  return JSON.parse(JSON.stringify(c)) as TaskCreate
}

function openEdit(row: TaskResponse) {
  editing.value = JSON.parse(JSON.stringify(row)) as TaskResponse
  previewDraft.value = cloneConfig(row.config)
  drawerKey.value += 1
  drawer.value = true
}

function onDraftUpdate(v: TaskCreate) {
  previewDraft.value = v
}

function onStickerPosition(payload: { index: number; x: string; y: string }) {
  formRef.value?.patchStickerLayer(payload.index, payload.x, payload.y)
}

function onSubtitlePosition(payload: { position: 'top' | 'center' | 'bottom'; margin_v: number; y_offset: number }) {
  formRef.value?.patchSubtitlePlacement(payload.position, payload.margin_v, payload.y_offset)
}

function videoBasenameToSrt(video: string): string {
  const v = (video || '').trim()
  if (!v) return ''
  const dot = v.lastIndexOf('.')
  return (dot > 0 ? v.slice(0, dot) : v) + '.srt'
}

const syncSourceSrtName = computed(() =>
  syncSubtitleSource.value ? videoBasenameToSrt(syncSubtitleSource.value.config.video_name) : '',
)

const syncSubtitleCandidates = computed(() => {
  const src = syncSubtitleSource.value
  if (!src) return []
  return tasks.value.filter((t) => t.id !== src.id)
})

function openSubtitle(row: TaskResponse) {
  subFilename.value = videoBasenameToSrt(row.config.video_name)
  if (!subFilename.value) {
    ElMessage.warning('无视频文件名')
    return
  }
  subOpen.value = true
}

function onSubtitleMenuCommand(row: TaskResponse, cmd: string) {
  if (cmd === 'edit') {
    openSubtitle(row)
  } else if (cmd === 'download') {
    void downloadSubtitleForRow(row)
  } else if (cmd === 'sync') {
    openSyncSubtitleDialog(row)
  }
}

async function downloadSubtitleForRow(row: TaskResponse) {
  const name = videoBasenameToSrt(row.config.video_name)
  if (!name) {
    ElMessage.warning('无视频文件名')
    return
  }
  try {
    await api.downloadFileWithWorkspace(
      `/files/download/subtitles/${encodeURIComponent(name)}`,
      name,
    )
    ElMessage.success(`已下载 ${name}`)
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '下载失败（可能没有字幕文件）')
  }
}

function openSyncSubtitleDialog(row: TaskResponse) {
  syncSubtitleSource.value = row
  syncSubtitleOverwrite.value = true
  syncSubtitleSelection.value = []
  syncSubtitleOpen.value = true
}

function onSyncSubtitleDialogClosed() {
  syncSubtitleSource.value = null
  syncSubtitleSelection.value = []
}

async function submitSyncSubtitle() {
  const src = syncSubtitleSource.value
  if (!src) return
  const sourceSrt = videoBasenameToSrt(src.config.video_name)
  if (!sourceSrt) return
  const targets = syncSubtitleSelection.value
    .map((r) => videoBasenameToSrt(r.config.video_name))
    .filter((n) => n && n !== sourceSrt)
  const uniq = [...new Set(targets)]
  if (!uniq.length) {
    ElMessage.warning('请选择至少一条其他任务')
    return
  }
  syncSubtitleSubmitting.value = true
  try {
    const r = await api.syncSubtitles({
      source: sourceSrt,
      targets: uniq,
      overwrite: syncSubtitleOverwrite.value,
    })
    const parts: string[] = [`已写入 ${r.written} 个文件`]
    if (r.skipped) parts.push(`跳过 ${r.skipped} 个（未覆盖已存在）`)
    ElMessage.success(parts.join('，'))
    syncSubtitleOpen.value = false
    await load()
    await assetManagerRef.value?.reloadFileKinds(['subtitles'])
  } catch (e: unknown) {
    ElMessage.error(formatHttpError(e, '同步失败'))
  } finally {
    syncSubtitleSubmitting.value = false
  }
}

async function doBatchDownloadOutputs() {
  const sel = selection.value
  if (!sel.length) {
    ElMessage.warning('请先勾选任务')
    return
  }
  const eligible = sel.filter((r) => {
    if (statusOf(r).key !== 'completed') return false
    const name = (r.config.output_name || '').trim()
    return Boolean(name)
  })
  if (!eligible.length) {
    ElMessage.warning('所选任务中没有「已完成」且填写了输出成片文件名的条目')
    return
  }
  if (eligible.length < sel.length) {
    try {
      await ElMessageBox.confirm(
        `已选 ${sel.length} 条，其中仅 ${eligible.length} 条可打包下载（已完成且有输出名）。是否只下载这 ${eligible.length} 条？`,
        '批量下载成片',
        { type: 'info', confirmButtonText: '下载', cancelButtonText: '取消' },
      )
    } catch {
      return
    }
  }
  const names = eligible.map((r) => r.config.output_name.trim())
  batchDownloadZipLoading.value = true
  try {
    ElMessage.info('正在打包，大文件请耐心等待…')
    const blob = await api.downloadOutputsZipBlob(names)
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')
    api.triggerBrowserDownload(blob, `videoclip_outputs_${stamp}.zip`)
    ElMessage.success('已开始下载')
    clearTableSelection()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '打包或下载失败')
  } finally {
    batchDownloadZipLoading.value = false
  }
}

function formatHttpError(e: unknown, fallback: string): string {
  if (!axios.isAxiosError(e)) return fallback
  const d = e.response?.data as { detail?: unknown } | undefined
  const det = d?.detail
  if (typeof det === 'string') return det
  if (Array.isArray(det)) {
    try {
      return det.map((x) => (typeof x === 'object' && x && 'msg' in x ? String((x as { msg: unknown }).msg) : String(x))).join('；')
    } catch {
      return fallback
    }
  }
  return fallback
}

async function onApplyPreset(presetId: string) {
  const pid = String(presetId ?? '').trim()
  const ids = selection.value.map((r) => String(r.id)).filter(Boolean)
  if (!pid || !ids.length) return
  try {
    const {
      updated,
      message,
      skipped_sticker_empty,
      skipped_subtitle_empty,
      subtitle_validation_errors,
    } = await api.applyPreset(pid, ids)
    const parts: string[] = []
    if (skipped_sticker_empty) parts.push(`贴片跳过 ${skipped_sticker_empty} 行`)
    if (skipped_subtitle_empty) parts.push(`字幕字段无效跳过 ${skipped_subtitle_empty} 行`)
    if (subtitle_validation_errors) parts.push(`字幕参数校验失败 ${subtitle_validation_errors} 行`)
    const tail = parts.length ? `（${parts.join('；')}）` : ''
    if (updated > 0) {
      ElMessage.success(`已更新 ${updated} 行${tail}`)
    } else if (message) {
      ElMessage.warning(message + (tail ? ` ${tail}` : ''))
    } else {
      ElMessage.warning('没有任务行被更新' + (tail ? ` ${tail}` : ''))
    }
    await load()
  } catch (e) {
    ElMessage.error(formatHttpError(e, '应用预设失败'))
  }
}

async function saveEdit() {
  if (!editing.value || !formRef.value || !previewDraft.value) return
  saving.value = true
  try {
    const payload = formRef.value.getModel()
    await api.updateTask(editing.value.id, payload)
    ElMessage.success('已保存')
    drawer.value = false
    await load()
  } catch {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

function buildSubtitlePresetData(cfg: TaskCreate): Record<string, unknown> {
  return {
    subtitle_mode: cfg.subtitle_mode,
    manual_subtitle_priority: cfg.manual_subtitle_priority,
    force_asr: cfg.force_asr,
    save_asr_to_inputs: cfg.save_asr_to_inputs,
    align_script_asr: cfg.align_script_asr,
    asr_model: cfg.asr_model,
    asr_language: cfg.asr_language,
    subtitle_rhythm: cfg.subtitle_rhythm,
    subtitle_max_chars: cfg.subtitle_max_chars,
    subtitle_min_duration: cfg.subtitle_min_duration,
    font_name: cfg.font_name,
    font_size: cfg.font_size,
    primary_color: cfg.primary_color,
    outline_color: cfg.outline_color,
    subtitle_position: cfg.subtitle_position,
    subtitle_margin_v: cfg.subtitle_margin_v,
    subtitle_y_offset: cfg.subtitle_y_offset,
    script_text: cfg.script_text,
    sticker_avoid_subtitle: cfg.sticker_avoid_subtitle,
    sticker_avoid_padding: cfg.sticker_avoid_padding,
  }
}

function onSavePresetOpen() {
  const base = editing.value?.config.video_name?.replace(/\.[^.]+$/, '') || '预设'
  savePresetName.value = `${base}-${new Date().toLocaleTimeString('zh-CN', { hour12: false })}`.slice(0, 40)
}

function openSavePresetDialog() {
  if (!formRef.value || !previewDraft.value) {
    ElMessage.warning('请先打开编辑抽屉')
    return
  }
  savePresetKind.value = 'subtitle'
  onSavePresetOpen()
  savePresetOpen.value = true
}

async function confirmSavePreset() {
  const name = savePresetName.value.trim()
  if (!name) {
    ElMessage.warning('请填写预设名称')
    return
  }
  if (!formRef.value) return
  const cfg = formRef.value.getModel()
  savePresetSaving.value = true
  try {
    if (savePresetKind.value === 'sticker') {
      const layers = cfg.sticker_layers?.filter((L) => (L.file || '').trim()) ?? []
      if (!layers.length) {
        ElMessage.warning('当前没有贴片图层，无法保存为贴片预设')
        return
      }
      await api.createPreset({ name, kind: 'sticker', data: { sticker_layers: layers } })
    } else {
      await api.createPreset({ name, kind: 'subtitle', data: buildSubtitlePresetData(cfg) })
    }
    ElMessage.success('已保存到「设置 → 预设管理」')
    savePresetOpen.value = false
    await load()
  } catch {
    ElMessage.error('保存预设失败')
  } finally {
    savePresetSaving.value = false
  }
}

async function remove(row: TaskResponse) {
  await ElMessageBox.confirm(`删除任务 ${row.id}（${row.config.video_name}）？`, '确认', { type: 'warning' })
  await api.deleteTask(row.id)
  await load()
}

async function runAsr(row: TaskResponse) {
  await api.asrTask(row.id)
  ElMessage.info('已提交 ASR，请观察右侧日志')
}

async function runRender(row: TaskResponse) {
  await api.renderTask(row.id)
  ElMessage.info('已提交渲染，请观察右侧日志')
}

function canStopRunning(row: TaskResponse): boolean {
  const k = statusOf(row).key
  return k === 'asr' || k === 'rendering' || k === 'queued'
}

async function stopRunningTask(row: TaskResponse) {
  try {
    const r = await api.stopTask(row.id)
    if (r.ok) ElMessage.success(r.message || '已请求停止')
    else ElMessage.warning(r.message || '当前无法停止（可能已结束）')
  } catch {
    ElMessage.error('停止请求失败')
  }
}

async function cancelCurrentBatch() {
  try {
    const r = await api.cancelBatchTasks()
    if (r.ok) ElMessage.success(r.message || '已请求中止，当前条完成后不再继续')
    else ElMessage.warning(r.message || '')
  } catch {
    ElMessage.error('中止请求失败')
  }
}

async function doImport() {
  const r = await api.importVideos(true)
  ElMessage.success(`新增 ${r.added} 条，共 ${r.total} 条`)
  await load()
}

async function doBatchAsr() {
  const ids = selection.value.map((x) => x.id)
  const r = await api.batchAsr(ids)
  const tail: string[] = []
  if (r.skipped_invalid) tail.push(`无效 ${r.skipped_invalid}`)
  if (r.skipped_duplicate) tail.push(`重复 ${r.skipped_duplicate}`)
  ElMessage.info(
    `已提交批量 ASR（${r.total} 条）` + (tail.length ? `，跳过：${tail.join('，')}` : ''),
  )
  clearTableSelection()
}

async function doBatchDelete() {
  const ids = selection.value.map((x) => x.id).filter(Boolean)
  if (!ids.length || !canBatchDelete.value) return
  try {
    await ElMessageBox.confirm(
      `确定删除选中的 ${ids.length} 条任务？此操作不可恢复（输出文件不会自动删除）。`,
      '批量删除',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const r = await api.batchDeleteTasks(ids)
    ElMessage.success(`已删除 ${r.deleted} 条，剩余 ${r.remaining} 条`)
    taskStatusMap.value = {}
    clearTableSelection()
    await load()
  } catch (e) {
    ElMessage.error(formatHttpError(e, '批量删除失败'))
  }
}

async function doBatchRender() {
  const ids = renderEligibleRows.value.map((x) => x.id)
  if (!ids.length) {
    ElMessage.warning(renderTargetMode.value === 'failed' ? '当前没有可重试的失败任务' : '当前没有可渲染任务')
    return
  }
  const r = await api.batchRender({
    ids,
    max_workers: renderWorkers.value,
    archive_videos: archiveAfterRender.value,
  })
  const tail: string[] = []
  if (r.skipped_invalid) tail.push(`无效 ${r.skipped_invalid}`)
  if (r.skipped_duplicate) tail.push(`重复 ${r.skipped_duplicate}`)
  ElMessage.info(
    `已提交批量渲染（${r.total} 条，并发 ${renderWorkers.value}${archiveAfterRender.value ? '，渲染后归档' : ''}）`
      + (tail.length ? `，跳过：${tail.join('，')}` : ''),
  )
  clearTableSelection()
}

function failedTaskIdsFromView(): string[] {
  return visibleTasks.value.filter((r) => statusOf(r).key === 'failed').map((r) => r.id)
}

async function retryFailedTasks() {
  if (retryFailedRunning.value) return
  const ids = failedTaskIdsFromView()
  if (!ids.length) {
    ElMessage.info('当前没有失败任务可重试')
    return
  }
  retryFailedRunning.value = true
  try {
    const r = await api.batchRender({
      ids,
      max_workers: renderWorkers.value,
      archive_videos: false,
    })
    ElMessage.success(`已提交失败重试 ${r.total} 条（并发 ${renderWorkers.value}）`)
    clearTableSelection()
  } catch (e) {
    ElMessage.error(formatHttpError(e, '重试失败任务提交失败'))
  } finally {
    retryFailedRunning.value = false
  }
}

interface StatusView {
  key: 'pending' | 'queued' | 'asr' | 'rendering' | 'completed' | 'failed' | 'skipped'
  label: string
  tagType: 'success' | 'info' | 'warning' | 'danger' | 'primary'
  dotClass: string
  showBar: boolean
  percent: number
  barStatus?: 'success' | 'exception'
  message: string
}

const STATUS_VIEW: Record<string, Omit<StatusView, 'percent' | 'message'>> = {
  pending: {
    key: 'pending',
    label: '等待提交',
    tagType: 'info',
    dotClass: 'dot-idle',
    showBar: false,
  },
  queued: {
    key: 'queued',
    label: '排队中',
    tagType: 'info',
    dotClass: 'dot-running',
    showBar: false,
  },
  asr: {
    key: 'asr',
    label: '识别中',
    tagType: 'warning',
    dotClass: 'dot-running',
    showBar: true,
  },
  rendering: {
    key: 'rendering',
    label: '渲染中',
    tagType: 'primary',
    dotClass: 'dot-running',
    showBar: true,
  },
  completed: {
    key: 'completed',
    label: '已完成',
    tagType: 'success',
    dotClass: 'dot-ok',
    showBar: false,
    barStatus: 'success',
  },
  failed: {
    key: 'failed',
    label: '失败',
    tagType: 'danger',
    dotClass: 'dot-fail',
    showBar: false,
    barStatus: 'exception',
  },
  skipped: {
    key: 'skipped',
    label: '跳过',
    tagType: 'info',
    dotClass: 'dot-idle',
    showBar: false,
  },
}

function statusOf(row: TaskResponse): StatusView {
  const s = taskStatusMap.value[row.id]
  const base = (s && STATUS_VIEW[s.status]) || STATUS_VIEW.pending
  return {
    ...base,
    percent: s?.progress ?? 0,
    message: s?.message ?? '',
  }
}

function canPreview(row: TaskResponse): boolean {
  // 有完成状态、或者磁盘上 outputs 目录里能找到（这里只信任 WS 状态以避免额外请求）
  const s = taskStatusMap.value[row.id]
  if (s && s.status === 'completed' && (row.config.output_name || s.outputPath)) {
    return true
  }
  return false
}

function truncateMsg(msg: string, max = 40): string {
  if (!msg) return ''
  return msg.length > max ? msg.slice(0, max) + '…' : msg
}

function openPreview(row: TaskResponse) {
  const name = row.config.output_name?.trim()
  if (!name) {
    ElMessage.warning('该任务没有输出文件名')
    return
  }
  previewName.value = name
  previewOpen.value = true
}

function formatOpenFolderError(e: unknown): string {
  if (axios.isAxiosError(e)) {
    const raw = (e.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof raw === 'string' && raw.trim()) return raw.trim()
  }
  if (e instanceof Error && e.message.trim()) return e.message.trim()
  return '无法打开文件夹（请确认服务在带桌面的 Windows 会话中运行）'
}

async function openInExplorer(row: TaskResponse) {
  const name = row.config.output_name?.trim()
  if (!name) {
    ElMessage.warning('该任务没有输出文件名')
    return
  }
  const rel = `outputs/${name}`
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

/** 用户正在交互（任意抽屉/弹窗打开，或已勾选了多行）时跳过轮询，避免选中态被刷掉。 */
function shouldSkipPolling(): boolean {
  if (
    drawer.value ||
    comboOpen.value ||
    subOpen.value ||
    assetOpen.value ||
    previewOpen.value ||
    savePresetOpen.value
  ) {
    return true
  }
  if (selection.value.length > 0) return true
  return false
}

function startPolling() {
  if (poll) clearInterval(poll)
  // WebSocket 已经在推送任务进度；列表本身只在「外部改了 CSV / 任务数变了」时才需要重拉。
  // 把节奏放慢到 30s，并跳过用户正在操作的时机。
  poll = setInterval(() => {
    if (document.visibilityState !== 'visible') return
    if (shouldSkipPolling()) return
    load()
  }, 30_000)
}

onMounted(async () => {
  await load()
  await loadSystemHints()
  startTaskWebsocket()
  startPolling()
  document.addEventListener('visibilitychange', onVisibility)
})

let visTimer: ReturnType<typeof setTimeout> | null = null
function onVisibility() {
  if (document.visibilityState !== 'visible') return
  if (visTimer) clearTimeout(visTimer)
  // 切回页面后等 1.5s，避开用户刚刚进入页面就开始勾选的时机
  visTimer = setTimeout(() => {
    if (!shouldSkipPolling()) load()
  }, 1500)
}

onBeforeUnmount(() => {
  stopWs?.()
  if (poll) clearInterval(poll)
  if (visTimer) clearTimeout(visTimer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<style scoped>
.page {
  max-width: 1400px;
  margin: 0 auto;
}

.page-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 18px;
}

.page-head-text {
  flex: 1;
  min-width: 200px;
}

.page-title {
  margin: 0 0 8px;
  font-size: 1.65rem;
  font-weight: 800;
  letter-spacing: -0.03em;
  color: var(--vcg-text, #0f172a);
}

.page-lead {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--vcg-text-muted, #64748b);
  max-width: 52rem;
}

.settings-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  color: var(--el-color-primary);
  background: rgba(37, 99, 235, 0.1);
  border: 1px solid rgba(37, 99, 235, 0.22);
  transition:
    background 0.15s ease,
    transform 0.12s ease;
}
.settings-pill:hover {
  background: rgba(37, 99, 235, 0.16);
  transform: translateY(-1px);
}

.tip-banner {
  margin-bottom: 16px;
  border-radius: var(--vcg-radius-md, 12px);
}
.tip-banner :deep(.el-alert__title) {
  font-size: 14px;
  font-weight: 700;
}

.main-card {
  margin-bottom: 8px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.toolbar-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.table-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 2px 0 12px;
}
.filter-keyword {
  width: min(360px, 100%);
}
.filter-status {
  width: 160px;
}

.conn-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.sel-tag {
  display: inline-flex;
  align-items: center;
  font-weight: 600;
  cursor: default;
}
.sel-tag :deep(.el-tag__close) {
  margin-left: 4px;
}

.conn-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--el-color-info);
  animation: pulse 1.4s ease-in-out infinite;
}
.conn-dot.ok {
  background: var(--el-color-success);
  animation: none;
}
.conn-dot.warn {
  background: var(--el-color-warning);
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.35;
  }
}

.btn-ico {
  margin-right: 4px;
  vertical-align: middle;
}

.toolbar-btn-wrap {
  display: inline-block;
}

.preset-kind {
  margin-left: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.render-popover {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 2px;
}
.render-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.render-row--stack {
  align-items: flex-start;
  flex-direction: column;
}
.render-label {
  font-size: 13px;
  color: var(--el-text-color-regular);
  font-weight: 500;
}
.render-mode-group {
  width: 100%;
}
.render-value {
  font-size: 13px;
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.render-input {
  width: 130px;
}
.render-hint {
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
  background: #f1f5f9;
  padding: 8px 10px;
  border-radius: 6px;
}
.render-hint code {
  font-size: 11px;
  padding: 1px 5px;
  background: #e2e8f0;
  border-radius: 4px;
  color: #0f172a;
}
.render-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 2px;
}

.task-table {
  border-radius: var(--vcg-radius-sm, 8px);
  overflow: hidden;
}

.task-table :deep(.task-row:hover > td) {
  background: rgba(37, 99, 235, 0.04) !important;
}

.cell-out {
  font-size: 13px;
  color: #334155;
  word-break: break-all;
}

.status-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.status-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  align-self: flex-start;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #94a3b8;
  flex-shrink: 0;
}
.status-dot.dot-running {
  background: var(--el-color-primary);
  animation: pulse 1.4s ease-in-out infinite;
}
.status-dot.dot-ok {
  background: var(--el-color-success);
}
.status-dot.dot-fail {
  background: var(--el-color-danger);
}
.status-dot.dot-idle {
  background: #cbd5e1;
}
.status-bar {
  margin-top: 0;
  width: 100%;
  max-width: 160px;
}
.status-msg {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  word-break: break-all;
  line-height: 1.35;
}
.status-msg.fail {
  color: var(--el-color-danger);
  cursor: help;
}

.preview-dialog :deep(.el-dialog__body) {
  padding: 12px 16px 4px;
}
.preview-body {
  background: #000;
  border-radius: 8px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 180px;
}
.preview-video {
  width: 100%;
  max-height: 70vh;
  display: block;
}
.preview-download-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  text-decoration: none;
  margin-left: 12px;
  height: 32px;
  padding: 0 16px;
  border-radius: 6px;
  color: #fff !important;
  background: var(--el-color-primary);
  border: 1px solid var(--el-color-primary);
}
.preview-download-btn:hover {
  background: var(--el-color-primary-light-3);
  border-color: var(--el-color-primary-light-3);
}

.card-head {
  font-weight: 700;
  font-size: 15px;
  color: var(--vcg-text, #0f172a);
}

.batch-summary {
  font-size: 14px;
  margin-bottom: 10px;
  color: var(--el-text-color-regular);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.batch-stop-btn {
  margin-left: auto;
}

.fail-n {
  color: var(--el-color-danger);
}

.progress-card .sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 8px;
  word-break: break-all;
  line-height: 1.45;
}

.muted {
  color: var(--el-text-color-secondary);
}
.tiny {
  font-size: 12px;
}

.mt {
  margin-top: 14px;
}

.progress-card :deep(.el-card__header) {
  padding: 12px 16px;
  border-bottom: 1px solid var(--vcg-border, #e2e8f0);
}

.progress-card :deep(.el-card__body) {
  padding: 16px;
}

.task-edit-drawer :deep(.el-drawer__header) {
  margin-bottom: 0;
  padding: 18px 22px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
}
.task-edit-drawer :deep(.el-drawer__body) {
  padding: 0 20px 20px;
  background: #f1f5f9;
}
.task-edit-drawer :deep(.el-drawer__footer) {
  padding: 0;
  border-top: 1px solid #e2e8f0;
  background: #fff;
}
.drawer-header-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding-right: 8px;
}
.drawer-header-titles {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.drawer-title-main {
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.02em;
}
.drawer-title-sub {
  font-size: 13px;
  color: #64748b;
  font-weight: 400;
}
.drawer-task-badge {
  font-size: 12px;
  color: #475569;
  background: #e2e8f0;
  padding: 6px 12px;
  border-radius: 999px;
  max-width: min(420px, 55vw);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.drawer-body-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.drawer-hint {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: #64748b;
  padding: 12px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.drawer-layout {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  align-items: stretch;
}
.drawer-form {
  flex: 1 1 380px;
  min-width: 300px;
  max-height: min(76vh, 880px);
  overflow: auto;
  padding: 4px 4px 12px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.06);
}
.drawer-preview {
  flex: 0 1 400px;
  min-width: 280px;
  max-width: min(440px, 100%);
  position: sticky;
  top: 0;
  align-self: flex-start;
  padding: 8px 8px 16px;
  background: linear-gradient(165deg, #ffffff 0%, #eef2f7 55%, #e8edf5 100%);
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 4px 18px rgba(15, 23, 42, 0.07);
}
.drawer-footer-inner {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  width: 100%;
  padding: 14px 22px;
}

.subtitle-dd {
  display: inline-flex;
  vertical-align: middle;
}
.subtitle-dd .el-button {
  margin-left: 0;
}
.sync-sub-hint {
  font-size: 13px;
  color: #475569;
  line-height: 1.55;
  margin: 0 0 12px;
}
.sync-sub-form {
  margin-bottom: 12px;
}
</style>
