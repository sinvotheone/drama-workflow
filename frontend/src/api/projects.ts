import { request, requestBody } from './http'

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
  audio_path: string | null
  audio_seconds: number | null
  status: 'pending' | 'queued' | 'generating' | 'completed' | 'failed'
  generation_error: string | null
}

export type ProjectLibrary = Omit<AssetPreview, 'assets'> & {
  title: string
  asset_error: string | null
  assets: StoredAsset[]
}

export interface GenerationOptions {
  channel_id: number
  n?: number
  model: string
  resolution: string
  aspect_ratio: string
  asset_ids: number[]
  asset_references?: Record<number, number[]>
}

// Keep in sync with GenerationInput.n.
export const MAX_IMAGES_PER_ASSET = 10
export function validImageCount(value: number | string): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= MAX_IMAGES_PER_ASSET
}

export interface AssetReference {
  id: number
  asset_id: number
  name: string
  mime: string
}

const referencesPath = (id: number, asset?: number) =>
  `/projects/${id}/assets${asset === undefined ? '' : '/' + asset}/references`

export const referenceUrl = (id: number, ref: AssetReference) =>
  '/api' + referencesPath(id, ref.asset_id) + '/' + ref.id

type Progress = Pick<StoredAsset, 'id' | 'status' | 'image_path' | 'generation_error'>

export interface ImageVersion {
  id: number
  image_path: string
}

export type ReferenceAsset = Pick<StoredAsset, 'id' | 'name' | 'variant' | 'code' | 'type' | 'image_path' | 'audio_path' | 'audio_seconds'>
export interface ShotRef {
  label: string
  kind: 'character' | 'scene' | 'extra' | 'custom'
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
  original: string | null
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
  references: (id: number) => request<AssetReference[]>(referencesPath(id)),
  uploadReference: (id: number, asset: number, file: File) =>
    requestBody<AssetReference>(referencesPath(id, asset) + '?name=' + encodeURIComponent(file.name),
      'POST', file, 'application/octet-stream'),
  copyReference: (id: number, asset: number, source: number, image_path: string) =>
    request<AssetReference>(referencesPath(id, asset) + '/copy', 'POST', { asset_id: source, image_path }),
  removeReference: (id: number, asset: number, reference: number) =>
    request<void>(referencesPath(id, asset) + '/' + reference, 'DELETE'),
  createAsset: (id: number, data: Pick<StoredAsset, 'type' | 'name' | 'variant' | 'prompt'>) =>
    request<{ id: number; code: string }>(`/projects/${id}/assets`, 'POST', data),
  saveBlock: (id: number, position: number, content: string | null) =>
    request(`/projects/${id}/storyboard/${position}/prompt`, 'PUT', { content }),
  bind: (id: number, position: number, ref: ShotRef, ids: number[] | null, label = ref.label) =>
    request(`/projects/${id}/storyboard/${position}/reference`, 'PUT', { kind: ref.kind, label, ids, previous_label: ref.kind === 'custom' && ref.label ? ref.label : null }),
  savePrompt: (id: number, asset: number, prompt: string) =>
    request<{ prompt: string }>(`/projects/${id}/assets/${asset}/prompt`, 'PATCH', { prompt }),
  history: (id: number, asset: number) =>
    request<ImageVersion[]>(`/projects/${id}/assets/${asset}/images`),
  selectImage: (id: number, asset: number, image: number) =>
    request<{ image_path: string }>(`/projects/${id}/assets/${asset}/images/${image}`, 'PUT'),
  deleteImage: (id: number, asset: number, image: number) =>
    request<void>(`/projects/${id}/assets/${asset}/images/${image}`, 'DELETE'),
  assetFolder: (id: number, asset: number) =>
    request<{ path: string }>(`/projects/${id}/assets/${asset}/folder`),
  uploadImage: (id: number, asset: number, file: File) =>
    requestBody<{ image_path: string }>(`/projects/${id}/assets/${asset}/upload`, 'POST', file, file.type),
  generate: (id: number, data: GenerationOptions) =>
    request<{ queued: number }>(`/projects/${id}/assets/generate`, 'POST', data),
  progress: (id: number) => request<Progress[]>(`/projects/${id}/assets/progress`),
  storyboard: (id: number) =>
    request<Storyboard>('/projects/' + id + '/storyboard'),
  createStoryBlock: (id: number) =>
    request<{ position: number; title: string }>('/projects/' + id + '/storyboard', 'POST'),
  library: (id: number) => request<ProjectLibrary>('/projects/' + id + '/assets'),
  previewAssets: (asset: ProjectDocument) => request<AssetPreview>('/projects/asset-preview', 'POST', asset),
  rename: (id: number, title: string) =>
    request<ProjectSummary>('/projects/' + id, 'PATCH', { title }),
  remove: (id: number) => request<void>('/projects/' + id, 'DELETE'),
  list: () => request<ProjectSummary[]>('/projects'),
  create: (title: string, asset: ProjectDocument, storyboard: ProjectDocument) =>
    request<ProjectSummary>('/projects', 'POST', { title, asset, storyboard }),
}
