import { active, loadHistory } from './lib/history'
import { compactThreshold, sessionContextTokens } from './lib/context-ring'
import type { ModelInput } from './lib/models'
import { demoChatReplies, normalizeReplyStyle } from './lib/reply-styles'
import type { ActiveTask, ModelList, ResearchTask, TaskEvent, Upload, UploadCatalogResponse } from './types'
import { demoAnswer, demoResearchExtras, demoStatus, samples } from './demo-data'

const modelCatalog: ModelList = {
  default: 'deepseek-flash',
  models: [
    { id: 'deepseek-flash', label: 'DeepSeek Flash', model: 'deepseek-flash', provider: 'deepseek', context_window: 128000,
      max_output: 8192, compact_threshold: 0,
      base_url: '', has_key: true, builtin: true, supports_thinking: true },
    { id: 'demo-extended', label: '长上下文样例', model: 'demo-extended', provider: 'deepseek', context_window: 256000,
      max_output: 8192, compact_threshold: 0,
      base_url: '', has_key: true, builtin: false, supports_thinking: false },
  ],
}

function demoModels(path: string, options?: RequestInit) {
  const reject = (detail: string, status = 422) => Response.json({ detail }, { status })
  if (options?.method === 'DELETE') {
    const id = decodeURIComponent(path.slice('/api/models/'.length))
    const model = modelCatalog.models.find((item) => item.id === id)
    if (!model) return reject('未知模型')
    if (model.builtin) return reject('不能删除内置模型', 403)
    if (id === modelCatalog.default) return reject('请先切换默认模型', 409)
    modelCatalog.models = modelCatalog.models.filter((item) => item.id !== id)
  } else if (options?.method === 'POST') {
    const input = JSON.parse(String(options.body)) as ModelInput
    if (path.endsWith('/discover')) {
      if (input.provider !== 'deepseek' && !input.base_url) return reject('请填写 Base URL')
      if (input.base_url && !input.base_url.startsWith('https://')) return reject('Base URL 必须使用 HTTPS')
      return Response.json({ models: [
        { id: 'deepseek-flash', context_window: 128000, max_output: 8192 },
        { id: 'demo-extended', context_window: 256000, max_output: 8192 },
      ] })
    }
    if (path.endsWith('/default')) {
      if (!input.id || !modelCatalog.models.some((item) => item.id === input.id)) return reject('未知模型')
      modelCatalog.default = input.id
    } else {
      const { id = `custom-${demoId()}`, label, model, provider, base_url, context_window,
        max_output, compact_threshold, supports_thinking } = input
      const old = modelCatalog.models.find((item) => item.id === id)
      if (!label || !model || context_window < 1024 || context_window > 10_000_000
        || (base_url && !base_url.startsWith('https://'))) return reject('模型配置格式无效')
      if (max_output > context_window) return reject('最大输出不能大于上下文窗口')
      if (compact_threshold > context_window) return reject('压缩阈值不能大于上下文窗口')
      if (old?.builtin && (model !== old.model || base_url || input.api_key)) return reject('内置模型配置不可修改')
      const row = { id, label, model, provider, base_url, context_window, max_output, compact_threshold, supports_thinking,
        builtin: old?.builtin ?? false, has_key: true }
      modelCatalog.models = old ? modelCatalog.models.map((item) => item.id === id ? row : item) : [...modelCatalog.models, row]
    }
  }
  return Response.json(modelCatalog)
}

const tasks = new Map<string, {
  started: number | null; question: string; attachments: string[]; task: ResearchTask; result: string; progress: TaskEvent[]
}>()
const deletedSessions = new Set<string>()

function advanceQueue() {
  const now = Date.now()
  let slots = 2
  for (const entry of tasks.values()) {
    const { task } = entry
    if (task.state !== 'queued' && task.state !== 'running') continue
    if (entry.started === null && slots === 0) continue
    const started = entry.started ??= now
    const elapsed = now - started
    const last = entry.progress.length - 1
    const draftAt = (last - 1) * 600
    const completedAt = draftAt + 2200
    const completed = elapsed >= completedAt
    const count = completed ? entry.progress.length : Math.min(last, Math.floor(elapsed / 600) + 1)
    task.events = [...task.events.slice(0, 1), ...entry.progress.slice(0, count).map((event, index) =>
      ({ ...event, at: new Date(started + (index === last ? completedAt : index * 600)).toISOString() }))]
    if (completed) {
      task.state = 'completed'
      delete task.draft
      task.markdown = entry.result
      task.usage = { input_tokens: 14000, output_tokens: 560 }
      task.chat_reply = task.mode === 'answer' ? '我先说明毛利率的含义，再给出计算方法。'
        : demoChatReplies[normalizeReplyStyle(task.reply_style)]
      Object.assign(task, task.mode === 'answer' ? demoAnswer : demoResearchExtras)
    } else {
      task.state = 'running'
      if (elapsed >= draftAt) task.draft = entry.result.slice(0, Math.ceil((elapsed - draftAt + 1) * entry.result.length / 2200))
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
  const model = body.get('model') ?? modelCatalog.default
  const config = modelCatalog.models.find((option) => option.id === model)
  if (!config) {
    return Response.json({ detail: '未知模型' }, { status: 422 })
  }
  const requestedStyle = body.get('reply_style')
  const replyStyle = normalizeReplyStyle(requestedStyle)
  if (requestedStyle && requestedStyle !== replyStyle) {
    return Response.json({ detail: '不支持的回复风格' }, { status: 422 })
  }
  const previousSession = body.get('session_id')
  const editId = body.get('edit_task_id')
  const original = typeof editId === 'string' ? tasks.get(editId) : undefined
  const replacing = original && original.task.session_id === previousSession &&
    (original.task.state === 'running' || original.task.state === 'queued')
  const attachments = body.getAll('files').flatMap((file) => typeof file === 'string' ? [] : [file.name])
  attachments.push(...body.getAll('retained_files').map(String))
  const reuse = body.get('reuse_files')
  const saved = previousSession ? loadHistory().conversations.find((item) => item.id === previousSession) : undefined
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
  const direct = attachments.length === 0 && /^(?:什么是毛利率|毛利率是什么意思)[？?。]?$/.test(prompt.trim())
  const sample = /附件|上传的文件/.test(prompt) ? samples.document
    : /销量|销售/.test(prompt) ? samples.sales
      : /搜索产品|竞品/.test(prompt) ? samples.competitors : samples.industry
  const task: ResearchTask = {
    id: demoId(),
    model: config.id,
    mode: direct ? 'answer' : 'research',
    reply_style: replyStyle,
    sent_at: new Date().toISOString(),
    session_id: typeof previousSession === 'string' ? previousSession : demoId(),
    state: 'queued',
    events: [{ kind: 'queued', message: '正在准备演示任务' }],
    markdown: '',
    files: [],
  }
  const result = direct ? demoAnswer.markdown : `# ${sample.title} · 样例研报

> 演示使用虚构样例。主智能体按问题决定是否委派专家。附件仅展示文件名。

## 结论

${sample.conclusion}

## 样例数据

${sample.table}

**模拟研搜过程**　${sample.step}

${typeof previousSession === 'string' ? '这是同一会话中的一次追问演示，可在对话中切换前后的报告。' : '可以在当前会话继续追问，体验生成下一份报告的流程。'}`
  if (replacing) tasks.delete(original.task.id)
  const tool = attachments.length || sample === samples.document ? 'read_uploaded_file'
    : sample === samples.sales ? 'lookup_monthly_sales' : 'search_web'
  const action = tool === 'read_uploaded_file' ? '读取样例附件'
    : tool === 'lookup_monthly_sales' ? '查询样例业务数据' : '检索样例资料'
  const progress: TaskEvent[] = direct ? [
    { kind: 'running', message: '开始演示' },
    { kind: 'completed', message: '已回答' },
  ] : [
    { kind: 'running', message: '开始演示' },
    { kind: 'tool', tool, step_id: 1, message: `正在${action}` },
    { kind: 'tool_result', tool, step_id: 1, phase: 'done', duration_ms: 600, message: `${action}完成` },
    { kind: 'scope', message: '正在核对样例口径' },
    { kind: 'export', message: '正在整理样例研报' },
    { kind: 'completed', message: '样例研报已生成' },
  ]
  const earlier = (saved?.turns ?? []).filter((turn) => !replacing || turn.task.id !== editId)
  const used = sessionContextTokens(earlier)
  const threshold = compactThreshold(config.context_window, config.compact_threshold)
  const total = used + 14560
  if (!direct && used + 10000 >= threshold) progress.splice(3, 0, {
    kind: 'compact', message: '本轮样例上下文已压缩，继续核对资料。',
    summary_chars: 60, summary_tokens: 64, baseline_tokens: 112, usage_before_reset: 10000,
  })
  else if (!direct && total >= threshold) progress.splice(-1, 0,
    { kind: 'compact', after_turn: true,
      message: `上下文已用 ${total.toLocaleString()} / 阈值 ${threshold.toLocaleString()}，开始压缩前情` },
    { kind: 'compact', message: '已压缩样例上下文。历史报告仍可查看。',
      after_turn: true, summary_chars: 60, summary_tokens: 64, tail_turns: 0, tail_tokens: 0, baseline_tokens: 112 },
  )
  tasks.set(task.id, { started: null, question: prompt.trim(), attachments, task, result, progress })
  return Response.json({ ...task, replaced_id: replacing ? editId : undefined }, { status: 202 })
}

export function demoRequest(path: string, options?: RequestInit): Response {
  const [route = '', query] = path.split('?', 2)
  if (route === '/api/models' || route.startsWith('/api/models/')) return demoModels(route, options)
  if (route === '/api/daily' || route === '/api/health') return demoStatus(route, query)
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
    delete task.draft
    task.events.push({ kind: 'cancelled', message: '已取消演示任务' })
    return Response.json(task)
  }

  advanceQueue()
  return Response.json(task)
}
