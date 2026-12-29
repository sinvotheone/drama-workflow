export async function request<T>(path: string, method = 'GET', data?: object): Promise<T> {
  return requestBody<T>(path, method, data ? JSON.stringify(data) : undefined, data ? 'application/json' : undefined)
}

export async function requestBody<T>(path: string, method: string, body?: BodyInit, contentType?: string): Promise<T> {
  const response = await fetch('/api' + path, {
    method,
    headers: contentType ? { 'Content-Type': contentType } : undefined,
    body,
  })
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const fallback = response.status === 422 ? '请检查表单中的必填项和地址格式' : '本地服务请求失败'
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : fallback)
  }
  return payload as T
}
