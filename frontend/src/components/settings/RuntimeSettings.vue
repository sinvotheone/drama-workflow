<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { request } from '../../api/http'

const groups = [
  { name: '并发数量', fields: [
    ['image_concurrency', '图片生成', 1, 128], ['video_concurrency', '视频生成', 1, 128],
    ['upload_concurrency', '素材上传', 1, 128], ['poll_concurrency', '状态轮询', 1, 128],
    ['download_concurrency', '视频下载', 1, 128],
  ] },
  { name: '请求与轮询（秒）', fields: [
    ['request_timeout', '请求超时', 1, 86400], ['poll_interval', '轮询间隔', 1, 86400],
    ['poll_timeout', '轮询总时限', 1, 86400],
  ] },
  { name: '上传缓存（秒）', fields: [
    ['unknown_url_ttl', '未知有效期的缓存时长', 1, 86400], ['url_margin', '链接有效期余量', 0, 86400],
    ['tos_expires', 'TOS 签名时长', 60, 604800],
  ] },
] as const
type Numeric = typeof groups[number]['fields'][number][0]
type Config = Record<Numeric, number> & {
  tos_region: string; tos_endpoint: string; tos_bucket: string; has_tos_keys: boolean
}

const url = '/settings/runtime'
const config = ref<Config>()
const keys = ref({ access_key: '', secret_key: '', clear_keys: false })
const busy = ref(false)
const error = ref('')
const saved = ref(false)

async function load() {
  error.value = ''
  try { config.value = await request<Config>(url) }
  catch { error.value = '无法读取任务设置' }
}
onMounted(load)

async function save() {
  if (!config.value || busy.value) return
  busy.value = true
  saved.value = false
  error.value = ''
  const { has_tos_keys, ...values } = config.value
  try {
    config.value = await request<Config>(url, 'PUT', { ...values, ...keys.value })
    keys.value = { access_key: '', secret_key: '', clear_keys: false }
    saved.value = true
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败'
  } finally { busy.value = false }
}
</script>

<template>
  <section class="settings-panel runtime" aria-label="任务与上传">
    <div class="panel-heading">
      <h2>任务与上传</h2>
      <p>图片和视频的生成上限按渠道计算，素材上传、视频轮询与下载的上限由所有渠道共享。每项并发可设为 1～128。</p>
    </div>
    <form v-if="config" class="panel-form" @input="saved = false" @submit.prevent="save">
      <fieldset :disabled="busy">
        <div v-for="group in groups" :key="group.name">
          <h3>{{ group.name }}</h3>
          <div class="grid">
            <label v-for="[key, label, min, max] in group.fields" :key="key" class="field">
              {{ label }}<input type="number" :name="key" v-model.number="config[key]" required :min="min" :max="max">
            </label>
          </div>
        </div>
        <details>
          <summary>火山引擎 TOS · {{ config.has_tos_keys ? '已配置密钥' : '未配置' }}</summary>
          <p>供使用 TOS 的插件共享。天悦图片使用独立图床，天悦和器灵的角色音频使用 TOS。密钥与缓存链接保存在本机 SQLite 数据库中，请妥善保管数据库和备份。</p>
          <div class="grid">
            <label class="field">区域<input v-model.trim="config.tos_region" required></label>
            <label class="field">Endpoint<input v-model.trim="config.tos_endpoint" required></label>
            <label class="field">存储桶<input v-model.trim="config.tos_bucket" placeholder="Bucket 名称"></label>
          </div>
          <div class="grid keys">
            <label class="field">Access Key<input type="password" autocomplete="new-password" :disabled="keys.clear_keys"
              v-model="keys.access_key" :placeholder="config.has_tos_keys ? '留空沿用' : '请输入 Access Key'"></label>
            <label class="field">Secret Key<input type="password" autocomplete="new-password" :disabled="keys.clear_keys"
              v-model="keys.secret_key" :placeholder="config.has_tos_keys ? '留空沿用' : '请输入 Secret Key'"></label>
          </div>
          <label v-if="config.has_tos_keys"><input v-model="keys.clear_keys" type="checkbox"> 保存时清除密钥和本机 TOS 缓存</label>
        </details>
      </fieldset>
      <div class="form-actions">
        <span v-if="saved" role="status">设置已保存</span>
        <span v-if="error" role="alert">{{ error }}</span>
        <button class="primary-button" :disabled="busy">{{ busy ? '保存中…' : '保存任务设置' }}</button>
      </div>
    </form>
    <p v-else-if="error" role="alert">{{ error }} <button @click="load">重试</button></p>
  </section>
</template>

<style scoped>
.runtime { margin: 20px 0; font-size: 14px; }
.panel-form { padding-top: 0; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px; }
h3, summary { font-size: 15px; margin: 0 0 10px; font-weight: 650; }
summary { cursor: pointer; }
details { border-top: 1px solid var(--line); padding-top: 18px; }
details p { color: var(--muted); line-height: 1.6; }
.keys { margin: 14px 0; }
[role=alert] { color: #ae3434; }
[role=status] { color: #247556; }
</style>
