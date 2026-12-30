import { Fragment, memo, useId, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkReportFields } from '../lib/report-format'
import { demoMode } from '../lib/api'
import type { ResearchTask } from '../types'
import { EmptyState } from './EmptyState'
import { ErrorBoundary } from './ErrorBoundary'
import { HistoryIcon } from './ConversationMenu'
import { MaterialEvidence } from './MaterialEvidence'
import { ReportNavigation } from './ReportNavigation'

function ReportCitation({ href, label, name, excerpt }: { href?: string; label: string; name: string; excerpt?: string }) {
  const [open, setOpen] = useState(false)
  const descriptionId = useId()
  return <span className="evidence-citation">
    <a href={href} className="evidence-link" target="_blank" rel="noopener noreferrer"
      aria-label={label} title={excerpt || label}>{name}</a>
    {excerpt && <button type="button" className="evidence-excerpt-toggle"
      aria-label={`查看${name}摘录`} aria-expanded={open} aria-controls={descriptionId}
      onClick={() => setOpen(!open)}>摘录</button>}
    {excerpt && <span id={descriptionId} className="evidence-excerpt" hidden={!open}>{excerpt}</span>}
  </span>
}

function ReportClose({ onClose }: { onClose: () => void }) {
  return <button type="button" className="command-entry" aria-label="收起研报预览" title="收起研报预览"
    style={{ order: 1, margin: '0 0 0 auto' }}
    aria-expanded="true" aria-controls="report-preview" onClick={onClose}><HistoryIcon name="panelRightClose" /></button>
}

const ReportContent = memo(function ReportContent({ report, body, onClose }: {
  report?: ResearchTask; body: RefObject<HTMLDivElement | null>; onClose: () => void
}) {
  if (report && typeof report.markdown !== 'string') throw new TypeError('报告正文格式无效')
  const showPrint = demoMode || !report?.files.some((file) => file.endsWith('.pdf'))
  return (
    <>
      <div className="report-header space-between">
        <h2><HistoryIcon name="news" /> 研报预览</h2>
        <ReportClose onClose={onClose} />
        {report && <nav className="downloads" aria-label="下载报告">
          {demoMode ? <a href={`data:text/markdown;charset=utf-8,${encodeURIComponent(report.markdown)}`}
            download="样例研报.md">Markdown ↓</a>
            : report.files.map((file) => <a href={`/api/tasks/${report.id}/files/${file}?session_id=${report.session_id}`} key={file}>
            {file.endsWith('.pdf') ? 'PDF ↓' : 'Markdown ↓'}</a>)}
          {showPrint && <button type="button" onClick={() => window.print()}>另存为 PDF</button>}
        </nav>}
      </div>
      {report ? <Fragment key={report.id}>
        <ReportNavigation body={body} />
        <div className="markdown" ref={body}>
          <Markdown remarkPlugins={report.markdown_normalized ? [remarkGfm] : [remarkGfm, remarkReportFields]}
        components={{ a: ({ node, children, ...props }) => {
          const citation = typeof children === 'string' ? /^(证据 (\d+)) · /.exec(children) : null
          if (!citation?.[1]) return <a {...props}>{children}</a>
          return <ReportCitation href={props.href} label={citation.input} name={citation[1]}
            excerpt={report.evidence?.[`E${citation[2]}`]?.excerpt} />
        } }}>{report.markdown}</Markdown>
          <MaterialEvidence evidence={report.evidence} />
        </div>
      </Fragment>
        : <EmptyState className="empty-report" icon={<span className="document-icon" aria-hidden>▤</span>}
          description="生成的研报会显示在这里" />}
    </>
  )
})

export const ReportPreview = memo(function ReportPreview({ report, open, onClose }: {
  report?: ResearchTask; open: boolean; onClose: () => void
}) {
  const panel = useRef<HTMLDialogElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const readingPosition = useRef<{ id?: string; top: number }>(undefined)
  const reportId = report?.id

  useLayoutEffect(() => {
    const dialog = panel.current
    if (!dialog) return
    const viewport = window.matchMedia('(max-width: 900px)')

    const sync = () => {
      if (dialog.open && (!open || dialog.matches(':modal') !== viewport.matches)) {
        readingPosition.current = { id: reportId, top: body.current?.scrollTop ?? 0 }
        dialog.close()
      }
      if (!open || dialog.open) return
      if (viewport.matches) dialog.showModal()
      else dialog.show()
      const position = readingPosition.current
      if (position && position.id === reportId && body.current) body.current.scrollTop = position.top
    }

    sync()
    viewport.addEventListener('change', sync)
    return () => viewport.removeEventListener('change', sync)
  }, [open, reportId])

  return <dialog id="report-preview" ref={panel} className="report" aria-label="研报预览"
    onCancel={(event) => { event.preventDefault(); onClose() }}>
    <ErrorBoundary resetKey={report} fallback={(retry) => <>
      <div className="report-header space-between"><h2>研报预览</h2><ReportClose onClose={onClose} /></div>
      <EmptyState className="pane-error" role="alert" description="研报预览暂时无法显示"
        action={{ label: '重试研报预览', run: retry }} />
    </>}>
      <ReportContent report={report} body={body} onClose={onClose} />
    </ErrorBoundary>
  </dialog>
})
