import { demoMode } from '../lib/api'
import type { UsageTotals } from '../lib/usage'

const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 })

export function UsageBadge({ usage }: { usage?: UsageTotals }) {
  const label = demoMode ? '样例用量' : '今日用量'
  const missing = usage?.missing_tasks ?? 0
  const known = usage && (usage.measured_tasks > 0 || missing === 0)
  const exact = known
    ? `${label}，输入 ${usage.input_tokens.toLocaleString('zh-CN')} token，输出 ${usage.output_tokens.toLocaleString('zh-CN')} token`
    : `${label}暂无数据`
  const description = missing > 0 ? `${exact}，${missing} 个任务缺少用量` : exact
  return <div className="usage-badge" title={description}>
    <span className="sr-only">{description}</span>
    <span aria-hidden>
      {demoMode ? '样例' : '今日'} {known ? `${compact.format(usage.input_tokens)} in / ${compact.format(usage.output_tokens)} out` : '暂无用量'}
      {missing > 0 && <span className="usage-incomplete">缺 {missing}</span>}
    </span>
  </div>
}
