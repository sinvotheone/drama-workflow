<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import { projectsApi, type ProjectSummary } from '../api/projects'
import NewProjectDialog from '../components/projects/NewProjectDialog.vue'

const projects = ref<ProjectSummary[]>([])
const creating = ref(false)
const loading = ref(true)
const error = ref('')

const managing = ref<ProjectSummary>()
const mode = ref<'rename' | 'delete'>('rename')
const title = ref('')
const dialog = ref<HTMLDialogElement>()
const saving = ref(false)
const manageError = ref('')
const menu = ref<number>()
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric' })

function displayDate(value: string) {
  const date = new Date(value.replace(' ', 'T') + (/[zZ]|[+-]\d{2}:?\d{2}$/.test(value) ? '' : 'Z'))
  return Number.isNaN(date.getTime()) ? '' : dateFormat.format(date)
}

function closeOnBlur(event: FocusEvent) {
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) menu.value = undefined
}

function closeOnEscape(event: KeyboardEvent) {
  if (menu.value === undefined) return
  event.stopPropagation()
  menu.value = undefined
  const trigger = (event.currentTarget as HTMLElement).querySelector('button')
  trigger?.focus()
}

async function open(project: ProjectSummary, action: 'rename' | 'delete') {
  menu.value = undefined
  managing.value = project
  mode.value = action
  title.value = project.title
  manageError.value = ''
  await nextTick()
  dialog.value?.showModal()
}

async function save() {
  const project = managing.value
  if (!project || saving.value) return
  saving.value = true
  manageError.value = ''
  try {
    if (mode.value === 'rename') {
      const updated = await projectsApi.rename(project.id, title.value)
      projects.value = projects.value.map(p => p.id === project.id ? updated : p)
    } else {
      await projectsApi.remove(project.id)
      projects.value = projects.value.filter(p => p.id !== project.id)
    }
    dialog.value?.close()
  } catch (e) {
    manageError.value = e instanceof Error ? e.message : '操作失败'
  } finally { saving.value = false }
}

onMounted(async () => {
  try {
    projects.value = await projectsApi.list()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取项目'
  } finally {
    loading.value = false
  }
})

function onSaved(project: ProjectSummary) {
  creating.value = false
  projects.value.unshift(project)
  error.value = ''
}
</script>

<template>
  <main class="project-page projects-view" aria-labelledby="projects-title">
    <header class="projects-heading">
      <h1 id="projects-title">项目</h1>
      <button class="primary-button" type="button" :disabled="loading" @click="creating = true">＋ 新建项目</button>
    </header>

    <p v-if="error" role="alert" class="feedback error">{{ error }}</p>
    <p v-else-if="loading" role="status" class="projects-empty">正在读取项目…</p>
    <section v-else-if="!projects.length" class="projects-empty">
      <p>暂无项目</p>
      <p>新建项目，上传资产卡和分镜提示词。</p>
    </section>
    <ul v-else class="project-grid">
      <li v-for="project in projects" :key="project.id" class="project-tile" :class="{ 'menu-open': menu === project.id }">
        <a class="project-card" :href="'#/projects/' + project.id + '/storyboard'" :aria-label="'打开项目 ' + project.title">
          <div class="project-cover">
            <span class="project-status">已导入</span>
            <span class="project-monogram" aria-hidden="true">{{ Array.from(project.title)[0] }}</span>
          </div>
          <div class="project-info">
            <div class="project-title-row">
              <strong :title="project.title">{{ project.title }}</strong>
              <time :datetime="project.created_at">{{ displayDate(project.created_at) }}</time>
            </div>
            <div class="project-docs">
              <span class="project-filename" :title="project.asset_name">{{ project.asset_name }}</span>
              <span class="project-filename" :title="project.storyboard_name">{{ project.storyboard_name }}</span>
            </div>
          </div>
        </a>
        <div class="project-actions" @focusout="closeOnBlur" @keydown.esc="closeOnEscape">
          <button class="more-project" type="button" :aria-label="'管理项目 ' + project.title"
            :aria-expanded="menu === project.id" :aria-controls="'project-actions-' + project.id"
            @click="menu = menu === project.id ? undefined : project.id">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/>
            </svg>
          </button>
          <div v-if="menu === project.id" :id="'project-actions-' + project.id" class="project-action-popover">
            <button type="button" @click="open(project, 'rename')">编辑项目</button>
            <button type="button" class="danger" @click="open(project, 'delete')">删除项目</button>
          </div>
        </div>
      </li>
    </ul>

    <dialog ref="dialog" class="project-dialog" aria-labelledby="manage-title"
      @cancel="saving && $event.preventDefault()">
      <form v-if="managing" @submit.prevent="save">
        <h2 id="manage-title">{{ mode === 'rename' ? '编辑项目' : '删除项目' }}</h2>
        <label v-if="mode === 'rename'" class="field">项目名称
          <input v-model.trim="title" maxlength="160" required autofocus :disabled="saving">
        </label>
        <p v-else>确定删除「{{ managing.title }}」？项目及其编辑记录和任务记录将从工作台移除，无法在应用内恢复。磁盘上的项目文件会保留。</p>
        <p v-if="manageError" role="alert" class="project-error">{{ manageError }}</p>
        <div class="form-actions">
          <button type="button" class="secondary-button" :disabled="saving" @click="dialog?.close()">取消</button>
          <button v-if="mode === 'rename'" class="project-submit" :disabled="saving || !title.trim()">保存名称</button>
          <button v-else class="project-submit danger-submit" :disabled="saving">确认删除项目</button>
        </div>
      </form>
    </dialog>
    <NewProjectDialog v-if="creating" @close="creating = false" @saved="onSaved" />
  </main>
</template>

<style scoped>
.danger { color:#a33535; }
.danger-submit { background:#a33535; border-color:#a33535; }
.danger-submit:hover:not(:disabled) { background:#862929; }
form p { line-height:1.75; overflow-wrap:anywhere; }
</style>
