import { useEffect, useRef } from 'react'
import Markdown from 'react-markdown'
import { active } from '../lib/history'
import { reportSummary } from '../lib/report-format'
import type { ResearchTask, Status, Turn } from '../types'

const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}

function ConversationTurn({ turn, onPreview }: { turn: Turn; onPreview: (task: ResearchTask) => void }) {
  const { task } = turn
  const summary = task.state === 'completed' ? reportSummary(task.markdown) : ''
  return (
    <article className="turn">
      <div className="message user-message">
        <span className="message-name">你</span>
        <div className="user-bubble">
          <p>{turn.question}</p>
          {turn.timeRange && <p className="turn-time-range">时间范围 · {turn.timeRange}</p>}
          {turn.attachments.length > 0 && <ul className="sent-files" aria-label="本条消息的附件">
            {turn.attachments.map((file, index) => <li key={`${file}-${index}`}>{file}</li>)}
          </ul>}
        </div>
      </div>
      <div className="message assistant-message">
        <span className="mark assistant-mark" aria-hidden>◈</span>
        <div className="assistant-copy">
          <span className="message-name">多源研报助手</span>
          {active(task) ? <div className="progress-box" role="status">
            <div className="progress-label"><span className="busy-dot" aria-hidden />{statusText[task.state]}</div>
            <p>{task.events.at(-1)?.message || '正在等待任务开始'}</p>
          </div> : task.state === 'completed' ? <>
            <div className="chat-markdown" aria-live="polite">
              <Markdown>{summary || '研报已生成。'}</Markdown>
            </div>
            <button type="button" className="report-link" onClick={() => onPreview(task)}>查看研报 <span aria-hidden>↗</span></button>
          </> : <p className="notice" role="status">{task.events.at(-1)?.message || statusText[task.state]}</p>}
          {task.events.length > 1 && <details className="steps">
            <summary>执行进度 <span>{task.events.length} 条</span></summary>
            <ol>{task.events.map((event, index) => <li key={index}>{event.message}</li>)}</ol>
          </details>}
        </div>
      </div>
    </article>
  )
}

type Props = { turns: Turn[]; onPreview: (task: ResearchTask) => void }

export function Conversation({ turns, onPreview }: Props) {
  const thread = useRef<HTMLDivElement>(null)
  const task = turns.at(-1)?.task

  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [turns.length, task?.id, task?.state])

  return (
    <div className="thread" ref={thread}>
      {turns.length === 0 ? <div className="welcome">
        <span className="mark welcome-mark" aria-label="多源研报助手标志" role="img">◈</span>
        <h1>我们要研究什么？</h1>
      </div> : <div className="turns">
        {turns.map((turn) => <ConversationTurn key={turn.task.id} turn={turn} onPreview={onPreview} />)}
      </div>}
    </div>
  )
}
