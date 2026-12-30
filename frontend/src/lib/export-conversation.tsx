import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Conversation } from '../types'
import { conversationTitle, statusText } from './history'
import { styleClassNames } from './style-names'

function literal(text: string) {
  return text.replace(/[\\`*_{}[\]<>#|!]/g, '\\$&')
}

export function exportConversation(item: Conversation, format: 'md' | 'pdf') {
  const title = conversationTitle(item).replace(/\s+/g, ' ')
  const filename = title.replace(/[\\/:*?"<>|]/g, '_').slice(0, 80)
  const sections = item.turns.map(({ question, timeRange, attachments, task }, i) => [
    `## 第 ${i + 1} 轮 · ${statusText[task.state]}`,
    literal(question).split('\n').map((line) => '> ' + line).join('\n'),
    timeRange && '时间范围：' + literal(timeRange),
    attachments.length && '附件：' + literal(attachments.join('、')),
    task.markdown || task.notice || task.events.at(-1)?.message,
  ].filter(Boolean).join('\n\n'))
  const content = '# ' + literal(title) + '\n\n' + sections.join('\n\n---\n\n')
  if (format === 'md') {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
    link.download = filename + '.md'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    return
  }

  // Print the target conversation without switching the workspace or losing its draft.
  const paper = document.createElement('article')
  paper.className = styleClassNames('conversation-print markdown')
  document.body.append(paper)
  const root = createRoot(paper)
  const previousTitle = document.title
  try {
    flushSync(() => root.render(
      <Markdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={['img']}>{content}</Markdown>,
    ))
    document.title = filename
    window.print()
  } finally {
    document.title = previousTitle
    root.unmount()
    paper.remove()
  }
}
