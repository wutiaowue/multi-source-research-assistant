import { useId, useLayoutEffect, useRef } from 'react'
import { active } from '../lib/history'
import type { DraftFile, HistoricalAttachment, Turn } from '../types'
import { HistoryIcon } from './ConversationMenu'
import './WorkbenchDialog.css'

type Props = {
  turns: Turn[]
  selected: DraftFile[]
  onToggle: (file: HistoricalAttachment) => void
  onClose: () => void
}

export function AttachmentLibrary({ turns, selected, onToggle, onClose }: Props) {
  const title = useId()
  const dialog = useRef<HTMLDialogElement>(null)

  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  function close() {
    dialog.current?.close()
    onClose()
  }

  return <dialog ref={dialog} className="workbench-dialog paper-panel" aria-labelledby={title}
    onCancel={(event) => { event.preventDefault(); close() }}>
    <header className="space-between workbench-dialog-header">
      <h2 id={title}>复用会话附件</h2>
      <button type="button" className="workbench-close" aria-label="关闭附件列表" onClick={close}>
        <HistoryIcon name="close" />
      </button>
    </header>
    <ul className="attachment-library-list">
      {[...turns].reverse().filter((turn) => !active(turn.task)).flatMap((turn) =>
        turn.attachments.map((name) => {
          const sourceTaskId = turn.task.id
          const checked = selected.some((file) => 'sourceTaskId' in file && file.sourceTaskId === sourceTaskId && file.name === name)
          return <li key={`${sourceTaskId}:${name}`}>
            <label>
              <input type="checkbox" checked={checked} onChange={() => onToggle({ name, sourceTaskId })} />
              <span>{name}<small>{turn.question}</small></span>
            </label>
          </li>
        }),
      )}
    </ul>
  </dialog>
}
