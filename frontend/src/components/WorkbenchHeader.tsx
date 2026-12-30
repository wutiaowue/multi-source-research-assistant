import type { Ref } from 'react'
import { demoMode } from '../lib/api'
import { HistoryIcon } from './ConversationMenu'
import { RobotAvatar } from './RobotAvatar'
import { ThemeToggle } from './ThemeToggle'

type Props = {
  status: 'checking' | 'online' | 'offline'
  themeButton: Ref<HTMLButtonElement>
  reportPreview?: { open: boolean; toggle: (open: boolean) => void }
  onCommands: () => void
}

export function WorkbenchHeader({ status, themeButton, reportPreview, onCommands }: Props) {
  const commandShortcut = navigator.platform.startsWith('Mac') ? '⌘K' : 'Ctrl K'
  return (
    <header className="masthead space-between">
      <div className="brand"><RobotAvatar /> 多源研报助手</div>
      <span className="connection">
        <span className={status === 'online' ? 'connected dot' : 'dot'} aria-hidden />
        <span className="connection-label">{demoMode ? '在线演示 · 样例数据' : status === 'online' ? '后端已连接' : '等待后端'}</span>
      </span>
      <button type="button" className="command-entry" aria-label={`命令面板 ${commandShortcut}`} aria-haspopup="dialog"
        aria-keyshortcuts="Control+K Meta+K" onClick={() => onCommands()}>
        <HistoryIcon name="search" />
        <kbd aria-hidden>{commandShortcut}</kbd>
      </button>
      {reportPreview && <button type="button" className="command-entry" aria-label="研报预览" title="研报预览"
        aria-expanded={reportPreview.open} aria-controls="report-preview" onClick={(event) => {
          event.currentTarget.focus({ preventScroll: true })
          reportPreview.toggle(!reportPreview.open)
        }}><HistoryIcon name="news" /><span>研报预览</span></button>}
      <ThemeToggle ref={themeButton} />
    </header>
  )
}
