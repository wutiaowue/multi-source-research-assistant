import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseRoute, settingsHash, SETTINGS_HASH } from '../src/lib/route.ts'

test('opens settings at its exact hash with or without a query', () => {
  assert.equal(SETTINGS_HASH, '#/settings')
  assert.deepEqual(parseRoute(SETTINGS_HASH), { view: 'settings', section: 'general' })
  assert.deepEqual(parseRoute('#/settings?x=1'), { view: 'settings', section: 'general' })
  assert.deepEqual(parseRoute('#/settings/models'), { view: 'settings', section: 'models' })
  assert.deepEqual(parseRoute('#/settings/services?x=1'), { view: 'settings', section: 'services' })
})

test('leaves other hashes in the primary workspace', () => {
  for (const hash of ['', '#/', '#/daily', '#/Settings', '#/settings/unknown', '#/settings/models/extra', '#question']) {
    assert.deepEqual(parseRoute(hash), { view: 'primary' })
  }
})

test('round-trips each settings section', () => {
  for (const section of ['general', 'models', 'services']) {
    assert.equal(settingsHash(section), `#/settings/${section}`)
    assert.deepEqual(parseRoute(settingsHash(section)), { view: 'settings', section })
  }
})
