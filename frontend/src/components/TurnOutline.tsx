import { memo, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import Markdown from 'react-markdown'
import { active, statusText } from '../lib/history'
import { reportSummary } from '../lib/report-format'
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
const clampedText: CSSProperties = {
  display: '-webkit-box', WebkitBoxOrient: 'vertical', overflow: 'hidden', overflowWrap: 'anywhere',
}

type RailTarget = { id: string; button: HTMLButtonElement }

export const TurnOutline = memo(function TurnOutline({ turns, activeId, onJump }: {
  turns: Turn[]; activeId?: string; onJump: (taskId: string) => void
}) {
  const rail = useRef<HTMLElement>(null)
  const current = useRef<HTMLButtonElement>(null)
  const preview = useRef<HTMLDivElement>(null)
  const previewId = useId()
  const [hovered, setHovered] = useState<RailTarget>()
  const [focused, setFocused] = useState<RailTarget>()
  const [reduceMotion, setReduceMotion] = useState(() => matchMedia(motionPreference).matches)
  const hitHeight = matchMedia('(pointer: coarse)').matches ? 44 : 15
  const target = hovered ?? focused
  const previewTurn = target && turns.find((turn) => turn.task.id === target.id)
  const previewTarget = previewTurn ? target : undefined
  const task = previewTurn?.task
  const body = task?.state === 'completed' ? (task.markdown || task.chat_reply || '') : ''
  const excerpt = task?.mode === 'answer' || !body ? body : reportSummary(body).text || body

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

  useLayoutEffect(() => {
    const nav = rail.current
    const card = preview.current
    const shell = nav?.parentElement
    if (!nav || !card || !shell || !previewTarget) return
    const anchor = previewTarget.button
    const positionCard = () => {
      const railBox = nav.getBoundingClientRect()
      const button = anchor.getBoundingClientRect()
      const frame = shell.getBoundingClientRect()
      const topEdge = Math.max(frame.top, 0) + 8
      const bottomEdge = Math.min(frame.bottom, window.innerHeight) - card.offsetHeight - 8
      const center = (button.top + button.bottom - card.offsetHeight) / 2
      card.style.visibility = button.bottom > railBox.top && button.top < railBox.bottom ? 'visible' : 'hidden'
      card.style.top = `${Math.max(topEdge, Math.min(center, bottomEdge)) - frame.top}px`
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setHovered(undefined)
        setFocused(undefined)
      }
    }
    const observer = new ResizeObserver(positionCard)
    observer.observe(shell)
    observer.observe(nav)
    observer.observe(card)
    nav.addEventListener('scroll', positionCard)
    window.addEventListener('resize', positionCard)
    window.addEventListener('keydown', closeOnEscape)
    positionCard()
    return () => {
      observer.disconnect()
      nav.removeEventListener('scroll', positionCard)
      window.removeEventListener('resize', positionCard)
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [previewTarget])

  return <><nav ref={rail} className="turn-outline" aria-label="会话轮次导航" style={{
    position: 'absolute', left: OUTLINE_LEFT, top: '50%', transform: 'translateY(-50%)', zIndex: 2,
    width: OUTLINE_WIDTH, maxHeight: 'min(70%, 480px)', overflowY: 'auto', overscrollBehavior: 'contain',
    paddingBlock: 4, scrollbarWidth: 'none',
  }}>
    <ol style={{ display: 'grid', gap: 4 }}>{turns.map((turn, index) => {
      const selected = turn.task.id === activeId
      const hoveredTurn = turn.task.id === hovered?.id
      const running = active(turn.task)
      const failed = turn.task.state === 'failed'
      return <li key={turn.task.id} style={{ display: 'grid' }}>
        <button type="button" className="turn-outline-item" ref={selected ? current : undefined}
          aria-label={`跳到第 ${index + 1} 轮：${turnLabel(turn.question, 24)}`}
          aria-current={selected ? 'true' : undefined}
          aria-describedby={turn.task.id === previewTurn?.task.id ? previewId : undefined}
          data-running={running || undefined} data-state={failed ? 'failed' : undefined}
          style={{ ...buttonStyle, minHeight: hitHeight }}
          onPointerEnter={(event) => {
            if (event.pointerType !== 'touch') setHovered({ id: turn.task.id, button: event.currentTarget })
          }}
          onPointerLeave={() => setHovered(undefined)}
          onFocus={(event) => {
            if (event.currentTarget.matches(':focus-visible')) setFocused({ id: turn.task.id, button: event.currentTarget })
          }}
          onBlur={() => setFocused(undefined)} onClick={() => onJump(turn.task.id)}>
          <span className="turn-outline-bar" aria-hidden style={{
            display: 'block', width: selected ? 32 : hoveredTurn ? 28 : 22, height: selected ? 4 : 3, borderRadius: 2,
            background: failed ? alert : selected || running ? accent : hoveredTurn ? muted : control,
            transition: reduceMotion ? undefined : 'width .15s ease, background .15s ease',
          }} />
        </button>
      </li>
    })}</ol>
  </nav>
    {previewTurn && task && <div ref={preview} id={previewId} role="tooltip" className="turn-outline-preview" style={{
      position: 'absolute', left: OUTLINE_LEFT + OUTLINE_WIDTH + 8, zIndex: 3, pointerEvents: 'none',
      width: 300, maxHeight: 'calc(100% - 16px)', overflow: 'hidden', padding: '9px 11px',
      background: styleVariable('--paper'), color: styleVariable('--ink'),
      border: `1px solid ${styleVariable('--line')}`, borderRadius: 10, boxShadow: '0 4px 16px #152d2020',
      fontSize: 13, lineHeight: 1.45,
    }}>
      <p style={{ ...clampedText, WebkitLineClamp: 2, fontWeight: 650 }}>{previewTurn.question || '（空问题）'}</p>
      <div style={{ ...clampedText, WebkitLineClamp: 3, marginTop: 4, color: muted }}>
        {excerpt ? <Markdown allowedElements={['p', 'br']} unwrapDisallowed skipHtml>
          {Array.from(excerpt).slice(0, 420).join('')}
        </Markdown> : task.notice || statusText[task.state]}
      </div>
    </div>}
  </>
})
