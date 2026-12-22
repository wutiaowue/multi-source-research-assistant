import ConfigProvider from 'antd/es/config-provider'
import theme from 'antd/es/theme'
import { useRef, useState } from 'react'
import { Composer } from './components/Composer'
import { Conversation } from './components/Conversation'
import { DailyNews } from './components/DailyNews'
import { ReportPreview } from './components/ReportPreview'
import { RobotAvatar } from './components/RobotAvatar'
import { Sidebar } from './components/Sidebar'
import { ThemeToggle } from './components/ThemeToggle'
import { TaskConnection, useTasks } from './hooks/useTasks'
import { useTheme } from './hooks/useTheme'
import { demoMode } from './lib/api'
import { active } from './lib/history'
import type { Draft, DraftFile, ResearchTask, Turn } from './types'

export function App() {
  const { dark, toggleTheme } = useTheme()
  const {
    history, historyStatus, storageError, availability, error, turns, task,
    select, manage, submit, submitting, cancel, cancelling, recall, updateTask,
  } = useTasks()
  const [draftKey, setDraftKey] = useState(0)
  const [draft, setDraft] = useState<Draft>()
  const [selection, setSelection] = useState<{ id: string; latest?: string }>()
  const [dailyOpen, setDailyOpen] = useState(false)
  const chatPanel = useRef<HTMLElement>(null)
  const reportPanel = useRef<HTMLElement>(null)
  const latest = [...turns].reverse().find((turn) => turn.task.state === 'completed')?.task
  const report = selection && selection.latest === latest?.id
    ? turns.find((turn) => turn.task.id === selection.id)?.task ?? latest
    : latest

  function selectConversation(id: string | null) {
    select(id)
    setDraft(undefined)
    setDraftKey((key) => key + 1)
    setSelection(undefined)
  }

  function toggleDaily() {
    setDailyOpen(!dailyOpen)
    if (dailyOpen) requestAnimationFrame(() => chatPanel.current?.focus({ preventScroll: true }))
  }

  async function send(question: string, files: DraftFile[], edit?: Turn) {
    const accepted = await submit(question, files, edit)
    if (accepted) setDraft(undefined)
    return accepted
  }

  async function withdraw(turn: Turn) {
    if (await recall(turn)) {
      setDraft({
        question: turn.question,
        files: turn.attachments.map((name) => ({ name, restoredFrom: turn.task.id })),
      })
      setDraftKey((key) => key + 1)
    }
  }

  function preview(next: ResearchTask) {
    setSelection({ id: next.id, latest: latest?.id })
    if (reportPanel.current && reportPanel.current.getBoundingClientRect().top >= window.innerHeight) {
      reportPanel.current.scrollIntoView({ block: 'start' })
    }
  }

  return (
    <ConfigProvider theme={{
      algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
      token: {
        colorPrimary: dark ? '#28896c' : '#174a3c', borderRadius: 8, fontFamily: 'inherit',
        ...(dark && { colorBgContainer: '#22332e', colorBorder: '#435c52', colorText: '#e4eee8' }),
      },
    }}>
      {historyStatus !== 'loading' && history.conversations.flatMap((item) => item.turns
        .filter((turn) => active(turn.task))
        .map(({ task }) => <TaskConnection key={task.id} task={task} onUpdate={updateTask} />))}
      <header className="masthead">
        <div className="brand"><RobotAvatar /> 多源研报助手</div>
        <span className="connection" role="status">
          <span className={availability ? 'connected dot' : 'dot'} aria-hidden />
          {demoMode ? '在线演示 · 样例数据' : availability ? '后端已连接' : '等待后端'}
        </span>
        <ThemeToggle dark={dark} onClick={toggleTheme} />
      </header>
      <main className={['workspace', demoMode && 'demo-workspace', dailyOpen && 'workspace-daily'].filter(Boolean).join(' ')}>
        <Sidebar history={history} historyStatus={historyStatus} storageError={storageError}
          submitting={submitting || cancelling} dailyOpen={dailyOpen}
          onSelect={(id) => { setDailyOpen(false); selectConversation(id) }}
          onToggleDaily={toggleDaily}
          onManage={async (item, changes) => {
            await manage(item, changes)
            if (!changes && item.id === history.selected) selectConversation(null)
          }} />
        <section ref={chatPanel} className="chat" aria-label="研究对话" tabIndex={-1}>
          <Conversation key={history.selected} turns={turns} onPreview={preview} pending={submitting || cancelling}
            onEdit={(turn, value) => send(value, [], turn)} onRecall={withdraw} />
          <Composer key={draftKey} draft={draft} autoFocus={draftKey > 0} task={task} availability={availability}
            submitting={submitting} cancelling={cancelling} error={error} onSubmit={send} onCancel={cancel} />
        </section>
        <ReportPreview ref={reportPanel} report={report} />
        {dailyOpen && <DailyNews />}
      </main>
    </ConfigProvider>
  )
}
