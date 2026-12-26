import type { Turn } from '../types'

export function sessionContext(turns: Turn[]): { tokens: number; estimated: boolean } {
  let tokens = 0
  let estimated = false
  let waitForNextUsage = false
  for (const { task } of turns) {
    const usage = (task.usage?.input_tokens ?? 0) + (task.usage?.output_tokens ?? 0)
    let compacted = false
    let baseline: number | undefined
    let usageBeforeReset = 0
    let afterTurn: number | undefined
    for (const event of task.events) {
      if (event.kind !== 'compact') continue
      if (event.after_turn) {
        if (typeof event.baseline_tokens === 'number') afterTurn = event.baseline_tokens
        continue
      }
      compacted = true
      if (typeof event.baseline_tokens === 'number') {
        baseline = event.baseline_tokens
        usageBeforeReset = event.usage_before_reset ?? 0
      }
    }
    if (afterTurn !== undefined) {
      tokens = afterTurn
      estimated = true
      waitForNextUsage = true
    } else if (compacted) {
      const measured = Math.max(0, usage - usageBeforeReset)
      estimated = measured === 0 && baseline !== undefined
      tokens = estimated ? (baseline ?? 0) : measured
      waitForNextUsage = false
    } else if (waitForNextUsage && usage > 0) {
      tokens = usage
      estimated = false
      waitForNextUsage = false
    } else {
      tokens += usage
    }
  }
  return { tokens, estimated }
}

export function sessionContextTokens(turns: Turn[]) {
  return sessionContext(turns).tokens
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
