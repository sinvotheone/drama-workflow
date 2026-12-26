<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { modelChannelsApi, type ModelChannel, type ModelKind, type ProbeResult, type PluginInfo, type PluginReport, type ProtocolCatalog } from '../../api/modelChannels'
import ModelChannelCard from './ModelChannelCard.vue'
import ModelChannelEditor from './ModelChannelEditor.vue'

import PluginSourceDrawer from './PluginSourceDrawer.vue'

const viewer = ref<InstanceType<typeof PluginSourceDrawer>>()
const kinds = [
  { id: 'image', label: '图片' },
  { id: 'video', label: '视频' },
] as const
const channels = ref<ModelChannel[]>([])
const protocols = ref<ProtocolCatalog>({ image: [], video: [] })
const selected = ref<ModelKind | 'all'>('all')
const editor = ref<{ channel?: ModelChannel; initialKind: ModelKind }>()
const results = reactive(new Map<number, ProbeResult>())
const testing = reactive(new Set<number>())
const loading = ref(true)
const error = ref('')
const notice = ref('')
const report = ref<PluginReport>()
const updating = ref(false)

async function refresh(plugin?: PluginInfo) {
  if (plugin && !plugin.enabled && !window.confirm(
    '启用「' + plugin.name + '」将执行 ' + plugin.folder + '/main.py。插件可访问本机文件、网络和渠道密钥。仅启用可信来源，是否继续？'
  )) return
  updating.value = true
  error.value = notice.value = ''
  try {
    report.value = plugin ? await modelChannelsApi.switchPlugin(plugin) : await modelChannelsApi.scan()
    protocols.value = await modelChannelsApi.protocols()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '插件操作失败'
  } finally {
    updating.value = false
  }
}

const groups = computed(() => kinds.map(kind => ({
  ...kind, channels: channels.value.filter(channel => channel.kind === kind.id),
})))
const visibleGroups = computed(() => groups.value.filter(group =>
  selected.value === 'all' ? group.channels.length > 0 : group.id === selected.value,
))

onMounted(async () => {
  try {
    const [list, catalog, plugins] = await Promise.all([
      modelChannelsApi.list(), modelChannelsApi.protocols(), modelChannelsApi.plugins(),
    ])
    report.value = plugins
    channels.value = list
    protocols.value = catalog
  } catch {
    error.value = '无法读取模型渠道，请检查本地服务后刷新页面。'
  } finally {
    loading.value = false
  }
})

function openEditor(channel?: ModelChannel) {
  error.value = ''
  notice.value = ''
  editor.value = { channel, initialKind: selected.value === 'all' ? 'image' : selected.value }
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
        <p>每个渠道使用一种请求协议，可配置多个模型 ID。测试连接只检查模型列表。</p>
      </div>
      <button class="primary-button" type="button" :disabled="loading" @click="openEditor()">＋ 新增渠道</button>
    </div>

    <div class="model-switch" aria-label="模型类型">
      <button :aria-pressed="selected === 'all'" @click="selected = 'all'">全部 ({{ channels.length }})</button>
      <button v-for="group in groups" :key="group.id" :aria-pressed="selected === group.id" @click="selected = group.id">
        {{ group.label }} ({{ group.channels.length }})
      </button>
    </div>

    <details v-if="report && selected !== 'image'" class="plugins" :open="selected === 'video'">
      <summary>视频插件 · {{ report.plugins.length + 1 }}</summary>
      <div class="plugin-row">
        <span>插件目录　{{ report.directory }}</span>
        <button class="secondary-button" @click="viewer?.open()">插件示例</button>
        <button class="secondary-button" :disabled="updating" @click="refresh()">重新扫描</button>
      </div>
      <p v-for="issue in report.errors" :key="issue" class="feedback error">{{ issue }}</p>
      <div class="plugin-grid">
        <article>
          <div class="plugin-row"><b>Tianyue · 天悦</b><small>内置</small></div>
          <code>tianyue</code>
          <p>从天悦目录读取模型，支持参考图上传、视频生成与下载。</p>
          <footer><span>已启用</span><button @click="viewer?.open('tianyue')">查看源码 ↗</button></footer>
        </article>
        <article v-for="plugin in report.plugins" :key="plugin.id">
          <div class="plugin-row"><b>{{ plugin.name }}</b><small>外部 · v{{ plugin.version }}</small></div>
          <code>{{ plugin.id }}</code>
          <p>{{ plugin.author || '未署名' }} · {{ plugin.folder }}/main.py</p>
          <footer>
            <button role="switch" :aria-checked="plugin.enabled" :disabled="updating" @click="refresh(plugin)">
              {{ plugin.enabled ? '已启用' : '未启用' }}
            </button>
            <button @click="viewer?.open(plugin.id)">查看源码 ↗</button>
          </footer>
        </article>
      </div>
    </details>

    <div class="channels-content">
      <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
      <p v-if="notice" class="feedback" role="status">{{ notice }}</p>
      <p v-if="loading" class="channel-empty" role="status">正在读取渠道…</p>
      <p v-else-if="visibleGroups.length === 0" class="channel-empty">暂无模型渠道</p>
      <div v-for="group in visibleGroups" :key="group.id" class="channel-group">
        <h3>{{ group.label }}</h3>
        <p v-if="!group.channels.length" class="channel-empty">暂无{{ group.label }}渠道</p>
        <ModelChannelCard v-for="channel in group.channels" :key="channel.id" :channel="channel"
          :protocol-name="protocols[channel.kind].find(item => item.id === channel.protocol_id)?.name"
          :testing="testing.has(channel.id)" :result="results.get(channel.id)"
          @test="test(channel)" @edit="openEditor(channel)" @remove="remove(channel)" />
      </div>
    </div>

    <ModelChannelEditor v-if="editor" :protocols="protocols" :channel="editor.channel" :initial-kind="editor.initialKind"
      @source="viewer?.open($event)" @close="editor = undefined" @saved="onSaved" />
    <PluginSourceDrawer ref="viewer" />
  </section>
</template>

<style scoped>
.plugins { margin: 16px 24px; padding: 14px; background: #f7f8fb; border-radius: 12px; font-size: 14px; }
summary { cursor: pointer; font-weight: 600; }
.plugin-row { display: flex; gap: 12px; align-items: center; justify-content: space-between; margin-top: 10px; }
.plugin-row span { overflow-wrap: anywhere; user-select: text; }
.plugin-row button { flex-shrink: 0; }
 .plugin-row > span { flex: 1; color: var(--muted); font-size: 13px; }
.plugin-row { flex-wrap: wrap; }
.plugin-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(290px, 100%), 1fr)); gap: 14px; margin-top: 14px; }
.plugin-grid article { display: flex; flex-direction: column; background: white; padding: 16px; border-radius: 12px; border: 1px solid #e1e5ef; overflow-wrap: anywhere; }
article .plugin-row { margin: 0 0 5px; }
article code, article p { color: #606c81; font-size: 13px; line-height: 1.6; }
article small { background: #efefff; color: #4841bd; border-radius: 6px; padding: 3px 7px; }
footer { display: flex; justify-content: space-between; align-items: center; margin-top: auto; border-top: 1px solid #eef0f4; padding-top: 12px; color: #247556; font-size: 13px; }
footer button { color: #5048db; border: 0; background: none; padding: 3px 0; }
footer button[role=switch] { display: flex; align-items: center; gap: 6px; color: #606c81; }
footer button[role=switch]::before { content: ''; width: 28px; height: 16px; border-radius: 10px; background: radial-gradient(circle at 8px, white 5px, transparent 6px), #acb4c4; }
footer button[aria-checked=true]::before { background: radial-gradient(circle at 20px, white 5px, transparent 6px), #5048db; }
</style>
