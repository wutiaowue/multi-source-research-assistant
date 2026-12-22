import type { MouseEventHandler, Ref } from 'react'
import { demoMode } from '../lib/api'
import type { UsageTotals } from '../lib/usage'
import { HistoryIcon } from './ConversationMenu'
import { RobotAvatar } from './RobotAvatar'
import { ThemeToggle } from './ThemeToggle'
import { UsageBadge } from './UsageBadge'

type Props = {
  status: 'checking' | 'online' | 'offline'
  usage?: UsageTotals
  dark: boolean
  themeButton: Ref<HTMLButtonElement>
  toggleTheme: MouseEventHandler<HTMLButtonElement>
  onCommands: () => void
  onSettings: () => void
}

export function WorkbenchHeader({ status, usage, dark, toggleTheme, themeButton, onCommands, onSettings }: Props) {
  const commandShortcut = navigator.platform.startsWith('Mac') ? '⌘K' : 'Ctrl K'
  return (
    <header className="masthead">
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
      <UsageBadge usage={usage} />
      <button type="button" className="command-entry" aria-label="工作台设置" aria-haspopup="dialog" onClick={() => onSettings()}>
        <HistoryIcon name="settings" />
      </button>
      <ThemeToggle ref={themeButton} dark={dark} onClick={toggleTheme} />
    </header>
  )
}
