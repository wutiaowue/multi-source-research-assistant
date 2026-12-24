import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type KeyboardEvent } from 'react'
import type { SettingsSection } from '../lib/route'
import { searchSettings, SETTINGS_SECTIONS, type SettingsSearchResult } from '../lib/settings-sections'
import { HistoryIcon } from './ConversationMenu'
import { Settings } from './Settings'
import './WorkbenchDialog.css'
import './SettingsPage.css'

const sectionName = (id: SettingsSection) => SETTINGS_SECTIONS.find((section) => section.id === id)!.label
const tabId = (id: SettingsSection) => 'settings-tab-' + id
const panelId = (id: SettingsSection) => 'settings-panel-' + id
const searchId = 'settings-search-results'
const optionId = (index: number) => searchId + '-' + index
const blockedShortcut = 'dialog[open], :popover-open, .settings-content [aria-expanded="true"]'

export function SettingsPage({ goBack, onSectionChange, section, ...settings }: ComponentProps<typeof Settings> & {
  goBack: () => void
  onSectionChange: (section: SettingsSection) => void
}) {
  const title = useRef<HTMLHeadingElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const [query, setQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [target, setTarget] = useState<SettingsSearchResult>()
  const [announcement, setAnnouncement] = useState('')
  const matches = searchOpen ? searchSettings(query).slice(0, 8) : []
  const noMatches = searchOpen && query.trim() && !matches.length

  useLayoutEffect(() => { title.current?.focus({ preventScroll: true }) }, [])

  useLayoutEffect(() => {
    if (content.current) content.current.scrollTop = 0
  }, [section])

  useLayoutEffect(() => {
    if (!target || target.section !== section) return
    const anchor = document.getElementById('setting-' + target.item.id) ?? document.getElementById(panelId(section))
    anchor?.scrollIntoView({ block: 'nearest' })
    anchor?.focus({ preventScroll: true })
    setTarget(undefined)
  }, [section, target])

  useEffect(() => {
    function onShortcut(event: globalThis.KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
        document.querySelector(blockedShortcut)) return
      if (event.key === 'Escape') {
        event.preventDefault()
        if (query) {
          setQuery('')
          setSearchOpen(false)
          setAnnouncement('')
        } else goBack()
      } else if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !document.activeElement?.closest('input, textarea, select, [contenteditable]')) {
        event.preventDefault()
        search.current?.focus()
      }
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [goBack, query])

  function choose(result: SettingsSearchResult) {
    onSectionChange(result.section)
    setTarget(result)
    setSearchOpen(false)
    setAnnouncement(`已跳到：${sectionName(result.section)} · ${result.item.title}`)
  }

  function searchKey(event: KeyboardEvent<HTMLInputElement>) {
    const result = matches[active]
    if (event.nativeEvent.isComposing || event.keyCode === 229 || !result) return
    if (event.key === 'Enter') {
      event.preventDefault()
      choose(result)
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const offset = event.key === 'ArrowDown' ? 1 : -1
      const next = (active + matches.length + offset) % matches.length
      setActive(next)
      document.getElementById(optionId(next))?.scrollIntoView({ block: 'nearest' })
    }
  }

  function tabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = SETTINGS_SECTIONS.length - 1
    let next: number
    switch (event.key) {
      case 'Home': next = 0; break
      case 'End': next = last; break
      case 'ArrowUp':
      case 'ArrowLeft': next = index === 0 ? last : index - 1; break
      case 'ArrowDown':
      case 'ArrowRight': next = index === last ? 0 : index + 1; break
      default: return
    }
    event.preventDefault()
    const id = SETTINGS_SECTIONS[next]!.id
    onSectionChange(id)
    document.getElementById(tabId(id))?.focus()
  }

  return <section className="settings-page" aria-labelledby="settings-title" tabIndex={-1}>
    <div className="settings-shell">
      <nav className="settings-nav" aria-label="工作台设置导航">
        <h1 id="settings-title" ref={title} tabIndex={-1}>工作台设置</h1>
        <div className="settings-search">
          <div className="command-input">
            <HistoryIcon name="search" />
            <input ref={search} type="search" role="combobox" aria-label="搜索设置项" placeholder="搜索设置项"
              aria-autocomplete="list" aria-expanded={!!matches.length} aria-controls={matches.length ? searchId : undefined}
              aria-activedescendant={matches.length ? optionId(active) : undefined} value={query}
              onChange={(event) => { setQuery(event.target.value); setActive(0); setSearchOpen(true); setAnnouncement('') }}
              onFocus={() => { setSearchOpen(true); setActive(0) }} onBlur={() => setSearchOpen(false)} onKeyDown={searchKey} />
          </div>
          {!!matches.length && <ul id={searchId} className="command-options settings-results" role="listbox" aria-label="设置搜索结果">
            {matches.map((result, index) => <li key={result.item.id} role="presentation">
              <button type="button" id={optionId(index)} role="option" aria-selected={index === active}
                tabIndex={-1} onPointerDown={(event) => event.preventDefault()} onClick={() => choose(result)}>
                {result.item.title} <small>{sectionName(result.section)}</small>
              </button>
            </li>)}
          </ul>}
          {noMatches && <p className="settings-note" role="status">未找到匹配的设置项</p>}
          <span className="sr-only" aria-live="polite">
            {matches.length ? `找到 ${matches.length} 个设置项` : announcement}
          </span>
        </div>
        <div className="settings-tabs" role="tablist" aria-label="设置分区">
          {SETTINGS_SECTIONS.map(({ id, group, label }, index) => <Fragment key={id}>
            {SETTINGS_SECTIONS[index - 1]?.group !== group && <p className="settings-nav-group" aria-hidden="true">{group}</p>}
            <button type="button" role="tab" id={tabId(id)} aria-selected={id === section} aria-controls={panelId(id)}
              tabIndex={id === section ? 0 : -1} onClick={() => onSectionChange(id)} onKeyDown={(event) => tabKey(event, index)}>
              {label}
            </button>
          </Fragment>)}
        </div>
      </nav>
      <div ref={content} className="settings-content">
        <header className="workbench-dialog-header settings-page-header">
          <span>{sectionName(section)}</span>
          <button type="button" className="workbench-close" aria-label="关闭设置，返回工作台" title="返回工作台" onClick={goBack}>
            <HistoryIcon name="close" />
          </button>
        </header>
        <div id={panelId(section)} role="tabpanel" aria-labelledby={tabId(section)} tabIndex={0} className="settings-panel">
          <Settings {...settings} section={section} />
        </div>
      </div>
    </div>
  </section>
}
