import type { HealthSources } from './lib/source-health'
import type { DailyNewsResponse, ResearchTask } from './types'

type DemoExtras = Pick<ResearchTask, 'reply_points' | 'reply_caveat' | 'reply_follow_ups'>

export const demoResearchExtras: DemoExtras = {
  reply_points: ['结论依据为静态样例资料。', '样例观察与待核对事项已分别列出。'],
  reply_caveat: '演示使用虚构样例。',
  reply_follow_ups: ['把这份结果整理成记录', '换个来源再核对一次', '继续追问更细的数据'],
}

export const demoAnswer: DemoExtras & Pick<ResearchTask, 'markdown'> = {
  markdown: '毛利率是**毛利占营业收入的比例**。计算时，先用营业收入减去营业成本，再除以营业收入。\n\n它衡量每笔收入扣除营业成本后能留下多少，未扣除期间费用。',
  reply_points: ['毛利率以营业收入为分母。', '毛利由营业收入减去营业成本得到。'],
  reply_caveat: '计算毛利率时未扣除期间费用。',
  reply_follow_ups: ['用一个例子算毛利率', '比较毛利率和净利率', '解释毛利率下降的常见原因'],
}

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

export const samples = {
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
export function demoStatus(route: '/api/daily' | '/api/health', query?: string): Response {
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
  {
    const usage = new URLSearchParams(query).has('usage_start')
      ? { usage: { input_tokens: 12400, output_tokens: 3000, measured_tasks: 3, missing_tasks: 0 } }
      : {}
    return Response.json({
      status: 'ok', services: { deepseek: true, web: true, database: true, knowledge: false }, sources: sampleSources, ...usage,
    })
  }
}
