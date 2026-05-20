<template>
  <el-form label-width="128px" size="default" class="task-form task-form-panel">
    <el-collapse>
      <el-collapse-item title="视频与字幕来源" name="1">
        <el-form-item label="视频文件名">
          <el-input v-model="local.video_name" />
        </el-form-item>
        <el-form-item label="输出文件名">
          <el-input v-model="local.output_name" />
        </el-form-item>
        <el-form-item label="字幕模式">
          <el-select v-model="local.subtitle_mode" class="field-full">
            <el-option label="自动：有字幕用字幕，没有则识别" value="auto" />
            <el-option label="只用我准备的 .srt" value="custom" />
            <el-option label="不要字幕" value="none" />
          </el-select>
        </el-form-item>
        <el-form-item label="人工字幕优先">
          <el-switch v-model="local.manual_subtitle_priority" />
        </el-form-item>
        <el-form-item label="强制重做 ASR">
          <el-switch v-model="local.force_asr" />
        </el-form-item>
        <el-form-item label="ASR 保存到 inputs">
          <el-switch v-model="local.save_asr_to_inputs" />
        </el-form-item>
        <el-form-item label="按文案纠偏 ASR">
          <el-switch v-model="local.align_script_asr" />
        </el-form-item>
      </el-collapse-item>
      <el-collapse-item title="语音识别（ASR）" name="2">
        <el-form-item label="识别模型">
          <el-select v-model="local.asr_model" class="field-full">
            <el-option label="tiny · 最快" value="tiny" />
            <el-option label="base · 日常推荐" value="base" />
            <el-option label="small" value="small" />
            <el-option label="medium" value="medium" />
            <el-option label="large-v3 · 更准更慢" value="large-v3" />
          </el-select>
        </el-form-item>
        <el-form-item label="识别语言">
          <el-input v-model="local.asr_language" />
        </el-form-item>
        <el-form-item label="字幕节奏">
          <el-input v-model="local.subtitle_rhythm" />
        </el-form-item>
        <el-form-item label="单条最大字数">
          <el-input-number v-model="local.subtitle_max_chars" :min="8" :max="80" />
        </el-form-item>
        <el-form-item label="最短停留秒">
          <el-input-number v-model="local.subtitle_min_duration" :min="0.2" :max="5" :step="0.1" />
          <div class="field-tip">
            当「字幕节奏=auto」且这两项保持默认（22 / 0.8）时，会按语速自动推荐更易读参数。
          </div>
        </el-form-item>
        <div class="field-tip asr-lex-hint">
          健康/医药等同音错字：在 <strong>设置 → ASR 术语纠错</strong> 维护全队「错词 → 正词」（按当前工作区保存），识别后会先于字幕节奏与口播纠偏生效。
        </div>
      </el-collapse-item>
      <el-collapse-item title="字幕外观" name="3">
        <el-form-item label="字体">
          <el-input v-model="local.font_name" placeholder="Microsoft YaHei（推荐）/ SimHei" />
        </el-form-item>
        <el-form-item label="字号">
          <el-input-number v-model="local.font_size" :min="8" :max="120" />
        </el-form-item>
        <el-form-item label="字幕颜色 (#RRGGBB 或 RRGGBB)">
          <el-color-picker v-model="colorPrimary" />
        </el-form-item>
        <el-form-item label="描边颜色">
          <el-color-picker v-model="colorOutline" />
        </el-form-item>
        <el-form-item label="字幕位置">
          <el-select v-model="local.subtitle_position" class="field-full">
            <el-option label="底部" value="bottom" />
            <el-option label="顶部" value="top" />
            <el-option label="居中" value="center" />
          </el-select>
        </el-form-item>
        <el-form-item label="垂直边距">
          <el-input-number v-model="local.subtitle_margin_v" :min="0" :max="500" />
        </el-form-item>
        <el-form-item label="Y 偏移">
          <el-input-number v-model="local.subtitle_y_offset" :min="-2000" :max="2000" />
        </el-form-item>
        <el-form-item label="口播文案（纠偏）">
          <el-input
            v-model="local.script_text"
            :disabled="!local.align_script_asr"
            type="textarea"
            :rows="5"
            placeholder="粘贴整段口播全文最佳。开启后按时间轴对齐到各句；与「设置→ASR术语纠错」词典互补（词典纠同音字，口播纠整句）。"
          />
        </el-form-item>
      </el-collapse-item>
      <el-collapse-item title="角标与水印（贴片）" name="4">
        <el-form-item label="自动避让字幕">
          <el-switch v-model="local.sticker_avoid_subtitle" />
        </el-form-item>
        <el-form-item label="避让边距(px)">
          <el-input-number v-model="local.sticker_avoid_padding" :min="0" :max="300" />
        </el-form-item>
        <div v-for="(layer, idx) in local.sticker_layers" :key="idx" class="layer-row">
          <el-divider content-position="left">图层 {{ idx + 1 }}</el-divider>
          <el-form-item label="文件">
            <el-input v-model="layer.file" placeholder="stickers 目录下文件名" />
          </el-form-item>
          <el-form-item label="预设">
            <el-select v-model="layer.preset" class="field-full" @change="applyStickerPresetCoords(layer)">
              <el-option label="左上" value="top_left" />
              <el-option label="右上" value="top_right" />
              <el-option label="左下" value="bottom_left" />
              <el-option label="右下" value="bottom_right" />
              <el-option label="居中" value="center" />
              <el-option label="自定义" value="custom" />
            </el-select>
          </el-form-item>
          <el-form-item label="缩放">
            <el-input-number v-model="layer.scale" :min="0.05" :max="5" :step="0.05" />
          </el-form-item>
          <el-form-item label="X / Y">
            <el-input v-model="layer.x" style="width: 48%; margin-right: 4%" placeholder="如 18 或 W-w-18" />
            <el-input v-model="layer.y" style="width: 48%" placeholder="如 10 或 H-h-20" />
            <div class="sticker-coord-help">
              <p class="sticker-coord-help-title">坐标怎么填（与成片一致，单位：像素）</p>
              <ul class="sticker-coord-help-list">
                <li>
                  <strong>原点</strong>在画面<strong>左上角</strong>；<strong>X</strong>向右变大，<strong>Y</strong>向下变大。
                </li>
                <li>
                  <strong>W、H</strong>：视频宽高（竖屏示例 <strong>1080×1920</strong>）；<strong>w、h</strong>：贴片按比例缩放后的宽高（随「缩放」变）。
                </li>
                <li>
                  <strong>常用写法：</strong>靠右留边 <code>W-w-18</code>；靠左 <code>18</code>；靠底 <code>H-h-10</code>；竖直居中
                  <code>(H-h)/2</code>；水平居中 <code>(W-w)/2</code>。可用 <code>+ - * / ( )</code> 组合。
                </li>
                <li>
                  选「预设」会自动填好角点；改 X/Y 后预设会变成「自定义」。也可在右侧预览里<strong>直接拖动</strong>贴片，会自动写入数字坐标。
                </li>
              </ul>
            </div>
          </el-form-item>
          <el-form-item label="开始 / 结束秒">
            <el-input-number v-model="layer.start" :step="0.5" />
            <el-input-number v-model="layer.end" :step="0.5" style="margin-left: 8px" />
          </el-form-item>
          <el-button type="danger" text @click="removeLayer(idx)">删除该层</el-button>
        </div>
        <el-button type="primary" plain @click="addLayer">+ 添加图层</el-button>
      </el-collapse-item>
    </el-collapse>
  </el-form>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, watch } from 'vue'
import type { StickerLayer, TaskCreate } from '@/api/types'

const props = defineProps<{ modelValue: TaskCreate }>()
const emit = defineEmits<{ (e: 'update:modelValue', v: TaskCreate): void }>()

function cloneTask(v: TaskCreate): TaskCreate {
  return JSON.parse(JSON.stringify(v)) as TaskCreate
}

const local = reactive<TaskCreate>(cloneTask(props.modelValue))

let emitTimer: ReturnType<typeof setTimeout> | null = null
function scheduleEmit() {
  if (emitTimer) clearTimeout(emitTimer)
  emitTimer = setTimeout(() => {
    emit('update:modelValue', getModel())
    emitTimer = null
  }, 120)
}

watch(
  local,
  () => {
    scheduleEmit()
  },
  { deep: true },
)

onBeforeUnmount(() => {
  if (emitTimer) clearTimeout(emitTimer)
})

function rrggbbFromColor(val: string | null): string {
  if (!val) return 'FFFFFF'
  const s = val.replace('#', '').toUpperCase()
  if (s.length >= 6) return s.slice(0, 6)
  return 'FFFFFF'
}

const colorPrimary = computed<string | null>({
  get: () => `#${rrggbbFromColor(local.primary_color)}`,
  set: (v) => {
    local.primary_color = rrggbbFromColor(v || '')
  },
})

const colorOutline = computed<string | null>({
  get: () => `#${rrggbbFromColor(local.outline_color)}`,
  set: (v) => {
    local.outline_color = rrggbbFromColor(v || '')
  },
})

/** 与 task_core._apply_sticker_preset 角点一致，保证预览与成片相同 */
const STICKER_PRESET_XY: Record<string, [string, string]> = {
  top_left: ['10', '10'],
  top_right: ['W-w-10', '10'],
  bottom_left: ['10', 'H-h-10'],
  bottom_right: ['W-w-10', 'H-h-10'],
  center: ['(W-w)/2', '(H-h)/2'],
}

function applyStickerPresetCoords(layer: StickerLayer) {
  const p = (layer.preset || 'custom').toLowerCase()
  if (p === 'custom') return
  const pr = STICKER_PRESET_XY[p]
  if (!pr) return
  layer.x = pr[0]
  layer.y = pr[1]
  scheduleEmit()
}

function addLayer() {
  local.sticker_layers.push({
    file: '',
    preset: 'top_right',
    scale: 1,
    x: 'W-w-10',
    y: '10',
    start: 0,
    end: -1,
  })
}

function removeLayer(i: number) {
  local.sticker_layers.splice(i, 1)
}

function getModel(): TaskCreate {
  return cloneTask(local)
}

/** 预览区拖动贴片时调用：立即写回并同步父组件（不走防抖） */
function patchStickerLayer(i: number, x: string, y: string) {
  const L = local.sticker_layers[i]
  if (!L || !(L.file || '').trim()) return
  L.x = x
  L.y = y
  L.preset = 'custom'
  emit('update:modelValue', getModel())
}

/** 预览区拖动字幕时调用：立即写回并同步父组件（不走防抖） */
function patchSubtitlePlacement(position: 'top' | 'center' | 'bottom', marginV: number, yOffset: number) {
  local.subtitle_position = position
  local.subtitle_margin_v = Math.max(0, Math.min(500, Math.round(marginV)))
  local.subtitle_y_offset = Math.max(-2000, Math.min(2000, Math.round(yOffset)))
  emit('update:modelValue', getModel())
}

defineExpose({ getModel, patchStickerLayer, patchSubtitlePlacement })
</script>

<style scoped>
.field-full {
  width: 100%;
}
.task-form {
  max-width: 640px;
}
.task-form-panel :deep(.el-collapse) {
  --el-collapse-header-height: 44px;
  border: none;
}
.task-form-panel :deep(.el-collapse-item) {
  margin-bottom: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  overflow: hidden;
  background: #fafbfc;
}
.task-form-panel :deep(.el-collapse-item__header) {
  font-weight: 600;
  font-size: 14px;
  color: #1e293b;
  padding: 0 14px;
  background: linear-gradient(180deg, #f8fafc 0%, #f1f5f9 100%);
  border-bottom: 1px solid #e2e8f0;
}
.task-form-panel :deep(.el-collapse-item__wrap) {
  border-bottom: none;
  background: #fff;
}
.task-form-panel :deep(.el-collapse-item__content) {
  padding: 16px 14px 8px;
}
.task-form-panel :deep(.el-form-item) {
  margin-bottom: 16px;
}
.task-form-panel :deep(.el-form-item__label) {
  color: #475569;
  font-weight: 500;
}
.field-tip {
  width: 100%;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.45;
  color: #64748b;
}
.task-form-panel :deep(.el-divider__text) {
  font-weight: 600;
  color: #334155;
}
.layer-row {
  margin-bottom: 8px;
  padding: 4px 0 8px;
  border-bottom: 1px dashed #e2e8f0;
}
.layer-row:last-of-type {
  border-bottom: none;
}

.sticker-coord-help {
  margin-top: 10px;
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.55;
  color: #475569;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  width: 100%;
  box-sizing: border-box;
}
.sticker-coord-help-title {
  margin: 0 0 6px;
  font-weight: 600;
  color: #334155;
  font-size: 12px;
}
.sticker-coord-help-list {
  margin: 0;
  padding-left: 1.1em;
}
.sticker-coord-help-list li {
  margin-bottom: 4px;
}
.sticker-coord-help-list code {
  font-size: 11px;
  padding: 1px 5px;
  background: #e2e8f0;
  border-radius: 4px;
  color: #0f172a;
}
.asr-lex-hint {
  margin-top: 6px;
}
</style>
