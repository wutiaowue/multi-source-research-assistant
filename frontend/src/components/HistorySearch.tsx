import { useRef } from 'react'
import { conversationTitle } from '../lib/history'
import type { Conversation } from '../types'
import { HistoryIcon } from './ConversationMenu'

export function searchHistory(conversations: Conversation[], term: string) {
  return conversations.flatMap((item) => {
    const [first, ...followUps] = item.turns
    const followUp = followUps.find(({ question }) => question.toLowerCase().includes(term))
    if (!followUp && (conversationTitle(item).toLowerCase().includes(term) ||
        first?.question.toLowerCase().includes(term))) return [{ item, excerpt: '' }]

    const label = followUp ? '追问' : '研报'
    const source = followUp?.question ?? item.turns.find(({ task }) =>
      task.markdown.toLowerCase().includes(term))?.task.markdown
    if (!source) return []
    const match = source.toLowerCase().indexOf(term)
    const start = Math.max(0, match - 8)
    const end = Math.min(source.length, match + Math.min(term.length, 36) + 32)
    const text = source.slice(start, end).replace(/\s+/g, ' ').trim()
    return [{ item, excerpt: `${label} · ${start ? '…' : ''}${text}${end < source.length ? '…' : ''}` }]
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
