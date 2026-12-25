<script setup lang="ts">
import { ref } from 'vue'
import type { PromptStage } from '../api/settings'
import ModelSettings from '../components/settings/ModelSettings.vue'
import PromptSettings from '../components/settings/PromptSettings.vue'

const props = defineProps<{ promptStage?: PromptStage }>()
const section = ref<'models' | 'prompts'>(props.promptStage ? 'prompts' : 'models')
</script>

<template>
  <main class="settings-page">
    <div class="settings-heading">
      <h1>工作台设置</h1>
      <p>管理模型服务和制作流程使用的提示词。</p>
    </div>

    <div class="settings-layout">
      <nav class="settings-nav" aria-label="设置分类">
        <button :aria-current="section === 'models' ? 'true' : undefined" @click="section = 'models'">
          <span class="section-icon model-icon" aria-hidden="true"></span>模型服务
        </button>
        <button :aria-current="section === 'prompts' ? 'true' : undefined" @click="section = 'prompts'">
          <span class="section-icon prompt-icon" aria-hidden="true"></span>提示词库
        </button>
      </nav>

      <KeepAlive>
        <ModelSettings v-if="section === 'models'" />
        <PromptSettings v-else :initial-stage="promptStage" />
      </KeepAlive>
    </div>
  </main>
</template>
