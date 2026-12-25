import { computed, onMounted, ref } from 'vue'
import { projectsApi, type ChapterRange, type ProjectDetail } from '../api/projects'
import { settingsApi, type PromptStage, type PromptTemplate } from '../api/settings'
import { workflowApi, type ChapterDraft, type Step } from '../api/workflow'
import { steps } from './steps'

export function useWorkbench(id: number) {
  const project = ref<ProjectDetail>()
  const draft = ref<ChapterDraft>()
  const snapshot = ref('')
  const templates = ref<PromptTemplate[]>([])
  const editing = ref(false)
  const ranges = ref<ChapterRange[]>([])
  const busy = ref(false)
  const error = ref('')
  const position = computed(() => project.value?.current_chapter ?? 0)
  const chapter = computed(() => project.value?.chapters[position.value])
  const stepIndex = computed(() => steps.findIndex(item => item.id === project.value?.current_step))
  const active = computed(() => steps[stepIndex.value])
  const editingIndex = ref(0)
  const protectedStarts = computed(() => new Set(
    project.value?.chapters.filter(item => item.revision > 0).map(item => item.start_line),
  ))
  const dirty = computed(() => editing.value || (!!draft.value && JSON.stringify(draft.value) !== snapshot.value))
  const lines = computed(() => project.value?.source.split('\n') ?? [])
  const original = computed(() => lines.value.slice(chapter.value?.start_line, chapter.value?.end_line).join('\n'))

  async function perform(task: () => Promise<void>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try {
      await task()
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '操作失败，请稍后重试'
    } finally {
      busy.value = false
    }
  }

  function applyDraft(value?: ChapterDraft) {
    draft.value = value
    snapshot.value = JSON.stringify(value) ?? ''
    if (chapter.value && value) {
      Object.assign(chapter.value, {
        revision: value.revision, has_script: !!value.script.trim(),
        asset_count: value.assets.length, shot_count: value.shots.length,
      })
    }
  }

  async function loadDraft(step: Step, index: number, version: number) {
    if (step === 'novel_split') return
    const data = await workflowApi.draft(id, index)
    if (data.layout_version !== version) throw new Error('分章已发生变化，请重新打开项目')
    return data
  }

  onMounted(() => perform(async () => {
    const [data, prompts] = await Promise.all([projectsApi.read(id), settingsApi.prompts()])
    const content = await loadDraft(data.current_step, data.current_chapter, data.layout_version)
    templates.value = prompts
    project.value = data
    ranges.value = data.chapters
    applyDraft(content)
  }))

  function editLayout() {
    if (!project.value) return
    editingIndex.value = position.value
    ranges.value = project.value.chapters.map(({ title, start_line, end_line }) => ({ title, start_line, end_line }))
    editing.value = true
    error.value = ''
  }

  function discard() {
    if (editing.value && project.value) {
      ranges.value = project.value.chapters
      editing.value = false
    } else if (snapshot.value) {
      applyDraft(JSON.parse(snapshot.value))
    }
    error.value = ''
  }

  async function persist() {
    if (!dirty.value || !project.value) return
    if (editing.value) {
      if (ranges.value.some(item => !item.title.trim())) throw new Error('请补全章节标题')
      const data = await projectsApi.split(id, project.value.layout_version, editingIndex.value, ranges.value)
      project.value = data
      ranges.value = data.chapters
      editing.value = false
      return
    }
    const work = draft.value
    if (!work) return
    if (work.assets.some(item => !item.name.trim())) throw new Error('请填写每项资产的名称')
    if (work.shots.some(item => !item.prompt.trim())) throw new Error('请填写每个分镜的视频提示词')
    if (work.shots.some(item => item.duration !== null && (!Number.isInteger(item.duration) || item.duration < 1))) {
      throw new Error('分镜时长请填正整数，或留空')
    }
    applyDraft(await workflowApi.save(id, position.value, work))
  }

  function move(step: Step, index = position.value) {
    const data = project.value
    if (!data || editing.value || (step === data.current_step && index === position.value)) return
    return perform(async () => {
      await persist()
      const content = index === position.value && draft.value && step !== 'novel_split'
        ? draft.value : await loadDraft(step, index, data.layout_version)
      const cursor = { current_step: step, current_chapter: index, layout_version: data.layout_version }
      await workflowApi.move(id, cursor)
      Object.assign(data, cursor)
      applyDraft(content)
    })
  }

  function selectChapter(index: number) {
    if (editing.value) editingIndex.value = index
    else return move(active.value.id, index)
  }

  function choosePrompt(stage: PromptStage, promptId: number | null) {
    return perform(async () => {
      await workflowApi.selectPrompt(id, stage, promptId)
      if (project.value) project.value.prompt_ids[stage] = promptId ?? undefined
    })
  }

  return {
    project, draft, templates, editing, ranges, busy, error, position, chapter,
    stepIndex, active, protectedStarts, selectChapter, dirty, original, editLayout, discard, move, choosePrompt,
    save: () => perform(persist),
  }
}
