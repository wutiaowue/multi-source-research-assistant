import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { active } from '../lib/history'
import { QUESTION_MAX_CHARS } from '../limits'
import type { Turn } from '../types'

const timeZone = 'Asia/Shanghai'
const shanghaiTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const shanghaiDate = new Intl.DateTimeFormat('zh-CN', {
  timeZone, dateStyle: 'medium', timeStyle: 'short', hourCycle: 'h23',
})
const shanghaiCalendar = new Intl.DateTimeFormat('zh-CN', {
  timeZone, year: 'numeric', month: 'numeric', day: 'numeric',
})
const shanghaiWeekday = new Intl.DateTimeFormat('zh-CN', { timeZone, weekday: 'long' })
const shanghaiMonthDay = new Intl.DateTimeFormat('zh-CN', { timeZone, month: 'long', day: 'numeric' })

function calendarDay(date: Date) {
  const { year, month, day } = Object.fromEntries(
    shanghaiCalendar.formatToParts(date).map(({ type, value }) => [type, value]),
  )
  return Date.UTC(Number(year), Number(month) - 1, Number(day))
}

function formatMessageTime(sent: Date) {
  const daysAgo = (calendarDay(new Date()) - calendarDay(sent)) / 86_400_000
  const time = shanghaiTime.format(sent)
  if (daysAgo === 0) return time
  const prefix = daysAgo > 0 && daysAgo <= 7 ? shanghaiWeekday : shanghaiMonthDay
  return `${prefix.format(sent)} ${time}`
}

type Props = {
  turn: Turn
  pending: boolean
  editing: boolean
  blocked: boolean
  onToggle: (editing: boolean) => void
  onEdit: (turn: Turn, question: string) => Promise<boolean>
  onRecall: (turn: Turn) => void
}

export function UserMessage({ turn, pending, editing, blocked, onToggle, onEdit, onRecall }: Props) {
  const [value, setValue] = useState(turn.question)
  const [feedback, setFeedback] = useState('')
  const editor = useRef<HTMLFormElement>(null)
  const sent = turn.task.sent_at ? new Date(turn.task.sent_at) : null
  const running = active(turn.task)
  const filePhases = new Map(turn.task.events.filter((event) => event.filename).map((event) => [event.filename, event.phase]))
  const canSend = !pending && !blocked && !!value.trim() && value.trim() !== turn.question

  useLayoutEffect(() => {
    if (editing) editor.current?.scrollIntoView({ block: 'center' })
  }, [editing])

  useEffect(() => {
    if (!feedback) return
    const timer = window.setTimeout(() => setFeedback(''), 1800)
    return () => window.clearTimeout(timer)
  }, [feedback])

  async function copy() {
    try {
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(turn.question)
      } else {
        // The HTTP demo may not expose the Clipboard API.
        const text = document.createElement('textarea')
        text.value = turn.question
        text.style.position = 'fixed'
        text.style.opacity = '0'
        document.body.append(text)
        try {
          text.select()
          if (!document.execCommand('copy')) throw new Error()
        } finally {
          text.remove()
        }
      }
      setFeedback('已复制')
    } catch {
      setFeedback('复制失败，请手动复制')
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (canSend && await onEdit(turn, value.trim())) onToggle(false)
  }

  return (
    <div className={editing ? 'message user-message editing' : 'message user-message'}>
      <span className="message-name">你</span>
      <div className="user-bubble">
        {editing ? <form className="message-editor" ref={editor} onSubmit={send}>
          <textarea autoFocus aria-label="编辑消息" rows={3} maxLength={QUESTION_MAX_CHARS} value={value}
            disabled={pending} onChange={(event) => setValue(event.target.value)}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return
              if (event.key === 'Escape') onToggle(false)
              if (event.key === 'Enter' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
                event.preventDefault()
                if (!event.repeat) event.currentTarget.form?.requestSubmit()
              }
            }} />
          <div className="editor-actions">
            {running && <span>发送修改后将停止原任务</span>}
            <button type="button" disabled={pending} onClick={() => onToggle(false)}>取消编辑</button>
            <button className="edit-send" type="submit" disabled={!canSend}>发送修改</button>
          </div>
        </form> : <p>{turn.question}</p>}
        {turn.timeRange && <p className="turn-time-range">时间范围 · {turn.timeRange}</p>}
        {turn.attachments.length > 0 && <ul className="sent-files" aria-label="本条消息的附件">
          {turn.attachments.map((file, index) => {
            const phase = filePhases.get(file)
            const status = phase === 'done' ? '已读取' : phase === 'failed' ? '读取失败'
              : phase === 'parsing' && running ? '读取中' : ''
            return <li key={index}>{file}{status && <span> · {status}</span>}</li>
          })}
        </ul>}
      </div>
      <div className="message-actions" role="group" aria-label="消息操作">
        <span role="status">{feedback}</span>
        {sent && Number.isFinite(sent.getTime()) &&
          <time dateTime={turn.task.sent_at} title={shanghaiDate.format(sent) + '（上海时间）'}>{formatMessageTime(sent)}</time>}
        <button type="button" aria-label="复制" title="复制" onClick={copy}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="8" y="8" width="13" height="13" rx="3" />
            <path d="M15.5 5V4.5A1.5 1.5 0 0 0 14 3H6a3 3 0 0 0-3 3v8a1.5 1.5 0 0 0 1.5 1.5H5" />
          </svg>
        </button>
        {!editing && <button type="button" aria-label="编辑" title={blocked ? '请等待当前任务结束' : '编辑'}
          disabled={pending || blocked} onClick={() => { setValue(turn.question); onToggle(true) }}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 16 16.4 3.6a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4" />
          </svg>
        </button>}
        {running && <button type="button" aria-label="撤回" title="撤回" disabled={pending}
          onClick={() => onRecall(turn)}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m9 4-6 6 6 6M3 10h11a7 7 0 0 1 7 7v3" />
          </svg>
        </button>}
      </div>
    </div>
  )
}
