<script setup lang="ts">
import { computed, ref } from 'vue'
import { modelChannelsApi, type ModelChannel } from '../../api/modelChannels'
import { MAX_IMAGES_PER_ASSET, projectsApi, referenceUrl, validImageCount, type AssetReference, type StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number }>()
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
const imageCount = ref<number | string>(1)
const totalImages = computed(() => validImageCount(imageCount.value) ? targets.value.length * imageCount.value : 0)
const error = ref('')
const loading = ref(false)
const saving = ref(false)
const references = ref<AssetReference[]>([])
const selected = ref<number[]>([])
const useBatchReferences = ref(true)
const single = computed(() => targets.value.length === 1)
const cap = computed(() => channel.value?.protocol_id === 'gpt_image_json' ? channel.value.max_reference_images : 0)
const grouped = computed(() => {
  const result: Record<number, AssetReference[]> = {}
  for (const item of references.value) (result[item.asset_id] ??= []).push(item)
  return result
})
const singleReferences = computed(() => grouped.value[targets.value[0]?.id ?? 0] ?? [])
const selection = computed<Record<number, number[]>>(() => {
  if (!cap.value) return {}
  if (single.value) {
    const target = targets.value[0]
    return target && selected.value.length ? { [target.id]: selected.value } : {}
  }
  if (!useBatchReferences.value) return {}
  return Object.fromEntries(targets.value.flatMap(item => {
    const refs = grouped.value[item.id]
    return refs?.length ? [[item.id, refs.map(ref => ref.id)]] : []
  }))
})
const overLimit = computed(() => targets.value.filter(item => (selection.value[item.id]?.length ?? 0) > cap.value))
let openSequence = 0

async function open(items: StoredAsset[], n = 1) {
  const sequence = ++openSequence
  targets.value = items
  imageCount.value = n
  references.value = []
  selected.value = []
  useBatchReferences.value = true
  error.value = ''
  loading.value = true
  dialog.value?.showModal()
  try {
    const [available, refs] = await Promise.all([modelChannelsApi.list(), projectsApi.references(props.projectId)])
    if (sequence !== openSequence) return
    channels.value = available.filter(c => c.kind === 'image' && c.protocol_id && c.models.length)
    references.value = refs
    if (single.value) selected.value = singleReferences.value.map(item => item.id)
    if (!channel.value) channelId.value = channels.value[0]?.id
    if (!channel.value?.models.includes(model.value)) model.value = channel.value?.models[0] ?? ''
    if (!channel.value) error.value = '请先在设置中添加图片渠道，并填写模型名称。'
  } catch {
    if (sequence !== openSequence) return
    channels.value = []
    error.value = '无法加载图片渠道或参考图，请稍后重试。'
  } finally {
    if (sequence === openSequence) loading.value = false
  }
}

async function submit() {
  const n = imageCount.value
  if (loading.value || saving.value || !channel.value || !model.value || overLimit.value.length || !validImageCount(n)) return
  saving.value = true
  error.value = ''
  try {
    await projectsApi.generate(props.projectId, {
      channel_id: channel.value.id, model: model.value, aspect_ratio: ratio.value, n,
      resolution: resolution.value, asset_ids: targets.value.map(item => item.id),
      asset_references: selection.value,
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
        · 按渠道计费</p>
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
        <label>每项资产生成张数
          <input v-model.number="imageCount" type="number" min="1" :max="MAX_IMAGES_PER_ASSET" step="1" required :disabled="saving">
        </label>
      </div>
      <p v-if="!loading && channel && validImageCount(imageCount) && imageCount > 1">
        本批次请求生成 {{ totalImages }} 张。所选渠道和模型需支持单次返回多张图片。
      </p>
      <section v-if="!loading && cap" class="reference-picker" aria-label="本次生成的参考图">
        <template v-if="single">
          <p>参考图已选 {{ selected.length }} / {{ cap }} 张。留空即可文生图。</p>
          <p v-if="!singleReferences.length">可在资产详情中添加参考图。</p>
          <div v-else class="reference-options">
            <label v-for="item in singleReferences" :key="item.id" class="reference-option">
              <input v-model="selected" type="checkbox" :value="item.id" :disabled="saving">
              <img :src="referenceUrl(projectId, item)" alt="" loading="lazy">
              <span>{{ item.name }}</span>
            </label>
          </div>
        </template>
        <template v-else>
          <label class="reference-option">
            <input v-model="useBatchReferences" type="checkbox" :disabled="saving">使用每项资产自己的参考图
          </label>
          <p>没有参考图的资产会直接文生图。每项最多 {{ cap }} 张。</p>
        </template>
        <p v-if="Object.keys(selection).length">单次请求的参考图总大小最多 16 MB。</p>
        <p v-if="overLimit.length" role="alert">
          {{ single ? '已超过渠道上限，请减少所选图片。' :
            '有 ' + overLimit.length + ' 项资产超过渠道上限。请调整其参考图，或关闭本批次的参考图。' }}
        </p>
      </section>
      <p v-else-if="!loading && channel">当前渠道未启用参考图。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="form-actions">
        <button type="button" class="secondary-button" :disabled="saving" @click="dialog?.close()">取消</button>
        <button class="primary-button" :disabled="loading || saving || !channel || !model || !!overLimit.length || !totalImages">
          {{ saving ? '提交中…' : totalImages ? '确认生成 ' + totalImages + ' 张' : '确认生成' }}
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
select, input[type=number] { min-width: 0; padding: 10px; background: white; color: inherit; border: 1px solid var(--border); border-radius: 9px; }
.reference-picker { margin: 16px 0; }
.reference-options { display: grid; gap: 6px; margin-top: 8px; max-height: 200px; overflow: auto; }
.reference-option { display: flex; align-items: center; gap: 10px; text-align: left; }
.reference-option span { overflow-wrap: anywhere; min-width: 0; }
.reference-option img { width: 44px; height: 44px; border-radius: 5px; object-fit: cover; }
</style>
