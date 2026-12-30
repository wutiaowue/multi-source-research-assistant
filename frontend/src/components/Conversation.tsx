import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { HistoryIcon } from './ConversationMenu'
import { EmptyState } from './EmptyState'
import { MaterialEvidence } from './MaterialEvidence'
import { RobotAvatar } from './RobotAvatar'
import { TurnOutline } from './TurnOutline'
import { UserMessage } from './UserMessage'
import { active, statusText } from '../lib/history'
import { remarkReportFields, reportSummary } from '../lib/report-format'
import { shouldShowScrollToLatest } from '../lib/scroll-to-latest'
import { styleVariable } from '../lib/style-names'
import { taskTimeline } from '../lib/task-progress'
import { activeTurnIndex } from '../lib/turn-outline'
import type { ResearchTask, Turn } from '../types'

const stepIcons = { running: '›', done: '✓', failed: '!', stopped: '×' }
const shanghaiTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const ink = styleVariable('--ink')
const accent = styleVariable('--accent')
const followUpStyle: CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 6,
  minHeight: 'clamp(36px, 604px - 100vw, 44px)', minWidth: 0, padding: '6px 12px',
  border: `1px solid ${styleVariable('--line')}`, borderRadius: 999,
  color: ink, fontSize: 13, textAlign: 'left',
}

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

const AssistantMessage = memo(function AssistantMessage({ task, onPreview, reconnecting, isLatest, pending, onFollowUp }: {
  task: ResearchTask; onPreview: Props['onPreview']; reconnecting: boolean
  isLatest: boolean; pending: boolean; onFollowUp: Props['onFollowUp']
}) {
  const markdown = task.state === 'completed' && typeof task.markdown === 'string' ? task.markdown : ''
  const report = task.mode !== 'answer'
  const summary = report && Array.from(markdown.replace(/\]\(<[^>]+>\)/gu, ']')).length > 800 ? reportSummary(markdown).text : ''
  const plugins = !report || task.markdown_normalized ? [remarkGfm] : [remarkGfm, remarkReportFields]
  const sentAt = Date.parse(task.sent_at ?? '')
  const followUps = task.state === 'completed' && isLatest ? task.reply_follow_ups?.slice(0, 3) : undefined
  return (
    <div>
      <div className="message assistant-message">
        <RobotAvatar className="assistant-mark" />
        <div className="assistant-copy">
          <span className="message-name">多源研报助手</span>
          {task.state === 'completed' && task.chat_reply && <p className="chat-reply" style={{ margin: '6px 0 8px' }}>{task.chat_reply}</p>}
          <TaskProgress task={task} reconnecting={reconnecting} />
          {task.state === 'completed' && <>
            <div className="chat-markdown">
              <Markdown remarkPlugins={plugins}>{summary || markdown || '已完成。'}</Markdown>
            </div>
            <MaterialEvidence evidence={task.evidence} />
            {!!task.reply_points?.length && <section className="reply-points-section" aria-label="核验结果">
              <p style={{ margin: '10px 0 4px', fontSize: 13, fontWeight: 650, color: ink }}>核验结果</p>
              <ul className="reply-points" style={{
                margin: '0 0 8px', paddingInlineStart: '1.25em', listStyle: 'disc', lineHeight: 1.75,
                fontSize: 'clamp(13.5px, 100vw - 546.5px, 14px)', color: accent,
              }}>
                {task.reply_points.map((point) => <li key={point} style={{ margin: '2px 0' }}><span style={{ color: ink }}>{point}</span></li>)}
              </ul>
            </section>}
            {task.reply_caveat && <p className="reply-caveat" style={{ margin: '8px 0 6px', fontSize: 13, lineHeight: 1.7, color: ink }}>
              <strong>小提示：</strong>{task.reply_caveat}
            </p>}
            <small className="task-usage">
              {task.model || '默认模型'}{task.usage && <> · Token · 输入 {task.usage.input_tokens.toLocaleString('zh-CN')}，输出 {task.usage.output_tokens.toLocaleString('zh-CN')}</>}
              {Number.isFinite(sentAt) && <> · <time dateTime={task.sent_at}>{shanghaiTime.format(sentAt)}</time></>}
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
      {!!followUps?.length && <div className="follow-ups" role="group" aria-label="建议追问" style={{
        display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8, margin: '8px 0 4px',
        paddingInlineStart: 'clamp(0px, 100vw - 560px, 36px)',
      }}>
        {followUps.map((text) => <button key={text} type="button" className="follow-up"
          style={{ ...followUpStyle, opacity: pending ? .6 : undefined }} disabled={pending} onClick={() => onFollowUp(text)}>
          <span style={{ overflowWrap: 'anywhere' }}>{text}</span><span aria-hidden style={{ color: accent }}>↗</span>
        </button>)}
      </div>}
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
  onFollowUp: (text: string) => void
}

export function Conversation({ turns, pending, reconnecting, onPreview, onEdit, onRecall, onFollowUp }: Props) {
  const [editing, setEditing] = useState<string>()
  const [showJump, setShowJump] = useState(false)
  const [activeTurnId, setActiveTurnId] = useState<string>()
  const [outlineViewport] = useState(() => typeof matchMedia === 'function'
    ? matchMedia('screen and (min-width: 1200px)') : undefined)
  const [outlineFits, setOutlineFits] = useState(outlineViewport?.matches ?? false)
  const thread = useRef<HTMLDivElement>(null)
  const messages = useRef<HTMLDivElement>(null)
  const followsLatest = useRef(true)
  const jumpVisible = useRef(false)
  const highlightedTurn = useRef<string>(undefined)
  const scrollFrame = useRef<number>(undefined)
  const jumpTimer = useRef<number>(undefined)
  const task = turns.at(-1)?.task
  const editingTurn = turns.some((turn) => turn.task.id === editing)
  const hasTurns = turns.length > 0
  const showOutline = turns.length >= 2 && outlineFits

  useEffect(() => {
    if (!outlineViewport) return
    const update = () => setOutlineFits(outlineViewport.matches)
    outlineViewport.addEventListener('change', update)
    update()
    return () => outlineViewport.removeEventListener('change', update)
  }, [outlineViewport])

  const checkJump = useCallback(() => {
    if (scrollFrame.current !== undefined) return
    scrollFrame.current = requestAnimationFrame(() => {
      scrollFrame.current = undefined
      const element = thread.current
      if (!element || jumpTimer.current !== undefined) return
      const visible = shouldShowScrollToLatest(element, followsLatest.current, jumpVisible.current)
      if (visible !== jumpVisible.current) {
        jumpVisible.current = visible
        setShowJump(visible)
      }
      if (!outlineViewport?.matches || (messages.current?.childElementCount ?? 0) < 2) return
      const articles = Array.from(element.querySelectorAll<HTMLElement>('[data-turn-id]'))
      const { scrollTop, clientHeight, scrollHeight } = element
      const origin = element.getBoundingClientRect().top - scrollTop
      const index = scrollTop + clientHeight >= scrollHeight - 4 ? articles.length - 1
        : activeTurnIndex(articles.map((article) => article.getBoundingClientRect().top - origin), scrollTop + 96)
      const id = articles[index]?.dataset.turnId
      if (id !== highlightedTurn.current) {
        highlightedTurn.current = id
        setActiveTurnId(id)
      }
    })
  }, [outlineViewport])

  const jumpToTurn = useCallback((taskId: string) => {
    const element = thread.current
    const article = element?.querySelector<HTMLElement>(`[data-turn-id="${CSS.escape(taskId)}"]`)
    if (!element || !article) return
    window.clearTimeout(jumpTimer.current)
    jumpTimer.current = undefined
    const top = article.getBoundingClientRect().top - element.getBoundingClientRect().top + element.scrollTop - 12
    element.scrollTo({ top, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
    checkJump()
  }, [checkJump])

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
    <div className={showOutline ? 'chat-main has-outline' : 'chat-main'}
      style={{ display: 'grid', minWidth: 0, minHeight: 0,
        gridTemplateColumns: showOutline ? '176px minmax(0, 1fr)' : 'minmax(0, 1fr)' }}>
      {showOutline && <TurnOutline turns={turns} activeId={activeTurnId ?? turns[0]?.task.id} onJump={jumpToTurn} />}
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
            {turns.map((turn) => <article className="turn" key={turn.task.id} data-turn-id={turn.task.id}>
              <UserMessage turn={turn} pending={pending} editing={editing === turn.task.id}
                blocked={active(task) && task?.id !== turn.task.id}
                onToggle={(open) => setEditing(open ? turn.task.id : undefined)} onEdit={onEdit} onRecall={onRecall} />
              <AssistantMessage task={turn.task} onPreview={onPreview} reconnecting={reconnecting.has(turn.task.id)}
                isLatest={turn.task.id === task?.id} pending={pending} onFollowUp={onFollowUp} />
            </article>)}
          </div>}
        </div>
        {hasTurns && showJump && <button type="button" className="scroll-to-latest" aria-label="回到底部最新消息"
          onClick={jumpToLatest}><HistoryIcon name="chevron" /><span>回到底部</span></button>}
      </div>
    </div>
  )
}
