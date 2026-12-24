import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { discoverModels, type DiscoveredModel, type ModelConnection, type ModelInput } from '../lib/models'
import { parseModelValue } from '../lib/model-values'
import { styleVariable } from '../lib/style-names'
import type { Model } from '../types'

const tokenFields = [
  { key: 'context_window', label: '上下文窗口', placeholder: '如 128k · 或 128000',
    options: ['128K', '200K', '256K', '400K', '512K', '1M'] },
  { key: 'max_output', label: '最大输出', placeholder: '如 32k · 或 32000',
    options: ['8K', '16K', '32K', '64K', '128K'] },
  { key: 'compact_threshold', label: '压缩阈值', placeholder: '如 80% 或 102400；留空或 0 为默认 80%',
    options: ['默认 80%', '128K', '200K', '500K', '1M'] },
] as const

function connectionFrom(form: FormData): ModelConnection {
  const api_key = String(form.get('api_key') ?? '').trim()
  return { provider: String(form.get('provider') ?? 'deepseek'), base_url: String(form.get('base_url') ?? '').trim(),
    ...(api_key ? { api_key } : {}) }
}

export function ModelEditor({ editing, pending, onSave, onCancel }: {
  editing: Model | null; pending: boolean; onSave: (value: ModelInput) => void; onCancel: () => void
}) {
  const thresholdErrorId = useId()
  const modelNameId = useId()
  const modelListId = useId()
  const request = useRef<AbortController>(null)
  const modelListButton = useRef<HTMLButtonElement>(null)
  const [provider, setProvider] = useState(editing?.provider ?? 'deepseek')
  const [replaceKey, setReplaceKey] = useState(false)
  const [loaded, setLoaded] = useState<DiscoveredModel[]>()
  const [loading, setLoading] = useState(false)
  const [problem, setProblem] = useState('')
  const [model, setModel] = useState(editing?.model ?? '')
  const [modelListOpen, setModelListOpen] = useState(false)
  const [values, setValues] = useState({ context_window: String(editing?.context_window ?? ''),
    max_output: String(editing?.max_output ?? ''), compact_threshold: editing?.compact_threshold ? String(editing.compact_threshold) : '' })
  const ready = editing?.builtin || loaded !== undefined
  const busy = loading || pending
  const window = parseModelValue(values.context_window, model)
  const maxOutput = values.max_output.trim() ? parseModelValue(values.max_output, model) : Math.min(8192, window ?? 8192)
  const threshold = values.compact_threshold.trim() ? parseModelValue(values.compact_threshold, model, window) : 0
  const thresholdError = threshold !== undefined && window !== undefined && threshold > window

  useEffect(() => () => request.current?.abort(), [])

  function resetDiscovery() {
    setLoaded(undefined)
    setModelListOpen(false)
    setProblem('')
  }

  function pickModel(item: DiscoveredModel) {
    setModel(item.id)
    setValues((current) => ({ ...current, context_window: item.context_window ? String(item.context_window) : '',
      max_output: item.max_output ? String(item.max_output) : '' }))
  }

  async function load(button: HTMLButtonElement) {
    if (!button.form) return
    const connection = connectionFrom(new FormData(button.form))
    const controller = new AbortController()
    request.current = controller
    setLoading(true)
    resetDiscovery()
    try {
      const result = await discoverModels(connection, controller.signal)
      if (controller.signal.aborted) return
      setLoaded(result.models)
      const first = result.models[0]
      if (!model && first) pickModel(first)
    } catch (reason) {
      if (!controller.signal.aborted) setProblem(reason instanceof Error ? reason.message : '无法加载模型')
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!ready || busy) return
    const form = new FormData(event.currentTarget)
    const label = String(form.get('label') ?? '').trim()
    if (!label || !model.trim() || window === undefined || window < 1024 || window > 10_000_000) {
      setProblem('请填写显示名、模型名和 1024 至 10000000 的上下文窗口')
      return
    }
    if (maxOutput === undefined || maxOutput < 1 || maxOutput > Math.min(window, 1_000_000)) {
      setProblem('最大输出须为 1 至 1000000 的整数，且不能大于上下文窗口')
      return
    }
    if (thresholdError || threshold === undefined || threshold < 0) {
      if (!thresholdError) setProblem('请填写有效的压缩阈值')
      return
    }
    setProblem('')
    onSave({ ...connectionFrom(form), id: editing?.id, label, model: model.trim(), context_window: window,
      max_output: maxOutput, compact_threshold: threshold, supports_thinking: form.has('supports_thinking') })
  }

  const fieldset = { display: 'grid', gap: 8, minWidth: 0 }
  return <form onSubmit={submit}>
    <fieldset disabled={busy} style={fieldset}>
      <legend>连接</legend>
      <label>显示名<input name="label" required maxLength={40} defaultValue={editing?.label} /></label>
      {!editing?.builtin && <>
        <label>提供商<select name="provider" value={provider} onChange={(event) => {
          setProvider(event.target.value)
          resetDiscovery()
        }}>
          <option value="deepseek">DeepSeek 官方</option><option value="custom">自定义（OpenAI 兼容）</option>
          {!['deepseek', 'custom'].includes(provider) && <option value={provider}>{provider}</option>}
        </select></label>
        <label>Base URL（可空）<input name="base_url" type="url" maxLength={512} onChange={resetDiscovery}
          placeholder={provider === 'deepseek' ? 'https://api.deepseek.com' : 'https://api.example.com/v1'}
          defaultValue={editing?.base_url} /></label>
        {editing?.has_key && <label className="model-setting-check"><input type="checkbox" checked={replaceKey}
          onChange={(event) => { setReplaceKey(event.target.checked); resetDiscovery() }} />密钥已配置 · 替换密钥</label>}
        {(!editing?.has_key || replaceKey) && <label>API Key<input name="api_key" type="password" maxLength={1024}
          placeholder="留空时尝试使用已有密钥" autoComplete="off" onChange={resetDiscovery} /></label>}
        <button type="button" onClick={(event) => void load(event.currentTarget)}>
          {loading ? '正在加载模型…' : '加载模型'}</button>
      </>}
    </fieldset>
    {!ready && <p className="settings-note">先加载模型，成功后可以设置上下文窗口、最大输出和压缩阈值</p>}
    {loaded && <p role="status">模型已加载，可从列表选择或手动填写模型名</p>}
    <fieldset disabled={!ready || busy} style={fieldset}>
      <legend>模型配置</legend>
      <div style={{ display: 'grid', gap: 4, minWidth: 0 }}>
        <label htmlFor={modelNameId}>模型名</label>
        <div style={{ position: 'relative' }} onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) setModelListOpen(false)
        }} onKeyDown={(event) => {
          if (!modelListOpen || event.nativeEvent.isComposing || event.keyCode === 229) return
          if (event.key === 'Escape') {
            event.preventDefault()
            event.stopPropagation()
            setModelListOpen(false)
            modelListButton.current?.focus()
          }
          if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
          const options = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role=group] button'))
          const index = options.findIndex((option) => option === document.activeElement)
          const next = event.key === 'ArrowDown' ? index + 1 : index < 0 ? options.length - 1 : index - 1
          event.preventDefault()
          options[(next + options.length) % options.length]?.focus()
        }}>
          <input id={modelNameId} name="model" value={model} required maxLength={80} autoComplete="off"
            disabled={editing?.builtin} onChange={(event) => setModel(event.target.value)}
            onFocus={() => setModelListOpen(false)} placeholder="填写上游模型名"
            style={editing?.builtin ? undefined : { paddingInlineEnd: 38 }} />
          {!editing?.builtin && <>
            <button type="button" ref={modelListButton} aria-label="展开模型列表" aria-expanded={modelListOpen}
              aria-controls={modelListId} disabled={!loaded?.length} onClick={(event) => {
                event.currentTarget.focus()
                setModelListOpen(!modelListOpen)
              }} style={{ position: 'absolute', insetInlineEnd: 1, insetBlock: 1, width: 34, minHeight: 0 }}>
              <span aria-hidden="true">▾</span>
            </button>
            <div id={modelListId} role="group" aria-label="已加载模型" hidden={!modelListOpen}
              style={{ position: 'absolute', inset: '100% 0 auto', zIndex: 1, maxHeight: 160, overflowY: 'auto',
                padding: 4, background: styleVariable('--paper'), border: `1px solid ${styleVariable('--control')}`,
                borderRadius: 6 }}>
              {loaded?.map((item) => <button key={item.id} type="button" aria-current={item.id === model || undefined}
                onClick={() => { pickModel(item); setModelListOpen(false); modelListButton.current?.focus() }}
                style={{ display: 'block', width: '100%', textAlign: 'start', overflowWrap: 'anywhere' }}>{item.id}</button>)}
            </div>
          </>}
        </div>
      </div>
      {tokenFields.map(({ key, label, placeholder, options }) => <div key={key}>
        <label>{label}<input name={key} placeholder={placeholder} value={values[key]}
          aria-invalid={key === 'compact_threshold' && thresholdError || undefined}
          aria-describedby={key === 'compact_threshold' && thresholdError ? thresholdErrorId : undefined}
          onChange={(event) => setValues({ ...values, [key]: event.target.value })} /></label>
        {key === 'compact_threshold' && thresholdError && <p id={thresholdErrorId} className="notice" role="alert">
          压缩阈值不能大于上下文窗口</p>}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {options.map((option) => <button type="button" key={option}
            onClick={() => setValues({ ...values, [key]: option === '默认 80%' ? '' : option })}>{option}</button>)}
        </div>
      </div>)}
      <label className="model-setting-check"><input type="checkbox" name="supports_thinking"
        defaultChecked={editing?.supports_thinking ?? true} />允许深度思考</label>
    </fieldset>
    {problem && <p className="notice" role="alert">{problem}</p>}
    <div className="space-between source-panel-actions"><button type="submit" disabled={!ready || busy || thresholdError}>保存模型</button>
      <button type="button" disabled={pending} onClick={onCancel}>取消</button></div>
  </form>
}
