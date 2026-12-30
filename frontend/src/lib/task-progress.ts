import type { ResearchTask, TaskEvent } from '../types'

const fileLabels = ['正在读取附件', '附件读取完成'] as const
const sourceLabels: Record<string, readonly [string, string]> = {
  read_uploaded_file: fileLabels,
  search_web: ['正在检索公开资料', '网页检索完成'],
  read_web_source: ['正在查阅网页原文', '已查阅网页原文'],
  lookup_monthly_sales: ['正在查询业务数据库', '业务数据库查询完成'],
  search_knowledge: ['正在检索知识库', '知识库检索完成'],
}

type Step = {
  key: string
  label: string
  state: 'running' | 'done' | 'failed' | 'stopped'
  duration?: number
  sources?: number
  source?: { href: string; label: string }
}

function sourceLink(href?: string) {
  if (!href) return
  try {
    const url = new URL(href)
    if ((url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password) {
      return { href, label: url.hostname }
    }
  } catch {
    return
  }
}

export function taskTimeline(events: TaskEvent[], state: ResearchTask['state']) {
  const steps = new Map<string, Step>()
  const legacy = new Map<string, string[]>()
  const hasFileTool = events.some((event) => event.tool === 'read_uploaded_file')
  const set = (key: string, step: Omit<Step, 'key'>) => steps.set(key, { key, ...step })
  const finish = (key: string, label: string, completed: boolean) => {
    if (steps.has(key)) set(key, { label, state: completed ? 'done' : 'stopped' })
  }

  for (const [index, event] of events.entries()) {
    if (event.kind === 'queued') set('queued', { label: '等待执行', state: 'running' })
    if (event.kind === 'running') finish('queued', '排队结束', true)
    const tool = event.tool
    const labels = tool && Object.hasOwn(sourceLabels, tool) ? sourceLabels[tool] : undefined
    if (labels && tool && (event.kind === 'tool' || event.kind === 'tool_result')) {
      const started = event.kind === 'tool'
      let key = event.step_id === undefined ? undefined : `source:${event.step_id}`
      if (key === undefined && started) {
        key = `old:${index}`
        const queue = legacy.get(tool) ?? []
        queue.push(key)
        legacy.set(tool, queue)
      }
      key ??= legacy.get(tool)?.shift() ?? `old:${index}`
      set(key, {
        label: event.step_id !== undefined ? event.message : labels[started ? 0 : 1],
        state: started ? 'running' : event.phase === 'failed' ? 'failed' : 'done',
        duration: event.duration_ms,
        sources: event.sources_count,
        source: tool === 'read_web_source' && !started && event.phase !== 'failed' ? sourceLink(event.source_url) : undefined,
      })
    }
    if (event.kind === 'file' && !hasFileTool) {
      set('file', {
        label: event.phase === 'failed' ? '附件读取失败' : fileLabels[event.phase === 'done' ? 1 : 0],
        state: event.phase === 'failed' ? 'failed' : event.phase === 'done' ? 'done' : 'running',
      })
    }
    if (event.kind === 'scope') set('scope', { label: '正在核对关键数字与统计口径', state: 'running' })
    if (event.kind === 'export') {
      finish('scope', '已核对关键数字与统计口径', true)
      set('export', { label: '正在整理报告', state: 'running' })
    }
  }

  if (state !== 'queued' && state !== 'running') {
    finish('export', state === 'completed' ? '已整理报告' : '报告整理未完成', state === 'completed')
    for (const [key, step] of steps) {
      if (step.state === 'running') set(key, {
        label: step.label.replace(/^正在|^等待/u, '') + '未完成', state: 'stopped',
      })
    }
  }
  return [...steps.values()]
}

export function newestTaskSnapshot(current: ResearchTask, next: ResearchTask) {
  if (current.state !== 'running' && current.state !== 'queued') return current
  if (next.state !== 'running' && next.state !== 'queued') return next
  if (current.state === 'running' && next.state === 'queued') return current
  if (current.revision !== undefined && next.revision !== undefined) {
    return next.revision > current.revision ? next : current
  }
  return next.events.length < current.events.length ? current : next
}
