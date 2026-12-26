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
  concurrency: number
  model: string
  resolution: string
  aspect_ratio: string
  asset_ids: number[]
}

type Progress = Pick<StoredAsset, 'id' | 'status' | 'image_path' | 'generation_error'>

export interface ImageVersion {
  id: number
  image_path: string
}

export type ReferenceAsset = Pick<StoredAsset, 'id' | 'name' | 'variant' | 'code' | 'type' | 'image_path'>
export interface ShotRef {
  label: string
  kind: 'character' | 'scene' | 'extra'
  shots: string[]
  candidates: number[]
  auto: number[]
  ids: number[]
  manual: boolean
}
export interface StoryBlock {
  position: number
  title: string
  detail: string
  content: string
  shots: number
  refs: ShotRef[]
}
export interface Storyboard {
  title: string
  filename: string
  fallback: string | null
  assets: ReferenceAsset[]
  blocks: StoryBlock[]
}

export const projectsApi = {
  bind: (id: number, position: number, ref: ShotRef, ids: number[] | null) =>
    request(`/projects/${id}/storyboard/${position}/reference`, 'PUT', { kind: ref.kind, label: ref.label, ids }),
  savePrompt: (id: number, asset: number, prompt: string) =>
    request<{ prompt: string }>(`/projects/${id}/assets/${asset}/prompt`, 'PATCH', { prompt }),
  history: (id: number, asset: number) =>
    request<ImageVersion[]>(`/projects/${id}/assets/${asset}/images`),
  selectImage: (id: number, asset: number, image: number) =>
    request<{ image_path: string }>(`/projects/${id}/assets/${asset}/images/${image}`, 'PUT'),
  generate: (id: number, data: GenerationOptions) =>
    request<{ queued: number }>(`/projects/${id}/assets/generate`, 'POST', data),
  progress: (id: number) => request<Progress[]>(`/projects/${id}/assets/progress`),
  storyboard: (id: number) =>
    request<Storyboard>('/projects/' + id + '/storyboard'),
  library: (id: number) => request<ProjectLibrary>('/projects/' + id + '/assets'),
  previewAssets: (asset: ProjectDocument) => request<AssetPreview>('/projects/asset-preview', 'POST', asset),
  list: () => request<ProjectSummary[]>('/projects'),
  create: (title: string, asset: ProjectDocument, storyboard: ProjectDocument) =>
    request<ProjectSummary>('/projects', 'POST', { title, asset, storyboard }),
}
