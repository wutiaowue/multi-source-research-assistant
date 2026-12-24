import { useState } from 'react'
import type { ModelInput } from '../lib/models'
import type { Model, ModelList } from '../types'
import { ModelEditor } from './ModelEditor'

export type ModelSettingsProps = {
  catalog?: ModelList
  error?: string
  onSelect: (id: string) => Promise<void>
  onSave: (model: ModelInput) => Promise<void>
  onDelete: (id: string) => Promise<void>
}

export function ModelSettings({ catalog, error, onSelect, onSave, onDelete }: ModelSettingsProps) {
  const [editing, setEditing] = useState<Model | null>()
  const [pending, setPending] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [problem, setProblem] = useState('')

  function edit(model: Model | null) {
    setEditing(model)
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

  return <section className="model-settings" aria-labelledby="settings-models">
    <h2 id="settings-models" className="settings-section-title" tabIndex={-1}>模型</h2>
    <div id="setting-model-list" className="settings-card paper-panel" tabIndex={-1}>
      {!catalog && !error && <p role="status">正在读取模型…</p>}
      {catalog && <>
        <dl>
          {catalog.models.map((model) => <div className="space-between settings-row" key={model.id}>
            <dt className="settings-row-text"><strong>{model.label}</strong><small>{model.model}</small>
              <small>{model.builtin ? '内置' : '自定义'} · 密钥{model.has_key ? '已配置' : '未配置'}
                {model.id === catalog.default && ' · 默认'}</small></dt>
            <dd className="settings-row-control space-between source-panel-actions">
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
        {editing === undefined ? <div className="space-between settings-row source-panel-actions">
          <button id="setting-model-add" type="button" disabled={pending} onClick={() => edit(null)}>新增自定义模型</button>
        </div>
          : <ModelEditor key={editing?.id ?? 'new'} editing={editing} pending={pending}
            onSave={(value) => void change(() => onSave(value), '模型已保存')}
            onCancel={() => { setEditing(undefined); setProblem('') }} />}
      </>}
      {(problem || error) && <p className="notice" role="alert">{problem || error}</p>}
      {feedback && <p className="settings-note" role="status">{feedback}</p>}
    </div>
  </section>
}
