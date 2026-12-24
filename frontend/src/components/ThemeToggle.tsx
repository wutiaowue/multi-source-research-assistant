import { useId, type MouseEventHandler, type Ref } from 'react'
import './ThemeToggle.css'

type Props = { dark: boolean; onClick: MouseEventHandler<HTMLButtonElement>; ref?: Ref<HTMLButtonElement> }

export function ThemeToggle({ dark, onClick, ref }: Props) {
  const scene = useId()
  const fill = (name: string) => `url(#${scene}-${name})`
  return (
    <button ref={ref} type="button" className="theme-toggle" role="switch" aria-checked={dark}
      aria-label="深色模式" title={dark ? '切换到浅色模式' : '切换到深色模式'} onClick={onClick}>
      <svg className="theme-sky" viewBox="0 0 76 32" fill="white" aria-hidden="true">
        <defs>
          <linearGradient id={scene + '-day'} x2="0" y2="1">
            <stop stopColor="#357bc0" /><stop offset="1" stopColor="#78baf0" />
          </linearGradient>
          <linearGradient id={scene + '-night'} x2="0" y2="1">
            <stop stopColor="#101733" /><stop offset="1" stopColor="#293965" />
          </linearGradient>
          <radialGradient id={scene + '-sun'} cx=".37" cy=".32" r=".67">
            <stop stopColor="#fff39f" /><stop offset=".77" stopColor="#ffca36" /><stop offset="1" stopColor="#e79711" />
          </radialGradient>
          <radialGradient id={scene + '-moon'} cx=".37" cy=".32" r=".67">
            <stop stopColor="white" /><stop offset=".77" stopColor="#dce5f0" /><stop offset="1" stopColor="#8b9cb6" />
          </radialGradient>
          <radialGradient id={scene + '-crater'}>
            <stop stopColor="#99a9c1" /><stop offset="1" stopColor="#64738c" />
          </radialGradient>
          <linearGradient id={scene + '-shade'} x2="0" y2=".27">
            <stop stopColor="#091e47" stopOpacity=".34" /><stop offset="1" stopColor="#091e47" stopOpacity="0" />
          </linearGradient>
        </defs>
        <rect width="76" height="32" fill={fill('day')} />
        <rect width="76" height="32" fill={fill('night')} opacity={dark ? 1 : 0} />
        <circle cx="19" cy="16" r="38" opacity=".11" transform={dark ? 'translate(26)' : undefined} />
        <circle cx="17" cy="16" r="30" opacity=".15" transform={dark ? 'translate(36)' : undefined} />
        <circle cx="16" cy="16" r="22" opacity=".2" transform={dark ? 'translate(44)' : undefined} />
        <g opacity={dark ? 1 : 0} transform={dark ? undefined : 'translate(0,-30)'}>
          <path d="M14 7q0 4-4 4 4 0 4 4 0-4 4-4-4 0-4-4ZM33 13q0 5-5 5 5 0 5 5 0-5 5-5-5 0-5-5Z" />
          <path d="M24 21q0 3-3 3 3 0 3 3 0-3 3-3-3 0-3-3ZM41 6q0 3-3 3 3 0 3 3 0-3 3-3-3 0-3-3Z" />
          <circle cx="8" cy="19" r="1" /><circle cx="26" cy="7" r="1" />
          <circle cx="20" cy="16" r=".8" /><circle cx="42" cy="24" r="1.1" />
        </g>
        <path opacity=".56" transform={dark ? 'translate(0,32)' : undefined}
          d="M8 34Q13 23 23 27Q30 20 37 23Q40 15 48 17Q51 9 60 13Q64 5 73 8L80 6V36H8Z" />
        <path transform={dark ? 'translate(0,25)' : undefined}
          d="M18 34Q24 27 34 29Q39 22 47 25Q51 16 60 19Q65 10 73 13L80 10V36H18Z" />
        <g className="theme-orb" transform={dark ? 'translate(44)' : undefined}>
          <ellipse cx="17" cy="18" rx="12" ry="12" fill="#0a204d" opacity=".22" />
          <circle cx="16" cy="16" r="12" fill={fill('sun')} />
          <g opacity={dark ? 1 : 0}>
            <circle cx="16" cy="16" r="12" fill={fill('moon')} />
            <g fill={fill('crater')}>
              <circle cx="12" cy="17" r="4" /><circle cx="18" cy="10" r="2.4" /><circle cx="21" cy="21" r="2.8" />
            </g>
          </g>
        </g>
        <rect width="76" height="32" fill={fill('shade')} />
      </svg>
    </button>
  )
}
