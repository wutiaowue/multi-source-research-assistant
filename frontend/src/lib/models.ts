import type { Model, ModelList } from '../types'
import { request } from './api'

export type ModelInput = Pick<Model, 'label' | 'model' | 'base_url' | 'context_window' | 'supports_thinking'> & {
  id?: string
  api_key?: string
}

export async function fetchModels(signal?: AbortSignal) {
  const catalog = await request<ModelList>('/api/models', { signal })
  if (!Array.isArray(catalog?.models) || typeof catalog.default !== 'string') throw new Error('模型列表格式无效')
  return catalog
}

export function changeModel(path: string, data?: ModelInput | { id: string }) {
  return request<ModelList>('/api/models' + path, data ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  } : { method: 'DELETE' })
}
