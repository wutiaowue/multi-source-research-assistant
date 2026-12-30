import { Fragment, memo, useId, useRef, useState, type Ref } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkReportFields } from '../lib/report-format'
import { demoMode } from '../lib/api'
import type { ResearchTask } from '../types'
import { EmptyState } from './EmptyState'
import { MaterialEvidence } from './MaterialEvidence'
import { ReportNavigation } from './ReportNavigation'

type Props = { report?: ResearchTask; ref: Ref<HTMLElement> }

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

export const ReportPreview = memo(function ReportPreview({ report, ref }: Props) {
  const body = useRef<HTMLDivElement>(null)
  if (report && typeof report.markdown !== 'string') throw new TypeError('报告正文格式无效')
  const showPrint = demoMode || !report?.files.some((file) => file.endsWith('.pdf'))
  return (
    <aside className="report" aria-labelledby="report-title" ref={ref}>
      <div className="report-header space-between">
        <h2 id="report-title"><span className="report-heading-icon" aria-hidden>▤</span> 研报预览</h2>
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
    </aside>
  )
})
