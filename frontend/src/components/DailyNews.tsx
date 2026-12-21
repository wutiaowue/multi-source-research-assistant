import { useEffect, useId, useRef, useState } from 'react'
import { demoMode, request } from '../lib/api'
import type { DailyNewsResponse } from '../types'
import { HistoryIcon } from './ConversationMenu'
import './DailyNews.css'

const shanghaiTime = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai',
})

function formatTime(value: string | null) {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : shanghaiTime.format(date)
}

export function DailyNews() {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [open, setOpen] = useState(false)
  const [date, setDate] = useState('')
  const [data, setData] = useState<DailyNewsResponse>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    const path = date ? '/api/daily?' + new URLSearchParams({ date }) : '/api/daily'
    setLoading(true)
    setError('')
    request<DailyNewsResponse>(path, { signal: controller.signal })
      .then((next) => { if (!controller.signal.aborted) setData(next) })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : '暂时无法读取日报。')
        }
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [open, date, reload])

  function show() {
    dialog.current?.showModal()
    setData(undefined)
    setDate('')
    setLoading(true)
    setOpen(true)
  }

  const issue = data?.issue
  const headline = issue?.items.find((item) => item.title === issue.lead_title)
  const items = headline && issue ? [headline, ...issue.items.filter((item) => item !== headline)] : issue?.items
  const lastSuccess = formatTime(data?.last_success_at ?? null)
  return <>
    <button type="button" className="daily-entry" aria-haspopup="dialog" onClick={show}>
      <HistoryIcon name="news" /> AI 日报
    </button>
    <dialog ref={dialog} className="daily-panel" aria-labelledby={titleId} onClose={() => setOpen(false)}>
      <header className="daily-header">
        <h2 id={titleId}>AI 日报</h2>
        <button type="button" className="daily-close" aria-label="关闭 AI 日报" onClick={() => dialog.current?.close()}>
          <HistoryIcon name="close" />
        </button>
      </header>
      <div className="daily-toolbar">
        <div>
          {demoMode ? <p>静态演示 · 样例数据</p> : <p>最近成功抓取 {lastSuccess ? <time dateTime={data?.last_success_at ?? ''}>
            {lastSuccess}（北京时间）
          </time> : '暂无记录'}</p>}
          {!demoMode && !loading && !error && issue?.canonical_url && <a href={issue.canonical_url}
            target="_blank" rel="noopener noreferrer">{issue.attribution.name ?? 'AIHOT'} 日报页面 ↗</a>}
        </div>
        {data && data.dates.length > 0 && <label className="daily-period">日报日期
          <select value={date || issue?.date || ''} onChange={(event) => {
            setLoading(true)
            setDate(event.target.value)
          }}>
            {data.dates.map((day) => <option key={day} value={day}>{day}</option>)}
          </select>
        </label>}
      </div>
      <div className="daily-content" aria-busy={loading}>
        {loading ? <p className="daily-state" role="status">正在加载日报…</p> : error ? (
          <div className="daily-state" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => setReload((value) => value + 1)}>重试</button>
          </div>
        ) : (
          <>
            {data?.fetch_failed && <p className="daily-state daily-warning" role="status">
              {issue ? '最近一次抓取失败，已保留上次成功的数据。' : '最近一次抓取失败，暂无已保存的日报。'}
            </p>}
            {!headline && issue?.lead_title && <section className="daily-lead" aria-label="日报导读">
              <div className="daily-item-meta">本期导读</div>
              <h3>{issue.lead_title}</h3>
              {issue.lead_summary && <p>{issue.lead_summary}</p>}
            </section>}
            {items?.length ? <ol className="daily-items">
              {items.map((item, index) => {
                const published = formatTime(item.published_at)
                const summary = item.summary ?? (item === headline ? issue?.lead_summary : null)
                return <li key={item.id ?? `${index}-${item.title}`}>
                  <div className="daily-item-meta">
                    {item === headline && <span>头条</span>}
                    {item.category && <span>{item.category}</span>}
                    {published && <time dateTime={item.published_at ?? ''}>{published}</time>}
                  </div>
                  <h3>{item.title}</h3>
                  {summary && <p>{summary}</p>}
                  <div className="daily-source">
                    {item.source && <span>原始来源 · {item.source}</span>}
                    {item.original_url && <a href={item.original_url} target="_blank" rel="noopener noreferrer">查看原文 ↗</a>}
                    {(!item.source || !item.original_url) && <span>来源待确认</span>}
                  </div>
                </li>
              })}
            </ol> : !data?.fetch_failed && <p className="daily-state" role="status">
              {issue ? '本期暂无新闻。' : '暂无日报数据。'}
            </p>}
          </>
        )}
      </div>
    </dialog>
  </>
}
