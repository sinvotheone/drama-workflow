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

export type StoredAsset = AssetPreview['assets'][number] & {
  id: number
  image_path: string | null
  status: 'pending' | 'queued' | 'generating' | 'completed' | 'failed'
  generation_error: string | null
}

export type ProjectLibrary = Omit<AssetPreview, 'assets'> & {
  title: string
  assets: StoredAsset[]
}

export interface GenerationOptions {
  channel_id: number
  model: string
  resolution: string
  aspect_ratio: string
  asset_ids: number[]
}

type Progress = Pick<StoredAsset, 'id' | 'status' | 'image_path' | 'generation_error'>

export const projectsApi = {
  generate: (id: number, data: GenerationOptions) =>
    request<{ queued: number }>(`/projects/${id}/assets/generate`, 'POST', data),
  progress: (id: number) => request<Progress[]>(`/projects/${id}/assets/progress`),
  storyboard: (id: number) =>
    request<{ title: string; storyboard_name: string; storyboard_content: string }>('/projects/' + id),
  library: (id: number) => request<ProjectLibrary>('/projects/' + id + '/assets'),
  previewAssets: (asset: ProjectDocument) => request<AssetPreview>('/projects/asset-preview', 'POST', asset),
  list: () => request<ProjectSummary[]>('/projects'),
  create: (title: string, asset: ProjectDocument, storyboard: ProjectDocument) =>
    request<ProjectSummary>('/projects', 'POST', { title, asset, storyboard }),
}
