import Button from 'antd/es/button'
import { useRef, useState, type FormEvent } from 'react'
import { useVoiceInput } from '../hooks/use-voice-input'
import { demoMode } from '../lib/api'
import { active } from '../lib/history'
import type { Availability, Draft, DraftFile, ResearchTask } from '../types'

const QUESTION_LIMIT = 6000
const researchExamples = [
  { label: '梳理行业热点', question: '梳理近 30 天中国新能源汽车行业的主要动态，按时间列出关键事件，并分析它们对市场的影响。' },
  { label: '对比竞品功能', question: '对比三款主流 AI 搜索产品的检索方式、引用能力和定价，用表格总结各自适合的场景。' },
  { label: '分析销售趋势', question: '根据业务数据库或我上传的销售表，分析最近一个完整季度的月度销售趋势和主要变化，列出关键数据。' },
  { label: '提炼附件要点', question: '阅读我上传的文件，提炼主要结论、关键数据和待核实的问题，并整理成一份简短研报。' },
]

type Props = {
  task?: ResearchTask
  draft?: Draft
  availability?: Availability
  autoFocus: boolean
  submitting: boolean
  cancelling: boolean
  error: string
  onSubmit: (question: string, files: DraftFile[]) => Promise<boolean>
  onCancel: () => void
}

export function Composer({ task, draft, availability, autoFocus, submitting, cancelling, error, onSubmit, onCancel }: Props) {
  const [question, setQuestion] = useState(draft?.question ?? '')
  const voice = useVoiceInput(setQuestion, QUESTION_LIMIT, demoMode)
  const [files, setFiles] = useState<DraftFile[]>(draft?.files ?? [])
  const fileInput = useRef<HTMLInputElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const running = active(task)
  const busy = submitting || running || cancelling
  const canSend = !voice.active && !!question.trim() && !busy && availability?.deepseek
  const sendLabel = task ? '提交追问' : '发送问题'
  const voiceStatus = {
    idle: '',
    starting: '正在连接麦克风…',
    listening: '正在听，文字会实时显示。',
    stopping: '正在完成转写…',
  }[voice.phase]

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSend) return
    voice.cancel()
    if (await onSubmit(question.trim(), files)) {
      setQuestion('')
      setFiles([])
    }
  }

  return (
    <div className="composer-area">
      {!task && <div className="research-examples" role="group" aria-label="研究示例">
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
      <form className="composer" onSubmit={send}>
        <label htmlFor="question" className="sr-only">研究问题</label>
        <textarea ref={textarea} autoFocus={autoFocus} id="question" value={question} rows={3} maxLength={QUESTION_LIMIT} required
          placeholder={task ? '继续追问，可注明资料来源和时间范围…' : '输入研究问题，可注明资料来源和时间范围…'}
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
          <div className="send-actions">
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
            {running ? (
              <Button className="send" type="primary" htmlType="button" onClick={onCancel}
                aria-label="中止任务" title="中止任务" disabled={submitting} loading={cancelling}
                icon={<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                  <rect x="1" y="1" width="12" height="12" rx="2" fill="currentColor" />
                </svg>} />
            ) : (
              <Button className="send" type="primary" htmlType="submit" disabled={!canSend}
                aria-label={sendLabel} title={sendLabel}>
                <span aria-hidden>↑</span>
              </Button>
            )}
          </div>
        </div>
        {(voice.error || voiceStatus) && <p id="voice-status" className={voice.error ? 'notice' : 'voice-status'}
          role={voice.error ? 'alert' : 'status'}>{voice.error || voiceStatus}</p>}
      </form>
      {availability && !availability.deepseek && <p className="notice">配置 DeepSeek API 密钥后即可提交任务。</p>}
      {error && <p className="notice" role="alert">{error}</p>}
    </div>
  )
}
