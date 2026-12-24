import type { Model, ModelList } from '../types'
import { request } from './api'
import type { components } from '../api-schema'

export type ModelInput = Pick<Model, 'label' | 'model' | 'provider' | 'base_url' | 'context_window' | 'max_output'
  | 'compact_threshold' | 'supports_thinking'> & {
  id?: string
  api_key?: string
}

export type ModelConnection = Pick<ModelInput, 'provider' | 'base_url' | 'api_key'>
export type DiscoveredModel = components['schemas']['ModelDiscoveryItem']

export function discoverModels(connection: ModelConnection, signal: AbortSignal) {
  return request<components['schemas']['ModelDiscoveryResponse']>('/api/models/discover', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(connection), signal,
  })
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
