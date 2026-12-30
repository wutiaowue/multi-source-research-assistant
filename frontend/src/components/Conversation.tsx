import { memo, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { HistoryIcon } from './ConversationMenu'
import { EmptyState } from './EmptyState'
import { MaterialEvidence } from './MaterialEvidence'
import { RobotAvatar } from './RobotAvatar'
import { UserMessage } from './UserMessage'
import { active, statusText } from '../lib/history'
import { remarkReportFields, reportSummary } from '../lib/report-format'
import { shouldShowScrollToLatest } from '../lib/scroll-to-latest'
import { taskTimeline } from '../lib/task-progress'
import type { ResearchTask, Turn } from '../types'

const stepIcons = { running: '›', done: '✓', failed: '!', stopped: '×' }

function elapsedLabel(duration: number) {
  if (duration < 1000) return `${duration}ms`
  const seconds = Math.floor(duration / 1000)
  return `${seconds >= 60 ? `${Math.floor(seconds / 60)}m` : ''}${seconds % 60}s`
}

function TaskProgress({ task, reconnecting }: { task: ResearchTask; reconnecting: boolean }) {
  const running = active(task)
  const steps = taskTimeline(task.events, task.state)
  if (task.state === 'completed' && task.mode === 'answer' && !steps.some((step) => step.key !== 'queued')) return null
  const elapsed = Date.parse(task.events.at(-1)?.at ?? '') - Date.parse(task.sent_at ?? task.events[0]?.at ?? '')
  const latest = steps.filter((step) => step.state === 'running').at(-1)
    ?? steps.filter((step) => step.key !== 'queued').at(-1)
  const label = reconnecting && running ? '进度连接中断，正在恢复'
    : !running ? statusText[task.state]
      : task.state === 'queued' ? '等待执行'
        : task.mode === 'answer' ? '正在回答'
          : latest?.label ?? '正在处理问题'
  const status = <span role="status">{running && <span className="busy-dot" aria-hidden />}{label}
    {!running && elapsed >= 0 && <time>{elapsedLabel(elapsed)}</time>}
  </span>
  if ((running && !steps.some((step) => step.key !== 'queued')) || !steps.length) {
    return <div className="steps">{status}</div>
  }
  return <details className="steps" key={running ? 'active' : 'settled'}>
    <summary>{status}</summary>
    <ol aria-label="执行步骤">{steps.map((step) => <li key={step.key}>
      <span aria-hidden>{stepIcons[step.state]}</span>
      <div>
        {step.label}{step.sources !== undefined && ` · ${step.sources} 条来源`}
        {step.source && <> · <a href={step.source.href} target="_blank" rel="noopener noreferrer">{step.source.label}</a></>}
      </div>
      {step.duration !== undefined && <time>{elapsedLabel(step.duration)}</time>}
    </li>)}</ol>
  </details>
}

const AssistantMessage = memo(function AssistantMessage({ task, onPreview, reconnecting }: {
  task: ResearchTask; onPreview: Props['onPreview']; reconnecting: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const fullId = useId()
  const markdown = task.state === 'completed' && typeof task.markdown === 'string' ? task.markdown : ''
  const report = task.mode !== 'answer'
  const summary = report && Array.from(markdown.replace(/\]\(<[^>]+>\)/gu, ']')).length > 800 ? reportSummary(markdown).text : ''
  const plugins = !report || task.markdown_normalized ? [remarkGfm] : [remarkGfm, remarkReportFields]
  return (
    <div className="message assistant-message">
      <RobotAvatar className="assistant-mark" />
      <div className="assistant-copy">
        <span className="message-name">多源研报助手</span>
        <TaskProgress task={task} reconnecting={reconnecting} />
        {task.state === 'completed' && <>
          <div className="chat-markdown">
            <Markdown remarkPlugins={plugins}>{summary || markdown || '已完成。'}</Markdown>
          </div>
          {summary && <>
            <button type="button" className="report-link" aria-expanded={expanded} aria-controls={fullId}
              onClick={() => setExpanded(!expanded)}>{expanded ? '收起全文' : '展开全文'}</button>{' '}
            <div id={fullId} className="chat-markdown markdown" hidden={!expanded}>
              {expanded && <Markdown remarkPlugins={plugins}>{markdown}</Markdown>}
            </div>
          </>}
          <MaterialEvidence evidence={task.evidence} />
          {report && task.chat_reply && <p className="chat-reply">{task.chat_reply}</p>}
          <small className="task-usage">
            {task.model || '默认模型'}{task.usage && <> · Token · 输入 {task.usage.input_tokens.toLocaleString('zh-CN')}，输出 {task.usage.output_tokens.toLocaleString('zh-CN')}</>}
          </small>
          {report && markdown && <button type="button" className="report-link" aria-controls="report-preview"
            onClick={(event) => onPreview(task, event.currentTarget)}>查看研报 <span aria-hidden>↗</span></button>}
        </>}
        {task.state === 'failed' && <p className="notice">{task.notice || task.events.at(-1)?.message || '任务执行失败'}</p>}
        {task.state === 'running' && task.draft && (report ? <section className="chat-draft" aria-label="研报草稿">
          <small>草稿 · 口径核对中</small>
          <div>{task.draft}</div>
        </section> : <div className="chat-markdown"><Markdown remarkPlugins={[remarkGfm]}>{task.draft}</Markdown></div>)}
      </div>
    </div>
  )
})

type Props = {
  turns: Turn[]
  pending: boolean
  reconnecting: ReadonlySet<string>
  onPreview: (task: ResearchTask, opener: HTMLButtonElement) => void
  onEdit: (turn: Turn, question: string) => Promise<boolean>
  onRecall: (turn: Turn) => void
}

export function Conversation({ turns, pending, reconnecting, onPreview, onEdit, onRecall }: Props) {
  const [editing, setEditing] = useState<string>()
  const [showJump, setShowJump] = useState(false)
  const thread = useRef<HTMLDivElement>(null)
  const messages = useRef<HTMLDivElement>(null)
  const followsLatest = useRef(true)
  const jumpVisible = useRef(false)
  const scrollFrame = useRef<number>(undefined)
  const jumpTimer = useRef<number>(undefined)
  const task = turns.at(-1)?.task
  const editingTurn = turns.some((turn) => turn.task.id === editing)
  const hasTurns = turns.length > 0

  const checkJump = useCallback(() => {
    if (scrollFrame.current !== undefined) return
    scrollFrame.current = requestAnimationFrame(() => {
      scrollFrame.current = undefined
      const element = thread.current
      if (!element || jumpTimer.current !== undefined) return
      const visible = shouldShowScrollToLatest(element, followsLatest.current, jumpVisible.current)
      if (visible === jumpVisible.current) return
      jumpVisible.current = visible
      setShowJump(visible)
    })
  }, [])

  const finishJump = useCallback(() => {
    if (jumpTimer.current === undefined) return
    window.clearTimeout(jumpTimer.current)
    jumpTimer.current = undefined
    const element = thread.current
    if (element) element.scrollTop = element.scrollHeight
    checkJump()
  }, [checkJump])

  useEffect(() => {
    const element = thread.current
    if (!element) return
    const observer = new ResizeObserver(checkJump)
    observer.observe(element)
    if (messages.current) observer.observe(messages.current)
    element.addEventListener('scrollend', finishJump)
    return () => {
      observer.disconnect()
      element.removeEventListener('scrollend', finishJump)
      if (scrollFrame.current !== undefined) cancelAnimationFrame(scrollFrame.current)
      window.clearTimeout(jumpTimer.current)
      scrollFrame.current = jumpTimer.current = undefined
    }
  }, [hasTurns, checkJump, finishJump])

  function jumpToLatest() {
    const element = thread.current
    if (!element || jumpTimer.current !== undefined) return
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
    followsLatest.current = true
    if (!reduced) jumpTimer.current = window.setTimeout(finishJump, 500)
    element.scrollTo({ top: element.scrollHeight, behavior: reduced ? 'auto' : 'smooth' })
    if (reduced) checkJump()
  }

  useLayoutEffect(() => {
    if (editingTurn) return
    if (followsLatest.current && thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [turns.length, task?.id, task?.state, task?.events.length, editingTurn])

  useEffect(() => {
    if (!task?.draft || editingTurn || !followsLatest.current) return
    const frame = requestAnimationFrame(() => {
      if (followsLatest.current && thread.current) thread.current.scrollTop = thread.current.scrollHeight
    })
    return () => cancelAnimationFrame(frame)
  }, [task?.draft, editingTurn])

  return (
    <div className="thread-shell" data-jump={hasTurns && showJump ? 'visible' : undefined}>
      <div className="thread" ref={thread} onScroll={(event) => {
        if (jumpTimer.current === undefined) {
          const { scrollHeight, clientHeight, scrollTop } = event.currentTarget
          followsLatest.current = scrollHeight - clientHeight - scrollTop < 120
        }
        checkJump()
      }}>
        {!hasTurns ? <EmptyState className="welcome" heading={<h1>我们要研究什么？</h1>}
          icon={<RobotAvatar className="welcome-mark" alt="多源研报助手机器人标志" />} /> : <div className="turns" ref={messages}>
          {turns.map((turn) => <article className="turn" key={turn.task.id}>
            <UserMessage turn={turn} pending={pending} editing={editing === turn.task.id}
              blocked={active(task) && task?.id !== turn.task.id}
              onToggle={(open) => setEditing(open ? turn.task.id : undefined)} onEdit={onEdit} onRecall={onRecall} />
            <AssistantMessage task={turn.task} onPreview={onPreview} reconnecting={reconnecting.has(turn.task.id)} />
          </article>)}
        </div>}
      </div>
      {hasTurns && showJump && <button type="button" className="scroll-to-latest" aria-label="回到底部最新消息"
        onClick={jumpToLatest}><HistoryIcon name="chevron" /><span>回到底部</span></button>}
    </div>
  )
}
