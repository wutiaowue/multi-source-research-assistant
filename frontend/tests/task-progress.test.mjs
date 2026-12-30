import assert from 'node:assert/strict'
import { test } from 'node:test'
import { newestTaskSnapshot, taskTimeline } from '../src/lib/task-progress.ts'

test('updates each real source step once across full snapshots', () => {
  const start = [
    { kind: 'queued', message: '任务已提交' },
    { kind: 'running', message: '已开始处理问题' },
    { kind: 'tool', step_id: 2, tool: 'read_uploaded_file', message: '正在读取附件' },
    { kind: 'tool', step_id: 3, tool: 'search_web', message: '正在检索公开资料' },
    { kind: 'tool_result', step_id: 3, tool: 'search_web', message: '网页检索完成', duration_ms: 550, sources_count: 4 },
  ]
  const old = taskTimeline(start, 'running')
  assert.equal(old.find((step) => step.key === 'source:2').state, 'running')
  const recovered = taskTimeline([...start,
    { kind: 'tool_result', step_id: 2, tool: 'read_uploaded_file', message: '附件读取完成', duration_ms: 612 },
    { kind: 'scope', message: '正在核对口径' },
    { kind: 'export', message: '正在整理研报' },
  ], 'completed')
  assert.deepEqual(recovered.map((step) => step.key), ['queued', 'source:2', 'source:3', 'scope', 'export'])
  assert.deepEqual(recovered.map((step) => step.state), Array(5).fill('done'))
  assert.equal(recovered[2].sources, 4)
  assert.equal(recovered[1].duration, 612)
})

test('reconstructs safe legacy steps and marks unfinished sources after cancellation', () => {
  const events = [
    { kind: 'finding', message: '内部结果' },
    { kind: 'think', message: '模型推理' },
    { kind: 'tool', tool: 'task', message: '专家指令', args: '内部资料' },
    { kind: 'tool', tool: 'search_web', message: '检索请求', args: '查询原文' },
  ]
  assert.deepEqual(taskTimeline(events, 'cancelled'), [{
    key: 'old:3', label: '检索公开资料未完成', state: 'stopped',
  }])
})

test('keeps exact original pages distinct and ignores missing or unsafe source URLs', () => {
  const first = 'https://example.org/rules?version=2#scope'
  const second = 'https://example.org/appendix'
  const urls = [first, second, undefined, 'javascript:alert(1)', 'https://user:pass@example.org/']
  const events = urls.map((source_url, step_id) => ({
    kind: 'tool_result', tool: 'read_web_source', step_id,
    message: source_url ? '已查阅网页原文' : '已查阅网页原文 · example.org', source_url,
  }))
  const steps = taskTimeline(events, 'completed')
  assert.deepEqual(steps.map((step) => step.source), [
    { href: first, label: 'example.org' },
    { href: second, label: 'example.org' },
    undefined, undefined, undefined,
  ])
  assert.equal(steps[2].label, '已查阅网页原文 · example.org')
})

test('keeps the newest draft across reconnect and accepts each terminal status once', () => {
  const running = { state: 'running', revision: 3, draft: '旧正文', events: [] }
  const reset = { state: 'running', revision: 4, events: [] }
  assert.equal(newestTaskSnapshot(running, reset), reset)
  assert.equal(newestTaskSnapshot(reset, running), reset)
  assert.equal(newestTaskSnapshot(reset, { state: 'queued', revision: 1, events: [] }), reset)
  for (const state of ['completed', 'cancelled', 'failed']) {
    const terminal = { state, revision: 5, events: [] }
    assert.equal(newestTaskSnapshot(reset, terminal), terminal)
    assert.equal(newestTaskSnapshot(terminal, running), terminal)
  }
})
