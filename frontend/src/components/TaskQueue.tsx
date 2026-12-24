import { useId, useLayoutEffect, useRef, useState } from 'react'
import { statusText } from '../lib/history'
import type { ActiveTask } from '../types'
import { HistoryIcon } from './ConversationMenu'
import './WorkbenchDialog.css'

type Props = {
  tasks?: ActiveTask[]
  failed: boolean
  onClose: () => void
  onSelect: (id: string, signal: AbortSignal) => Promise<boolean>
  onCancelTask: (id: string) => Promise<void>
}

export function TaskQueue({ tasks, failed, onClose, onSelect, onCancelTask }: Props) {
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const navigation = useRef<AbortController>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  const [opening, setOpening] = useState(false)
  const [cancelling, setCancelling] = useState<string>()
  const [error, setError] = useState('')

  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => {
      navigation.current?.abort()
      element?.close()
    }
  }, [])

  function close() {
    navigation.current?.abort()
    dialog.current?.close()
    onClose()
  }

  async function cancelEntry(taskId: string) {
    setError('')
    setCancelling(taskId)
    closeButton.current?.focus()
    try {
      await onCancelTask(taskId)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消任务失败，请重试')
    } finally {
      setCancelling(undefined)
    }
  }

  async function openSession(sessionId: string) {
    const controller = new AbortController()
    navigation.current = controller
    setError('')
    setOpening(true)
    try {
      if (await onSelect(sessionId, controller.signal)) {
        if (!controller.signal.aborted) close()
        return
      }
      if (!controller.signal.aborted) setError('该会话已不可用')
    } catch {
      if (!controller.signal.aborted) setError('无法打开会话，请重试')
    } finally {
      if (!controller.signal.aborted) setOpening(false)
    }
  }

  return <dialog ref={dialog} className="workbench-dialog paper-panel" aria-labelledby={id}
    onCancel={(event) => { event.preventDefault(); close() }}>
    <header className="space-between workbench-dialog-header">
      <h2 id={id}>进行中任务</h2>
      <button ref={closeButton} type="button" className="workbench-close" aria-label="关闭任务队列" onClick={close}><HistoryIcon name="close" /></button>
    </header>
    {failed && <p className="workbench-message" role="status">暂时无法更新任务队列</p>}
    {!failed && !tasks && <p className="workbench-message" role="status">正在加载任务…</p>}
    {!failed && tasks?.length === 0 && <p className="workbench-message" role="status">当前没有进行中的任务</p>}
    {!!tasks?.length && <ul className="task-queue">
      {tasks.map((task) => {
        const characters = Array.from(task.question)
        const title = characters.slice(0, 20).join('') + (characters.length > 20 ? '…' : '')
        return <li key={task.id}>
          <button type="button" className="task-queue-session" disabled={opening || !!cancelling} onClick={() => void openSession(task.session_id)} title={task.question}>
            <span className="task-queue-status" data-state={task.state}>{statusText[task.state]}</span>
            <span>{title}</span>
            <HistoryIcon name="chevron" />
          </button>
          <button type="button" className="task-queue-cancel" disabled={opening || !!cancelling}
            aria-label={`取消任务：${title}`} onClick={() => void cancelEntry(task.id)}>
            {cancelling === task.id ? '取消中…' : '取消'}
          </button>
        </li>
      })}
    </ul>}
    {error && <p className="workbench-message" role="alert">{error}</p>}
  </dialog>
}
