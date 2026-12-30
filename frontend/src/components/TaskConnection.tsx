import { useEffect } from 'react'
import { demoMode, request, RequestError } from '../lib/api'
import { active } from '../lib/history'
import { newestTaskSnapshot } from '../lib/task-progress'
import type { ResearchTask } from '../types'

export function TaskConnection({ task, onUpdate, onReconnect }: {
  task: ResearchTask
  onUpdate: (task: ResearchTask) => void
  onReconnect: (id: string, reconnecting: boolean) => void
}) {
  const { id } = task
  useEffect(() => {
    const wsUrl = new URL(`/ws/${id}`, window.location.href)
    wsUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const controller = new AbortController()
    let socket: WebSocket | undefined
    let timer: number | undefined
    let current = task
    let fallback = demoMode
    let polling = false
    const watching = () => !controller.signal.aborted && active(current)

    function receive(next: ResearchTask) {
      if (!watching()) return
      onReconnect(id, false)
      const newer = newestTaskSnapshot(current, next)
      if (newer !== current) {
        current = newer
        onUpdate(current)
      }
    }

    async function poll() {
      polling = true
      try {
        const result = await request<ResearchTask>(`/api/tasks/${id}`, { signal: controller.signal })
        receive(result)
      } catch (error) {
        if (watching()) {
          if (error instanceof RequestError && error.code === 'TASK_NOT_FOUND') {
            const message = demoMode ? '页面已刷新，本次演示已结束。' : '无法找到原任务，执行状态已丢失。'
            receive({ ...current, state: 'failed', draft: undefined,
              events: [...current.events, { kind: 'failed', message }] })
          } else if (!demoMode && fallback) {
            onReconnect(id, true)
          }
        }
      } finally {
        polling = false
      }
      if (watching() && fallback) timer = window.setTimeout(() => {
        timer = undefined
        if (!demoMode && !socket) connect()
        void poll()
      }, demoMode ? 400 : 2500)
    }

    function connect() {
      const connection = new WebSocket(wsUrl)
      socket = connection
      connection.onmessage = (event) => {
        if (!watching() || socket !== connection) return
        fallback = false
        window.clearTimeout(timer)
        timer = undefined
        receive(JSON.parse(event.data) as ResearchTask)
      }
      connection.onclose = () => {
        if (!watching() || socket !== connection) return
        socket = undefined
        if (!fallback) onReconnect(id, true)
        fallback = true
        if (!polling && timer === undefined) void poll()
      }
    }
    if (demoMode) void poll()
    else connect()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      socket?.close()
      onReconnect(id, false)
    }
  }, [id, onUpdate, onReconnect])

  return null
}
