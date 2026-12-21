import Dropdown from 'antd/es/dropdown'
import type { MenuProps } from 'antd/es/menu'
import { useRef, useState } from 'react'
import { exportConversation } from '../lib/export-conversation'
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
  add: 'M5 12h14M12 5v14',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4',
  archive: 'M3 4h18v5H3zM5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9m-10 4h6',
  restore: 'M3 8h12a6 6 0 0 1 0 12H9M8 3 3 8l5 5',
  delete: 'M3 6h18M9 6V3h6v3M5 6l1 14a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-14m-9 4v7m4-7v7',
  check: 'M4 12l5 5L20 6',
  back: 'M19 12H5m6-6-6 6 6 6',
  message: 'M21 14a4 4 0 0 1-4 4H9l-5 3v-4a4 4 0 0 1-1-3V8a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4zM8.5 11h7M12 7.5v7',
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

export function ConversationMenu({ item, groups, disabled, open, onOpen, onChange, onDialog }: Props) {
  const trigger = useRef<HTMLButtonElement>(null)
  const [page, setPage] = useState('')
  const compact = open && matchMedia('(max-width: 560px), (hover: none)').matches
  const running = item.turns.some((turn) => active(turn.task))
  const main: MenuProps['items'] = [
    { key: 'pin', label: item.pinned ? '取消置顶' : '置顶', icon: <HistoryIcon name={item.pinned ? 'unpin' : 'pin'} /> },
    { key: 'rename', label: '重命名', icon: <HistoryIcon name="edit" /> },
    { type: 'divider' },
    {
      key: 'groups', label: '分组', icon: <HistoryIcon name="folder" />, popupClassName: 'history-submenu',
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
      key: 'export', label: '导出', icon: <HistoryIcon name="export" />, popupClassName: 'history-submenu',
      children: [{ key: 'md', label: '会话 Markdown' }, { key: 'pdf', label: '打印 / 另存为 PDF' }],
    },
    { type: 'divider' },
    {
      key: 'archive', label: item.archived ? '取消归档' : '归档', disabled: running && !item.archived,
      icon: <HistoryIcon name={item.archived ? 'restore' : 'archive'} />,
    },
    { key: 'delete', label: '删除会话', danger: true, disabled: running, icon: <HistoryIcon name="delete" /> },
  ]
  // On touch screens, drill into the same popup instead of opening an off-screen cascade.
  const submenu = main.find((entry) => entry?.key === page)
  const items: MenuProps['items'] = !compact ? main : submenu && 'children' in submenu && submenu.children
    ? [{ key: 'back', label: '返回', icon: <HistoryIcon name="back" /> }, { type: 'divider' }, ...submenu.children]
    : main.map((entry) => entry && 'children' in entry && entry.type !== 'group' ? {
        key: entry.key, icon: entry.icon, label: <span className="menu-next">{entry.label}</span>,
      } : entry)

  function choose(key: string) {
    if (compact && (key === 'groups' || key === 'export' || key === 'back')) {
      setPage(key === 'back' ? '' : key)
      return
    }
    onOpen(false)
    if (key === 'pin') onChange({ pinned: !item.pinned })
    else if (key === 'archive') onChange({ archived: !item.archived })
    else if (key === 'ungroup') onChange({ group: null })
    else if (key.startsWith('move:')) onChange({ group: key.slice(5) })
    else if (key === 'md' || key === 'pdf') exportConversation(item, key)
    else if (key === 'rename' || key === 'group' || key === 'delete') onDialog(key)
  }

  return (
    <Dropdown trigger={['click']} placement="bottomLeft" autoFocus destroyOnHidden
      classNames={{ root: 'history-menu' }} transitionName=""
      open={open} onOpenChange={(next, info) => {
        if (info.source === 'menu') return
        if (next) setPage('')
        onOpen(next)
      }} disabled={disabled}
      menu={{
        items, onClick: ({ key }) => choose(key),
        onKeyDown: (event) => {
          if (event.key === 'Escape') requestAnimationFrame(() => trigger.current?.focus({ preventScroll: true }))
        },
      }}>
      <button ref={trigger} type="button" className="history-more" aria-haspopup="menu" aria-expanded={open}
        aria-label={`更多操作：${conversationTitle(item)}`} title="更多操作">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor" aria-hidden="true">
          <circle cx="4" cy="9" r="1.1" /><circle cx="9" cy="9" r="1.1" /><circle cx="14" cy="9" r="1.1" />
        </svg>
      </button>
    </Dropdown>
  )
}
