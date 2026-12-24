import { memo, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { HistoryIcon } from './ConversationMenu'
import { EmptyState } from './EmptyState'
import { RobotAvatar } from './RobotAvatar'
import { UserMessage } from './UserMessage'
import { active, statusText } from '../lib/history'
import { remarkReportFields, reportSummary } from '../lib/report-format'
import { shouldShowScrollToLatest } from '../lib/scroll-to-latest'
import type { ResearchTask, TaskEvent, Turn } from '../types'

const stepIcons: Partial<Record<string, string>> = {
  think: '◈', tool: '›', tool_result: '✓', finding: '✦', file: '▤', scope: '◎', export: '↓',
  completed: '✓', failed: '!', cancelled: '×', compact: '⇣',
}

function elapsedLabel(duration: number) {
  if (duration < 1000) return `${duration}ms`
  const seconds = Math.floor(duration / 1000)
  return `${seconds >= 60 ? `${Math.floor(seconds / 60)}m` : ''}${seconds % 60}s`
}

const Steps = memo(function Steps({ events, sentAt, state }: {
  events: TaskEvent[]; sentAt?: string; state: ResearchTask['state']
}) {
  const elapsed = Date.parse(events.at(-1)?.at ?? '') - Date.parse(sentAt ?? '')
  const duration = elapsed > 0 ? elapsed : events.reduce((total, event) => total + (event.duration_ms ?? 0), 0)
  const label = state === 'completed' ? '已完成' : state === 'queued' || state === 'running' ? '执行进度' : '执行记录'
  return <details className="steps">
    <summary>{label}{duration > 0 && <span>{elapsedLabel(duration)}</span>}</summary>
    <ol>{events.map((event, index) => <li key={index}>
      <span aria-hidden>{stepIcons[event.kind] ?? '·'}</span>
      <div>
        <div>{event.kind === 'finding' && <strong>专家发现 · </strong>}{event.message}</div>
        {event.args && <details className="step-args">
          <summary>调用参数</summary>
          <div>{event.args}</div>
        </details>}
      </div>
      {event.duration_ms !== undefined && <time>{elapsedLabel(event.duration_ms)}</time>}
    </li>)}</ol>
  </details>
}, (before, after) => {
  const last = after.events.at(-1)
  return before.state === after.state && before.sentAt === after.sentAt && (before.events === after.events ||
    (last?.at !== undefined && before.events.length === after.events.length && before.events.at(-1)?.at === last.at))
})

const AssistantMessage = memo(function AssistantMessage({ task, onPreview }: { task: ResearchTask; onPreview: (task: ResearchTask) => void }) {
  const [expanded, setExpanded] = useState(false)
  const fullId = useId()
  const markdown = task.state === 'completed' && typeof task.markdown === 'string' ? task.markdown : ''
  const summary = markdown ? reportSummary(markdown).text : ''
  return (
    <div className="message assistant-message">
      <RobotAvatar className="assistant-mark" />
      <div className="assistant-copy">
        <span className="message-name">多源研报助手</span>
        {active(task) ? <div className="progress-box" role="status">
          <div className="progress-label"><span className="busy-dot" aria-hidden />{statusText[task.state]}</div>
          <p>{task.events.at(-1)?.progress || task.events.at(-1)?.message || '正在等待任务开始'}</p>
        </div> : task.state === 'completed' ? <>
          {task.chat_reply && <p className="chat-reply">{task.chat_reply}</p>}
          <div className="chat-markdown">
            <Markdown>{summary || '研报已生成。'}</Markdown>
          </div>
          {markdown && <>
            <button type="button" className="report-link" aria-expanded={expanded} aria-controls={fullId}
              onClick={() => setExpanded(!expanded)}>{expanded ? '收起全文' : '展开全文'}</button>{' '}
            <div id={fullId} className="chat-markdown markdown" hidden={!expanded}>
              {expanded && <Markdown remarkPlugins={task.markdown_normalized ? [remarkGfm] : [remarkGfm, remarkReportFields]}>
                {markdown}
              </Markdown>}
            </div>
          </>}
          <small className="task-usage">
            {task.model || '默认模型'}{task.usage && <> · Token · 输入 {task.usage.input_tokens.toLocaleString('zh-CN')}，输出 {task.usage.output_tokens.toLocaleString('zh-CN')}</>}
          </small>
          <button type="button" className="report-link" onClick={() => onPreview(task)}>查看研报 <span aria-hidden>↗</span></button>
        </> : <p className="notice" role={task.state === 'failed' ? undefined : 'status'}>
          {task.events.at(-1)?.message || statusText[task.state]}
        </p>}
        {task.state === 'running' && task.draft && <section className="chat-draft" aria-label="研报草稿">
          <small>草稿 · 口径核对中</small>
          <div>{task.draft}</div>
        </section>}
        {task.events.length > 1 && <Steps events={task.events} sentAt={task.sent_at} state={task.state} />}
      </div>
    </div>
  )
})

type Props = {
  turns: Turn[]
  pending: boolean
  onPreview: (task: ResearchTask) => void
  onEdit: (turn: Turn, question: string) => Promise<boolean>
  onRecall: (turn: Turn) => void
}

export function Conversation({ turns, pending, onPreview, onEdit, onRecall }: Props) {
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
            <AssistantMessage task={turn.task} onPreview={onPreview} />
          </article>)}
        </div>}
      </div>
      {hasTurns && showJump && <button type="button" className="scroll-to-latest" aria-label="回到底部最新消息"
        onClick={jumpToLatest}><HistoryIcon name="chevron" /><span>回到底部</span></button>}
    </div>
  )
}
