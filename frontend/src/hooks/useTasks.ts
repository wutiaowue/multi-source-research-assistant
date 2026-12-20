import { useEffect, useRef, useState } from 'react'
import { demoMode, request, RequestError, submitTask } from '../lib/api'
import { active, loadHistory, mergeHistory, saveHistory } from '../lib/history'
import type { Availability, Conversation, HistoryStatus, ResearchTask } from '../types'

export function TaskConnection({ task, onUpdate }: { task: ResearchTask; onUpdate: (task: ResearchTask) => void }) {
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
        const result = await request<ResearchTask>(`/api/tasks/${id}`, { signal: controller.signal })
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

export function useTasks() {
  const [history, setHistory] = useState(loadHistory)
  const [availability, setAvailability] = useState<Availability>()
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState('')
  const [storageError, setStorageError] = useState(false)
  const [historyStatus, setHistoryStatus] = useState<HistoryStatus>(demoMode ? 'ready' : 'loading')
  const conversation = history.conversations.find((item) => item.id === history.selected)
  const turns = conversation?.turns ?? []
  const task = turns.at(-1)?.task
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
      saveHistory(history)
      setStorageError(false)
    } catch {
      setStorageError(true)
    }
  }, [history])

  useEffect(() => {
    if (demoMode) return
    const controller = new AbortController()
    request<{ conversations: Conversation[] }>('/api/history', { signal: controller.signal })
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
    request<{ services: Availability }>('/api/health', { signal: controller.signal })
      .then(({ services }) => setAvailability(services))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '无法连接后端')
      })
    return () => controller.abort()
  }, [])

  function select(id: string | null) {
    setHistory((current) => ({ ...current, selected: id }))
    setError('')
  }

  async function submit(question: string, files: File[]) {
    setSubmitting(true)
    setError('')
    try {
      const result = await submitTask(question, files, conversation?.id)
      const turn = { question, attachments: files.map((file) => file.name), task: result }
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
      return true
    } catch (reason) {
      setError(reason instanceof RequestError && reason.status === 404 && conversation
        ? '后端已重启，历史研报仍可查看。请新建会话继续研究。'
        : reason instanceof Error ? reason.message : '提交失败')
      return false
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel() {
    if (!task || cancelling) return
    setCancelling(true)
    setError('')
    try {
      const result = await request<ResearchTask>(`/api/tasks/${task.id}/cancel`, { method: 'POST' })
      updateTask(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消失败')
    } finally {
      setCancelling(false)
    }
  }

  return {
    history, historyStatus, storageError, availability, error, turns, task,
    select, submit, submitting, cancel, cancelling, updateTask,
  }
}
