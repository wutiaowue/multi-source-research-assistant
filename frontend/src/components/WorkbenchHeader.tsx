import type { MouseEventHandler, Ref } from 'react'
import { demoMode } from '../lib/api'
import { HistoryIcon } from './ConversationMenu'
import { RobotAvatar } from './RobotAvatar'
import { ThemeToggle } from './ThemeToggle'

type Props = {
  status: 'checking' | 'online' | 'offline'
  dark: boolean
  themeButton: Ref<HTMLButtonElement>
  toggleTheme: MouseEventHandler<HTMLButtonElement>
  onCommands: () => void
}

export function WorkbenchHeader({ status, dark, toggleTheme, themeButton, onCommands }: Props) {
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
      <ThemeToggle ref={themeButton} dark={dark} onClick={toggleTheme} />
    </header>
  )
}
