import assert from 'node:assert/strict'
import { test } from 'node:test'
import { contextPercent, stateOf } from '../src/lib/context-ring.ts'

test('rounds input plus output to the nearest percent and clamps to the context window', () => {
  assert.equal(contextPercent(undefined, 128000), 0)
  assert.equal(contextPercent({ input_tokens: 14000, output_tokens: 560 }, 128000), 11)
  assert.equal(contextPercent({ input_tokens: 14000, output_tokens: 720 }, 128000), 12)
  assert.equal(contextPercent({ input_tokens: 128000, output_tokens: 10 }, 128000), 100)
  assert.equal(contextPercent({ input_tokens: -200, output_tokens: 0 }, 128000), 0)
  assert.equal(contextPercent({ input_tokens: 2, output_tokens: 1 }, 0), 0)
})

test('marks 70–90 percent as warning and 91 percent and above as danger', () => {
  assert.deepEqual([0, 69, 70, 90, 91, 100].map(stateOf), ['ok', 'ok', 'warn', 'warn', 'danger', 'danger'])
})
