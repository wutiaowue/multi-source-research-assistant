import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { styleVariable } from '../lib/style-names'

const MIN_HISTORY = 186
const MIN_CHAT = 360
const MIN_REPORT = 300
const KEYBOARD_STEP = 16

type Side = 'history' | 'report'

function clamp(value: number, min: number, max: number) {
  return Math.max(min, Math.min(max, value))
}

function Divider({ side, width, max, onResize }: {
  side: Side
  width: number
  max: number
  onResize: (side: Side, width: number) => void
}) {
  const left = side === 'history'
  const min = left ? MIN_HISTORY : MIN_REPORT
  const direction = left ? 1 : -1
  const drag = useRef<{ pointerId: number; startX: number; width: number }>(undefined)
  const [dragging, setDragging] = useState(false)
  const resize = (value: number) => onResize(side, clamp(Math.round(value), min, max))

  return <div role="separator" tabIndex={0} aria-orientation="vertical"
    aria-label={left ? '调整会话侧栏宽度' : '调整研报预览宽度'}
    aria-valuemin={min} aria-valuemax={max} aria-valuenow={width}
    aria-valuetext={`${width} 像素`}
    style={{
      position: 'absolute', gridArea: left ? '1 / 1 / 2 / 2' : '1 / 2 / 2 / 3',
      inset: '0 -6px 0 auto', width: 12, zIndex: 2, cursor: 'col-resize', touchAction: 'none',
      display: 'grid', placeItems: 'center', background: dragging ? styleVariable('--selected') : undefined,
    }}
    onPointerDown={(event) => {
      if (event.button !== 0 || drag.current) return
      event.preventDefault()
      event.currentTarget.focus({ preventScroll: true })
      event.currentTarget.setPointerCapture(event.pointerId)
      drag.current = { pointerId: event.pointerId, startX: event.clientX, width }
      setDragging(true)
    }}
    onPointerMove={(event) => {
      const start = drag.current
      if (start?.pointerId === event.pointerId) resize(start.width + direction * (event.clientX - start.startX))
    }}
    onLostPointerCapture={() => {
      drag.current = undefined
      setDragging(false)
    }}
    onKeyDown={(event) => {
      let next
      switch (event.key) {
        case 'ArrowLeft': next = width - direction * KEYBOARD_STEP; break
        case 'ArrowRight': next = width + direction * KEYBOARD_STEP; break
        case 'Home': next = min; break
        case 'End': next = max; break
        default: return
      }
      event.preventDefault()
      resize(next)
    }}>
    <span aria-hidden style={{ width: 3, height: 24, borderRadius: 3, background: styleVariable('--focus-line') }} />
  </div>
}

export function WorkspaceLayout({ view, reportOpen, children }: {
  view: 'primary' | 'daily' | 'settings'
  reportOpen: boolean
  children: ReactNode
}) {
  const workspace = useRef<HTMLElement>(null)
  const [workspaceWidth, setWorkspaceWidth] = useState(0)
  const [preferred, setPreferred] = useState<Partial<Record<Side, number>>>({})

  useLayoutEffect(() => {
    const element = workspace.current
    if (!element) return
    const desktop = matchMedia('screen and (min-width: 901px)')
    const measure = () => setWorkspaceWidth(desktop.matches ? element.clientWidth : 0)
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    desktop.addEventListener('change', measure)
    measure()
    return () => {
      observer.disconnect()
      desktop.removeEventListener('change', measure)
    }
  }, [])

  const historyLimit = workspaceWidth - MIN_CHAT - (reportOpen ? MIN_REPORT : 0)
  const resizable = view === 'primary' && historyLimit >= MIN_HISTORY
  const historyWidth = clamp(preferred.history ?? clamp(Math.round(workspaceWidth * 0.18), 204, 272),
    MIN_HISTORY, historyLimit)
  const reportLimit = workspaceWidth - MIN_CHAT - historyWidth
  const reportWidth = clamp(preferred.report ?? clamp(Math.round(workspaceWidth * 0.30), 305, 515), MIN_REPORT, reportLimit)
  function resize(side: Side, width: number) {
    setPreferred((current) => ({ ...current, [side]: width }))
  }

  return <main ref={workspace} className={`workspace workspace-${view}`}
    style={resizable ? {
      position: 'relative',
      gridTemplateColumns: `${historyWidth}px minmax(0, 1fr)`,
      gridAutoColumns: reportWidth,
    } : undefined}>
    {children}
    {resizable && <Divider side="history" width={historyWidth}
      max={workspaceWidth - MIN_CHAT - (reportOpen ? reportWidth : 0)} onResize={resize} />}
    {resizable && reportOpen && <Divider side="report" width={reportWidth} max={reportLimit} onResize={resize} />}
  </main>
}
