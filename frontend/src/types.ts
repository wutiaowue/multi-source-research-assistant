export type Availability = { deepseek: boolean }
export type HistoryStatus = 'loading' | 'ready' | 'failed'
export type TaskEvent = {
  kind: string
  message: string
  filename?: string
  phase?: 'parsing' | 'done' | 'failed'
}
export type Status = 'queued' | 'running' | 'completed' | 'cancelled' | 'failed'
export type ResearchTask = {
  id: string
  sent_at?: string
  session_id: string
  state: Status
  events: TaskEvent[]
  markdown: string
  markdown_normalized?: boolean
  files: string[]
  evidence?: Record<string, { url: string; label: string; excerpt?: string }>
  usage?: { input_tokens: number; output_tokens: number }
}
export type DraftFile = File | { name: string; restoredFrom: string }
export type Draft = { question: string; files: DraftFile[] }
export type Turn = { question: string; timeRange?: string; attachments: string[]; task: ResearchTask }
export type ConversationSettings = { title?: string; pinned?: boolean; group?: string | null; archived?: boolean }
export type Conversation = ConversationSettings & { id: string; turns: Turn[]; fromServer?: boolean }
export type History = { conversations: Conversation[]; selected: string | null }

export type DailyNewsResponse = {
  dates: string[]
  last_success_at: string | null
  fetch_failed: boolean
  issue: {
    date: string
    canonical_url: string | null
    attribution: { name: string | null; url: string | null }
    lead_title: string | null
    lead_summary: string | null
    items: {
      id: string | null
      title: string
      summary: string | null
      source: string | null
      original_url: string | null
      published_at: string | null
      category: string | null
    }[]
  } | null
}
