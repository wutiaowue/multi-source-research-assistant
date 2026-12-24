import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import type { Conversation } from '../types'
import { HistoryIcon } from './ConversationMenu'
import { EmptyState } from './EmptyState'

const VISIBLE_CONVERSATIONS = 5
export const groupSortOptions = [
  ['recent', '最近活动'], ['name', '名称升序'], ['name-desc', '名称降序'],
] as const
export type GroupSort = typeof groupSortOptions[number][0]
const groupCollator = new Intl.Collator('zh-CN', { numeric: true })

function GroupHeading({ order, onCreate, onSort }: {
  order: GroupSort; onCreate: () => void; onSort: (order: GroupSort) => void
}) {
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!open) return
    const dismiss = (event: Event) => {
      const panel = menu.current
      if (panel?.matches(':popover-open') && !(event.target instanceof Node && panel.contains(event.target))) panel.hidePopover()
    }
    window.addEventListener('resize', dismiss)
    document.addEventListener('scroll', dismiss, true)
    return () => {
      window.removeEventListener('resize', dismiss)
      document.removeEventListener('scroll', dismiss, true)
    }
  }, [open])

  function toggle() {
    const panel = menu.current!
    const button = trigger.current!
    if (panel.matches(':popover-open')) {
      panel.hidePopover()
      return
    }
    panel.showPopover({ source: button })
    const rect = button.getBoundingClientRect()
    const height = panel.offsetHeight
    panel.style.left = `${Math.max(8, Math.min(rect.right, innerWidth - 8) - panel.offsetWidth)}px`
    panel.style.top = `${Math.max(8, rect.bottom + height <= innerHeight - 8 ? rect.bottom : rect.top - height)}px`
    panel.querySelector<HTMLButtonElement>('[aria-current]')?.focus({ preventScroll: true })
  }

  return <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 10 }}>
    <h3 style={{ marginBlock: 0 }}>分组</h3>
    <div style={{ display: 'flex' }}>
      <button type="button" className="history-more" aria-label="新建分组" title="新建分组"
        aria-haspopup="dialog" onClick={onCreate}><HistoryIcon name="folderAdd" /></button>
      <button ref={trigger} type="button" className="history-more" aria-label="分组排序方式" title="分组排序方式"
        aria-haspopup="menu" aria-controls={id} aria-expanded={open} onClick={toggle}><HistoryIcon name="sort" /></button>
    </div>
    <div ref={menu} id={id} popover="auto" className="history-menu" role="menu" aria-label="分组排序方式"
      onToggle={(event) => setOpen(event.currentTarget.matches(':popover-open'))}
      onKeyDown={(event) => {
        if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
        event.preventDefault()
        const buttons = [...event.currentTarget.querySelectorAll('button')]
        const index = buttons.indexOf(event.target as HTMLButtonElement)
        const offset = event.key === 'ArrowDown' ? 1 : -1
        buttons[(index + offset + buttons.length) % buttons.length]?.focus()
      }}>
      <div className="history-menu-list paper-panel floating-panel">
        {groupSortOptions.map(([key, label]) => <button key={key} type="button" role="menuitem"
          aria-current={key === order || undefined} onClick={() => {
            onSort(key)
            menu.current?.hidePopover()
            trigger.current?.focus({ preventScroll: true })
          }}>
          <HistoryIcon name={key === order ? 'check' : 'sort'} />{label}
        </button>)}
      </div>
    </div>
  </div>
}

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

export function HistoryGroups({ conversations, ready, localGroups, order, onCreate, onSort, renderItem }: {
  conversations: Conversation[]
  ready: boolean
  localGroups: string[]
  order: GroupSort
  onCreate: () => void
  onSort: (order: GroupSort) => void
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
  for (const name of localGroups) if (!groups.has(name)) groups.set(name, [])
  const visibleGroups = [...groups].filter(([name, items]) => items.length > 0 || localGroups.includes(name))
  if (order !== 'recent') {
    const direction = order === 'name' ? 1 : -1
    visibleGroups.sort(([a], [b]) => direction * groupCollator.compare(a, b))
  }
  return <>
    {ready && !conversations.length && <EmptyState className="muted" description="暂无会话" />}
    <h3>置顶</h3>
    <HistoryItems items={pinned} renderItem={renderItem} />
    {ready && !pinned.length && <EmptyState className="muted" description="暂无置顶会话" />}
    {recent.length > 0 && <>
      <h3>最近</h3>
      <HistoryItems items={recent} renderItem={renderItem} />
    </>}
    <GroupHeading order={order} onCreate={onCreate} onSort={onSort} />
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
