import type { Conversation, History, ResearchTask, Status } from '../types'
import { demoMode } from './api'

const HISTORY_KEY = demoMode ? 'research-assistant.demo.conversations.v1' : 'research-assistant.conversations.v1'
export const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'
export const conversationTitle = (item: Conversation) => item.title || item.turns[0]?.question || '研究会话'
export const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}

export function mergeHistory(current: History, saved: Conversation[]): History {
  const older = new Map(current.conversations.map((item) => [item.id, item.turns]))
  const conversations: Conversation[] = saved.map((item) => {
    const byId = new Map(older.get(item.id)?.map((turn) => [turn.task.id, turn]))
    older.delete(item.id)
    const turns = item.turns.map((turn) => {
      const cached = byId.get(turn.task.id)
      byId.delete(turn.task.id)
      return cached && active(turn.task) && cached.task.events.length > turn.task.events.length ? cached : turn
    })
    return { ...item, fromServer: true, turns: [...turns, ...byId.values()] }
  })
  conversations.push(...current.conversations.filter((item) => older.has(item.id)))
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
    conversations: history.conversations.flatMap(({ fromServer, ...item }) => {
      const turns = item.turns.filter((turn) => turn.task.evidence === undefined)
      return turns.length ? [{ ...item, turns }] : []
    }),
  }
  const encoded = JSON.stringify(browserHistory)
  if (localStorage.getItem(HISTORY_KEY) !== encoded) localStorage.setItem(HISTORY_KEY, encoded)
}
