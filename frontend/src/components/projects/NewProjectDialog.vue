<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue'
import { projectsApi, type AssetPreview, type ProjectDocument, type ProjectSummary } from '../../api/projects'

const emit = defineEmits<{ close: []; saved: [project: ProjectSummary] }>()
const dialog = ref<HTMLDialogElement>()
const title = ref('')
const asset = ref<HTMLInputElement>()
const storyboard = ref<HTMLInputElement>()
const saving = ref(false)
const preview = shallowRef<{
  card: ProjectDocument
  prompts: ProjectDocument
  result: AssetPreview
}>()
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

function back() {
  error.value = ''
  preview.value = undefined
}

async function submit() {
  if (saving.value || !title.value.trim()) return
  saving.value = true
  error.value = ''
  try {
    if (preview.value) {
      const { card, prompts } = preview.value
      emit('saved', await projectsApi.create(title.value.trim(), card, prompts))
      return
    }
    const card = await readDocument(asset.value, '资产卡')
    const prompts = await readDocument(storyboard.value, '分镜提示词')
    preview.value = { card, prompts, result: await projectsApi.previewAssets(card) }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '操作失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <dialog ref="dialog" class="project-dialog" :class="{ 'with-preview': preview }" aria-labelledby="new-project-title"
    @cancel.self.prevent="!saving && emit('close')">
    <form @submit.prevent="submit" @input="error = ''">
      <h2 id="new-project-title">{{ preview ? '资产预览' : '新建项目' }}</h2>
      <div v-show="!preview">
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
      </div>
      <section v-if="preview" aria-label="资产卡解析结果">
        <p class="preview-source">{{ title.trim() }} · {{ preview.card.name }}</p>
        <div class="asset-counts" role="status">
          <span>场景 <b>{{ preview.result.counts.scene }}</b></span>
          <span>角色 <b>{{ preview.result.character_count }}</b></span>
          <span>角色状态 <b>{{ preview.result.counts.character }}</b></span>
          <span>道具 <b>{{ preview.result.counts.prop }}</b></span>
        </div>
        <h3>JSON 预览 · {{ preview.result.assets.length }} 条生图提示词</h3>
        <pre tabindex="0" aria-label="资产 JSON">{{ JSON.stringify(preview.result, null, 2) }}</pre>
      </section>
      <p v-if="error" role="alert" class="project-error">{{ error }}</p>
      <div class="form-actions">
        <button type="button" class="secondary-button" :disabled="saving" @click="emit('close')">取消</button>
        <button v-if="preview" type="button" class="secondary-button" :disabled="saving" @click="back">返回修改</button>
        <button type="submit" class="project-submit" :disabled="saving || !title.trim()">
          {{ preview ? (saving ? '创建中…' : '确认创建') : (saving ? '解析中…' : '解析并预览') }}
        </button>
      </div>
    </form>
  </dialog>
</template>
