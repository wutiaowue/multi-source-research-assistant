import { useId, useState } from 'react'
import { demoMode } from '../lib/api'
import { copyText } from '../lib/clipboard'
import { replyStyles, type ReplyStyle } from '../lib/reply-styles'
import type { Configuration } from '../lib/source-health'
import { styleVariable } from '../lib/style-names'
import { ModelSettings, type ModelSettingsProps } from './ModelSettings'

const settings = [
  ['deepseek', 'DeepSeek', 'DEEPSEEK_API_KEY'],
  ['tavily', 'Tavily', 'TAVILY_API_KEY'],
  ['mysql', 'MySQL', 'MYSQL_*'],
  ['ragflow', 'RAGFlow', 'RAGFLOW_API_URL / RAGFLOW_API_KEY'],
  ['mineru', 'MinerU', 'MINERU_API_TOKEN'],
] as const

export function Settings({ configuration, replyStyle, onReplyStyleChange, modelSettings }: {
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

  return <>
    <section>
      <fieldset className="settings-style" style={{ display: 'grid', gap: 4, marginBottom: 12 }}>
        <legend><h2 style={{ fontWeight: 680 }}>回复风格</h2></legend>
        {replyStyles.map(({ id, label, hint }) => <label key={id}
          style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 44, fontSize: 14, cursor: 'pointer' }}>
          <input type="radio" name="reply-style" value={id} checked={replyStyle === id}
            onChange={() => onReplyStyleChange(id)} aria-labelledby={`${styleId}-${id}`}
            aria-describedby={`${styleId}-${id}-hint`} style={{ accentColor: styleVariable('--accent') }} />
          <span><strong id={`${styleId}-${id}`} style={{ fontWeight: 600 }}>{label}</strong>
            <small id={`${styleId}-${id}-hint`} style={{ display: 'block', fontSize: 13, color: styleVariable('--muted') }}>{hint}</small></span>
        </label>)}
      </fieldset>
    </section>
    <ModelSettings {...modelSettings} />
    <section>
      <h2 style={{ fontWeight: 680 }}>配置状态</h2>
      {demoMode && <p className="settings-note">演示配置状态</p>}
      <dl className="settings-list">
        {rows.map(({ key, name, env, configured, status }) => <div key={key}>
          <dt>{name}<small>{env}</small></dt>
          <dd data-missing={configured === false || undefined}>{status}</dd>
        </div>)}
      </dl>
      {configuration?.mineru === false && <p className="settings-note">解析 PDF 或 Word 前，请在项目根目录的 .env 配置 MINERU_API_TOKEN 后重启后端。</p>}
      <div className="source-panel-actions">
        <p role="status">{feedback}</p>
        <button type="button" onClick={() => void copy()}>复制配置状态</button>
      </div>
    </section>
  </>
}
