import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { compactThreshold, contextPercent, stateOf } from '../lib/context-ring'
import { styleVariable } from '../lib/style-names'
import type { UsageTotals } from '../lib/usage'
import type { Model } from '../types'

export type ModelSwitchProps = {
  model?: Model
  models?: Model[]
  contextTokens: number
  estimated: boolean
  usage?: UsageTotals
  error?: string
  onSelectModel: (id: string) => Promise<void>
  onManageModels: () => void
}

const circumference = 2 * Math.PI * 7
const compactTokens = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 })

function ContextRing({ pct, size }: { pct: number; size: number }) {
  return <svg className="model-ring" data-state={stateOf(pct)} width={size} height={size} viewBox="0 0 20 20" aria-hidden="true">
    <circle cx="10" cy="10" r="7" fill="none" stroke={styleVariable('--line')} strokeWidth="2.6" />
    {pct > 0 && <circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round"
      strokeDasharray={circumference} strokeDashoffset={circumference * (1 - pct / 100)} transform="rotate(-90 10 10)" />}
  </svg>
}

export function ModelSwitch({ model, models, contextTokens, estimated, usage, error, onSelectModel, onManageModels,
  running }: ModelSwitchProps & { running: boolean }) {
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [hideTooltip, setHideTooltip] = useState(false)
  const [pending, setPending] = useState(false)
  const [selectionError, setSelectionError] = useState('')
  const label = model?.label ?? '默认模型'
  const windowSize = model?.context_window ?? 128000
  const threshold = compactThreshold(windowSize, model?.compact_threshold ?? 0)
  const hasContext = contextTokens > 0
  const pct = contextPercent(contextTokens, windowSize)
  const displayedPct = estimated && hasContext && pct === 0 ? Number((contextTokens / windowSize * 100).toPrecision(1)) : pct
  const reached = contextTokens >= windowSize
  const tokenRatio = `${compactTokens.format(contextTokens)} / ${compactTokens.format(windowSize)}`
  const contextLabel = hasContext
    ? `会话上下文已用 ${estimated ? '约 ' : ''}${displayedPct}%，${tokenRatio}${reached ? '，已达上限' : ''}` : '上下文暂无数据'
  const missing = usage?.missing_tasks ?? 0
  const hasToday = usage && (usage.measured_tasks > 0 || missing === 0)

  useLayoutEffect(() => {
    if (!open || !panel.current || !trigger.current) return
    const element = panel.current
    const anchor = trigger.current
    function position() {
      const rect = anchor.getBoundingClientRect()
      const left = Math.max(8, Math.min(rect.left, innerWidth - element.offsetWidth - 8))
      const above = rect.top - element.offsetHeight - 8
      const top = above >= 8 ? above : rect.bottom + 8
      element.style.left = `${left}px`
      element.style.top = `${Math.max(8, Math.min(top, innerHeight - element.offsetHeight - 8))}px`
    }
    element.showPopover({ source: anchor })
    position()
    const first = element.querySelector('button') ?? element
    first.focus({ preventScroll: true })
    const observer = new ResizeObserver(position)
    observer.observe(element)
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
      if (element.matches(':popover-open')) element.hidePopover()
    }
  }, [open])

  function close() {
    if (panel.current?.matches(':popover-open')) panel.current.hidePopover()
    setOpen(false)
    trigger.current?.focus({ preventScroll: true })
  }

  async function select(modelId: string) {
    if (pending) return
    setSelectionError('')
    setPending(true)
    try {
      await onSelectModel(modelId)
      if (panel.current?.matches(':popover-open')) close()
    } catch (reason) {
      setSelectionError(reason instanceof Error ? reason.message : '无法切换模型')
    } finally {
      setPending(false)
    }
  }

  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      close()
      return
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const buttons = [...(list.current?.querySelectorAll('button') ?? [])]
    const index = buttons.findIndex((button) => button === document.activeElement)
    if (index < 0) return
    event.preventDefault()
    buttons[(index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length]?.focus()
  }

  return <>
    <div className="model-usage" role="group" tabIndex={0} aria-label={contextLabel}
      aria-describedby={id + '-usage'} data-dismissed={hideTooltip || undefined} onBlur={() => setHideTooltip(false)}
      onPointerLeave={() => setHideTooltip(false)} onKeyDown={(event) => { if (event.key === 'Escape') setHideTooltip(true) }}>
      <ContextRing size={16} pct={displayedPct} />
      <div className="model-usage-tooltip paper-panel floating-panel" id={id + '-usage'} role="tooltip">
        <p style={{ display: 'flex', justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
          <span>上下文已用 {hasContext ? `${estimated ? '≈' : ''}${displayedPct}%` : '—'}{reached && ' · 已达上限'}</span>
          {hasContext && <span>{tokenRatio}</span>}</p>
        {!hasContext ? <small>上下文暂无数据</small> : estimated && <small>按压缩后内容估算，等待实测用量</small>}
        <p>压缩阈值 {compactTokens.format(threshold)}（{Math.round(threshold / windowSize * 100)}%）</p>
        <p>{contextTokens >= threshold ? (running ? '已达阈值，正在准备压缩本轮上下文' : '已达压缩阈值')
          : `距压缩还差 ${compactTokens.format(threshold - contextTokens)}`}</p>
        <small>按最近一次压缩后累计</small>
        <p>今日用量 {hasToday ? <>输入 {compactTokens.format(usage.input_tokens)} / 输出 {compactTokens.format(usage.output_tokens)} token</>
          : '暂无数据'}{missing > 0 && <small>{missing} 个任务缺少用量</small>}</p>
      </div>
    </div>
    <button type="button" className="model-switch" ref={trigger} aria-haspopup="dialog" aria-expanded={open}
      aria-controls={id} aria-label={`切换模型，当前 ${label}，${contextLabel}`}
      onClick={() => { if (open) close(); else { setSelectionError(''); setOpen(true) } }}>
      <span className="model-switch-label">{label}</span><span aria-hidden>▾</span>
    </button>
    <div id={id} ref={panel} popover="auto" role="dialog" tabIndex={-1} aria-label="模型" className="model-menu paper-panel floating-panel"
      onToggle={(event) => {
        if (event.newState === 'closed' && !event.currentTarget.matches(':popover-open')) setOpen(false)
      }} onKeyDown={navigate}>
      <strong>模型</strong>
      <div ref={list} className="model-options" aria-busy={pending}>
        {models?.map((option) => <button key={option.id} type="button" aria-current={option.id === model?.id || undefined}
          aria-disabled={pending || undefined} onClick={() => void select(option.id)}>
          <span aria-hidden>{option.id === model?.id ? '✓' : ''}</span><span>{option.label}<small>{option.model}</small></span>
        </button>)}
        {!models && !error && <p role="status">正在读取模型…</p>}
      </div>
      {(selectionError || error) && <p className="notice" role="alert">{selectionError || error}</p>}
      <button type="button" className="model-manage" onClick={() => { close(); onManageModels() }}>管理模型…</button>
    </div>
  </>
}
