import Button from 'antd/es/button'
import { useState } from 'react'
import { active } from '../lib/history'
import type { History, HistoryStatus } from '../types'

type Props = {
  history: History
  historyStatus: HistoryStatus
  storageError: boolean
  submitting: boolean
  onSelect: (id: string | null) => void
}

export function Sidebar({ history, historyStatus, storageError, submitting, onSelect }: Props) {
  const [historyOpen, setHistoryOpen] = useState(false)

  function selectConversation(id: string | null) {
    onSelect(id)
    setHistoryOpen(false)
  }

  return (
    <aside className="history" aria-label="会话管理">
      <div className="history-actions">
        <Button className="new-chat" onClick={() => selectConversation(null)} disabled={submitting} block>
          <span className="plus" aria-hidden>＋</span> 新建会话
        </Button>
        <button type="button" className="history-toggle" aria-expanded={historyOpen} aria-controls="history-list"
          onClick={() => setHistoryOpen(!historyOpen)}>会话历史 <span aria-hidden>{historyOpen ? '−' : '＋'}</span></button>
      </div>
      <nav id="history-list" className={historyOpen ? 'history-list open' : 'history-list'} aria-label="会话历史">
        <h2>会话历史</h2>
        {historyStatus === 'loading' && <p className="muted" role="status">正在读取会话历史…</p>}
        {historyStatus === 'ready' && history.conversations.length === 0 && <p className="muted">暂无会话</p>}
        {history.conversations.map((item) => {
          const title = item.turns[0]?.question ?? '研究会话'
          return <button key={item.id} type="button" title={title} className="history-item"
            aria-current={item.id === history.selected ? 'true' : undefined} disabled={submitting}
            onClick={() => selectConversation(item.id)}>
            <span className="history-icon" aria-hidden>▤</span><span>{title}</span>
            {active(item.turns.at(-1)?.task) && <span className="busy-dot" aria-label="正在调研" />}
          </button>
        })}
        {storageError && <p className="notice" role="status">浏览器无法保存会话历史。</p>}
        {historyStatus === 'failed' && <p className="notice" role="status">无法读取服务端历史，请刷新重试。</p>}
      </nav>
    </aside>
  )
}
