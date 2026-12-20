export type Availability = { deepseek: boolean }
export type HistoryStatus = 'loading' | 'ready' | 'failed'
export type TaskEvent = { kind: string; message: string }
export type Status = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed'
export type ResearchTask = {
  id: string
  sent_at?: string
  session_id: string
  state: Status
  events: TaskEvent[]
  markdown: string
  files: string[]
  evidence?: Record<string, { url: string; label: string }>
}
export type DraftFile = File | { name: string; restoredFrom: string }
export type Draft = { question: string; files: DraftFile[] }
export type Turn = { question: string; timeRange?: string; attachments: string[]; task: ResearchTask }
export type ConversationSettings = { title?: string; pinned?: boolean; group?: string | null; archived?: boolean }
export type Conversation = ConversationSettings & { id: string; turns: Turn[]; fromServer?: boolean }
export type History = { conversations: Conversation[]; selected: string | null }
