type TokenUsage = { input_tokens: number; output_tokens: number }

export function contextPercent(usage: TokenUsage | undefined, contextWindow: number) {
  if (!usage || !Number.isFinite(contextWindow) || contextWindow <= 0) return 0
  const tokens = usage.input_tokens + usage.output_tokens
  return Number.isFinite(tokens) ? Math.min(100, Math.max(0, Math.round(tokens / contextWindow * 100))) : 0
}

export function stateOf(pct: number) {
  return pct > 90 ? 'danger' : pct >= 70 ? 'warn' : 'ok'
}
