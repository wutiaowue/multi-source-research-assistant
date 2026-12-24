import { useId, useLayoutEffect, useRef, useState } from 'react'
import { conversationTitle } from '../lib/history'
import type { Conversation, ConversationSettings } from '../types'
import type { DialogAction } from './ConversationMenu'

const titles = { rename: '重命名会话', group: '新建分组', delete: '删除会话' }

export type HistoryDialogTarget = { item: Conversation; action: DialogAction } | { item?: undefined; action: 'group' }

type Props = {
  submitting: boolean
  error: string
  onDismiss: () => void
  onConfirm: (changes: ConversationSettings | null) => void
} & HistoryDialogTarget

export function HistoryDialog({ item, action, submitting, error, onDismiss, onConfirm }: Props) {
  const [value, setValue] = useState(() => action === 'rename' ? conversationTitle(item).replace(/\s+/g, ' ').slice(0, 80) : '')
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const deleting = action === 'delete'
  const grouping = action === 'group'
  const canConfirm = !submitting && (deleting || !!value.trim())

  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  function confirm() {
    if (canConfirm) onConfirm(deleting ? null : grouping ? { group: value.trim() } : { title: value.trim() })
  }

  return <dialog ref={dialog} className="history-dialog paper-panel" aria-labelledby={titleId}
    onCancel={(event) => { event.preventDefault(); if (!submitting) onDismiss() }}>
    <h2 id={titleId}>{titles[action]}</h2>
    {deleting ? <p className="history-warning">
      确认永久删除「{conversationTitle(item)}」的全部 {item.turns.length} 轮对话？此操作无法撤销。
      {item.fromServer && '磁盘中的报告和附件将保留。'}
    </p> : (
      <input className="history-input" autoFocus aria-label={grouping ? '分组名称' : '会话名称'}
        placeholder={grouping ? '输入分组名称' : '输入会话名称'}
        maxLength={grouping ? 40 : 80} value={value} disabled={submitting}
        onChange={(e) => setValue(e.target.value)} onFocus={(e) => e.target.select()}
        onKeyDown={(event) => {
          if (event.key !== 'Enter' || event.nativeEvent.isComposing || event.keyCode === 229) return
          event.preventDefault()
          confirm()
        }} />
    )}
    {error && <p className="notice" role="alert">{error}</p>}
    <div className="history-dialog-actions">
      <button type="button" onClick={onDismiss} disabled={submitting} autoFocus={deleting}>取消</button>
      {deleting && !item.archived && <button type="button" disabled={submitting}
        onClick={() => onConfirm({ archived: true })}>改为归档</button>}
      <button type="button" onClick={confirm} disabled={!canConfirm} className={deleting ? 'danger' : 'primary'}>
        {deleting ? '确认删除' : grouping ? item ? '创建并移入' : '创建分组' : '保存'}
      </button>
    </div>
  </dialog>
}
