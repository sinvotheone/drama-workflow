<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, ref, shallowRef } from 'vue'
import { request } from '../api/http'
import { projectsApi, type Storyboard, type StoryBlock, type ShotRef } from '../api/projects'
import VideoPreview, { type VideoSummary } from '../components/projects/VideoPreview.vue'
import JianyingExport from '../components/projects/JianyingExport.vue'
import VideoPanel from '../components/projects/VideoPanel.vue'
import PreviewImage from '../components/projects/PreviewImage.vue'

const props = defineProps<{ projectId: number }>()
const emit = defineEmits<{ title: [value: string] }>()
const board = ref<Storyboard>()
const error = ref('')
const position = ref(0)
const query = ref('')
const review = ref(false)
const reader = ref<HTMLElement>()
const picker = ref<HTMLDialogElement>()
const target = shallowRef<ShotRef>()
const editor = ref<HTMLDialogElement>()
const promptDraft = ref('')
const customName = ref('')
const search = ref('')
const selection = ref<number[]>([])
const saving = ref(false)
const saveError = ref('')
const creating = ref(false)
const unresolved = (r: ShotRef) => !r.ids.length && !r.manual
const count = (b: StoryBlock) => b.refs.filter(unresolved).length
const blocks = computed(() => board.value?.blocks ?? [])
const pending = computed(() => blocks.value.filter(count).length)
const visible = computed(() => blocks.value.filter(b => (!review.value || count(b)) &&
  (!query.value.trim() || (b.title + b.content).includes(query.value.trim()))))
const current = computed(() => visible.value.find(b => b.position === position.value) ?? visible.value[0])
const assets = computed(() => new Map(board.value?.assets.map(a => [a.id, a])))
const categories = [
  { key: 'custom', title: '自定义参考' },
  { key: 'scene', title: '场景' }, { key: 'character', title: '人物' }, { key: 'extra', title: '群演' },
]
const groups = computed(() => categories.map(c => ({
  ...c, items: current.value?.refs.filter(r => r.kind === c.key) ?? [],
})).filter(c => c.items.length))
const options = computed(() => {
  const r = target.value
  if (!r) return []
  const type = r.kind === 'scene' ? 'scene' : 'character'
  const priority = (id: number) => r.ids.includes(id) ? 0 : r.candidates.includes(id) ? 1 : 2
  return board.value?.assets.filter(a => (r.kind === 'custom' || a.type === type) &&
    [a.code, a.name, a.variant].some(v => v?.toLowerCase().includes(search.value.trim().toLowerCase())))
    .sort((a, b) => priority(a.id) - priority(b.id)) ?? []
})
const image = (id: number) => `/api/projects/${props.projectId}/assets/${id}/image?v=${encodeURIComponent(assets.value.get(id)?.image_path ?? '')}`

async function load() {
  error.value = ''
  try {
    board.value = await projectsApi.storyboard(props.projectId)
    emit('title', board.value.title)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '分镜加载失败'
  }
}

async function createBlock() {
  if (creating.value) return
  creating.value = true
  saveError.value = ''
  try {
    const created = await projectsApi.createStoryBlock(props.projectId)
    await load()
    position.value = created.position
    review.value = false
    query.value = ''
    checked.value.clear()
    await nextTick()
    reader.value?.scrollTo(0, 0)
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '新增分镜失败'
  } finally {
    creating.value = false
  }
}
const checked = ref(new Set<number>())
const batchSelection = ref<StoryBlock[]>([])
const batchPanel = ref<InstanceType<typeof VideoPanel>>()
const issues = ref<string[]>([])
const warning = ref<HTMLDialogElement>()
const stateLabels: Record<string, string> = {
  queued: '排队中', uploading: '上传中', submitting: '提交中', running: '生成中',
  downloading: '下载中', failed: '失败', completed: '已完成', paused: '已暂停', cancelled: '已取消',
}
const summaries = ref<Record<number, VideoSummary>>({})
const states = computed(() => Object.fromEntries(Object.values(summaries.value).map(t => [t.position, t.status])))
const active = (pos: number) => ['queued', 'uploading', 'submitting', 'running', 'downloading'].includes(states.value[pos])
const selectable = computed(() => visible.value.filter(b => !active(b.position)))
const selected = computed(() => selectable.value.filter(b => checked.value.has(b.position)))
const allChecked = computed(() => selected.value.length > 0 && selected.value.length === selectable.value.length)
const progressError = ref('')
let timer: number | undefined
let version = 0

async function refreshProgress() {
  const stamp = ++version
  window.clearTimeout(timer)
  try {
    const rows = await request<VideoSummary[]>(`/projects/${props.projectId}/videos/progress`)
    if (stamp !== version) return
    summaries.value = Object.fromEntries(rows.map(r => [r.position, r]))
    progressError.value = ''
    if (!rows.some(r => active(r.position))) return
  } catch {
    if (stamp !== version) return
    progressError.value = '进度读取失败，正在重试'
  }
  timer = window.setTimeout(refreshProgress, 3000)
}
onActivated(() => { load(); refreshProgress() })
onDeactivated(() => { version++; window.clearTimeout(timer) })

function toggleAll() {
  const clear = allChecked.value
  for (const b of selectable.value) {
    if (clear) checked.value.delete(b.position)
    else checked.value.add(b.position)
  }
}

async function generateBatch() {
  issues.value = []
  for (const b of selected.value) {
    const missing = b.refs.filter(unresolved).map(r => r.label)
    const ids = new Set(b.refs.flatMap(r => r.ids))
    const absent = [...ids].filter(id => !assets.value.get(id)?.image_path && !assets.value.get(id)?.audio_path)
    if (missing.length) issues.value.push(b.title + ' · 待核对：' + missing.join('、'))
    if (absent.length) issues.value.push(b.title + ' · 待生图：' + absent.map(id => assets.value.get(id)?.code ?? id).join('、'))
    if (![...ids].some(id => assets.value.get(id)?.image_path) && !missing.length && !absent.length) issues.value.push(b.title + ' · 请至少绑定一张参考图')
  }
  if (issues.value.length) warning.value?.showModal()
  else {
    batchSelection.value = [...selected.value]
    await nextTick()
    batchPanel.value?.open()
  }
}

function submitted() {
  for (const b of batchSelection.value) checked.value.delete(b.position)
  refreshProgress()
}

function editBlock() {
  if (!current.value) return
  promptDraft.value = current.value.content
  saveError.value = ''
  editor.value?.showModal()
}

async function saveBlock(reset = false) {
  const block = current.value
  if (!block || saving.value) return
  if (reset && !window.confirm('恢复导入时的分镜正文？已添加的自定义参考将保留。')) return
  saving.value = true
  try {
    await projectsApi.saveBlock(props.projectId, block.position, reset ? null : promptDraft.value)
    editor.value?.close()
    position.value = block.position
    await load()
    reader.value?.scrollTo(0, 0)
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '保存失败'
  } finally { saving.value = false }
}

function newReference() {
  choose({ kind: 'custom', label: '', ids: [], manual: true, shots: [], auto: [], candidates: [] })
}

function choose(r: ShotRef) {
  customName.value = r.label
  target.value = r
  selection.value = [...r.ids]
  search.value = saveError.value = ''
  picker.value?.showModal()
}

async function save(ids: number[] | null) {
  const r = target.value
  const block = current.value
  if (!r || !block || saving.value) return
  saving.value = true
  try {
    if (r.kind === 'custom') {
      if (ids === null && !window.confirm('从此分镜移除这项参考？资产库中的素材将保留。')) return
      await projectsApi.bind(props.projectId, block.position, r, ids, ids === null ? r.label : customName.value.trim())
      picker.value?.close()
      await load()
      return
    }
    await projectsApi.bind(props.projectId, block.position, r, ids)
    r.manual = ids !== null
    r.ids = ids ?? r.auto
    picker.value?.close()
    await nextTick()
    if (current.value !== block) reader.value?.scrollTo(0, 0)
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load">重试</button></div>
  <p v-else-if="!board">正在加载分镜…</p>
  <section v-else class="story">
    <div class="bar">
      <h2>分镜工作台</h2><span class="tag">{{ blocks.length }} 个分镜</span>
      <span v-if="pending">{{ pending }} 个分镜待核对</span>
      <span class="file">{{ board.filename }}</span>
      <button class="secondary-button" :disabled="creating" @click="createBlock">{{ creating ? '新增中…' : '＋ 新增分镜' }}</button>
      <JianyingExport v-if="blocks.length" :project-id="projectId" />
      <VideoPanel v-if="current" @submitted="refreshProgress" :key="current.position" :block="current" :active="active(current.position)" :assets="assets" :project-id="projectId" />
    </div>
    <p v-if="saveError && !editor?.open" role="alert">{{ saveError }}</p>
    <div v-if="blocks.length" class="batch">
      <button class="secondary-button" :disabled="!selectable.length" @click="toggleAll">
        {{ allChecked ? '取消全选' : '全选' }}{{ review || query.trim() ? '当前结果' : '' }}
      </button>
      <span>已选 {{ selected.length }} 个分镜</span>
      <span v-if="progressError" role="alert">{{ progressError }}</span>
      <button class="primary" :disabled="!selected.length" @click="generateBatch">一键生成</button>
    </div>
    <VideoPanel v-if="batchSelection.length" ref="batchPanel" :project-id="projectId" :block="batchSelection[0]"
      :batch="batchSelection" :assets="assets" @submitted="submitted" />
    <dialog ref="warning" aria-label="分镜待核对">
      <h2>请先核对分镜，本批次未提交</h2>
      <div class="choices"><p v-for="issue in issues" :key="issue">{{ issue }}</p></div>
      <div class="form-actions"><button class="primary" @click="warning?.close()">返回核对</button></div>
    </dialog>
    <article v-if="!blocks.length" class="panel fallback">
      <strong>未识别到「## 区块1」格式的标题，以下为原文。</strong>
      <p>{{ board.fallback }}</p>
    </article>
    <div v-else class="layout">
      <aside class="panel list">
        <header><b>分镜列表</b><button class="toggle" :aria-pressed="review" @click="review = !review">只看待核对</button></header>
        <input v-model="query" type="search" placeholder="搜索区块、人物、场景" aria-label="搜索分镜">
        <div class="scroll">
          <div v-for="b in visible" :key="b.position" class="select-row">
            <input v-model="checked" type="checkbox" :value="b.position" :disabled="active(b.position)"
              :aria-label="'选择' + b.title">
            <button class="entry" :aria-current="current === b"
            @click="position = b.position; reader?.scrollTo(0, 0)">
            <strong>{{ b.title }}</strong><small>{{ b.detail }}</small>
            <span>{{ b.shots }} 个子镜头 · {{ b.refs.length }} 项引用</span>
            <small v-if="count(b)" class="warn">{{ count(b) }} 待核对</small>
            <img v-if="summaries[b.position]?.selected_id" class="cover" loading="lazy" alt="选用视频缩略图"
              :key="summaries[b.position].selected_id!" :src="'/api/projects/' + projectId + '/videos/' + summaries[b.position].selected_id + '/thumbnail'"
              @error="($event.target as HTMLImageElement).style.display = 'none'">
            <small v-if="summaries[b.position]?.selected_id" class="state">已选用 · {{ summaries[b.position].versions }} 版</small>
            <small v-if="states[b.position]" class="state">{{ stateLabels[states[b.position]] }}</small>
            </button>
          </div>
          <p v-if="!visible.length">没有符合条件的分镜</p>
        </div>
      </aside>
      <template v-if="current">
        <article class="panel script">
          <header><b>{{ current.title }} {{ current.detail }}</b>
            <small>{{ current.original !== null ? '已编辑 · ' : '' }}{{ current.shots }} 个子镜头</small>
            <button class="toggle" @click="editBlock">编辑提示词</button>
          </header>
          <div :key="current.position" ref="reader" class="scroll">
            <VideoPreview :project-id="projectId" :position="current.position" :summary="summaries[current.position]"
              :status-label="stateLabels[states[current.position]]" @refresh="refreshProgress" />
            <div class="text">
              <div v-for="(line, i) in current.content.split(/\r?\n/)" :key="i"
                :class="{ marker: line.startsWith('【镜头'), scene: line.startsWith('场景：'), cast: line.startsWith('人物：') }">{{ line }}</div>
            </div>
          </div>
        </article>
        <aside class="panel refs" :key="current.position">
          <header><b>参考素材</b><small>{{ current.refs.filter(r => r.ids.length).length }} / {{ current.refs.length }} 已匹配</small>
            <button class="toggle" @click="newReference">＋ 新建参考</button>
          </header>
          <div class="scroll">
            <p v-if="!groups.length">本区块未识别到人物或场景。</p>
            <section v-for="group in groups" :key="group.key">
              <h3>{{ group.title }} <small>{{ group.items.length }}</small></h3>
              <button v-for="r in group.items" :key="r.label" class="reference" @click="choose(r)">
                <span class="row"><b>{{ r.label }}</b>
                  <small :class="{ warn: unresolved(r) }">{{ r.manual ? (r.ids.length ? '手动' : '已忽略') :
                    r.ids.length ? '自动' : r.candidates.length ? '待确认' : '未匹配' }}</small>
                </span>
                <small v-if="r.shots.length">镜头 {{ r.shots.join('、') }}</small>
                <span v-for="id in r.ids" :key="id" class="asset">
                  <PreviewImage v-if="assets.get(id)?.image_path" :src="image(id)" :alt="r.label" enabled />
                  <small v-else class="empty">待生图</small>
                  <span>{{ assets.get(id)?.name }} {{ assets.get(id)?.variant }}<small>{{ assets.get(id)?.code }}{{ assets.get(id)?.audio_path ? ' · 已绑定音色' : '' }}</small></span>
                </span>
                <small v-if="unresolved(r)">{{ r.candidates.length ? r.candidates.length + ' 个候选 · ' : '' }}选择素材或忽略 →</small>
              </button>
            </section>
          </div>
        </aside>
      </template>
    </div>
    <dialog ref="editor" class="editor" aria-label="编辑分镜提示词" @cancel="saving && $event.preventDefault()">
      <h2>{{ current?.title }} · 编辑提示词</h2>
      <p>保存后重新识别人物、群演和场景，保留同名的手动绑定及自定义参考。单次与批量生成都会使用新正文。</p>
      <textarea v-model="promptDraft" aria-label="分镜正文" :disabled="saving" @keydown.ctrl.enter.prevent="saveBlock()" />
      <p v-if="saveError" role="alert">{{ saveError }}</p>
      <div class="form-actions">
        <button v-if="current?.original != null" class="toggle" :disabled="saving" @click="saveBlock(true)">恢复原文</button>
        <button class="secondary-button" :disabled="saving" @click="editor?.close()">取消</button>
        <button class="primary" :disabled="saving || !promptDraft.trim()" @click="saveBlock()">保存提示词</button>
      </div>
    </dialog>
    <dialog ref="picker" @cancel="saving && $event.preventDefault()" aria-label="选择参考素材">
      <template v-if="target">
        <h2>{{ current?.title }} · {{ target.label || '新建参考素材' }}</h2>
        <label v-if="target.kind === 'custom'" class="custom-name">参考名称
          <input v-model="customName" maxlength="120" placeholder="例如 围观群众、陈知年 Q 版、玉佩">
        </label>
        <p>可多选，仅应用于当前区块。切换参考素材不会修改分镜原文。</p>
        <input v-model="search" type="search" placeholder="搜索名称、状态或编号" aria-label="搜索参考素材">
        <div class="choices">
          <label v-for="a in options" :key="a.id" class="asset">
            <input type="checkbox" v-model="selection" :value="a.id">
            <PreviewImage v-if="a.image_path" :src="image(a.id)" :alt="a.name" enabled loading="lazy" />
            <small v-else class="empty">待生图</small>
            <span>{{ a.name }} {{ a.variant }}<small>{{ {character:'角色', scene:'场景', prop:'道具'}[a.type] }} · {{ a.code }}{{ a.audio_path ? ' · 已绑定音色' : '' }}</small></span>
            <small v-if="target.candidates.includes(a.id)" class="tag">候选</small>
          </label>
          <p v-if="!options.length">没有匹配的素材</p>
        </div>
        <p v-if="saveError" role="alert">{{ saveError }}</p>
        <div class="form-actions">
          <button v-if="target.kind === 'custom' && target.label" class="toggle remove" :disabled="saving" @click="save(null)">移除参考</button>
          <button v-if="target.kind !== 'custom'" class="toggle" :disabled="saving" @click="save([])">忽略</button>
          <button v-if="target.manual && target.kind !== 'custom'" class="toggle" :disabled="saving" @click="save(null)">恢复自动匹配</button>
          <button class="secondary-button" :disabled="saving" @click="picker?.close()">取消</button>
          <button class="primary" :disabled="saving || !selection.length || (target.kind === 'custom' && !customName.trim())" @click="save(selection)">保存选择 ({{ selection.length }})</button>
        </div>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.script > .scroll { padding:0; }
.cover { grid-column:1 / -1; width:100%; height:70px; object-fit:contain; background:#131726; border-radius:7px; }

dialog.editor { width: min(820px, 94vw); }
.editor textarea, .custom-name input { font: inherit; width: 100%; color: inherit; padding: 12px; border: 1px solid var(--border); border-radius: 9px; }
.editor textarea { line-height: 1.75; height: 54dvh; resize: vertical; }
.custom-name { display: grid; gap: 8px; padding: 16px 0 0; }
.custom-name input { height: auto; }
.toggle.remove { color: #ae3434; margin-right: auto; }
header .toggle { flex-shrink: 0; }
.story { font-size: 14px; }
.bar, header, .row, .asset { display: flex; align-items: center; gap: 10px; }
.bar { margin: 20px 0 16px; color: var(--dim); flex-wrap: wrap; }
h2, h3 { margin: 0; font-size: 19px; color: #192135; }
h3 { font-size: 14px; margin: 12px 0 8px; }
.tag, .toggle[aria-pressed=true] { background: #edecff; color: var(--blue); border-radius: 7px; padding: 4px 8px; }
.file { margin-left: auto; overflow-wrap: anywhere; font-size: 13px; }
.layout { display: grid; grid-template-columns: minmax(220px, 21%) minmax(0,1fr) minmax(310px, 30%); gap: 14px; height: max(490px, calc(100dvh - 270px)); }
.panel, dialog { border: 1px solid var(--border); border-radius: 15px; background: white; min-width: 0; color: inherit; }
.panel { display: flex; flex-direction: column; overflow: hidden; }
header { min-height: 54px; padding: 10px 16px; border-bottom: 1px solid var(--border); font-size: 16px; }
header, .row { justify-content: space-between; }
small { font-size: 12px; color: var(--dim); }
button { border: 0; background: transparent; color: inherit; }
.toggle { color: var(--blue); font-size: 13px; padding: 4px 8px; }
.scroll, .choices { overflow-y: auto; padding: 0 12px 14px; scrollbar-width: thin; }
input[type=search] { padding: 9px 10px; border: 1px solid var(--border); border-radius: 9px; font-size: 13px; width: 100%; }
.batch, .select-row { display: flex; align-items: center; gap: 10px; }
.batch { margin-bottom: 14px; flex-wrap: wrap; color: var(--dim); }
.batch .primary { margin-left: auto; }
.select-row input { flex-shrink: 0; margin: 0 0 8px; width: 17px; height: 17px; accent-color: var(--blue); }
.select-row .entry { min-width: 0; padding: 10px; }
.state { grid-column: 1 / -1; color: var(--blue); }
.list input[type=search] { margin: 12px; width: auto; }
.entry, .reference { display: grid; width: 100%; padding: 12px; border: 1px solid var(--border); border-radius: 11px; gap: 7px; margin-bottom: 8px; text-align: left; overflow-wrap: anywhere; }
.entry { grid-template-columns: 1fr auto; align-items: center; }
.entry span { font-size: 12px; color: var(--dim); }
.warn { color: #a25508; background: #fff3df; padding: 3px 5px; border-radius: 5px; white-space: nowrap; }
.entry:hover, .reference:hover { border-color: #aaa6ef; }
.entry[aria-current=true] { border-color: var(--blue); background: #f6f6ff; color: var(--blue); }
.text, .fallback { padding: 18px 20px; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.85; font-size: 15px; }
.marker { margin: 20px 0 6px; padding: 6px 4px; border-radius: 7px; background: #f2f4fa; font-weight: 650; }
.scene { color: #197264; }
.cast { color: var(--blue); font-weight: 600; }
.asset { font-size: 13px; line-height: 1.6; }
.asset :deep(img), .empty { width: 60px; height: 43px; object-fit: contain; border-radius: 6px; background: #f3f5fa; flex-shrink: 0; }
.empty { display: grid; place-items: center; }
.asset span small { display: block; }
dialog { width: min(580px, 94vw); padding: 22px; }
dialog::backdrop { background: #10183066; }
dialog p { font-size: 13px; color: var(--dim); }
.choices { max-height: 47dvh; margin-top: 10px; padding: 0; }
label { padding: 9px; cursor: pointer; border-radius: 8px; }
label:hover, label:has(:checked) { background: #f3f4ff; }
label input { accent-color: var(--blue); width: 16px; height: 16px; }
label .tag { margin-left: auto; }
.primary { background: var(--blue); color: white; border-radius: 8px; padding: 10px 14px; }
[role=alert] { color: #ae3434; }
@media(max-width: 950px) {
  .layout { grid-template-columns: 1fr 1fr; height: auto; }
  .list { grid-column: 1 / -1; max-height: 270px; }
  .script, .refs { max-height: 75dvh; }
}
@media(max-width: 640px) { .layout { grid-template-columns: 1fr; } }
</style>
