type MarkdownNode = {
  type: string
  children?: MarkdownNode[]
  value?: string
}

const fieldBreak = /\n {0,3}$/
const colon = /^[ \t]*[：:]/

// Older reports can still be loaded from browser history with only soft breaks between fields.
export function remarkReportFields() {
  return (tree: { children: MarkdownNode[] }) => {
    let titleSeen = false
    let bodyStarted = false
    tree.children = tree.children.flatMap((block) => {
      if (block.type === 'heading' || block.type === 'thematicBreak') {
        if (titleSeen) bodyStarted = true
        if (block.type === 'heading') titleSeen = true
      }
      if (!titleSeen || bodyStarted || block.type !== 'paragraph' || !block.children) return [block]

      const paragraphs: MarkdownNode[] = []
      let children: MarkdownNode[] = []
      block.children.forEach((node, index, inline) => {
        const previous = children.at(-1)
        const next = inline[index + 1]
        const label = node.children?.at(-1)?.value ?? ''
        const isField = node.type === 'strong' && (
          /[：:]$/.test(label) || (next?.type === 'text' && colon.test(next.value ?? ''))
        )
        if (isField && previous?.type === 'text' && fieldBreak.test(previous.value ?? '')) {
          const value = previous.value!.replace(fieldBreak, '')
          children.pop()
          if (value) children.push({ ...previous, value })
          paragraphs.push({ type: 'paragraph', children })
          children = []
        }
        children.push(node)
      })
      return [...paragraphs, { type: 'paragraph', children }]
    })
  }
}

export function reportSummary(markdown: string) {
  const lines = markdown.split('\n')
  const label = /^(?:#{1,6}\s+|\*\*)?(?:总结|结论|摘要|核心发现|关键发现)(?:\*\*)?\s*[:：]?(?:\*\*)?\s*/
  const conclusion = [...lines].reverse().findIndex((line) => label.test(line.trim()))
  const content = conclusion >= 0 ? lines.slice(lines.length - conclusion - 1) : lines
  if (conclusion >= 0 && content[0] !== undefined) content[0] = content[0].trim().replace(label, '')
  const paragraphs = content.map((line) => line.trim()).filter((line) => line && !/^(#|\||```|[-*_]{3,}$)/.test(line))
  const text = paragraphs.slice(0, conclusion >= 0 ? 3 : 2).join('\n\n')
  const points = Array.from(text)
  return points.length > 320 ? `${points.slice(0, 320).join('')}…` : text
}
