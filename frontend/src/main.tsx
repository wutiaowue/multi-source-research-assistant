import Button from 'antd/es/button'
import ConfigProvider from 'antd/es/config-provider'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkReportFields } from './report-format'
import { useVoiceInput } from './use-voice-input'
import './styles.css'

const sources = [
  { key: 'web', name: '公开资料', vendor: 'Tavily' },
  { key: 'database', name: '业务数据库', vendor: 'MySQL' },
  { key: 'knowledge', name: '知识库', vendor: 'RAGFlow' },
] as const

const researchExamples = [
  { label: '梳理行业热点', question: '梳理近 30 天中国新能源汽车行业的主要动态，按时间列出关键事件，并分析它们对市场的影响。' },
  { label: '对比竞品功能', question: '对比三款主流 AI 搜索产品的检索方式、引用能力和定价，用表格总结各自适合的场景。' },
  { label: '分析销售趋势', question: '根据业务数据库或我上传的销售表，分析最近一个完整季度的月度销售趋势和主要变化，列出关键数据。' },
  { label: '提炼附件要点', question: '阅读我上传的文件，提炼主要结论、关键数据和待核实的问题，并整理成一份简短研报。' },
]

const demoMode = import.meta.env.MODE === 'demo'
const QUESTION_LIMIT = 6000
const HISTORY_KEY = demoMode ? 'research-assistant.demo.conversations.v1' : 'research-assistant.conversations.v1'
const request = demoMode
  ? async (path: string, options?: RequestInit) => (await import('./demo')).demoRequest(path, options)
  : fetch

type Availability = Record<string, boolean>
type Status = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed'
export type ResearchTask = {
  id: string
  session_id: string
  state: Status
  events: { kind: string; message: string }[]
  markdown: string
  files: string[]
  evidence?: Record<string, { url: string; label: string }>
}
type Turn = { question: string; timeRange?: string; attachments: string[]; task: ResearchTask }
type Conversation = { id: string; turns: Turn[] }
type History = { conversations: Conversation[]; selected: string | null }

function mergeHistory(current: History, saved: Conversation[]): History {
  const older = new Map(current.conversations.map((item) => [item.id, item.turns]))
  const conversations = saved.map((item) => {
    const byId = new Map(older.get(item.id)?.map((turn) => [turn.task.id, turn]))
    older.delete(item.id)
    const turns = item.turns.map((turn) => {
      const cached = byId.get(turn.task.id)
      byId.delete(turn.task.id)
      return cached && active(turn.task) && cached.task.events.length > turn.task.events.length ? cached : turn
    })
    return { ...item, turns: [...turns, ...byId.values()] }
  })
  conversations.push(...Array.from(older, ([id, turns]) => ({ id, turns })))
  return { ...current, conversations }
}

const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}
const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'

function suggestedTimeRange(question: string) {
  const ranges = Array.from(question.matchAll(
    /(?:最近|过去|近)\s*(?:\d+|[一二两三四五六七八九十]+)\s*(?:个\s*)?(?:完整\s*)?(?:天|周|月|季度|年)|[上本]个?(?:完整)?(?:月|周|季度|年)|\d{4}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?|\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?|\b\d{4}-\d{2}(?:-\d{2})?\b/g,
  ))
  if (ranges.length === 1) return ranges[0][0]
  if (ranges.length === 2) {
    const [start, end] = ranges
    const separator = question.slice(start.index + start[0].length, end.index)
    if (/^\s*(?:至|到|~|～|—|–)\s*$/.test(separator)) return `${start[0]} 至 ${end[0]}`
  }
  return ''
}

function loadHistory(): History {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? 'null') as History | null
    if (saved && Array.isArray(saved.conversations)) return saved
  } catch {
    // Storage may be disabled or contain an unreadable snapshot.
  }
  return { conversations: [], selected: null }
}

class RequestError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new RequestError(typeof data?.detail === 'string' ? data.detail : `请求失败（${response.status}）`, response.status)
  }
  return response.json()
}

function reportSummary(markdown: string) {
  const lines = markdown.split('\n')
  const label = /^(?:#{1,6}\s+|\*\*)?(?:总结|结论|摘要|核心发现|关键发现)(?:\*\*)?\s*[:：]?(?:\*\*)?\s*/
  const conclusion = [...lines].reverse().findIndex((line) => label.test(line.trim()))
  const content = conclusion >= 0 ? lines.slice(lines.length - conclusion - 1) : lines
  if (conclusion >= 0) content[0] = content[0].trim().replace(label, '')
  const paragraphs = content.map((line) => line.trim()).filter((line) => line && !/^(#|\||```|[-*_]{3,}$)/.test(line))
  const text = paragraphs.slice(0, conclusion >= 0 ? 3 : 2).join('\n\n')
  const points = Array.from(text)
  return points.length > 320 ? `${points.slice(0, 320).join('')}…` : text
}

function TaskConnection({ task, onUpdate }: { task: ResearchTask; onUpdate: (task: ResearchTask) => void }) {
  const { id } = task
  useEffect(() => {
    const wsUrl = new URL(`/ws/${id}`, window.location.href)
    wsUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const socket = demoMode ? undefined : new WebSocket(wsUrl)
    const controller = new AbortController()
    let timer: number | undefined
    let finished = false

    function receive(next: ResearchTask) {
      if (controller.signal.aborted) return
      finished = !active(next)
      onUpdate(next)
    }

    async function poll() {
      try {
        const result = await request(`/api/tasks/${id}`, { signal: controller.signal }).then(readResponse<ResearchTask>)
        receive(result)
      } catch (error) {
        if (controller.signal.aborted) return
        if (error instanceof RequestError && error.status === 404) {
          const message = demoMode ? '页面已刷新，本次演示已结束。' : '服务已重启，无法恢复这次执行。'
          receive({ ...task, state: 'failed', events: [...task.events, { kind: 'failed', message }] })
        }
      }
      if (!controller.signal.aborted && !finished) timer = window.setTimeout(poll, demoMode ? 400 : 2500)
    }

    if (socket) {
      socket.onmessage = (event) => receive(JSON.parse(event.data) as ResearchTask)
      socket.onclose = () => { if (!controller.signal.aborted && !finished) void poll() }
    } else {
      void poll()
    }
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [id, onUpdate])

  return null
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

function App() {
  const [history, setHistory] = useState(loadHistory)
  const [availability, setAvailability] = useState<Availability>()
  const [selectedSources, setSelectedSources] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const voice = useVoiceInput(setQuestion, QUESTION_LIMIT, demoMode)
  const [confirmingPlan, setConfirmingPlan] = useState(false)
  const [timeOverride, setTimeOverride] = useState<string | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [reportId, setReportId] = useState<string>()
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState('')
  const [storageError, setStorageError] = useState(false)
  const [historyStatus, setHistoryStatus] = useState<'loading' | 'ready' | 'failed'>(demoMode ? 'ready' : 'loading')
  const [historyOpen, setHistoryOpen] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const planHeading = useRef<HTMLHeadingElement>(null)
  const thread = useRef<HTMLDivElement>(null)
  const reportPanel = useRef<HTMLElement>(null)
  const conversation = history.conversations.find((item) => item.id === history.selected)
  const turns = conversation?.turns ?? []
  const task = turns.at(-1)?.task
  const report = turns.find((turn) => turn.task.id === reportId && turn.task.state === 'completed')?.task
    ?? [...turns].reverse().find((turn) => turn.task.state === 'completed')?.task
  const busy = submitting || active(task)
  const planTimeRange = confirmingPlan ? timeOverride ?? suggestedTimeRange(question) : ''
  const voiceStatus = {
    idle: '',
    starting: '正在连接麦克风…',
    listening: '正在听，文字会实时显示。',
    stopping: '正在完成转写…',
  }[voice.phase]

  const updateTask = useRef((next: ResearchTask) => {
    setHistory((current) => ({
      ...current,
      conversations: current.conversations.map((item) => item.id !== next.session_id ? item : {
        ...item,
        turns: item.turns.map((turn) => turn.task.id !== next.id || !active(turn.task) ? turn : { ...turn, task: next }),
      }),
    }))
  }).current

  useEffect(() => {
    try {
      const browserHistory = demoMode ? history : {
        selected: history.selected,
        conversations: history.conversations.flatMap((item) => {
          const turns = item.turns.filter((turn) => turn.task.evidence === undefined)
          return turns.length ? [{ ...item, turns }] : []
        }),
      }
      localStorage.setItem(HISTORY_KEY, JSON.stringify(browserHistory))
      setStorageError(false)
    } catch {
      setStorageError(true)
    }
  }, [history])

  useEffect(() => {
    if (demoMode) return
    const controller = new AbortController()
    request('/api/history', { signal: controller.signal })
      .then(readResponse<{ conversations: Conversation[] }>)
      .then(({ conversations }) => {
        setHistory((current) => mergeHistory(current, conversations))
        setHistoryStatus('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setHistoryStatus('failed')
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    request('/api/health', { signal: controller.signal })
      .then(readResponse<{ services: Availability }>)
      .then(({ services }) => {
        setAvailability(services)
        setSelectedSources(sources.filter((source) => services[source.key]).map((source) => source.key))
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '无法连接后端')
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [history.selected, turns.length, task?.state])

  useEffect(() => {
    if (confirmingPlan) planHeading.current?.focus()
  }, [confirmingPlan])

  function selectConversation(id: string | null) {
    voice.cancel()
    setHistory((current) => ({ ...current, selected: id }))
    setQuestion('')
    setConfirmingPlan(false)
    setTimeOverride(null)
    setFiles([])
    setReportId(undefined)
    setError('')
    setHistoryOpen(false)
    if (fileInput.current) fileInput.current.value = ''
    textarea.current?.focus()
  }

  function reviewPlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (confirmingPlan || voice.active || !question.trim() || busy || !availability?.deepseek) return
    voice.cancel()
    setError('')
    setConfirmingPlan(true)
  }

  async function executePlan() {
    const prompt = question.trim()
    if (!confirmingPlan || !prompt || busy || !availability?.deepseek) return
    const scope = planTimeRange.trim()
    setSubmitting(true)
    setError('')
    const body = new FormData()
    body.append('question', prompt)
    if (scope) body.append('time_range', scope)
    selectedSources.forEach((source) => body.append('sources', source))
    files.forEach((file) => body.append('files', file))
    if (conversation) body.append('session_id', conversation.id)
    try {
      const result = await request('/api/tasks', { method: 'POST', body }).then(readResponse<ResearchTask>)
      const turn = { question: prompt, timeRange: scope, attachments: files.map((file) => file.name), task: result }
      setHistory((current) => {
        const previous = current.conversations.find((item) => item.id === result.session_id)
        return {
          selected: result.session_id,
          conversations: [
            { id: result.session_id, turns: [...(previous?.turns ?? []), turn] },
            ...current.conversations.filter((item) => item.id !== result.session_id),
          ],
        }
      })
      setQuestion('')
      setConfirmingPlan(false)
      setTimeOverride(null)
      setFiles([])
      setReportId(undefined)
      if (fileInput.current) fileInput.current.value = ''
    } catch (reason) {
      setError(reason instanceof RequestError && reason.status === 404 && conversation
        ? '后端已重启，历史研报仍可查看。请新建会话继续研究。'
        : reason instanceof Error ? reason.message : '提交失败')
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel() {
    if (!task || cancelling) return
    setCancelling(true)
    setError('')
    try {
      const result = await request(`/api/tasks/${task.id}/cancel`, { method: 'POST' }).then(readResponse<ResearchTask>)
      updateTask(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消失败')
    } finally {
      setCancelling(false)
    }
  }

  function preview(next: ResearchTask) {
    setReportId(next.id)
    if (reportPanel.current && reportPanel.current.getBoundingClientRect().top >= window.innerHeight) {
      reportPanel.current.scrollIntoView({ block: 'start' })
    }
  }

  return (
    <ConfigProvider theme={{ token: { colorPrimary: '#174a3c', borderRadius: 8, fontFamily: 'inherit' } }}>
      {historyStatus !== 'loading' && history.conversations.map(({ turns: taskTurns }) => {
        const latest = taskTurns.at(-1)?.task
        return latest && active(latest) && <TaskConnection key={latest.id} task={latest} onUpdate={updateTask} />
      })}
      <header className="masthead">
        <div className="brand"><span className="mark" aria-hidden>◈</span> 多源研报助手</div>
        <span className="connection" role="status">
          <span className={availability ? 'connected dot' : 'dot'} aria-hidden />
          {demoMode ? '在线演示 · 样例数据' : availability ? '后端已连接' : '等待后端'}
        </span>
      </header>
      <main className={demoMode ? 'workspace demo-workspace' : 'workspace'}>
        <aside className="history" aria-label="会话管理">
          <div className="history-actions">
            <Button className="new-chat" onClick={() => selectConversation(null)} disabled={submitting} block>
              <span className="plus" aria-hidden>＋</span> 新建会话
            </Button>
            <button type="button" className="history-toggle" aria-expanded={historyOpen} aria-controls="history-list"
              onClick={() => setHistoryOpen(!historyOpen)}>会话历史 <span aria-hidden>{historyOpen ? '−' : '＋'}</span></button>
          </div>
          <nav id="history-list" className={historyOpen ? 'history-list open' : 'history-list'} aria-label="会话历史">
            <h2>会话历史</h2>
            {historyStatus === 'loading' && <p className="muted" role="status">正在读取会话历史…</p>}
            {historyStatus === 'ready' && history.conversations.length === 0 && <p className="muted">暂无会话</p>}
            {history.conversations.map((item) => {
              const title = item.turns[0]?.question ?? '研究会话'
              return <button key={item.id} type="button" title={title} className="history-item"
                aria-current={item.id === history.selected ? 'true' : undefined} disabled={submitting}
                onClick={() => selectConversation(item.id)}>
                <span className="history-icon" aria-hidden>▤</span><span>{title}</span>
                {active(item.turns.at(-1)?.task) && <span className="busy-dot" aria-label="正在调研" />}
              </button>
            })}
            {storageError && <p className="notice" role="status">浏览器无法保存会话历史。</p>}
            {historyStatus === 'failed' && <p className="notice" role="status">无法读取服务端历史，请刷新重试。</p>}
          </nav>
        </aside>

        <section className="chat" aria-label="研究对话">
          <div className="thread" ref={thread}>
            {turns.length === 0 ? <div className="welcome">
              <span className="mark welcome-mark" aria-label="多源研报助手标志" role="img">◈</span>
              <h1>我们要研究什么？</h1>
            </div> : <div className="turns">
              {turns.map((turn) => <ConversationTurn key={turn.task.id} turn={turn} onPreview={preview} />)}
            </div>}
          </div>
          <div className="composer-area">
            {turns.length === 0 && !confirmingPlan && <div className="research-examples" role="group" aria-label="研究示例">
              {researchExamples.map(({ label, question: example }) => (
                <button key={label} type="button" disabled={busy} onClick={() => {
                  voice.cancel()
                  setQuestion(example)
                  textarea.current?.focus()
                }}>
                  {label} <span aria-hidden="true">↗</span>
                </button>
              ))}
            </div>}
            <form className={confirmingPlan ? 'composer research-plan' : 'composer'} onSubmit={reviewPlan}
              aria-labelledby={confirmingPlan ? 'research-plan-title' : undefined}>
              {confirmingPlan && <header className="plan-heading">
                <h2 id="research-plan-title" ref={planHeading} tabIndex={-1}>确认研究计划</h2>
                <p>确认后开始搜索，你可以先修改以下内容。</p>
              </header>}
              <label htmlFor="question" className={confirmingPlan ? 'plan-label' : 'sr-only'}>研究问题</label>
              <textarea ref={textarea} id="question" value={question} rows={3} maxLength={QUESTION_LIMIT} required
                placeholder={turns.length ? '继续追问，补充你的研究问题…' : '输入调研主题、时间范围或想回答的问题…'}
                onChange={(event) => setQuestion(event.target.value)} disabled={busy} readOnly={voice.active}
                onKeyDown={(event) => {
                  if (voice.active || event.key !== 'Enter' || event.nativeEvent.isComposing || event.keyCode === 229) return
                  if (event.altKey || event.metaKey) return
                  const input = event.currentTarget
                  if (event.ctrlKey) {
                    event.preventDefault()
                    const { selectionStart, selectionEnd, value, maxLength } = input
                    if (value.length - (selectionEnd - selectionStart) >= maxLength) return
                    input.setRangeText('\n', selectionStart, selectionEnd, 'end')
                    setQuestion(input.value)
                  } else if (!event.shiftKey) {
                    event.preventDefault()
                    if (!event.repeat && !confirmingPlan) input.form?.requestSubmit()
                  }
                }} />
              {confirmingPlan && <div className="plan-time">
                <label htmlFor="time-range" className="plan-label">时间范围</label>
                <input id="time-range" value={planTimeRange} maxLength={200} disabled={busy}
                  placeholder="例如上个完整月，或近 30 天" aria-describedby="time-range-hint"
                  onChange={(event) => setTimeOverride(event.target.value)} />
                <p id="time-range-hint">填写后以此为准。留空时沿用问题中的时间要求。</p>
              </div>}
              {files.length > 0 && <ul className="selected-files" aria-label="已选择的附件">
                {files.map((file, index) => <li key={`${file.name}-${index}`} title={file.name}>
                  <span>{file.name}</span>
                  <button type="button" disabled={busy} aria-label={`移除 ${file.name}`}
                    onClick={() => setFiles((current) => current.filter((_, i) => i !== index))}>×</button>
                </li>)}
              </ul>}
              <div className="composer-actions">
                <input ref={fileInput} id="files" type="file" multiple disabled={busy} className="sr-only" aria-label="附件" tabIndex={-1}
                  accept=".pdf,.doc,.docx,.xlsx,.md,.txt" onChange={(event) => {
                    const added = Array.from(event.target.files ?? [])
                    setFiles((current) => [...new Map([...current, ...added].map((file) => [file.name, file])).values()])
                    event.target.value = ''
                  }} />
                <button type="button" className="attachment-button" onClick={() => fileInput.current?.click()}
                  disabled={busy} title={demoMode ? '演示仅在浏览器中展示文件名' : 'PDF 和 Word 由 MinerU 云端解析'}><span aria-hidden>＋</span> 附件</button>
                <fieldset className="sources" disabled={busy}>
                  <legend className={confirmingPlan ? 'plan-label' : 'sr-only'}>资料来源</legend>
                  {sources.map((source) => <label className="source" key={source.key}
                    title={availability?.[source.key] ? source.vendor : `${source.vendor} 未配置`}>
                    <input type="checkbox" checked={selectedSources.includes(source.key)} disabled={!availability?.[source.key]}
                      onChange={(event) => setSelectedSources(event.target.checked
                        ? [...selectedSources, source.key] : selectedSources.filter((key) => key !== source.key))} />
                    <span>{source.name}</span>
                  </label>)}
                </fieldset>
                {!confirmingPlan && <div className="send-actions">
                  {active(task) && <Button onClick={cancel} loading={cancelling}>取消任务</Button>}
                  <Button className="voice-button" htmlType="button" onClick={() => voice.toggle(question)}
                    disabled={busy || (!voice.active && question.length >= QUESTION_LIMIT)}
                    type={voice.active ? 'primary' : 'default'}
                    aria-label={voice.active ? '停止语音输入' : '语音输入'}
                    aria-disabled={voice.phase === 'stopping' || undefined}
                    title={voice.active ? '停止语音输入' : '语音输入'}
                    aria-describedby={voiceStatus || voice.error ? 'voice-status' : undefined}
                    icon={<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                      strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
                      {voice.active ? <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none" />
                        : <><rect x="9" y="3" width="6" height="12" rx="3" />
                          <path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6" /></>}
                    </svg>} />
                  <Button className="send" type="primary" htmlType="submit" disabled={voice.active || !question.trim() || busy || !availability?.deepseek}
                    aria-label={turns.length ? '提交追问' : '发送问题'} title="查看研究计划">
                    <span aria-hidden>↑</span>
                  </Button>
                </div>}
              </div>
              {(voice.error || voiceStatus) && <p id="voice-status" className={voice.error ? 'notice' : 'voice-status'}
                role={voice.error ? 'alert' : 'status'}>{voice.error || voiceStatus}</p>}
              {confirmingPlan && <div className="plan-actions">
                <Button htmlType="button" disabled={submitting} onClick={() => {
                  setConfirmingPlan(false)
                  setError('')
                  textarea.current?.focus()
                }}>返回编辑</Button>
                <Button htmlType="button" type="primary" disabled={!question.trim() || busy || !availability?.deepseek}
                  loading={submitting} onClick={() => void executePlan()}>确认并执行</Button>
              </div>}
            </form>
            {availability && !availability.deepseek && <p className="notice">配置 DeepSeek API 密钥后即可提交任务。</p>}
            {error && <p className="notice" role="alert">{error}</p>}
          </div>
        </section>

        <aside className="report" aria-labelledby="report-title" ref={reportPanel}>
          <div className="report-header">
            <h2 id="report-title"><span className="report-heading-icon" aria-hidden>▤</span> 研报预览</h2>
            {report && <nav className="downloads" aria-label="下载报告">
              {demoMode ? <>
                <a href={`data:text/markdown;charset=utf-8,${encodeURIComponent(report.markdown)}`}
                  download="样例研报.md">Markdown ↓</a>
                <button type="button" onClick={() => window.print()}>另存为 PDF</button>
              </> : report.files.map((file) => <a href={`/api/tasks/${report.id}/files/${file}?session_id=${report.session_id}`} key={file}>
                {file.endsWith('.pdf') ? 'PDF ↓' : 'Markdown ↓'}</a>)}
            </nav>}
          </div>
          {report ? <div className="markdown" key={report.id}><Markdown remarkPlugins={[remarkGfm, remarkReportFields]}
            components={{ a: ({ node, children, ...props }) => {
              const citation = typeof children === 'string' ? /^(证据 \d+) · /.exec(children) : null
              if (!citation) return <a {...props}>{children}</a>
              return <a {...props} className="evidence-link" target="_blank" rel="noopener noreferrer"
                aria-label={citation.input} title={citation.input}>{citation[1]}</a>
            } }}>{report.markdown}</Markdown></div>
            : <div className="empty-report"><span className="document-icon" aria-hidden>▤</span><p>生成的研报会显示在这里</p></div>}
        </aside>
      </main>
    </ConfigProvider>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
