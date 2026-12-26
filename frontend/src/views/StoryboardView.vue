<script setup lang="ts">
import { computed, nextTick, onActivated, ref, shallowRef } from 'vue'
import { projectsApi, type Storyboard, type StoryBlock, type ShotRef } from '../api/projects'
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
const search = ref('')
const selection = ref<number[]>([])
const saving = ref(false)
const saveError = ref('')
const unresolved = (r: ShotRef) => !r.ids.length && !r.manual
const count = (b: StoryBlock) => b.refs.filter(unresolved).length
const blocks = computed(() => board.value?.blocks ?? [])
const pending = computed(() => blocks.value.filter(count).length)
const visible = computed(() => blocks.value.filter(b => (!review.value || count(b)) &&
  (!query.value.trim() || (b.title + b.content).includes(query.value.trim()))))
const current = computed(() => visible.value.find(b => b.position === position.value) ?? visible.value[0])
const assets = computed(() => new Map(board.value?.assets.map(a => [a.id, a])))
const categories = [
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
  return board.value?.assets.filter(a => a.type === type &&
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
onActivated(load)

function choose(r: ShotRef) {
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
    </div>
    <article v-if="!blocks.length" class="panel fallback">
      <strong>未识别到「## 区块1」格式的标题，以下为原文。</strong>
      <p>{{ board.fallback }}</p>
    </article>
    <div v-else class="layout">
      <aside class="panel list">
        <header><b>分镜列表</b><button class="toggle" :aria-pressed="review" @click="review = !review">只看待核对</button></header>
        <input v-model="query" type="search" placeholder="搜索区块、人物、场景" aria-label="搜索分镜">
        <div class="scroll">
          <button v-for="b in visible" :key="b.position" class="entry" :aria-current="current === b"
            @click="position = b.position; reader?.scrollTo(0, 0)">
            <strong>{{ b.title }}</strong><small>{{ b.detail }}</small>
            <span>{{ b.shots }} 个子镜头 · {{ b.refs.length }} 项引用</span>
            <small v-if="count(b)" class="warn">{{ count(b) }} 待核对</small>
          </button>
          <p v-if="!visible.length">没有符合条件的分镜</p>
        </div>
      </aside>
      <template v-if="current">
        <article class="panel script">
          <header><b>{{ current.title }} {{ current.detail }}</b><small>{{ current.shots }} 个子镜头</small></header>
          <div :key="current.position" ref="reader" class="scroll text">
            <div v-for="(line, i) in current.content.split(/\r?\n/)" :key="i"
              :class="{ marker: line.startsWith('【镜头'), scene: line.startsWith('场景：'), cast: line.startsWith('人物：') }">{{ line }}</div>
          </div>
        </article>
        <aside class="panel refs" :key="current.position">
          <header><b>参考素材</b><small>{{ current.refs.filter(r => r.ids.length).length }} / {{ current.refs.length }} 已匹配</small></header>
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
                  <span>{{ assets.get(id)?.name }} {{ assets.get(id)?.variant }}<small>{{ assets.get(id)?.code }}</small></span>
                </span>
                <small v-if="unresolved(r)">{{ r.candidates.length ? r.candidates.length + ' 个候选 · ' : '' }}选择素材或忽略 →</small>
              </button>
            </section>
          </div>
        </aside>
      </template>
    </div>
    <dialog ref="picker" @cancel="saving && $event.preventDefault()" aria-label="选择参考素材">
      <template v-if="target">
        <h2>{{ current?.title }} · {{ target.label }}</h2>
        <p>可多选，仅应用于当前区块。切换参考素材不会修改分镜原文。</p>
        <input v-model="search" type="search" placeholder="搜索名称、状态或编号" aria-label="搜索参考素材">
        <div class="choices">
          <label v-for="a in options" :key="a.id" class="asset">
            <input type="checkbox" v-model="selection" :value="a.id">
            <PreviewImage v-if="a.image_path" :src="image(a.id)" :alt="a.name" enabled loading="lazy" />
            <small v-else class="empty">待生图</small>
            <span>{{ a.name }} {{ a.variant }}<small>{{ a.code }}</small></span>
            <small v-if="target.candidates.includes(a.id)" class="tag">候选</small>
          </label>
          <p v-if="!options.length">没有匹配的素材</p>
        </div>
        <p v-if="saveError" role="alert">{{ saveError }}</p>
        <div class="form-actions">
          <button class="toggle" :disabled="saving" @click="save([])">忽略</button>
          <button v-if="target.manual" class="toggle" :disabled="saving" @click="save(null)">恢复自动匹配</button>
          <button class="secondary-button" :disabled="saving" @click="picker?.close()">取消</button>
          <button class="primary" :disabled="saving || !selection.length" @click="save(selection)">保存选择 ({{ selection.length }})</button>
        </div>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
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
.list input { margin: 12px; width: auto; }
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
