import { useId, useState } from 'react'
import { demoMode } from '../lib/api'
import { copyText } from '../lib/clipboard'
import { replyStyles, type ReplyStyle } from '../lib/reply-styles'
import type { SettingsSection } from '../lib/route'
import type { Configuration } from '../lib/source-health'
import type { UsageTotals } from '../lib/usage'
import { ModelSettings, type ModelSettingsProps } from './ModelSettings'
import { UsageBadge } from './UsageBadge'

const settings = [
  ['deepseek', 'DeepSeek', 'DEEPSEEK_API_KEY'],
  ['tavily', 'Tavily', 'TAVILY_API_KEY'],
  ['mysql', 'MySQL', 'MYSQL_*'],
  ['ragflow', 'RAGFlow', 'RAGFLOW_API_URL / RAGFLOW_API_KEY'],
  ['mineru', 'MinerU', 'MINERU_API_TOKEN'],
] as const

export function Settings({ section, usage, configuration, replyStyle, onReplyStyleChange, modelSettings }: {
  section: SettingsSection
  usage?: UsageTotals
  configuration?: Configuration
  replyStyle: ReplyStyle
  onReplyStyleChange: (style: ReplyStyle) => void
  modelSettings: ModelSettingsProps
}) {
  const [feedback, setFeedback] = useState('')
  const styleId = useId()
  const rows = settings.map(([key, name, env]) => {
    const configured = configuration?.[key]
    const status = configured === undefined ? '待确认' : configured ? '已配置' : '未配置'
    return { key, name, env, configured, status }
  })

  async function copy() {
    try {
      await copyText(rows.map(({ name, env, status }) => `${name} (${env}): ${status}`).join('\n'))
      setFeedback('已复制配置状态')
    } catch {
      setFeedback('复制失败，请手动选择文本复制')
    }
  }

  if (section === 'models') return <ModelSettings {...modelSettings} />
  if (section === 'general') return <>
    <section aria-labelledby="setting-reply-style">
      <h2 className="settings-section-title" id="setting-reply-style" tabIndex={-1}>回复风格</h2>
      <fieldset className="settings-card paper-panel settings-style" aria-labelledby="setting-reply-style">
        {replyStyles.map(({ id, label, hint }) => <label key={id} className="space-between settings-row">
          <span className="settings-row-text"><strong id={`${styleId}-${id}`}>{label}</strong>
            <small id={`${styleId}-${id}-hint`}>{hint}</small></span>
          <input type="radio" name="reply-style" value={id} checked={replyStyle === id}
            onChange={() => onReplyStyleChange(id)} aria-labelledby={`${styleId}-${id}`}
            aria-describedby={`${styleId}-${id}-hint`} className="settings-row-control" />
        </label>)}
      </fieldset>
    </section>
    <section aria-labelledby="setting-usage">
      <h2 className="settings-section-title" id="setting-usage" tabIndex={-1}>关于与用量</h2>
      <div className="settings-card paper-panel"><div className="space-between settings-row">
        <strong className="settings-row-text">今日用量</strong><UsageBadge usage={usage} />
      </div></div>
    </section>
  </>
  return <section aria-labelledby="setting-config-status">
    <h2 className="settings-section-title" id="setting-config-status" tabIndex={-1}>配置状态</h2>
    <div className="settings-card paper-panel">
      <dl>
        {rows.map(({ key, name, env, configured, status }) => <div className="space-between settings-row" key={key}>
          <dt className="settings-row-text"><strong>{name}</strong><small>{env}</small></dt>
          <dd className="settings-row-control" data-missing={configured === false || undefined}>{status}</dd>
        </div>)}
      </dl>
      {(demoMode || configuration?.mineru === false) && <div className="space-between settings-row settings-note">
        <div>
          {demoMode && <p>演示配置状态</p>}
          {configuration?.mineru === false && <p>解析 PDF 或 Word 前，请在项目根目录的 .env 配置 MINERU_API_TOKEN 后重启后端。</p>}
        </div>
      </div>}
      <div className="space-between settings-row source-panel-actions">
        <p role="status">{feedback}</p>
        <button id="setting-copy-config" type="button" onClick={() => void copy()}>复制配置状态</button>
      </div>
    </div>
  </section>
}
