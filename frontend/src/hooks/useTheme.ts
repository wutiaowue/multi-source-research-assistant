import { useRef, useState, type MouseEvent } from 'react'
import { flushSync } from 'react-dom'
import { styleVariableName } from '../lib/style-names'

export function syncThemeColor() {
  const color = getComputedStyle(document.documentElement).getPropertyValue(styleVariableName('--canvas')).trim()
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color)
}

export function useTheme() {
  const root = document.documentElement
  const [dark, setDark] = useState(root.dataset.theme === 'dark')
  const requested = useRef(dark)
  const active = useRef<ViewTransition | null>(null)

  function switchAt(button: HTMLButtonElement, x: number, y: number) {
    const next = !requested.current
    requested.current = next
    active.current?.skipTransition()
    active.current = null

    function apply() {
      if (requested.current !== next) return
      const theme = next ? 'dark' : 'light'
      root.dataset.theme = theme
      syncThemeColor()
      try {
        localStorage.setItem('research-assistant.theme.v1', theme)
      } catch {
        // The switch still works when storage is disabled.
      }
      flushSync(() => setDark(next))
    }

    if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
      delete root.dataset.revealing
      apply()
      return
    }

    const radius = Math.ceil(Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)))
    const center = `at ${x}px ${y}px`

    root.dataset.revealing = ''
    const transition = document.startViewTransition(apply)
    active.current = transition

    // Some browsers target the document root while a snapshot covers the button.
    function handleSnapshotClick(event: globalThis.MouseEvent) {
      if (active.current !== transition || event.target !== root || !event.detail) return
      const { clientX, clientY } = event
      const rect = button.getBoundingClientRect()
      if (clientX >= rect.left && clientX <= rect.right && clientY >= rect.top && clientY <= rect.bottom) {
        switchAt(button, clientX, clientY)
      }
    }
    root.addEventListener('click', handleSnapshotClick)
    transition.ready.then(() => {
      if (active.current !== transition) return
      root.animate(
        { clipPath: [`circle(0px ${center})`, `circle(${radius}px ${center})`] },
        { pseudoElement: '::view-transition-new(root)', duration: 1100, easing: 'cubic-bezier(.4,0,.5,1)', fill: 'both' },
      )
    }).catch(() => transition.skipTransition())

    transition.finished.finally(() => {
      root.removeEventListener('click', handleSnapshotClick)
      if (active.current !== transition) return
      active.current = null
      delete root.dataset.revealing
    })
  }

  function toggleTheme(event: MouseEvent<HTMLButtonElement>) {
    const button = event.currentTarget
    const rect = button.getBoundingClientRect()
    const x = event.detail ? event.clientX : rect.left + rect.width / 2
    const y = event.detail ? event.clientY : rect.top + rect.height / 2
    switchAt(button, x, y)
  }

  return { dark, toggleTheme }
}
