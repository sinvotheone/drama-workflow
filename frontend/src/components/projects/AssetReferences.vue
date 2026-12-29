<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { projectsApi, referenceUrl, type AssetReference, type StoredAsset } from '../../api/projects'

const props = defineProps<{ projectId: number; assetId: number; assets: StoredAsset[] }>()
const items = ref<AssetReference[]>([])
const sourceId = ref(0)
const busy = ref(false)
const error = ref('')
const sources = computed(() => props.assets.filter(item => item.image_path))
const label = (item: StoredAsset) => [item.name, item.variant, item.code].filter(Boolean).join(' · ')

async function update(action: () => Promise<void>) {
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '参考图操作失败'
  } finally {
    busy.value = false
  }
}

onMounted(() => update(async () => {
  items.value = (await projectsApi.references(props.projectId)).filter(item => item.asset_id === props.assetId)
}))

function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (files.length) void update(async () => {
    for (const file of files) items.value.push(await projectsApi.uploadReference(props.projectId, props.assetId, file))
  })
}

function copy() {
  const source = sources.value.find(item => item.id === sourceId.value)
  const path = source?.image_path
  if (source && path) void update(async () => {
    items.value.push(await projectsApi.copyReference(props.projectId, props.assetId, source.id, path))
    sourceId.value = 0
  })
}

function remove(item: AssetReference) {
  void update(async () => {
    await projectsApi.removeReference(props.projectId, props.assetId, item.id)
    items.value = items.value.filter(ref => ref.id !== item.id)
  })
}
</script>

<template>
  <section class="asset-references" aria-label="生图参考图">
    <h3>生图参考图 <small>{{ items.length }} 张</small></h3>
    <p v-if="!busy && !items.length">该资产还没有参考图。</p>
    <ul v-if="items.length" class="reference-list">
      <li v-for="item in items" :key="item.id">
        <img :src="referenceUrl(projectId, item)" :alt="item.name" loading="lazy">
        <span :title="item.name">{{ item.name }}</span>
        <button type="button" class="secondary-button" :disabled="busy" @click="remove(item)">移除</button>
      </li>
    </ul>
    <div class="reference-actions">
      <label class="secondary-button upload">
        上传参考图
        <input type="file" aria-label="上传参考图" accept="image/png,image/jpeg,image/webp" multiple
          :disabled="busy" @change="upload">
      </label>
      <select v-model="sourceId" aria-label="从项目资产选择参考图" :disabled="busy || !sources.length">
        <option :value="0">从项目资产选择</option>
        <option v-for="item in sources" :key="item.id" :value="item.id">{{ label(item) }}</option>
      </select>
      <button type="button" class="secondary-button" :disabled="busy || !sourceId" @click="copy">添加</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.asset-references { margin: 16px 0; }
h3, p { margin: 0 0 8px; }
h3 { font-size: 15px; }
small, p { color: var(--muted, #626879); font-size: 13px; }
[role=alert] { color: #b33030; }
.reference-list { list-style: none; padding: 0; margin: 0 0 10px; display: grid; gap: 6px; max-height: 165px; overflow: auto; }
li, .reference-actions { display: flex; align-items: center; gap: 8px; }
li span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
img { width: 42px; height: 42px; object-fit: cover; border-radius: 6px; }
.reference-actions { flex-wrap: wrap; }
select { min-width: 0; max-width: 100%; padding: 6px; }
.upload { position: relative; display: inline-flex; cursor: pointer; }
.upload:focus-within { outline: 2px solid var(--blue); }
input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: inherit; }
</style>
