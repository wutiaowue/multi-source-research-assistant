import type { SettingsSection } from './route'

const styleKeywords = ['语气', '温和专业', '极简', '正式', '轻松', '沉稳', 'warm', 'concise', 'professional', 'friendly', 'calm']
const usageKeywords = ['token', '用量', '输入', '输出']
const modelKeywords = ['DeepSeek', 'Base URL', 'API Key', '上下文窗口', '最大输出', '压缩阈值', 'context']
const serviceKeywords = ['DEEPSEEK_API_KEY', 'TAVILY_API_KEY', 'MYSQL', 'RAGFLOW', 'MINERU']

export const SETTINGS_SECTIONS = [
  { id: 'general', group: '设置', label: '通用', keywords: ['回复风格', ...styleKeywords, '今日用量', ...usageKeywords] },
  { id: 'models', group: '功能', label: '模型', keywords: ['模型', ...modelKeywords, '加载模型'] },
  { id: 'services', group: '功能', label: '服务与配置', keywords: ['配置状态', ...serviceKeywords, '复制配置状态'] },
] as const

export const SETTINGS_ITEMS = [
  { id: 'reply-style', section: 'general', title: '回复风格', hint: '选择对话回复的语气', keywords: styleKeywords },
  { id: 'usage', section: 'general', title: '今日用量', hint: '查看输入和输出 Token', keywords: usageKeywords },
  { id: 'model-list', section: 'models', title: '模型列表', hint: '查看、编辑和切换默认模型', keywords: modelKeywords },
  { id: 'model-add', section: 'models', title: '新增自定义模型', hint: '连接服务并加载模型', keywords: modelKeywords },
  { id: 'config-status', section: 'services', title: '配置状态', hint: '查看各服务的配置情况', keywords: serviceKeywords },
  { id: 'copy-config', section: 'services', title: '复制配置状态', hint: '复制服务配置摘要', keywords: ['剪贴板'] },
] as const

export type SettingsSearchResult = { item: typeof SETTINGS_ITEMS[number]; section: SettingsSection }

function normalize(text: string) {
  return text.normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')
}

export function searchSettings(term: string): SettingsSearchResult[] {
  const query = normalize(term)
  if (!query) return []
  return SETTINGS_ITEMS.filter(({ title, hint, keywords }) => normalize([title, hint, ...keywords].join(' ')).includes(query))
    .map((item) => ({ item, section: item.section }))
}
