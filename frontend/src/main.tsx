import Button from 'antd/es/button'
import ConfigProvider from 'antd/es/config-provider'
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './styles.css'

const sources = [
  { key: 'web', name: '公开资料', vendor: 'Tavily', icon: '◎' },
  { key: 'database', name: '业务数据库', vendor: 'MySQL', icon: '▤' },
  { key: 'knowledge', name: '知识库', vendor: 'RAGFlow', icon: '▥' },
] as const

type Availability = Record<string, boolean>
type Status = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed'
type ResearchTask = {
  id: string
  session_id: string
  state: Status
  events: { kind: string; message: string }[]
  markdown: string
  files: string[]
}

const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}
const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'
const sample = '比较 2026 年 9 月和 10 月新能源汽车国内零售销量，核对统计口径，并生成一份月报。'

async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(typeof data?.detail === 'string' ? data.detail : `请求失败（${response.status}）`)
  }
  return response.json()
}

function App() {
  const [availability, setAvailability] = useState<Availability>()
  const [selected, setSelected] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [attachments, setAttachments] = useState<string[]>([])
  const [task, setTask] = useState<ResearchTask>()
  const [report, setReport] = useState<ResearchTask>()
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  const busy = submitting || active(task)

  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/health', { signal: controller.signal })
      .then(readResponse<{ services: Availability }>)
      .then(({ services }) => {
        setAvailability(services)
        setSelected(sources.filter((source) => services[source.key]).map((source) => source.key))
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '无法连接后端')
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!task?.id || !active(task)) return
    const taskId = task.id
    const wsUrl = new URL(`/ws/${taskId}`, window.location.href)
    wsUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const socket = new WebSocket(wsUrl)
    let timer: number | undefined
    let disposed = false
    function update(next: ResearchTask) {
      if (disposed) return
      setTask(next)
      if (next.state === 'completed') setReport(next)
      if (!active(next)) window.clearInterval(timer)
    }
    socket.onmessage = (event) => update(JSON.parse(event.data) as ResearchTask)
    socket.onclose = () => {
      if (disposed) return
      const recover = () => {
        fetch(`/api/tasks/${taskId}`).then(readResponse<ResearchTask>).then(update)
          .catch(() => { if (!disposed) setError('实时连接已断开，正在重试获取任务状态。') })
      }
      timer = window.setInterval(recover, 2500)
      recover()
    }
    return () => {
      disposed = true
      socket.close()
      window.clearInterval(timer)
    }
  }, [task?.id, task?.state === 'queued' || task?.state === 'running'])

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question.trim() || busy) return
    setSubmitting(true)
    setError('')
    const body = new FormData()
    body.append('question', question)
    selected.forEach((source) => body.append('sources', source))
    files.forEach((file) => body.append('files', file))
    if (task) body.append('session_id', task.session_id)
    try {
      const result = await fetch('/api/tasks', { method: 'POST', body }).then(readResponse<ResearchTask>)
      setTask(result)
      setAttachments((current) => [...new Set([...current, ...files.map((file) => file.name)])])
      setQuestion('')
      setFiles([])
      if (fileInput.current) fileInput.current.value = ''
      if (result.state === 'completed') setReport(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '提交失败')
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel() {
    setError('')
    try {
      const result = await fetch(`/api/tasks/${task!.id}/cancel`, { method: 'POST' })
        .then(readResponse<ResearchTask>)
      setTask(result)
      if (result.state === 'completed') setReport(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消失败')
    }
  }

  function reset() {
    setTask(undefined)
    setReport(undefined)
    setFiles([])
    setAttachments([])
    setQuestion('')
    setError('')
    if (fileInput.current) fileInput.current.value = ''
  }

  return (
    <ConfigProvider theme={{ token: { colorPrimary: '#173e35', borderRadius: 6, fontFamily: 'inherit' } }}>
      <header className="masthead">
        <div className="brand"><span className="mark" aria-hidden>◈</span> 多源研报助手</div>
        <span className="connection">
          <span className={availability ? 'connected dot' : 'dot'} aria-hidden />
          {availability ? '后端已连接' : '等待后端'}
        </span>
      </header>
      <main className="workspace">
        <section className="brief" aria-labelledby="brief-title">
          <div className="brief-heading">
            <h1 id="brief-title">研究任务</h1>
            <Button onClick={reset} disabled={busy} size="small">新建会话</Button>
          </div>
          <form onSubmit={submit}>
            <label htmlFor="question" className="field-label">你想研究什么？</label>
            <textarea id="question" value={question} rows={6} maxLength={6000} required
              placeholder="输入调研主题、时间范围和希望回答的问题…"
              onChange={(event) => setQuestion(event.target.value)} disabled={busy} />
            {!task && <button type="button" className="example" onClick={() => setQuestion(sample)}>填入一个研究示例 ↗</button>}

            <fieldset disabled={busy}>
              <legend className="field-label">资料来源</legend>
              {sources.map((source) => (
                <label className="source" key={source.key}>
                  <span className="source-icon" aria-hidden>{source.icon}</span>
                  <span><strong>{source.name}</strong><small>{source.vendor}</small></span>
                  <span className="source-toggle">
                    {!availability?.[source.key] && <small>未配置</small>}
                    <input type="checkbox" checked={selected.includes(source.key)}
                      disabled={!availability?.[source.key]} aria-label={source.name}
                      onChange={(event) => setSelected(event.target.checked
                        ? [...selected, source.key] : selected.filter((key) => key !== source.key))} />
                  </span>
                </label>
              ))}
            </fieldset>

            <div className="upload">
              <label htmlFor="files" className="field-label">附件</label>
              <input ref={fileInput} id="files" type="file" multiple disabled={busy}
                aria-describedby="cloud-attachment-note"
                accept=".pdf,.doc,.docx,.xlsx,.md,.txt" onChange={(event) => setFiles(Array.from(event.target.files ?? []))} />
              <small id="cloud-attachment-note">PDF 和 Word 由 MinerU 云端解析。</small>
              {attachments.length > 0 && <small>会话附件：{attachments.join('、')}</small>}
            </div>
            {availability && !availability.deepseek && <p className="notice">配置 DeepSeek API 密钥后即可提交任务。</p>}
            {error && <p className="notice" role="alert">{error}</p>}
            <div className="actions">
              <Button type="primary" htmlType="submit" disabled={!question.trim() || busy || !availability?.deepseek}
                loading={submitting}>{task ? '提交追问' : '开始研搜'}</Button>
              {active(task) && <Button onClick={cancel}>取消任务</Button>}
            </div>
          </form>
        </section>

        <div className="results">
          <section className="report" aria-labelledby="report-title">
            <div className="section-title">
              <h2 id="report-title">研报预览</h2>
              {report && <nav className="downloads" aria-label="下载报告">
                {report.files.map((file) => <a href={`/api/tasks/${report.id}/files/${file}`} key={file}>
                  {file.endsWith('.pdf') ? 'PDF ↓' : 'Markdown ↓'}</a>)}
              </nav>}
            </div>
            {report ? <div className="markdown"><Markdown remarkPlugins={[remarkGfm]}>{report.markdown}</Markdown></div>
              : <div className="empty"><span aria-hidden>▧</span><p>提交研究任务后，研报会显示在这里。</p></div>}
          </section>
          <section className="activity" aria-labelledby="activity-title">
            <div className="section-title">
              <h2 id="activity-title">执行进度</h2>
              {task && <span className="status" role="status">{statusText[task.state]}</span>}
            </div>
            {task ? <ol className="timeline" aria-live="polite">
              {task.events.map((event, index) => <li key={index}>{event.message}</li>)}
            </ol> : <p className="muted">还没有运行中的任务。</p>}
          </section>
        </div>
      </main>
    </ConfigProvider>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
