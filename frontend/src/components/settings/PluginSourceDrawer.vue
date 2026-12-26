<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import hljs from 'highlight.js/lib/core'
import python from 'highlight.js/lib/languages/python'
import json from 'highlight.js/lib/languages/json'
import 'highlight.js/styles/github-dark.css'
import example from '../../../../examples/video-plugins/plugin-example.py?raw'
import base from '../../../../backend/plugins/base.py?raw'
import { modelChannelsApi, type PluginSource } from '../../api/modelChannels'

hljs.registerLanguage('python', python)
hljs.registerLanguage('json', json)

const dialog = ref<HTMLDialogElement>()
const plugin = shallowRef<PluginSource>()
const key = ref('')
const filename = ref('')
const error = ref('')
const feedback = ref('')
const panel = ref<HTMLElement>()
const templateName = 'plugin-example.py'
const files = computed(() => {
  const p = plugin.value
  const result = []
  if (p) {
    result.push({ name: p.filename, text: p.source })
    if (p.manifest !== null) result.push({ name: 'manifest.json', text: p.manifest })
  }
  result.push({ name: templateName, text: example }, { name: 'base.py', text: base })
  return result
})
const file = computed(() => files.value.find(f => f.name === filename.value))
const highlighted = computed(() => {
  if (!file.value) return ''
  const language = file.value.name.endsWith('.json') ? 'json' : 'python'
  return hljs.highlight(file.value.text, { language }).value
})
const lines = computed(() => (file.value?.text ?? '').split('\n').length)

function select(name: string) {
  filename.value = name
  feedback.value = ''
  panel.value?.scrollTo(0, 0)
}

async function open(id = '') {
  key.value = id
  plugin.value = undefined
  error.value = ''
  select(id ? '' : templateName)
  dialog.value?.showModal()
  if (!id) return
  try {
    const result = await modelChannelsApi.source(id)
    if (key.value !== id) return
    plugin.value = result
    if (!filename.value) select(result.filename)
  } catch (cause) {
    if (key.value === id) error.value = cause instanceof Error ? cause.message : '读取源码失败'
  }
}

async function copy() {
  if (!file.value) return
  try {
    await navigator.clipboard.writeText(file.value.text)
    feedback.value = '已复制'
  } catch {
    feedback.value = '请手动复制'
  }
}
defineExpose({ open })
</script>

<template>
  <dialog class="source-drawer" ref="dialog" aria-labelledby="source-title" @click.self="dialog?.close()">
    <div class="sheet">
      <header>
        <div class="mark" aria-hidden="true">&lt;/&gt;</div>
        <div class="heading">
          <h2 id="source-title">{{ plugin?.name || key || '视频插件开发示例' }}</h2>
          <div v-if="plugin" class="meta">
            <code>{{ key }}</code><span>v{{ plugin.version }}</span>
            <span>{{ key === 'tianyue' ? '内置' : plugin.enabled ? '已启用' : '未启用' }}</span>
          </div>
          <small v-else>视频插件 · API v1</small>
        </div>
        <button aria-label="关闭源码" class="close" @click="dialog?.close()">×</button>
      </header>
      <nav aria-label="插件文件">
        <button v-for="f in files" :key="f.name" :aria-pressed="filename === f.name" @click="select(f.name)">
          {{ f.name }}
        </button>
      </nav>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="file">
        <div class="tools">
          <span>{{ filename === templateName ? '开发模板' : filename === 'base.py' ? '插件接口' : '插件源码' }} · 只读</span>
          <button @click="copy">{{ feedback || '复制源码' }}</button>
        </div>
        <div class="source" ref="panel" tabindex="0" :aria-label="file.name">
          <pre class="numbers" aria-hidden="true">{{ Array.from({ length: lines }, (_, i) => i + 1).join('\n') }}</pre>
          <pre class="hljs"><code v-html="highlighted"></code></pre>
        </div>
      </template>
      <p v-else-if="!error">正在读取源码…</p>
    </div>
  </dialog>
</template>

<style scoped>
.source-drawer { position: fixed; inset: 0 0 0 auto; margin: 0; padding: 0; border: 0; width: min(850px, 94vw); max-width: none; height: 100dvh; max-height: none; background: #fff; color: #192135; box-shadow: -12px 0 50px #17213c26; }
.source-drawer::backdrop { background: #11182770; backdrop-filter: blur(3px); }
.sheet { display: flex; flex-direction: column; height: 100%; padding: 24px; }
header, .meta, nav, .tools { display: flex; align-items: center; gap: 12px; }
.heading { flex: 1; min-width: 0; overflow-wrap: anywhere; }
h2 { font-size: 20px; margin: 0 0 5px; }
button { border: 0; background: transparent; color: inherit; }
.mark, .close { display: grid; place-items: center; border-radius: 10px; }
.mark { width: 44px; height: 44px; background: #ececff; color: #5048db; font: bold 17px Consolas, monospace; }
.close { width: 34px; height: 34px; font-size: 24px; background: #f4f5f9; }
.meta, small, .tools { font-size: 13px; color: #606c81; }
.meta { flex-wrap: wrap; gap: 8px; }
.meta span { background: #f0f2f6; padding: 2px 7px; border-radius: 5px; }
nav { margin-top: 20px; border-bottom: 1px solid #e3e6ef; overflow-x: auto; flex-shrink: 0; }
nav button { padding: 10px 3px; white-space: nowrap; border-bottom: 2px solid transparent; font-size: 14px; }
nav button[aria-pressed=true] { color: #5048db; border-color: currentColor; font-weight: 650; }
.tools { justify-content: space-between; margin: 12px 0; }
.tools button { border: 1px solid #dddfea; color: #343d54; padding: 6px 12px; border-radius: 7px; }
.source { display: flex; align-items: flex-start; flex: 1; overflow: auto; background: #0d1117; border-radius: 12px; }
pre, pre code { font: 13px/1.8 Consolas, "Microsoft YaHei UI", monospace; }
pre { margin: 0; padding: 16px; user-select: text; tab-size: 4; }
.numbers { position: sticky; left: 0; background: #0d1117; color: #8391a5; border-right: 1px solid #293243; text-align: right; user-select: none; }
[role=alert] { color: #a73030; }
@media(max-width: 600px) { .sheet { padding: 14px; } }
</style>
