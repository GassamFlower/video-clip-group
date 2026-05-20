<template>
  <div class="phone-preview-shell">
    <div class="preview-header-card">
      <span class="live-pill" aria-hidden="true">
        <span class="live-dot" />
        实时
      </span>
      <div class="preview-header-text">
        <span class="preview-title">抖音竖屏 9:16</span>
        <span class="preview-meta">1080 × 1920 · 安全区与字幕贴片示意</span>
      </div>
    </div>
    <div class="phone-outer" ref="outerRef">
      <div class="phone-frame">
        <div class="phone-notch" aria-hidden="true" />
        <div ref="screenRef" class="phone-screen" :style="screenStyle">
          <div class="checkerboard" />

          <div class="safe-top" :style="safeTopStyle">
            <span class="safe-label">顶部安全区（约 220px）</span>
          </div>
          <div class="safe-bottom" :style="safeBottomStyle">
            <span class="safe-label">底部安全区（约 320px）</span>
          </div>

          <div class="video-area-label">画面区（示意）</div>

          <div
            v-if="config.subtitle_mode !== 'none'"
            ref="subtitleRef"
            class="subtitle-preview"
            :class="{ 'subtitle-preview--draggable': true }"
            :style="subtitleBoxStyle"
            title="拖动调整字幕位置（自动同步到左侧 字幕位置/边距/Y偏移）"
            @pointerdown="onSubtitlePointerDown"
            @pointermove="onSubtitlePointerMove"
            @pointerup="onSubtitlePointerUp"
            @pointercancel="onSubtitlePointerUp"
          >
            <span class="subtitle-text" :style="subtitleTextStyle">抖音竖屏字幕预览 · 示例文案 123</span>
          </div>

          <div v-if="config.subtitle_mode !== 'none'" class="guide-pill" :style="guideInfoStyle">
            {{ config.subtitle_position }} · 边距 {{ config.subtitle_margin_v }}px · Y偏移 {{ config.subtitle_y_offset }}px
          </div>

          <div
            v-for="(layer, idx) in visibleStickerLayers"
            :key="idx"
            class="sticker-layer"
            :class="{ 'sticker-layer--draggable': stickerLayerIndex(layer) >= 0 }"
            :style="stickerLayerStyle(layer)"
            title="拖动调整位置（左侧将切换为「自定义」并写入 X/Y）"
            @pointerdown="onStickerPointerDown($event, layer)"
            @pointermove="onStickerPointerMove($event, layer)"
            @pointerup="onStickerPointerUp($event, layer)"
            @pointercancel="onStickerPointerUp($event, layer)"
          >
            <img
              :src="stickerSrc(layer.file)"
              :style="stickerImgStyle(layer)"
              alt=""
              draggable="false"
              @load="onStickerLoad(layer.file, $event)"
              @error="onStickerError(layer.file, layer)"
            />
          </div>

          <div
            v-for="(err, idx) in stickerErrors"
            :key="'err-' + idx"
            class="sticker-error"
            :style="stickerErrorStyle(err.layer)"
          >
            {{ err.file }} 未加载
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import type { StickerLayer, TaskCreate } from '@/api/types'

const props = defineProps<{ config: TaskCreate }>()
const emit = defineEmits<{
  (e: 'sticker-position', payload: { index: number; x: string; y: string }): void
  (e: 'subtitle-position', payload: { position: 'top' | 'center' | 'bottom'; margin_v: number; y_offset: number }): void
}>()

const outerRef = ref<HTMLElement | null>(null)
const screenRef = ref<HTMLElement | null>(null)
const subtitleRef = ref<HTMLElement | null>(null)
/** 贴片拖动：抓取点相对贴片左上角的显示像素偏移 */
const stickerDrag = ref<{ index: number; grabDx: number; grabDy: number } | null>(null)
/** 字幕拖动：抓取点相对字幕框左上角显示像素偏移 */
const subtitleDrag = ref<{ grabDy: number; subtitleHeightPx: number } | null>(null)
const stickerSizes = reactive<Record<string, { w: number; h: number }>>({})
const stickerErrors = reactive<{ file: string; layer: StickerLayer }[]>([])

const PHONE_W = 1080
const PHONE_H = 1920
const SAFE_TOP_PX = 220
const SAFE_BOTTOM_PX = 320

const containerWidth = ref(280)
const containerHeight = ref(500)

let resizeObserver: ResizeObserver | null = null

onMounted(() => {
  queueMicrotask(() => {
    const el = outerRef.value
    if (!el || typeof ResizeObserver === 'undefined') return
    resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect
        containerWidth.value = Math.max(200, width)
        containerHeight.value = Math.max(200, height)
      }
    })
    resizeObserver.observe(el)
  })
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})

watch(
  () => props.config.sticker_layers,
  () => {
    stickerErrors.splice(0, stickerErrors.length)
  },
  { deep: true },
)

const phoneScale = computed(() => {
  const cw = containerWidth.value
  const ch = containerHeight.value
  return Math.min(cw / PHONE_W, ch / PHONE_H)
})

const screenStyle = computed<CSSProperties>(() => ({
  width: `${PHONE_W * phoneScale.value}px`,
  height: `${PHONE_H * phoneScale.value}px`,
}))

const safeTopStyle = computed<CSSProperties>(() => ({
  height: `${SAFE_TOP_PX * phoneScale.value}px`,
}))
const safeBottomStyle = computed<CSSProperties>(() => ({
  height: `${SAFE_BOTTOM_PX * phoneScale.value}px`,
}))

function normalizeColor(raw: string, fallback: string): string {
  const v = (raw || '').replace('#', '').toUpperCase()
  if (v.length >= 6 && /^[0-9A-F]{6}$/i.test(v.slice(0, 6))) return '#' + v.slice(0, 6)
  return '#' + fallback
}

function clamp(n: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, n))
}

/** 预览内钳制极端 Y 偏移，避免字幕跑出画布（与真实合成参数无关） */
const subtitleBoxStyle = computed<CSSProperties>(() => {
  const sc = phoneScale.value
  const margin = Math.max(0, Math.min(400, props.config.subtitle_margin_v || 25)) * sc
  const yOff = (props.config.subtitle_y_offset || 0) * sc
  const pos = (props.config.subtitle_position || 'bottom').toLowerCase()
  const H = PHONE_H * sc
  const base: CSSProperties = {
    position: 'absolute',
    left: '0',
    right: '0',
    textAlign: 'center',
    zIndex: '10',
    pointerEvents: 'auto',
  }
  if (pos === 'top') {
    const t = clamp(margin + yOff, 10, H * 0.42)
    return { ...base, top: `${t}px`, bottom: 'auto', transform: 'none' }
  }
  if (pos === 'center') {
    const center = H / 2 + yOff
    const t = clamp(center, H * 0.18, H * 0.82)
    return { ...base, top: `${t}px`, bottom: 'auto', transform: 'translateY(-50%)' }
  }
  const rawTop = H - margin + yOff
  const t = clamp(rawTop, H * 0.38, H - 12)
  return { ...base, top: `${t}px`, bottom: 'auto', transform: 'translateY(-100%)' }
})

const subtitleTextStyle = computed<CSSProperties>(() => {
  const fill = normalizeColor(props.config.primary_color, 'FFFFFF')
  const stroke = normalizeColor(props.config.outline_color, '000000')
  const fontSize = Math.max(8, (props.config.font_size || 24) * phoneScale.value)
  const strokePx = Math.max(1, Math.round(2 * phoneScale.value))
  const shadows: string[] = []
  for (const dx of [-strokePx, 0, strokePx]) {
    for (const dy of [-strokePx, 0, strokePx]) {
      if (dx === 0 && dy === 0) continue
      shadows.push(`${dx}px ${dy}px 0 ${stroke}`)
    }
  }
  return {
    fontFamily: props.config.font_name || '"Microsoft YaHei", SimHei, "PingFang SC", sans-serif',
    fontSize: `${fontSize}px`,
    fontWeight: 'bold',
    color: fill,
    textShadow: shadows.join(','),
    lineHeight: '1.25',
    whiteSpace: 'nowrap',
  }
})

const guideInfoStyle = computed<CSSProperties>(() => {
  const sc = phoneScale.value
  return {
    position: 'absolute',
    left: '50%',
    transform: 'translateX(-50%)',
    bottom: `${(SAFE_BOTTOM_PX + 10) * sc}px`,
    zIndex: '11',
    pointerEvents: 'none',
    fontSize: `${Math.max(8, 9 * sc)}px`,
  }
})

function evalOverlayExpr(expr: string, W: number, H: number, w: number, h: number): number {
  const s = (expr || '').trim().replace(/\s/g, '')
  if (!s) return 0
  const replaced = s
    .replace(/W/g, String(W))
    .replace(/H/g, String(H))
    .replace(/w/g, String(w))
    .replace(/h/g, String(h))
  if (!/^[0-9+\-*/().]+$/.test(replaced)) return 0
  try {
    return Number(Function(`"use strict"; return (${replaced})`)()) || 0
  } catch {
    return 0
  }
}

/** 与后端 task_core._apply_sticker_preset 保持一致，保证预览与成片位置一致 */
const STICKER_PRESET_XY: Record<string, [string, string]> = {
  top_left: ['10', '10'],
  top_right: ['W-w-10', '10'],
  bottom_left: ['10', 'H-h-10'],
  bottom_right: ['W-w-10', 'H-h-10'],
  center: ['(W-w)/2', '(H-h)/2'],
}

function resolvedOverlayXY(layer: StickerLayer): { xExpr: string; yExpr: string } {
  const preset = (layer.preset || 'custom').toLowerCase()
  if (preset !== 'custom' && STICKER_PRESET_XY[preset]) {
    const [xExpr, yExpr] = STICKER_PRESET_XY[preset]
    return { xExpr, yExpr }
  }
  return {
    xExpr: layer.x || '0',
    yExpr: layer.y || '0',
  }
}

function adjustedYExprForSubtitle(yExpr: string, fontSize: number): string {
  if (!props.config.sticker_avoid_subtitle) return yExpr
  const pos = (props.config.subtitle_position || 'bottom').toLowerCase()
  const margin = Math.max(0, props.config.subtitle_margin_v || 25)
  const safePadding = Math.max(0, props.config.sticker_avoid_padding || 12)
  const band = Math.round(fontSize * 2) + safePadding
  if (pos === 'bottom') {
    const m = /^\s*H-h(?:\s*-\s*(\d+))?\s*$/i.exec(yExpr || '')
    if (!m) return yExpr
    const cur = Number(m[1] || 0)
    const target = margin + band
    return cur >= target ? yExpr : `H-h-${target}`
  }
  if (pos === 'top') {
    const m = /^\s*(\d+)\s*$/.exec(yExpr || '')
    if (!m) return yExpr
    const cur = Number(m[1] || 0)
    const target = margin + band
    return cur >= target ? yExpr : String(target)
  }
  return yExpr
}

const visibleStickerLayers = computed(() =>
  (props.config.sticker_layers || []).filter((l) => (l.file || '').trim()),
)

function stickerLayerIndex(layer: StickerLayer): number {
  return (props.config.sticker_layers || []).indexOf(layer)
}

function stickerMetrics(layer: StickerLayer) {
  const sizes = stickerSizes[layer.file]
  const iw = sizes ? sizes.w : 108
  const ih = sizes ? sizes.h : 108
  const layerScale = Math.max(0.05, Math.min(10, layer.scale || 1))
  return { iw, ih, layerScale, wVid: iw * layerScale, hVid: ih * layerScale }
}

function stickerSrc(file: string): string {
  return `/api/files/download/stickers/${encodeURIComponent(file)}`
}

function onStickerLoad(file: string, event: Event) {
  const img = event.target as HTMLImageElement
  stickerSizes[file] = { w: img.naturalWidth, h: img.naturalHeight }
  const i = stickerErrors.findIndex((e) => e.file === file)
  if (i >= 0) stickerErrors.splice(i, 1)
}

function onStickerError(file: string, layer: StickerLayer) {
  if (!stickerErrors.some((e) => e.file === file)) {
    stickerErrors.push({ file, layer })
  }
}

function stickerLayerStyle(layer: StickerLayer) {
  const { wVid, hVid } = stickerMetrics(layer)
  const sc = phoneScale.value
  const scaledW = wVid * sc
  const scaledH = hVid * sc
  const { xExpr, yExpr } = resolvedOverlayXY(layer)
  const yExprAdjusted = adjustedYExprForSubtitle(yExpr, props.config.font_size || 24)
  const lx = evalOverlayExpr(xExpr, PHONE_W, PHONE_H, wVid, hVid) * sc
  const ly = evalOverlayExpr(yExprAdjusted, PHONE_W, PHONE_H, wVid, hVid) * sc
  return {
    position: 'absolute',
    left: `${lx}px`,
    top: `${ly}px`,
    width: `${scaledW}px`,
    height: `${scaledH}px`,
    zIndex: '15',
    overflow: 'hidden',
    pointerEvents: 'auto',
    touchAction: 'none',
    userSelect: 'none',
  } as CSSProperties
}

function onStickerPointerDown(e: PointerEvent, layer: StickerLayer) {
  if (e.button !== 0 || !screenRef.value) return
  const idx = stickerLayerIndex(layer)
  if (idx < 0) return
  e.preventDefault()
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  const rect = screenRef.value.getBoundingClientRect()
  const sc = phoneScale.value
  const { wVid, hVid } = stickerMetrics(layer)
  const { xExpr, yExpr } = resolvedOverlayXY(layer)
  const lx = evalOverlayExpr(xExpr, PHONE_W, PHONE_H, wVid, hVid)
  const ly = evalOverlayExpr(yExpr, PHONE_W, PHONE_H, wVid, hVid)
  const leftPx = lx * sc
  const topPx = ly * sc
  stickerDrag.value = {
    index: idx,
    grabDx: e.clientX - rect.left - leftPx,
    grabDy: e.clientY - rect.top - topPx,
  }
}

function onStickerPointerMove(e: PointerEvent, layer: StickerLayer) {
  if (!stickerDrag.value || !screenRef.value) return
  if (stickerDrag.value.index !== stickerLayerIndex(layer)) return
  e.preventDefault()
  const rect = screenRef.value.getBoundingClientRect()
  const sc = phoneScale.value
  const { wVid, hVid } = stickerMetrics(layer)
  let nx = Math.round((e.clientX - rect.left - stickerDrag.value.grabDx) / sc)
  let ny = Math.round((e.clientY - rect.top - stickerDrag.value.grabDy) / sc)
  nx = clamp(nx, 0, Math.max(0, Math.round(PHONE_W - wVid)))
  ny = clamp(ny, 0, Math.max(0, Math.round(PHONE_H - hVid)))
  emit('sticker-position', { index: stickerDrag.value.index, x: String(nx), y: String(ny) })
}

function onStickerPointerUp(e: PointerEvent, layer: StickerLayer) {
  if (!stickerDrag.value || stickerDrag.value.index !== stickerLayerIndex(layer)) return
  try {
    ;(e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId)
  } catch {
    /* ignore */
  }
  stickerDrag.value = null
}

function stickerImgStyle(_layer: StickerLayer) {
  return {
    width: '100%',
    height: '100%',
    objectFit: 'contain',
    display: 'block',
  } as CSSProperties
}

function stickerErrorStyle(layer: StickerLayer) {
  const sc = phoneScale.value
  const { xExpr, yExpr } = resolvedOverlayXY(layer)
  const lx = evalOverlayExpr(xExpr, PHONE_W, PHONE_H, 108, 108) * sc
  const ly = evalOverlayExpr(yExpr, PHONE_W, PHONE_H, 108, 108) * sc
  return {
    position: 'absolute',
    left: `${lx}px`,
    top: `${ly}px`,
    fontSize: `${Math.max(8, 10 * sc)}px`,
    color: '#f87171',
    zIndex: '16',
    pointerEvents: 'none',
  } as CSSProperties
}

function subtitleVisualTopPx(): number {
  const sc = phoneScale.value
  const margin = Math.max(0, Math.min(500, props.config.subtitle_margin_v || 25))
  const yOff = props.config.subtitle_y_offset || 0
  const pos = (props.config.subtitle_position || 'bottom').toLowerCase()
  const H = PHONE_H
  const subtitleH = subtitleRef.value?.getBoundingClientRect().height || 0
  if (pos === 'top') {
    const t = clamp(margin + yOff, 10 / sc, (H * 0.42) / sc) * sc
    return t
  }
  if (pos === 'center') {
    const center = clamp(H / 2 + yOff, H * 0.18, H * 0.82) * sc
    return center - subtitleH / 2
  }
  const t = clamp(H - margin + yOff, H * 0.38, H - 12 / sc) * sc
  return t - subtitleH
}

function subtitlePlacementFromTop(topPx: number, subtitleHeightPx: number): {
  position: 'top' | 'center' | 'bottom'
  margin_v: number
  y_offset: number
} {
  const sc = phoneScale.value
  const Hpx = PHONE_H * sc
  const centerY = topPx + subtitleHeightPx / 2
  let position: 'top' | 'center' | 'bottom' = 'center'
  if (centerY < Hpx * 0.34) position = 'top'
  else if (centerY > Hpx * 0.66) position = 'bottom'

  const margin = Math.max(0, Math.min(500, props.config.subtitle_margin_v || 25))
  if (position === 'top') {
    const yOffset = Math.round(topPx / sc - margin)
    return { position, margin_v: margin, y_offset: yOffset }
  }
  if (position === 'center') {
    const centerLinePx = topPx + subtitleHeightPx / 2
    const yOffset = Math.round(centerLinePx / sc - PHONE_H / 2)
    return { position, margin_v: margin, y_offset: yOffset }
  }
  const anchorPx = topPx + subtitleHeightPx
  const yOffset = Math.round(anchorPx / sc - (PHONE_H - margin))
  return { position, margin_v: margin, y_offset: yOffset }
}

function onSubtitlePointerDown(e: PointerEvent) {
  if (e.button !== 0 || !screenRef.value || !subtitleRef.value || props.config.subtitle_mode === 'none') return
  e.preventDefault()
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  const rect = screenRef.value.getBoundingClientRect()
  const topPx = subtitleVisualTopPx()
  subtitleDrag.value = {
    grabDy: e.clientY - rect.top - topPx,
    subtitleHeightPx: subtitleRef.value.getBoundingClientRect().height,
  }
}

function onSubtitlePointerMove(e: PointerEvent) {
  if (!subtitleDrag.value || !screenRef.value) return
  e.preventDefault()
  const rect = screenRef.value.getBoundingClientRect()
  const maxTop = rect.height - subtitleDrag.value.subtitleHeightPx
  const topPx = clamp(e.clientY - rect.top - subtitleDrag.value.grabDy, 0, Math.max(0, maxTop))
  emit('subtitle-position', subtitlePlacementFromTop(topPx, subtitleDrag.value.subtitleHeightPx))
}

function onSubtitlePointerUp(e: PointerEvent) {
  if (!subtitleDrag.value) return
  try {
    ;(e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId)
  } catch {
    /* ignore */
  }
  subtitleDrag.value = null
}
</script>

<style scoped>
.phone-preview-shell {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.preview-header-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  background: rgba(255, 255, 255, 0.75);
  backdrop-filter: blur(8px);
  border: 1px solid rgba(226, 232, 240, 0.95);
  border-radius: 12px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}
.live-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: #b45309;
  background: linear-gradient(135deg, #fffbeb 0%, #fef3c7 100%);
  border: 1px solid #fcd34d;
  padding: 4px 10px 4px 8px;
  border-radius: 999px;
}
.live-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ea580c;
  box-shadow: 0 0 0 3px rgba(234, 88, 12, 0.25);
  animation: pulse-dot 1.6s ease-in-out infinite;
}
@keyframes pulse-dot {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.75;
    transform: scale(0.92);
  }
}
.preview-header-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.preview-title {
  font-weight: 700;
  font-size: 15px;
  color: #0f172a;
  letter-spacing: -0.02em;
}
.preview-meta {
  font-size: 11px;
  color: #64748b;
  line-height: 1.35;
}

.phone-outer {
  flex: 1;
  min-height: 300px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 4px 0 8px;
}

.phone-frame {
  position: relative;
  border-radius: 22px;
  padding: 10px 10px 12px;
  background: linear-gradient(160deg, #2d3748 0%, #1a202c 40%, #0d1117 100%);
  border: 1px solid rgba(148, 163, 184, 0.35);
  box-shadow:
    0 0 0 1px rgba(255, 255, 255, 0.06) inset,
    0 20px 40px rgba(0, 0, 0, 0.45),
    0 8px 16px rgba(0, 0, 0, 0.25);
}

.phone-notch {
  position: absolute;
  top: 6px;
  left: 50%;
  transform: translateX(-50%);
  width: 28%;
  max-width: 120px;
  height: 22px;
  background: #0d1117;
  border-radius: 0 0 14px 14px;
  z-index: 5;
  box-shadow: 0 1px 0 rgba(255, 255, 255, 0.06) inset;
}

.phone-screen {
  position: relative;
  border-radius: 16px;
  border: 1px solid rgba(71, 85, 105, 0.65);
  overflow: hidden;
  background: radial-gradient(ellipse 80% 50% at 50% 20%, #1e293b 0%, #0f172a 55%, #020617 100%);
  box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.35) inset;
}

.checkerboard {
  position: absolute;
  inset: 12px;
  background-image:
    linear-gradient(45deg, rgba(30, 41, 59, 0.9) 25%, transparent 25%),
    linear-gradient(-45deg, rgba(30, 41, 59, 0.9) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, rgba(30, 41, 59, 0.9) 75%),
    linear-gradient(-45deg, transparent 75%, rgba(30, 41, 59, 0.9) 75%);
  background-size: 24px 24px;
  background-position: 0 0, 0 12px, 12px -12px, -12px 0;
  background-color: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(100, 116, 139, 0.35);
  border-radius: 8px;
  z-index: 1;
}

.safe-top,
.safe-bottom {
  position: absolute;
  left: 12px;
  right: 12px;
  background: linear-gradient(180deg, rgba(59, 130, 246, 0.12) 0%, rgba(59, 130, 246, 0.04) 100%);
  border: 1px dashed rgba(96, 165, 250, 0.35);
  border-radius: 6px;
  z-index: 2;
  pointer-events: none;
}
.safe-top {
  top: 12px;
}
.safe-bottom {
  bottom: 12px;
}
.safe-label {
  display: block;
  font-size: 9px;
  color: #93c5fd;
  padding: 6px 8px;
  font-weight: 500;
  letter-spacing: 0.02em;
}

.video-area-label {
  position: absolute;
  top: 28px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 9px;
  font-weight: 500;
  color: #94a3b8;
  z-index: 3;
  pointer-events: none;
  padding: 2px 8px;
  border-radius: 6px;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(148, 163, 184, 0.2);
}

.guide-pill {
  padding: 5px 12px;
  border-radius: 999px;
  color: #e2e8f0;
  background: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(6px);
  border: 1px solid rgba(148, 163, 184, 0.25);
  white-space: nowrap;
  max-width: 92%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.subtitle-preview {
  z-index: 10;
  pointer-events: auto;
  touch-action: none;
  user-select: none;
}
.subtitle-preview--draggable {
  cursor: grab;
}
.subtitle-preview--draggable:active {
  cursor: grabbing;
}
.subtitle-text {
  display: inline-block;
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.12);
}

.sticker-layer {
  line-height: 0;
  filter: drop-shadow(0 2px 6px rgba(0, 0, 0, 0.35));
}
.sticker-layer--draggable {
  cursor: grab;
}
.sticker-layer--draggable:active {
  cursor: grabbing;
}
.sticker-error {
  white-space: nowrap;
}
</style>
