import type { MouseEventHandler, Ref } from 'react'
import './ThemeToggle.css'

type Props = { dark: boolean; onClick: MouseEventHandler<HTMLButtonElement>; ref?: Ref<HTMLButtonElement> }

export function ThemeToggle({ dark, onClick, ref }: Props) {
  return (
    <button ref={ref} type="button" className="theme-toggle" role="switch" aria-checked={dark}
      aria-label="深色模式" title={dark ? '切换到浅色模式' : '切换到深色模式'} onClick={onClick}>
      <span className="theme-sky" aria-hidden="true">
        <svg viewBox="0 0 76 32" fill="white">
          <circle className="halo-far" cx="19" cy="16" r="38" opacity=".11" />
          <circle className="halo-mid" cx="17" cy="16" r="30" opacity=".15" />
          <circle className="halo-near" cx="16" cy="16" r="22" opacity=".2" />
          <g className="theme-stars">
            <path d="M14 7q0 4-4 4 4 0 4 4 0-4 4-4-4 0-4-4ZM33 13q0 5-5 5 5 0 5 5 0-5 5-5-5 0-5-5Z" />
            <path d="M24 21q0 3-3 3 3 0 3 3 0-3 3-3-3 0-3-3ZM41 6q0 3-3 3 3 0 3 3 0-3 3-3-3 0-3-3Z" />
            <circle cx="8" cy="19" r="1" /><circle cx="26" cy="7" r="1" />
            <circle cx="20" cy="16" r=".8" /><circle cx="42" cy="24" r="1.1" />
          </g>
          <path className="cloud-far" opacity=".56"
            d="M8 34Q13 23 23 27Q30 20 37 23Q40 15 48 17Q51 9 60 13Q64 5 73 8L80 6V36H8Z" />
          <path className="cloud-near"
            d="M18 34Q24 27 34 29Q39 22 47 25Q51 16 60 19Q65 10 73 13L80 10V36H18Z" />
        </svg>
        <span className="theme-orb"><i /><i /><i /></span>
      </span>
    </button>
  )
}
