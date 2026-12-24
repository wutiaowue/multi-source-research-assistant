import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compactThreshold, contextPercent, sessionContextTokens, stateOf } from '../src/lib/context-ring.ts'

const turn = (input, output, compact = false) => ({ task: { events: compact ? [{ kind: 'compact' }] : [],
  usage: { input_tokens: input, output_tokens: output } } })

test('sums every turn, and a compact event restarts the total including that turn', () => {
  assert.equal(sessionContextTokens([]), 0)
  assert.equal(sessionContextTokens([turn(50, 10), turn(80, 20), {task: {events: []}}]), 160)
  assert.equal(sessionContextTokens([turn(50, 10), turn(80, 20, true), turn(2, 8)]), 110)
})

test('floors session usage percentage and never returns 100', () => {
  assert.equal(contextPercent(0, 128000), 0)
  assert.equal(contextPercent(14720, 128000), 11)
  assert.equal(contextPercent(128000, 128000), 99)
  assert.equal(contextPercent(146502, 128000), 99)
  assert.equal(contextPercent(-200, 128000), 0)
  assert.equal(contextPercent(3, 0), 0)
  assert.equal(compactThreshold(1024, 0), 819)
  assert.equal(compactThreshold(1024, 600), 600)
})

test('marks 70–90 percent as warning and 91 percent and above as danger', () => {
  assert.deepEqual([0, 69, 70, 90, 91, 100].map(stateOf), ['ok', 'ok', 'warn', 'warn', 'danger', 'danger'])
})
