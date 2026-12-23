import type { components } from './api-schema'

export type Availability = { deepseek: boolean }
export type HistoryStatus = 'loading' | 'ready' | 'failed'
export type TaskEvent = components['schemas']['TaskEventResponse']
export type ResearchTask = components['schemas']['ResearchTaskResponse']
export type Model = components['schemas']['ModelResponse']
export type ModelList = components['schemas']['ModelListResponse']
export type ActiveTask = components['schemas']['ActiveTaskResponse']
export type TaskQueueResponse = components['schemas']['TaskQueueResponse']
export type Status = ResearchTask['state']
export type HistoricalAttachment = { name: string; sourceTaskId: string }
export type CatalogAttachment = { name: string; catalogUploadId: string }
export type UploadCatalogResponse = components['schemas']['UploadCatalogResponse']
export type Upload = components['schemas']['UploadResponse']
export type DraftFile = File | { name: string; restoredFrom: string } | HistoricalAttachment | CatalogAttachment
export type Draft = { question: string; files: DraftFile[] }
export type Turn = components['schemas']['TurnResponse']
export type Conversation = components['schemas']['ConversationResponse'] & { fromServer?: boolean; summary?: boolean }
export type ConversationSettings = Pick<Conversation, 'title' | 'pinned' | 'group' | 'archived'>
export type History = { conversations: Conversation[]; selected: string | null }
export type HistoryResponse = components['schemas']['HistoryResponse']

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
