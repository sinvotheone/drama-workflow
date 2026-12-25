<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { projectsApi, type ProjectSummary } from '../../api/projects'

const emit = defineEmits<{ close: []; saved: [project: ProjectSummary] }>()
const dialog = ref<HTMLDialogElement>()
const title = ref('')
const asset = ref<HTMLInputElement>()
const storyboard = ref<HTMLInputElement>()
const saving = ref(false)
const error = ref('')

onMounted(() => dialog.value?.showModal())

async function readDocument(input: HTMLInputElement | undefined, label: string) {
  const file = input?.files?.[0]
  if (!file || !/\.(md|txt)$/i.test(file.name)) throw new Error('请选择 .md 或 .txt 格式的' + label)
  if (file.size > 16 * 1024 * 1024) throw new Error(label + '不能超过 16 MB')
  let content: string
  try {
    content = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
  } catch {
    throw new Error(label + '读取失败，请选择 UTF-8 编码的文件')
  }
  if (!content.trim() || content.includes('\0')) throw new Error(label + '需要包含有效文本')
  return { name: file.name, content }
}

async function save() {
  if (saving.value || !title.value.trim()) return
  saving.value = true
  error.value = ''
  try {
    const card = await readDocument(asset.value, '资产卡')
    const prompts = await readDocument(storyboard.value, '分镜提示词')
    emit('saved', await projectsApi.create(title.value.trim(), card, prompts))
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建项目失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <dialog ref="dialog" class="project-dialog" aria-labelledby="new-project-title"
    @cancel.self.prevent="!saving && emit('close')">
    <form @submit.prevent="save" @input="error = ''">
      <h2 id="new-project-title">新建项目</h2>
      <label class="field">项目名称
        <input v-model="title" maxlength="160" placeholder="输入项目名称" autofocus required :disabled="saving">
      </label>
      <label class="field">资产卡
        <input ref="asset" type="file" accept=".md,.txt" required :disabled="saving">
      </label>
      <label class="field">分镜提示词
        <input ref="storyboard" type="file" accept=".md,.txt" required :disabled="saving">
      </label>
      <p class="file-note">支持 UTF-8 编码的 .md 和 .txt 文件，每份不超过 16 MB。</p>
      <p v-if="error" role="alert" class="project-error">{{ error }}</p>
      <div class="form-actions">
        <button type="button" class="secondary-button" :disabled="saving" @click="emit('close')">取消</button>
        <button class="project-submit" :disabled="saving || !title.trim()">{{ saving ? '创建中…' : '创建项目' }}</button>
      </div>
    </form>
  </dialog>
</template>
