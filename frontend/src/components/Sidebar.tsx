import { lazy, Suspense, useId, useState, type ReactNode } from 'react'
import { active, conversationTitle } from '../lib/history'
import { sourceKeys, sourceLabel, sourceNames, sourceState, type Sources } from '../lib/source-health'
import type { Conversation, ConversationSettings, History, HistoryStatus, Upload } from '../types'
import { ConversationMenu, HistoryIcon, type DialogAction } from './ConversationMenu'
import { EmptyState } from './EmptyState'
import { HistoryDialog } from './HistoryDialog'
import { HistorySearch, useHistorySearch } from './HistorySearch'
import './Sidebar.css'

const UploadCatalog = lazy(() => import('./UploadCatalog').then(({ UploadCatalog }) => ({ default: UploadCatalog })))

type Props = {
  history: History
  historyStatus: HistoryStatus
  storageError: boolean
  submitting: boolean
  dailyOpen: boolean
  taskCount: number
  sources?: Sources
  canLoadMore: boolean
  loadingMore: boolean
  onLoadMore: () => void
  onOpenQueue: () => void
  onOpenSources: () => void
  onToggleDaily: () => void
  onSelect: (id: string | null) => void
  onManage: (item: Conversation, changes: ConversationSettings | null) => Promise<void>
  catalogDisabled: boolean
  onAddUpload: (upload: Upload) => boolean
}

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

export function Sidebar({ history, historyStatus, storageError, submitting, dailyOpen, taskCount, sources,
  canLoadMore, loadingMore, onLoadMore, onOpenQueue, onOpenSources, onToggleDaily, onSelect, onManage,
  catalogDisabled, onAddUpload }: Props) {
  const [historyOpen, setHistoryOpen] = useState(false)
  const [catalogOpen, setCatalogOpen] = useState(false)
  const [catalogKey, setCatalogKey] = useState(0)
  const [menuId, setMenuId] = useState<string>()
  const [dialog, setDialog] = useState<{ item: Conversation; action: DialogAction }>()
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const { conversations } = history
  const term = query.trim().toLowerCase()
  const searching = term.length > 0
  const matches = useHistorySearch(conversations, term)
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
  const names = [...groups.keys()]
  const visibleGroups = [...groups].filter(([, items]) => items.length > 0)

  function selectConversation(id: string | null) {
    onSelect(id)
    setHistoryOpen(false)
    setMenuId(undefined)
    setError('')
  }

  async function manage(item: Conversation, changes: ConversationSettings | null) {
    setError('')
    try {
      await onManage(item, changes)
      if (!changes) setCatalogKey((key) => key + 1)
      setDialog(undefined)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法更新会话，请重试。')
    }
  }

  function changeQuery(next: string) {
    setQuery(next)
    setMenuId(undefined)
  }

  function renderItem(item: Conversation, excerpt?: string) {
    const title = conversationTitle(item)
    const isResult = excerpt !== undefined
    const membership = isResult
      ? [item.group, item.archived && '已归档'].filter(Boolean).join(' · ')
      : (item.pinned || item.archived) && item.group
    return (
      <div className="history-row" key={item.id}>
        <button type="button" title={title} className="history-item"
          aria-current={!dailyOpen && item.id === history.selected ? 'true' : undefined} disabled={submitting}
          onClick={() => selectConversation(item.id)}>
          {item.pinned && <HistoryIcon name="pin" />}
          <span><span className="history-title">{title}</span>
            {membership && <small className="history-membership" title={membership}>{membership}</small>}
            {excerpt && <small className="history-match" title={excerpt}>{excerpt}</small>}
          </span>
          {item.turns.some((turn) => active(turn.task)) && <span className="busy-dot" aria-label="正在调研" />}
        </button>
        <ConversationMenu item={item} groups={names} open={menuId === item.id && searching === isResult}
          disabled={submitting || historyStatus === 'loading'}
          onOpen={(open) => setMenuId((prev) => open ? item.id : prev === item.id ? undefined : prev)}
          onChange={(changes) => void manage(item, changes)}
          onDialog={(action) => {
            setError('')
            setDialog({ item, action })
          }} />
      </div>
    )
  }

  return (
    <aside className="history" aria-label="工作台侧栏">
      <nav className="history-actions" aria-label="工作台导航">
        <button type="button" className="new-chat" aria-label="新建会话" aria-current={!dailyOpen && history.selected === null ? 'page' : undefined}
          onClick={() => selectConversation(null)} disabled={submitting}>
          <HistoryIcon name="message" /> <span className="history-action-label">新建会话</span>
        </button>
        <button type="button" className="queue-entry" aria-label={taskCount ? `进行中任务 ${taskCount} 项` : '进行中任务'}
          aria-haspopup="dialog" onClick={onOpenQueue}>
          <HistoryIcon name="queue" /> <span className="history-action-label">进行中任务</span>
          {taskCount > 0 && <span className="task-queue-count" aria-hidden>{taskCount}</span>}
        </button>
        <button type="button" className="daily-entry" aria-label="AI 日报" aria-pressed={dailyOpen} title={dailyOpen ? '返回当前对话' : undefined} onClick={() => {
          setHistoryOpen(false)
          setMenuId(undefined)
          onToggleDaily()
        }}>
          <HistoryIcon name="news" /> <span className="history-action-label">AI 日报</span>
        </button>
        <button type="button" className="source-entry" aria-label="数据源状态" aria-haspopup="dialog" onClick={onOpenSources}>
          <HistoryIcon name="sources" /> <span className="history-action-label">数据源状态</span>
          <span className="source-dots">
            {sourceKeys.map((key) => {
              const label = `${sourceNames[key]} ${sourceLabel(sources?.[key])}`
              return <span key={key} className="source-dot" data-state={sourceState(sources?.[key])} title={label}
                aria-hidden />
            })}
          </span>
        </button>
        <button type="button" className="history-toggle" aria-expanded={historyOpen} aria-controls="history-list"
          onClick={() => setHistoryOpen(!historyOpen)}>会话历史 <span className="history-chevron" aria-hidden /></button>
      </nav>
      <nav id="history-list" className={historyOpen ? 'history-list open' : 'history-list'} aria-label="会话历史">
        <h2>会话历史</h2>
        <HistorySearch value={query} onChange={changeQuery} />
        {historyStatus === 'loading' && <p className="muted" role="status">正在读取会话历史…</p>}
        {error && !dialog && <p className="notice" role="alert">{error}</p>}
        {searching && <section className="history-results" aria-label="搜索结果">
          {matches.map(({ item, excerpt }) => renderItem(item, excerpt))}
          {!matches.length && historyStatus === 'ready' && <EmptyState className="muted" role="status" description="未找到匹配的会话" />}
        </section>}
        <div hidden={searching}>
          {historyStatus === 'ready' && !conversations.length && <EmptyState className="muted" description="暂无会话" />}
          <h3>置顶</h3>
          <HistoryItems items={pinned} renderItem={renderItem} />
          {historyStatus === 'ready' && !pinned.length && <EmptyState className="muted" description="暂无置顶会话" />}
          {recent.length > 0 && <>
            <h3>最近</h3>
            <HistoryItems items={recent} renderItem={renderItem} />
          </>}
          <h3>分组</h3>
          {historyStatus === 'ready' && !visibleGroups.length && <EmptyState className="muted" description="暂无分组" />}
          {visibleGroups.map(([name, items]) => (
            <details className="history-group" key={name} open>
              <summary><HistoryIcon name="folder" /><span title={name}>{name}</span><small>{items.length}</small></summary>
              <HistoryItems items={items} renderItem={renderItem} />
            </details>
          ))}
          <details className="history-group history-archive">
            <summary><HistoryIcon name="archive" /><span>归档</span><small>{archived.length}</small></summary>
            <HistoryItems items={archived} renderItem={renderItem} />
            {historyStatus === 'ready' && !archived.length && <EmptyState className="muted" description="暂无归档会话" />}
          </details>
          {canLoadMore && <button type="button" className="history-overflow-toggle" disabled={loadingMore}
            onClick={onLoadMore}>{loadingMore ? '正在加载…' : '加载更早会话'}</button>}
        </div>
        <details className="history-group history-archive" onToggle={(event) => setCatalogOpen(event.currentTarget.open)}>
          <summary><HistoryIcon name="folder" /><span>跨会话附件库</span></summary>
          {catalogOpen && <Suspense fallback={<p className="muted" role="status">正在读取附件库…</p>}>
            <UploadCatalog key={catalogKey} conversations={conversations} disabled={catalogDisabled} onAdd={onAddUpload} />
          </Suspense>}
        </details>
        {storageError && <p className="notice" role="status">浏览器无法保存会话历史。</p>}
        {historyStatus === 'failed' && <p className="notice" role="status">无法读取服务端历史，请刷新重试。</p>}
      </nav>
      {dialog && <HistoryDialog {...dialog} submitting={submitting} error={error}
        onDismiss={() => { setDialog(undefined); setError('') }}
        onConfirm={(changes) => void manage(dialog.item, changes)} />}
    </aside>
  )
}
