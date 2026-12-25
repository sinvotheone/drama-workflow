<script setup lang="ts">
import { ref, watch } from 'vue'
import AssetLibraryView from './AssetLibraryView.vue'
import StoryboardView from './StoryboardView.vue'

const props = defineProps<{ projectId: number; tab: 'storyboard' | 'assets' }>()
const title = ref('')
const base = '#/projects/' + props.projectId
watch(() => props.tab, () => window.scrollTo(0, 0), { immediate: true })
</script>

<template>
  <main class="project-page workspace">
    <header>
      <a class="back" href="#/" aria-label="返回项目列表" title="返回项目列表">←</a>
      <h1>{{ title || '项目' }}</h1>
      <nav aria-label="项目页面">
        <a :href="base + '/storyboard'" :aria-current="tab === 'storyboard' ? 'page' : undefined">分镜</a>
        <a :href="base + '/assets'" :aria-current="tab === 'assets' ? 'page' : undefined">资产</a>
      </nav>
    </header>
    <KeepAlive>
      <component :is="tab === 'storyboard' ? StoryboardView : AssetLibraryView"
        :project-id="projectId" @title="title = $event" />
    </KeepAlive>
  </main>
</template>

<style scoped>
.workspace {
  --blue: #5048db; --dim: #586784; --border: #e1e5ef;
  padding: 26px var(--page-gutter) 60px; color: #192135; background: #f3f5fa;
}
header {
  display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
  background: white; border: 1px solid var(--border); border-radius: 16px;
  box-shadow: 0 2px 5px #26315708; padding: 16px 20px;
}
h1 { margin: 0; font-size: 22px; flex: 1; min-width: 110px; overflow-wrap: anywhere; }
.back { background: #f7f8fc; border: 1px solid var(--border); padding: 6px 10px; border-radius: 9px; font-size: 18px; }
.back:hover { border-color: #ada9ed; }
nav { display: flex; padding: 4px; border-radius: 11px; background: #eff1f8; }
nav a { color: var(--dim); padding: 8px 24px; border-radius: 8px; font-size: 14px; font-weight: 650; }
nav a[aria-current] { color: var(--blue); background: white; box-shadow: 0 1px 4px #26315714; }
@media (max-width: 480px) {
  nav { width: 100%; }
  nav a { flex: 1; text-align: center; }
}
</style>
