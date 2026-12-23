import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Composer, type ComposerHandle } from './components/Composer'
import type { PaletteView } from './components/CommandPalette'
import { Conversation } from './components/Conversation'
import { EmptyState } from './components/EmptyState'
import { ErrorBoundary } from './components/ErrorBoundary'
import { ReportPreview } from './components/ReportPreview'
import { Sidebar } from './components/Sidebar'
import { TaskConnection } from './components/TaskConnection'
import { Toast } from './components/Toast'
import { WorkbenchHeader } from './components/WorkbenchHeader'
import { useActiveQueue } from './hooks/useActiveQueue'
import { useHealth } from './hooks/useHealth'
import { useTasks } from './hooks/useTasks'
import { useTheme } from './hooks/useTheme'
import { useToasts } from './hooks/useToasts'
import { useWorkbenchShortcuts } from './hooks/useWorkbenchShortcuts'
import { cancelTask, demoMode } from './lib/api'
import { active } from './lib/history'
import { changeModel, fetchModels, type ModelInput } from './lib/models'
import { DEFAULT_REPLY_STYLE, normalizeReplyStyle, type ReplyStyle } from './lib/reply-styles'
import type { Draft, DraftFile, ModelList, ResearchTask, Turn } from './types'

const disconnectMessage = '与后端连接中断，正在重连…'
const replyStyleKey = 'research-assistant.reply-style.v1'

const DailyNews = lazy(() => import('./components/DailyNews').then(({ DailyNews }) => ({ default: DailyNews })))
const CommandPalette = lazy(() => import('./components/CommandPalette').then(({ CommandPalette }) => ({ default: CommandPalette })))
const TaskQueue = lazy(() => import('./components/TaskQueue').then(({ TaskQueue }) => ({ default: TaskQueue })))
const SourceStatusPanel = lazy(() => import('./components/SourceStatusPanel').then(({ SourceStatusPanel }) => ({ default: SourceStatusPanel })))

export function App() {
  const { dark, toggleTheme } = useTheme()
  const { status, availability, sources, configuration, refreshSources, queueSignal, usage } = useHealth()
  const { items: notifications, notify, dismiss } = useToasts()
  const previousStatus = useRef(status)
  const [modelList, setModelList] = useState<ModelList>()
  const [modelError, setModelError] = useState('')
  const model = modelList?.models.find((item) => item.id === modelList.default)
  const [replyStyle, setReplyStyle] = useState(() => {
    try { return normalizeReplyStyle(localStorage.getItem(replyStyleKey)) }
    catch { return DEFAULT_REPLY_STYLE }
  })
  const {
    history, historyStatus, storageError, error, turns, task,
    canLoadMore, loadingMore, loadMoreHistory, pendingConversation, detailError,
    select, ensureConversation, manage, submit, submitting, cancel, cancelling, recall, updateTask,
  } = useTasks(replyStyle, model?.id)
  const contextUsage = [...turns].reverse().find(({ task }) => task.state === 'completed' && task.usage)?.task.usage
    ?? (demoMode ? { input_tokens: 26000, output_tokens: 2160 } : undefined)
  const [draftKey, setDraftKey] = useState(0)
  const [draft, setDraft] = useState<Draft>()
  const [selection, setSelection] = useState<{ id: string; latest?: string }>()
  const [dailyOpen, setDailyOpen] = useState(false)
  const [workbenchPanel, setWorkbenchPanel] = useState<PaletteView | 'queue' | 'sources'>()
  const activeTasks = history.conversations.flatMap((item) => item.turns.filter((turn) => active(turn.task)).map(({ task }) => task))
  const queue = useActiveQueue(activeTasks.map(({ id, state }) => id + ':' + state).join(','), workbenchPanel === 'queue', queueSignal)
  const chatPanel = useRef<HTMLElement>(null)
  const reportPanel = useRef<HTMLElement>(null)
  const themeButton = useRef<HTMLButtonElement>(null)
  const composer = useRef<ComposerHandle>(null)
  const currentConversation = history.conversations.find((item) => item.id === history.selected)
  const latest = pendingConversation ? undefined : [...turns].reverse().find((turn) => turn.task.state === 'completed')?.task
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

  useEffect(() => {
    const previous = previousStatus.current
    previousStatus.current = status
    if (previous === status) return
    if (status === 'offline') notify({ key: 'health:offline', message: disconnectMessage, urgent: true })
    if (previous === 'offline' && status === 'online') notify({ key: 'health:online', message: '后端连接已恢复' })
  }, [notify, status])

  useEffect(() => {
    const controller = new AbortController()
    void fetchModels(controller.signal).then((catalog) => {
      if (!controller.signal.aborted) setModelList(catalog)
    }).catch(() => {
      if (!controller.signal.aborted) setModelError('无法读取模型列表')
    })
    return () => controller.abort()
  }, [])

  const reportTaskUpdate = useCallback((next: ResearchTask) => {
    updateTask(next)
    if (next.state === 'completed' || next.state === 'failed') {
      const urgent = next.state === 'failed'
      const message = urgent ? next.events.at(-1)?.message || '研报任务失败' : '研报已生成'
      notify({ key: `task:${next.id}:${next.state}`, message, urgent, sessionId: next.session_id })
    }
  }, [notify, updateTask])

  const reportDailyFailure = useCallback((message: string) => {
    notify({ key: 'daily:fetch-failed', message, urgent: true })
  }, [notify])

  useWorkbenchShortcuts(workbenchPanel, setWorkbenchPanel)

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

  const preview = useCallback((next: ResearchTask) => {
    setSelection({ id: next.id, latest: latest?.id })
    if (reportPanel.current && reportPanel.current.getBoundingClientRect().top >= window.innerHeight) {
      reportPanel.current.scrollIntoView({ block: 'start' })
    }
  }, [latest?.id])

  function changeReplyStyle(style: ReplyStyle) {
    setReplyStyle(style)
    try { localStorage.setItem(replyStyleKey, style) }
    catch { /* The current selection still applies when storage is unavailable. */ }
  }

  const openSettings = () => setWorkbenchPanel('settings')

  async function updateModels(path: string, payload?: ModelInput | { id: string }) {
    const updated = await changeModel(path, payload)
    setModelList(updated)
    setModelList(await fetchModels().catch(() => updated))
    setModelError('')
  }

  const selectModel = (id: string) => updateModels('/default', { id })

  return (
    <>
      <a className="skip-link" href="#question">跳到输入框</a>
      {historyStatus !== 'loading' && activeTasks.map((task) => <TaskConnection key={task.id} task={task} onUpdate={reportTaskUpdate} />)}
      <WorkbenchHeader status={status} usage={usage} dark={dark} toggleTheme={toggleTheme} themeButton={themeButton}
        onCommands={() => setWorkbenchPanel('commands')} />
      {status === 'offline' && <div className="connection-banner">{disconnectMessage}</div>}
      <main className={dailyOpen ? 'workspace workspace-daily' : 'workspace'}>
        <ErrorBoundary resetKey={history.selected} fallback={(retry) => <aside className="history" aria-label="工作台侧栏">
          <EmptyState className="pane-error" role="alert" description="会话历史暂时无法显示"
            action={{ label: '重试会话历史', run: retry }} />
        </aside>}>
          <Sidebar history={history} historyStatus={historyStatus} storageError={storageError}
            canLoadMore={canLoadMore} loadingMore={loadingMore} onLoadMore={() => void loadMoreHistory()}
            submitting={submitting || cancelling} dailyOpen={dailyOpen} taskCount={queue.tasks?.length ?? 0} sources={sources}
            onOpenQueue={() => setWorkbenchPanel('queue')}
            onOpenSources={() => setWorkbenchPanel('sources')}
            onSettings={openSettings}
            onSelect={(id) => { setDailyOpen(false); selectConversation(id) }}
            onToggleDaily={toggleDaily}
            catalogDisabled={submitting || cancelling || pendingConversation || active(task)}
            onAddUpload={(upload) => {
              if (!composer.current?.attachFromCatalog({ name: upload.name, catalogUploadId: upload.upload_id })) return false
              setDailyOpen(false)
              return true
            }}
            onManage={async (item, changes) => {
              await manage(item, changes)
              if (!changes && item.id === history.selected) selectConversation(null)
            }} />
        </ErrorBoundary>
        <section ref={chatPanel} className="chat" aria-label="研究对话" tabIndex={-1}>
          {pendingConversation ? <p className="notice" role="status">{detailError || '正在读取会话…'}</p>
            : <Conversation key={history.selected} turns={turns} onPreview={preview} pending={submitting || cancelling}
              onEdit={(turn, value) => send(value, [], turn)} onRecall={withdraw} />}
          <Composer key={draftKey} ref={composer} draft={draft} autoFocus={draftKey > 0} task={task}
            availability={model && status === 'online' ? { deepseek: model.has_key } : availability}
            submitting={submitting || pendingConversation} cancelling={cancelling} error={error}
            modelSwitch={{ model, models: modelList?.models, contextUsage, usage, error: modelError,
              onSelectModel: selectModel, onManageModels: openSettings }}
            onSubmit={send} onCancel={cancel} onOpenTemplates={() => setWorkbenchPanel('templates')}
            attachmentHistory={demoMode || currentConversation?.fromServer ? turns : undefined} />
        </section>
        <ErrorBoundary resetKey={report} fallback={(retry) => <aside className="report" aria-label="研报预览" ref={reportPanel}>
          <EmptyState className="pane-error" role="alert" description="研报预览暂时无法显示"
            action={{ label: '重试研报预览', run: retry }} />
        </aside>}>
          <ReportPreview ref={reportPanel} report={report} />
        </ErrorBoundary>
        {dailyOpen && <Suspense fallback={<section className="daily-page" role="status">正在加载 AI 日报…</section>}>
          <DailyNews onFetchFailed={reportDailyFailure} />
        </Suspense>}
      </main>
      {workbenchPanel && workbenchPanel !== 'queue' && workbenchPanel !== 'sources' && <Suspense fallback={null}>
        <CommandPalette conversations={history.conversations} current={pendingConversation ? undefined : currentConversation} dark={dark}
          initialView={workbenchPanel} configuration={configuration} replyStyle={replyStyle} onReplyStyleChange={changeReplyStyle}
          modelSettings={{ catalog: modelList, error: modelError, onSelect: selectModel,
            onSave: (value) => updateModels('', value), onDelete: (id) => updateModels(`/${encodeURIComponent(id)}`) }}
          canApplyTemplate={!submitting && !cancelling && !pendingConversation && !active(task)}
          onApplyTemplate={(question) => {
            if (!composer.current?.applyTemplate(question)) return false
            setDailyOpen(false)
            return true
          }}
          busy={submitting || cancelling} onClose={() => setWorkbenchPanel(undefined)} onDaily={() => setDailyOpen(true)}
          onTheme={() => themeButton.current?.click()} onSelect={(id) => {
            setDailyOpen(false)
            if (id === null || id !== history.selected) selectConversation(id)
          }} />
      </Suspense>}
      {workbenchPanel === 'queue' && <Suspense fallback={null}>
        <TaskQueue tasks={queue.tasks} failed={queue.failed} onClose={() => setWorkbenchPanel(undefined)}
          onCancelTask={async (id) => { updateTask(await cancelTask(id)); queue.refreshQueue() }}
          onSelect={async (id, signal) => {
            if (!await ensureConversation(id, signal) || signal.aborted) return false
            setDailyOpen(false)
            if (id !== history.selected) selectConversation(id)
            return true
          }} />
      </Suspense>}
      {workbenchPanel === 'sources' && <Suspense fallback={null}>
        <SourceStatusPanel sources={sources} onRefresh={refreshSources} onClose={() => setWorkbenchPanel(undefined)} />
      </Suspense>}
      <Toast items={notifications} onDismiss={dismiss} onOpenConversation={(id) => {
        setDailyOpen(false)
        if (id !== history.selected) selectConversation(id)
        requestAnimationFrame(() => chatPanel.current?.focus())
      }} />
    </>
  )
}
