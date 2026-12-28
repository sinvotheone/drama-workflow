<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { systemApi, type StorageSettings } from '../../api/system'

declare global {
  interface Window {
    storageDialog?: { chooseDirectory(): Promise<string | null>; revealTask(kind: string, id: number): Promise<boolean> }
  }
}

const picker = window.storageDialog
const settings = ref<StorageSettings>()
const directory = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')

function apply(value: StorageSettings) {
  settings.value = value
  directory.value = value.projects_dir
}

onMounted(async () => {
  try {
    apply(await systemApi.storage())
  } catch {
    error.value = '无法读取存储设置，请检查本地服务后刷新。'
  }
})

function clearMessages() {
  error.value = ''
  notice.value = ''
}

async function choose() {
  busy.value = true
  try {
    const selected = await picker?.chooseDirectory()
    if (selected) {
      clearMessages()
      directory.value = selected
    }
  } catch {
    error.value = '无法打开文件夹选择窗口，请手动填写路径。'
  } finally {
    busy.value = false
  }
}

async function save() {
  if (busy.value || !settings.value) return
  clearMessages()
  busy.value = true
  try {
    const path = directory.value.trim()
    apply(await systemApi.saveStorage(path === settings.value.default_dir ? null : path))
    notice.value = '新项目的存储目录已保存'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '目录保存失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="settings-panel storage-panel" aria-labelledby="storage-title">
    <header class="panel-heading">
      <h2 id="storage-title">数据存储</h2>
      <p v-if="settings">应用数据目录（数据库、日志） · {{ settings.data_dir }}</p>
    </header>
    <form v-if="settings" class="panel-form" @submit.prevent="save">
      <label class="field" for="projects-dir">新项目存储目录</label>
      <div class="storage-row">
        <div class="field">
          <input id="projects-dir" v-model="directory" required :disabled="busy" @input="clearMessages">
        </div>
        <button v-if="picker" type="button" class="secondary-button" :disabled="busy" @click="choose">选择文件夹</button>
      </div>
      <p>每个项目单独保存文档、图片、视频和成片。更改目录后，已有项目仍使用原路径。</p>
      <div class="form-actions">
        <span v-if="notice" class="feedback" role="status">{{ notice }}</span>
        <button type="button" class="secondary-button" :disabled="busy || directory === settings.default_dir"
          @click="clearMessages(); directory = settings.default_dir">恢复默认</button>
        <button class="primary-button" :disabled="busy || !directory.trim() || directory.trim() === settings.projects_dir">
          保存目录
        </button>
      </div>
    </form>
    <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.storage-panel { margin-bottom: 20px; overflow-wrap: anywhere; }
.panel-form { padding-top: 0; }
.storage-row { display: flex; gap: 10px; margin-top: 8px; }
.storage-row .field { flex: 1; }
.panel-form p { color: var(--muted); font-size: 13px; line-height: 1.6; }
.error { margin: 0 24px 20px; }
</style>
