import { request } from './http'
import type { WorkspacePosition } from './workflow'
import type { PromptStage } from './settings'

export interface ChapterRange {
  title: string
  start_line: number
  end_line: number
}

type Encoding = 'utf-8' | 'utf-8-sig' | 'utf-16' | 'gb18030'

export interface NovelPreview {
  source: string
  encoding: Encoding
  method: 'heading' | 'number' | 'plain'
  chapters: ChapterRange[]
}

export interface ProjectDraft {
  title: string
  source_name: string
  source: string
  encoding: Encoding
  chapters: ChapterRange[]
}

export type ProjectSummary = Omit<ProjectDraft, 'source' | 'chapters'> & WorkspacePosition & {
  id: number
  char_count: number
  chapter_count: number
  created_at: string
}

export interface ChapterInfo extends ChapterRange {
  revision: number
  has_script: boolean
  asset_count: number
  shot_count: number
}

export interface ProjectDetail extends ProjectSummary {
  source: string
  chapters: ChapterInfo[]
  prompt_ids: Partial<Record<PromptStage, number>>
}

export const projectsApi = {
  list: () => request<ProjectSummary[]>('/projects'),
  read: (id: number) => request<ProjectDetail>('/projects/' + id),
  split: (id: number, layout_version: number, current_chapter: number, chapters: ChapterRange[]) =>
    request<ProjectDetail>('/projects/' + id + '/chapters', 'PUT', { layout_version, current_chapter, chapters }),
  preview: (file: File) => request<NovelPreview>('/projects/preview', 'POST', file),
  create: (draft: ProjectDraft) => request<ProjectSummary>('/projects', 'POST', draft),
}
