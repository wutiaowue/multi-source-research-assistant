import type { Conversation, History, ResearchTask } from '../types'
import { demoMode } from './api'

const HISTORY_KEY = demoMode ? 'research-assistant.demo.conversations.v1' : 'research-assistant.conversations.v1'
export const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'

export function mergeHistory(current: History, saved: Conversation[]): History {
  const older = new Map(current.conversations.map((item) => [item.id, item.turns]))
  const conversations = saved.map((item) => {
    const byId = new Map(older.get(item.id)?.map((turn) => [turn.task.id, turn]))
    older.delete(item.id)
    const turns = item.turns.map((turn) => {
      const cached = byId.get(turn.task.id)
      byId.delete(turn.task.id)
      return cached && active(turn.task) && cached.task.events.length > turn.task.events.length ? cached : turn
    })
    return { ...item, turns: [...turns, ...byId.values()] }
  })
  conversations.push(...Array.from(older, ([id, turns]) => ({ id, turns })))
  return { ...current, conversations }
}

export function loadHistory(): History {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? 'null') as History | null
    if (saved && Array.isArray(saved.conversations)) return saved
  } catch {
    // Storage may be disabled or contain an unreadable snapshot.
  }
  return { conversations: [], selected: null }
}

export function saveHistory(history: History) {
  const browserHistory = demoMode ? history : {
    selected: history.selected,
    conversations: history.conversations.flatMap((item) => {
      const turns = item.turns.filter((turn) => turn.task.evidence === undefined)
      return turns.length ? [{ ...item, turns }] : []
    }),
  }
  localStorage.setItem(HISTORY_KEY, JSON.stringify(browserHistory))
}
