<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { modelChannelsApi, type ModelChannel, type ModelKind, type ProbeResult } from '../../api/modelChannels'
import ModelChannelCard from './ModelChannelCard.vue'
import ModelChannelEditor from './ModelChannelEditor.vue'

const kinds = [
  { id: 'text', label: '文本' },
  { id: 'image', label: '图片' },
  { id: 'video', label: '视频' },
] as const
const channels = ref<ModelChannel[]>([])
const selected = ref<ModelKind | 'all'>('all')
const editor = ref<{ channel?: ModelChannel; initialKind: ModelKind }>()
const results = reactive(new Map<number, ProbeResult>())
const testing = reactive(new Set<number>())
const loading = ref(true)
const error = ref('')
const notice = ref('')

const groups = computed(() => kinds.map(kind => ({
  ...kind, channels: channels.value.filter(channel => channel.kind === kind.id),
})))
const visibleGroups = computed(() => groups.value.filter(group =>
  selected.value === 'all' ? group.channels.length > 0 : group.id === selected.value,
))

onMounted(async () => {
  try {
    channels.value = await modelChannelsApi.list()
  } catch {
    error.value = '无法读取模型渠道，请检查本地服务后刷新页面。'
  } finally {
    loading.value = false
  }
})

function openEditor(channel?: ModelChannel) {
  error.value = ''
  notice.value = ''
  editor.value = { channel, initialKind: selected.value === 'all' ? 'text' : selected.value }
}

function onSaved(channel: ModelChannel) {
  const index = channels.value.findIndex(item => item.id === channel.id)
  if (index < 0) channels.value.push(channel)
  else channels.value[index] = channel
  if (selected.value !== 'all') selected.value = channel.kind
  results.delete(channel.id)
  editor.value = undefined
  notice.value = '渠道已保存'
}

async function test(channel: ModelChannel) {
  results.delete(channel.id)
  testing.add(channel.id)
  try {
    results.set(channel.id, await modelChannelsApi.test({ channel_id: channel.id }))
  } catch (cause) {
    results.set(channel.id, {
      reachable: false, ok: false, suggested_base_url: null, status_code: null,
      error: cause instanceof Error ? cause.message : '测试失败',
    })
  } finally {
    testing.delete(channel.id)
  }
}

async function remove(channel: ModelChannel) {
  if (!window.confirm('删除「' + channel.name + '」及其模型配置？')) return
  error.value = ''
  notice.value = ''
  testing.add(channel.id)
  try {
    await modelChannelsApi.remove(channel.id)
    channels.value = channels.value.filter(item => item.id !== channel.id)
    results.delete(channel.id)
    notice.value = '渠道已删除'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
  } finally {
    testing.delete(channel.id)
  }
}
</script>

<template>
  <section class="settings-panel" aria-labelledby="models-heading">
    <div class="panel-heading channel-heading">
      <div>
        <h2 id="models-heading">模型服务</h2>
        <p>每个渠道可配置多个模型 ID。</p>
      </div>
      <button class="primary-button" type="button" :disabled="loading" @click="openEditor()">＋ 新增渠道</button>
    </div>

    <div class="model-switch" aria-label="模型类型">
      <button :aria-pressed="selected === 'all'" @click="selected = 'all'">全部 ({{ channels.length }})</button>
      <button v-for="group in groups" :key="group.id" :aria-pressed="selected === group.id" @click="selected = group.id">
        {{ group.label }} ({{ group.channels.length }})
      </button>
    </div>

    <div class="channels-content">
      <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
      <p v-if="notice" class="feedback" role="status">{{ notice }}</p>
      <p v-if="loading" class="channel-empty" role="status">正在读取渠道…</p>
      <p v-else-if="visibleGroups.length === 0" class="channel-empty">暂无模型渠道</p>
      <div v-for="group in visibleGroups" :key="group.id" class="channel-group">
        <h3>{{ group.label }}</h3>
        <p v-if="!group.channels.length" class="channel-empty">暂无{{ group.label }}渠道</p>
        <ModelChannelCard v-for="channel in group.channels" :key="channel.id" :channel="channel"
          :testing="testing.has(channel.id)" :result="results.get(channel.id)"
          @test="test(channel)" @edit="openEditor(channel)" @remove="remove(channel)" />
      </div>
    </div>

    <ModelChannelEditor v-if="editor" :channel="editor.channel" :initial-kind="editor.initialKind"
      @close="editor = undefined" @saved="onSaved" />
  </section>
</template>
