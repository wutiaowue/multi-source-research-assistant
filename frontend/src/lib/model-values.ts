function numericToken(value: string, window?: number) {
  const match = /^(\d+(?:\.\d+)?)\s*([km%]?)$/i.exec(value.trim())
  if (!match) return undefined
  const amount = Number(match[1])
  const suffix = match[2]?.toLowerCase()
  const tokens = suffix === '%' ? window === undefined ? NaN : Math.floor(amount * window / 100)
    : amount * (suffix === 'k' ? 1000 : suffix === 'm' ? 1_000_000 : 1)
  return Number.isSafeInteger(tokens) ? tokens : undefined
}

export function parseModelValue(input: string, model: string, window?: number) {
  let first: number | undefined
  for (const part of input.split(/[,，]/)) {
    const equals = part.indexOf('=')
    const value = numericToken(part.slice(equals + 1), window)
    if (value === undefined) continue
    if (equals >= 0 && part.slice(0, equals).trim() === model) return value
    first ??= value
  }
  return first
}
