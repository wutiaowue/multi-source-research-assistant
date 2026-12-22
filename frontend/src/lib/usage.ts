export type UsageTotals = {
  input_tokens: number
  output_tokens: number
  measured_tasks: number
  missing_tasks: number
}

export function localUsageWindow(now: Date) {
  const start = new Date(now)
  start.setHours(0, 0, 0, 0)
  const end = new Date(start)
  end.setDate(end.getDate() + 1)
  return { start, end }
}
