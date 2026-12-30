import { memo, useLayoutEffect, useRef, type CSSProperties } from 'react'
import { active } from '../lib/history'
import { styleVariable } from '../lib/style-names'
import { turnLabel } from '../lib/turn-outline'
import type { Turn } from '../types'

export const OUTLINE_WIDTH = 168
export const OUTLINE_LEFT = 12

const line = styleVariable('--line')
const muted = styleVariable('--muted')
const buttonStyle: CSSProperties = {
  display: 'grid', gridTemplateColumns: '1.4em minmax(0, 1fr) auto', alignItems: 'center', gap: 6,
  width: '100%', minHeight: 32, padding: '5px 8px', borderRadius: 8,
  borderWidth: 1, borderStyle: 'solid', borderColor: 'transparent',
  fontSize: 12.5, lineHeight: 1.4, textAlign: 'left',
}
const selectedStyle: CSSProperties = {
  ...buttonStyle, background: styleVariable('--selected'), color: styleVariable('--accent'),
  fontWeight: 650, borderColor: line,
}

export const TurnOutline = memo(function TurnOutline({ turns, activeId, onJump }: {
  turns: Turn[]; activeId?: string; onJump: (taskId: string) => void
}) {
  const rail = useRef<HTMLElement>(null)
  const current = useRef<HTMLButtonElement>(null)

  useLayoutEffect(() => {
    const nav = rail.current
    const item = current.current
    if (!nav || !item || !nav.clientHeight) return
    const viewport = nav.getBoundingClientRect()
    const target = item.getBoundingClientRect()
    if (target.top < viewport.top) nav.scrollTop += target.top - viewport.top
    else if (target.bottom > viewport.bottom) nav.scrollTop += target.bottom - viewport.bottom
  }, [activeId])

  return <nav ref={rail} className="turn-outline" aria-label="会话轮次导航" style={{
    position: 'absolute', left: OUTLINE_LEFT, top: 16, zIndex: 2,
    width: OUTLINE_WIDTH, maxHeight: 'min(60%, 420px)', overflowY: 'auto', overscrollBehavior: 'contain',
    padding: 8, borderRadius: 12, boxShadow: '0 8px 24px #152d2020', color: muted,
  }}>
    <ol style={{ display: 'grid', gap: 2 }}>{turns.map((turn, index) => {
      const selected = turn.task.id === activeId
      return <li key={turn.task.id}>
        <button type="button" className="turn-outline-item" ref={selected ? current : undefined}
          aria-current={selected ? 'true' : undefined} title={turn.question}
          style={selected ? selectedStyle : buttonStyle} onClick={() => onJump(turn.task.id)}>
          <span className="turn-outline-index" aria-hidden style={{ color: muted, fontVariantNumeric: 'tabular-nums', fontSize: 11 }}>
            {index + 1}
          </span>
          <span className="turn-outline-label" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {turnLabel(turn.question)}
          </span>
          {active(turn.task) && <span className="busy-dot" role="img" aria-label="正在调研" style={{ width: 6, height: 6 }} />}
          {turn.task.state === 'failed' && <span className="turn-outline-dot" data-state="failed" role="img" aria-label="失败"
            style={{ width: 6, height: 6, borderRadius: '50%', background: styleVariable('--alert') }} />}
        </button>
      </li>
    })}</ol>
  </nav>
})
