import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Composer, type ComposerHandle } from './components/Composer'
import type { PaletteView } from './components/CommandPalette'
import { Conversation } from './components/Conversation'
import { HistoryIcon } from './components/ConversationMenu'
import { EmptyState } from './components/EmptyState'
import { ErrorBoundary } from './components/ErrorBoundary'
import { ReportPreview } from './components/ReportPreview'
import { Sidebar } from './components/Sidebar'
import { TaskConnection } from './components/TaskConnection'
import { Toast } from './components/Toast'
import { WorkbenchHeader } from './components/WorkbenchHeader'
import { WorkspaceLayout } from './components/WorkspaceLayout'
import { useActiveQueue } from './hooks/useActiveQueue'
import { useHealth } from './hooks/useHealth'
import { useTasks } from './hooks/useTasks'
import { useToasts } from './hooks/useToasts'
import { useWorkbenchShortcuts } from './hooks/useWorkbenchShortcuts'
import { cancelTask, demoMode } from './lib/api'
import { active } from './lib/history'
import { sessionContext } from './lib/context-ring'
import { changeModel, fetchModels, type ModelInput } from './lib/models'
import { DEFAULT_REPLY_STYLE, normalizeReplyStyle, type ReplyStyle } from './lib/reply-styles'
import { parseRoute, settingsHash, type AppRoute, type SettingsSection } from './lib/route'
import type { Draft, DraftFile, ModelList, ResearchTask, Turn } from './types'

const disconnectMessage = '与后端连接中断，正在重连…'
const replyStyleKey = 'research-assistant.reply-style.v1'

const DailyNews = lazy(() => import('./components/DailyNews').then(({ DailyNews }) => ({ default: DailyNews })))
const CommandPalette = lazy(() => import('./components/CommandPalette').then(({ CommandPalette }) => ({ default: CommandPalette })))
const SettingsPage = lazy(() => import('./components/SettingsPage').then(({ SettingsPage }) => ({ default: SettingsPage })))
const TaskQueue = lazy(() => import('./components/TaskQueue').then(({ TaskQueue }) => ({ default: TaskQueue })))
const SourceStatusPanel = lazy(() => import('./components/SourceStatusPanel').then(({ SourceStatusPanel }) => ({ default: SourceStatusPanel })))

function returnToWorkspace() {
  if (window.history.length > 1 && window.history.state?.fromWorkspaceSettings) window.history.back()
  else location.replace('#/')
}

export function App() {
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
  const { tokens: contextTokens, estimated } = sessionContext(turns)
  const [draftKey, setDraftKey] = useState(0)
  const [draft, setDraft] = useState<Draft>()
  const [selection, setSelection] = useState<{ id: string; latest?: string }>()
  const [reportOpen, setReportOpen] = useState(false)
  const [reconnecting, setReconnecting] = useState<ReadonlySet<string>>(() => new Set())
  const [dailyOpen, setDailyOpen] = useState(false)
  const [route, setRoute] = useState<AppRoute>(() => parseRoute(location.hash))
  const settingsOpen = route.view === 'settings'
  const [workbenchPanel, setWorkbenchPanel] = useState<PaletteView | 'queue' | 'sources'>()
  const activeTasks = history.conversations.flatMap((item) => item.turns.filter((turn) => active(turn.task)).map(({ task }) => task))
  const queue = useActiveQueue(activeTasks.map(({ id, state }) => id + ':' + state).join(','), workbenchPanel === 'queue', queueSignal)
  const chatPanel = useRef<HTMLElement>(null)
  const themeButton = useRef<HTMLButtonElement>(null)
  const settingsButton = useRef<HTMLButtonElement>(null)
  const settingsOrigin = useRef<HTMLElement | null | undefined>(undefined)
  const composer = useRef<ComposerHandle>(null)
  const currentConversation = history.conversations.find((item) => item.id === history.selected)
  const latest = pendingConversation ? undefined
    : turns.filter((turn) => turn.task.state === 'completed' && turn.task.mode !== 'answer').at(-1)?.task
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
    leaveSettings()
    setDailyOpen(settingsOpen || !dailyOpen)
    if (!settingsOpen && dailyOpen) requestAnimationFrame(() => chatPanel.current?.focus({ preventScroll: true }))
  }

  useEffect(() => {
    const syncRoute = () => setRoute(parseRoute(location.hash))
    window.addEventListener('hashchange', syncRoute)
    syncRoute()
    return () => window.removeEventListener('hashchange', syncRoute)
  }, [])

  useLayoutEffect(() => {
    if (!settingsOpen) {
      const origin = settingsOrigin.current
      settingsOrigin.current = undefined
      if (origin !== undefined) {
        (origin?.getClientRects().length ? origin : settingsButton.current)?.focus({ preventScroll: true })
      }
      return
    }
    settingsOrigin.current ??= null
    const title = document.title
    document.title = '工作台设置 · 多源研报助手'
    return () => { document.title = title }
  }, [settingsOpen])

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
    if ((next.state === 'completed' && next.mode !== 'answer') || next.state === 'failed') {
      const urgent = next.state === 'failed'
      const message = urgent ? next.events.at(-1)?.message || '研报任务失败' : '研报已生成'
      notify({ key: `task:${next.id}:${next.state}`, message, urgent, sessionId: next.session_id })
    }
  }, [notify, updateTask])

  const reportReconnect = useCallback((id: string, disconnected: boolean) => {
    setReconnecting((current) => {
      if (current.has(id) === disconnected) return current
      const next = new Set(current)
      if (disconnected) next.add(id)
      else next.delete(id)
      return next
    })
  }, [])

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

  const preview = useCallback((next: ResearchTask, opener: HTMLButtonElement) => {
    opener.focus({ preventScroll: true })
    setSelection({ id: next.id, latest: latest?.id })
    setReportOpen(true)
  }, [latest?.id])
  const closeReport = useCallback(() => setReportOpen(false), [])

  function changeReplyStyle(style: ReplyStyle) {
    setReplyStyle(style)
    try { localStorage.setItem(replyStyleKey, style) }
    catch { /* The current selection still applies when storage is unavailable. */ }
  }

  function selectSettings(section: SettingsSection) {
    window.history.replaceState(window.history.state, '', settingsHash(section))
    setRoute({ view: 'settings', section })
  }

  function openSettings(section: SettingsSection = 'general') {
    const current = parseRoute(location.hash)
    if (current.view === 'settings') {
      if (current.section !== section) selectSettings(section)
      return
    }
    settingsOrigin.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    location.hash = settingsHash(section)
    window.history.replaceState({ ...window.history.state, fromWorkspaceSettings: true }, '')
  }

  function leaveSettings() {
    if (!settingsOpen) return
    settingsOrigin.current = undefined
    window.history.replaceState(null, '', '#/')
    setRoute({ view: 'primary' })
  }

  async function updateModels(path: string, payload?: ModelInput | { id: string }) {
    const updated = await changeModel(path, payload)
    setModelList(updated)
    setModelList(await fetchModels().catch(() => updated))
    setModelError('')
  }

  const selectModel = (id: string) => updateModels('/default', { id })

  return (
    <>
      <a className="skip-link" href={settingsOpen ? '#settings-title' : '#question'} onClick={settingsOpen ? (event) => {
        event.preventDefault()
        document.getElementById('settings-title')?.focus()
      } : undefined}>{settingsOpen ? '跳到工作台设置' : '跳到输入框'}</a>
      {historyStatus !== 'loading' && activeTasks.map((task) => <TaskConnection key={task.id} task={task}
        onUpdate={reportTaskUpdate} onReconnect={reportReconnect} />)}
      <WorkbenchHeader status={status} themeButton={themeButton}
        reportPreview={settingsOpen || dailyOpen ? undefined : { open: reportOpen, toggle: setReportOpen }}
        onCommands={() => setWorkbenchPanel('commands')} />
      {status === 'offline' && <div className="connection-banner">{disconnectMessage}</div>}
      <WorkspaceLayout view={settingsOpen ? 'settings' : dailyOpen ? 'daily' : 'primary'} reportOpen={reportOpen}>
        <ErrorBoundary resetKey={history.selected} fallback={(retry) => <aside className="history" aria-label="工作台侧栏">
          <EmptyState className="pane-error" role="alert" description="会话历史暂时无法显示"
            action={{ label: '重试会话历史', run: retry }} />
        </aside>}>
          <Sidebar history={history} historyStatus={historyStatus} storageError={storageError}
            canLoadMore={canLoadMore} loadingMore={loadingMore} onLoadMore={() => void loadMoreHistory()}
            submitting={submitting || cancelling} dailyOpen={dailyOpen && !settingsOpen} settingsOpen={settingsOpen}
            settingsButton={settingsButton} taskCount={queue.tasks?.length ?? 0} sources={sources}
            onOpenQueue={() => setWorkbenchPanel('queue')}
            onOpenSources={() => setWorkbenchPanel('sources')}
            onSettings={() => openSettings()}
            onSelect={(id) => { leaveSettings(); setDailyOpen(false); selectConversation(id) }}
            onToggleDaily={toggleDaily}
            catalogDisabled={submitting || cancelling || pendingConversation || active(task)}
            onAddUpload={(upload) => {
              if (!composer.current?.attachFromCatalog({ name: upload.name, catalogUploadId: upload.upload_id })) return false
              leaveSettings()
              setDailyOpen(false)
              return true
            }}
            onManage={async (item, changes) => {
              await manage(item, changes)
              if (!changes && item.id === history.selected) selectConversation(null)
            }} />
        </ErrorBoundary>
        <section ref={chatPanel} className="chat" aria-label="研究对话" tabIndex={-1}
          style={reportOpen ? undefined : { gridTemplateRows: 'auto minmax(0, 1fr) auto' }}>
          <button type="button" className="command-entry" aria-label="展开研报预览" title="展开研报预览"
            style={{ justifySelf: 'end', margin: '10px 18px 0 0' }}
            aria-expanded={reportOpen} aria-controls="report-preview" onClick={(event) => {
              event.currentTarget.focus({ preventScroll: true })
              setReportOpen(true)
            }}><HistoryIcon name="panelRightOpen" /></button>
          {pendingConversation ? <p className="notice" role="status">{detailError || '正在读取会话…'}</p>
            : <Conversation key={history.selected} turns={turns} onPreview={preview} pending={submitting || cancelling} reconnecting={reconnecting}
              onEdit={(turn, value) => send(value, [], turn)} onRecall={withdraw}
              onFollowUp={(text) => { composer.current?.fillQuestion(text) }} />}
          <Composer key={draftKey} ref={composer} draft={draft} autoFocus={draftKey > 0} task={task}
            availability={model && status === 'online' ? { deepseek: model.has_key } : availability}
            submitting={submitting || pendingConversation} cancelling={cancelling} error={error}
            modelSwitch={{ model, models: modelList?.models, contextTokens, estimated, usage, error: modelError,
              onSelectModel: selectModel, onManageModels: () => openSettings('models') }}
            onSubmit={send} onCancel={cancel} onOpenTemplates={() => setWorkbenchPanel('templates')}
            attachmentHistory={demoMode || currentConversation?.fromServer ? turns : undefined} />
        </section>
        <ReportPreview report={report} open={reportOpen && !settingsOpen && !dailyOpen} onClose={closeReport} />
        {dailyOpen && <Suspense fallback={<section className="daily-page" role="status">正在加载 AI 日报…</section>}>
          <DailyNews onFetchFailed={reportDailyFailure} />
        </Suspense>}
        {route.view === 'settings' && <Suspense fallback={<section className="settings-page" role="status">正在打开设置…</section>}>
          <SettingsPage goBack={returnToWorkspace} section={route.section} onSectionChange={selectSettings}
            configuration={configuration} usage={usage}
            replyStyle={replyStyle} onReplyStyleChange={changeReplyStyle} modelSettings={{
              catalog: modelList, error: modelError, onSelect: selectModel,
              onSave: (value) => updateModels('', value), onDelete: (id) => updateModels(`/${encodeURIComponent(id)}`),
            }} />
        </Suspense>}
      </WorkspaceLayout>
      {workbenchPanel && workbenchPanel !== 'queue' && workbenchPanel !== 'sources' && <Suspense fallback={null}>
        <CommandPalette conversations={history.conversations} current={pendingConversation ? undefined : currentConversation}
          initialView={workbenchPanel} onOpenSettings={() => openSettings()}
          canApplyTemplate={!submitting && !cancelling && !pendingConversation && !active(task)}
          onApplyTemplate={(question) => {
            if (!composer.current?.applyTemplate(question)) return false
            leaveSettings()
            setDailyOpen(false)
            return true
          }}
          busy={submitting || cancelling} onClose={() => setWorkbenchPanel(undefined)} onDaily={() => { leaveSettings(); setDailyOpen(true) }}
          onTheme={() => themeButton.current?.click()} onSelect={(id) => {
            leaveSettings()
            setDailyOpen(false)
            if (id === null || id !== history.selected) selectConversation(id)
          }} />
      </Suspense>}
      {workbenchPanel === 'queue' && <Suspense fallback={null}>
        <TaskQueue tasks={queue.tasks} failed={queue.failed} onClose={() => setWorkbenchPanel(undefined)}
          onCancelTask={async (id) => { updateTask(await cancelTask(id)); queue.refreshQueue() }}
          onSelect={async (id, signal) => {
            if (!await ensureConversation(id, signal) || signal.aborted) return false
            leaveSettings()
            setDailyOpen(false)
            if (id !== history.selected) selectConversation(id)
            return true
          }} />
      </Suspense>}
      {workbenchPanel === 'sources' && <Suspense fallback={null}>
        <SourceStatusPanel sources={sources} onRefresh={refreshSources} onClose={() => setWorkbenchPanel(undefined)} />
      </Suspense>}
      <Toast items={notifications} onDismiss={dismiss} onOpenConversation={(id) => {
        leaveSettings()
        setDailyOpen(false)
        if (id !== history.selected) selectConversation(id)
        requestAnimationFrame(() => chatPanel.current?.focus())
      }} />
    </>
  )
}
