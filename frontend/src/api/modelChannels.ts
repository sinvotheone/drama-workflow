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
}

export interface ChannelDraft {
  name: string
  kind: ModelKind
  protocol_id: string | null
  base_url: string
  models: string[]
  api_key: string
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

const base = '/settings/channels'

export const modelChannelsApi = {
  protocols: () => request<ProtocolCatalog>(base + '/protocols'),
  list: () => request<ModelChannel[]>(base),
  revealKey: (id: number) => request<{ api_key: string }>(base + '/' + id + '/key'),
  create: (draft: ChannelDraft) => request<ModelChannel>(base, 'POST', draft),
  update: (id: number, draft: ChannelDraft) => request<ModelChannel>(base + '/' + id, 'PUT', draft),
  remove: (id: number) => request<void>(base + '/' + id, 'DELETE'),
  test: (draft: ChannelProbe) => request<ProbeResult>(base + '/test', 'POST', draft),
}
