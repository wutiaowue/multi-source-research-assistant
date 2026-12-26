import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compactThreshold, contextPercent, sessionContext, sessionContextTokens, stateOf } from '../src/lib/context-ring.ts'

const turn = (input, output, compact = false) => ({ task: { events: compact ? [{ kind: 'compact' }] : [],
  usage: { input_tokens: input, output_tokens: output } } })

test('sums every turn, and a compact event restarts the total including that turn', () => {
  assert.equal(sessionContextTokens([]), 0)
  assert.equal(sessionContextTokens([turn(50, 10), turn(80, 20), {task: {events: []}}]), 160)
  assert.equal(sessionContextTokens([turn(50, 10), turn(80, 20, true), turn(2, 8)]), 110)
})

test('shows the latest compaction estimate until live usage replaces it', () => {
  const reset = turn(0, 0)
  reset.task.events = [{ kind: 'compact', baseline_tokens: 9000 }, { kind: 'compact' },
    { kind: 'compact', baseline_tokens: 7000 }]
  assert.deepEqual(sessionContext([turn(500, 200), reset]), { tokens: 7000, estimated: true })
  reset.task.usage = { input_tokens: 7000, output_tokens: 210 }
  assert.deepEqual(sessionContext([reset]), { tokens: 7210, estimated: false })
  assert.deepEqual(sessionContext([reset, turn(2, 8)]), { tokens: 7220, estimated: false })
  assert.deepEqual(sessionContext([reset, turn(0, 0, true)]), { tokens: 0, estimated: false })
})

test('usage from a later turn accumulates on an unmeasured reset', () => {
  const reset = turn(0, 0)
  reset.task.events = [{ kind: 'compact', baseline_tokens: 7000 }]
  assert.deepEqual(sessionContext([reset, turn(2, 8)]), { tokens: 7010, estimated: true })
})

test('compaction after a report resets its billed usage and awaits the next reading', () => {
  const reset = turn(700, 42)
  reset.task.events = [{ kind: 'compact', after_turn: true }]
  assert.deepEqual(sessionContext([turn(500, 200), reset]), { tokens: 1442, estimated: false })
  reset.task.events.push({ kind: 'compact', after_turn: true, baseline_tokens: 600 })
  assert.deepEqual(sessionContext([turn(500, 200), reset]), { tokens: 600, estimated: true })
  assert.deepEqual(sessionContext([reset, turn(300, 20), turn(2, 8)]), { tokens: 330, estimated: false })
})

test('in-flight compaction replaces only the usage before its last reset', () => {
  const reset = turn(700, 42)
  reset.task.events = [{kind: 'compact', baseline_tokens: 350, usage_before_reset: 742}]
  assert.deepEqual(sessionContext([turn(500, 200), reset]), {tokens: 350, estimated: true})
  reset.task.usage.input_tokens += 120
  assert.deepEqual(sessionContext([reset, turn(7, 3)]), {tokens: 130, estimated: false})
  reset.task.events.push({kind: 'compact', baseline_tokens: 80, usage_before_reset: 862})
  assert.deepEqual(sessionContext([reset]), {tokens: 80, estimated: true})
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
