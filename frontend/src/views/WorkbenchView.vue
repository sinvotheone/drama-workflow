<script setup lang="ts">
import { watch } from 'vue'
import ChapterPreview from '../components/projects/ChapterPreview.vue'
import ChapterNav from '../components/workbench/ChapterNav.vue'
import StagePrompt from '../components/workbench/StagePrompt.vue'
import ScriptStep from '../components/workbench/ScriptStep.vue'
import AssetsStep from '../components/workbench/AssetsStep.vue'
import StoryboardStep from '../components/workbench/StoryboardStep.vue'
import VideoStep from '../components/workbench/VideoStep.vue'
import { steps } from '../workflow/steps'
import { useWorkbench } from '../workflow/useWorkbench'

const props = defineProps<{ projectId: number }>()
const emit = defineEmits<{ dirty: [value: boolean] }>()
const {
  project, draft, templates, editing, ranges, busy, error, position, chapter,
  stepIndex, active, protectedStarts, selectChapter, dirty, original, editLayout, discard, move, choosePrompt, save,
} = useWorkbench(props.projectId)

watch(dirty, value => emit('dirty', value), { flush: 'sync' })
</script>

<template>
  <main class="workbench">
    <header class="workbench-header">
      <a class="secondary-button" href="#/">← 项目</a>
      <h1>{{ project?.title || '项目工作台' }}</h1>
      <span v-if="project" class="wb-meta">{{ project.chapter_count }} 章 · {{ project.char_count.toLocaleString('zh-CN') }} 字</span>
      <div v-if="project" class="wb-actions">
        <template v-if="editing">
          <button class="secondary-button" :disabled="busy" @click="discard">取消</button>
          <button class="wb-primary" :disabled="busy" @click="save">保存分章</button>
        </template>
        <template v-else>
          <button v-if="active.id === 'novel_split'" class="secondary-button" :disabled="busy" @click="editLayout">调整分章</button>
          <template v-if="draft && dirty">
            <button class="secondary-button" :disabled="busy" @click="discard">撤销修改</button>
            <button class="secondary-button" :disabled="busy" @click="save">保存草稿</button>
          </template>
          <span v-else-if="draft?.revision" class="wb-meta">草稿已保存</span>
          <button v-if="stepIndex < steps.length - 1" class="wb-primary" :disabled="busy"
            @click="move(steps[stepIndex + 1].id)">{{ dirty ? '保存并继续' : '下一步' }} · {{ steps[stepIndex + 1].name }} →</button>
          <button v-else-if="position + 1 < project.chapter_count" class="wb-primary" :disabled="busy"
            @click="move('script_rewrite', position + 1)">下一章 · 小说转剧本 →</button>
        </template>
      </div>
    </header>
    <p v-if="error" class="wb-error" role="alert">{{ error }}</p>
    <p v-if="!project && busy" role="status">正在打开项目…</p>

    <template v-if="project && chapter">
      <nav class="workflow-steps" aria-label="制作步骤">
        <button v-for="(item, index) in steps" :key="item.id" :aria-label="item.name" :title="item.name" :disabled="busy || editing"
          :aria-current="active.id === item.id ? 'step' : undefined" @click="move(item.id)">
          <span>{{ String(index + 1).padStart(2, '0') }}</span><b>{{ item.name }}</b>
        </button>
      </nav>

      <template v-if="active.id === 'novel_split'">
        <div class="wb-context">
          <strong>{{ project.source_name }}</strong>
          <span>{{ project.encoding.toUpperCase() }}</span>
          <span>{{ protectedStarts.size ? '有草稿的章节可改名，保留原文范围' : '可拆分、合并章节或修改标题' }}</span>
        </div>
        <ChapterPreview :key="String(editing) + project.layout_version" v-model="ranges"
          :source="project.source" :initial-index="position" :protected-starts="protectedStarts" :read-only="!editing" :disabled="busy"
          @select="selectChapter" />
      </template>

      <div v-else-if="draft" class="production-layout">
        <ChapterNav :chapters="project.chapters" :position="position" :busy="busy"
          @select="selectChapter" />
        <section class="production-stage" :aria-label="active.name">
          <header class="stage-header">
            <h2>{{ chapter.title }}</h2>
            <StagePrompt v-if="active.prompt" :key="active.prompt" :stage="active.prompt"
              :templates="templates" :selection="project.prompt_ids[active.prompt]" :busy="busy" @select="choosePrompt" />
            <span v-else class="wb-meta">视频接口待接入</span>
          </header>
          <div class="stage-content" :key="position" :inert="busy">
            <ScriptStep v-if="active.id === 'script_rewrite'" v-model="draft.script" :original="original" />
            <AssetsStep v-else-if="active.id === 'assets'" v-model="draft.assets" :script="draft.script" :shots="draft.shots" />
            <StoryboardStep v-else-if="active.id === 'storyboard'" v-model="draft.shots" :script="draft.script" :assets="draft.assets" />
            <VideoStep v-else :shots="draft.shots" :assets="draft.assets" @edit="move('storyboard')" />
          </div>
        </section>
      </div>
    </template>
  </main>
</template>
