import { useId, useState, type ReactNode } from 'react'
import type { Conversation } from '../types'
import { HistoryIcon } from './ConversationMenu'
import { EmptyState } from './EmptyState'

const VISIBLE_CONVERSATIONS = 5

function HistoryItems({ items, renderItem }: {
  items: Conversation[]
  renderItem: (item: Conversation) => ReactNode
}) {
  const [expanded, setExpanded] = useState(false)
  const id = useId()
  const hiddenCount = items.length - VISIBLE_CONVERSATIONS
  return (
    <>
      <div id={id}>
        {(expanded ? items : items.slice(0, VISIBLE_CONVERSATIONS)).map((item) => renderItem(item))}
      </div>
      {hiddenCount > 0 && (
        <button type="button" className="history-overflow-toggle" aria-expanded={expanded}
          aria-controls={id} onClick={() => setExpanded(!expanded)}>
          {expanded ? '收起' : `查看更多 (${hiddenCount})`}
        </button>
      )}
    </>
  )
}

export function HistoryGroups({ conversations, ready, renderItem }: {
  conversations: Conversation[]
  ready: boolean
  renderItem: (item: Conversation) => ReactNode
}) {
  const pinned: Conversation[] = []
  const recent: Conversation[] = []
  const archived: Conversation[] = []
  const groups = new Map<string, Conversation[]>()
  for (const item of conversations) {
    if (item.group && !groups.has(item.group)) groups.set(item.group, [])
    if (item.archived) archived.push(item)
    else if (item.pinned) pinned.push(item)
    else if (item.group) groups.get(item.group)!.push(item)
    else recent.push(item)
  }
  const visibleGroups = [...groups].filter(([, items]) => items.length > 0)
  return <>
    {ready && !conversations.length && <EmptyState className="muted" description="暂无会话" />}
    <h3>置顶</h3>
    <HistoryItems items={pinned} renderItem={renderItem} />
    {ready && !pinned.length && <EmptyState className="muted" description="暂无置顶会话" />}
    {recent.length > 0 && <>
      <h3>最近</h3>
      <HistoryItems items={recent} renderItem={renderItem} />
    </>}
    <h3>分组</h3>
    {ready && !visibleGroups.length && <EmptyState className="muted" description="暂无分组" />}
    {visibleGroups.map(([name, items]) => (
      <details className="history-group" key={name} open>
        <summary><HistoryIcon name="folder" /><span title={name}>{name}</span><small>{items.length}</small></summary>
        <HistoryItems items={items} renderItem={renderItem} />
      </details>
    ))}
    <details className="history-group history-archive">
      <summary><HistoryIcon name="archive" /><span>归档</span><small>{archived.length}</small></summary>
      <HistoryItems items={archived} renderItem={renderItem} />
      {ready && !archived.length && <EmptyState className="muted" description="暂无归档会话" />}
    </details>
  </>
}
