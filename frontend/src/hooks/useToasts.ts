import { useCallback, useEffect, useRef, useState } from 'react'

const TOAST_DURATION = 6000
const MAX_TOASTS = 3

type ToastNotice = {
  key: string
  message: string
  urgent?: boolean
  sessionId?: string
}

export function useToasts() {
  const [items, setItems] = useState<(ToastNotice & { expiresAt: number })[]>([])
  const recent = useRef(new Map<string, number>())

  const notify = useCallback((notice: ToastNotice) => {
    const now = performance.now()
    for (const [key, expiresAt] of recent.current) {
      if (expiresAt <= now) recent.current.delete(key)
    }
    if (recent.current.has(notice.key)) return
    const expiresAt = now + TOAST_DURATION
    recent.current.set(notice.key, expiresAt)
    setItems((current) => [...current.filter((item) => item.expiresAt > now), { ...notice, expiresAt }].slice(-MAX_TOASTS))
  }, [])

  const dismiss = useCallback((key: string) => {
    setItems((current) => current.filter((item) => item.key !== key))
  }, [])

  useEffect(() => {
    const first = items[0]
    if (!first) return
    const timer = window.setTimeout(() => {
      const now = performance.now()
      setItems((current) => current.filter((item) => item.expiresAt > now))
    }, Math.ceil(first.expiresAt - performance.now()))
    return () => window.clearTimeout(timer)
  }, [items])

  return { items, notify, dismiss }
}

export type ToastItems = ReturnType<typeof useToasts>['items']
