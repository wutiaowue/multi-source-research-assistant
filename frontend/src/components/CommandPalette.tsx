import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { exportConversation } from '../lib/export-conversation'
import { conversationTitle } from '../lib/history'
import { researchTemplates } from '../lib/research-templates'
import type { ReplyStyle } from '../lib/reply-styles'
import { isHelpShortcut, shortcuts } from '../lib/shortcuts'
import type { Configuration } from '../lib/source-health'
import type { UsageTotals } from '../lib/usage'
import type { Conversation } from '../types'
import { HistoryIcon } from './ConversationMenu'
import { useHistorySearch } from './HistorySearch'
import { Settings } from './Settings'
import { UsageBadge } from './UsageBadge'
import type { ModelSettingsProps } from './ModelSettings'
import './WorkbenchDialog.css'

export type PaletteView = 'commands' | 'templates' | 'settings' | 'help'

type Props = {
  conversations: Conversation[]
  current?: Conversation
  busy: boolean
  dark: boolean
  initialView: PaletteView
  configuration?: Configuration
  usage?: UsageTotals
  replyStyle: ReplyStyle
  onReplyStyleChange: (style: ReplyStyle) => void
  modelSettings: ModelSettingsProps
  canApplyTemplate: boolean
  onClose: () => void
  onSelect: (id: string | null) => void
  onDaily: () => void
  onTheme: () => void
  onApplyTemplate: (question: string) => boolean
}

type Option = {
  id: string
  label: string
  icon: Parameters<typeof HistoryIcon>[0]['name']
  run: () => void
  terms?: string
  detail?: string
  keepOpen?: boolean
}

export function CommandPalette({
  conversations, current, busy, dark, initialView, configuration, usage, replyStyle, onReplyStyleChange, modelSettings,
  canApplyTemplate, onClose, onSelect, onDaily, onTheme, onApplyTemplate,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const id = useId()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const [view, setView] = useState(initialView)
  const templatesOnly = view === 'templates'
  const term = query.trim().toLowerCase()
  const historyMatches = useHistorySearch(conversations, busy || view !== 'commands' ? '' : term)
  const title = { commands: '命令面板', templates: '研究模板', settings: '工作台设置', help: '快捷键帮助' }[view]

  function showView(next: PaletteView) {
    setView(next)
    setQuery('')
    setActive(0)
  }

  const commands: Option[] = [
    ...(!busy ? [{ id: 'new', label: '新建会话', icon: 'add' as const, run: () => onSelect(null) }] : []),
    { id: 'daily', label: '打开 AI 日报', icon: 'news', terms: 'daily', run: onDaily },
    { id: 'theme', label: dark ? '切换到浅色模式' : '切换到深色模式', icon: 'theme', terms: '主题 日间 夜间', run: onTheme },
    { id: 'settings', label: '工作台设置', icon: 'settings', terms: '配置 settings', keepOpen: true, run: () => showView('settings') },
    { id: 'help', label: '快捷键帮助', icon: 'help', terms: '? 键盘 help', keepOpen: true, run: () => showView('help') },
    ...(canApplyTemplate ? [{ id: 'templates', label: '研究模板', icon: 'news' as const, keepOpen: true, run: () => showView('templates') }] : []),
    ...(current ? [
      { id: 'markdown', label: '导出当前会话为 Markdown', icon: 'export' as const, run: () => exportConversation(current, 'md') },
      { id: 'pdf', label: '打印当前会话或另存为 PDF', icon: 'export' as const, run: () => exportConversation(current, 'pdf') },
    ] : []),
  ]
  const templates: Option[] = canApplyTemplate ? researchTemplates.map((template) => ({
    id: 'template-' + template.id,
    label: template.title,
    icon: 'news',
    terms: templatesOnly ? `${template.question} ${template.source} ${template.attachmentsHint ?? ''}` : '模板',
    detail: `建议来源：${template.source}${template.attachmentsHint ? ' · ' + template.attachmentsHint : ''}`,
    keepOpen: true,
    run: () => { if (onApplyTemplate(template.question)) close() },
  })) : []
  const matchingConversations = busy ? [] : term
    ? historyMatches
    : conversations.slice(0, 5).map((item) => ({ item, excerpt: '' }))
  const entries = templatesOnly ? templates : term ? [...commands, ...templates] : commands
  const options = entries.filter((entry) => `${entry.label} ${entry.terms ?? ''}`.toLowerCase().includes(term))
  if (view === 'commands') {
    options.push(...matchingConversations.map(({ item, excerpt }): Option => ({
      id: 'conversation-' + item.id, label: conversationTitle(item), icon: 'message',
      detail: excerpt || (item.archived ? '已归档' : item.group ?? undefined),
      run: () => onSelect(item.id),
    })))
  }
  const index = Math.min(active, options.length - 1)

  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  useLayoutEffect(() => {
    (input.current ?? heading.current)?.focus()
  }, [view])

  useEffect(() => {
    list.current?.children[index]?.scrollIntoView({ block: 'nearest' })
  }, [index])

  function close() {
    dialog.current?.close()
    onClose()
  }

  function choose(option?: Option) {
    if (!option) return
    if (!option.keepOpen) close()
    option.run()
  }

  return <dialog ref={dialog} className={`workbench-dialog command-palette${view === 'settings' ? ' settings-drawer' : ''}`}
    aria-labelledby={id + '-title'}
    onKeyDown={(event) => {
      if (!isHelpShortcut(event.nativeEvent)) return
      event.preventDefault()
      showView('help')
    }}
    onCancel={(event) => { event.preventDefault(); close() }}>
    <header className="workbench-dialog-header">
      <h2 ref={heading} tabIndex={-1} id={id + '-title'}>{title}</h2>
      {view !== 'commands' && <button type="button" className="command-back" onClick={() => showView('commands')}>
        <HistoryIcon name="back" /> 返回命令
      </button>}
      <button type="button" className="workbench-close" aria-label={`关闭${title}`} onClick={close}><HistoryIcon name="close" /></button>
    </header>
    {view === 'settings' && <>
      <UsageBadge usage={usage} />
      <Settings configuration={configuration} replyStyle={replyStyle} onReplyStyleChange={onReplyStyleChange}
        modelSettings={modelSettings} />
    </>}
    {view === 'help' && <dl className="shortcut-list">
      {shortcuts.map(([keys, action]) => <div key={keys}>
        <dt><kbd>{keys}</kbd></dt><dd>{action}</dd>
      </div>)}
    </dl>}
    {(view === 'commands' || templatesOnly) && <>
    <div className="command-input">
      <HistoryIcon name="search" />
      <input ref={input} role="combobox" aria-label={templatesOnly ? '查找研究模板' : '查找命令或会话'} aria-autocomplete="list"
        aria-controls={id + '-options'} aria-expanded="true"
        aria-activedescendant={index >= 0 ? id + '-option-' + index : undefined}
        value={query} placeholder={templatesOnly ? '查找研究模板' : '查找命令或会话'}
        onChange={(event) => { setQuery(event.target.value); setActive(0) }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return
          if (event.key === 'Enter') {
            event.preventDefault()
            choose(options[index])
          } else if (options.length && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
            event.preventDefault()
            setActive((index + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length)
          }
        }} />
    </div>
    <ul ref={list} role="listbox" aria-label={templatesOnly ? title : '命令与会话'} id={id + '-options'} className="command-options">
      {options.map((option, i) => <li key={option.id} id={id + '-option-' + i} role="option"
        aria-selected={index === i} onPointerDown={(event) => event.preventDefault()}
        onClick={() => choose(option)}>
        <HistoryIcon name={option.icon} />
        <span>{option.label}{option.detail && <small>{option.detail}</small>}</span>
      </li>)}
    </ul>
    {!options.length && <p className="workbench-message" role="status">
      {templatesOnly ? canApplyTemplate ? '未找到匹配的研究模板' : '请在输入框可用时使用研究模板' : '未找到匹配的命令或会话'}
    </p>}
    </>}
  </dialog>
}
