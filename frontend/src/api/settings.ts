import { request } from './http'

export type PromptStage = 'rewrite' | 'assets' | 'storyboard'

export interface PromptDraft {
  name: string
  stage: PromptStage
  content: string
}

export interface PromptTemplate extends PromptDraft {
  id: number
}

export const settingsApi = {
  prompts: () => request<PromptTemplate[]>('/settings/prompts'),
  createPrompt: (draft: PromptDraft) => request<PromptTemplate>('/settings/prompts', 'POST', draft),
  savePrompt: (id: number, draft: PromptDraft) =>
    request<PromptTemplate>('/settings/prompts/' + id, 'PUT', draft),
  deletePrompt: (id: number) => request<void>('/settings/prompts/' + id, 'DELETE'),
}
