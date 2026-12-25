<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import type { PromptStage } from './api/settings'
import TopBar from './components/layout/TopBar.vue'
import ProjectsView from './views/ProjectsView.vue'
import SettingsView from './views/SettingsView.vue'
import WorkbenchView from './views/WorkbenchView.vue'

const hash = ref(location.hash)
const projectId = computed(() => Number(/^#\/projects\/(\d+)$/.exec(hash.value)?.[1]))
const promptStage = computed(() =>
  /^#\/settings\/prompts\/(rewrite|assets|storyboard)$/.exec(hash.value)?.[1] as PromptStage | undefined)
const page = computed(() => hash.value === '#/settings' || promptStage.value ? 'settings' : 'projects')
const dirty = ref(false)

function syncPage() {
  if (hash.value === location.hash) return
  if (dirty.value && !window.confirm('还有未保存的修改，确定放弃并离开工作台吗？')) {
    history.replaceState(null, '', hash.value)
    return
  }
  dirty.value = false
  hash.value = location.hash
}

function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = true
  }
}

onMounted(() => {
  window.addEventListener('hashchange', syncPage)
  window.addEventListener('beforeunload', beforeUnload)
})
onUnmounted(() => {
  window.removeEventListener('hashchange', syncPage)
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>

<template>
  <TopBar :page="page" />
  <SettingsView v-if="page === 'settings'" :key="hash" :prompt-stage="promptStage" />
  <WorkbenchView v-else-if="projectId" :key="projectId" :project-id="projectId" @dirty="dirty = $event" />
  <ProjectsView v-else />
</template>
