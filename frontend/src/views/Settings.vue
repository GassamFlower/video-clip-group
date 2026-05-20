<template>
  <div class="settings-page">
    <header class="page-head">
      <h1 class="page-title">设置</h1>
      <p class="page-lead">按自己的习惯保存默认参数、管理预设，并查看本机环境是否正常。日常剪辑仍以「任务」页为主。</p>
      <RouterLink to="/" class="back-pill">
        <el-icon><ArrowLeft /></el-icon>
        返回任务
      </RouterLink>
    </header>

    <el-tabs v-model="activeTab" type="border-card" class="settings-tabs">
      <el-tab-pane label="使用说明" name="guide" lazy>
        <el-card shadow="never" class="panel">
          <SettingsGuide />
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="新建任务默认值" name="defaults" lazy>
        <el-card shadow="never" class="panel">
          <UserDefaultsPanel />
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="预设管理" name="presets" lazy>
        <el-card shadow="never" class="panel">
          <PresetManager />
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="ASR 术语纠错" name="lexicon" lazy>
        <el-card shadow="never" class="panel">
          <AsrLexiconPanel />
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="系统状态" name="system" lazy>
        <el-card shadow="never" class="panel">
          <el-alert type="info" :closable="false" show-icon class="sys-intro">
            <template #title>给剪辑同事看的自检页</template>
            一般<strong>不用改这里任何数字</strong>。合成失败、识别报错时，把下面信息截屏发给技术支持，能更快排查。
          </el-alert>
          <el-descriptions v-if="status" :column="1" border size="default" class="sys-desc">
            <el-descriptions-item label="FFmpeg 程序">
              {{ status.ffmpeg_path }}
            </el-descriptions-item>
            <el-descriptions-item label="FFmpeg 版本摘要">
              {{ status.ffmpeg_version }}
            </el-descriptions-item>
            <el-descriptions-item label="PyTorch CUDA（可选）">
              {{
                status.gpu_available
                  ? status.gpu_name
                  : '未安装或不可用（本项目 ASR 不依赖 PyTorch，请看下一行）'
              }}
            </el-descriptions-item>
            <el-descriptions-item label="ASR（faster-whisper / ctranslate2）">
              {{ asrCt2Line }}
            </el-descriptions-item>
            <el-descriptions-item label="成片编码（当前 FFmpeg）">
              实际使用 <strong>{{ status.effective_video_encoder || '—' }}</strong>
              · 配置模式 {{ status.output_use_gpu || 'auto' }}
              <span v-if="status.ffmpeg_recommended_encoder">
                · 推荐 {{ status.ffmpeg_recommended_encoder }}
              </span>
            </el-descriptions-item>
            <el-descriptions-item v-if="status.ffmpeg_gpu_encoders?.length" label="硬件编码器">
              {{ status.ffmpeg_gpu_encoders.join('、') }}
            </el-descriptions-item>
            <el-descriptions-item label="磁盘剩余空间">
              剩余约 {{ status.disk_free_gb }} GB，共 {{ status.disk_total_gb }} GB
            </el-descriptions-item>
            <el-descriptions-item label="Python 版本">
              {{ status.python_version }}
            </el-descriptions-item>
            <el-descriptions-item v-if="status.cpu_count" label="CPU / 建议并发">
              {{ status.cpu_count }} 核 · 批量渲染建议并发 {{ status.suggested_workers ?? 1 }}
            </el-descriptions-item>
          </el-descriptions>

          <template v-if="status && storagePaths">
            <el-divider content-position="left">服务器存放位置（当前工作区）</el-divider>
            <div class="storage-compact">
              <p class="storage-compact__intro">
                <strong>新人指引：</strong>下方为<strong>共享文件夹地址（UNC）</strong>，用于在<strong>办公电脑</strong>资源管理器中打开或「映射网络驱动器」，不是浏览器地址栏链接。第一次使用请到页面顶部<strong>工作区</strong>旁点「<strong>新建</strong>」建立自己的工作区；进入共享后依次打开
                <code class="storage-compact__kbd">workspaces</code>
                、再打开与当前<strong>工作区 slug</strong>同名的文件夹，即可远程找到该区的素材与成片。
              </p>
              <div v-if="shareRootUnc" class="storage-compact__unc-row">
                <code class="storage-compact__code">{{ shareRootUnc }}</code>
                <el-button size="small" type="primary" @click="copyPath(shareRootUnc)">复制</el-button>
              </div>
              <div v-else class="storage-compact__warn">
                <p class="storage-compact__warn-title">
                  共享地址未配置。运维在<strong>跑本服务的同一进程环境</strong>中设置后<strong>重启服务</strong>，再点下方「重新检测」。
                </p>
                <ol class="storage-compact__steps">
                  <li>
                    在启动前增加（路径按实际修改；建议整行加引号）：
                    <code class="storage-compact__bat">set "VIDEOCLIPGROUP_SMB_UNC=\\192.168.101.141\workspaces"</code>
                  </li>
                  <li>
                    若需在页面中把服务器路径换算成 UNC 子路径，再设：
                    <code class="storage-compact__bat">set "VIDEOCLIPGROUP_SMB_SERVER_PATH=D:\VideoClipGroup\workspaces"</code>
                  </li>
                  <li>也可用「系统环境变量」或 NSSM 服务里配置同名变量；改完必须重启 Python / Web 进程。</li>
                </ol>
                <p class="storage-compact__warn-foot">
                  完整步骤见项目内文档
                  <code class="storage-compact__kbd">scripts/内网服务器部署步骤.md</code>
                  →「第五步附录：VIDEOCLIPGROUP_SMB_UNC 等三个变量」。
                </p>
              </div>
              <p v-if="smbMetaLine" class="storage-compact__meta">{{ smbMetaLine }}</p>
            </div>
            <el-alert
              v-if="storagePaths.unc_access_hint"
              type="success"
              :closable="false"
              show-icon
              class="unc-hint unc-hint--compact"
            >
              <template #title>运维补充说明</template>
              {{ storagePaths.unc_access_hint }}
            </el-alert>
            <p class="path-detail-hint">以下为当前工作区在服务器上的路径；若某行在共享卷内，会同时显示局域网 UNC 与服务器路径。</p>
            <div class="path-block path-block--compact">
              <div
                v-for="row in pathRows"
                :key="row.key"
                class="path-row"
                :class="{ 'path-row--dual': !!row.lanUnc }"
              >
                <span class="path-label">{{ row.label }}</span>
                <div class="path-col">
                  <template v-if="row.lanUnc">
                    <div class="path-subrow lan">
                      <span class="path-tag">UNC</span>
                      <code class="path-code">{{ row.lanUnc }}</code>
                      <el-button size="small" type="primary" plain @click="copyPath(row.lanUnc)">
                        复制
                      </el-button>
                    </div>
                    <div class="path-subrow srv">
                      <span class="path-tag">服务器</span>
                      <code class="path-code">{{ row.value }}</code>
                      <el-button size="small" plain @click="copyPath(row.value)">复制</el-button>
                    </div>
                  </template>
                  <template v-else>
                    <code class="path-code path-code-inline">{{ row.value }}</code>
                    <el-button size="small" type="primary" plain @click="copyPath(row.value)">
                      复制
                    </el-button>
                  </template>
                </div>
              </div>
            </div>
          </template>

          <el-skeleton v-if="!status" :rows="5" animated />
          <el-button class="mt" type="primary" plain @click="loadSystem">重新检测</el-button>

          <el-divider content-position="left">成片编码偏好</el-divider>
          <p class="enc-lead">
            与 PyTorch 无关：由当前 FFmpeg 是否编译了 NVENC / QSV / AMF 等决定。选<strong>自动</strong>时优先硬件，没有则用
            libx264。
          </p>
          <el-form v-if="status" label-width="120px" size="default" class="enc-form">
            <el-form-item label="编码策略">
              <el-radio-group v-model="encUseGpu">
                <el-radio value="auto">自动（推荐）</el-radio>
                <el-radio value="gpu">尽量用硬件</el-radio>
                <el-radio value="cpu">只用 CPU（libx264）</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="强制编码器">
              <el-select
                v-model="encVideoCodec"
                placeholder="不强制（按策略自动选）"
                clearable
                filterable
                class="enc-select"
              >
                <el-option label="（不强制）" value="" />
                <el-option-group v-if="gpuEncOptions.length" label="硬件">
                  <el-option v-for="e in gpuEncOptions" :key="e" :label="e" :value="e" />
                </el-option-group>
                <el-option-group v-if="cpuEncOptions.length" label="CPU">
                  <el-option v-for="e in cpuEncOptions" :key="e" :label="e" :value="e" />
                </el-option-group>
                <el-option-group label="常用（若 FFmpeg 支持则生效）">
                  <el-option label="libx264" value="libx264" />
                  <el-option label="h264_nvenc" value="h264_nvenc" />
                  <el-option label="hevc_nvenc" value="hevc_nvenc" />
                  <el-option label="h264_qsv" value="h264_qsv" />
                  <el-option label="h264_amf" value="h264_amf" />
                </el-option-group>
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="encSaving" @click="saveEncoding">保存到 settings.ini</el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import { fetchStoragePaths, fetchSystemStatus, putOutputEncoding } from '@/api/index'
import type { StoragePathsResponse, SystemStatus } from '@/api/types'
import { copyTextToClipboard } from '@/utils/clipboardText'
import UserDefaultsPanel from '@/components/UserDefaultsPanel.vue'
import PresetManager from '@/components/PresetManager.vue'
import SettingsGuide from '@/components/SettingsGuide.vue'
import AsrLexiconPanel from '@/components/AsrLexiconPanel.vue'

const activeTab = ref('defaults')
const status = ref<SystemStatus | null>(null)
const storagePaths = ref<StoragePathsResponse | null>(null)

const encUseGpu = ref('auto')
const encVideoCodec = ref('')
const encSaving = ref(false)

const gpuEncOptions = computed(() => status.value?.ffmpeg_gpu_encoders ?? [])
const cpuEncOptions = computed(() => status.value?.ffmpeg_cpu_encoders ?? [])

const asrCt2Line = computed(() => {
  const s = status.value
  if (!s) return '—'
  const n = s.asr_ct2_cuda_devices
  const ver = (s.asr_ct2_version || '').trim()
  const verBit = ver ? ` · ctranslate2 ${ver}` : ''
  if (n === undefined || n === null || n < 0) {
    return `未能探测 ctranslate2${verBit}`
  }
  if (n === 0) {
    return `CUDA 设备数 0（wheel 可能为 CPU 版或驱动不可用）${verBit}`
  }
  return (
    `CUDA 设备 ${n} 台${verBit}；[asr] prefer_gpu=1 时识别走 GPU。若报 cublas/cudnn DLL 缺失见 README「3.3 GPU 加速」。`
  )
})

type PathRow = { key: string; label: string; value: string; lanUnc?: string }

const shareRootUnc = computed(() => (storagePaths.value?.smb_unc || '').trim())

const smbMetaLine = computed(() => {
  const p = storagePaths.value
  if (!p) return ''
  const t = (p.smb_share_type || '').trim()
  const sp = (p.smb_server_path || '').trim()
  if (!t && !sp) return ''
  return [t, sp].filter(Boolean).join(' · ')
})

/** 将服务器绝对路径转为「共享根 UNC + 相对后缀」，需同时配置 smb_unc 与 smb_server_path。 */
function mapLocalPathToLanUnc(localPath: string, p: StoragePathsResponse): string | undefined {
  const unc = (p.smb_unc || '').trim()
  const srv = (p.smb_server_path || '').trim()
  if (!unc || !srv || !localPath) return undefined
  const normSep = (x: string) => x.replace(/[/\\]+/g, '\\')
  const srvRaw = normSep(srv).replace(/\\+$/, '')
  const pathRaw = normSep(localPath)
  const head = pathRaw.slice(0, srvRaw.length)
  if (head.toLowerCase() !== srvRaw.toLowerCase()) return undefined
  let rest = pathRaw.slice(srvRaw.length)
  rest = rest.replace(/^[/\\]+/, '')
  const base = normSep(unc).replace(/\\+$/, '')
  return rest ? `${base}\\${rest}` : base
}

/** 共享文件夹在「工作区根」之下时（如根为 D:\\Project，共享为 D:\\Project\\workspaces），UNC 入口即共享根。 */
function lanUncForWorkspaceRoot(dataRoot: string, p: StoragePathsResponse): string | undefined {
  const unc = (p.smb_unc || '').trim()
  const srv = (p.smb_server_path || '').trim()
  if (!unc || !srv || !dataRoot) return undefined
  const normSep = (x: string) => x.replace(/[/\\]+/g, '\\')
  const rootRaw = normSep(dataRoot).replace(/\\+$/, '')
  const srvRaw = normSep(srv).replace(/\\+$/, '')
  const prefix = `${rootRaw}\\`.toLowerCase()
  if (!srvRaw.toLowerCase().startsWith(prefix)) return undefined
  return normSep(unc).replace(/\\+$/, '')
}

const pathRows = computed((): PathRow[] => {
  const p = storagePaths.value
  if (!p) return []
  const rows: PathRow[] = [
    { key: 'slug', label: '工作区 slug', value: p.workspace_slug },
    { key: 'root', label: '工作区根目录', value: p.data_root },
    { key: 'inputs', label: 'inputs', value: p.inputs },
    { key: 'videos', label: '视频素材', value: p.inputs_videos },
    { key: 'stickers', label: '贴片', value: p.inputs_stickers },
    { key: 'subtitles', label: '字幕', value: p.inputs_subtitles },
    { key: 'outputs', label: '成片 outputs', value: p.outputs },
    { key: 'config', label: '配置 config', value: p.config },
    { key: 'temp', label: '临时 temp', value: p.temp },
  ]
  for (const row of rows) {
    if (row.key === 'slug') continue
    let u = mapLocalPathToLanUnc(row.value, p)
    if (!u && row.key === 'root') u = lanUncForWorkspaceRoot(row.value, p)
    if (u) row.lanUnc = u
  }
  const uncPref = (p.smb_unc || '').trim()
  const rootRow = rows.find((r) => r.key === 'root')
  // 顶部「共享根」区已展示 UNC，根目录行若仅为同一 UNC 则不再双行重复
  if (uncPref && rootRow?.lanUnc === uncPref) {
    rootRow.lanUnc = undefined
  }
  return rows
})

async function copyPath(text: string) {
  const s = (text || '').trim()
  if (!s) return
  const ok = await copyTextToClipboard(s)
  if (ok) ElMessage.success('已复制到剪贴板')
  else ElMessage.error('复制失败，请手动选中路径复制')
}

async function loadSystem() {
  try {
    status.value = await fetchSystemStatus()
    try {
      storagePaths.value = await fetchStoragePaths()
    } catch {
      storagePaths.value = null
    }
  } catch {
    ElMessage.error('连不上本机服务，请确认已在后台启动程序')
    status.value = null
    storagePaths.value = null
  }
}

watch(
  status,
  (s) => {
    if (!s) return
    encUseGpu.value = (s.output_use_gpu || 'auto').trim() || 'auto'
    encVideoCodec.value = (s.output_video_codec || '').trim()
  },
  { immediate: true },
)

async function saveEncoding() {
  encSaving.value = true
  try {
    const r = await putOutputEncoding({
      use_gpu: encUseGpu.value,
      video_codec: encVideoCodec.value || '',
    })
    ElMessage.success(`已保存，下次渲染将使用 ${r.effective_encoder}`)
    await loadSystem()
  } catch {
    ElMessage.error('保存失败')
  } finally {
    encSaving.value = false
  }
}

onMounted(loadSystem)
</script>

<style scoped src="./Settings.scoped.css"></style>
