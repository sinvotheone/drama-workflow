<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { request } from '../../api/http'
import { systemApi } from '../../api/system'

defineProps<{ page: 'projects' | 'settings' | 'tasks' }>()

const count = ref(0)
let timer: number | undefined
async function refresh() {
  try { count.value = await request<number>('/tasks/count') }
  catch { count.value = 0 }
}
onMounted(() => {
  refresh()
  timer = window.setInterval(refresh, 4000)
})
onUnmounted(() => window.clearInterval(timer))

const connection = ref<'checking' | 'ready' | 'offline'>('checking')

onMounted(async () => {
  try {
    await systemApi.health()
    connection.value = 'ready'
  } catch {
    connection.value = 'offline'
  }
})
</script>

<template>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="wordmark" href="#/" aria-label="Drama Studio 项目首页">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span>Drama Studio</span>
      </a>

      <nav class="topnav" aria-label="主导航">
        <a href="#/" :aria-current="page === 'projects' ? 'page' : undefined">
          <span class="projects-icon" aria-hidden="true"></span>项目
        </a>
        <a href="#/tasks" :aria-current="page === 'tasks' ? 'page' : undefined">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <path d="M1 3h2m2 0h10M1 8h2m2 0h10M1 13h2m2 0h10"/>
          </svg>任务中心 <b v-if="count" class="task-count">{{ count }}</b>
        </a>
        <a href="#/settings" :aria-current="page === 'settings' ? 'page' : undefined">
          <span class="settings-icon" aria-hidden="true"></span>设置
        </a>
      </nav>

      <div class="connection" :data-state="connection" role="status">
        <span class="connection-dot" aria-hidden="true"></span>
        <span>{{ { checking: '正在连接', ready: '本地服务在线', offline: '本地服务离线' }[connection] }}</span>
      </div>
    </div>
  </header>
</template>
