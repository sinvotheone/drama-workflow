<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, ref, watch } from 'vue'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ src: string; alt: string; enabled: boolean }>()
const source = ref<HTMLImageElement>()
const preview = ref<HTMLCanvasElement>()
let timer: number | undefined

function hide() {
  window.clearTimeout(timer)
  window.removeEventListener('scroll', hide, true)
  window.removeEventListener('resize', hide)
  window.removeEventListener('blur', hide)
  const canvas = preview.value
  if (canvas?.matches(':popover-open')) {
    canvas.hidePopover()
    canvas.width = canvas.height = 0
  }
}

function show() {
  const img = source.value
  const canvas = preview.value
  if (!props.enabled || !img?.naturalWidth || !img.matches(':hover') || !canvas) return
  const rect = img.getBoundingClientRect()
  const gap = 16
  const scale = Math.min(innerWidth * 0.8 / img.naturalWidth, innerHeight * 0.82 / img.naturalHeight)
  const width = img.naturalWidth * scale
  const height = img.naturalHeight * scale
  const right = rect.right + gap
  const left = rect.left - gap - width
  const x = right + width <= innerWidth - gap ? right : left >= gap ? left : (innerWidth - width) / 2
  const y = Math.max(gap, Math.min(innerHeight - height - gap, rect.top + (rect.height - height) / 2))

  // Reuse the decoded image, including when the current version changes on disk.
  const density = Math.min(devicePixelRatio, 1 / scale)
  canvas.width = Math.round(width * density)
  canvas.height = Math.round(height * density)
  canvas.getContext('2d')?.drawImage(img, 0, 0, canvas.width, canvas.height)
  Object.assign(canvas.style, { left: x + 'px', top: y + 'px', width: width + 'px', height: height + 'px' })
  canvas.showPopover()
  window.addEventListener('scroll', hide, true)
  window.addEventListener('resize', hide)
  window.addEventListener('blur', hide)
}

function schedule() {
  hide()
  if (props.enabled && source.value?.matches(':hover')) timer = window.setTimeout(show, 220)
}

watch(() => [props.enabled, props.src], hide)
onBeforeUnmount(hide)
onDeactivated(hide)
</script>

<template>
  <img ref="source" v-bind="$attrs" :src="src" :alt="alt" draggable="false"
    @load="schedule" @mouseenter="schedule" @mouseleave="hide" @pointerdown="hide">
  <canvas ref="preview" popover="manual" aria-hidden="true" width="0" height="0"></canvas>
</template>

<style scoped>
canvas {
  position: fixed; inset: auto; margin: 0; padding: 0; border: none; pointer-events: none;
  background: white; outline: 2px solid #91bffa; box-shadow: 0 12px 48px #10183045;
}
canvas::backdrop { pointer-events: none; background: transparent; }
</style>
