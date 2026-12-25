<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { projectsApi } from '../api/projects'

const props = defineProps<{ projectId: number }>()
const emit = defineEmits<{ title: [value: string] }>()
const filename = ref('')
const content = ref('')
const error = ref('')

async function load() {
  error.value = ''
  try {
    const project = await projectsApi.storyboard(props.projectId)
    emit('title', project.title)
    filename.value = project.storyboard_name
    content.value = project.storyboard_content
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法加载分镜提示词'
  }
}

onMounted(load)
</script>

<template>
  <section aria-labelledby="storyboard-title">
    <header>
      <h2 id="storyboard-title">分镜提示词</h2>
      <span>{{ filename }}</span>
    </header>
    <div v-if="error" role="alert">
      <p>{{ error }}</p>
      <button class="secondary-button" @click="load">重新加载</button>
    </div>
    <p v-else-if="!filename" role="status">正在加载分镜…</p>
    <article v-else>{{ content }}</article>
  </section>
</template>

<style scoped>
header { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; margin: 26px 0 18px; }
h2 { margin: 0; font-size: 20px; }
span { font-size: 14px; color: var(--dim); overflow-wrap: anywhere; }
article {
  white-space: pre-wrap; overflow-wrap: anywhere; font-size: 15px; line-height: 1.95;
  background: white; border: 1px solid var(--border); border-radius: 16px;
  padding: clamp(16px, 3vw, 36px); box-shadow: 0 2px 5px #26315708;
}
</style>
