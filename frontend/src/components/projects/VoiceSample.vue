<script setup lang="ts">
import { computed, onDeactivated, ref } from 'vue'
import type { StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; asset: StoredAsset }>()
type Voice = Pick<StoredAsset, 'audio_path' | 'audio_seconds'>
const emit = defineEmits<{ change: [value: Voice] }>()
const input = ref<HTMLInputElement>()
const player = ref<HTMLAudioElement>()
const busy = ref(false)
const error = ref('')
const url = computed(() => '/api/projects/' + props.projectId + '/assets/' + props.asset.id + '/audio')
onDeactivated(() => player.value?.pause())

async function update(file?: File) {
  if (busy.value) return
  error.value = ''
  if (file && (!/\.(mp3|wav|m4a|aac)$/i.test(file.name) || file.size > 20 * 1024 * 1024)) {
    error.value = '请选择 20 MB 以内的 MP3、WAV、M4A 或 AAC'
    return
  }
  if (!file && !window.confirm('移除当前角色的音色？本地音频文件也将删除。')) return
  busy.value = true
  player.value?.pause()
  try {
    const response = file
      ? await fetch(url.value + '?ext=' + file.name.split('.').pop()!.toLowerCase(), { method: 'PUT', body: file })
      : await fetch(url.value, { method: 'DELETE' })
    const data = await response.json()
    if (!response.ok) throw Error(data.detail || '保存音色失败')
    emit('change', data)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '保存音色失败'
  } finally { busy.value = false }
}

function pick() {
  const file = input.value?.files?.[0]
  if (!file) return
  input.value!.value = ''
  update(file)
}
</script>

<template>
  <div class="voice">
    <div class="line">
      <strong><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 8v4m4-8v12m4-15v18m4-14v10m4-7v4"/></svg>角色音色</strong>
      <input hidden type="file" accept=".mp3,.wav,.m4a,.aac" ref="input" @change="pick">
      <button v-if="asset.audio_path" :disabled="busy" @click="update()">移除</button>
      <button class="upload" :disabled="busy" @click="input?.click()">{{ busy ? '保存中…' : asset.audio_path ? '替换音色' : '上传音色' }}</button>
    </div>
    <template v-if="asset.audio_path">
      <audio ref="player" controls preload="none" :src="url + '?v=' + encodeURIComponent(asset.audio_path)"
        @error="error = '当前音频无法试听，请检查文件或更换格式'" />
      <span>{{ asset.name }} · {{ asset.audio_seconds?.toFixed(1) }} 秒 · {{ asset.audio_path.split('.').pop()?.toUpperCase() }}</span>
    </template>
    <span v-else>上传清晰的人声样本<br>MP3 / WAV / M4A / AAC · 最大 20 MB</span>
    <span v-if="error" role="alert">{{ error }}</span>
  </div>
</template>

<style scoped>
.voice { padding: 13px; border: 1px solid var(--border); border-radius: 12px; margin-top: 12px; background: white; }
.line, strong { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
strong { margin-right: auto; font-size: 14px; }
svg { width: 18px; stroke: var(--blue); stroke-width: 1.7; stroke-linecap: round; fill: none; }
button { padding: 6px; background: transparent; border: none; color: var(--dim); font-size: 13px; }
.upload { border: 1px solid var(--border); border-radius: 8px; color: var(--blue); padding-inline: 10px; font-weight: 600; }
span { display: block; margin-top: 8px; font-size: 12px; line-height: 1.65; color: var(--dim); overflow-wrap: anywhere; }
audio { margin-top: 10px; width: 100%; height: 36px; display: block; }
[role=alert] { color: #ae3434; }
</style>
