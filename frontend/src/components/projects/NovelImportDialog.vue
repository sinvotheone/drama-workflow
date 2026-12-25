<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { projectsApi, type NovelPreview, type ProjectSummary } from '../../api/projects'
import ChapterPreview from './ChapterPreview.vue'

const emit = defineEmits<{ close: []; saved: [project: ProjectSummary] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const preview = ref<NovelPreview>()
const sourceName = ref('')
const projectTitle = ref('')
const error = ref('')
const pending = ref(false)
const selection = ref(0)

const methodLabels = {
  heading: '已按章节标题切分',
  number: '已按连续编号切分',
  plain: '未识别到章节标题，可在预览中手动拆分',
}

onMounted(() => dialog.value?.showModal())

async function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  error.value = ''
  if (!/\.txt$/i.test(file.name)) {
    error.value = '请选择 TXT 小说文件。'
    return
  }
  if (file.size > 16 * 1024 * 1024) {
    error.value = 'TXT 文件大小不能超过 16 MB。'
    return
  }
  pending.value = true
  try {
    preview.value = await projectsApi.preview(file)
    sourceName.value = file.name
    projectTitle.value = file.name.replace(/\.txt$/i, '').trim().slice(0, 160) || '未命名小说'
    selection.value++
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取 TXT'
  } finally {
    pending.value = false
  }
}

async function save() {
  const novel = preview.value
  if (!novel || pending.value) return
  error.value = ''
  if (!novel.chapters.every(chapter => chapter.title.trim())) {
    error.value = '请补全所有章节标题。'
    return
  }
  pending.value = true
  try {
    const project = await projectsApi.create({
      title: projectTitle.value, source_name: sourceName.value, source: novel.source,
      encoding: novel.encoding, chapters: novel.chapters,
    })
    emit('saved', project)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '导入失败'
  } finally {
    pending.value = false
  }
}

function close() {
  if (!pending.value) emit('close')
}
</script>

<template>
  <dialog ref="dialog" class="novel-dialog" :class="{ 'novel-dialog-preview': preview }"
    aria-labelledby="novel-dialog-title" @cancel.prevent="close">
    <header class="novel-dialog-heading">
      <div>
        <h2 id="novel-dialog-title">导入小说</h2>
        <p v-if="sourceName">{{ sourceName }} · {{ preview?.encoding.toUpperCase() }}</p>
      </div>
      <button type="button" class="secondary-button" :disabled="pending" @click="close">关闭</button>
    </header>

    <form class="novel-dialog-body" @submit.prevent="save">
      <div class="import-controls">
        <input id="novel-file" class="sr-only file-picker" type="file" accept=".txt,text/plain" :disabled="pending" @change="chooseFile">
        <label class="secondary-button file-picker-label" for="novel-file">{{ preview ? '重新选择 TXT' : '选择 TXT 文件' }}</label>
        <label v-if="preview" class="field import-title">
          <span>项目名称</span>
          <input v-model.trim="projectTitle" maxlength="160" required :disabled="pending">
        </label>
      </div>

      <p v-if="pending" class="feedback" role="status">{{ preview ? '正在处理…' : '正在读取原文…' }}</p>
      <p v-else-if="!preview" class="import-hint">支持 UTF-8、UTF-16 和 GB18030，最大 16 MB。</p>
      <p v-if="error" class="feedback error" role="alert">{{ error }}</p>

      <template v-if="preview">
        <p class="import-hint" role="status">{{ methodLabels[preview.method] }}</p>
        <ChapterPreview :key="selection" v-model="preview.chapters" :source="preview.source"
          :disabled="pending" />

        <div class="form-actions">
          <span class="import-count">{{ preview.chapters.length }} 章</span>
          <button class="primary-button" :disabled="pending">{{ pending ? '正在保存…' : '确认导入' }}</button>
        </div>
      </template>
    </form>
  </dialog>
</template>
