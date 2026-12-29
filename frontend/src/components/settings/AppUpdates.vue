<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

type Phase = 'unsupported' | 'idle' | 'checking' | 'current' | 'error' | 'available'
  | 'downloading' | 'ready' | 'installing'
interface UpdateState {
  currentVersion: string
  phase: Phase
  version?: string
  notes?: string
  progress?: number
  message?: string
}

declare global {
  interface Window {
    appUpdates?: {
      state(): Promise<UpdateState>
      check(): Promise<UpdateState>
      download(): Promise<UpdateState>
      install(): Promise<UpdateState>
      openReleases(): Promise<void>
    }
  }
}
const releases = 'https://github.com/sinvotheone/drama-workflow/releases'
const bridge = window.appUpdates
const status = ref<UpdateState>()
const error = ref('')
const busy = ref(false)
let timer: number | undefined

async function refresh() {
  if (!bridge) return
  try { status.value = await bridge.state() }
  catch { error.value = '无法读取应用更新状态。' }
}
async function run(action: 'check' | 'download' | 'install') {
  if (!bridge || busy.value) return
  busy.value = true
  error.value = ''
  try { status.value = await bridge[action]() }
  catch { error.value = '无法执行更新操作，请重新打开应用后重试。' }
  finally { busy.value = false }
}
async function openReleases() {
  try { await bridge?.openReleases() }
  catch { error.value = '无法打开浏览器。' }
}

onMounted(() => {
  if (!bridge) return
  void refresh()
  timer = window.setInterval(refresh, 750)
})
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <section class="settings-panel update-panel" aria-labelledby="updates-title">
    <header class="panel-heading">
      <h2 id="updates-title">应用更新</h2>
      <p v-if="status">当前版本 v{{ status.currentVersion }}</p>
    </header>
    <div class="panel-form">
      <p v-if="!bridge || status?.phase === 'unsupported'">应用内更新适用于 Windows 安装版。</p>
      <p v-else-if="!status">正在读取更新状态…</p>
      <p v-else-if="status.phase === 'checking'" role="status">正在检查 GitHub Releases…</p>
      <p v-else-if="status.phase === 'current'" role="status">当前已是最新版本。</p>
      <p v-else-if="status.phase === 'available'">发现新版本 v{{ status.version }}。</p>
      <template v-else-if="status.phase === 'downloading'">
        <p role="status">正在下载 v{{ status.version }} · {{ Math.round(status.progress ?? 0) }}%</p>
        <progress :value="status.progress ?? 0" max="100" aria-label="更新下载进度"></progress>
      </template>
      <p v-else-if="status.phase === 'ready'" role="status">v{{ status.version }} 已下载，重启应用即可安装。</p>
      <p v-else-if="status.phase === 'installing'" role="status">正在重启并安装更新…</p>
      <p v-else-if="status.phase === 'idle'">从 GitHub Releases 检查并下载最新稳定版。</p>
      <details v-if="status?.notes">
        <summary>更新说明</summary>
        <p class="update-notes">{{ status.notes }}</p>
      </details>
      <p v-if="error || status?.message" class="feedback error" role="alert">{{ error || status?.message }}</p>
      <div class="form-actions">
        <button v-if="bridge" class="secondary-button" type="button" @click="openReleases">打开发布页</button>
        <a v-else :href="releases" target="_blank" rel="noreferrer">打开发布页</a>
        <button v-if="status && ['idle', 'current', 'checking', 'error'].includes(status.phase)"
          class="primary-button" type="button" :disabled="busy || status.phase === 'checking'" @click="run('check')">
          检查更新
        </button>
        <button v-if="status?.phase === 'available'" class="primary-button" type="button"
          :disabled="busy" @click="run('download')">下载更新</button>
        <button v-if="status?.phase === 'ready'" class="primary-button" type="button"
          :disabled="busy" @click="run('install')">重启并安装</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.update-panel { margin-bottom: 20px; }
.update-panel .panel-form { padding-top: 0; }
.update-panel progress { width: 100%; }
.update-notes { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
