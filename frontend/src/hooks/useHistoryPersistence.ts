import { useEffect, useState } from 'react'
import { saveHistory } from '../lib/history'
import type { History } from '../types'

export function useHistoryPersistence(history: History) {
  const [storageError, setStorageError] = useState(false)

  useEffect(() => {
    function persist() {
      try {
        saveHistory(history)
        setStorageError(false)
      } catch {
        setStorageError(true)
      }
    }
    const timer = window.setTimeout(persist, 650)
    window.addEventListener('pagehide', persist)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('pagehide', persist)
    }
  }, [history])

  return storageError
}
