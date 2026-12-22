import { useEffect, useId, useState, type RefObject } from 'react'

export function ReportNavigation({ body }: { body: RefObject<HTMLDivElement | null> }) {
  const [headings, setHeadings] = useState<HTMLElement[]>([])
  const [query, setQuery] = useState('')
  const [matches, setMatches] = useState<Range[]>([])
  const [position, setPosition] = useState(-1)
  const queryId = useId()

  useEffect(() => {
    setHeadings(Array.from(body.current?.querySelectorAll<HTMLElement>('h1, h2, h3') ?? []))
  }, [body])

  useEffect(() => {
    const term = query.trim()
    const ranges: Range[] = []
    if (term && body.current) {
      const expression = new RegExp(term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'giu')
      const walker = document.createTreeWalker(body.current, NodeFilter.SHOW_TEXT)
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.parentElement?.closest('button, [hidden], .evidence-citation')) continue
        for (const match of (node.textContent ?? '').matchAll(expression)) {
          const range = document.createRange()
          range.setStart(node, match.index)
          range.setEnd(node, match.index + match[0].length)
          ranges.push(range)
        }
      }
    }
    setMatches(ranges)
    setPosition(-1)
    if (ranges.length && CSS.highlights && typeof Highlight !== 'undefined') {
      const highlight = new Highlight()
      for (const range of ranges) highlight.add(range)
      CSS.highlights.set('report-search', highlight)
    }
    return () => { CSS.highlights?.delete('report-search') }
  }, [body, query])

  function findNext() {
    if (!matches.length) return
    const next = (position + 1) % matches.length
    setPosition(next)
    matches[next]?.startContainer.parentElement?.scrollIntoView({ block: 'center' })
  }

  return <details className="report-navigation">
    <summary>目录与查找</summary>
    <form onSubmit={(event) => { event.preventDefault(); findNext() }}>
      <label className="sr-only" htmlFor={queryId}>在研报中查找</label>
      <input id={queryId} type="search" value={query} placeholder="在研报中查找" maxLength={120}
        onChange={(event) => setQuery(event.target.value)} />
      <button type="submit" disabled={!matches.length}>下一处</button>
      {query.trim() && <span role="status">{position >= 0 ? `${position + 1} / ` : ''}{matches.length} 处</span>}
    </form>
    {headings.length > 0 && <nav aria-label="研报目录">
      {headings.map((heading, index) => <button type="button" key={index} data-level={heading.tagName}
        onClick={() => {
          heading.tabIndex = -1
          heading.focus({ preventScroll: true })
          heading.scrollIntoView({ block: 'start' })
        }}>{heading.textContent}</button>)}
    </nav>}
  </details>
}
