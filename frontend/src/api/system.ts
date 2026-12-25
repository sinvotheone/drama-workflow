import { request } from './http'

export const systemApi = {
  health: () => request<{ status: string; database: string }>('/health'),
}
