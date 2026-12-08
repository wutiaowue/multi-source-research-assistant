import type { ResearchTask } from './main'

const sourceLabels = {
  web: '公开资料',
  database: '业务数据库',
  knowledge: '知识库',
}

const samples = {
  industry: {
    title: '新能源汽车行业动态',
    conclusion: '样例显示，促销、补能设施扩张和新车型发布是值得持续跟踪的三个方向。',
    table: `| 主题 | 模拟观察 | 后续核对 |
| --- | --- | --- |
| 促销 | 两家样例厂商推出限时优惠 | 核对优惠期限与交付条件 |
| 补能 | 样例城市宣布新增充电站 | 核对建设进度和覆盖范围 |
| 产品 | 新车型集中于主流价格段 | 比较上市价格与实际交付量 |`,
  },
  competitors: {
    title: 'AI 搜索产品比较',
    conclusion: '样例产品分别适合实时问答、文献检索和内部知识查找，可按频率与引用要求选择。',
    table: `| 虚构产品 | 检索方式 | 引用能力 | 价格示意 |
| --- | --- | --- | --- |
| 产品 A | 实时网页 | 段落级引用 | 免费版 |
| 产品 B | 学术索引 | 文献级引用 | 月度订阅 |
| 产品 C | 企业知识库 | 文档级引用 | 按席位 |`,
  },
  sales: {
    title: '季度销售趋势',
    conclusion: '模拟季度共销售 3,450 件，第三个月较第二个月增长约 17%。增长原因仍需结合促销和渠道数据核对。',
    table: `| 月份 | 模拟销量 | 环比 |
| --- | ---: | ---: |
| 第 1 月 | 1,000 | — |
| 第 2 月 | 1,130 | 13% |
| 第 3 月 | 1,320 | 17% |`,
  },
  document: {
    title: '附件要点整理',
    conclusion: '本示例用虚构的项目周报演示如何区分进展、风险和待办。',
    table: `| 类型 | 模拟内容 |
| --- | --- |
| 进展 | 已完成 12 项计划工作中的 9 项 |
| 风险 | 样例供应商交付日期待确认 |
| 待办 | 项目组需复核下一阶段验收口径 |`,
  },
}

const tasks = new Map<string, { started: number; task: ResearchTask; result: string; sourceSummary: string }>()

function demoId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

function startTask(body: FormData) {
  const prompt = String(body.get('question') ?? '')
  const previousSession = body.get('session_id')
  const sample = /附件|上传的文件/.test(prompt) ? samples.document
    : /销量|销售/.test(prompt) ? samples.sales
      : /搜索产品|竞品/.test(prompt) ? samples.competitors : samples.industry
  const chosenSources = Object.entries(sourceLabels)
    .filter(([key]) => body.getAll('sources').includes(key))
    .map(([, label]) => label)
  const sourceSummary = chosenSources.join('、') || '未选择'
  const task: ResearchTask = {
    id: demoId(),
    session_id: typeof previousSession === 'string' ? previousSession : demoId(),
    state: 'queued',
    events: [{ kind: 'queued', message: '正在准备演示任务' }],
    markdown: '',
    files: [],
  }
  const result = `# ${sample.title} · 样例研报

> 这份研报使用虚构样例展示交互。问题与附件留在浏览器内。

## 结论

${sample.conclusion}

## 样例数据

${sample.table}

**本次所选资料来源**　${sourceSummary}

${typeof previousSession === 'string' ? '这是同一会话中的一次追问演示，可在对话中切换前后的报告。' : '可以在当前会话继续追问，体验生成下一份报告的流程。'}`
  tasks.set(task.id, { started: Date.now(), task, result, sourceSummary })
  return Response.json(task)
}

export function demoRequest(path: string, options?: RequestInit): Response {
  if (path === '/api/health') {
    return Response.json({ services: { deepseek: true, web: true, database: true, knowledge: true } })
  }
  if (path === '/api/tasks' && options?.body instanceof FormData) return startTask(options.body)

  const [, , , id, action] = path.split('/')
  const entry = tasks.get(id)
  if (!entry) return Response.json({ detail: '演示任务已结束' }, { status: 404 })
  const { task, started, result, sourceSummary } = entry
  if (task.state === 'cancelled' || task.state === 'completed') return Response.json(task)
  if (action === 'cancel') {
    task.state = 'cancelled'
    task.events.push({ kind: 'cancelled', message: '已取消演示任务' })
    return Response.json(task)
  }

  const elapsed = Date.now() - started
  const progress = [
    { kind: 'queued', message: '正在准备演示任务' },
    { kind: 'running', message: `正在整理演示资料（资料来源：${sourceSummary}）` },
    { kind: 'running', message: '正在生成样例研报' },
    { kind: 'completed', message: '样例研报已生成' },
  ]
  const step = Math.min(Math.floor(elapsed / 800), progress.length - 1)
  task.events = progress.slice(0, step + 1)
  if (step === 3) {
    task.state = 'completed'
    task.markdown = result
  } else if (step > 0) {
    task.state = 'running'
  }
  return Response.json(task)
}
