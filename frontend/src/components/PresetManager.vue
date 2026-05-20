<template>
  <div class="preset-root">
    <el-alert type="warning" show-icon :closable="false" class="top-tip">
      <template #title>预设是「一套参数的快捷方式」</template>
      <p class="tip-p">
        适合<strong>多条视频要用同一套字幕样式、同一角标</strong>时。在任务页可以<strong>只改选中几行</strong>套用预设；在本页「应用到全部任务」会改整张任务表，请一定确认后再点。
      </p>
    </el-alert>

    <el-alert type="info" :closable="false" class="json-tip">
      <strong>不会写 JSON？</strong>先在「任务」里把<strong>一条任务</strong>调到满意，在编辑里对照字段名；或新建预设时用下面默认模板改几个数字即可。贴片类预设也可只填
      <code>file</code>、<code>preset</code>、<code>scale</code> 等简单几项。
    </el-alert>
    <el-alert type="success" :closable="false" class="ai-tip">
      <strong>新增：从描述生成草案</strong>
      可先写需求（例如“竖屏口播，白字黑边，底部，小字不挡脸”），系统会先生成一份可编辑 JSON 草案，您确认后再保存，不会直接覆盖现有预设。
    </el-alert>

    <div class="toolbar">
      <el-button type="primary" @click="openCreate">新建一条预设</el-button>
      <el-button type="success" plain @click="openDraftDlg">从描述生成草案</el-button>
      <el-button :loading="loading" @click="load">刷新列表</el-button>
    </div>

    <el-table :data="items" border stripe class="table" max-height="400" empty-text="还没有预设，点「新建一条预设」开始">
      <el-table-column prop="name" label="预设名称" min-width="140" />
      <el-table-column prop="kind" label="类型" width="120">
        <template #default="{ row }">
          <el-tag v-if="row.kind === 'sticker'" type="warning" size="small">贴片</el-tag>
          <el-tag v-else type="success" size="small">字幕 / 样式</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="240" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="success" @click="applyAll(row)">套用到全部任务</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dlg" :title="editId ? '编辑预设' : '新建预设'" width="580px" destroy-on-close class="preset-dlg" @closed="resetDlg">
      <el-form label-width="100px" size="default">
        <el-form-item label="显示名称">
          <el-input v-model="dlgName" maxlength="40" show-word-limit placeholder="例如：抖音白字黄边" />
        </el-form-item>
        <el-form-item label="预设类型">
          <el-select v-model="dlgKind" class="dlg-full">
            <el-option label="字幕与样式（字体、颜色、位置、识别模型等）" value="subtitle" />
            <el-option label="贴片（角标水印的文件名与位置）" value="sticker" />
          </el-select>
        </el-form-item>
        <el-form-item label="参数内容">
          <template #label>
            <span>参数内容</span>
            <el-tooltip content="必须是合法 JSON。改坏不会保存成功。" placement="top">
              <el-icon class="q-icon"><QuestionFilled /></el-icon>
            </el-tooltip>
          </template>
          <el-input v-model="dlgJson" type="textarea" :rows="14" class="mono dlg-full" spellcheck="false" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg = false">取消</el-button>
        <el-button type="primary" :loading="dlgSaving" @click="confirmDlg">保存预设</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="draftDlg"
      title="从描述生成预设草案"
      width="620px"
      destroy-on-close
      class="preset-dlg"
    >
      <el-form label-width="110px" size="default">
        <el-form-item label="预设类型">
          <el-select v-model="draftKind" class="dlg-full">
            <el-option label="字幕与样式" value="subtitle" />
            <el-option label="贴片（角标水印）" value="sticker" />
          </el-select>
        </el-form-item>
        <el-form-item label="需求描述">
          <el-input
            v-model="draftDesc"
            type="textarea"
            :rows="6"
            maxlength="400"
            show-word-limit
            placeholder="例如：竖屏口播，白字黑边，底部，小字不挡脸，识别尽量快"
          />
        </el-form-item>
      </el-form>
      <div v-if="draftHints.length" class="draft-hints">
        <el-tag v-for="(h, i) in draftHints" :key="i" size="small" type="info" effect="plain">{{ h }}</el-tag>
      </div>
      <template #footer>
        <el-button @click="draftDlg = false">取消</el-button>
        <el-button type="primary" :loading="draftLoading" @click="confirmDraft">生成并载入编辑器</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { QuestionFilled } from '@element-plus/icons-vue'
import * as api from '@/api/index'
import type { PresetItem } from '@/api/types'

const items = ref<PresetItem[]>([])
const loading = ref(false)

const dlg = ref(false)
const editId = ref<string | null>(null)
const dlgName = ref('')
const dlgKind = ref('subtitle')
const dlgJson = ref('{}')
const dlgSaving = ref(false)
const draftDlg = ref(false)
const draftKind = ref('subtitle')
const draftDesc = ref('')
const draftLoading = ref(false)
const draftHints = ref<string[]>([])

onMounted(load)

async function load() {
  loading.value = true
  try {
    items.value = await api.fetchPresets()
  } catch {
    ElMessage.error('加载失败，请确认软件已启动')
  } finally {
    loading.value = false
  }
}

function resetDlg() {
  editId.value = null
  dlgName.value = ''
  dlgKind.value = 'subtitle'
  dlgJson.value = '{}'
}

function openCreate() {
  resetDlg()
  dlgJson.value = JSON.stringify(
    {
      font_name: 'Microsoft YaHei',
      font_size: 24,
      primary_color: 'FFFFFF',
      outline_color: '000000',
      subtitle_position: 'bottom',
      subtitle_margin_v: 25,
      subtitle_y_offset: 0,
      asr_model: 'base',
      asr_language: 'zh',
      subtitle_max_chars: 22,
      subtitle_min_duration: 0.8,
    },
    null,
    2,
  )
  dlg.value = true
}

function openDraftDlg() {
  draftKind.value = 'subtitle'
  draftDesc.value = ''
  draftHints.value = []
  draftDlg.value = true
}

function openEdit(row: PresetItem) {
  editId.value = row.id
  dlgName.value = row.name
  dlgKind.value = row.kind || 'subtitle'
  dlgJson.value = JSON.stringify(row.data ?? {}, null, 2)
  dlg.value = true
}

async function confirmDlg() {
  let data: Record<string, unknown>
  try {
    data = JSON.parse(dlgJson.value || '{}') as Record<string, unknown>
    if (typeof data !== 'object' || data === null) throw new Error('not object')
  } catch {
    ElMessage.error('「参数内容」须为合法 JSON，请检查括号与逗号')
    return
  }
  dlgSaving.value = true
  try {
    if (editId.value) {
      await api.updatePreset(editId.value, { name: dlgName.value, kind: dlgKind.value, data })
    } else {
      await api.createPreset({ name: dlgName.value, kind: dlgKind.value, data })
    }
    ElMessage.success('预设已保存')
    dlg.value = false
    await load()
  } catch {
    ElMessage.error('保存失败')
  } finally {
    dlgSaving.value = false
  }
}

async function confirmDraft() {
  if (!draftDesc.value.trim()) {
    ElMessage.warning('请先输入需求描述')
    return
  }
  draftLoading.value = true
  try {
    const r = await api.generatePresetDraft({
      description: draftDesc.value.trim(),
      kind: draftKind.value,
    })
    draftHints.value = r.hints || []
    resetDlg()
    dlgKind.value = r.kind || draftKind.value
    dlgName.value = r.name_suggestion || '新预设草案'
    dlgJson.value = JSON.stringify(r.data ?? {}, null, 2)
    draftDlg.value = false
    dlg.value = true
    ElMessage.success('已生成草案，请确认后再点「保存预设」')
  } catch (e: unknown) {
    if (typeof e === 'object' && e && 'response' in e) {
      const detail = (e as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      if (typeof detail === 'string' && detail.trim()) {
        ElMessage.error(detail)
      } else {
        ElMessage.error('生成草案失败')
      }
    } else {
      ElMessage.error('生成草案失败')
    }
  } finally {
    draftLoading.value = false
  }
}

async function applyAll(row: PresetItem) {
  await ElMessageBox.confirm(
    `将把「${row.name}」这套参数写入<strong>当前任务表里的每一行</strong>。已有辛苦调好的参数会被覆盖，确定吗？`,
    '请确认',
    {
      type: 'warning',
      dangerouslyUseHTMLString: true,
      confirmButtonText: '确定覆盖全部',
      cancelButtonText: '取消',
    },
  )
  try {
    const { updated } = await api.applyPreset(row.id)
    ElMessage.success(`已更新 ${updated} 行任务`)
  } catch {
    ElMessage.error('应用失败')
  }
}

async function remove(row: PresetItem) {
  await ElMessageBox.confirm(`确定删除预设「${row.name}」？删除后不可恢复。`, '请确认', { type: 'warning' })
  await api.deletePreset(row.id)
  await load()
}
</script>

<style scoped>
.preset-root {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.top-tip,
.json-tip,
.ai-tip {
  border-radius: 10px;
}
.top-tip :deep(.el-alert__title) {
  font-size: 14px;
  font-weight: 600;
}
.tip-p {
  margin: 8px 0 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
}
.json-tip {
  font-size: 13px;
  line-height: 1.55;
  color: var(--el-text-color-regular);
}
.ai-tip {
  font-size: 13px;
  line-height: 1.55;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.table {
  border-radius: 8px;
  overflow: hidden;
}
.mono :deep(textarea) {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}
.dlg-full {
  width: 100%;
}
.q-icon {
  margin-left: 4px;
  vertical-align: middle;
  color: var(--el-color-info);
  cursor: help;
}
.draft-hints {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 2px;
}
</style>
