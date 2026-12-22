import assert from 'node:assert/strict'
import { test } from 'node:test'
import { researchTemplates } from '../src/lib/research-templates.ts'
import { QUESTION_MAX_CHARS } from '../src/limits.ts'

test('the research template catalog contains four templates with unique IDs', () => {
  assert.equal(researchTemplates.length, 4)
  assert.equal(new Set(researchTemplates.map(({ id }) => id)).size, researchTemplates.length)
})

test('each template has a valid question and a suggested source', () => {
  for (const { id, question, source } of researchTemplates) {
    assert.ok(question.trim(), `${id} must have a question`)
    assert.ok(question.length <= QUESTION_MAX_CHARS, `${id} exceeds the question limit of ${QUESTION_MAX_CHARS}`)
    assert.ok(source.trim(), `${id} must have a suggested source`)
  }
})
