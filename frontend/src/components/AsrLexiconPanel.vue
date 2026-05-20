<template>
  <div class="lex-root">
    <el-alert type="info" :closable="false" show-icon class="intro">
      <template #title>同音错词 / 专业术语（当前工作区）</template>
      <p class="intro-p">
        保存后写入本工作区 <code>config/asr_lexicon.json</code>。识别时会<strong>先</strong>在 ASR 原文上替换，再进入字幕节奏与「口播文案纠偏」流程；有口播全文时也会先替换口播列里的词再对齐时间轴。
      </p>
      <p class="intro-p">
        建议只收<strong>整词或短语</strong>（如「上伙」→「上火」），避免过短单字误伤。可与任务里「口播文案（纠偏）」配合：词典纠字形，口播纠整句。
      </p>
    </el-alert>

    <div class="toolbar">
      <el-button type="primary" :loading="saving" @click="save">保存到服务器</el-button>
      <el-button plain :loading="loading" @click="load">重新加载</el-button>
      <el-button plain @click="addRow">添加一行</el-button>
    </div>

    <el-table :data="rows" border stripe empty-text="暂无词条，点「添加一行」" class="tbl">
      <el-table-column label="识别常见错法" min-width="200">
        <template #default="{ row }">
          <el-input v-model="row.wrong" placeholder="如：上伙" clearable />
        </template>
      </el-table-column>
      <el-table-column label="正确写法" min-width="200">
        <template #default="{ row }">
          <el-input v-model="row.right" placeholder="如：上火" clearable />
        </template>
      </el-table-column>
      <el-table-column label="" width="100" align="center">
        <template #default="{ $index }">
          <el-button type="danger" link @click="removeRow($index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <p class="hint">
      口播全文与 ASR 对不齐时，可在 <code>config/settings.ini</code> 的 <code>[asr] script_align_min_sim</code> 微调（默认
      0.28；略调低更易采用口播字，略调高更保守）。
    </p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchAsrLexicon, putAsrLexicon } from '@/api/index'

type Row = { wrong: string; right: string }

const rows = ref<Row[]>([])
const loading = ref(false)
const saving = ref(false)

function fromReplacements(r: Record<string, string>) {
  const list = Object.entries(r).map(([wrong, right]) => ({ wrong, right }))
  list.sort((a, b) => a.wrong.localeCompare(b.wrong, 'zh-CN'))
  rows.value = list.length ? list : [{ wrong: '', right: '' }]
}

async function load() {
  loading.value = true
  try {
    const data = await fetchAsrLexicon()
    fromReplacements(data.replacements || {})
  } catch {
    ElMessage.error('加载失败')
  } finally {
    loading.value = false
  }
}

function addRow() {
  rows.value = [...rows.value, { wrong: '', right: '' }]
}

function removeRow(i: number) {
  const next = rows.value.filter((_, j) => j !== i)
  rows.value = next.length ? next : [{ wrong: '', right: '' }]
}

async function save() {
  const repl: Record<string, string> = {}
  for (const r of rows.value) {
    const w = r.wrong.trim()
    const t = r.right.trim()
    if (!w || !t || w === t) continue
    repl[w] = t
  }
  saving.value = true
  try {
    const data = await putAsrLexicon({ replacements: repl })
    fromReplacements(data.replacements || {})
    ElMessage.success(`已保存 ${Object.keys(data.replacements || {}).length} 条`)
  } catch (e: unknown) {
    const ax = e as { response?: { data?: { detail?: string } } }
    const d = ax.response?.data?.detail
    ElMessage.error(typeof d === 'string' ? d : '保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.lex-root {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.intro-p {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--el-text-color-regular);
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tbl {
  width: 100%;
}
.hint {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.5;
}
</style>
