import { useRef, useState, useSyncExternalStore, type MouseEvent } from 'react'
import { flushSync } from 'react-dom'
import { styleVariable, styleVariableName } from '../lib/style-names'

const revealTiming = { duration: 500, easing: 'cubic-bezier(.4,0,.5,1)', fill: 'both' } as const

export function syncThemeColor() {
  const color = getComputedStyle(document.documentElement).getPropertyValue(styleVariableName('--canvas')).trim()
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color)
}

const isDark = () => document.documentElement.dataset.theme === 'dark'

function observeTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange)
  observer.observe(document.documentElement, { attributeFilter: ['data-theme'] })
  return () => observer.disconnect()
}

export function useThemeMode() {
  return useSyncExternalStore(observeTheme, isDark)
}

function hasLongContent() {
  // Capturing both page snapshots can stall the first frame when a pane has many screens of content.
  const panes = document.querySelectorAll('.workspace-primary :is(.thread, .report .markdown)')
  return Array.from(panes).some(({ clientHeight, scrollHeight }) => clientHeight > 0 && scrollHeight > 3 * clientHeight)
}

export function useTheme() {
  const root = document.documentElement
  const [dark, setDark] = useState(isDark)
  const requested = useRef(dark)
  const active = useRef<ViewTransition | null>(null)
  const wave = useRef<Animation | null>(null)

  function switchAt(button: HTMLButtonElement, x: number, y: number) {
    const next = !requested.current
    requested.current = next
    active.current?.skipTransition()
    active.current = null
    wave.current?.cancel()
    wave.current = null

    function apply() {
      if (requested.current !== next) return
      const theme = next ? 'dark' : 'light'
      flushSync(() => {
        root.dataset.theme = theme
        setDark(next)
      })
      try {
        localStorage.setItem('research-assistant.theme.v1', theme)
      } catch {
        // The switch still works when storage is disabled.
      }
    }

    const canAnimate = typeof document.startViewTransition === 'function' && !matchMedia('(prefers-reduced-motion: reduce)').matches
    const longContent = canAnimate && hasLongContent()
    const radius = Math.ceil(Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)))
    const clipPath = [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`]

    if (!canAnimate || longContent) {
      delete root.dataset.revealing
      apply()
      requestAnimationFrame(syncThemeColor)
      if (longContent) {
        const overlay = document.createElement('div')
        overlay.dataset.themeWave = ''
        overlay.setAttribute('aria-hidden', 'true')
        Object.assign(overlay.style, {
          position: 'fixed', inset: '0', zIndex: '3', pointerEvents: 'none', background: styleVariable('--accent'),
        })
        document.body.append(overlay)
        const animation = overlay.animate({ clipPath, opacity: [.28, .22, 0] }, revealTiming)
        wave.current = animation
        function removeWave() {
          overlay.remove()
          if (wave.current === animation) wave.current = null
        }
        animation.finished.then(removeWave, removeWave)
      }
      return
    }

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
      syncThemeColor()
      root.animate({ clipPath }, { ...revealTiming, pseudoElement: '::view-transition-new(root)' })
    }).catch(() => transition.skipTransition())

    transition.finished.finally(() => {
      root.removeEventListener('click', handleSnapshotClick)
      if (active.current !== transition) return
      active.current = null
      delete root.dataset.revealing
      syncThemeColor()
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
