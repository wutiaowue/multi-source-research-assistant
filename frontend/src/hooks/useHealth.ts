import { useCallback, useEffect, useState } from 'react'
import { demoMode, request } from '../lib/api'
import type { Configuration, HealthSources, Sources } from '../lib/source-health'
import { localUsageWindow, type UsageTotals } from '../lib/usage'
import type { Availability } from '../types'

export function useHealth() {
  const [status, setStatus] = useState<'checking' | 'online' | 'offline'>(demoMode ? 'online' : 'checking')
  const [availability, setAvailability] = useState<Availability>()
  const [sources, setSources] = useState<Sources>()
  const [configuration, setConfiguration] = useState<Configuration>()
  const [queueSignal, setQueueSignal] = useState<number>()
  const [usage, setUsage] = useState<UsageTotals>()

  useEffect(() => {
    const controller = new AbortController()
    let failures = 0

    async function check() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(4000)])
      try {
        const { start, end } = localUsageWindow(new Date())
        const query = new URLSearchParams({ detail: '1', usage_start: start.toISOString(), usage_end: end.toISOString() })
        const result = await request<{
          services?: Availability; sources?: HealthSources; active_task_count?: number; usage?: UsageTotals
        }>(
          '/api/health?' + query, { signal },
        )
        if (!result.services && !demoMode) {
          await request('/api/session', { signal })
          throw new Error('健康详情不可用')
        }
        if (controller.signal.aborted) return
        failures = 0
        const { services, sources: details } = result
        setAvailability(services)
        setUsage(result.usage)
        setConfiguration({
          deepseek: services?.deepseek, mineru: details?.mineru?.configured, tavily: details?.tavily?.configured,
          mysql: details?.mysql?.configured, ragflow: details?.ragflow?.configured,
        })
        if (details) setSources((current) => current ?? details)
        setQueueSignal(result.active_task_count ? Date.now() : undefined)
        setStatus('online')
      } catch {
        if (controller.signal.aborted || ++failures < 2) return
        setAvailability(undefined)
        setUsage(undefined)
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

  return { status, availability, sources, configuration, refreshSources, queueSignal, usage }
}
