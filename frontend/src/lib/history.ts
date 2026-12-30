import type { Conversation, History, ResearchTask, Status } from '../types'
import { demoMode } from './api'
import { newestTaskSnapshot } from './task-progress'

const HISTORY_KEY = demoMode ? 'research-assistant.demo.conversations.v1' : 'research-assistant.conversations.v1'
export const active = (task?: ResearchTask) => task?.state === 'running' || task?.state === 'queued'
export const conversationTitle = (item: Conversation) => item.title || item.turns[0]?.question || '研究会话'
export const statusText: Record<Status, string> = {
  queued: '等待执行', running: '正在调研', completed: '已完成', cancelled: '已取消', failed: '失败',
}

export function mergeHistory(current: History, saved: Conversation[], { summary = false, append = false } = {}): History {
  const older = new Map(current.conversations.map((item) => [item.id, item]))
  const updated = new Map(saved.map((item) => {
    const previous = older.get(item.id)
    const byId = new Map(previous?.turns.map((turn) => [turn.task.id, turn]))
    let incomplete = false
    const turns = item.turns.map((turn) => {
      const cached = byId.get(turn.task.id)
      byId.delete(turn.task.id)
      if (summary && cached && !previous?.summary && cached.task.state === turn.task.state) return { ...turn, task: cached.task }
      if (summary) incomplete = true
      return cached && (active(turn.task) || cached.task.state !== turn.task.state) &&
        newestTaskSnapshot(cached.task, turn.task) === cached.task ? cached : turn
    })
    const next: Conversation = { ...item, fromServer: true, summary: incomplete, turns: [...turns, ...byId.values()] }
    return [item.id, next]
  }))
  const ordered = append ? [...older.keys(), ...updated.keys()] : [...updated.keys(), ...older.keys()]
  const conversations = [...new Set(ordered)].map((id) => (updated.get(id) ?? older.get(id))!)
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
  const encoded = demoMode ? JSON.stringify(browserHistory, (key, value) => key === 'draft' ? undefined : value)
    : JSON.stringify(browserHistory)
  if (localStorage.getItem(HISTORY_KEY) !== encoded) localStorage.setItem(HISTORY_KEY, encoded)
}
