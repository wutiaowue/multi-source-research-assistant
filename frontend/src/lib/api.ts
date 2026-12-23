import type { DraftFile, ResearchTask } from '../types'
import type { ReplyStyle } from './reply-styles'

export const demoMode = import.meta.env.MODE === 'demo'
export const workspaceSignedOut = 'workspace-signed-out'
const send = demoMode
  ? async (path: string, options?: RequestInit) => (await import('../demo')).demoRequest(path, options)
  : fetch

export class RequestError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) { super(message) }
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await send(path, options)
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    if (!demoMode && response.status === 401 && !(path === '/api/session' && options?.method === 'POST')) {
      window.dispatchEvent(new Event(workspaceSignedOut))
    }
    throw new RequestError(
      typeof data?.detail === 'string' ? data.detail : `请求失败（${response.status}）`,
      response.status, typeof data?.code === 'string' ? data.code : undefined,
    )
  }
  return response.json()
}

export function cancelTask(id: string) {
  return request<ResearchTask>(`/api/tasks/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
}

export function submitTask(question: string, files: DraftFile[], sessionId?: string, editId?: string,
  replyStyle?: ReplyStyle, model?: string) {
  const body = new FormData()
  const references: { task_id: string; name: string }[] = []
  body.append('question', question)
  for (const file of files) {
    if (file instanceof File) body.append('files', file)
    else if ('sourceTaskId' in file) references.push({ task_id: file.sourceTaskId, name: file.name })
    else if ('catalogUploadId' in file) body.append('catalog_upload_ids', file.catalogUploadId)
    else {
      body.set('restore_task_id', file.restoredFrom)
      body.append('retained_files', file.name)
    }
  }
  if (references.length) body.set('reuse_files', JSON.stringify(references))
  if (sessionId) body.append('session_id', sessionId)
  if (editId) body.append('edit_task_id', editId)
  if (replyStyle) body.append('reply_style', replyStyle)
  if (model) body.append('model', model)
  return request<ResearchTask & { replaced_id?: string }>('/api/tasks', { method: 'POST', body })
}
