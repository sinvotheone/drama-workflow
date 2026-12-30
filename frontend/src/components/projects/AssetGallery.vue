<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import PreviewImage from './PreviewImage.vue'
import { projectsApi, type ImageVersion, type StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; asset: StoredAsset; src: string; busy: boolean; largeMode: boolean }>()
const emit = defineEmits<{ change: [path: string]; deleted: [] }>()
const versions = ref<ImageVersion[]>([])
const index = computed(() => versions.value.findIndex(v => v.image_path === props.asset.image_path))
const switching = defineModel<boolean>('switching', { required: true })
const error = ref('')
const failed = ref(false)

watch(() => props.asset.image_path, async (path, _, cleanup) => {
  failed.value = false
  error.value = ''
  if (index.value >= 0) return
  let stale = false
  cleanup(() => { stale = true })
  try {
    const rows = await projectsApi.history(props.projectId, props.asset.id)
    if (!stale && props.asset.image_path === path) versions.value = rows
  } catch {
    if (!stale) error.value = '无法读取历史图片，请重新打开详情'
  }
}, { immediate: true })

async function step(delta: number) {
  const target = versions.value[index.value + delta]
  if (!target || switching.value || props.busy) return
  switching.value = true
  error.value = ''
  try {
    const { image_path } = await projectsApi.selectImage(props.projectId, props.asset.id, target.id)
    emit('change', image_path)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '切换失败'
  } finally {
    switching.value = false
  }
}

async function remove() {
  const target = versions.value[index.value]
  if (!target || switching.value || props.busy) return
  if (!window.confirm('确定删除当前图片版本吗？删除后无法恢复。')) return
  switching.value = true
  error.value = ''
  try {
    await projectsApi.deleteImage(props.projectId, props.asset.id, target.id)
    versions.value = versions.value.filter(item => item.id !== target.id)
    const next = versions.value.at(-1)
    if (next) {
      const selected = await projectsApi.selectImage(props.projectId, props.asset.id, next.id)
      emit('change', selected.image_path)
    } else {
      emit('deleted')
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
  } finally {
    switching.value = false
  }
}

</script>

<template>
  <div class="gallery">
    <button aria-label="上一张" :disabled="busy || switching || index <= 0" @click="step(-1)">‹</button>
    <div class="stage">
      <span v-if="failed">图片无法加载</span>
      <PreviewImage v-else class="detail-image" :src="src" :alt="asset.name" :enabled="largeMode"
        @error="failed = true" />
    </div>
    <button aria-label="下一张" :disabled="busy || switching || index < 0 || index >= versions.length - 1"
      @click="step(1)">›</button>
  </div>
  <div class="caption">
    <span v-if="index >= 0" aria-live="polite">当前版本 {{ index + 1 }} / {{ versions.length }}</span>
    <span v-if="largeMode">悬停查看大图</span>
    <button class="delete-button" :disabled="busy || switching || index < 0" @click="remove">删除当前版本</button>
  </div>
  <p v-if="error" role="alert">{{ error }}</p>
</template>

<style scoped>
.gallery { display: grid; grid-template-columns: auto minmax(0,1fr) auto; gap: 10px; align-items: center; margin-top: 14px; }
.stage { height: min(42dvh, 430px); display: flex; align-items: center; justify-content: center; background: #f5f6fa; border-radius: 12px; }
.stage :deep(.detail-image) { display: block; max-width: 100%; max-height: min(42dvh, 430px); }
button { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--border); color: var(--blue); background: white; font: 28px/1 Arial; }
button:hover:not(:disabled) { color: white; background: var(--blue); }
button:disabled { color: var(--dim); opacity: .35; }
.caption { margin-top: 8px; display: flex; flex-wrap: wrap; justify-content: center; gap: 16px; color: var(--dim); font-size: 13px; }
.delete-button { width: auto; height: auto; border: 0; border-radius: 7px; color: #ae3434; font: inherit; font-size: 13px; }
[role=alert] { color: #ae3434; }
</style>
