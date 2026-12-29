<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { modelChannelsApi, type ChannelDraft, type ModelChannel, type ModelKind, type ProbeResult, type VideoModel, type ProtocolCatalog } from '../../api/modelChannels'
import ModelProbeStatus from './ModelProbeStatus.vue'

const props = defineProps<{ channel?: ModelChannel; initialKind: ModelKind; protocols: ProtocolCatalog }>()
const emit = defineEmits<{ saved: [channel: ModelChannel]; close: []; source: [id?: string] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const urlInput = ref<HTMLInputElement | null>(null)
const modelInput = ref('')
const busy = ref<'models' | 'test' | 'save' | 'key' | null>(null)
const keyVisible = ref(false)
const revealedKey = ref('')
const error = ref('')
const probe = ref<ProbeResult>()
const draft = reactive<ChannelDraft>({
  name: props.channel?.name ?? '',
  kind: props.channel?.kind ?? props.initialKind,
  protocol_id: props.channel ? props.channel.protocol_id : props.protocols[props.initialKind][0]?.id ?? null,
  base_url: props.channel?.base_url ?? '',
  models: [...(props.channel?.models ?? [])],
  api_key: '',
  max_reference_images: props.channel?.max_reference_images ?? 4,
})

const available = computed(() => props.protocols[draft.kind])
watch(() => draft.kind, kind => {
  draft.protocol_id = props.channel?.kind === kind ? props.channel.protocol_id : available.value[0]?.id ?? null
})

onMounted(() => dialog.value?.showModal())
watch(() => [draft.base_url, draft.api_key], () => { probe.value = undefined })

const keyInput = computed({
  get: () => draft.api_key || (keyVisible.value ? revealedKey.value : ''),
  set: (value: string) => {
    draft.api_key = value
    revealedKey.value = ''
  },
})

async function toggleKeyVisibility() {
  if (keyVisible.value) {
    keyVisible.value = false
    revealedKey.value = ''
    return
  }
  if (!draft.api_key && props.channel?.has_api_key) {
    error.value = ''
    busy.value = 'key'
    try {
      const result = await modelChannelsApi.revealKey(props.channel.id)
      revealedKey.value = result.api_key
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '无法读取已保存的密钥'
      return
    } finally {
      busy.value = null
    }
  }
  keyVisible.value = true
}

function addModels(value = modelInput.value) {
  const incoming = value.trim().split(/[,，\s]+/).filter(Boolean)
  draft.models = [...new Set([...draft.models, ...incoming])]
  modelInput.value = ''
}

function pasteModels(event: ClipboardEvent) {
  const text = event.clipboardData?.getData('text') ?? ''
  if (/[,，\r\n]/.test(text)) {
    event.preventDefault()
    addModels(text)
  }
}

async function save() {
  addModels()
  error.value = ''
  busy.value = 'save'
  try {
    const saved = props.channel
      ? await modelChannelsApi.update(props.channel.id, draft)
      : await modelChannelsApi.create(draft)
    emit('saved', saved)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败'
  } finally {
    busy.value = null
  }
}

const discovered = ref<VideoModel[]>()
watch(() => [draft.protocol_id, draft.kind, draft.base_url, draft.api_key], () => { discovered.value = undefined })

async function readModels() {
  if (!draft.protocol_id || !urlInput.value?.reportValidity()) return
  error.value = ''
  busy.value = 'models'
  discovered.value = undefined
  try {
    const existing = props.channel?.kind === 'video' && props.channel.protocol_id === draft.protocol_id
    discovered.value = await modelChannelsApi.videoModels(draft.protocol_id, {
      channel_id: existing ? props.channel?.id : undefined,
      base_url: draft.base_url, api_key: draft.api_key,
    })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取模型失败'
  } finally {
    busy.value = null
  }
}

async function test() {
  if (!urlInput.value?.reportValidity()) return
  error.value = ''
  probe.value = undefined
  busy.value = 'test'
  try {
    probe.value = await modelChannelsApi.test({
      channel_id: props.channel?.id, base_url: draft.base_url, api_key: draft.api_key,
    })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '测试失败'
  } finally {
    busy.value = null
  }
}

function applySuggestedBase() {
  if (probe.value?.suggested_base_url) draft.base_url = probe.value.suggested_base_url
}

function cancel() {
  if (!busy.value) emit('close')
}
</script>

<template>
  <dialog ref="dialog" class="channel-dialog" aria-labelledby="channel-dialog-title" @cancel.prevent="cancel">
    <div class="panel-heading">
      <h2 id="channel-dialog-title">{{ channel ? '编辑模型渠道' : '新增模型渠道' }}</h2>
    </div>
    <form class="panel-form channel-form" @submit.prevent="save">
      <fieldset :disabled="Boolean(busy)">
        <div class="field-grid">
          <label class="field">
            <span>渠道名称</span>
            <input v-model.trim="draft.name" maxlength="100" placeholder="例如 我的图片渠道" required>
          </label>
          <label class="field">
            <span>模型类型</span>
            <select v-model="draft.kind">
              <option value="image">图片</option>
              <option value="video">视频</option>
            </select>
          </label>
        </div>
        <div class="field">
          <div class="protocol-label">
            <label for="channel-protocol">请求协议</label>
            <template v-if="draft.kind === 'video'">
              <button v-if="draft.protocol_id" type="button" @click="emit('source', draft.protocol_id)">查看源码</button>
              <button type="button" @click="emit('source')">插件示例</button>
            </template>
          </div>
          <select id="channel-protocol" v-model="draft.protocol_id" :disabled="!available.length && !draft.protocol_id" :required="draft.kind === 'image'">
            <option v-if="draft.protocol_id && !available.some(p => p.id === draft.protocol_id)" disabled
              :value="draft.protocol_id">{{ draft.protocol_id }}（插件不可用）</option>
            <option v-if="draft.kind === 'video' && available.length" :value="null">暂不选择</option>
            <option v-if="!available.length" :value="null">暂无可用协议，可先保存渠道</option>
            <option v-for="protocol in available" :key="protocol.id" :value="protocol.id">{{ protocol.name }}</option>
          </select>
        </div>
        <label class="field">
          <span>Base URL</span>
          <input ref="urlInput" v-model.trim="draft.base_url" type="url" placeholder="https://api.example.com/v1" required>
        </label>
        <label v-if="draft.kind === 'image'" class="field">
          <span>单次生图参考图上限</span>
          <input v-model.number="draft.max_reference_images" type="number" min="0" max="128" step="1" required>
          <small>按渠道实际支持的张数填写。填 0 禁用参考图。</small>
        </label>
        <p v-if="draft.protocol_id === 'tianyue' && draft.kind === 'video'">
          填写天悦视频网关地址，建议使用 HTTPS。公开目录不验证网关密钥。参考图片将上传至 imageproxy.zhongzhuan.chat。
        </p>
        <div class="field">
          <label for="channel-api-key">API Key</label>
          <div class="channel-key-input">
            <input id="channel-api-key" v-model="keyInput" :type="keyVisible ? 'text' : 'password'"
              autocomplete="new-password" spellcheck="false"
              :placeholder="channel?.has_api_key ? '已保存，留空沿用' : '输入服务商提供的 API Key'">
            <button type="button" class="key-visibility-button" aria-controls="channel-api-key"
              :aria-label="keyVisible ? '隐藏 API Key' : '显示 API Key'"
              :title="keyVisible ? '隐藏 API Key' : '显示 API Key'" :aria-pressed="keyVisible"
              @click="toggleKeyVisibility">
              <span class="key-eye" aria-hidden="true"></span>
            </button>
          </div>
        </div>

        <div v-if="draft.kind === 'video' && draft.protocol_id" class="plugin-models">
          <button class="secondary-button" type="button" @click="readModels">
            {{ busy === 'models' ? '正在读取…' : '从插件读取模型' }}
          </button>
          <p v-if="discovered && !discovered.length">插件未返回模型。</p>
          <div v-if="discovered?.length" class="discovered">
            <label v-for="item in discovered" :key="item.id">
              <input v-model="draft.models" type="checkbox" :value="item.id">
              <span>{{ item.name }}<template v-if="item.name !== item.id"> · {{ item.id }}</template>
                <small>{{ item.capabilities.resolutions.map(r => r === 'auto' ? '渠道默认' : r).join(' / ') }} · {{ item.capabilities.durations.join('、') }} 秒
                  · {{ item.capabilities.aspect_ratios.join(' / ') }}</small>
                <small v-if="item.capabilities.modes.includes('reference') && item.capabilities.max_images">
                  参考图上限 {{ Math.min(item.capabilities.max_images, item.capabilities.max_total_references ?? 128) }} 张 · {{ item.capabilities.max_audios ? '支持音频参考' : '不支持音频' }} · {{ item.capabilities.upload_notice }}
                </small>
                <small v-else>当前分镜页不支持该型号的生成模式</small>
              </span>
            </label>
          </div>
        </div>
        <div class="model-ids">
          <label class="field" for="channel-model-input">模型 ID</label>
          <div class="model-input-row">
            <input id="channel-model-input" v-model.trim="modelInput" type="text" placeholder="输入模型 ID 后回车"
              @keydown.enter.prevent="addModels()" @paste="pasteModels">
            <button class="secondary-button" type="button" :disabled="!modelInput" @click="addModels()">添加</button>
          </div>
          <ul v-if="draft.models.length" class="model-tags editable" aria-label="已添加模型">
            <li v-for="model in draft.models" :key="model">
              {{ model }}
              <button type="button" :aria-label="'移除 ' + model" @click="draft.models = draft.models.filter(item => item !== model)">×</button>
            </li>
          </ul>
        </div>
      </fieldset>

      <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
      <ModelProbeStatus v-if="probe" :result="probe" />
      <button v-if="probe?.suggested_base_url" class="quiet-button apply-probe-url" type="button"
        :disabled="Boolean(busy)" @click="applySuggestedBase">使用建议地址</button>
      <div class="form-actions">
        <button v-if="draft.protocol_id !== 'tianyue'" class="secondary-button test-draft-button" type="button" :disabled="Boolean(busy)" @click="test">{{ busy === 'test' ? '测试中…' : '测试连接' }}</button>
        <button class="quiet-button" type="button" :disabled="Boolean(busy)" @click="cancel">取消</button>
        <button class="primary-button" :disabled="Boolean(busy)">{{ busy === 'save' ? '正在保存…' : '保存渠道' }}</button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
.protocol-label { display: flex; align-items: center; gap: 14px; }
.protocol-label label { margin-right: auto; }
.protocol-label button { padding: 0; color: #5048db; border: 0; background: none; font-size: 13px; }
.discovered { max-height: 180px; overflow: auto; margin-top: 8px; }
.discovered label { display: flex; align-items: flex-start; gap: 8px; padding: 8px; font-size: 14px; cursor: pointer; overflow-wrap: anywhere; }
.discovered small { display: block; color: var(--muted); margin-top: 3px; }
</style>
