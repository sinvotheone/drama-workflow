import { request } from './http'

export interface StorageSettings {
  data_dir: string
  projects_dir: string
  default_dir: string
  jianying_drafts_dir: string | null
}

export const systemApi = {
  storage: () => request<StorageSettings>('/settings/storage'),
  saveStorage: (projects_dir: string | null) =>
    request<StorageSettings>('/settings/storage', 'PUT', { projects_dir }),
  saveJianyingStorage: (jianying_drafts_dir: string | null) =>
    request<StorageSettings>('/settings/storage/jianying', 'PUT', { jianying_drafts_dir }),
  health: () => request<{ status: string; database: string }>('/health'),
}
