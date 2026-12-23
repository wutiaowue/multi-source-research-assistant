import type { ResearchTask } from '../types'

export const replyStyles = [
  { id: 'warm', label: '温和专业', hint: '平实地说明研报已完成、在哪里查看' },
  { id: 'concise', label: '极简', hint: '直截了当，省去寒暄和修饰' },
  { id: 'professional', label: '正式', hint: '使用清晰、书面的措辞' },
  { id: 'friendly', label: '轻松', hint: '像同事一样自然地交代结果' },
  { id: 'calm', label: '沉稳', hint: '语气平静、克制' },
] as const satisfies readonly { id: NonNullable<ResearchTask['reply_style']>; label: string; hint: string }[]

export type ReplyStyle = typeof replyStyles[number]['id']
export const DEFAULT_REPLY_STYLE: ReplyStyle = 'warm'

export function normalizeReplyStyle(value: unknown): ReplyStyle {
  return replyStyles.find(({ id }) => id === value)?.id ?? DEFAULT_REPLY_STYLE
}

export const demoChatReplies: Record<ReplyStyle, string> = {
  warm: '我把研报整理好了。摘要和全文都可以查看。',
  concise: '我整理好了。摘要在这边，全文可展开。',
  professional: '我已完成研报整理。请查看摘要与全文。',
  friendly: '这份我整理好啦。点开就能看全文。',
  calm: '我已把内容整理妥当。摘要和全文都在这里。',
}
