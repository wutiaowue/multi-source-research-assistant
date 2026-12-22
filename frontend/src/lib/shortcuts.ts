export const shortcuts = [
  ['Enter', '发送问题'],
  ['Shift + Enter', '输入框换行'],
  ['Ctrl + Enter', '输入框换行'],
  ['Esc', '取消编辑或关闭弹层'],
  ['Ctrl / ⌘ + K', '打开命令面板'],
  ['?', '打开快捷键帮助'],
] as const

export function isHelpShortcut(event: KeyboardEvent) {
  if (event.key !== '?' || event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
    event.repeat || event.ctrlKey || event.metaKey || event.altKey) return false

  const target = event.target
  if (!(target instanceof Element)) return true
  if (target.closest('input, textarea, select, [role="textbox"], [role="combobox"]')) return false
  const editable = target.closest<HTMLElement>('[contenteditable]')
  return !editable?.isContentEditable
}
