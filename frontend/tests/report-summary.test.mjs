import assert from 'node:assert/strict'
import { test } from 'node:test'
import { reportSummary } from '../src/lib/report-format.ts'

test('extracts the main conclusion and up to three points from a numbered section', () => {
  const intro = '主要结论是以官方发布记录为准。'
  const first = '首条结论保留核实结果与覆盖缺口。'
  const { text, truncated } = reportSummary(`# 发布记录

**研究范围**：回溯官方发布
**资料来源**：官方站点

## 一、核心结论

${intro}

**1. 核实结果**：${first}${'待补查时间仍有覆盖缺口。'.repeat(25)}
- 第二条结论${'保留官方证据。'.repeat(30)}
* 第三条结论${'保留核对结果。'.repeat(15)}
- 第四条结论

## 二、详细资料

无关段落`)
  assert.ok(text.startsWith(intro))
  assert.ok(!text.startsWith('**研究范围**'))
  assert.ok(text.includes(first))
  assert.ok(Array.from(text).length >= 600 && Array.from(text).length <= 620)
  assert.ok(!text.includes('第四条结论'))
  assert.equal(truncated, true)
})

test('omits metadata and keeps the first conclusion point when there is no lead paragraph', () => {
  const { text, truncated } = reportSummary(`# 研报

**重要局限**：未读到原始资料

## 1. 结论

1. 第一条结论。
2. 第二条结论。
3. 第三条结论。
4. 第四条结论。

## 附录

附录内容。`)
  assert.equal(text, '1. 第一条结论。\n\n2. 第二条结论。\n\n3. 第三条结论。')
  assert.equal(truncated, true)
})

test('keeps complete citations in the summary within the visible character budget', () => {
  const citation = '[证据 1 · 原网页](<https://example.org/report>)'
  const { text } = reportSummary(`# 核对\n\n## 核心结论\n\n销量为 42 辆 ${citation}。${'补充。'.repeat(201)} ${citation}`)
  assert.ok(text.startsWith(`销量为 42 辆 ${citation}。`))
  assert.equal(text.match(/https:\/\/example\.org/gu)?.length, 1)
  assert.ok(text.endsWith('…'))
})
