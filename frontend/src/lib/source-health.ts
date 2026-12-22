export const sourceNames = {
  tavily: 'Tavily', mysql: 'MySQL', ragflow: 'RAGFlow',
}

export type SourceStatus = {
  configured: boolean
  ok?: boolean
  latency_ms?: number
  error?: 'timeout' | 'auth' | 'connection' | 'rate_limit' | 'response'
  last_failure_at?: string
}

export type Sources = Record<keyof typeof sourceNames, SourceStatus>
export type HealthSources = Sources & { mineru?: Pick<SourceStatus, 'configured'> }
export type Configuration = { [key in 'deepseek' | 'mineru' | keyof Sources]?: boolean }
export const sourceKeys = Object.keys(sourceNames) as (keyof Sources)[]

export function sourceState(source?: SourceStatus) {
  return source?.ok === true ? 'online' : source?.ok === false ? 'offline' : 'unknown'
}

export function sourceLabel(source?: SourceStatus) {
  if (!source) return '待检查'
  if (!source.configured) return '未配置'
  if (source.ok === undefined) return '已配置 · 未探测'
  return source.ok ? '可用' : '连接失败'
}
