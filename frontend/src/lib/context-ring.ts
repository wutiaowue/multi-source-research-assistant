import type { Turn } from '../types'

export function sessionContextTokens(turns: Turn[]) {
  let used = 0
  for (const { task } of turns) {
    if (task.events.some((event) => event.kind === 'compact')) used = 0
    used += (task.usage?.input_tokens ?? 0) + (task.usage?.output_tokens ?? 0)
  }
  return used
}

export function contextPercent(tokens: number, contextWindow: number) {
  if (!Number.isFinite(tokens) || !Number.isFinite(contextWindow) || contextWindow <= 0) return 0
  return Math.min(99, Math.max(0, Math.floor(tokens * 100 / contextWindow)))
}

export function compactThreshold(window: number, threshold: number) {
  return threshold || Math.floor(window * 4 / 5)
}

export function stateOf(pct: number) {
  return pct > 90 ? 'danger' : pct >= 70 ? 'warn' : 'ok'
}
