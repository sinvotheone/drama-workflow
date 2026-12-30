<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { request } from '../api/http'
import { projectsApi, type ProjectSummary } from '../api/projects'

type Kind = 'image' | 'video'
type Action = 'cancel' | 'resume' | 'retry'
interface Job {
  id: number; kind: Kind; project_id: number; project: string; label: string; channel: string | null
  model: string | null; remote_id: string | null; status: string; created_at: string
  error: string | null; retryable: number
}
interface Detail {
  path: string | null; protocol: string | null; status: string; remote_id: string | null
  error: string | null; snapshot: Record<string, unknown>
}
interface Feed { items: Job[]; counts: Record<string, number> }

const filters = [['', '全部'], ['queued', '排队中'], ['active', '执行中'], ['completed', '已完成'],
  ['failed', '失败'], ['paused', '已暂停'], ['cancelled', '已取消']]
const labels: Record<string,string> = {
  queued: '排队中', generating: '生图中', uploading: '上传中', submitting: '提交中', running: '生成中',
  downloading: '下载中', completed: '已完成', failed: '失败', paused: '已暂停', cancelled: '已取消',
}
const actions = { cancel: '取消排队', resume: '继续查询', retry: '重新提交' }
const available = (job: Job): Action | undefined => job.status === 'queued' ? 'cancel' :
  job.status === 'paused' && job.remote_id ? 'resume' : job.retryable ? 'retry' : undefined
const key = (job: Job) => job.kind + '/' + job.id
const endpoint = (job: Job) => '/tasks/' + key(job)
const projects = ref<ProjectSummary[]>([])
const feed = ref<Feed>({ items: [], counts: {} })
const project = ref('')
const kind = ref('')
const status = ref('')
const now = new Date()
const localDate = (date: Date) => {
  const offset = date.getTimezoneOffset() * 60000
  return new Date(date.getTime() - offset).toISOString().slice(0, 16)
}
const dateFrom = ref(localDate(new Date(now.getFullYear(), now.getMonth(), now.getDate())))
const dateTo = ref(localDate(now))
const page = ref(1)
const size = 30
const checked = ref<string[]>([])
const total = computed(() => Object.values(feed.value.counts).reduce((a,b) => a+b, 0))
const count = computed(() => status.value ? feed.value.counts[status.value] ?? 0 : total.value)
const pages = computed(() => Math.max(1, Math.ceil(count.value / size)))
const eligible = computed(() => feed.value.items.filter(available))
const selected = computed(() => eligible.value.filter(j => checked.value.includes(key(j))))
const selectedFor = (action: Action) => selected.value.filter(j => available(j) === action)
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const errors = ref<string[]>([])
const modal = ref<HTMLDialogElement>()
const job = ref<Job>()
const detail = ref<Detail>()
const issue = ref('')
const bridge = window.storageDialog
let timer = 0
let revision = 0
let disposed = false

async function refresh() {
  const version = ++revision
  window.clearTimeout(timer)
  const params = new URLSearchParams({ page: String(page.value), size: String(size) })
  if (project.value) params.set('project', project.value)
  if (kind.value) params.set('kind', kind.value)
  if (status.value) params.set('status', status.value)
  if (dateFrom.value) params.set('date_from', new Date(dateFrom.value).toISOString().replace('T', ' ').slice(0, 19))
  if (dateTo.value) params.set('date_to', new Date(dateTo.value).toISOString().replace('T', ' ').slice(0, 19))
  try {
    const result = await request<Feed>('/tasks?' + params)
    if (version !== revision) return
    feed.value = result
    checked.value = selected.value.map(key)
    error.value = ''
    if (page.value > pages.value) page.value = pages.value
    const current = job.value
    if (modal.value?.open && current && detail.value && !['completed','failed','cancelled','paused'].includes(detail.value.status)) {
      const data = await request<Detail>(endpoint(current))
      if (current === job.value) detail.value = data
    }
  } catch (e) {
    if (version === revision) error.value = e instanceof Error ? e.message : '读取失败'
  } finally {
    if (!disposed && version === revision) {
      loading.value = false
      timer = window.setTimeout(refresh, 3000)
    }
  }
}
watch([project, kind, status, dateFrom, dateTo], () => { page.value = 1 })
watch([project, kind, status, dateFrom, dateTo, page], () => { checked.value = []; refresh() })
onMounted(() => {
  refresh()
  projectsApi.list().then(data => projects.value = data).catch(() => { error.value = '无法读取项目列表' })
})
onUnmounted(() => { disposed = true; revision++; window.clearTimeout(timer) })

async function open(row: Job) {
  job.value = row
  detail.value = undefined
  issue.value = ''
  modal.value?.showModal()
  try {
    const data = await request<Detail>(endpoint(row))
    if (job.value === row) detail.value = data
  } catch { issue.value = '无法读取任务详情' }
}

async function reveal(row: Job) {
  try {
    if (await bridge?.revealTask(row.kind, row.id)) return
  } catch {}
  issue.value = '无法定位文件，请检查文件是否已移动'
}

async function run(action: Action, rows: Job[]) {
  if (!rows.length || busy.value) return
  if (action === 'retry' && !window.confirm('按原始参数重新提交 ' + rows.length + ' 个任务？将创建新任务，可能再次计费。请先核对渠道记录，尤其是超时或提交结果未知的任务。')) return
  if (action === 'cancel' && !window.confirm('取消 ' + rows.length + ' 个排队任务？已开始的请求会继续执行。')) return
  busy.value = true
  errors.value = []
  let done = 0
  try {
    for (const row of rows) {
      notice.value = actions[action] + ' · ' + (done + errors.value.length + 1) + ' / ' + rows.length
      try {
        await request(endpoint(row) + '/' + action, 'POST')
        done++
      } catch (e) {
        errors.value.push(row.project + ' · ' + row.label + ' · ' + (e instanceof Error ? e.message : '操作失败'))
      }
    }
    notice.value = actions[action] + ' · 成功 ' + done + ' 项'
    checked.value = []
    await refresh()
  } finally { busy.value = false }
}
const time = (s: string) => new Date(s.replace(' ', 'T') + 'Z').toLocaleString('zh-CN', { hour12: false })
</script>

<template>
  <main class="tasks">
    <header>
      <div><h1>任务中心</h1><p>查看各项目的图片与视频任务，每 3 秒自动刷新</p></div>
      <div class="controls">
        <label class="date-range">
          <input v-model="dateFrom" type="datetime-local" aria-label="开始时间">
          <span>～</span>
          <input v-model="dateTo" type="datetime-local" aria-label="结束时间">
        </label>
        <select v-model="project" aria-label="筛选项目">
          <option value="">全部项目</option>
          <option v-for="p in projects" :key="p.id" :value="String(p.id)">{{ p.title }}</option>
        </select>
        <select v-model="kind" aria-label="任务类型">
          <option value="">全部类型</option><option value="image">图片</option><option value="video">视频</option>
        </select>
        <button @click="refresh">刷新</button>
      </div>
    </header>
    <section class="list">
      <nav aria-label="任务状态">
        <button v-for="[value, title] in filters" :key="value" :aria-pressed="status === value" @click="status = value">
          {{ title }} <b>{{ value ? feed.counts[value] ?? 0 : total }}</b>
        </button>
      </nav>
      <div class="tools">
        <label><input type="checkbox" aria-label="全选本页可操作任务" :disabled="!eligible.length || busy"
          :checked="!!selected.length && selected.length === eligible.length"
          :indeterminate="!!selected.length && selected.length < eligible.length"
          @change="checked = selected.length === eligible.length ? [] : eligible.map(key)">已选 {{ selected.length }}</label>
        <button v-for="(text, action) in actions" :key="action" :disabled="busy || !selectedFor(action).length"
          @click="run(action, selectedFor(action))">{{ text }}{{ selectedFor(action).length ? ' (' + selectedFor(action).length + ')' : '' }}</button>
        <span role="status">{{ notice }}</span>
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <details v-if="errors.length" open><summary>{{ errors.length }} 项未能处理</summary>
        <p v-for="(e, i) in errors" :key="i" role="alert">{{ e }}</p>
      </details>
      <div class="scroll">
        <table v-if="feed.items.length">
          <thead><tr><th></th><th>任务 / 项目</th><th>渠道 / 模型</th><th>状态</th><th>创建时间 / 任务号</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="row in feed.items" :key="key(row)" :class="{ chosen: checked.includes(key(row)) }">
              <td><input type="checkbox" v-model="checked" :value="key(row)" :disabled="!available(row) || busy" :aria-label="'选择' + row.label"></td>
              <td><div class="name"><span :class="row.kind">{{ row.kind === 'video' ? '视频' : '图片' }}</span>
                <div><strong>{{ row.label }}</strong><small>{{ row.project }}</small></div></div></td>
              <td>{{ row.channel || '未知渠道' }}<small>{{ row.model || '未记录模型' }}</small></td>
              <td><span class="badge" :data-state="row.status">{{ labels[row.status] || row.status }}</span>
                <small v-if="row.error" class="reason" :title="row.error">{{ row.error }}</small></td>
              <td>{{ time(row.created_at) }}<small>#{{ row.id }} {{ row.remote_id }}</small></td>
              <td><button class="link" @click="open(row)">{{ row.status === 'completed' ? '预览' : '详情' }}</button>
                <button v-if="available(row)" class="link" :disabled="busy" @click="run(available(row)!, [row])">{{ actions[available(row)!] }}</button></td>
            </tr>
          </tbody>
        </table>
        <p v-else class="empty">{{ loading ? '正在读取任务…' : total || kind || project || status ? '没有符合筛选条件的任务' : '暂无任务，提交生图或视频生成后会显示在这里。' }}</p>
      </div>
      <footer>共 {{ count }} 项 <button :disabled="page <= 1" @click="page--">上一页</button>
        {{ page }} / {{ pages }} <button :disabled="page >= pages" @click="page++">下一页</button>
      </footer>
    </section>
    <dialog ref="modal" aria-label="任务详情" @close="job = undefined; detail = undefined">
      <template v-if="job">
        <header><h2>{{ job.label }} · #{{ job.id }}</h2><button @click="modal?.close()">关闭</button></header>
        <p>{{ job.project }} · {{ job.channel || '未知渠道' }} · {{ job.model || '未记录模型' }}</p>
        <p v-if="issue" role="alert">{{ issue }}</p>
        <template v-if="detail">
          <p>{{ labels[detail.status] }} · {{ time(job.created_at) }} · {{ detail.protocol || '未记录协议' }}</p>
          <p v-if="detail.remote_id">远端任务号　{{ detail.remote_id }}</p>
          <p v-if="detail.error" role="alert">{{ detail.error }}</p>
          <template v-if="detail.path">
            <video v-if="job.kind === 'video'" controls :src="'/api' + endpoint(job) + '/file'"></video>
            <img v-else :src="'/api' + endpoint(job) + '/file'" :alt="job.label">
            <p>{{ detail.path }}</p>
            <button v-if="bridge?.revealTask" @click="reveal(job)">打开所在文件夹</button>
          </template>
          <p v-else-if="detail.status === 'completed'" role="alert">结果文件不存在或已移动</p>
          <h3>生成提示词</h3><pre>{{ detail.snapshot.prompt || '未记录' }}</pre>
          <details><summary>请求参数</summary><pre>{{ JSON.stringify(detail.snapshot, null, 2) }}</pre></details>
          <a :href="'#/projects/' + job.project_id + (job.kind === 'image' ? '/assets' : '/storyboard')">进入项目 →</a>
        </template>
      </template>
    </dialog>
  </main>
</template>

<style scoped>
.tasks { padding: 34px var(--page-gutter) 55px; font-size: 14px; color: #22293c; }
header, .controls, nav, .tools, footer, label, .name { display:flex; align-items:center; gap:10px; }
header, .tools { flex-wrap:wrap; }
header { justify-content:space-between; }
h1,h2,h3,p { margin:0; overflow-wrap:anywhere; }
h1 { font-size:28px; }
p,small { line-height:1.6; color:#677088; }
p { margin:6px 0; }
button,select { padding:8px 13px; background:white; color:inherit; border-radius:8px; border:1px solid #dde0e9; font-size:13px; }
select { max-width:min(35vw,280px); }
.date-range { display:flex; align-items:center; gap:6px; }
.date-range input { width:190px; padding:8px 9px; border:1px solid #dde0e9; border-radius:8px; color:inherit; background:white; }
button:disabled { opacity:.45; }
button:not(:disabled):hover, select:hover { border-color:#8e88ef; color:#5048db; }
.list { background:white; border:1px solid #e1e4ec; border-radius:16px; overflow:hidden; margin-top:18px; }
nav { overflow-x:auto; padding:16px 18px; gap:5px; border-bottom:1px solid #eee; }
nav button { white-space:nowrap; border:none; }
nav b { margin-left:4px; font-variant-numeric:tabular-nums; }
nav [aria-pressed=true] { background:#edeaff; color:#5147ce; font-weight:650; }
.tools,footer { padding:14px 20px; color:#66708a; font-size:13px; }
.tools label { margin-right:10px; }
input { width:16px; height:16px; accent-color:#5147ce; margin:0; }
.scroll { overflow:auto; }
table { border-collapse:collapse; width:100%; min-width:850px; table-layout:fixed; font-size:13px; }
th,td { text-align:left; padding:15px 10px; overflow-wrap:anywhere; border-bottom:1px solid #edf0f4; }
th { color:#626b80; background:#f6f7fa; font-weight:600; padding-block:12px; }
th:first-child, td:first-child { width:46px; padding-left:20px; }
th:nth-child(2) { width:26%; }
th:nth-child(4) { width:16%; }
th:last-child { width:150px; }
tr:hover, tr.chosen { background:#f9f9ff; }
small { display:block; font-size:12px; margin-top:4px; }
.image,.video,.badge { background:#eef2fc; color:#415ba8; padding:5px 8px; font-size:12px; border-radius:6px; flex-shrink:0; white-space:nowrap; }
.video { background:#f1eeff; color:#5844be; }
.badge { display:inline-block; border-radius:14px; padding:4px 10px; }
[data-state=completed] { color:#167357; background:#e4f7ef; }
[data-state=failed] { color:#ae394e; background:#ffebed; }
[data-state=paused] { color:#955614; background:#fff1d9; }
[data-state=cancelled],[data-state=queued] { color:#65708a; background:#eef0f4; }
.reason { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.link,a { border:0; color:#5048db; padding:5px 6px; background:none; }
.empty { text-align:center; padding:70px 15px; border-block:1px solid #eee; }
footer { justify-content:flex-end; }
dialog { width:min(720px,94vw); padding:24px; max-height:90dvh; border:none; border-radius:16px; color:inherit; }
dialog::backdrop { background:#141a3066; }
dialog header { margin-bottom:12px; }
dialog h3 { margin-top:20px; font-size:15px; }
img,video { display:block; width:100%; max-height:48dvh; object-fit:contain; background:#151820; margin:14px 0; border-radius:10px; }
pre { background:#f5f6fa; border-radius:10px; padding:14px; white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; line-height:1.7; user-select:text; }
[role=alert] { color:#ac3547; }
.list > details, .list > p { margin:8px 20px; }
summary { cursor:pointer; }
dialog a { display:inline-block; margin-top:15px; padding-left:0; }
@media(max-width:540px) { .controls { gap:4px; } button,select { padding:7px; } .date-range { width:100%; } .date-range input { min-width:0; width:calc(50% - 12px); } }
</style>
