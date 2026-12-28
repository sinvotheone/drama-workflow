<script setup lang="ts">
import { ref } from 'vue'
import { request } from '../../api/http'

const props = defineProps<{ projectId: number }>()
interface Plan {
  directory: string | null
  ready: { position: number; title: string; task_id: number }[]
  missing: { position: number; title: string; reason: string }[]
}
interface Draft { name: string; path: string; count: number }

const dialog = ref<HTMLDialogElement>()
const plan = ref<Plan>()
const result = ref<Draft>()
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const endpoint = () => '/projects/' + props.projectId + '/jianying'

async function refresh() {
  loading.value = true
  error.value = ''
  plan.value = undefined
  result.value = undefined
  try {
    plan.value = await request<Plan>(endpoint())
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取导出清单'
  } finally {
    loading.value = false
  }
}

function open() {
  dialog.value?.showModal()
  void refresh()
}

async function exportDraft() {
  const selection = plan.value
  if (!selection?.directory || !selection.ready.length || exporting.value) return
  exporting.value = true
  error.value = ''
  try {
    result.value = await request<Draft>(endpoint(), 'POST', {
      directory: selection.directory,
      task_ids: selection.ready.map(item => item.task_id),
      allow_partial: selection.missing.length > 0,
    })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法创建剪映草稿'
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <button type="button" class="secondary-button" @click="open">导出到剪映</button>
  <dialog ref="dialog" class="project-dialog jianying-dialog" aria-labelledby="jianying-export-title"
    @cancel="exporting && $event.preventDefault()">
    <h2 id="jianying-export-title">导出到剪映</h2>
    <p v-if="loading" role="status">正在检查选用视频…</p>
    <template v-else-if="result">
      <p role="status">已创建「{{ result.name }}」，共 {{ result.count }} 个片段。</p>
      <p class="draft-path">{{ result.path }}</p>
      <p>在剪映草稿列表中打开它，即可继续剪辑。</p>
    </template>
    <template v-else-if="plan">
      <p>可导出 {{ plan.ready.length }} / {{ plan.ready.length + plan.missing.length }} 个分镜。</p>
      <p v-if="plan.directory" class="draft-path">草稿目录 · {{ plan.directory }}</p>
      <p v-else>请先前往 <a href="#/settings" @click="dialog?.close()">数据存储设置</a> 配置剪映草稿目录。</p>
      <p v-if="plan.ready.length">当前选用的视频将按分镜顺序放到新草稿的主轨。</p>
      <ul v-if="plan.missing.length" class="missing">
        <li v-for="item in plan.missing" :key="item.position">{{ item.title }} · {{ item.reason }}</li>
      </ul>
    </template>
    <p v-if="error" class="project-error" role="alert">{{ error }}</p>
    <div class="form-actions">
      <button type="button" class="secondary-button" :disabled="exporting" @click="dialog?.close()">
        {{ result ? '完成' : '关闭' }}
      </button>
      <button v-if="error" type="button" class="secondary-button" @click="refresh">重新检查</button>
      <button v-else-if="plan && !result" type="button" class="primary-button"
        :disabled="exporting || !plan.directory || !plan.ready.length" @click="exportDraft">
        {{ exporting ? '正在创建草稿…' : plan.missing.length ? '仅导出已有视频' : '创建剪映草稿' }}
      </button>
    </div>
  </dialog>
</template>

<style scoped>
.jianying-dialog p, .missing { line-height: 1.65; font-size: 14px; }
.draft-path { color: var(--muted); overflow-wrap: anywhere; user-select: text; }
.missing { max-height: 24vh; overflow: auto; padding-left: 22px; color: #925818; }
.jianying-dialog a { color: #5048db; text-decoration: underline; }
</style>
