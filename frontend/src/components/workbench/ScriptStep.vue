<script setup lang="ts">
defineProps<{ original: string }>()
const script = defineModel<string>({ required: true })
</script>

<template>
  <div class="stage-columns script-columns">
    <section class="wb-panel">
      <header><h3>本章原文</h3><span>{{ original.replace(/\s/g, '').length }} 字</span></header>
      <div class="wb-reading" tabindex="0">{{ original }}</div>
    </section>
    <section class="wb-panel">
      <header><h3>剧本草稿</h3><span>{{ script.replace(/\s/g, '').length }} 字</span></header>
      <textarea v-model="script" class="script-editor" aria-label="剧本草稿" spellcheck="false"
        placeholder="在这里撰写或粘贴剧本。保存后，资产提取与分镜制作都会使用这份剧本。自动改写接口待接入。" />
    </section>
  </div>
</template>
