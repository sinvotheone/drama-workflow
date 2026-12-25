import { request } from './http'
import type { PromptStage } from './settings'

export type Step = 'novel_split' | 'script_rewrite' | 'assets' | 'storyboard' | 'video'

export interface WorkspacePosition {
  current_step: Step
  current_chapter: number
  layout_version: number
}

export interface Asset {
  id: string
  kind: 'character' | 'scene' | 'prop'
  name: string
  prompt: string
}

export interface Shot {
  prompt: string
  duration: number | null
  asset_ids: string[]
}

export interface ChapterDraft {
  layout_version: number
  revision: number
  script: string
  assets: Asset[]
  shots: Shot[]
}

const base = (id: number) => '/projects/' + id + '/workflow'

export const workflowApi = {
  move: (id: number, data: WorkspacePosition) => request<void>(base(id) + '/position', 'PUT', data),
  selectPrompt: (id: number, stage: PromptStage, prompt_id: number | null) =>
    request<void>(base(id) + '/prompts/' + stage, 'PUT', { prompt_id }),
  draft: (id: number, chapter: number) => request<ChapterDraft>(base(id) + '/chapters/' + chapter),
  save: (id: number, chapter: number, draft: ChapterDraft) =>
    request<ChapterDraft>(base(id) + '/chapters/' + chapter, 'PUT', draft),
}
