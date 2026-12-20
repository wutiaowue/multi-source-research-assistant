import type { ResearchTask } from '../types'

export const demoMode = import.meta.env.MODE === 'demo'
const send = demoMode
  ? async (path: string, options?: RequestInit) => (await import('../demo')).demoRequest(path, options)
  : fetch

export class RequestError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await send(path, options)
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new RequestError(typeof data?.detail === 'string' ? data.detail : `请求失败（${response.status}）`, response.status)
  }
  return response.json()
}

export function submitTask(question: string, files: File[], sessionId?: string) {
  const body = new FormData()
  body.append('question', question)
  files.forEach((file) => body.append('files', file))
  if (sessionId) body.append('session_id', sessionId)
  return request<ResearchTask>('/api/tasks', { method: 'POST', body })
}
