import { active, loadHistory } from './lib/history'
import type { ActiveTask, DailyNewsResponse, ResearchTask, Upload, UploadCatalogResponse } from './types'
import type { HealthSources } from './lib/source-health'

const sampleSources: HealthSources = {
  tavily: { configured: true, ok: true, latency_ms: 118 },
  mysql: {
    configured: true, ok: false, latency_ms: 1000, error: 'timeout', last_failure_at: '2026-01-02T08:30:00Z',
  },
  ragflow: { configured: false },
  mineru: { configured: false },
}

const dailySamples: Record<string, NonNullable<DailyNewsResponse['issue']>['items']> = {
  '2026-01-02': [{
    id: 'demo-1', title: '样例｜打开文档核对无障碍设计',
    summary: '这条样例演示从日报跳转到实际的参考文档。',
    source: 'W3C', original_url: 'https://www.w3.org/WAI/fundamentals/accessibility-intro/',
    published_at: null, category: '设计',
  }, {
    id: 'demo-2', title: '样例｜跟踪模型评测更新',
    summary: '这条样例演示当来源和原文链接缺失时的显示状态。',
    source: null, original_url: null, published_at: null, category: '模型',
  }],
  '2026-01-01': [],
}

const samples = {
  industry: {
    title: '新能源汽车行业动态',
    step: '网络搜索专家整理公开动态',
    conclusion: '样例显示，促销、补能设施扩张和新车型发布是值得持续跟踪的三个方向。',
    table: `| 主题 | 模拟观察 | 后续核对 |
| --- | --- | --- |
| 促销 | 两家样例厂商推出限时优惠 | 核对优惠期限与交付条件 |
| 补能 | 样例城市宣布新增充电站 | 核对建设进度和覆盖范围 |
| 产品 | 新车型集中于主流价格段 | 比较上市价格与实际交付量 |`,
  },
  competitors: {
    title: 'AI 搜索产品比较',
    step: '网络搜索专家对比产品资料',
    conclusion: '样例产品分别适合实时问答、文献检索和内部知识查找，可按频率与引用要求选择。',
    table: `| 虚构产品 | 检索方式 | 引用能力 | 价格示意 |
| --- | --- | --- | --- |
| 产品 A | 实时网页 | 段落级引用 | 免费版 |
| 产品 B | 学术索引 | 文献级引用 | 月度订阅 |
| 产品 C | 企业知识库 | 文档级引用 | 按席位 |`,
  },
  sales: {
    title: '季度销售趋势',
    step: '数据库专家汇总销量，知识库专家核对口径',
    conclusion: '模拟季度共销售 3,450 件，第三个月较第二个月增长约 17%。增长原因仍需结合促销和渠道数据核对。',
    table: `| 月份 | 模拟销量 | 环比 |
| --- | ---: | ---: |
| 第 1 月 | 1,000 | — |
| 第 2 月 | 1,130 | 13% |
| 第 3 月 | 1,320 | 17% |`,
  },
  document: {
    title: '附件要点整理',
    step: '主智能体直接整理样例附件',
    conclusion: '本示例用虚构的项目周报演示如何区分进展、风险和待办。',
    table: `| 类型 | 模拟内容 |
| --- | --- |
| 进展 | 已完成 12 项计划工作中的 9 项 |
| 风险 | 样例供应商交付日期待确认 |
| 待办 | 项目组需复核下一阶段验收口径 |`,
  },
}

const tasks = new Map<string, {
  started: number | null; question: string; attachments: string[]; task: ResearchTask; result: string; step: string
}>()
const deletedSessions = new Set<string>()

function advanceQueue() {
  const now = Date.now()
  let slots = 2
  for (const entry of tasks.values()) {
    const { task } = entry
    if (task.state !== 'queued' && task.state !== 'running') continue
    if (entry.started === null && slots === 0) continue
    entry.started ??= now
    const elapsed = now - entry.started
    const progress = [
      { kind: 'running', message: `模拟研搜 · ${entry.step}` },
      { kind: 'running', message: '正在生成样例研报' },
      { kind: 'completed', message: '样例研报已生成' },
    ]
    const step = elapsed >= 2400 ? 2 : elapsed >= 1200 ? 1 : 0
    task.events = [...task.events.slice(0, 1), ...progress.slice(0, step + 1)]
    if (step === 2) {
      task.state = 'completed'
      task.markdown = entry.result
    } else {
      task.state = 'running'
      slots--
    }
  }
}

function demoId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

function catalogUploads(): Upload[] {
  const turns = new Map(loadHistory().conversations.flatMap((item) =>
    item.turns.map((turn) => [turn.task.id, turn] as const),
  ))
  for (const [id, entry] of tasks) turns.set(id, entry)
  const uploads = [...turns.values()].flatMap((turn) =>
    active(turn.task) || deletedSessions.has(turn.task.session_id) ? [] : turn.attachments.map((name, index) => ({
      upload_id: `${turn.task.id}-${index}`,
      session_id: turn.task.session_id,
      name,
      size: 0,
      created_at: turn.task.sent_at ?? '',
    })),
  )
  return uploads.sort((first, second) => second.created_at.localeCompare(first.created_at) ||
    second.upload_id.localeCompare(first.upload_id))
}

function startTask(body: FormData) {
  const prompt = String(body.get('question') ?? '')
  const previousSession = body.get('session_id')
  const editId = body.get('edit_task_id')
  const original = typeof editId === 'string' ? tasks.get(editId) : undefined
  const replacing = original && original.task.session_id === previousSession &&
    (original.task.state === 'running' || original.task.state === 'queued')
  const attachments = body.getAll('files').flatMap((file) => typeof file === 'string' ? [] : [file.name])
  attachments.push(...body.getAll('retained_files').map(String))
  const reuse = body.get('reuse_files')
  const saved = reuse || editId ? loadHistory().conversations.find((item) => item.id === previousSession) : undefined
  if (editId) {
    attachments.push(...(original?.task.session_id === previousSession ? original.attachments
      : saved?.turns.find((turn) => turn.task.id === editId)?.attachments ?? []))
  }
  if (typeof reuse === 'string') {
    const references = JSON.parse(reuse) as { task_id: string; name: string }[]
    for (const reference of references) {
      const entry = tasks.get(reference.task_id)
      const available = entry?.task.session_id === previousSession ? entry.attachments
        : saved?.turns.find((turn) => turn.task.id === reference.task_id)?.attachments
      if (!available?.includes(reference.name)) {
        return Response.json({ detail: '该附件不在当前会话的历史中', code: 'ATTACHMENT_UNAVAILABLE' }, { status: 409 })
      }
      attachments.push(reference.name)
    }
  }
  const catalogIds = body.getAll('catalog_upload_ids')
  if (catalogIds.length) {
    const catalog = new Map(catalogUploads().map((upload) => [upload.upload_id, upload.name]))
    for (const id of catalogIds) {
      const name = catalog.get(String(id))
      if (!name) {
        return Response.json({ detail: '附件库中的文件不可用，请重新选择附件', code: 'ATTACHMENT_UNAVAILABLE' }, { status: 409 })
      }
      if (attachments.includes(name)) {
        return Response.json({ detail: '本次上传包含重名文件' }, { status: 422 })
      }
      attachments.push(name)
    }
  }
  const sample = /附件|上传的文件/.test(prompt) ? samples.document
    : /销量|销售/.test(prompt) ? samples.sales
      : /搜索产品|竞品/.test(prompt) ? samples.competitors : samples.industry
  const task: ResearchTask = {
    id: demoId(),
    sent_at: new Date().toISOString(),
    session_id: typeof previousSession === 'string' ? previousSession : demoId(),
    state: 'queued',
    events: [{ kind: 'queued', message: '正在准备演示任务' }],
    markdown: '',
    files: [],
  }
  const result = `# ${sample.title} · 样例研报

> 演示使用虚构样例。主智能体按问题决定是否委派专家。附件仅展示文件名。

## 结论

${sample.conclusion}

## 样例数据

${sample.table}

**模拟研搜过程**　${sample.step}

${typeof previousSession === 'string' ? '这是同一会话中的一次追问演示，可在对话中切换前后的报告。' : '可以在当前会话继续追问，体验生成下一份报告的流程。'}`
  if (replacing) tasks.delete(original.task.id)
  tasks.set(task.id, { started: null, question: prompt.trim(), attachments, task, result, step: sample.step })
  return Response.json({ ...task, replaced_id: replacing ? editId : undefined }, { status: 202 })
}

export function demoRequest(path: string, options?: RequestInit): Response {
  const [route, query] = path.split('?', 2)
  if (route === '/api/daily') {
    const dates = Object.keys(dailySamples)
    const date = new URLSearchParams(query).get('date') ?? dates[0]
    const items = date && Object.hasOwn(dailySamples, date) ? dailySamples[date] : undefined
    if (!date || !items) return Response.json({ detail: '没有该日期的日报' }, { status: 404 })
    const daily: DailyNewsResponse = {
      dates, last_success_at: null, fetch_failed: false,
      issue: {
        date, canonical_url: null, attribution: { name: null, url: null },
        lead_title: null, lead_summary: null, items,
      },
    }
    return Response.json(daily)
  }
  if (route === '/api/health') {
    const usage = new URLSearchParams(query).has('usage_start')
      ? { usage: { input_tokens: 12400, output_tokens: 3000, measured_tasks: 3, missing_tasks: 0 } }
      : {}
    return Response.json({
      status: 'ok', services: { deepseek: true, web: true, database: true, knowledge: false }, sources: sampleSources, ...usage,
    })
  }
  if (route === '/api/uploads') {
    const options = new URLSearchParams(query)
    const limit = Number(options.get('limit') ?? 30)
    const offset = Number(options.get('offset') ?? 0)
    const uploads = catalogUploads()
    const result: UploadCatalogResponse = {
      uploads: uploads.slice(offset, offset + limit),
      next_offset: offset + limit < uploads.length ? offset + limit : null,
    }
    return Response.json(result)
  }
  if (path === '/api/tasks' && options?.body instanceof FormData) return startTask(options.body)
  if (route === '/api/tasks') {
    const states = (new URLSearchParams(query).get('state') ?? 'queued,running').split(',')
    if (states.some((state) => state !== 'queued' && state !== 'running')) {
      return Response.json({ detail: '仅支持查询排队中和运行中的任务' }, { status: 422 })
    }
    advanceQueue()
    const queue: ActiveTask[] = []
    for (const { task, question } of tasks.values()) {
      const { id, session_id, state, sent_at } = task
      if ((state === 'queued' || state === 'running') && states.includes(state) && sent_at) {
        queue.push({ id, session_id, state, sent_at, question: Array.from(question).slice(0, 40).join('') })
      }
    }
    return Response.json({ tasks: queue })
  }

  const [, , , id, action] = path.split('/')
  if (!id) return Response.json({ code: 'TASK_NOT_FOUND', detail: '演示任务已结束' }, { status: 404 })
  if (path.startsWith('/api/history/') && options?.method === 'DELETE') {
    deletedSessions.add(id)
    for (const [key, entry] of tasks) {
      if (entry.task.session_id === id) tasks.delete(key)
    }
    return Response.json({ id })
  }
  const entry = tasks.get(id)
  if (!entry) return Response.json({ code: 'TASK_NOT_FOUND', detail: '演示任务已结束' }, { status: 404 })
  const { task } = entry
  if (action === 'recall') {
    if (task.state !== 'running' && task.state !== 'queued') {
      return Response.json({ detail: '任务已结束，无法撤回' }, { status: 409 })
    }
    tasks.delete(id)
    return Response.json({ id })
  }
  if (task.state === 'cancelled' || task.state === 'completed') return Response.json(task)
  if (action === 'cancel') {
    task.state = 'cancelled'
    task.events.push({ kind: 'cancelled', message: '已取消演示任务' })
    return Response.json(task)
  }

  advanceQueue()
  return Response.json(task)
}
