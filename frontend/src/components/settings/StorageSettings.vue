<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { systemApi, type StorageSettings } from '../../api/system'

declare global {
  interface Window {
    storageDialog?: {
      chooseDirectory(): Promise<string | null>
      revealTask(kind: string, id: number): Promise<boolean>
      revealPath(path: string): Promise<boolean>
    }
  }
}

const picker = window.storageDialog
const settings = ref<StorageSettings>()
const directory = ref('')
const jianyingDirectory = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')

function apply(value: StorageSettings) {
  settings.value = value
  directory.value = value.projects_dir
  jianyingDirectory.value = value.jianying_drafts_dir ?? ''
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

async function choose(field: 'project' | 'jianying') {
  busy.value = true
  try {
    const selected = await picker?.chooseDirectory()
    if (selected) {
      clearMessages()
      if (field === 'jianying') jianyingDirectory.value = selected
      else directory.value = selected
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
    const updated = await systemApi.saveStorage(path === settings.value.default_dir ? null : path)
    settings.value = updated
    directory.value = updated.projects_dir
    notice.value = '新项目的存储目录已保存'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '目录保存失败'
  } finally {
    busy.value = false
  }
}
async function saveJianying() {
  if (busy.value || !settings.value) return
  clearMessages()
  busy.value = true
  try {
    const updated = await systemApi.saveJianyingStorage(jianyingDirectory.value.trim() || null)
    settings.value = updated
    jianyingDirectory.value = updated.jianying_drafts_dir ?? ''
    notice.value = '剪映草稿目录设置已保存'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '剪映草稿目录保存失败'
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
        <button v-if="picker" type="button" class="secondary-button" :disabled="busy" @click="choose('project')">选择文件夹</button>
      </div>
      <p>每个项目单独保存文档、图片、视频和成片。更改目录后，已有项目仍使用原路径。</p>
      <div class="form-actions">
        <button type="button" class="secondary-button" :disabled="busy || directory === settings.default_dir"
          @click="clearMessages(); directory = settings.default_dir">恢复默认</button>
        <button class="primary-button" :disabled="busy || !directory.trim() || directory.trim() === settings.projects_dir">
          保存目录
        </button>
      </div>
    </form>
    <form v-if="settings" class="panel-form jianying-form" @submit.prevent="saveJianying">
      <label class="field" for="jianying-dir">剪映草稿目录</label>
      <div class="storage-row">
        <div class="field">
          <input id="jianying-dir" v-model="jianyingDirectory" placeholder="选择剪映正在使用的草稿根目录"
            :disabled="busy" @input="clearMessages">
        </div>
        <button v-if="picker" type="button" class="secondary-button" :disabled="busy"
          @click="choose('jianying')">选择文件夹</button>
      </div>
      <p>在剪映设置中查看草稿位置。保存后，项目可在这个目录创建可编辑的草稿。留空保存可清除配置。</p>
      <div class="form-actions">
        <button class="primary-button"
          :disabled="busy || jianyingDirectory.trim() === (settings.jianying_drafts_dir ?? '')">保存草稿目录</button>
      </div>
    </form>
    <p v-if="notice" class="feedback storage-feedback" role="status">{{ notice }}</p>
    <p v-if="error" class="feedback error storage-feedback" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.storage-panel { margin-bottom: 20px; overflow-wrap: anywhere; }
.panel-form { padding-top: 0; }
.storage-row { display: flex; gap: 10px; margin-top: 8px; }
.storage-row .field { flex: 1; }
.panel-form p { color: var(--muted); font-size: 13px; line-height: 1.6; }
.jianying-form { border-top: 1px solid var(--line); padding-top: 18px; }
.storage-feedback { margin: 0 24px 20px; }
</style>
