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
  const lines = markdown.split('\n').map((line) => line.trim())
  const label = /^(?:#{1,6}\s+|\*\*)?(?:(?:\d+[.、)]|[一二三四五六七八九十]+[、.)])\s*)?(?:总结|结论|摘要|核心结论|核心发现|关键发现)/u
  const point = /^(?:(?:\*\*)?\d+[.、)]\s*|[-*]\s+)/u
  const sectionBreak = /^(?:#{1,6}\s|[-*_]{3,}$)/u
  const metadata = /^\*\*(?:研究范围|研究问题|资料来源|使用来源|来源|报告日期|生成日期|统计口径(?:说明)?|重要局限)(?:[：:])?\*\*/u
  const isContent = (line: string) => !sectionBreak.test(line) && !metadata.test(line) && !/^(?:\||```)/u.test(line)
  const conclusion = lines.findIndex((line) => label.test(line))
  const end = lines.findIndex((line, index) => index > conclusion && sectionBreak.test(line))
  const inline = lines[conclusion]?.match(/^(?!#).*?[:：](?:\*\*)?\s*(.+)$/u)?.[1] ?? ''
  const body = conclusion < 0 ? lines : [inline, ...lines.slice(conclusion + 1, end < 0 ? undefined : end)]
  const paragraphs = body.filter(isContent).join('\n').trim().split(/\n\s*\n/u).filter(Boolean)
  const first = paragraphs[0]?.split('\n').filter((line) => !point.test(line)).join('\n') ?? ''
  const bullets = body.filter((line) => point.test(line))
  const selected = bullets.length ? [first, ...bullets.slice(0, 3)] : paragraphs.slice(0, 3)
  if (conclusion >= 0 && !bullets.length && selected.length < 3) {
    selected.push(...lines.slice(0, conclusion).filter((line) => line && isContent(line) && !point.test(line)).slice(-(3 - selected.length)).reverse())
  }
  const bodyText = selected.filter(Boolean).join('\n\n')
  const links = /\[([^\]\n]+)\]\((?:<[^>\n]+>|[^)\n]+)\)/gu
  let text = ''
  let remaining = 620
  let start = 0
  function append(plain: string) {
    const characters = Array.from(plain)
    text += characters.slice(0, characters.length > remaining ? Math.max(0, remaining - 1) : remaining).join('')
    remaining -= characters.length
  }
  for (const link of bodyText.matchAll(links)) {
    append(bodyText.slice(start, link.index))
    remaining -= Array.from(link[1] ?? '').length
    if (remaining < 0) break
    text += link[0]
    start = link.index + link[0].length
  }
  if (remaining >= 0) append(bodyText.slice(start))
  return {
    text: remaining < 0 ? `${text.trimEnd()}…` : text,
    truncated: remaining < 0 || bullets.length > 3 || paragraphs.length > selected.length ||
      (conclusion >= 0 && lines.some((line, index) => (index < conclusion || (end >= 0 && index >= end)) && line && isContent(line))),
  }
}
