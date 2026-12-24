import { lazy, Suspense, useState, type Ref } from 'react'
import { demoMode } from '../lib/api'
import { active, conversationTitle } from '../lib/history'
import { sourceKeys, sourceLabel, sourceNames, sourceState, type Sources } from '../lib/source-health'
import { styleVariable } from '../lib/style-names'
import type { Conversation, ConversationSettings, History, HistoryStatus, Upload } from '../types'
import { ConversationMenu, HistoryIcon } from './ConversationMenu'
import { HistoryDialog, type HistoryDialogTarget } from './HistoryDialog'
import { groupSortOptions, HistoryGroups, type GroupSort } from './HistoryGroups'
import './Sidebar.css'

const UploadCatalog = lazy(() => import('./UploadCatalog').then(({ UploadCatalog }) => ({ default: UploadCatalog })))
const groupsKey = demoMode ? 'research-assistant.demo.groups.v1' : 'research-assistant.groups.v1'
type GroupPreferences = { names: string[]; order: GroupSort }

function savedGroups(): GroupPreferences {
  try {
    const saved = JSON.parse(localStorage.getItem(groupsKey) ?? 'null') as Partial<GroupPreferences> | null
    const names = Array.isArray(saved?.names)
      ? saved.names.filter((name) => typeof name === 'string' && name.trim() && name.length <= 40) : []
    const order = groupSortOptions.find(([key]) => key === saved?.order)?.[0] ?? 'recent'
    return { names, order }
  } catch {
    return { names: [], order: 'recent' }
  }
}

type Props = {
  history: History
  historyStatus: HistoryStatus
  storageError: boolean
  submitting: boolean
  dailyOpen: boolean
  settingsOpen: boolean
  settingsButton: Ref<HTMLButtonElement>
  taskCount: number
  sources?: Sources
  canLoadMore: boolean
  loadingMore: boolean
  onLoadMore: () => void
  onOpenQueue: () => void
  onOpenSources: () => void
  onSettings: () => void
  onToggleDaily: () => void
  onSelect: (id: string | null) => void
  onManage: (item: Conversation, changes: ConversationSettings | null) => Promise<void>
  catalogDisabled: boolean
  onAddUpload: (upload: Upload) => boolean
}

export function Sidebar({ history, historyStatus, storageError, submitting, dailyOpen, settingsOpen, settingsButton, taskCount, sources,
  canLoadMore, loadingMore, onLoadMore, onOpenQueue, onOpenSources, onSettings, onToggleDaily, onSelect, onManage,
  catalogDisabled, onAddUpload }: Props) {
  const [historyOpen, setHistoryOpen] = useState(false)
  const [catalogOpen, setCatalogOpen] = useState(false)
  const [catalogKey, setCatalogKey] = useState(0)
  const [menuId, setMenuId] = useState<string>()
  const [dialog, setDialog] = useState<HistoryDialogTarget>()
  const [error, setError] = useState('')
  const [groupPreferences, setGroupPreferences] = useState(savedGroups)
  const { conversations } = history
  const names = [...new Set([...conversations.flatMap((item) => item.group ? [item.group] : []), ...groupPreferences.names])]

  function saveGroups(next: GroupPreferences) {
    setError('')
    try {
      localStorage.setItem(groupsKey, JSON.stringify(next))
      setGroupPreferences(next)
      return true
    } catch {
      setError('浏览器无法保存分组设置，请重试。')
      return false
    }
  }

  function createGroup(name: string) {
    if (names.includes(name)) {
      setError('已存在同名分组')
      return
    }
    if (saveGroups({ ...groupPreferences, names: [name, ...groupPreferences.names] })) setDialog(undefined)
  }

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

  function renderItem(item: Conversation) {
    const title = conversationTitle(item)
    const membership = (item.pinned || item.archived) && item.group
    return (
      <div className="history-row" key={item.id}>
        <button type="button" title={title} className="history-item"
          aria-current={!settingsOpen && !dailyOpen && item.id === history.selected ? 'true' : undefined} disabled={submitting}
          onClick={() => selectConversation(item.id)}>
          {item.pinned && <HistoryIcon name="pin" />}
          <span><span className="history-title">{title}</span>
            {membership && <small className="history-membership" title={membership}>{membership}</small>}
          </span>
          {item.turns.some((turn) => active(turn.task)) && <span className="busy-dot" aria-label="正在调研" />}
        </button>
        <ConversationMenu item={item} groups={names} open={menuId === item.id}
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
        <button type="button" className="new-chat" aria-label="新建会话"
          aria-current={!settingsOpen && !dailyOpen && history.selected === null ? 'page' : undefined}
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
        {historyStatus === 'loading' && <p className="muted" role="status">正在读取会话历史…</p>}
        {error && !dialog && <p className="notice" role="alert">{error}</p>}
        <HistoryGroups conversations={conversations} ready={historyStatus === 'ready'} localGroups={groupPreferences.names}
          order={groupPreferences.order} onSort={(order) => saveGroups({ ...groupPreferences, order })}
          onCreate={() => { setError(''); setDialog({ action: 'group' }) }} renderItem={renderItem} />
        {canLoadMore && <button type="button" className="history-overflow-toggle" disabled={loadingMore}
          onClick={onLoadMore}>{loadingMore ? '正在加载…' : '加载更早会话'}</button>}
        <details className="history-group history-archive" onToggle={(event) => setCatalogOpen(event.currentTarget.open)}>
          <summary><HistoryIcon name="folder" /><span>跨会话附件库</span></summary>
          {catalogOpen && <Suspense fallback={<p className="muted" role="status">正在读取附件库…</p>}>
            <UploadCatalog key={catalogKey} conversations={conversations} disabled={catalogDisabled} onAdd={onAddUpload} />
          </Suspense>}
        </details>
        {storageError && <p className="notice" role="status">浏览器无法保存会话历史。</p>}
        {historyStatus === 'failed' && <p className="notice" role="status">无法读取服务端历史，请刷新重试。</p>}
      </nav>
      <div className="history-footer">
        <button ref={settingsButton} type="button" className="history-settings" aria-label="工作台设置"
          aria-current={settingsOpen ? 'page' : undefined} title="工作台设置" onClick={onSettings}
          style={settingsOpen ? { background: styleVariable('--selected') } : undefined}>
          <HistoryIcon name="settings" /> <span className="history-action-label">设置</span>
        </button>
      </div>
      {dialog && <HistoryDialog {...dialog} submitting={submitting} error={error}
        onDismiss={() => { setDialog(undefined); setError('') }}
        onConfirm={(changes) => {
          if (dialog.item) void manage(dialog.item, changes)
          else if (changes?.group) createGroup(changes.group)
        }} />}
    </aside>
  )
}
