import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import Markdown from 'react-markdown'

test('normalized fields form separate paragraphs without a formatting plugin', () => {
  const fixture = new URL('../../tests/fixtures/report_fields.json', import.meta.url)
  const { normalized } = JSON.parse(readFileSync(fixture, 'utf8'))
  const output = renderToStaticMarkup(createElement(Markdown, null, normalized))
  assert.match(output, /<p><strong>资料来源<\/strong>：公开月报<\/p>\s*<p><strong>统计口径：<\/strong> 国内零售<\/p>/u)
  assert.match(output, /<p>正文相邻行\n保持原样。<\/p>/u)
})
