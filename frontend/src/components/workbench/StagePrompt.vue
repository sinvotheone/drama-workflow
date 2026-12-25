<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PromptStage, PromptTemplate } from '../../api/settings'

const props = defineProps<{ stage: PromptStage; templates: PromptTemplate[]; selection?: number; busy: boolean }>()
defineEmits<{ select: [stage: PromptStage, id: number | null] }>()
const items = computed(() => props.templates.filter(item => item.stage === props.stage))
const selected = computed(() => items.value.find(item => item.id === props.selection))
const dialog = ref<HTMLDialogElement>()
</script>

<template>
  <div class="stage-prompt">
    <template v-if="items.length">
      <label>提示词
        <select :value="selection ?? ''" :disabled="busy"
          @change="$emit('select', stage, Number(($event.target as HTMLSelectElement).value) || null)">
          <option value="">暂不选择</option>
          <option v-for="item in items" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <button v-if="selected" class="secondary-button" @click="dialog?.showModal()">查看提示词</button>
      <dialog v-if="selected" ref="dialog" class="novel-dialog" aria-label="当前提示词">
        <header class="novel-dialog-heading">
          <h2>{{ selected.name }}</h2>
          <button class="secondary-button" @click="dialog?.close()">关闭</button>
        </header>
        <pre class="prompt-preview">{{ selected.content }}</pre>
      </dialog>
    </template>
    <a v-else :href="'#/settings/prompts/' + stage">到设置添加本步骤提示词 ↗</a>
  </div>
</template>
