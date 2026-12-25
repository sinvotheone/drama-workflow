<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { settingsApi, type PromptDraft, type PromptStage, type PromptTemplate } from '../../api/settings'

const props = defineProps<{ initialStage?: PromptStage }>()
const stages = [
  { id: 'rewrite', label: '小说转剧本' },
  { id: 'assets', label: '剧本提资产' },
  { id: 'storyboard', label: '剧本转分镜' },
] as const
const templates = ref<PromptTemplate[]>([])
const activeId = ref<number | null>(null)
const emptyDraft = (): PromptDraft => ({ name: '', stage: props.initialStage ?? 'rewrite', content: '' })
const draft = ref<PromptDraft>(emptyDraft())
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const matchingTemplates = computed(() => templates.value.filter(template => template.stage === draft.value.stage))

function openTemplate(template?: PromptTemplate) {
  activeId.value = template?.id ?? null
  draft.value = template
    ? { name: template.name, stage: template.stage, content: template.content }
    : { ...emptyDraft(), stage: draft.value.stage }
  error.value = ''
  notice.value = ''
}

function changeStage(event: Event) {
  const stage = (event.target as HTMLSelectElement).value as PromptDraft['stage']
  draft.value.stage = stage
  openTemplate(templates.value.find(template => template.stage === stage))
}

function duplicate() {
  activeId.value = null
  draft.value.name = draft.value.name.slice(0, 95) + '（副本）'
  error.value = ''
  notice.value = ''
}

onMounted(async () => {
  try {
    templates.value = await settingsApi.prompts()
    openTemplate(props.initialStage ? matchingTemplates.value[0] : templates.value[0])
  } catch {
    error.value = '无法读取提示词，请检查本地服务后刷新页面。'
  } finally {
    loading.value = false
  }
})

async function remove() {
  const id = activeId.value
  if (id === null || !window.confirm('删除这份提示词版本？')) return
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    await settingsApi.deletePrompt(id)
    templates.value = templates.value.filter(template => template.id !== id)
    openTemplate(matchingTemplates.value[0])
    notice.value = '提示词已删除'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
  } finally {
    saving.value = false
  }
}

async function save() {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const saved = activeId.value === null
      ? await settingsApi.createPrompt(draft.value)
      : await settingsApi.savePrompt(activeId.value, draft.value)
    templates.value = [...templates.value.filter(template => template.id !== saved.id), saved]
      .sort((a, b) => a.id - b.id)
    openTemplate(saved)
    notice.value = '提示词已保存'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="settings-panel" aria-labelledby="prompts-heading">
    <div class="panel-heading">
      <h2 id="prompts-heading">提示词库</h2>
      <p>为每个制作阶段保存多个版本，方便按项目选择。</p>
    </div>

    <form class="panel-form prompt-form" @submit.prevent="save">
      <fieldset :disabled="loading || saving">
        <div class="field-grid">
          <label class="field">
            <span>制作阶段</span>
            <select :value="draft.stage" @change="changeStage">
              <option v-for="stage in stages" :key="stage.id" :value="stage.id">{{ stage.label }}</option>
            </select>
          </label>
          <label class="field">
            <span>提示词版本</span>
            <select :value="activeId ?? ''" @change="openTemplate(templates.find(item => item.id === Number(($event.target as HTMLSelectElement).value)))">
              <option value="">新建版本</option>
              <option v-for="item in matchingTemplates" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
          </label>
        </div>
        <label class="field">
          <span>版本名称</span>
          <input v-model.trim="draft.name" maxlength="100" placeholder="例如 导演版 v2" required>
        </label>
        <label class="field">
          <span>System Prompt</span>
          <textarea v-model="draft.content" rows="12" placeholder="粘贴本阶段的系统提示词" required spellcheck="false"></textarea>
        </label>
      </fieldset>

      <p v-if="error" role="alert" class="feedback error">{{ error }}</p>
      <div class="form-actions">
        <button v-if="activeId !== null" class="secondary-button remove-button" type="button" :disabled="saving" @click="remove">删除版本</button>
        <span v-if="notice" role="status" class="feedback">{{ notice }}</span>
        <button v-if="activeId !== null" class="secondary-button" type="button" :disabled="saving" @click="duplicate">创建副本</button>
        <button class="primary-button" :disabled="loading || saving">{{ saving ? '正在保存…' : '保存提示词' }}</button>
      </div>
    </form>
  </section>
</template>
