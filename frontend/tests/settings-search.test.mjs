import assert from 'node:assert/strict'
import { test } from 'node:test'
import { searchSettings } from '../src/lib/settings-sections.ts'

test('finds real setting items in their sections and in display order', () => {
  const results = searchSettings('模型')
  assert.deepEqual(results.map(({ item, section }) => [item.id, section]), [
    ['model-list', 'models'], ['model-add', 'models'],
  ])
  assert.deepEqual(searchSettings('回复风格').map(({ item }) => item.id), ['reply-style'])
  assert.deepEqual(searchSettings('TAVILY').map(({ item, section }) => [item.id, section]), [
    ['config-status', 'services'],
  ])
})

test('normalizes case, surrounding spaces and full-width input', () => {
  assert.deepEqual(searchSettings('  base　URL  '), searchSettings('Base URL'))
  assert.deepEqual(searchSettings('　ＴＡＶＩＬＹ　'), searchSettings('TAVILY'))
})

test('returns no results for blank or unmatched queries', () => {
  for (const query of ['', '　 ', 'zzz']) assert.deepEqual(searchSettings(query), [])
})
