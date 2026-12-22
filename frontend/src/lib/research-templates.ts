export const researchTemplates: ReadonlyArray<{
  id: string
  title: string
  question: string
  source: string
  attachmentsHint?: string
}> = [
  {
    id: 'industry',
    title: '梳理行业热点',
    question: '梳理近 30 天中国新能源汽车行业的主要动态，按时间列出关键事件，并分析它们对市场的影响。',
    source: '公开网页与行业公告',
  },
  {
    id: 'comparison',
    title: '对比竞品功能',
    question: '对比三款主流 AI 搜索产品的检索方式、引用能力和定价，用表格总结各自适合的场景。',
    source: '产品官网、定价页与文档',
  },
  {
    id: 'sales',
    title: '分析销售趋势',
    question: '根据业务数据库或我上传的销售表，分析最近一个完整季度的月度销售趋势和主要变化，列出关键数据。',
    source: '业务数据库或销售表',
    attachmentsHint: '可附上含日期与销量的 Excel 表',
  },
  {
    id: 'attachments',
    title: '提炼附件要点',
    question: '阅读我上传的文件，提炼主要结论、关键数据和待核实的问题，并整理成一份简短研报。',
    source: '上传的附件',
    attachmentsHint: '可添加 PDF、Word 或 Excel 等资料',
  },
]
