import { useEffect } from 'react'
import type { PaletteView } from '../components/CommandPalette'
import { isHelpShortcut } from '../lib/shortcuts'

export function useWorkbenchShortcuts(workbenchPanel: PaletteView | 'queue' | 'sources' | undefined,
  setWorkbenchPanel: (view: PaletteView) => void) {
  useEffect(() => {
    function openCommands(event: KeyboardEvent) {
      if (workbenchPanel || document.querySelector('dialog[open]') || event.defaultPrevented) return
      if (isHelpShortcut(event)) {
        event.preventDefault()
        setWorkbenchPanel('help')
        return
      }
      if (event.key.toLowerCase() !== 'k' || (!event.ctrlKey && !event.metaKey) || event.altKey || event.shiftKey ||
        event.isComposing || event.keyCode === 229) return
      event.preventDefault()
      setWorkbenchPanel('commands')
    }
    window.addEventListener('keydown', openCommands)
    return () => window.removeEventListener('keydown', openCommands)
  }, [workbenchPanel, setWorkbenchPanel])
}
