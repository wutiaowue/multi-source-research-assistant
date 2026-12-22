import { useEffect, useState } from 'react'
import { demoMode, request } from '../lib/api'
import { conversationTitle } from '../lib/history'
import type { Conversation, Upload, UploadCatalogResponse } from '../types'

const PAGE_SIZE = 12
const formatTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

export function UploadCatalog({ conversations, disabled, onAdd }: {
  conversations: Conversation[]
  disabled: boolean
  onAdd: (upload: Upload) => boolean
}) {
  const [page, setPage] = useState({ offset: 0 })
  const [result, setResult] = useState<UploadCatalogResponse>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setResult(undefined)
    setError('')
    setNotice('')
    request<UploadCatalogResponse>(`/api/uploads?limit=${PAGE_SIZE}&offset=${page.offset}`, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setResult(value) })
      .catch(() => { if (!controller.signal.aborted) setError('无法读取附件库，请重试。') })
    return () => controller.abort()
  }, [page])

  return <div className="upload-catalog">
    {!result && !error && <p className="muted" role="status">正在读取附件库…</p>}
    {error && <>
      <p className="muted" role="alert">{error}</p>
      <button type="button" className="history-overflow-toggle" onClick={() => setPage({ offset: page.offset })}>重试</button>
    </>}
    {result && <>
      {!result.uploads.length && <p className="muted">本页暂无可复用的附件</p>}
      <ul className="upload-catalog-list">
        {result.uploads.map((upload) => {
          const item = conversations.find((entry) => entry.id === upload.session_id)
          const source = item ? conversationTitle(item) : `会话 ${upload.session_id.slice(0, 8)}`
          const date = new Date(upload.created_at)
          const time = Number.isNaN(date.getTime()) ? '' : formatTime.format(date)
          const size = upload.size < 1024 ? `${upload.size} B` : `${Math.round(upload.size / 1024)} KB`
          return <li key={upload.upload_id}>
            <span className="upload-catalog-name" title={upload.name}>{upload.name}</span>
            <small title={source}>{[source, time, !demoMode && size].filter(Boolean).join(' · ')}</small>
            <button type="button" disabled={disabled} aria-label={`添加 ${upload.name}，来源 ${source}${time && `，${time}`}`}
              onClick={() => setNotice(onAdd(upload)
                ? `已将 ${upload.name} 加入当前草稿。`
                : '当前草稿已有同名附件，请先移除。')}>添加到草稿</button>
          </li>
        })}
      </ul>
      {(page.offset > 0 || result.next_offset !== null) && <div className="upload-catalog-pages">
        <button type="button" disabled={page.offset === 0} onClick={() => setPage({ offset: page.offset - PAGE_SIZE })}>上一页</button>
        <button type="button" disabled={result.next_offset === null} onClick={() => {
          if (result.next_offset !== null) setPage({ offset: result.next_offset })
        }}>下一页</button>
      </div>}
    </>}
    <p className="muted upload-catalog-notice" role="status">{notice}</p>
  </div>
}
