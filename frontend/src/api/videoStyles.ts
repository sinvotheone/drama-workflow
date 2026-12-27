import { request } from './http'

export interface VideoStyle {
  id: number
  name: string
  prompt: string
  active: 0 | 1
}

const base = '/settings/video-styles'
export const videoStyles = {
  list: () => request<VideoStyle[]>(base),
  active: () => request<VideoStyle | null>(base + '/active'),
  select: (id: number | null) => request<VideoStyle[]>(base + '/active', 'PUT', { id }),
  save: (id: number | null, name: string, prompt: string) =>
    request<VideoStyle[]>(id === null ? base : base + '/' + id, id === null ? 'POST' : 'PUT', { name, prompt }),
  remove: (id: number) => request<VideoStyle[]>(base + '/' + id, 'DELETE'),
}
