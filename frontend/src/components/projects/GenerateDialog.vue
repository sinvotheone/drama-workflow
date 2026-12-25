<script setup lang="ts">
import { computed, ref } from 'vue'
import { modelChannelsApi, type ModelChannel } from '../../api/modelChannels'
import { projectsApi, type StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; concurrency: number }>()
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

async function open(items: StoredAsset[]) {
  targets.value = items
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
      concurrency: props.concurrency, channel_id: channel.value.id, model: model.value, aspect_ratio: ratio.value,
      resolution: resolution.value, asset_ids: targets.value.map(item => item.id),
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
      <p>该渠道最多同时生成 {{ concurrency }} 张，所有批次共用本次设置。</p>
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
</style>
