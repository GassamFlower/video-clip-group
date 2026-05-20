<template>
  <el-drawer
    :model-value="modelValue"
    :title="`字幕编辑 — ${filename || '(未选文件)'}`"
    size="min(720px, 96vw)"
    destroy-on-close
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <p v-if="loading" class="hint">加载中…</p>
    <el-alert v-else type="info" :closable="false" show-icon class="path-alert">
      文件路径：<code>inputs/subtitles/{{ filename }}</code>。保存后若开启「人工字幕优先」且字幕模式为「自动」，会优先用这份字幕。
    </el-alert>
    <el-input
      v-model="content"
      type="textarea"
      :rows="26"
      class="mono"
      spellcheck="false"
      placeholder="SRT 内容…（文件不存在时新建）"
    />
    <template #footer>
      <el-button @click="$emit('update:modelValue', false)">关闭</el-button>
      <el-button :disabled="!filename || loading" @click="downloadLocal">下载到本地</el-button>
      <el-button type="primary" :loading="saving" :disabled="!filename" @click="save">保存</el-button>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import * as api from '@/api/index'

const props = defineProps<{
  modelValue: boolean
  filename: string
}>()

const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void; (e: 'saved'): void }>()

const content = ref('')
const saving = ref(false)
const loading = ref(false)

watch(
  () => [props.modelValue, props.filename] as const,
  async ([open, name]) => {
    if (!open || !name) {
      content.value = ''
      return
    }
    loading.value = true
    try {
      content.value = await api.getSubtitleContent(name)
    } catch {
      ElMessage.error('加载字幕失败')
      content.value = ''
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

async function downloadLocal() {
  if (!props.filename) return
  try {
    await api.downloadFileWithWorkspace(
      `/files/download/subtitles/${encodeURIComponent(props.filename)}`,
      props.filename,
    )
    ElMessage.success(`已下载 ${props.filename}`)
  } catch {
    ElMessage.error('下载失败（文件可能不存在，可先保存或先做 ASR）')
  }
}

async function save() {
  if (!props.filename) return
  saving.value = true
  try {
    await api.saveSubtitleContent(props.filename, content.value)
    ElMessage.success('已保存')
    emit('saved')
    emit('update:modelValue', false)
  } catch {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.path-alert {
  margin-bottom: 14px;
  border-radius: var(--vcg-radius-md, 10px);
}
.hint {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin: 0 0 10px;
}
.mono :deep(textarea) {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}
</style>
