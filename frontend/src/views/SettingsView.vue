<script setup lang="ts">
import AppUpdates from '../components/settings/AppUpdates.vue'
import VideoStyles from '../components/settings/VideoStyles.vue'
import RuntimeSettings from '../components/settings/RuntimeSettings.vue'
import StorageSettings from '../components/settings/StorageSettings.vue'
import ModelSettings from '../components/settings/ModelSettings.vue'
</script>

<template>
  <main class="settings-page">
    <div class="settings-heading">
      <h1>工作台设置</h1>
    </div>
    <AppUpdates />
    <StorageSettings />
    <VideoStyles />
    <RuntimeSettings />
    <ModelSettings />
  </main>
</template>
