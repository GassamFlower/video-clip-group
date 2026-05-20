<template>
  <el-card shadow="never" class="vcg-surface-card log-card">
    <template #header>
      <div class="log-head">
        <div class="log-head-title">
          <el-icon class="log-ico"><Monitor /></el-icon>
          <span>运行日志</span>
        </div>
        <div class="log-actions">
          <el-button text type="primary" size="small" :disabled="!lines.length" @click="copyAll">复制全部</el-button>
          <el-button text type="danger" size="small" :disabled="!lines.length" @click="$emit('clear')">清空</el-button>
        </div>
      </div>
    </template>
    <pre ref="preRef" class="log-pre">{{ text }}</pre>
  </el-card>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Monitor } from '@element-plus/icons-vue'
import { copyTextToClipboard } from '@/utils/clipboardText'

const props = defineProps<{ lines: string[] }>()
defineEmits<{ (e: 'clear'): void }>()

const preRef = ref<HTMLElement | null>(null)
const text = computed(() => props.lines.join('\n'))

async function copyAll() {
  if (!props.lines.length) return
  const ok = await copyTextToClipboard(text.value)
  if (ok) {
    ElMessage.success('已复制到剪贴板')
    return
  }
  try {
    // 极端浏览器策略下，给用户一个明确的手工复制兜底入口。
    const shown = window.prompt('浏览器限制了自动复制。请 Ctrl+C 后回车：', text.value.slice(0, 120000))
    if (shown !== null) {
      ElMessage.info('已弹出手动复制框')
      return
    }
  } catch {
    /* ignore */
  }
  ElMessage.error('复制失败，请手动选中日志后 Ctrl+C')
}

watch(
  () => props.lines.length,
  async () => {
    await nextTick()
    preRef.value?.scrollTo({ top: preRef.value.scrollHeight })
  },
)
</script>

<style scoped>
.log-card :deep(.el-card__header) {
  padding: 12px 16px;
  border-bottom: 1px solid var(--vcg-border, #e2e8f0);
}

.log-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.log-head-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  font-size: 15px;
  color: var(--vcg-text, #0f172a);
}

.log-ico {
  font-size: 18px;
  color: var(--el-color-primary);
}

.log-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.log-pre {
  margin: 0;
  height: min(240px, calc(100vh - 420px));
  min-height: 160px;
  overflow: auto;
  font-size: 12px;
  line-height: 1.5;
  font-family: ui-monospace, 'Cascadia Code', Consolas, monospace;
  background: linear-gradient(165deg, #1a1d24 0%, #12141a 100%);
  color: #c8cdd8;
  padding: 12px 14px;
  border-radius: var(--vcg-radius-sm, 8px);
  border: 1px solid rgba(255, 255, 255, 0.06);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
}
</style>
