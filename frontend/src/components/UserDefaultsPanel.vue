<template>
  <div class="defaults-root">
    <el-alert type="success" show-icon :closable="false" class="intro">
      <template #title>这些会用在「以后新建的任务」上</template>
      <p class="intro-p">
        改完后点下方<strong>保存</strong>。已有任务行<strong>不会自动被改</strong>；若要批量改旧任务，请到「预设管理」里做预设再回任务页套用。
        数据保存在本机项目的 <code>config/user_task_defaults.json</code>，同时也会备份在您浏览器里一份，断网时也能尽量记住。
      </p>
    </el-alert>

    <el-collapse v-model="activeNames" class="defaults-collapse">
      <el-collapse-item v-for="sec in USER_DEFAULT_SECTIONS" :key="sec.title" :title="sec.title" :name="sec.title">
        <p class="sec-desc">{{ sec.desc }}</p>
        <el-form label-width="148px" size="default" class="form">
          <template v-for="key in sec.keys" :key="key">
            <el-form-item>
              <template #label>
                <span class="label-wrap">
                  {{ USER_DEFAULT_DISPLAY_NAMES[key] || key }}
                  <el-tooltip v-if="USER_DEFAULT_LABELS[key]" :content="`技术字段名：${key}`" placement="top">
                    <el-icon class="hint-icon"><QuestionFilled /></el-icon>
                  </el-tooltip>
                </span>
              </template>
              <template v-if="BOOL_KEYS.has(key)">
                <div class="bool-row">
                  <el-switch :model-value="isOn(form[key])" @change="(v: boolean) => setBool(key, v)" />
                  <span class="bool-hint">{{ boolHint(key) }}</span>
                </div>
              </template>
              <template v-else-if="key === '字幕模式'">
                <el-select v-model="form[key]" class="field-wide">
                  <el-option label="自动（推荐）：有字幕用字幕，没有就识别" value="auto" />
                  <el-option label="只用我准备好的字幕文件（必须同名 .srt）" value="custom" />
                  <el-option label="这条不要字幕" value="none" />
                </el-select>
              </template>
              <template v-else-if="key === '贴片预设位置'">
                <el-select v-model="form[key]" class="field-wide">
                  <el-option label="左上角" value="top_left" />
                  <el-option label="右上角" value="top_right" />
                  <el-option label="左下角" value="bottom_left" />
                  <el-option label="右下角" value="bottom_right" />
                  <el-option label="正中" value="center" />
                  <el-option label="自定义坐标（需填下面 X/Y）" value="custom" />
                </el-select>
              </template>
              <template v-else-if="key === '贴片列表JSON'">
                <el-input v-model="form[key]" type="textarea" :rows="3" placeholder="新手可留空" class="field-wide" />
              </template>
              <template v-else-if="key === '字幕位置'">
                <el-select v-model="form[key]" class="field-wide">
                  <el-option label="画面下方（最常见）" value="bottom" />
                  <el-option label="画面上方" value="top" />
                  <el-option label="竖直居中" value="center" />
                </el-select>
              </template>
              <template v-else-if="key === 'ASR模型'">
                <el-select v-model="form[key]" class="field-wide">
                  <el-option label="tiny · 最快，适合试流程" value="tiny" />
                  <el-option label="base · 日常推荐" value="base" />
                  <el-option label="small" value="small" />
                  <el-option label="medium" value="medium" />
                  <el-option label="large-v3 · 更准更慢" value="large-v3" />
                </el-select>
              </template>
              <template v-else-if="key === '字体大小'">
                <el-input-number v-model="fontSizeNum" :min="8" :max="120" />
              </template>
              <template v-else-if="key === '贴片缩放比例'">
                <el-input-number v-model="scaleNum" :min="0.05" :max="5" :step="0.05" />
              </template>
              <template v-else-if="key === '贴片开始秒' || key === '贴片结束秒'">
                <el-input v-model="form[key]" class="field-wide" :placeholder="key === '贴片结束秒' ? '常用 -1 表示一直到片尾' : '一般填 0'" />
              </template>
              <template v-else>
                <el-input v-model="form[key]" :placeholder="shortHint(key)" class="field-wide" />
              </template>
              <div v-if="USER_DEFAULT_LABELS[key]" class="field-hint">{{ USER_DEFAULT_LABELS[key] }}</div>
            </el-form-item>
          </template>
        </el-form>
      </el-collapse-item>
    </el-collapse>

    <div class="actions">
      <el-button type="primary" size="large" :loading="saving" @click="save">保存为我的默认值</el-button>
      <el-button size="large" @click="load">从服务器重新载入</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { QuestionFilled } from '@element-plus/icons-vue'
import * as api from '@/api/index'
import {
  USER_DEFAULT_DISPLAY_NAMES,
  USER_DEFAULT_FIELD_KEYS,
  USER_DEFAULT_LABELS,
  USER_DEFAULT_SECTIONS,
} from '@/constants/userDefaults'

const form = reactive<Record<string, string>>({})
const saving = ref(false)
const activeNames = ref(USER_DEFAULT_SECTIONS.map((s) => s.title))

const BOOL_KEYS = new Set(['人工字幕优先', '强制重做ASR', '保存ASR到inputs'])

function isOn(v: string | undefined) {
  const s = (v || '').toLowerCase()
  return s === '1' || s === 'true' || s === 'yes' || s === 'on'
}

function setBool(key: string, v: boolean) {
  form[key] = v ? '1' : '0'
}

function boolHint(key: string): string {
  if (key === '人工字幕优先') return '一般建议开着'
  if (key === '强制重做ASR') return '平时可关，改口播后再开'
  if (key === '保存ASR到inputs') return '建议开着，方便以后改字幕'
  return ''
}

function shortHint(key: string): string {
  const t = USER_DEFAULT_LABELS[key]
  if (!t) return ''
  return t.length > 42 ? t.slice(0, 40) + '…' : t
}

const fontSizeNum = computed({
  get: () => parseInt(form['字体大小'] || '24', 10) || 24,
  set: (v: number) => {
    form['字体大小'] = String(v)
  },
})

const scaleNum = computed({
  get: () => parseFloat(form['贴片缩放比例'] || '1') || 1,
  set: (v: number) => {
    form['贴片缩放比例'] = String(v)
  },
})

onMounted(() => load())

async function load() {
  const v = await api.fetchUserDefaults()
  for (const key of USER_DEFAULT_FIELD_KEYS) {
    form[key] = v[key] ?? ''
  }
}

async function save() {
  saving.value = true
  try {
    const payload: Record<string, string> = {}
    for (const key of USER_DEFAULT_FIELD_KEYS) {
      payload[key] = (form[key] ?? '').trim()
    }
    await api.saveUserDefaults(payload)
    ElMessage.success('已保存，以后新建任务会带上这些习惯')
    await load()
  } catch {
    ElMessage.error('保存失败，请确认软件已启动')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.defaults-root {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.intro {
  border-radius: 10px;
}
.intro-p {
  margin: 8px 0 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--el-text-color-regular);
}
.defaults-collapse {
  border: none;
}
.defaults-collapse :deep(.el-collapse-item) {
  margin-bottom: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  overflow: hidden;
  background: #fafbfc;
}
.defaults-collapse :deep(.el-collapse-item__header) {
  font-size: 15px;
  font-weight: 600;
  padding: 0 16px;
  height: 48px;
}
.defaults-collapse :deep(.el-collapse-item__content) {
  padding: 0 8px 12px;
  background: #fff;
}
.sec-desc {
  margin: 0 12px 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  line-height: 1.55;
}
.form {
  padding: 0 8px 8px;
  max-width: 760px;
}
.label-wrap {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  line-height: 1.35;
}
.hint-icon {
  color: var(--el-color-info);
  cursor: help;
  font-size: 15px;
}
.field-wide {
  width: 100%;
  max-width: 420px;
}
.bool-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.bool-hint {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.field-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 6px;
  line-height: 1.45;
  max-width: 560px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 4px;
}
</style>
