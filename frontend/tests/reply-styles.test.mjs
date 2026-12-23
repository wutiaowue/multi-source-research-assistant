import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { DEFAULT_REPLY_STYLE, normalizeReplyStyle, replyStyles } from '../src/lib/reply-styles.ts'

test('reply style options match the generated backend enum', () => {
  const schema = readFileSync(new URL('../src/api-schema.d.ts', import.meta.url), 'utf8')
  const generated = /reply_style\?: ([^;]+);/.exec(schema)?.[1].match(/"([a-z]+)"/g)
  const ids = replyStyles.map(({ id }) => id)
  assert.deepEqual(ids, ['warm', 'concise', 'professional', 'friendly', 'calm'])
  assert.deepEqual(generated?.map((value) => JSON.parse(value)), ids)
  for (const id of ids) assert.equal(normalizeReplyStyle(id), id)
})

test('unrecognized or unavailable preferences fall back to warm', () => {
  assert.equal(DEFAULT_REPLY_STYLE, 'warm')
  for (const invalid of ['evil', 'Warm', null]) assert.equal(normalizeReplyStyle(invalid), DEFAULT_REPLY_STYLE)
})
