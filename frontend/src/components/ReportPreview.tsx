import { memo, type Ref } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkReportFields } from '../lib/report-format'
import { demoMode } from '../lib/api'
import type { ResearchTask } from '../types'

type Props = { report?: ResearchTask; ref: Ref<HTMLElement> }

export const ReportPreview = memo(function ReportPreview({ report, ref }: Props) {
  return (
    <aside className="report" aria-labelledby="report-title" ref={ref}>
      <div className="report-header">
        <h2 id="report-title"><span className="report-heading-icon" aria-hidden>▤</span> 研报预览</h2>
        {report && <nav className="downloads" aria-label="下载报告">
          {demoMode ? <a href={`data:text/markdown;charset=utf-8,${encodeURIComponent(report.markdown)}`}
            download="样例研报.md">Markdown ↓</a>
            : report.files.map((file) => <a href={`/api/tasks/${report.id}/files/${file}?session_id=${report.session_id}`} key={file}>
            {file.endsWith('.pdf') ? 'PDF ↓' : 'Markdown ↓'}</a>)}
          <button type="button" onClick={() => window.print()}>另存为 PDF</button>
        </nav>}
      </div>
      {report ? <div className="markdown" key={report.id}><Markdown remarkPlugins={[remarkGfm, remarkReportFields]}
        components={{ a: ({ node, children, ...props }) => {
          const citation = typeof children === 'string' ? /^(证据 \d+) · /.exec(children) : null
          if (!citation) return <a {...props}>{children}</a>
          return <a {...props} className="evidence-link" target="_blank" rel="noopener noreferrer"
            aria-label={citation.input} title={citation.input}>{citation[1]}</a>
        } }}>{report.markdown}</Markdown></div>
        : <div className="empty-report"><span className="document-icon" aria-hidden>▤</span><p>生成的研报会显示在这里</p></div>}
    </aside>
  )
})
