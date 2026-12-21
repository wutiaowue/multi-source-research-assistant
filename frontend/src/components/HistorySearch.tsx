import { useRef } from 'react'
import { conversationTitle } from '../lib/history'
import type { Conversation } from '../types'
import { HistoryIcon } from './ConversationMenu'

export function searchHistory(conversations: Conversation[], term: string) {
  return conversations.flatMap((item) => {
    const [first, ...followUps] = item.turns
    const followUp = followUps.find(({ question }) => question.toLowerCase().includes(term))
    if (!followUp && !conversationTitle(item).toLowerCase().includes(term) &&
        !first?.question.toLowerCase().includes(term)) return []
    if (!followUp) return [{ item, excerpt: '' }]

    const { question } = followUp
    const match = question.toLowerCase().indexOf(term)
    const start = Math.max(0, match - 8)
    const end = Math.min(question.length, match + Math.min(term.length, 36) + 32)
    const text = question.slice(start, end).replace(/\s+/g, ' ').trim()
    return [{ item, excerpt: `${start ? '…' : ''}${text}${end < question.length ? '…' : ''}` }]
  })
}

export function HistorySearch({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const input = useRef<HTMLInputElement>(null)
  return (
    <div className="history-search">
      <HistoryIcon name="search" />
      <input ref={input} type="search" aria-label="搜索历史会话" placeholder="搜索历史会话"
        value={value} onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && value && !event.nativeEvent.isComposing) {
            event.preventDefault()
            onChange('')
          }
        }} />
      {value && <button type="button" aria-label="清空搜索" title="清空搜索"
        onClick={() => { onChange(''); input.current?.focus() }}>
        <HistoryIcon name="close" />
      </button>}
    </div>
  )
}
