import { useEffect, useState } from 'react'
import { demoMode, request } from '../lib/api'
import type { TaskQueueResponse } from '../types'

export function useActiveQueue(revision: string, open: boolean) {
  const [queue, setQueue] = useState<TaskQueueResponse>()
  const [failed, setFailed] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined
    async function refresh() {
      try {
        const result = await request<TaskQueueResponse>('/api/tasks?state=queued,running', { signal: controller.signal })
        if (controller.signal.aborted) return
        setQueue(result)
        setFailed(false)
      } catch {
        if (controller.signal.aborted) return
        setFailed(true)
      }
      if (!demoMode) timer = window.setTimeout(refresh, 3000)
    }
    void refresh()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [revision, open, refreshKey])

  return { tasks: queue?.tasks, failed, refreshQueue: () => setRefreshKey((key) => key + 1) }
}
