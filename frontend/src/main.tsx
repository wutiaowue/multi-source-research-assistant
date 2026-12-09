import Button from 'antd/es/button'
import ConfigProvider from 'antd/es/config-provider'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkReportFields } from './report-format'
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
}
type Turn = { question: string; attachments: string[]; task: ResearchTask }
type Conversation = { id: string; turns: Turn[] }
type History = { conversations: Conversation[]; selected: string | null }

const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}
const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'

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
  const [files, setFiles] = useState<File[]>([])
  const [reportId, setReportId] = useState<string>()
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState('')
  const [storageError, setStorageError] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const thread = useRef<HTMLDivElement>(null)
  const reportPanel = useRef<HTMLElement>(null)
  const conversation = history.conversations.find((item) => item.id === history.selected)
  const turns = conversation?.turns ?? []
  const task = turns.at(-1)?.task
  const report = turns.find((turn) => turn.task.id === reportId && turn.task.state === 'completed')?.task
    ?? [...turns].reverse().find((turn) => turn.task.state === 'completed')?.task
  const busy = submitting || active(task)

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
      localStorage.setItem(HISTORY_KEY, JSON.stringify(history))
      setStorageError(false)
    } catch {
      setStorageError(true)
    }
  }, [history])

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

  function selectConversation(id: string | null) {
    setHistory((current) => ({ ...current, selected: id }))
    setQuestion('')
    setFiles([])
    setReportId(undefined)
    setError('')
    setHistoryOpen(false)
    if (fileInput.current) fileInput.current.value = ''
    textarea.current?.focus()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const prompt = question.trim()
    if (!prompt || busy || !availability?.deepseek) return
    setSubmitting(true)
    setError('')
    const body = new FormData()
    body.append('question', prompt)
    selectedSources.forEach((source) => body.append('sources', source))
    files.forEach((file) => body.append('files', file))
    if (conversation) body.append('session_id', conversation.id)
    try {
      const result = await request('/api/tasks', { method: 'POST', body }).then(readResponse<ResearchTask>)
      const turn = { question: prompt, attachments: files.map((file) => file.name), task: result }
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
      {history.conversations.map(({ turns: taskTurns }) => {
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
            {history.conversations.length === 0 && <p className="muted">暂无会话</p>}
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
            {turns.length === 0 && <div className="research-examples" role="group" aria-label="研究示例">
              {researchExamples.map(({ label, question: example }) => (
                <button key={label} type="button" disabled={busy} onClick={() => {
                  setQuestion(example)
                  textarea.current?.focus()
                }}>
                  {label} <span aria-hidden="true">↗</span>
                </button>
              ))}
            </div>}
            <form className="composer" onSubmit={submit}>
              <label htmlFor="question" className="sr-only">研究问题</label>
              <textarea ref={textarea} id="question" value={question} rows={3} maxLength={6000} required
                placeholder={turns.length ? '继续追问，补充你的研究问题…' : '输入调研主题、时间范围或想回答的问题…'}
                onChange={(event) => setQuestion(event.target.value)} disabled={busy}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || event.nativeEvent.isComposing || event.keyCode === 229) return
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
                    if (!event.repeat) input.form?.requestSubmit()
                  }
                }} />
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
                  <legend className="sr-only">资料来源</legend>
                  {sources.map((source) => <label className="source" key={source.key}
                    title={availability?.[source.key] ? source.vendor : `${source.vendor} 未配置`}>
                    <input type="checkbox" checked={selectedSources.includes(source.key)} disabled={!availability?.[source.key]}
                      onChange={(event) => setSelectedSources(event.target.checked
                        ? [...selectedSources, source.key] : selectedSources.filter((key) => key !== source.key))} />
                    <span>{source.name}</span>
                  </label>)}
                </fieldset>
                <div className="send-actions">
                  {active(task) && <Button onClick={cancel} loading={cancelling}>取消任务</Button>}
                  <Button className="send" type="primary" htmlType="submit" disabled={!question.trim() || busy || !availability?.deepseek}
                    loading={submitting} aria-label={turns.length ? '提交追问' : '发送问题'} title={turns.length ? '提交追问' : '发送问题'}>
                    <span aria-hidden>↑</span>
                  </Button>
                </div>
              </div>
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
