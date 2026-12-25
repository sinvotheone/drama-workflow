export async function request<T>(path: string, method = 'GET', data?: object): Promise<T> {
  const isFile = data instanceof Blob
  const response = await fetch('/api' + path, {
    method,
    headers: data ? { 'Content-Type': isFile ? 'application/octet-stream' : 'application/json' } : undefined,
    body: isFile ? data : data ? JSON.stringify(data) : undefined,
  })
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const fallback = response.status === 422 ? '请检查表单中的必填项和地址格式' : '本地服务请求失败'
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : fallback)
  }
  return payload as T
}
