import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { active, conversationTitle } from '../lib/history'
import type { Conversation, ConversationSettings, History, HistoryStatus } from '../types'
import { ConversationMenu, HistoryIcon, type DialogAction } from './ConversationMenu'
import { HistorySearch, searchHistory } from './HistorySearch'
import './Sidebar.css'

type Props = {
  history: History
  historyStatus: HistoryStatus
  storageError: boolean
  submitting: boolean
  dailyOpen: boolean
  onToggleDaily: () => void
  onSelect: (id: string | null) => void
  onManage: (item: Conversation, changes: ConversationSettings | null) => Promise<void>
}

const dialogTitles = { rename: '重命名会话', group: '新建分组', delete: '删除会话' }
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

export function Sidebar({ history, historyStatus, storageError, submitting, dailyOpen, onToggleDaily, onSelect, onManage }: Props) {
  const [historyOpen, setHistoryOpen] = useState(false)
  const [menuId, setMenuId] = useState<string>()
  const [dialog, setDialog] = useState<{ item: Conversation; action: DialogAction }>()
  const dialogElement = useRef<HTMLDialogElement>(null)
  const dialogTitle = useId()
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const { conversations } = history
  const term = query.trim().toLowerCase()
  const searching = term.length > 0
  const matches = searching ? searchHistory(conversations, term) : []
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
  const deleting = dialog?.action === 'delete'

  useLayoutEffect(() => {
    if (dialog && !dialogElement.current?.open) dialogElement.current?.showModal()
  }, [dialog])

  function dismissDialog() {
    if (submitting) return
    dialogElement.current?.close()
    setDialog(undefined)
    setError('')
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
      dialogElement.current?.close()
      setDialog(undefined)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法更新会话，请重试。')
    }
  }

  function confirm() {
    if (!dialog || submitting || (!deleting && !value.trim())) return
    const { item, action } = dialog
    void manage(item, deleting ? null : action === 'rename' ? { title: value.trim() } : { group: value.trim() })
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
            setValue(action === 'rename' ? title.replace(/\s+/g, ' ').slice(0, 80) : '')
            setDialog({ item, action })
          }} />
      </div>
    )
  }

  return (
    <aside className="history" aria-label="工作台侧栏">
      <nav className="history-actions" aria-label="工作台导航">
        <button type="button" className="new-chat" aria-current={!dailyOpen && history.selected === null ? 'page' : undefined}
          onClick={() => selectConversation(null)} disabled={submitting}>
          <HistoryIcon name="message" /> 新建会话
        </button>
        <button type="button" className="daily-entry" aria-pressed={dailyOpen} title={dailyOpen ? '返回当前对话' : undefined} onClick={() => {
          setHistoryOpen(false)
          setMenuId(undefined)
          onToggleDaily()
        }}>
          <HistoryIcon name="news" /> AI 日报
        </button>
        <button type="button" className="history-toggle" aria-expanded={historyOpen} aria-controls="history-list"
          onClick={() => setHistoryOpen(!historyOpen)}>会话历史 <span className="history-chevron" aria-hidden /></button>
      </nav>
      <nav id="history-list" className={historyOpen ? 'history-list open' : 'history-list'} aria-label="会话历史"
        onScroll={() => setMenuId(undefined)}>
        <h2>会话历史</h2>
        <HistorySearch value={query} onChange={changeQuery} />
        {historyStatus === 'loading' && <p className="muted" role="status">正在读取会话历史…</p>}
        {error && !dialog && <p className="notice" role="alert">{error}</p>}
        {searching && <section className="history-results" aria-label="搜索结果">
          {matches.map(({ item, excerpt }) => renderItem(item, excerpt))}
          {!matches.length && historyStatus === 'ready' && <p className="muted" role="status">未找到匹配的会话</p>}
        </section>}
        <div hidden={searching}>
          {historyStatus === 'ready' && !conversations.length && <p className="muted">暂无会话</p>}
          <h3>置顶</h3>
          <HistoryItems items={pinned} renderItem={renderItem} />
          {historyStatus === 'ready' && !pinned.length && <p className="muted">暂无置顶会话</p>}
          {recent.length > 0 && <>
            <h3>最近</h3>
            <HistoryItems items={recent} renderItem={renderItem} />
          </>}
          <h3>分组</h3>
          {historyStatus === 'ready' && !visibleGroups.length && <p className="muted">暂无分组</p>}
          {visibleGroups.map(([name, items]) => (
            <details className="history-group" key={name} open>
              <summary><HistoryIcon name="folder" /><span title={name}>{name}</span><small>{items.length}</small></summary>
              <HistoryItems items={items} renderItem={renderItem} />
            </details>
          ))}
          <details className="history-group history-archive">
            <summary><HistoryIcon name="archive" /><span>归档</span><small>{archived.length}</small></summary>
            <HistoryItems items={archived} renderItem={renderItem} />
            {historyStatus === 'ready' && !archived.length && <p className="muted">暂无归档会话</p>}
          </details>
        </div>
        {storageError && <p className="notice" role="status">浏览器无法保存会话历史。</p>}
        {historyStatus === 'failed' && <p className="notice" role="status">无法读取服务端历史，请刷新重试。</p>}
      </nav>
      {dialog && <dialog ref={dialogElement} className="history-dialog" aria-labelledby={dialogTitle}
        onCancel={(event) => { event.preventDefault(); dismissDialog() }}>
        <h2 id={dialogTitle}>{dialogTitles[dialog.action]}</h2>
        {deleting ? <p className="history-warning">
          确认永久删除「{conversationTitle(dialog.item)}」的全部 {dialog.item.turns.length} 轮对话？此操作无法撤销。
          {dialog.item.fromServer && '磁盘中的报告和附件将保留。'}
        </p> : (
          <input className="history-input" autoFocus aria-label={dialog.action === 'group' ? '分组名称' : '会话名称'}
            placeholder={dialog.action === 'group' ? '输入分组名称' : '输入会话名称'}
            maxLength={dialog.action === 'group' ? 40 : 80} value={value} disabled={submitting}
            onChange={(e) => setValue(e.target.value)} onFocus={(e) => e.target.select()}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && e.keyCode !== 229) confirm() }} />
        )}
        {error && <p className="notice" role="alert">{error}</p>}
        <div className="history-dialog-actions">
          <button type="button" onClick={dismissDialog} disabled={submitting} autoFocus={deleting}>取消</button>
          {deleting && !dialog.item.archived && <button type="button" disabled={submitting}
            onClick={() => void manage(dialog.item, { archived: true })}>改为归档</button>}
          <button type="button" onClick={confirm} disabled={submitting || (!deleting && !value.trim())}
            className={deleting ? 'danger' : 'primary'}>
            {deleting ? '确认删除' : dialog.action === 'group' ? '创建并移入' : '保存'}
          </button>
        </div>
      </dialog>}
    </aside>
  )
}
