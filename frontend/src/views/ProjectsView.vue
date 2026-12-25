<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { projectsApi, type ProjectSummary } from '../api/projects'
import NewProjectDialog from '../components/projects/NewProjectDialog.vue'

const projects = ref<ProjectSummary[]>([])
const creating = ref(false)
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
  creating.value = false
  projects.value.unshift(project)
  error.value = ''
}
</script>

<template>
  <main class="project-page projects-view" aria-labelledby="projects-title">
    <header class="projects-heading">
      <h1 id="projects-title">项目</h1>
      <button class="primary-button" type="button" :disabled="loading" @click="creating = true">＋ 新建项目</button>
    </header>

    <p v-if="error" role="alert" class="feedback error">{{ error }}</p>
    <p v-else-if="loading" role="status" class="projects-empty">正在读取项目…</p>
    <section v-else-if="!projects.length" class="projects-empty">
      <p>暂无项目</p>
      <p>新建项目，上传资产卡和分镜提示词。</p>
    </section>
    <ul v-else class="project-grid">
      <li v-for="project in projects" :key="project.id">
        <a class="project-card" :href="'#/projects/' + project.id + '/storyboard'">
          <strong>{{ project.title }}</strong>
          <span class="project-filename" :title="project.asset_name">资产卡 · {{ project.asset_name }}</span>
          <span class="project-filename" :title="project.storyboard_name">分镜提示词 · {{ project.storyboard_name }}</span>
          <span class="project-path">目录 · {{ project.storage_path }}</span>
          <span class="project-link">进入项目 <b aria-hidden="true">→</b></span>
        </a>
      </li>
    </ul>

    <NewProjectDialog v-if="creating" @close="creating = false" @saved="onSaved" />
  </main>
</template>
