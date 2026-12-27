<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { videoStyles, type VideoStyle } from '../../api/videoStyles'
import { request } from '../../api/http'
import { modelChannelsApi, type ModelChannel, type VideoModel } from '../../api/modelChannels'
import type { StoryBlock, ReferenceAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; block: StoryBlock; assets: Map<number, ReferenceAsset>
  batch?: StoryBlock[] }>()
const emit = defineEmits<{ submitted: [] }>()
const url = `/projects/${props.projectId}/videos`
const states = { queued: '排队中', uploading: '上传参考素材', submitting: '提交中', running: '生成中', downloading: '下载中',
  failed: '失败', completed: '已完成', paused: '已暂停' }
type Task = {id: number; model: string; remote_id: string | null; status: keyof typeof states; error: string | null}
const dialog = ref<HTMLDialogElement>()
const channels = ref<ModelChannel[]>([])
const channelId = ref<number>()
const channel = computed(() => channels.value.find(c => c.id === channelId.value))
const models = ref<VideoModel[]>([])
const modelId = ref('')
const caps = computed(() => models.value.find(m => m.id === modelId.value)?.capabilities)
const ratio = ref('')
const resolution = ref('')
const duration = ref<number>()
const tasks = ref<Task[]>([])
const active = computed(() => tasks.value.find(t => ['queued', 'uploading', 'submitting', 'running', 'downloading'].includes(t.status)))
const error = ref('')
const busy = ref(false)
const loading = ref(false)
const style = ref<VideoStyle | null>(null)
const prompt = ref('')
const mappingDraft = ref('')
const chosen = ref<number[]>([])
const all = computed(() => [...new Set(props.block.refs.flatMap(r => r.ids))])
const ready = computed(() => all.value.filter(id => props.assets.get(id)?.image_path))
const missing = computed(() => props.block.refs.filter(r => !r.manual && !r.ids.length).map(r => r.label))
const image = (id: number) => `/api/projects/${props.projectId}/assets/${id}/image?v=${encodeURIComponent(props.assets.get(id)?.image_path ?? '')}`
const idsFor = (block: StoryBlock) => [...new Set(block.refs.flatMap(r => r.ids))]
const secondsFor = (block: StoryBlock) => Number(block.detail.match(/(\d+)\s*秒/)?.[1])
const useBlockTime = ref(true)
const muted = ref(new Set<string>())
const voiceKey = (block: StoryBlock, id: number) => block.position + '-' + id
const availableVoices = (block: StoryBlock) => idsFor(block).filter(id => props.assets.get(id)?.audio_path)
const voiceIds = (block: StoryBlock) => caps.value?.max_audios
  ? availableVoices(block).filter(id => !muted.value.has(voiceKey(block, id))) : []
const audioMapping = (block: StoryBlock) => voiceIds(block)
  .map((id, index) => '@音频' + (index + 1) + ' 对应' + props.assets.get(id)!.name + '的声音').join('\n')
const audioFiles = (block: StoryBlock) => voiceIds(block).map(id => ({ id, audio_path: props.assets.get(id)!.audio_path }))
const hasVoices = computed(() => (props.batch ?? [props.block]).some(b => availableVoices(b).length))
const batchRows = computed(() => (props.batch ?? []).map(block => ({
  block, ids: idsFor(block).filter(id => props.assets.get(id)?.image_path),
  seconds: useBlockTime.value ? secondsFor(block) : duration.value,
})))
const invalidTimes = computed(() => batchRows.value.filter(row => !row.seconds || !caps.value?.durations.includes(row.seconds)))
const imageLimit = computed(() => Math.min(caps.value?.max_images ?? 0, caps.value?.max_total_references ?? 128))
const limitError = computed(() => {
  const c = caps.value
  if (!c) return ''
  const rows = props.batch ? batchRows.value : [{ block: props.block, ids: chosen.value }]
  for (const { block, ids } of rows) {
    const voices = voiceIds(block)
    const seconds = voices.reduce((sum, id) => sum + (props.assets.get(id)?.audio_seconds ?? 0), 0)
    if (ids.length > imageLimit.value) return block.title + ' 参考图超过 ' + imageLimit.value + ' 张'
    if (voices.length > c.max_audios) return block.title + ' 参考音频超过 ' + c.max_audios + ' 段，请取消部分音色'
    if (c.max_total_references && ids.length + voices.length > c.max_total_references) return block.title + ' 图片和音频合计超过 ' + c.max_total_references + ' 项'
    if (c.max_audio_seconds && seconds > c.max_audio_seconds) return block.title + ' 音频总时长超过 ' + c.max_audio_seconds + ' 秒'
    if (props.batch && idsFor(block).some(id => !ids.includes(id) && !voices.includes(id))) return block.title + ' 有未提供图片或音频的参考项，请检查选择'
    const mappingText = [props.batch ? mappingFor(block, ids) : mappingDraft.value.trim(), audioMapping(block)].filter(Boolean).join('\n')
    const text = [style.value?.prompt, mappingText, (props.batch ? block.content : prompt.value).trim()].filter(Boolean).join('\n\n')
    if (c.prompt_max_chars && Array.from(text).length > c.prompt_max_chars) return block.title + ' 完整提示词（含风格和编号）超过 ' + c.prompt_max_chars + ' 字'
  }
  return ''
})
const mappingFor = (block: StoryBlock, ids: number[]) => ids.map((id, i) => {
  const asset = props.assets.get(id)!
  const refs = block.refs.filter(r => r.ids.includes(id))
  const labels = refs.map(r => r.label + (r.shots.length ? '（镜头' + r.shots.join('、') + '）' : ''))
  return '@图片' + (i + 1) + ' 对应 ' + labels.join('、') + (asset.variant ? ' · ' + asset.variant : '')
}).join('\n')
const mapping = computed(() => mappingFor(props.block, chosen.value))
watch(mapping, value => { mappingDraft.value = value })
const message = (e: unknown) => e instanceof Error ? e.message : '操作失败'
let timer: number | undefined
let disposed = false
let revision = 0

async function refresh() {
  const version = ++revision
  window.clearTimeout(timer)
  try {
    const rows = await request<Task[]>(url + '?position=' + props.block.position)
    if (version === revision) tasks.value = rows
  } catch (e) { error.value = message(e) }
  if (!disposed && active.value && version === revision) timer = window.setTimeout(refresh, 3000)
}
onUnmounted(() => { disposed = true; window.clearTimeout(timer) })

async function open() {
  error.value = ''
  dialog.value?.showModal()
  models.value = []
  prompt.value = props.block.content
  muted.value.clear()
  chosen.value = [...ready.value]
  mappingDraft.value = mapping.value
  useBlockTime.value = true
  if (!props.batch) await refresh()
  try {
    const [allChannels, protocols, currentStyle] = await Promise.all([
      modelChannelsApi.list(), modelChannelsApi.protocols(), videoStyles.active(),
    ])
    style.value = currentStyle
    channels.value = allChannels.filter(c => c.kind === 'video' && protocols.video.some(p => p.id === c.protocol_id))
    if (!channel.value) channelId.value = channels.value[0]?.id
    if (channel.value && !active.value && (props.batch || !missing.value.length)) await readModels()
  } catch (e) { error.value = message(e) }
}

defineExpose({ open })

async function readModels() {
  const current = channel.value
  if (!current || loading.value) return
  error.value = ''
  models.value = []
  loading.value = true
  try {
    if (!current.protocol_id || !current.models.length) throw Error('请在设置中选择视频插件并添加模型。')
    const list = await modelChannelsApi.videoModels(current.protocol_id, { channel_id: current.id })
    models.value = list.filter(m => current.models.includes(m.id) && m.capabilities.modes.includes('reference') && m.capabilities.max_images > 0)
    modelId.value = models.value[0]?.id ?? ''
    if (!modelId.value) throw Error('未找到可用的参考图模型，请检查渠道权限和已勾选的模型。')
  } catch (e) { error.value = message(e) }
  finally { loading.value = false }
}

watch(caps, c => {
  if (!c) return
  const seconds = Number(props.block.detail.match(/(\d+)\s*秒/)?.[1])
  duration.value = c.durations.includes(seconds) ? seconds : c.durations[0]
  ratio.value = c.aspect_ratios.includes('16:9') ? '16:9' : c.aspect_ratios[0]
  resolution.value = c.resolutions[0]
})

async function submit(task?: Task) {
  if (active.value || busy.value || (!task && limitError.value)) return
  busy.value = true
  error.value = ''
  try {
    if (!task && props.batch) {
      const items = batchRows.value.map(({ block, ids, seconds }) => ({
        channel_id: channelId.value, model: modelId.value, position: block.position,
        aspect_ratio: ratio.value, resolution: resolution.value, duration: seconds,
        prompt: block.content.trim(), image_mapping: mappingFor(block, ids), audios: audioFiles(block),
        images: ids.map(id => ({ id, image_path: props.assets.get(id)?.image_path })),
      }))
      await request(url + '/batch', 'POST', { items })
      dialog.value?.close()
      emit('submitted')
      return
    }
    if (task) await request(url + '/' + task.id + '/resume', 'POST')
    else await request(url, 'POST', {
      channel_id: channelId.value, model: modelId.value, position: props.block.position,
      aspect_ratio: ratio.value, resolution: resolution.value, duration: duration.value,
      prompt: prompt.value.trim(), image_mapping: mappingDraft.value.trim(), audios: audioFiles(props.block),
      images: chosen.value.map(id => ({ id, image_path: props.assets.get(id)?.image_path })),
    })
    emit('submitted')
    await refresh()
  } catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
</script>

<template>
  <button v-if="!batch" class="primary" @click="open">{{ active ? states[active.status] : '生成视频' }}</button>
  <dialog ref="dialog" @cancel="busy && $event.preventDefault()" aria-label="分镜视频">
    <header><h2>{{ batch ? '批量生成 · ' + batch.length + ' 个分镜' : block.title + ' · 视频生成' }}</h2><button class="secondary-button" :disabled="busy" @click="dialog?.close()">关闭</button></header>
    <div v-for="t in tasks" :key="t.id" class="task">
      <span>#{{ t.id }} · {{ t.model }} · {{ states[t.status] }} {{ t.remote_id }}</span>
      <button v-if="t.status === 'paused'" class="secondary-button" :disabled="!!active || busy" @click="submit(t)">继续查询和下载</button>
      <p v-if="t.error" role="alert">{{ t.error }}</p>
      <video v-if="t.status === 'completed'" controls preload="none" :src="'/api' + url + '/' + t.id + '/file'"></video>
    </div>
    <p v-if="!batch && missing.length" role="alert">请先核对或忽略以下引用：{{ missing.join('、') }}</p>
    <fieldset v-if="!active && (batch || !missing.length)" :disabled="busy || loading">
      <p v-if="!channels.length">请到设置中启用视频插件、添加视频渠道并勾选模型。</p>
      <template v-else>
        <div class="fields">
          <label>视频渠道<select v-model="channelId" @change="readModels">
            <option v-for="c in channels" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select></label>
          <label>视频模型<select v-model="modelId">
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.name }}</option>
          </select></label>
        </div>
        <p v-if="loading">读取模型中…</p>
        <button v-else-if="!caps" class="secondary-button" @click="readModels">读取模型</button>
        <p v-if="batch"><label><input type="checkbox" v-model="useBlockTime"> 使用各区块原始时长</label></p>
        <div v-if="caps" class="fields">
          <label v-if="!batch || !useBlockTime">时长<select v-model="duration"><option v-for="s in caps.durations" :key="s" :value="s">{{ s }} 秒</option></select></label>
          <label>画幅<select v-model="ratio"><option v-for="r in caps.aspect_ratios" :key="r">{{ r }}</option></select></label>
          <label>分辨率<select v-model="resolution"><option v-for="r in caps.resolutions" :key="r" :value="r">{{ r === 'auto' ? '渠道默认' : r }}</option></select></label>
        </div>
        <details v-if="style" class="style-preview">
          <summary>视频风格 · {{ style.name }}（自动添加在最前面）</summary>
          <p>{{ style.prompt }}</p>
        </details>
        <div v-if="hasVoices && caps" class="voices">
          <h3>角色音色</h3>
          <p v-if="!caps.max_audios" role="status">当前模型不支持音频参考，将只发送图片，不附加音色说明。</p>
          <template v-else>
            <p>勾选的音频会随视频请求上传。天悦和器灵使用 TOS。取消勾选不影响资产绑定。</p>
            <template v-for="b in batch ?? [block]" :key="b.position">
              <div v-if="availableVoices(b).length">
                <strong v-if="batch">{{ b.title }}</strong>
                <label v-for="id in availableVoices(b)" :key="id">
                  <input type="checkbox" :checked="!muted.has(voiceKey(b, id))"
                    @change="muted.has(voiceKey(b, id)) ? muted.delete(voiceKey(b, id)) : muted.add(voiceKey(b, id))">
                  {{ assets.get(id)?.name }} {{ assets.get(id)?.variant }} · {{ assets.get(id)?.audio_seconds?.toFixed(1) }} 秒
                </label>
                <p v-if="!batch && audioMapping(b)">{{ audioMapping(b) }}</p>
              </div>
            </template>
          </template>
        </div>
        <template v-if="batch">
          <p>将使用各分镜已保存的正文和全部已绑定图片。展开可核对上传顺序和提示词。</p>
          <p v-if="caps && invalidTimes.length" role="alert">以下分镜时长缺失或模型不支持，请取消原始时长并统一选择：{{ invalidTimes.map(r => r.block.title).join('、') }}</p>
          <div class="batch-list">
            <details v-for="row in batchRows" :key="row.block.position">
              <summary>{{ row.block.title }} · {{ row.seconds || '未知' }} 秒 · {{ row.ids.length }} 张图 · {{ voiceIds(row.block).length }} 段音频</summary>
              <p>{{ mappingFor(row.block, row.ids) }}</p>
              <p v-if="audioMapping(row.block)">{{ audioMapping(row.block) }}</p>
              <p>{{ row.block.content }}</p>
            </details>
          </div>
        </template>
        <template v-else>
        <h3>参考图 · 已选 {{ chosen.length }} / {{ imageLimit }} 张</h3>
        <p v-if="!ready.length">至少需要一张已生成并绑定到当前分镜的图片。</p>
        <div class="images">
          <label v-for="id in all" :key="id">
            <input type="checkbox" v-model="chosen" :value="id" :disabled="!ready.includes(id)">
            <img v-if="ready.includes(id)" :src="image(id)" alt="">
            {{ assets.get(id)?.name }} {{ assets.get(id)?.variant }} {{ ready.includes(id) ? '' : '（待生图）' }}
          </label>
        </div>
        <h3>提交提示词</h3>
        <textarea v-if="chosen.length" v-model="mappingDraft" aria-label="参考图片编号"
          :rows="Math.min(5, chosen.length)" />
        <textarea v-model="prompt" rows="7" aria-label="本次视频提示词"></textarea>
        <p>重新勾选会按选择顺序重建编号说明。多造型可在正文中用 @图片1 等标记指定对应镜头。此处修改仅用于本次生成，长期保存请在分镜正文中点「编辑提示词」。</p>
        </template>
        <p v-if="caps?.note">{{ caps.note }}</p>
        <p v-if="caps">{{ caps.upload_notice || '参考图片将由所选插件处理并上传。' }} 提交后渠道可能计费。</p>
        <p v-if="limitError" role="alert">{{ limitError }}</p>
        <p v-if="channel?.base_url.startsWith('http:')" role="alert">当前网关使用 HTTP，密钥和提示词将明文传输。</p>
        <button class="primary" :disabled="busy || loading || !caps || !!limitError || (batch ? !!invalidTimes.length : !chosen.length || !prompt.trim())" @click="submit()">
          {{ busy ? '提交中…' : batch ? '确认生成 ' + batch.length + ' 个视频' : '确认上传并生成视频' }}
        </button>
      </template>
    </fieldset>
    <p v-if="error" role="alert">{{ error }}</p>
  </dialog>
</template>

<style scoped>
.voices { background: #f6f7fc; border-radius: 10px; padding: 12px 14px; max-height: 28dvh; overflow: auto; }
.voices h3 { margin: 0; }
.voices label { display: inline-flex; align-items: center; gap: 5px; margin: 6px 12px 6px 0; cursor: pointer; }
.voices strong { margin-right: 12px; }
.voices p { margin: 6px 0; font-size: 13px; }
.voices input { accent-color: var(--blue); }
.style-preview { margin: 14px 0; background: #f5f5ff; padding: 12px; border-radius: 9px; overflow-wrap: anywhere; }
.style-preview summary { cursor: pointer; color: var(--blue); }
.style-preview p { white-space: pre-wrap; line-height: 1.7; }
dialog { width: min(780px, 94vw); max-height: 90dvh; padding: 22px; border: 0; border-radius: 16px; color: inherit; }
dialog::backdrop { background: #10183066; }
header { display: flex; justify-content: space-between; align-items: center; }
h2 { font-size: 19px; margin: 0; }
h3 { font-size: 15px; }
fieldset { border: 0; padding: 0; margin: 15px 0 0; min-width: 0; }
.primary { background: var(--blue); color: white; padding: 10px 16px; border-radius: 9px; border: 0; }
.fields, .images { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 12px; }
.fields label { flex: 1; display: grid; gap: 6px; min-width: 140px; }
select, textarea { padding: 9px; border: 1px solid var(--border); color: inherit; border-radius: 8px; min-width: 0; width: 100%; }
.images label { display: flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
.images input { accent-color: var(--blue); }
img { width: 64px; height: 44px; object-fit: contain; }
p { font: inherit; line-height: 1.6; color: var(--dim); white-space: pre-wrap; overflow-wrap: anywhere; }
.task { background: #f4f5fc; border-radius: 10px; padding: 12px; margin-top: 10px; overflow-wrap: anywhere; }
video { display: block; width: 100%; max-height: 36dvh; margin-top: 10px; background: black; }
.batch-list { max-height: 32dvh; overflow: auto; background: #f5f6fa; border-radius: 10px; }
details { padding: 10px 14px; border-bottom: 1px solid var(--border); }
summary { cursor: pointer; }
[role=alert] { color: #ae3434; }
</style>
