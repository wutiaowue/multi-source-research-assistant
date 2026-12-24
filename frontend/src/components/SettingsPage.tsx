import { useLayoutEffect, useRef, type ComponentProps } from 'react'
import type { UsageTotals } from '../lib/usage'
import { styleVariable } from '../lib/style-names'
import { Settings } from './Settings'
import { UsageBadge } from './UsageBadge'
import './WorkbenchDialog.css'

export function SettingsPage({ goBack, showModels, usage, ...settings }: ComponentProps<typeof Settings> & {
  goBack: () => void
  showModels: boolean
  usage?: UsageTotals
}) {
  const title = useRef<HTMLHeadingElement>(null)

  useLayoutEffect(() => {
    if (showModels) {
      const models = document.getElementById('settings-models')
      models?.scrollIntoView({ block: 'start' })
      models?.focus({ preventScroll: true })
    } else title.current?.focus({ preventScroll: true })
  }, [showModels])

  const padding = 'clamp(12px, 2vw, 30px)'
  return <section className="settings-page" aria-labelledby="settings-title" tabIndex={-1}
    style={{ minWidth: 0, minHeight: 0, overflowY: 'auto', background: styleVariable('--paper') }}>
    <header className="settings-page-header" style={{
      position: 'sticky', top: 0, zIndex: 2, display: 'flex', alignItems: 'center',
      padding: `12px ${padding}`, background: styleVariable('--paper'), borderBottom: `1px solid ${styleVariable('--line')}`,
    }}>
      <h1 id="settings-title" ref={title} className="sr-only" tabIndex={-1}>工作台设置</h1>
      <button type="button" className="settings-back" aria-label="返回工作台" onClick={goBack}
        style={{ minHeight: 44, paddingInline: 6, color: styleVariable('--accent') }}>← 返回</button>
    </header>
    <div className="settings-page-body" style={{ maxWidth: 880, marginInline: 'auto', padding: `16px ${padding} 32px` }}>
      <UsageBadge usage={usage} />
      <Settings {...settings} />
    </div>
  </section>
}
