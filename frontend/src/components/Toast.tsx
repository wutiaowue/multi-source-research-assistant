import type { ToastItems } from '../hooks/useToasts'
import { HistoryIcon } from './ConversationMenu'
import './Toast.css'

type Props = {
  items: ToastItems
  onDismiss: (key: string) => void
  onOpenConversation: (id: string) => void
}

export function Toast({ items, onDismiss, onOpenConversation }: Props) {
  return <>
    <div className="sr-only toast-polite" role="status" aria-live="polite" aria-atomic="false" aria-relevant="additions">
      {items.filter((item) => !item.urgent).map((item) => <div key={item.key}>{item.message}</div>)}
    </div>
    <div className="sr-only toast-assertive" role="alert" aria-atomic="false" aria-relevant="additions">
      {items.filter((item) => item.urgent).map((item) => <div key={item.key}>{item.message}</div>)}
    </div>
    {items.length > 0 && <ul className="toast-stack" aria-label="通知" role="list">
      {items.map(({ key, message, urgent, sessionId }) => <li key={key} className="toast-item" data-urgent={urgent || undefined}>
        <p>{message}</p>
        <div className="toast-actions">
          {sessionId && <button className="toast-open" type="button" onClick={() => {
            onDismiss(key)
            onOpenConversation(sessionId)
          }}>查看会话</button>}
          <button className="toast-close" type="button" aria-label={`关闭通知：${message}`} onClick={() => onDismiss(key)}>
            <HistoryIcon name="close" />
          </button>
        </div>
      </li>)}
    </ul>}
  </>
}
