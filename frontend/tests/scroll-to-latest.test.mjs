import assert from 'node:assert/strict'
import { test } from 'node:test'
import { shouldShowScrollToLatest } from '../src/lib/scroll-to-latest.ts'

function atDistance(distance, visible, followsLatest = false) {
  return shouldShowScrollToLatest({ scrollHeight: 1000, clientHeight: 400, scrollTop: 600 - distance }, followsLatest, visible)
}

test('shows beyond 160 px and hides below 48 px', () => {
  assert.equal(atDistance(161, false), true)
  assert.equal(atDistance(47, true), false)
})

test('keeps visibility between 48 and 160 px, inclusive', () => {
  for (const distance of [48, 60, 160]) {
    assert.equal(atDistance(distance, false), false)
    assert.equal(atDistance(distance, true), true)
  }
})

test('hides if content fits, including a one-pixel rounding difference', () => {
  for (const scrollHeight of [400, 401]) {
    assert.equal(shouldShowScrollToLatest({ scrollHeight, clientHeight: 400, scrollTop: 0 }, false, true), false)
  }
})

test('hides while the conversation automatically follows the latest message', () => {
  for (const distance of [60, 119, 200]) {
    assert.equal(atDistance(distance, true, true), false)
  }
})
