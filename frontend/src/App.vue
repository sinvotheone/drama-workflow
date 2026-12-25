<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import TopBar from './components/layout/TopBar.vue'
import ProjectsView from './views/ProjectsView.vue'
import SettingsView from './views/SettingsView.vue'

const hash = ref(location.hash)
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
  <ProjectsView v-else />
</template>
