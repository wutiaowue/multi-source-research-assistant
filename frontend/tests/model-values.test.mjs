import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseModelValue } from '../src/lib/model-values.ts'

test('accepts integer, decimal shorthand, case insensitive K/M and window percentages', () => {
  for (const [input, tokens] of [['128k', 128000], ['512K', 512000], ['1m', 1000000], ['128000', 128000], ['1.5K', 1500]]) {
    assert.equal(parseModelValue(input, ''), tokens)
  }
  assert.equal(parseModelValue('80%', 'custom', 1024), 819)
  assert.equal(parseModelValue('1.25', ''), undefined)
  assert.equal(parseModelValue('0', ''), 0)
})

test('uses the matched model or the first valid value if it is missing', () => {
  const text = 'bad, gpt-6=1m, deepseek-chat=64k，256K'
  assert.equal(parseModelValue(text, 'deepseek-chat'), 64000)
  assert.equal(parseModelValue(text, 'gpt-6'), 1000000)
  assert.equal(parseModelValue(text, 'unknown'), 1000000)
  assert.equal(parseModelValue('unknown=?, 123', 'unknown'), 123)
})
