<script setup lang="ts">
import { computed, ref } from 'vue'
import { modelChannelsApi, type ModelChannel } from '../../api/modelChannels'
import { projectsApi, type StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; assets: StoredAsset[] }>()
const emit = defineEmits<{ queued: [assets: StoredAsset[]] }>()
const dialog = ref<HTMLDialogElement>()
const channels = ref<ModelChannel[]>([])
const channelId = ref<number>()
const channel = computed(() => channels.value.find(item => item.id === channelId.value))
const model = ref('')
const resolution = ref('2K')
const ratio = ref('16:9')
const ratios = ['1:1', '16:9', '9:16', '4:3', '3:4', '3:2', '2:3', '21:9', '9:21', '3.06:1']
const targets = ref<StoredAsset[]>([])
const error = ref('')
const loading = ref(false)
const saving = ref(false)
const references = ref<{ id: number; image_path: string; label: string }[]>([])
const referenceSearch = ref('')
const canReference = computed(() => channel.value?.protocol_id === 'gpt_image_json')
const referenceOptions = computed(() => {
  const query = referenceSearch.value.trim().toLowerCase()
  return props.assets.filter(asset => asset.image_path &&
    [asset.name, asset.variant, asset.code].some(value => value?.toLowerCase().includes(query)))
})
const referenceLabel = (asset: StoredAsset) => [asset.name, asset.variant, asset.code].filter(Boolean).join(' · ')

function toggleReference(asset: StoredAsset) {
  if (saving.value || !asset.image_path) return
  const index = references.value.findIndex(item => item.id === asset.id)
  if (index >= 0) references.value.splice(index, 1)
  else if (references.value.length < 4) {
    references.value.push({ id: asset.id, image_path: asset.image_path, label: referenceLabel(asset) })
  }
}

async function open(items: StoredAsset[]) {
  targets.value = items
  references.value = []
  referenceSearch.value = ''
  error.value = ''
  loading.value = true
  dialog.value?.showModal()
  try {
    channels.value = (await modelChannelsApi.list()).filter(c => c.kind === 'image' && c.protocol_id && c.models.length)
    if (!channel.value) channelId.value = channels.value[0]?.id
    if (!channel.value?.models.includes(model.value)) model.value = channel.value?.models[0] ?? ''
    if (!channel.value) error.value = '请先在设置中添加图片渠道，并填写模型名称。'
  } catch {
    channels.value = []
    error.value = '无法加载图片渠道，请稍后重试。'
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (saving.value || !channel.value || !model.value) return
  saving.value = true
  error.value = ''
  try {
    await projectsApi.generate(props.projectId, {
      channel_id: channel.value.id, model: model.value, aspect_ratio: ratio.value,
      resolution: resolution.value, asset_ids: targets.value.map(item => item.id),
      references: canReference.value ? references.value.map(({ id, image_path }) => ({ id, image_path })) : [],
    })
    emit('queued', targets.value)
    dialog.value?.close()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '提交失败'
  } finally {
    saving.value = false
  }
}
defineExpose({ open })
</script>

<template>
  <dialog ref="dialog" aria-labelledby="generation-title" @cancel="saving && $event.preventDefault()">
    <form @submit.prevent="submit">
      <h2 id="generation-title">生成资产图片</h2>
      <p>{{ targets.length === 1 ? targets[0]?.name + ' · ' + targets[0]?.code : '已选 ' + targets.length + ' 项资产' }}
        · 每项生成 1 张，按渠道计费</p>
      <p>并发数量沿用设置中的「图片生成」。</p>
      <p>可以切换页面。退出应用会中断队列，重启后不会自动重试。</p>
      <p v-if="targets.some(item => item.image_path)">生成成功后将显示新图，原图文件仍保留。</p>
      <p v-if="loading">正在加载渠道…</p>
      <div v-else-if="channel" class="fields">
        <label>图片渠道
          <select v-model="channelId" @change="model = channel?.models[0] ?? ''">
            <option v-for="item in channels" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <label>模型<select v-model="model"><option v-for="m in channel.models" :key="m">{{ m }}</option></select></label>
        <label>画面比例<select v-model="ratio"><option v-for="r in ratios" :key="r">{{ r }}</option></select></label>
        <label>分辨率<select v-model="resolution"><option>1K</option><option>2K</option><option>4K</option></select></label>
      </div>
      <details v-if="!loading && canReference" class="reference-picker">
        <summary>参考图（可选，已选 {{ references.length }} / 4）</summary>
        <p>选用当前项目资产的图片，每批最多 4 张，总计不超过 16 MB。当前批次的每项资产都会使用这些参考图。</p>
        <div v-if="references.length" class="selected-references">
          <button v-for="item in references" :key="item.id" type="button" class="secondary-button"
            :disabled="saving" :aria-label="'移除参考图 ' + item.label"
            @click="references = references.filter(ref => ref.id !== item.id)">
            {{ item.label }} ×
          </button>
        </div>
        <input v-model="referenceSearch" type="search" aria-label="搜索参考图" placeholder="按资产名称或编号搜索">
        <p v-if="!referenceOptions.length">没有符合条件的资产图片。</p>
        <div v-else class="reference-options">
          <button v-for="item in referenceOptions" :key="item.id" type="button" class="secondary-button reference-option"
            :aria-pressed="references.some(ref => ref.id === item.id)"
            :disabled="saving || (references.length >= 4 && !references.some(ref => ref.id === item.id))"
            @click="toggleReference(item)">
            <img :src="'/api/projects/' + projectId + '/assets/' + item.id + '/image?v=' + encodeURIComponent(item.image_path ?? '')"
              alt="" loading="lazy">
            <span>{{ referenceLabel(item) }}</span>
          </button>
        </div>
      </details>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="form-actions">
        <button type="button" class="secondary-button" :disabled="saving" @click="dialog?.close()">取消</button>
        <button class="primary-button" :disabled="loading || saving || !channel || !model">
          {{ saving ? '提交中…' : '确认生成 ' + targets.length + ' 张' }}
        </button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
dialog { width: min(500px, 94vw); padding: 26px; border: 0; border-radius: 18px; color: inherit; }
dialog::backdrop { background: #10183066; }
h2 { margin: 0; font-size: 20px; }
p { color: var(--dim); font-size: 14px; }
.primary-button { color: white; background: var(--blue); border-color: var(--blue); }
.primary-button:not(:disabled):hover { background: #4038bd; }
[role=alert] { color: #b33030; }
.fields { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; margin: 22px 0; }
label { display: grid; gap: 7px; font-size: 14px; }
select { min-width: 0; padding: 10px; background: white; color: inherit; border: 1px solid var(--border); border-radius: 9px; }
.reference-picker { margin: 16px 0; }
.reference-picker summary { cursor: pointer; }
.reference-picker input { width: 100%; }
.selected-references { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.reference-options { display: grid; gap: 6px; margin-top: 8px; max-height: 200px; overflow: auto; }
.reference-option { display: flex; align-items: center; gap: 10px; text-align: left; }
.reference-option[aria-pressed=true] { border-color: var(--blue); background: #f0efff; }
.reference-option img { width: 44px; height: 44px; border-radius: 5px; object-fit: cover; }
</style>
