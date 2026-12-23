import { styleVariable } from '../lib/style-names'

export function RobotAvatar({ className, alt = '' }: { className?: string; alt?: string }) {
  return (
    <svg className={className ? `mark ${className}` : 'mark'} width={24} height={24} viewBox="0 0 24 24"
      role={alt ? 'img' : undefined} aria-label={alt || undefined} aria-hidden={alt ? undefined : true}>
      <rect width="24" height="24" rx="5.5" fill={styleVariable('--selected')} />
      <g fill={styleVariable('--accent')}>
        <rect x="11" y="3" width="2" height="5" rx="1" />
        <rect x="2.5" y="11" width="4" height="5" rx="1.25" />
        <rect x="17.5" y="11" width="4" height="5" rx="1.25" />
        <rect x="5" y="7" width="14" height="14" rx="3.5" />
      </g>
      <g fill={styleVariable('--selected')}>
        <rect x="8" y="9.5" width="2" height="3.5" rx="1" />
        <rect x="14" y="9.5" width="2" height="3.5" rx="1" />
        <rect x="8" y="16" width="2" height="2" />
        <rect x="11" y="15" width="2" height="3" />
        <rect x="14" y="14" width="2" height="4" />
      </g>
    </svg>
  )
}
