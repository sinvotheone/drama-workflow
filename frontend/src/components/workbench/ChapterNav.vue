<script setup lang="ts">
import { ref, watch, nextTick } from 'vue'
import type { ChapterInfo } from '../../api/projects'

const props = defineProps<{ chapters: ChapterInfo[]; position: number; busy: boolean }>()
defineEmits<{ select: [index: number] }>()
const list = ref<HTMLElement>()
watch(() => props.position, async () => {
  await nextTick()
  list.value?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' })
}, { immediate: true })
</script>

<template>
  <aside class="chapter-sidebar" aria-label="制作章节">
    <div class="chapter-sidebar-heading"><strong>章节</strong><span>{{ position + 1 }} / {{ chapters.length }}</span></div>
    <div ref="list" class="chapter-list">
      <button v-for="(item, index) in chapters" :key="index" :disabled="busy"
        :aria-current="index === position ? 'true' : undefined" @click="$emit('select', index)">
        <span>{{ item.title }}</span>
        <small v-if="item.revision">{{ item.has_script ? '有剧本' : '无剧本' }} · {{ item.asset_count }} 资产 · {{ item.shot_count }} 镜</small>
        <small v-else>暂无草稿</small>
      </button>
    </div>
  </aside>
</template>
