<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { MAX_IMAGES_PER_ASSET, projectsApi, validImageCount, type ProjectLibrary } from '../api/projects'

import VoiceSample from '../components/projects/VoiceSample.vue'
import AssetReferences from '../components/projects/AssetReferences.vue'
import PreviewImage from '../components/projects/PreviewImage.vue'
import AssetGallery from '../components/projects/AssetGallery.vue'
import GenerateDialog from '../components/projects/GenerateDialog.vue'

type Asset = ProjectLibrary['assets'][number]
const props = defineProps<{ projectId: number }>()
const emit = defineEmits<{ title: [value: string] }>()
const categories = [
  { id: 'character', label: '角色', icon: 'M5 21v-2a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v2 M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z' },
  { id: 'scene', label: '场景', icon: 'M3 5h18v14H3z M3 16l5-5 4 4 3-3 6 6 M17 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z' },
  { id: 'prop', label: '道具', icon: 'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5' },
] as const
const library = ref<ProjectLibrary>()
const error = ref('')
const filter = ref<Asset['type'] | 'all'>('all')
const search = ref('')
const largeMode = ref(true)
const dialog = ref<HTMLDialogElement>()
const selected = ref<Asset>()
const groups = computed(() => {
  const query = search.value.trim().toLowerCase()
  const assets = library.value?.assets ?? []
  return categories.filter(c => filter.value === 'all' || filter.value === c.id)
    .map(c => ({ ...c, items: assets.filter(a => a.type === c.id &&
      [a.name, a.code, a.variant].some(value => value?.toLowerCase().includes(query))) }))
    .filter(group => group.items.length)
})

const checkedCodes = ref(new Set<string>())
const visibleCodes = computed(() => groups.value.flatMap(group => group.items.filter(item => !busy(item)).map(item => item.code)))
const allChecked = computed(() => visibleCodes.value.length > 0 &&
  visibleCodes.value.every(code => checkedCodes.value.has(code)))

function toggleAll() {
  const clear = allChecked.value
  for (const code of visibleCodes.value) {
    if (clear) checkedCodes.value.delete(code)
    else checkedCodes.value.add(code)
  }
}

const generator = ref<InstanceType<typeof GenerateDialog>>()
const statuses = { pending: '待生成', queued: '排队中', generating: '生成中', completed: '已生成', failed: '生成失败' }
const busy = (asset: Asset) => asset.status === 'queued' || asset.status === 'generating'
const active = computed(() => library.value?.assets.filter(busy).length ?? 0)
const targets = computed(() => library.value?.assets.filter(a => checkedCodes.value.has(a.code) && !busy(a)) ?? [])
const batchImageCount = ref<number | string>(1)
function openBatchGeneration() {
  const count = batchImageCount.value
  if (targets.value.length && validImageCount(count)) generator.value?.open(targets.value, count)
}
const progressError = ref('')
let timer: number | undefined
let revision = 0

function imageUrl(asset: Asset) {
  return `/api/projects/${props.projectId}/assets/${asset.id}/image?v=${encodeURIComponent(asset.image_path ?? '')}`
}

function queued(items: Asset[]) {
  for (const item of items) {
    item.status = 'queued'
    item.generation_error = null
    checkedCodes.value.delete(item.code)
  }
  poll()
}

function poll() {
  window.clearTimeout(timer)
  const version = ++revision
  if (!active.value) return
  timer = window.setTimeout(async () => {
    try {
      const rows = await projectsApi.progress(props.projectId)
      if (version !== revision) return
      const updates = new Map(rows.map(row => [row.id, row]))
      for (const item of library.value?.assets ?? []) Object.assign(item, updates.get(item.id))
      progressError.value = ''
    } catch {
      if (version === revision) progressError.value = '暂时无法获取生图进度，正在重试…'
    }
    if (version === revision) poll()
  }, 1500)
}
onUnmounted(() => {
  revision++
  window.clearTimeout(timer)
})

async function load() {
  error.value = ''
  try {
    library.value = await projectsApi.library(props.projectId)
    emit("title", library.value.title)
    poll()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '素材库加载失败'
  }
}
onMounted(load)

const editing = ref(false)
const saving = ref(false)
const draft = ref('')
const saveError = ref('')
const switching = ref(false)

function edit(asset: Asset) {
  draft.value = asset.prompt
  saveError.value = ''
  editing.value = true
}

async function save(asset: Asset) {
  if (saving.value || !draft.value.trim()) return
  saving.value = true
  saveError.value = ''
  try {
    const result = await projectsApi.savePrompt(props.projectId, asset.id, draft.value)
    asset.prompt = result.prompt
    editing.value = false
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '提示词保存失败'
  } finally {
    saving.value = false
  }
}

function selectVersion(asset: Asset, path: string) {
  asset.image_path = path
  poll()
}

async function revealFolder(asset: Asset) {
  try {
    const result = await projectsApi.assetFolder(props.projectId, asset.id)
    if (!await window.storageDialog?.revealPath(result.path)) {
      saveError.value = '无法打开图片目录'
    }
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '无法打开图片目录'
  }
}

function uploadImage(event: Event, asset: Asset) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || saving.value || busy(asset)) return
  saving.value = true
  saveError.value = ''
  void projectsApi.uploadImage(props.projectId, asset.id, file).then(result => {
    asset.image_path = result.image_path
    asset.status = 'completed'
    dialog.value?.close()
    return load()
  }).catch(cause => {
    saveError.value = cause instanceof Error ? cause.message : '上传图片失败'
  }).finally(() => { saving.value = false })
}

const creator = ref<HTMLDialogElement>()
const newAsset = ref({ type: 'character' as Asset['type'], name: '', variant: '', prompt: '' })
function startCreate() {
  newAsset.value = { type: filter.value === 'all' ? 'character' : filter.value, name: '', variant: '', prompt: '' }
  saveError.value = ''
  creator.value?.showModal()
}

async function createAsset() {
  if (saving.value) return
  saving.value = true
  saveError.value = ''
  try {
    const created = await projectsApi.createAsset(props.projectId, newAsset.value)
    creator.value?.close()
    search.value = ''
    if (filter.value !== 'all') filter.value = newAsset.value.type
    await load()
    await nextTick()
    document.getElementById('asset-' + created.id)?.scrollIntoView({ block: 'center' })
    document.getElementById('asset-' + created.id)?.querySelector('button')?.focus({ preventScroll: true })
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '新建失败'
  } finally { saving.value = false }
}

async function show(asset: Asset) {
  editing.value = false
  selected.value = asset
  await nextTick()
  dialog.value?.showModal()
}

</script>

<template>
  <div class="library">
    <div v-if="error" role="alert" class="message">
      <p>{{ error }}</p><button class="secondary-button" @click="load">重新加载</button>
    </div>
    <p v-else-if="!library" role="status" class="message">正在加载素材…</p>
    <template v-else>
      <div class="toolbar">
        <h2>素材库 <small>{{ library.assets.length }}</small></h2>
        <button class="generate" @click="startCreate">＋ 新建资产</button>
        <div class="filters" role="group" aria-label="素材分类">
          <button :aria-pressed="filter === 'all'" @click="filter = 'all'">全部</button>
          <button v-for="category in categories" :key="category.id" :aria-pressed="filter === category.id"
            @click="filter = category.id">{{ category.label }}</button>
        </div>
        <button class="large-mode" role="switch" :aria-checked="largeMode" @click="largeMode = !largeMode">
          <span aria-hidden="true"></span>大图模式
        </button>
        <input v-model="search" type="search" aria-label="搜索素材" placeholder="搜索名称、编号或状态">
      </div>
      <div class="batch">
        <span class="stats">{{ library.character_count }} 个角色 · {{ library.counts.character }} 种造型
          · {{ library.counts.scene }} 个场景 · {{ library.counts.prop }} 件道具</span>
        <div class="actions">
          <span class="stats" role="status"><template v-if="active">队列剩余 {{ active }} 项 · </template>已选 {{ targets.length }} 项</span>
          <button class="secondary-button" :disabled="!visibleCodes.length" @click="toggleAll">
            {{ allChecked ? '取消全选' : '全选' }}{{ filter !== 'all' || search.trim() ? '当前结果' : '' }}
          </button>
          <div class="batch-generation">
            <button class="generate" :disabled="!targets.length || !validImageCount(batchImageCount)"
              @click="openBatchGeneration">开始生图</button>
            <label class="batch-count">
              每项生成
              <input v-model.number="batchImageCount" type="number" min="1" :max="MAX_IMAGES_PER_ASSET"
                step="1" required aria-label="每项资产生成张数" title="输入 1–10 的整数">
              张
            </label>
          </div>
        </div>
      </div>
      <p v-if="library.asset_error" role="alert">资产卡解析失败，可手动新建资产。{{ library.asset_error }}</p>
      <p v-if="progressError" role="alert">{{ progressError }}</p>
      <p v-if="!groups.length" class="message" role="status">没有符合条件的素材</p>
      <section v-for="group in groups" :key="group.id" :class="group.id">
        <h3>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="group.icon" /></svg>
          {{ group.label }} <small>{{ group.items.length }}</small>
        </h3>
        <div class="tiles">
          <article :id="'asset-' + item.id" v-for="item in group.items" :key="item.code" class="card">
            <label class="check">
              <input v-model="checkedCodes" type="checkbox" :disabled="busy(item)" :value="item.code"
                :aria-label="'选择 ' + item.name + ' ' + item.code">
            </label>
            <button class="tile" :class="{ checked: checkedCodes.has(item.code) }" @click="show(item)" aria-haspopup="dialog">
              <span class="image-space">
                <span class="status" :class="item.status">{{ statuses[item.status] }}</span>
                <PreviewImage v-if="item.image_path" :enabled="largeMode && !selected" loading="lazy" :src="imageUrl(item)" :alt="item.name" />
                <svg v-else viewBox="0 0 24 24" aria-hidden="true"><path :d="group.icon" /></svg>
              </span>
              <span class="name"><strong>{{ item.name }}</strong><code>{{ item.code }}</code></span>
              <span v-if="item.variant" class="variant">{{ item.variant }}</span>
              <span class="prompt">{{ item.prompt }}</span>
              <span class="more">查看详情 <span aria-hidden="true">↗</span></span>
            </button>
            <VoiceSample v-if="item.type === 'character'" :project-id="projectId" :asset="item"
              @change="Object.assign(item, $event)" />
          </article>
        </div>
      </section>
    </template>
    <dialog ref="creator" aria-label="新建资产" @cancel="saving && $event.preventDefault()">
      <form class="create" @submit.prevent="createAsset">
        <h2>新建资产</h2>
        <label>资产类型
          <select v-model="newAsset.type">
            <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.label }}</option>
          </select>
        </label>
        <label>资产名称<input v-model.trim="newAsset.name" required maxlength="120" placeholder="例如 陈知年、围观群众" /></label>
        <label>造型 / 状态（可选）<input v-model.trim="newAsset.variant" maxlength="120" placeholder="例如 Q 版、群像、冬装" /></label>
        <label>生图提示词<textarea v-model="newAsset.prompt" required rows="7" placeholder="描述形象、构图、风格等"></textarea></label>
        <span class="stats">创建后可勾选批量生图，也可在分镜中手动绑定。</span>
        <p v-if="saveError" role="alert">{{ saveError }}</p>
        <div class="form-actions">
          <button class="secondary-button" type="button" :disabled="saving" @click="creator?.close()">取消</button>
          <button class="generate" :disabled="saving || !newAsset.name.trim() || !newAsset.prompt.trim()">创建资产</button>
        </div>
      </form>
    </dialog>
    <dialog ref="dialog" aria-labelledby="asset-title" :class="{ illustrated: selected?.image_path }"
      @cancel="(saving || editing || switching) && $event.preventDefault()" @close="selected = undefined">
      <template v-if="selected">
        <h2 id="asset-title">{{ selected.name }} <code>{{ selected.code }}</code></h2>
        <span v-if="selected.variant" class="variant">{{ selected.variant }}</span>
        <p v-if="selected.generation_error" role="alert">{{ selected.generation_error }}</p>
        <AssetGallery v-if="selected.image_path" v-model:switching="switching" :project-id="projectId"
          :large-mode="largeMode" :asset="selected" :src="imageUrl(selected)" :busy="busy(selected)"
          @change="selectVersion(selected, $event)" @deleted="selected && Object.assign(selected, { image_path: null, status: 'pending' })" />
        <VoiceSample v-if="selected.type === 'character'" :project-id="projectId" :asset="selected"
          @change="selected && Object.assign(selected, $event)" />
        <AssetReferences :key="projectId + ':' + selected.id" :project-id="projectId" :asset-id="selected.id"
          :assets="library?.assets ?? []" />
        <h3>生图提示词
          <button v-if="!editing" class="edit" :disabled="busy(selected)" @click="edit(selected)">编辑</button>
        </h3>
        <template v-if="editing">
          <textarea v-model="draft" aria-label="生图提示词" class="full" rows="7" :disabled="saving"
            @keydown.ctrl.enter.prevent="save(selected)" />
          <p v-if="saveError" role="alert">{{ saveError }}</p>
          <div class="form-actions">
            <button class="secondary-button" :disabled="saving" @click="editing = false">取消编辑</button>
            <button class="generate" :disabled="saving || !draft.trim()" @click="save(selected)">
              {{ saving ? '保存中…' : '保存提示词' }}
            </button>
          </div>
        </template>
        <template v-else>
          <p class="full" tabindex="0">{{ selected.prompt }}</p>
          <div class="form-actions">
            <button class="secondary-button" :disabled="switching" @click="dialog?.close()">关闭</button>
            <button class="secondary-button" :disabled="switching" @click="revealFolder(selected)">打开所在文件夹</button>
            <label class="secondary-button upload-image">
              上传图片
              <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="saving || busy(selected)"
                @change="uploadImage($event, selected)">
            </label>
            <button class="generate" :disabled="busy(selected) || switching" @click="generator?.open([selected])">
              {{ busy(selected) ? statuses[selected.status] : selected.image_path ? '重新生图' : '开始生图' }}
            </button>
          </div>
          <p v-if="saveError" role="alert">{{ saveError }}</p>
        </template>
      </template>
    </dialog>
    <GenerateDialog ref="generator" :project-id="projectId" @queued="queued" />
  </div>
</template>

<style scoped>
.create, .create label { display: grid; gap: 14px; }
.create label { gap: 7px; font-size: 14px; }
.create input, .create textarea, .create select { padding: 10px; border: 1px solid var(--border); border-radius: 8px; font: inherit; line-height: 1.6; resize: vertical; }
.toolbar, .filters, .batch, .actions, h2, h3, .name, .more { display: flex; align-items: center; gap: 10px; }
.batch { justify-content: space-between; flex-wrap: wrap; }
.actions { flex-wrap: wrap; margin-left: auto; }
.actions { align-items: flex-start; }
.actions > .stats { line-height: 39px; }
.batch-generation { display: grid; gap: 7px; }
.batch-count { display: flex; align-items: center; gap: 5px; font-size: 13px; color: var(--dim); }
.batch-count input { width: 52px; padding: 4px; border: 1px solid var(--border); border-radius: 6px; font: inherit; }
.batch-count input:invalid { border-color: #ae3434; }
.card { display: flex; flex-direction: column; isolation: isolate; position: relative; min-width: 0; }
.check {
  position: absolute; top: 18px; right: 18px; z-index: 1; display: grid; place-items: center;
  width: 32px; height: 32px; border-radius: 9px; background: white; cursor: pointer;
}
.check input { width: 18px; height: 18px; margin: 0; accent-color: var(--blue); cursor: pointer; }
.tile.checked { border-color: var(--blue); box-shadow: inset 0 0 0 1px var(--blue); }
.tile, .message {
  background: white; border: 1px solid var(--border); border-radius: 16px; box-shadow: 0 2px 5px #26315708;
}
h2, h3 { margin: 0; line-height: 1.4; overflow-wrap: anywhere; }
.stats { font-size: 13px; color: var(--dim); }
.toolbar {
  position: sticky;
  top: var(--topbar-height);
  z-index: 1;
  margin: 14px 0;
  padding: 12px 0;
  background: #f3f5fa;
  flex-wrap: wrap;
  gap: 18px;
}
h2 { font-size: 20px; flex-wrap: wrap; }
small { border-radius: 7px; font-size: 12px; padding: 3px 8px; background: #e5e8f4; color: var(--dim); }
h2 small { color: var(--blue); background: #e7e6ff; }
.filters { gap: 2px; background: #e9ecf4; padding: 4px; border-radius: 11px; }
.filters button, .generate { background: transparent; border: none; border-radius: 8px; font-size: 14px; padding: 7px 14px; font-weight: 600; color: var(--dim); }
.filters [aria-pressed=true] { background: white; color: #18233b; box-shadow: 0 1px 4px #26315714; }
.large-mode { display: flex; align-items: center; gap: 8px; padding: 6px 0; font-size: 14px; font-weight: 600; border: 0; background: transparent; color: var(--dim); }
.large-mode span { width: 34px; padding: 3px; background: #aab3c5; border-radius: 12px; }
.large-mode span::before { content: ''; display: block; background: white; width: 14px; height: 14px; border-radius: 50%; transition: transform .15s; }
.large-mode[aria-checked=true] { color: var(--blue); }
.large-mode[aria-checked=true] span { background: var(--blue); }
.large-mode[aria-checked=true] span::before { transform: translateX(14px); }
.toolbar input { margin-left: auto; border-radius: 10px; padding: 10px 14px; font-size: 14px; border: 1px solid var(--border); }
h3 { font-size: 17px; margin: 26px 0 14px; }
svg { width: 20px; height: 20px; stroke: currentColor; stroke-linecap: round; stroke-linejoin: round; fill: none; stroke-width: 1.6; color: var(--blue); }
.tiles { display: grid; gap: 18px; grid-template-columns: repeat(4, minmax(0,1fr)); }
.tile { width: 100%; flex: 1; color: inherit; text-align: left; display: flex; flex-direction: column; padding: 12px; min-width: 0; gap: 9px; }
.tile:hover { border-color: #ada9ed; box-shadow: 0 4px 16px #41488610; }
.image-space { width: 100%; aspect-ratio: 16/8; position: relative; background: #f1f2f8; display: grid; place-items: center; border-radius: 11px; }
.image-space :deep(img) { position: absolute; width: 100%; height: 100%; object-fit: contain; border-radius: inherit; }
dialog.illustrated { width: min(900px, 96vw); }
.illustrated h3 { margin: 14px 0 8px; }
.illustrated .full { max-height: 19dvh; margin: 0; }
.edit { margin-left: auto; padding: 5px 12px; border: 0; border-radius: 7px; background: #efefff; color: var(--blue); font-size: 14px; }
textarea.full { resize: vertical; display: block; width: 100%; border: 1px solid var(--border); color: inherit; }
textarea.full:focus { outline-color: var(--blue); }
.status { z-index: 1; }
.status.generating, .status.queued { color: var(--blue); background: #ecebff; }
.status.completed { color: #116049; background: #e2f6ec; }
.status.failed, [role=alert] { color: #ae3434; }
.scene .image-space { background: #edf4f5; }
.prop .image-space { background: #f6f3ee; }
.image-space svg { width: 30px; height: 30px; color: #95a2bc; stroke-width: 1.2; }
.status { position: absolute; top: 10px; left: 10px; font-size: 11px; padding: 4px 9px; background: white; color: var(--dim); border-radius: 20px; }
.name { margin-top: 3px; width: 100%; flex-wrap: wrap; justify-content: space-between; overflow-wrap: anywhere; }
code { color: var(--dim); font: 12px Consolas, monospace; }
.variant { display: inline-block; color: #4a5091; background: #f0f1ff; font-size: 12px; padding: 3px 7px; border-radius: 6px; }
.prompt, .full, .message { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.75; font-size: 14px; }
.prompt { color: var(--dim); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; margin-bottom: 5px; }
.more { width: 100%; margin-top: auto; padding: 10px 0 2px; border-top: 1px solid var(--border); color: var(--blue); font-size: 13px; justify-content: space-between; }
.message { padding: 28px; margin-top: 20px; text-align: center; }
dialog { width: min(660px, 94vw); border: 0; padding: 26px; border-radius: 18px; color: inherit; }
dialog::backdrop { background: #10183066; }
dialog .variant { margin-top: 9px; }
.full { max-height: 48dvh; overflow: auto; padding: 16px; border-radius: 10px; background: #f4f6fa; user-select: text; }
.generate { background: var(--blue); color: white; min-height: 39px; }
.upload-image { position: relative; overflow: hidden; cursor: pointer; }
.upload-image input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: inherit; }
@media (max-width: 1100px) { .tiles { grid-template-columns: repeat(3,minmax(0,1fr)); } }
@media (max-width: 820px) { .tiles { grid-template-columns: repeat(2,minmax(0,1fr)); } .toolbar input { width: 100%; } }
@media (max-width: 540px) { .tiles { grid-template-columns: 1fr; } .filters { width: 100%; } .filters button { flex: 1; padding-inline: 5px; } }
</style>
