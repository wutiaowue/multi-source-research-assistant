export function turnLabel(question: string, max = 18): string {
  const text = question.replace(/\s+/g, ' ').trim()
  const characters = Array.from(text)
  return characters.length > max ? characters.slice(0, max).join('') + '…' : text || '（空问题）'
}

export function activeTurnIndex(tops: number[], position: number): number {
  for (let index = tops.length - 1; index > 0; index--) {
    if (tops[index]! <= position) return index
  }
  return tops.length ? 0 : -1
}
