import { useCallback, useEffect, useState } from 'react'
import { demoMode, request } from '../lib/api'
import type { Sources } from '../lib/source-health'
import type { Availability } from '../types'

export function useHealth() {
  const [status, setStatus] = useState<'checking' | 'online' | 'offline'>(demoMode ? 'online' : 'checking')
  const [availability, setAvailability] = useState<Availability>()
  const [sources, setSources] = useState<Sources>()
  const [queueSignal, setQueueSignal] = useState<number>()

  useEffect(() => {
    const controller = new AbortController()
    let failures = 0

    async function check() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(4000)])
      try {
        const result = await request<{ services?: Availability; sources?: Sources; active_task_count?: number }>(
          '/api/health?detail=1', { signal },
        )
        if (!result.services && !demoMode) {
          await request('/api/session', { signal })
          throw new Error('健康详情不可用')
        }
        if (controller.signal.aborted) return
        failures = 0
        const { services, sources: details } = result
        setAvailability(services)
        if (details) setSources((current) => current ?? details)
        setQueueSignal(result.active_task_count ? Date.now() : undefined)
        setStatus('online')
      } catch {
        if (controller.signal.aborted || ++failures < 2) return
        setAvailability(undefined)
        setStatus('offline')
      }
    }

    void check()
    const timer = demoMode ? undefined : window.setInterval(check, 15000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [])

  const refreshSources = useCallback(async (signal: AbortSignal) => {
    const { sources } = await request<{ sources: Sources }>('/api/health?detail=1&probe=1', { signal })
    if (!signal.aborted) setSources(sources)
  }, [])

  return { status, availability, sources, refreshSources, queueSignal }
}
