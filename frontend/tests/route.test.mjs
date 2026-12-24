import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseRoute, SETTINGS_HASH } from '../src/lib/route.ts'

test('opens settings at its exact hash with or without a query', () => {
  assert.equal(SETTINGS_HASH, '#/settings')
  assert.equal(parseRoute(SETTINGS_HASH), 'settings')
  assert.equal(parseRoute('#/settings?x=1'), 'settings')
})

test('leaves other hashes in the primary workspace', () => {
  for (const hash of ['', '#/', '#/daily', '#/Settings', '#/settings/model', '#question']) {
    assert.equal(parseRoute(hash), 'primary')
  }
})
