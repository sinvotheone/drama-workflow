<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { systemApi } from '../../api/system'

defineProps<{ page: 'projects' | 'settings' }>()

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
