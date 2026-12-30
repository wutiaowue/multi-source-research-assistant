import { memo, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import { active } from '../lib/history'
import { styleVariable } from '../lib/style-names'
import { turnLabel } from '../lib/turn-outline'
import type { Turn } from '../types'

const OUTLINE_WIDTH = 44
const OUTLINE_LEFT = 14
export const OUTLINE_MIN_THREAD_WIDTH = 880 + 2 * (OUTLINE_WIDTH + OUTLINE_LEFT + 8)

const accent = styleVariable('--accent')
const alert = styleVariable('--alert')
const control = styleVariable('--control')
const muted = styleVariable('--muted')
const motionPreference = '(prefers-reduced-motion: reduce)'
const buttonStyle: CSSProperties = {
  display: 'inline-flex', alignItems: 'center', justifyContent: 'flex-start',
  width: OUTLINE_WIDTH, padding: '4px 6px', outlineOffset: -2, borderRadius: 4,
}

export const TurnOutline = memo(function TurnOutline({ turns, activeId, onJump }: {
  turns: Turn[]; activeId?: string; onJump: (taskId: string) => void
}) {
  const rail = useRef<HTMLElement>(null)
  const current = useRef<HTMLButtonElement>(null)
  const [hoveredId, setHoveredId] = useState<string>()
  const [reduceMotion, setReduceMotion] = useState(() => matchMedia(motionPreference).matches)
  const hitHeight = matchMedia('(pointer: coarse)').matches ? 44 : 15

  useEffect(() => {
    const media = matchMedia(motionPreference)
    const update = () => setReduceMotion(media.matches)
    media.addEventListener('change', update)
    update()
    return () => media.removeEventListener('change', update)
  }, [])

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
    position: 'absolute', left: OUTLINE_LEFT, top: '50%', transform: 'translateY(-50%)', zIndex: 2,
    width: OUTLINE_WIDTH, maxHeight: 'min(70%, 480px)', overflowY: 'auto', overscrollBehavior: 'contain',
    paddingBlock: 4, scrollbarWidth: 'none',
  }}>
    <ol style={{ display: 'grid', gap: 4 }}>{turns.map((turn, index) => {
      const selected = turn.task.id === activeId
      const hovered = turn.task.id === hoveredId
      const running = active(turn.task)
      const failed = turn.task.state === 'failed'
      return <li key={turn.task.id} style={{ display: 'grid' }}>
        <button type="button" className="turn-outline-item" ref={selected ? current : undefined}
          aria-label={`跳到第 ${index + 1} 轮：${turnLabel(turn.question, 24)}`}
          aria-current={selected ? 'true' : undefined} title={turn.question}
          data-running={running || undefined} data-state={failed ? 'failed' : undefined}
          style={{ ...buttonStyle, minHeight: hitHeight }}
          onPointerEnter={(event) => { if (event.pointerType !== 'touch') setHoveredId(turn.task.id) }}
          onPointerLeave={() => setHoveredId(undefined)} onClick={() => onJump(turn.task.id)}>
          <span className="turn-outline-bar" aria-hidden style={{
            display: 'block', width: selected ? 32 : hovered ? 28 : 22, height: selected ? 4 : 3, borderRadius: 2,
            background: failed ? alert : selected || running ? accent : hovered ? muted : control,
            transition: reduceMotion ? undefined : 'width .15s ease, background .15s ease',
          }} />
        </button>
      </li>
    })}</ol>
  </nav>
})
