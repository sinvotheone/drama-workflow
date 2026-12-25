<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import ProjectView from './views/ProjectView.vue'
import TopBar from './components/layout/TopBar.vue'
import ProjectsView from './views/ProjectsView.vue'
import SettingsView from './views/SettingsView.vue'

const hash = ref(location.hash)
const project = computed(() => {
  const match = /^#\/projects\/([1-9]\d*)(?:\/(storyboard|assets))?$/.exec(hash.value)
  if (!match) return
  return { id: Number(match[1]), tab: match[2] === 'assets' ? 'assets' : 'storyboard' } as const
})
const page = computed(() => hash.value === '#/settings' ? 'settings' : 'projects')

function syncPage() {
  hash.value = location.hash
}

onMounted(() => window.addEventListener('hashchange', syncPage))
onUnmounted(() => window.removeEventListener('hashchange', syncPage))
</script>

<template>
  <TopBar :page="page" />
  <SettingsView v-if="page === 'settings'" />
  <ProjectView v-else-if="project" :key="project.id" :project-id="project.id" :tab="project.tab" />
  <ProjectsView v-else />
</template>
