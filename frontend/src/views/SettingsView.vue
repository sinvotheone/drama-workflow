<script setup lang="ts">
import StorageSettings from '../components/settings/StorageSettings.vue'
import ModelSettings from '../components/settings/ModelSettings.vue'
</script>

<template>
  <main class="settings-page">
    <div class="settings-heading">
      <h1>工作台设置</h1>
    </div>
    <StorageSettings />
    <ModelSettings />
  </main>
</template>
