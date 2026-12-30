import { lazy, Suspense, useImperativeHandle, useRef, useState, type FormEvent, type Ref } from 'react'
import { useVoiceInput } from '../hooks/use-voice-input'
import { QUESTION_MAX_CHARS } from '../limits'
import { demoMode } from '../lib/api'
import { active } from '../lib/history'
import type { Availability, CatalogAttachment, Draft, DraftFile, HistoricalAttachment, ResearchTask, Turn } from '../types'
import { HistoryIcon } from './ConversationMenu'
import { ModelSwitch, type ModelSwitchProps } from './ModelSwitch'

export type ComposerHandle = {
  applyTemplate: (question: string) => boolean
  fillQuestion: (text: string) => boolean
  attachFromCatalog: (attachment: CatalogAttachment) => boolean
}

const AttachmentLibrary = lazy(() => import('./AttachmentLibrary').then(({ AttachmentLibrary }) => ({ default: AttachmentLibrary })))

type Props = {
  ref?: Ref<ComposerHandle>
  task?: ResearchTask
  draft?: Draft
  availability?: Availability
  autoFocus: boolean
  submitting: boolean
  cancelling: boolean
  error: string
  onSubmit: (question: string, files: DraftFile[]) => Promise<boolean>
  onCancel: () => void
  onOpenTemplates: () => void
  attachmentHistory?: Turn[]
  modelSwitch: ModelSwitchProps
}

export function Composer({
  ref, task, draft, availability, autoFocus, submitting, cancelling, error, onSubmit, onCancel, onOpenTemplates, attachmentHistory,
  modelSwitch,
}: Props) {
  const [question, setQuestion] = useState(draft?.question ?? '')
  const voice = useVoiceInput(setQuestion, QUESTION_MAX_CHARS, demoMode)
  const cancelVoice = voice.cancel
  const [files, setFiles] = useState<DraftFile[]>(draft?.files ?? [])
  const [libraryOpen, setLibraryOpen] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const running = active(task)
  const busy = submitting || running || cancelling
  const canSend = !voice.active && !!question.trim() && !busy && availability?.deepseek
  const sendLabel = task ? '提交追问' : '发送问题'
  const hasHistoryAttachments = attachmentHistory?.some((turn) => !active(turn.task) && turn.attachments.length > 0)
  const voiceStatus = {
    idle: '',
    starting: '正在连接麦克风…',
    listening: '正在听，文字会实时显示。',
    stopping: '正在完成转写…',
  }[voice.phase]

  useImperativeHandle(ref, () => {
    function fill(text: string, template = false) {
      const input = textarea.current
      if (busy || !input) return false
      const shouldConfirm = template ? input.value : input.value.trim() && input.value !== text
      if (shouldConfirm && !window.confirm('替换当前输入？')) return false
      cancelVoice()
      setQuestion(text.slice(0, QUESTION_MAX_CHARS))
      requestAnimationFrame(() => {
        const input = textarea.current
        if (!input) return
        input.focus()
        input.setSelectionRange(input.value.length, input.value.length)
      })
      return true
    }
    return {
      applyTemplate: (text) => fill(text, true),
      fillQuestion: (text) => fill(text),
      attachFromCatalog(attachment) {
        if (busy || files.some((file) => file.name === attachment.name)) return false
        setFiles((current) => [...current, attachment])
        return true
      },
    }
  }, [busy, cancelVoice, files])

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSend) return
    cancelVoice()
    if (await onSubmit(question.trim(), files)) {
      setQuestion('')
      setFiles([])
    }
  }

  function toggleHistoryAttachment(attachment: HistoricalAttachment) {
    setFiles((current) => {
      const matching = current.find((file) => file.name === attachment.name)
      if (!matching) return [...current, attachment]
      if ('sourceTaskId' in matching && matching.sourceTaskId === attachment.sourceTaskId) {
        return current.filter((file) => file !== matching)
      }
      return current.map((file) => file === matching ? attachment : file)
    })
  }

  return (
    <div className="composer-area">
      <button className="composer-templates" type="button" aria-haspopup="dialog" disabled={busy} onClick={onOpenTemplates}>
        <HistoryIcon name="news" />
        {task ? '研究模板' : <>从 4 个模板开始 <span aria-hidden>↗</span></>}
      </button>
      <form className="composer" onSubmit={send}>
        <label htmlFor="question" className="sr-only">研究问题</label>
        <textarea ref={textarea} autoFocus={autoFocus} id="question" value={question} rows={3} maxLength={QUESTION_MAX_CHARS} required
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
          {hasHistoryAttachments && <button type="button" className="attachment-button reuse-attachment" aria-haspopup="dialog"
            disabled={busy} onClick={() => setLibraryOpen(true)}>复用附件</button>}
          <div className="send-actions">
            <ModelSwitch {...modelSwitch} running={running} />
            <button className="voice-button" type="button" onClick={() => voice.toggle(question)}
              disabled={busy || (!voice.active && question.length >= QUESTION_MAX_CHARS)}
              aria-pressed={voice.active}
              aria-label={voice.active ? '停止语音输入' : '语音输入'}
              aria-disabled={voice.phase === 'stopping' || undefined}
              title={voice.active ? '停止语音输入' : '语音输入'}
              aria-describedby={voiceStatus || voice.error ? 'voice-status' : undefined}>
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
                {voice.active ? <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none" />
                  : <><rect x="9" y="3" width="6" height="12" rx="3" />
                    <path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6" /></>}
              </svg>
            </button>
            {running ? (
              <button className="send" type="button" onClick={onCancel}
                aria-label="中止任务" title="中止任务" disabled={submitting || cancelling} aria-busy={cancelling}>
                <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                  <rect x="1" y="1" width="12" height="12" rx="2" fill="currentColor" />
                </svg>
              </button>
            ) : (
              <button className="send" type="submit" disabled={!canSend}
                aria-label={sendLabel} title={sendLabel}>
                <span aria-hidden>↑</span>
              </button>
            )}
          </div>
        </div>
        {(voice.error || voiceStatus) && <p id="voice-status" className={voice.error ? 'notice' : 'voice-status'}
          role={voice.error ? 'alert' : 'status'}>{voice.error || voiceStatus}</p>}
      </form>
      {libraryOpen && !busy && hasHistoryAttachments && <Suspense fallback={null}>
        <AttachmentLibrary turns={attachmentHistory ?? []} selected={files} onToggle={toggleHistoryAttachment}
          onClose={() => setLibraryOpen(false)} />
      </Suspense>}
      {availability && !availability.deepseek && <p className="notice">请在工作台设置中配置当前模型的 API 密钥。</p>}
      {error && <p className="notice" role="alert">{error}</p>}
    </div>
  )
}
