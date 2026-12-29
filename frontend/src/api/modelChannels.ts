import { request } from './http'

export type ModelKind = 'image' | 'video'

export type ProtocolCatalog = Record<ModelKind, { id: string; name: string }[]>

export interface ModelChannel {
  id: number
  name: string
  kind: ModelKind
  protocol_id: string | null
  base_url: string
  models: string[]
  has_api_key: boolean
  max_reference_images: number
}

export interface ChannelDraft {
  name: string
  kind: ModelKind
  protocol_id: string | null
  base_url: string
  models: string[]
  api_key: string
  max_reference_images?: number
}

export interface ChannelProbe {
  channel_id?: number
  base_url?: string
  api_key?: string
}

export interface ProbeResult {
  reachable: boolean
  ok: boolean
  suggested_base_url: string | null
  status_code: number | null
  error: string | null
}

export interface PluginInfo {
  id: string
  name: string
  folder: string
  version: string
  author: string
  enabled: boolean
  fingerprint: string
}

export interface PluginSource {
  name: string
  version: string
  filename: string
  source: string
  manifest: string | null
  enabled: boolean
}

export interface PluginReport {
  directory: string
  errors: string[]
  plugins: PluginInfo[]
}

export interface VideoModel {
  id: string
  name: string
  capabilities: {
    upload_notice?: string
    note?: string
    modes: string[]
    durations: number[]
    resolutions: string[]
    aspect_ratios: string[]
    max_images: number
    max_videos: number
    max_audios: number
    max_total_references: number | null
    max_audio_seconds: number | null
    audio_requires_image: boolean
    prompt_max_chars: number | null
  }
}

const base = '/settings/channels'

export const modelChannelsApi = {
  source: (key: string) => request<PluginSource>(base + '/plugins/' + encodeURIComponent(key) + '/source'),
  plugins: () => request<PluginReport>(base + '/plugins'),
  scan: () => request<PluginReport>(base + '/plugins/scan', 'POST'),
  switchPlugin: (plugin: PluginInfo) => request<PluginReport>(base + '/plugins/' + plugin.id, 'PUT',
    { enabled: !plugin.enabled, fingerprint: plugin.fingerprint }),
  videoModels: (id: string, data: ChannelProbe) =>
    request<VideoModel[]>(base + '/video-models?protocol_id=' + encodeURIComponent(id), 'POST', data),
  protocols: () => request<ProtocolCatalog>(base + '/protocols'),
  list: () => request<ModelChannel[]>(base),
  revealKey: (id: number) => request<{ api_key: string }>(base + '/' + id + '/key'),
  create: (draft: ChannelDraft) => request<ModelChannel>(base, 'POST', draft),
  update: (id: number, draft: ChannelDraft) => request<ModelChannel>(base + '/' + id, 'PUT', draft),
  remove: (id: number) => request<void>(base + '/' + id, 'DELETE'),
  test: (draft: ChannelProbe) => request<ProbeResult>(base + '/test', 'POST', draft),
}
