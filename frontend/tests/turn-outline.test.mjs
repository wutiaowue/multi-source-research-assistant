import assert from 'node:assert/strict'
import { test } from 'node:test'
import { activeTurnIndex, turnLabel } from '../src/lib/turn-outline.ts'

test('collapses whitespace and truncates a question by Unicode code points', () => {
  assert.equal(turnLabel('  中式台球  四球规则  ', 6), '中式台球 四…')
  assert.equal(turnLabel('甲😀乙', 2), '甲😀…')
  assert.equal(turnLabel('一'.repeat(18)), '一'.repeat(18))
  assert.equal(turnLabel('一'.repeat(19)), '一'.repeat(18) + '…')
})

test('provides a label for an empty question', () => {
  assert.equal(turnLabel(' \n\t '), '（空问题）')
})

test('selects the last turn at or above the reading position', () => {
  const tops = [0, 300, 620, 900]
  assert.equal(activeTurnIndex(tops, 0), 0)
  assert.equal(activeTurnIndex(tops, 299), 0)
  assert.equal(activeTurnIndex(tops, 300), 1)
  assert.equal(activeTurnIndex(tops, 310), 1)
  assert.equal(activeTurnIndex(tops, 620), 2)
  assert.equal(activeTurnIndex(tops, 2000), 3)
})

test('handles a position before the first turn and an empty outline', () => {
  assert.equal(activeTurnIndex([0, 300], -5), 0)
  assert.equal(activeTurnIndex([], 0), -1)
})
