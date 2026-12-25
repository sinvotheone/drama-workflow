import { request } from './http'

export interface StorageSettings {
  data_dir: string
  projects_dir: string
  default_dir: string
}

export const systemApi = {
  storage: () => request<StorageSettings>('/settings/storage'),
  saveStorage: (projects_dir: string | null) =>
    request<StorageSettings>('/settings/storage', 'PUT', { projects_dir }),
  health: () => request<{ status: string; database: string }>('/health'),
}
