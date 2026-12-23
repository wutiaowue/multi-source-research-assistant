import { useState, type FormEvent } from 'react'
import type { ModelInput } from '../lib/models'
import type { Model, ModelList } from '../types'

export type ModelSettingsProps = {
  catalog?: ModelList
  error?: string
  onSelect: (id: string) => Promise<void>
  onSave: (model: ModelInput) => Promise<void>
  onDelete: (id: string) => Promise<void>
}

export function ModelSettings({ catalog, error, onSelect, onSave, onDelete }: ModelSettingsProps) {
  const [editing, setEditing] = useState<Model | null>()
  const [replaceKey, setReplaceKey] = useState(false)
  const [pending, setPending] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [problem, setProblem] = useState('')

  function edit(model: Model | null) {
    setEditing(model)
    setReplaceKey(false)
    setProblem('')
    setFeedback('')
  }

  async function change(operation: () => Promise<void>, message: string) {
    setPending(true)
    setProblem('')
    setFeedback('')
    try {
      await operation()
      setEditing(undefined)
      setFeedback(message)
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : '无法更新模型')
    } finally {
      setPending(false)
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const label = String(form.get('label') ?? '').trim()
    const model = String(editing?.builtin ? editing.model : form.get('model') ?? '').trim()
    const base_url = String(form.get('base_url') ?? '').trim()
    const api_key = String(form.get('api_key') ?? '').trim()
    const context_window = Number(form.get('context_window'))
    if (!label || !model || !Number.isInteger(context_window) || context_window < 1024 || context_window > 10_000_000) {
      setProblem('请填写显示名、模型名和有效的上下文窗口')
      return
    }
    if (base_url && !base_url.startsWith('https://')) {
      setProblem('Base URL 必须以 https:// 开头')
      return
    }
    void change(() => onSave({ id: editing?.id, label, model, base_url, context_window,
      supports_thinking: form.has('supports_thinking'), ...(api_key ? { api_key } : {}) }), '模型已保存')
  }

  return <section className="model-settings" aria-label="模型">
    <h3>模型</h3>
    {!catalog && !error && <p role="status">正在读取模型…</p>}
    {catalog && <>
      <dl className="settings-list model-settings-list">
        {catalog.models.map((model) => <div key={model.id}>
          <dt><strong>{model.label}</strong><small>{model.model}</small>
            <small>{model.builtin ? '内置' : '自定义'} · 密钥{model.has_key ? '已配置' : '未配置'}
              {model.id === catalog.default && ' · 默认'}</small></dt>
          <dd>
            <button type="button" disabled={pending} onClick={() => edit(model)}>编辑</button>
            {model.id !== catalog.default && <button type="button" disabled={pending}
              onClick={() => void change(() => onSelect(model.id), '默认模型已更新')}>设为默认</button>}
            {!model.builtin && <button type="button" disabled={pending || model.id === catalog.default}
              title={model.id === catalog.default ? '请先切换默认模型' : undefined}
              onClick={() => {
                if (window.confirm(`删除「${model.label}」？删除后该模型不可再用，历史任务仍保留原记录。`)) {
                  void change(() => onDelete(model.id), '模型已删除')
                }
              }}>删除</button>}
          </dd>
        </div>)}
      </dl>
      {editing === undefined ? <button type="button" disabled={pending} onClick={() => edit(null)}>新增自定义模型</button>
        : <form key={editing?.id ?? 'new'} onSubmit={save}>
          <label>显示名<input name="label" required maxLength={40} defaultValue={editing?.label} /></label>
          <label>模型名<input name="model" required maxLength={80} disabled={editing?.builtin} defaultValue={editing?.model} /></label>
          {!editing?.builtin && <>
            <label>Base URL（可空）<input name="base_url" type="url" maxLength={512}
              placeholder="https://api.example.com/v1" defaultValue={editing?.base_url} /></label>
            {editing?.has_key && <label className="model-setting-check"><input type="checkbox" checked={replaceKey}
              onChange={(event) => setReplaceKey(event.target.checked)} />密钥已配置 · 替换密钥</label>}
            {(!editing?.has_key || replaceKey) && <label>API Key（可空）<input name="api_key" type="password"
              maxLength={1024} placeholder="留空时使用已有密钥或工作区密钥" autoComplete="off" /></label>}
          </>}
          <label>上下文窗口<input name="context_window" type="number" min={1024} max={10_000_000} step={1}
            required defaultValue={editing?.context_window ?? 128000} /></label>
          <label className="model-setting-check"><input type="checkbox" name="supports_thinking"
            defaultChecked={editing?.supports_thinking ?? true} />允许深度思考</label>
          <div className="source-panel-actions"><button type="submit" disabled={pending}>保存模型</button>
            <button type="button" disabled={pending} onClick={() => setEditing(undefined)}>取消</button></div>
        </form>}
    </>}
    {(problem || error) && <p className="notice" role="alert">{problem || error}</p>}
    {feedback && <p className="settings-note" role="status">{feedback}</p>}
  </section>
}
