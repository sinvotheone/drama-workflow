<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { ChapterRange } from '../../api/projects'

const props = defineProps<{
  source: string
  readOnly?: boolean
  disabled?: boolean
  initialIndex?: number
  protectedStarts?: Set<number>
}>()
const chapters = defineModel<ChapterRange[]>({ required: true })
const emit = defineEmits<{ select: [index: number] }>()
const activeIndex = ref(props.initialIndex ?? 0)
const chapter = computed(() => chapters.value[activeIndex.value])
const isProtected = (item?: ChapterRange) => !!item && !!props.protectedStarts?.has(item.start_line)
const lines = computed(() => props.source.split('\n'))
const charOffsets = computed(() => {
  const cumulative = [0]
  for (const line of lines.value) {
    cumulative.push(cumulative[cumulative.length - 1] + Array.from(line.replace(/\s/g, '')).length)
  }
  return cumulative
})
const splitting = ref(false)
const splitLine = ref<number | undefined>()
const error = ref('')
const page = ref(0)
const PAGE_SIZE = 120
const pageCount = computed(() => chapter.value
  ? Math.ceil((chapter.value.end_line - chapter.value.start_line) / PAGE_SIZE)
  : 0)
const pageStart = computed(() => (chapter.value?.start_line ?? 0) + page.value * PAGE_SIZE)
const pageLines = computed(() => lines.value.slice(
  pageStart.value, Math.min(pageStart.value + PAGE_SIZE, chapter.value?.end_line ?? 0),
))
const list = ref<HTMLElement>()
onMounted(() => list.value?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' }))
const preview = ref<HTMLElement | null>(null)

watch(page, () => { if (preview.value) preview.value.scrollTop = 0 })

function count(item: ChapterRange) {
  return (charOffsets.value[item.end_line] - charOffsets.value[item.start_line]).toLocaleString('zh-CN')
}

function select(index: number) {
  activeIndex.value = index
  emit('select', index)
  page.value = 0
  if (preview.value) preview.value.scrollTop = 0
  splitting.value = false
  error.value = ''
}

function rename(event: Event) {
  const title = (event.target as HTMLInputElement).value
  chapters.value = chapters.value.map((item, index) => index === activeIndex.value ? { ...item, title } : item)
}

function mergeNext() {
  const index = activeIndex.value
  const next = chapters.value[index + 1]
  if (!next || !chapter.value || isProtected(chapter.value) || isProtected(next)) return
  const result = [...chapters.value]
  result.splice(index, 2, { ...chapter.value, end_line: next.end_line })
  chapters.value = result
  select(index)
}

function startSplit() {
  if (!chapter.value || isProtected(chapter.value)) return
  splitLine.value = Math.floor((chapter.value.start_line + chapter.value.end_line) / 2) + 1
  splitting.value = true
  error.value = ''
}

function split() {
  if (props.disabled || isProtected(chapter.value)) return
  const current = chapter.value
  const boundary = Number(splitLine.value) - 1
  if (!current || !Number.isInteger(boundary) || boundary <= current.start_line || boundary >= current.end_line) {
    error.value = '请选择本章开头和结尾之间的一行。'
    return
  }
  if (!lines.value.slice(current.start_line, boundary).some(line => line.trim())
    || !lines.value.slice(boundary, current.end_line).some(line => line.trim())) {
    error.value = '拆分后的两段都需要有内容。'
    return
  }
  const index = activeIndex.value
  const result = [...chapters.value]
  result.splice(index, 1, { ...current, end_line: boundary }, {
    ...current, title: current.title.slice(0, 157) + '（续）', start_line: boundary,
  })
  chapters.value = result
  select(index + 1)
}
</script>

<template>
  <div class="chapter-preview">
    <section class="chapter-sidebar" aria-label="章节列表">
      <div class="chapter-sidebar-heading">
        <strong>章节</strong><span>{{ chapters.length }} 章</span>
      </div>
      <div ref="list" class="chapter-list">
        <button v-for="(item, index) in chapters" :key="item.start_line" type="button"
          :aria-current="index === activeIndex ? 'true' : undefined" :disabled="disabled" @click="select(index)">
          <span>{{ item.title || '未命名' }}</span><small>{{ count(item) }} 字{{ isProtected(item) ? ' · 有草稿' : '' }}</small>
        </button>
      </div>
    </section>

    <section v-if="chapter" class="chapter-body" aria-label="原文预览">
      <header class="chapter-toolbar">
        <label v-if="!readOnly" class="chapter-title">
          <span class="sr-only">章节标题</span>
          <input :value="chapter.title" maxlength="160" required :disabled="disabled" @input="rename">
        </label>
        <strong v-else class="chapter-read-title">{{ chapter.title }}</strong>

        <div v-if="!readOnly" class="chapter-actions">
          <button class="secondary-button" type="button" :disabled="disabled || isProtected(chapter) || chapter.end_line - chapter.start_line < 2" @click="startSplit">拆分本章</button>
          <button class="secondary-button" type="button" :disabled="disabled || isProtected(chapter) || isProtected(chapters[activeIndex + 1]) || activeIndex >= chapters.length - 1" @click="mergeNext">与下一章合并</button>
        </div>
      </header>

      <div v-if="splitting" class="split-controls">
        <label>新章起始行
          <input v-model.number="splitLine" type="number" :disabled="disabled" :min="chapter.start_line + 2" :max="chapter.end_line">
        </label>
        <button class="primary-button" type="button" :disabled="disabled" @click="split">确认拆分</button>
        <button class="secondary-button" type="button" @click="splitting = false; error = ''">取消</button>
      </div>
      <p v-if="error" class="feedback error" role="alert">{{ error }}</p>

      <div ref="preview" class="chapter-lines" tabindex="0" aria-label="章节正文">
        <div v-for="(line, index) in pageLines" :key="pageStart + index" class="chapter-line">
          <button v-if="splitting && pageStart + index > chapter.start_line"
            :aria-label="'从第 ' + (pageStart + index + 1) + ' 行拆分'"
            :aria-pressed="splitLine === pageStart + index + 1" type="button" :disabled="disabled"
            @click="splitLine = pageStart + index + 1">{{ pageStart + index + 1 }}</button>
          <span v-else class="chapter-line-number" aria-hidden="true">{{ pageStart + index + 1 }}</span>
          <span class="chapter-line-text">{{ line }}</span>
        </div>
      </div>
      <div v-if="pageCount > 1" class="chapter-pagination">
        <button type="button" class="secondary-button" :disabled="page === 0" @click="page--">上一页</button>
        <span>{{ page + 1 }} / {{ pageCount }}</span>
        <button type="button" class="secondary-button" :disabled="page + 1 >= pageCount" @click="page++">下一页</button>
      </div>
    </section>
  </div>
</template>
