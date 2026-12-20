export type Availability = { deepseek: boolean }
export type HistoryStatus = 'loading' | 'ready' | 'failed'
export type TaskEvent = { kind: string; message: string }
export type Status = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed'
export type ResearchTask = {
  id: string
  session_id: string
  state: Status
  events: TaskEvent[]
  markdown: string
  files: string[]
  evidence?: Record<string, { url: string; label: string }>
}
export type Turn = { question: string; timeRange?: string; attachments: string[]; task: ResearchTask }
export type Conversation = { id: string; turns: Turn[] }
export type History = { conversations: Conversation[]; selected: string | null }
