import type { ReactNode } from 'react'

type Props = {
  className?: string
  icon?: ReactNode
  heading?: ReactNode
  description?: string
  role?: 'status' | 'alert'
  action?: { label: string; run: () => void }
}

export function EmptyState({ className, icon, heading, description, role, action }: Props) {
  return <div className={className ? `empty-state ${className}` : 'empty-state'}>
    {icon}
    {heading}
    {description && <p role={role}>{description}</p>}
    {action && <button type="button" onClick={action.run}>{action.label}</button>}
  </div>
}
