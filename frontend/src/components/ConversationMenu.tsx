import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { active, conversationTitle } from '../lib/history'
import type { Conversation, ConversationSettings } from '../types'

const paths = {
  search: 'M21 21l-5-5M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0z',
  close: 'M6 6l12 12M18 6 6 18',
  news: 'M5 4h13a2 2 0 0 1 2 2v13a1 1 0 0 1-1 1H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM7 8h9M7 12h9M7 16h5',
  pin: 'M16 3l5 5-3 1-4 5v4l-8-8h4l5-4zM10 14l-7 7',
  unpin: 'M3 3l18 18M10 14l-7 7M13 8l3-5 5 5-5 3M7 10H5l9 9v-2',
  edit: 'M4 16L16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4M12 21h9',
  folder: 'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  folderAdd: 'M20 10V9a2 2 0 0 0-2-2h-6l-2-3H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h7m5-7v8m-4-4h8',
  sort: 'M8 19V5m-4 4 4-4 4 4m4-4v14m-4-4 4 4 4-4',
  add: 'M5 12h14M12 5v14',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4',
  archive: 'M3 4h18v5H3zM5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9m-10 4h6',
  restore: 'M3 8h12a6 6 0 0 1 0 12H9M8 3 3 8l5 5',
  delete: 'M3 6h18M9 6V3h6v3M5 6l1 14a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-14m-9 4v7m4-7v7',
  check: 'M4 12l5 5L20 6',
  back: 'M19 12H5m6-6-6 6 6 6',
  panelRightOpen: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM15 4v16M11 9l-3 3 3 3',
  panelRightClose: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM15 4v16M8 9l3 3-3 3',
  message: 'M21 14a4 4 0 0 1-4 4H9l-5 3v-4a4 4 0 0 1-1-3V8a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4zM8.5 11h7M12 7.5v7',
  theme: 'M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5Z',
  queue: 'M9 6h11M9 12h11M9 18h11M4 6h.1M4 12h.1M4 18h.1',
  chevron: 'm9 6 6 6-6 6',
  sources: 'M5 12h3l2-5 4 10 2-5h3M3 4h18v16H3z',
  settings: 'M10 3h4l.6 2.5 2 .9 2.3-1.2 2 3.5-1.8 1.9v2.8l1.8 1.9-2 3.5-2.3-1.2-2 .9L14 21h-4l-.6-2.5-2-.9-2.3 1.2-2-3.5 1.8-1.9v-2.8L3.1 8.7l2-3.5 2.3 1.2 2-.9L10 3zM15 12a3 3 0 1 0-6 0 3 3 0 0 0 6 0z',
  help: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM9 9a3 3 0 0 1 6 0c0 2-3 2.5-3 4m0 3h.01',
}

export function HistoryIcon({ name }: { name: keyof typeof paths }) {
  return <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true"><path d={paths[name]} /></svg>
}

export type DialogAction = 'rename' | 'group' | 'delete'

type Props = {
  item: Conversation
  groups: string[]
  disabled: boolean
  open: boolean
  onOpen: (open: boolean) => void
  onChange: (changes: ConversationSettings) => void
  onDialog: (action: DialogAction) => void
}

type Entry = { key: string; label: ReactNode; icon?: ReactNode; disabled?: boolean; children?: Entry[] }
type Flyout = { key: string; anchor: HTMLButtonElement; pinned: boolean }
const hoverQuery = '(hover: hover) and (pointer: fine)'

function menuItems(menu?: Element | null) {
  return [...(menu?.querySelectorAll<HTMLButtonElement>(':scope > [role="menuitem"]:not(:disabled)') ?? [])]
}

export function ConversationMenu({ item, groups, disabled, open, onOpen, onChange, onDialog }: Props) {
  const trigger = useRef<HTMLButtonElement>(null)
  const popup = useRef<HTMLDivElement>(null)
  const primary = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const intent = useRef<number>(undefined)
  const menuId = useId()
  const [page, setPage] = useState('')
  const [canHover, setCanHover] = useState(false)
  const [flyout, setFlyout] = useState<Flyout>()
  const [exportError, setExportError] = useState(false)
  const running = item.turns.some((turn) => active(turn.task))
  const main: (Entry | null)[] = [
    { key: 'pin', label: item.pinned ? '取消置顶' : '置顶', icon: <HistoryIcon name={item.pinned ? 'unpin' : 'pin'} /> },
    { key: 'rename', label: '重命名', icon: <HistoryIcon name="edit" /> },
    null,
    {
      key: 'groups', label: '分组', icon: <HistoryIcon name="folder" />,
      children: [
        { key: 'group', label: '新建分组', icon: <HistoryIcon name="add" /> },
        ...(item.group ? [{ key: 'ungroup', label: '移出分组', icon: <HistoryIcon name="restore" /> }] : []),
        ...(open ? groups : []).map((name) => ({
          key: 'move:' + name, label: <span className="group-name" title={name}>{name}</span>,
          icon: <HistoryIcon name={name === item.group ? 'check' : 'folder'} />, disabled: name === item.group,
        })),
      ],
    },
    {
      key: 'export', label: '导出', icon: <HistoryIcon name="export" />,
      children: [{ key: 'md', label: '会话 Markdown' }, { key: 'pdf', label: '打印 / 另存为 PDF' }],
    },
    null,
    {
      key: 'archive', label: item.archived ? '取消归档' : '归档', disabled: running && !item.archived,
      icon: <HistoryIcon name={item.archived ? 'restore' : 'archive'} />,
    },
    { key: 'delete', label: '删除会话', disabled: running, icon: <HistoryIcon name="delete" /> },
  ]
  const subpage = main.find((entry) => entry?.key === page)?.children
  const items: (Entry | null)[] = subpage
    ? [{ key: 'back', label: '返回', icon: <HistoryIcon name="back" /> }, null, ...subpage] : main

  useLayoutEffect(() => {
    if (!open) return
    const media = window.matchMedia(hoverQuery)
    setCanHover(media.matches)
    function update() {
      window.clearTimeout(intent.current)
      if (panel.current?.contains(document.activeElement)) menuItems(primary.current)[0]?.focus({ preventScroll: true })
      setCanHover(media.matches)
      setFlyout(undefined)
      setPage('')
    }
    media.addEventListener('change', update)
    return () => {
      media.removeEventListener('change', update)
      window.clearTimeout(intent.current)
    }
  }, [open])

  useLayoutEffect(() => {
    if (!open || !popup.current || !trigger.current) return
    const element = popup.current
    const button = trigger.current
    const list = button.closest('.history-list')

    function position() {
      const rect = button.getBoundingClientRect()
      const viewport = list?.getBoundingClientRect()
      if (viewport && (rect.bottom <= viewport.top || rect.top >= viewport.bottom)) {
        element.hidePopover()
        return
      }
      const left = Math.min(rect.left, innerWidth - element.offsetWidth - 8)
      const top = rect.bottom + element.offsetHeight <= innerHeight - 8
        ? rect.bottom : rect.top - element.offsetHeight
      element.style.left = `${Math.max(8, left)}px`
      element.style.top = `${Math.max(8, top)}px`

      const layer = panel.current
      if (!flyout || !layer || !primary.current) return
      const anchor = flyout.anchor.getBoundingClientRect()
      const area = primary.current.getBoundingClientRect()
      if (anchor.bottom <= Math.max(8, area.top) || anchor.top >= Math.min(innerHeight - 8, area.bottom)) {
        window.clearTimeout(intent.current)
        if (layer.contains(document.activeElement)) menuItems(primary.current)[0]?.focus({ preventScroll: true })
        setFlyout(undefined)
        return
      }
      const right = anchor.right + 4
      const flip = right + layer.offsetWidth > innerWidth - 8
      const x = flip ? anchor.left - layer.offsetWidth - 4 : right
      layer.dataset.side = flip ? 'left' : 'right'
      layer.style.left = `${Math.max(8, Math.min(x, innerWidth - layer.offsetWidth - 8))}px`
      layer.style.top = `${Math.max(8, Math.min(anchor.top, innerHeight - layer.offsetHeight - 8))}px`
    }

    if (!element.matches(':popover-open')) element.showPopover()
    position()
    window.addEventListener('resize', position)
    document.addEventListener('scroll', position, true)
    return () => {
      window.removeEventListener('resize', position)
      document.removeEventListener('scroll', position, true)
    }
  }, [open, page, flyout])

  useLayoutEffect(() => {
    if (open) menuItems(primary.current)[0]?.focus({ preventScroll: true })
  }, [open, page])

  useLayoutEffect(() => {
    if (flyout?.pinned) menuItems(panel.current?.firstElementChild)[0]?.focus({ preventScroll: true })
  }, [flyout])

  function enterParent(key: string, anchor: HTMLButtonElement) {
    window.clearTimeout(intent.current)
    if (flyout?.key === key || panel.current?.contains(document.activeElement)) return
    intent.current = window.setTimeout(() => {
      if (!panel.current?.contains(document.activeElement)) setFlyout({ key, anchor, pinned: false })
    }, 150)
  }

  function leaveSubmenu() {
    window.clearTimeout(intent.current)
    if (flyout && !flyout.pinned) intent.current = window.setTimeout(() => setFlyout(undefined), 250)
  }

  function openForSelection(key: string, anchor: HTMLButtonElement) {
    window.clearTimeout(intent.current)
    setFlyout({ key, anchor, pinned: true })
  }

  function close() {
    window.clearTimeout(intent.current)
    popup.current?.hidePopover()
    trigger.current?.focus({ preventScroll: true })
    onOpen(false)
  }

  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    if (!(event.target instanceof HTMLButtonElement)) return
    const parent = event.target.dataset.submenu
    const layer = event.target.closest('[role="menu"]')
    if (event.key === 'Escape' || (event.key === 'ArrowLeft' && flyout && layer !== primary.current)) {
      event.preventDefault()
      if (flyout) {
        window.clearTimeout(intent.current)
        flyout.anchor.focus({ preventScroll: true })
        setFlyout(undefined)
      } else close()
    } else if (event.key === 'ArrowRight' && parent) {
      event.preventDefault()
      openForSelection(parent, event.target)
    } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault()
      const buttons = menuItems(layer)
      const current = buttons.indexOf(event.target)
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1
        : (current + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length
      buttons[next]?.focus()
    }
  }

  function choose(key: string) {
    if (key === 'groups' || key === 'export' || key === 'back') {
      setPage(key === 'back' ? '' : key)
      return
    }
    close()
    if (key === 'pin') onChange({ pinned: !item.pinned })
    else if (key === 'archive') onChange({ archived: !item.archived })
    else if (key === 'ungroup') onChange({ group: null })
    else if (key.startsWith('move:')) onChange({ group: key.slice(5) })
    else if (key === 'md' || key === 'pdf') {
      void import('../lib/export-conversation').then(({ exportConversation }) => exportConversation(item, key))
        .catch(() => setExportError(true))
    }
    else if (key === 'rename' || key === 'group' || key === 'delete') onDialog(key)
  }

  function renderEntries(entries: (Entry | null)[]) {
    return entries.map((entry, index) => entry ? <button type="button" key={entry.key} role="menuitem" tabIndex={-1}
      disabled={entry.disabled} className={entry.key === 'delete' ? 'danger' : undefined}
      data-submenu={entry.children ? entry.key : undefined}
      aria-haspopup={entry.children ? 'menu' : undefined}
      aria-expanded={entry.children ? flyout?.key === entry.key : undefined}
      aria-controls={entry.children ? `${menuId}-${entry.key}` : undefined}
      onPointerEnter={canHover && entry.children ? (event) => {
        if (event.pointerType !== 'touch') enterParent(entry.key, event.currentTarget)
      } : undefined}
      onPointerLeave={canHover && entry.children ? (event) => {
        if (event.pointerType !== 'touch') leaveSubmenu()
      } : undefined}
      onClick={(event) => {
        if (entry.children && (canHover || event.detail === 0)) openForSelection(entry.key, event.currentTarget)
        else choose(entry.key)
      }}>
      {entry.icon}<span>{entry.label}</span>
      {entry.children && <span className="menu-next" aria-hidden="true"><HistoryIcon name="chevron" /></span>}
    </button> : <hr key={`separator-${index}`} role="separator" />)
  }

  return (
    <>
      <button ref={trigger} type="button" className="history-more" aria-haspopup="menu" aria-expanded={open}
        aria-controls={open ? menuId : undefined} disabled={disabled} onClick={() => {
          if (open) close()
          else { setPage(''); setFlyout(undefined); setExportError(false); onOpen(true) }
        }}
        aria-label={`更多操作：${conversationTitle(item)}`} title="更多操作">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor" aria-hidden="true">
          <circle cx="4" cy="9" r="1.1" /><circle cx="9" cy="9" r="1.1" /><circle cx="14" cy="9" r="1.1" />
        </svg>
      </button>
      {open && <div ref={popup} popover="auto" className="history-menu"
        onKeyDown={navigate} onToggle={(event) => {
          if (!event.currentTarget.matches(':popover-open')) onOpen(false)
        }}>
        <div ref={primary} id={menuId} className="history-menu-list paper-panel floating-panel" role="menu" aria-label="会话操作">
          {renderEntries(items)}
        </div>
        {main.map((entry) => entry?.children && <div key={entry.key} className="history-submenu"
          ref={flyout?.key === entry.key ? panel : undefined} hidden={flyout?.key !== entry.key}
          onPointerEnter={() => window.clearTimeout(intent.current)} onPointerLeave={leaveSubmenu}>
          <div id={`${menuId}-${entry.key}`} className="history-menu-list paper-panel floating-panel" role="menu" aria-label={`${entry.label}子菜单`}>
            {flyout?.key === entry.key && renderEntries(entry.children)}
          </div>
        </div>)}
      </div>}
      {exportError && <span className="sr-only" role="alert">无法导出会话，请重试。</span>}
    </>
  )
}
