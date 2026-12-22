import { useEffect } from 'react'
import { demoMode, request, RequestError } from '../lib/api'
import { active } from '../lib/history'
import type { ResearchTask } from '../types'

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
      if (controller.signal.aborted || finished) return
      finished = !active(next)
      onUpdate(next)
    }

    async function poll() {
      try {
        const result = await request<ResearchTask>(`/api/tasks/${id}`, { signal: controller.signal })
        receive(result)
      } catch (error) {
        if (controller.signal.aborted) return
        if (error instanceof RequestError && error.code === 'TASK_NOT_FOUND') {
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
