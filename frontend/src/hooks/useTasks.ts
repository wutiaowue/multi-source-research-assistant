import { useCallback, useEffect, useRef, useState } from 'react'
import { cancelTask, demoMode, request, RequestError, submitTask } from '../lib/api'
import { active, loadHistory, mergeHistory } from '../lib/history'
import type { ReplyStyle } from '../lib/reply-styles'
import { newestTaskSnapshot } from '../lib/task-progress'
import type { Conversation, ConversationSettings, DraftFile, HistoryResponse, HistoryStatus, ResearchTask, Turn } from '../types'

import { useHistoryPersistence } from './useHistoryPersistence'

export function useTasks(replyStyle: ReplyStyle, model?: string) {
  const [history, setHistory] = useState(loadHistory)
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState('')
  const storageError = useHistoryPersistence(history)
  const [historyStatus, setHistoryStatus] = useState<HistoryStatus>(demoMode ? 'ready' : 'loading')
  const [historyOffset, setHistoryOffset] = useState<number | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [detailRevision, setDetailRevision] = useState(0)
  const conversation = history.conversations.find((item) => item.id === history.selected)
  const pendingConversation = Boolean(!demoMode && history.selected && (!conversation || conversation.summary))
  const turns = conversation?.turns ?? []
  const task = turns.at(-1)?.task
  const updateTask = useRef((next: ResearchTask) => {
    setHistory((current) => ({
      ...current,
      conversations: current.conversations.map((item) => item.id !== next.session_id ? item : {
        ...item,
        turns: item.turns.map((turn) => {
          if (turn.task.id !== next.id) return turn
          const task = newestTaskSnapshot(turn.task, next)
          return task === turn.task ? turn : { ...turn, task }
        }),
      }),
    }))
  }).current

  useEffect(() => {
    if (demoMode) return
    const controller = new AbortController()
    request<HistoryResponse>('/api/history?limit=20&include_markdown=0', { signal: controller.signal })
      .then(({ conversations, next_offset }) => {
        if (controller.signal.aborted) return
        setHistory((current) => mergeHistory(current, conversations, { summary: true }))
        setHistoryOffset(next_offset ?? null)
        setHistoryStatus('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setHistoryStatus('failed')
      })
    return () => controller.abort()
  }, [])

  async function loadMoreHistory() {
    if (historyOffset === null || loadingMore) return
    setLoadingMore(true)
    setHistoryStatus('ready')
    try {
      const { conversations, next_offset } = await request<HistoryResponse>(
        `/api/history?limit=20&include_markdown=0&offset=${historyOffset}`,
      )
      setHistory((current) => mergeHistory(current, conversations, { summary: true, append: true }))
      setHistoryOffset(next_offset ?? null)
    } catch {
      setHistoryStatus('failed')
    } finally {
      setLoadingMore(false)
    }
  }

  const readConversation = useCallback(async (id: string, signal: AbortSignal) => {
    const item = await request<Conversation>(`/api/history/${encodeURIComponent(id)}`, { signal })
    if (signal.aborted) return false
    setHistory((current) => mergeHistory(current, [item], { append: true }))
    return true
  }, [])

  useEffect(() => {
    if (!pendingConversation || !history.selected) return
    const controller = new AbortController()
    readConversation(history.selected, controller.signal).catch((reason: unknown) => {
      if (!controller.signal.aborted) setDetailError(reason instanceof Error ? reason.message : '无法读取会话')
    })
    return () => controller.abort()
  }, [history.selected, pendingConversation, detailRevision, readConversation])

  function select(id: string | null) {
    setHistory((current) => ({ ...current, selected: id }))
    setError('')
    setDetailError('')
    setDetailRevision((value) => value + 1)
  }

  async function ensureConversation(id: string, signal: AbortSignal) {
    if (history.conversations.some((item) => item.id === id && !item.summary)) return true
    if (demoMode) return false
    return readConversation(id, signal)
  }

  async function manage(item: Conversation, changes: ConversationSettings | null) {
    if (submitting || cancelling) throw new Error('请等待当前操作完成')
    setSubmitting(true)
    try {
      if (item.fromServer || (demoMode && !changes)) {
        await request(`/api/history/${encodeURIComponent(item.id)}`, changes ? {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(changes),
        } : { method: 'DELETE' })
      }
      setHistory((current) => ({
        selected: !changes && current.selected === item.id ? null : current.selected,
        conversations: changes
          ? current.conversations.map((c) => c.id === item.id ? { ...c, ...changes } : c)
          : current.conversations.filter((c) => c.id !== item.id),
      }))
    } finally {
      setSubmitting(false)
    }
  }

  async function submit(question: string, files: DraftFile[], edit?: Turn) {
    if (pendingConversation || submitting || cancelling) return false
    setSubmitting(true)
    setError('')
    try {
      const localOnly = edit && !active(edit.task) && !demoMode && edit.task.evidence === undefined
      const { replaced_id, ...result } = await submitTask(question, files,
        localOnly ? undefined : conversation?.id, localOnly ? undefined : edit?.task.id, replyStyle, model)
      const attachments = edit && !localOnly ? edit.attachments : files.map((file) => file.name)
      const turn = { question, attachments, task: result }
      setHistory((current) => {
        const previous = current.conversations.find((item) => item.id === result.session_id)
        const kept = previous?.turns.filter((item) => item.task.id !== replaced_id) ?? []
        return {
          selected: result.session_id,
          conversations: [
            { ...previous, id: result.session_id, fromServer: !demoMode, turns: [...kept, turn] },
            ...current.conversations.filter((item) => item.id !== result.session_id),
          ],
        }
      })
      return true
    } catch (reason) {
      setError(reason instanceof RequestError && reason.code === 'SESSION_NOT_FOUND' && conversation
        ? '服务端找不到该会话。请新建会话继续研究。'
        : reason instanceof Error ? reason.message : '提交失败')
      return false
    } finally {
      setSubmitting(false)
    }
  }

  async function recall(turn: Turn) {
    if (submitting || cancelling || !active(turn.task)) return false
    setSubmitting(true)
    setError('')
    try {
      await request(`/api/tasks/${turn.task.id}/recall`, { method: 'POST' })
      setHistory((current) => {
        const conversations = current.conversations.flatMap((item) => {
          if (item.id !== turn.task.session_id) return [item]
          const turns = item.turns.filter((t) => t.task.id !== turn.task.id)
          return turns.length ? [{ ...item, turns }] : []
        })
        return { conversations, selected: conversations.some((c) => c.id === current.selected) ? current.selected : null }
      })
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '撤回失败')
      return false
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel() {
    if (!task || cancelling || submitting) return
    setCancelling(true)
    setError('')
    try {
      updateTask(await cancelTask(task.id))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消失败')
    } finally {
      setCancelling(false)
    }
  }

  return {
    history, historyStatus, storageError, error, turns, task,
    canLoadMore: historyOffset !== null, loadingMore, loadMoreHistory, pendingConversation, detailError,
    select, ensureConversation, manage, submit, submitting, cancel, cancelling, recall, updateTask,
  }
}
