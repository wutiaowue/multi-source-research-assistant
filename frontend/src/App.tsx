import ConfigProvider from 'antd/es/config-provider'
import theme from 'antd/es/theme'
import { useRef, useState } from 'react'
import { Composer } from './components/Composer'
import { Conversation } from './components/Conversation'
import { ReportPreview } from './components/ReportPreview'
import { Sidebar } from './components/Sidebar'
import { ThemeToggle } from './components/ThemeToggle'
import { TaskConnection, useTasks } from './hooks/useTasks'
import { useTheme } from './hooks/useTheme'
import { demoMode } from './lib/api'
import { active } from './lib/history'
import type { ResearchTask } from './types'

export function App() {
  const { dark, toggleTheme } = useTheme()
  const {
    history, historyStatus, storageError, availability, error, turns, task,
    select, submit, submitting, cancel, cancelling, updateTask,
  } = useTasks()
  const [draftKey, setDraftKey] = useState(0)
  const [reportId, setReportId] = useState<string>()
  const reportPanel = useRef<HTMLElement>(null)
  const report = turns.find((turn) => turn.task.id === reportId && turn.task.state === 'completed')?.task
    ?? [...turns].reverse().find((turn) => turn.task.state === 'completed')?.task

  function selectConversation(id: string | null) {
    select(id)
    setDraftKey((key) => key + 1)
    setReportId(undefined)
  }

  async function send(question: string, files: File[]) {
    const accepted = await submit(question, files)
    if (accepted) setReportId(undefined)
    return accepted
  }

  function preview(next: ResearchTask) {
    setReportId(next.id)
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
        <ThemeToggle dark={dark} onClick={toggleTheme} />
      </header>
      <main className={demoMode ? 'workspace demo-workspace' : 'workspace'}>
        <Sidebar history={history} historyStatus={historyStatus} storageError={storageError}
          submitting={submitting} onSelect={selectConversation} />
        <section className="chat" aria-label="研究对话">
          <Conversation turns={turns} onPreview={preview} />
          <Composer key={draftKey} autoFocus={draftKey > 0} task={task} availability={availability}
            submitting={submitting} cancelling={cancelling} error={error} onSubmit={send} onCancel={cancel} />
        </section>
        <ReportPreview ref={reportPanel} report={report} />
      </main>
    </ConfigProvider>
  )
}
