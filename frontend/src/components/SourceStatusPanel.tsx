import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { demoMode } from '../lib/api'
import { sourceKeys, sourceLabel, sourceNames, sourceState, type SourceStatus, type Sources } from '../lib/source-health'
import { HistoryIcon } from './ConversationMenu'
import './WorkbenchDialog.css'

const errors: Record<NonNullable<SourceStatus['error']>, string> = {
  timeout: '连接超时', auth: '认证失败', connection: '服务无法连接', rate_limit: '请求过于频繁', response: '服务响应异常',
}

type Props = {
  sources?: Sources
  onClose: () => void
  onRefresh: (signal: AbortSignal) => Promise<void>
}

export function SourceStatusPanel({ sources, onClose, onRefresh }: Props) {
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const [revision, setRevision] = useState(0)
  const [checking, setChecking] = useState(true)
  const [failed, setFailed] = useState(false)

  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setChecking(true)
    setFailed(false)
    onRefresh(controller.signal).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    }).finally(() => {
      if (!controller.signal.aborted) setChecking(false)
    })
    return () => controller.abort()
  }, [revision, onRefresh])

  function close() {
    dialog.current?.close()
    onClose()
  }

  return <dialog ref={dialog} className="workbench-dialog paper-panel" aria-labelledby={id}
    onCancel={(event) => { event.preventDefault(); close() }}>
    <header className="space-between workbench-dialog-header">
      <h2 id={id}>数据源状态</h2>
      <button type="button" className="workbench-close" aria-label="关闭数据源状态" onClick={close}><HistoryIcon name="close" /></button>
    </header>
    <div className="space-between source-panel-actions">
      <p role="status">{checking ? '正在检查连接…' : failed ? '暂时无法刷新状态' : demoMode ? '演示状态' : ''}</p>
      <button type="button" disabled={checking} onClick={() => setRevision((value) => value + 1)}>刷新状态</button>
    </div>
    <ul className="source-panel-list" aria-label="数据源连接详情">
      {sourceKeys.map((key) => {
        const source = sources?.[key]
        return <li key={key}>
          <div className="source-row-heading">
            <span className="source-dot" data-state={sourceState(source)} aria-hidden />
            <strong>{sourceNames[key]}</strong>
            <span>{sourceLabel(source)}</span>
          </div>
          {(source?.latency_ms !== undefined || source?.error || source?.last_failure_at) &&
            <div className="source-row-detail">
              {source.error && <span>{errors[source.error]}</span>}
              {source.latency_ms !== undefined && <span>耗时 {source.latency_ms} ms</span>}
              {source.last_failure_at && <span>最近失败 <time dateTime={source.last_failure_at}>
                {new Date(source.last_failure_at).toLocaleString('zh-CN')}
              </time></span>}
            </div>}
        </li>
      })}
    </ul>
  </dialog>
}
