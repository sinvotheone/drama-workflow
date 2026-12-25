import { request } from './http'

export interface ProjectDocument {
  name: string
  content: string
}

export interface ProjectSummary {
  id: number
  title: string
  created_at: string
  asset_name: string
  storyboard_name: string
  storage_path: string
}

export interface AssetPreview {
  counts: { scene: number; prop: number; character: number }
  character_count: number
  assets: {
    type: 'scene' | 'prop' | 'character'
    code: string
    name: string
    variant: string | null
    prompt: string
    prompt_lines: number[]
  }[]
}

export const projectsApi = {
  previewAssets: (asset: ProjectDocument) => request<AssetPreview>('/projects/asset-preview', 'POST', asset),
  list: () => request<ProjectSummary[]>('/projects'),
  create: (title: string, asset: ProjectDocument, storyboard: ProjectDocument) =>
    request<ProjectSummary>('/projects', 'POST', { title, asset, storyboard }),
}
