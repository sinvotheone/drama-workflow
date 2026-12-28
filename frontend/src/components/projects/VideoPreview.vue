<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue'
import { request } from '../../api/http'

export interface VideoSummary { id: number; position: number; status: string; versions: number; selected_id: number | null }
interface Version { id: number; status: string; model: string; selected: number; error: string | null }
const props = defineProps<{ projectId: number; position: number; summary?: VideoSummary; statusLabel?: string }>()
const emit = defineEmits<{ refresh: [] }>()
const base = '/projects/' + props.projectId + '/videos'
const rows = ref<Version[]>([])
const versions = computed(() => rows.value.filter(v => v.status === 'completed').reverse())
const viewed = ref<number>()
const picked = computed(() => versions.value.find(v => v.selected))
const current = computed(() => versions.value.find(v => v.id === viewed.value) ?? picked.value ?? versions.value.at(-1))
const index = computed(() => versions.value.findIndex(v => v.id === current.value?.id))
const latest = computed(() => rows.value.find(v => v.id === props.summary?.id))
const player = ref<HTMLVideoElement>()
const dialog = ref<HTMLDialogElement>()
const snapshot = ref<Record<string, unknown>>()
const busy = ref(false)
const loading = ref(false)
const collapsed = ref(false)
const failed = ref(false)
const error = ref('')
let stamp = 0
async function load() {
  const version = ++stamp
  if (!props.summary) return
  loading.value = true
  error.value = ''
  try {
    const result = await request<Version[]>(base + '?position=' + props.position)
    if (version === stamp) rows.value = result
  } catch {
    if (version === stamp) error.value = '视频列表读取失败'
  } finally { if (version === stamp) loading.value = false }
}
watch(() => JSON.stringify(props.summary), load, { immediate: true })
watch(() => current.value?.id, () => { failed.value = false })
onDeactivated(() => { player.value?.pause(); dialog.value?.close() })

function move(step: number) { viewed.value = versions.value[index.value + step]?.id }
async function act(action: 'select' | 'inspect') {
  const version = current.value
  if (!version || busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (action === 'select') {
      await request(base + '/' + version.id + '/select', 'PUT')
      for (const row of rows.value) row.selected = Number(row.id === version.id)
      emit('refresh')
    } else {
      const data = await request<{ snapshot: Record<string, unknown> }>('/tasks/video/' + version.id)
      snapshot.value = data.snapshot
      player.value?.pause()
      dialog.value?.showModal()
    }
  } catch (e) { error.value = e instanceof Error ? e.message : '操作失败' }
  finally { busy.value = false }
}
</script>

<template>
  <section class="video-preview" aria-label="分镜视频预览">
    <div v-if="summary && summary.status !== 'completed'" class="notice">
      <span>{{ statusLabel }}<template v-if="latest?.error"> · {{ latest.error }}</template></span><a href="#/tasks">任务中心 ↗</a>
    </div>
    <template v-if="current">
      <div class="toolbar">
        <button :aria-expanded="!collapsed" @click="player?.pause(); collapsed = !collapsed">{{ collapsed ? '展开视频' : '收起视频' }}</button>
        <div class="versions">
          <button aria-label="上一版本" :disabled="index <= 0 || busy" @click="move(-1)">‹</button>
          <span>{{ index + 1 }} / {{ versions.length }}</span>
          <button aria-label="下一版本" :disabled="index >= versions.length - 1 || busy" @click="move(1)">›</button>
        </div>
        <span v-if="current.selected" class="selected">✓ 已选用</span>
        <button v-else class="choose" :disabled="busy || failed" @click="act('select')">选用此版</button>
      </div>
      <div v-show="!collapsed">
        <video ref="player" :key="current.id" :src="'/api' + base + '/' + current.id + '/file'"
          controls playsinline preload="metadata" @error="failed = true" @loadeddata="failed = false" />
        <div class="meta">
          <span :title="current.model">#{{ current.id }} · {{ current.model }}</span>
          <button :disabled="busy" @click="act('inspect')">生成参数</button>
          <button v-if="!current.selected && picked" @click="viewed = picked.id">回到选用版</button>
        </div>
        <p v-if="failed" role="alert">视频无法播放，请检查文件或编码。<button @click="failed = false; player?.load()">重试</button></p>
      </div>
    </template>
    <p v-else-if="loading" class="empty">正在读取视频…</p>
    <p v-else-if="!error" class="empty">生成后可在这里预览视频</p>
    <p v-if="error" role="alert">{{ error }} <button @click="load">刷新</button></p>
    <dialog ref="dialog" aria-label="视频生成参数">
      <div class="meta"><strong>视频 #{{ current?.id }} · 生成参数</strong><button @click="dialog?.close()">关闭</button></div>
      <p>{{ current?.model }} · {{ snapshot?.duration }} 秒 · {{ snapshot?.aspect_ratio }} · {{ snapshot?.resolution }}</p>
      <h3>实际提交的提示词</h3>
      <pre>{{ snapshot?.prompt }}</pre>
      <details><summary>完整参数</summary><pre>{{ JSON.stringify(snapshot, null, 2) }}</pre></details>
    </dialog>
  </section>
</template>

<style scoped>
.video-preview { border-bottom:1px solid var(--border); font-size:13px; }
.toolbar,.notice,.meta,.versions { display:flex; align-items:center; gap:8px; }
.toolbar,.notice,.meta { padding:7px 14px; justify-content:space-between; }
.toolbar { flex-wrap:wrap; }
button,a { background:none; border:0; color:var(--blue); padding:5px; font:inherit; white-space:nowrap; }
.versions { font-variant-numeric:tabular-nums; }
.versions button { border:1px solid var(--border); font-size:20px; line-height:18px; width:28px; border-radius:7px; }
.selected,.choose { padding:5px 9px; border-radius:7px; }
.selected { background:#e6f6ef; color:#12654e; }
.choose { background:var(--blue); color:white; }
video { display:block; background:#10131b; width:100%; height:clamp(150px,30dvh,420px); object-fit:contain; }
video:fullscreen { height:100%; }
.meta,.empty { color:var(--dim); }
.meta span { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-right:auto; }
.empty { text-align:center; background:#f6f7fb; padding:15px; margin:0; }
.notice { background:#f6f6ff; overflow-wrap:anywhere; }
.notice span { max-height:48px; overflow:auto; }
[role=alert] { color:#a73838; padding:6px 14px; margin:0; }
dialog { width:min(650px,94vw); max-height:90dvh; border-radius:15px; border:0; padding:22px; color:inherit; }
dialog .meta { padding:0; font-size:16px; color:inherit; }
dialog::backdrop { background:#10183066; }
pre { white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; background:#f5f6fb; padding:12px; border-radius:8px; }
summary { cursor:pointer; }
</style>
