<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { projectsApi, type ProjectSummary } from '../api/projects'
import NovelImportDialog from '../components/projects/NovelImportDialog.vue'
import { stepName } from '../workflow/steps'

const projects = ref<ProjectSummary[]>([])
const importing = ref(false)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    projects.value = await projectsApi.list()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取项目'
  } finally {
    loading.value = false
  }
})

function onSaved(project: ProjectSummary) {
  importing.value = false
  location.hash = '#/projects/' + project.id
}
</script>

<template>
  <main class="project-page projects-view" aria-labelledby="projects-title">
    <header class="projects-heading">
      <h1 id="projects-title">项目</h1>
      <button class="primary-button" type="button" :disabled="loading" @click="importing = true">＋ 导入小说</button>
    </header>

    <p v-if="error" role="alert" class="feedback error">{{ error }}</p>
    <p v-else-if="loading" role="status" class="projects-empty">正在读取项目…</p>
    <section v-else-if="!projects.length" class="projects-empty">
      <p>暂无项目</p>
      <p>导入 TXT 后，可预览并调整章节。</p>
    </section>
    <ul v-else class="project-grid">
      <li v-for="project in projects" :key="project.id">
        <a class="project-card" :href="'#/projects/' + project.id">
          <strong>{{ project.title }}</strong>
          <span class="project-filename">{{ project.source_name }}</span>
          <span>{{ project.chapter_count }} 章 · {{ project.char_count.toLocaleString('zh-CN') }} 字</span>
          <span class="project-resume">{{ stepName(project.current_step) }} · 第 {{ project.current_chapter + 1 }} / {{ project.chapter_count }} 章 <b aria-hidden="true">→</b></span>
        </a>
      </li>
    </ul>

    <NovelImportDialog v-if="importing" @close="importing = false" @saved="onSaved" />
  </main>
</template>
