import type { ResearchTask } from '../types'

export function MaterialEvidence({ evidence }: { evidence: ResearchTask['evidence'] }) {
  const materials = Object.entries(evidence ?? {}).filter(([, item]) => !item.url && item.excerpt)
  if (!materials.length) return null
  return <details className="material-evidence">
    <summary>查看材料摘录</summary>
    <dl>{materials.map(([id, item]) => <div key={id}>
      <dt>证据 {id} · {item.label}</dt>
      <dd>{item.excerpt}</dd>
    </div>)}</dl>
  </details>
}
